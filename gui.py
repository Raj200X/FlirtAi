"""Host-ready web GUI server for Auto Flirt Instagram DM Assistant."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import threading
import webbrowser
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from dotenv import dotenv_values, load_dotenv

from ig_browser import InstagramBrowser, human_pause
from replier import generate_reply
from state import StateStore

APP_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("DATA_DIR", str(APP_DIR))).resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)

TARGETS_PATH = DATA_DIR / "targets.json"
STATE_PATH = DATA_DIR / "state.json"
ENV_PATH = DATA_DIR / ".env"
SESSION_PATH = DATA_DIR / "ig_session.json"
PROFILE_DIR = DATA_DIR / "chrome_profile"
UI_PATH = APP_DIR / "ui.html"

# Seed targets.json from repo default if DATA_DIR is a fresh persistent volume
if not TARGETS_PATH.exists() and (APP_DIR / "targets.json").exists():
    TARGETS_PATH.write_text((APP_DIR / "targets.json").read_text(encoding="utf-8"), encoding="utf-8")

load_dotenv(ENV_PATH, override=False)

_LOCK = threading.Lock()
_LOGS: list[str] = []
_COOKIE_SECRET = os.getenv("SESSION_SECRET", secrets.token_hex(32)).encode("utf-8")


def log(msg: str) -> None:
    with _LOCK:
        _LOGS.append(msg)
        if len(_LOGS) > 200:
            del _LOGS[: len(_LOGS) - 200]
    print(msg, flush=True)


def _dashboard_password() -> str:
    return os.getenv("DASHBOARD_PASSWORD", "").strip()


def _make_auth_token() -> str:
    pw = _dashboard_password()
    return hmac.new(_COOKIE_SECRET, pw.encode("utf-8"), hashlib.sha256).hexdigest()


def _is_authenticated(headers: Any) -> bool:
    pw = _dashboard_password()
    if not pw:
        return True
    raw_cookie = headers.get("Cookie", "")
    cookie = SimpleCookie()
    cookie.load(raw_cookie)
    morsel = cookie.get("autoflirt_auth")
    if not morsel:
        return False
    return hmac.compare_digest(morsel.value, _make_auth_token())


def _load_targets_data() -> dict[str, Any]:
    if not TARGETS_PATH.exists():
        return {"my_persona": {"style": "", "avoid": []}, "targets": []}
    return json.loads(TARGETS_PATH.read_text(encoding="utf-8"))


def _save_targets_data(data: dict[str, Any]) -> None:
    TARGETS_PATH.write_text(
        json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def _load_env_dict() -> dict[str, str]:
    vals = dotenv_values(ENV_PATH) if ENV_PATH.exists() else {}
    return {
        "GEMINI_API_KEY": str(vals.get("GEMINI_API_KEY") or os.getenv("GEMINI_API_KEY") or ""),
        "MODEL_NAME": str(vals.get("MODEL_NAME") or os.getenv("MODEL_NAME") or "gemini-3.5-flash-lite"),
        "MAX_MESSAGES_PER_RUN": str(vals.get("MAX_MESSAGES_PER_RUN") or os.getenv("MAX_MESSAGES_PER_RUN") or "3"),
    }


def _save_env_dict(payload: dict[str, str]) -> None:
    existing = dotenv_values(ENV_PATH) if ENV_PATH.exists() else {}
    existing["GEMINI_API_KEY"] = payload.get("GEMINI_API_KEY", "").strip()
    existing["OPENAI_BASE_URL"] = "https://generativelanguage.googleapis.com/v1beta/openai/"
    existing["MODEL_NAME"] = payload.get("MODEL_NAME", "gemini-3.5-flash-lite").strip()
    existing["MAX_MESSAGES_PER_RUN"] = payload.get("MAX_MESSAGES_PER_RUN", "3").strip()
    lines = [f"{k}={v}" for k, v in existing.items() if v is not None]
    ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    load_dotenv(ENV_PATH, override=True)


def _browser_kwargs() -> dict[str, Any]:
    storage = str(SESSION_PATH) if SESSION_PATH.exists() else None
    return {
        "profile_dir": str(PROFILE_DIR),
        "storage_state_path": storage,
    }


def _run_preview_or_auto(auto_send: bool, only_username: str | None = None) -> list[dict[str, Any]]:
    load_dotenv(ENV_PATH, override=True)
    data = _load_targets_data()
    persona = data.get("my_persona", {})
    targets = data.get("targets", [])

    max_per_run = int(os.getenv("MAX_MESSAGES_PER_RUN", "3"))
    state = StateStore(str(STATE_PATH))

    active_targets = [
        t
        for t in targets
        if t.get("active")
        and (
            not only_username
            or t["username"].lstrip("@") == only_username.lstrip("@")
        )
    ]

    if not active_targets:
        log("No active targets selected.")
        return []

    results: list[dict[str, Any]] = []
    sent_count = 0

    with InstagramBrowser(**_browser_kwargs()) as ig:
        if not ig.ensure_logged_in(interactive_login=False):
            raise RuntimeError(
                "Not logged into Instagram. Upload ig_session.json in the Instagram Session card first."
            )

        for target in active_targets:
            if auto_send and sent_count >= max_per_run:
                log(f"Reached MAX_MESSAGES_PER_RUN ({max_per_run}). Stopping.")
                break

            username = target["username"].lstrip("@")
            log(f"Checking @{username}...")
            hours_since = state.hours_since_last_sent(username)
            min_hours = float(target.get("min_hours_between_replies", 2))

            if hours_since is not None and hours_since < min_hours:
                msg = f"Cooldown active ({hours_since:.1f}h < {min_hours}h)"
                log(f"  Skipped @{username}: {msg}")
                results.append({"username": username, "status": "skipped", "reason": msg})
                continue

            if not ig.open_dm_thread(username):
                results.append({"username": username, "status": "error", "reason": "Could not open DM thread"})
                continue

            messages = ig.read_recent_messages(limit=12)
            if not messages:
                results.append({"username": username, "status": "skipped", "reason": "No messages found"})
                continue

            last_msg = messages[-1]
            if last_msg.sender == "them":
                mode = "reply"
            else:
                if not target.get("allow_revive_double_text", False):
                    results.append({
                        "username": username,
                        "status": "skipped",
                        "reason": "You sent last message & revive is off",
                        "last_message": last_msg.text,
                    })
                    continue
                revive_hours = float(target.get("revive_after_hours", 36))
                if hours_since is not None and hours_since < revive_hours:
                    results.append({
                        "username": username,
                        "status": "skipped",
                        "reason": f"Waiting {revive_hours}h to revive ({hours_since:.1f}h elapsed)",
                        "last_message": last_msg.text,
                    })
                    continue
                mode = "revive"

            reply = generate_reply(target=target, persona=persona, messages=messages, mode=mode)
            log(f"  Generated ({mode}) for @{username}: {reply}")

            status = "draft"
            if auto_send:
                if ig.send_message(reply, dry_run=False):
                    state.record_sent(username, reply)
                    sent_count += 1
                    status = "sent"
                    log(f"  Sent to @{username}!")
                    human_pause(4.0, 8.0)

            results.append(
                {
                    "username": username,
                    "name": target.get("name") or username,
                    "mode": mode,
                    "last_sender": last_msg.sender,
                    "last_message": last_msg.text,
                    "reply": reply,
                    "status": status,
                }
            )

    return results


def _send_single_message(username: str, message: str) -> bool:
    load_dotenv(ENV_PATH, override=True)
    state = StateStore(str(STATE_PATH))
    clean_user = username.lstrip("@")

    log(f"Sending approved message to @{clean_user}...")
    with InstagramBrowser(**_browser_kwargs()) as ig:
        if not ig.ensure_logged_in(interactive_login=False):
            raise RuntimeError("Not logged into Instagram. Upload ig_session.json first.")
        if not ig.open_dm_thread(clean_user):
            raise RuntimeError(f"Could not open DM thread for @{clean_user}.")
        ok = ig.send_message(message, dry_run=False)
        if ok:
            state.record_sent(clean_user, message)
            log(f"Sent to @{clean_user}: {message}")
        return ok


class GuiHandler(BaseHTTPRequestHandler):
    def _send_json(self, data: Any, status: int = 200, extra_headers: dict[str, str] | None = None) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(raw.decode("utf-8"))

    def log_message(self, format: str, *args: Any) -> None:
        return

    def do_GET(self) -> None:
        if self.path in ("/", "/index.html"):
            html = UI_PATH.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            return

        if self.path == "/studio":
            studio_path = APP_DIR / "n8n" / "studio.html"
            html = studio_path.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            return

        if self.path == "/health":
            self._send_json({"ok": True})
            return

        if not _is_authenticated(self.headers):
            self._send_json({"ok": False, "auth_required": True, "error": "Unauthorized"}, status=401)
            return

        if self.path == "/api/state":
            with _LOCK:
                logs = list(_LOGS)
            self._send_json(
                {
                    "ok": True,
                    "config": _load_targets_data(),
                    "env": _load_env_dict(),
                    "has_session": SESSION_PATH.exists(),
                    "auth_enabled": bool(_dashboard_password()),
                    "logs": logs,
                }
            )
        else:
            self._send_json({"error": "Not found"}, status=404)

    def do_POST(self) -> None:
        try:
            payload = self._read_json()

            if self.path == "/api/auth":
                pw = _dashboard_password()
                if not pw or hmac.compare_digest(payload.get("password", ""), pw):
                    token = _make_auth_token()
                    self._send_json(
                        {"ok": True},
                        extra_headers={
                            "Set-Cookie": f"autoflirt_auth={token}; Path=/; HttpOnly; SameSite=Lax"
                        },
                    )
                else:
                    self._send_json({"ok": False, "error": "Wrong password"}, status=401)
                return

            if not _is_authenticated(self.headers):
                self._send_json({"ok": False, "auth_required": True, "error": "Unauthorized"}, status=401)
                return

            if self.path == "/api/config":
                _save_targets_data(payload)
                log("Saved targets.json.")
                self._send_json({"ok": True})
            elif self.path == "/api/env":
                _save_env_dict(payload)
                log("Saved .env settings.")
                self._send_json({"ok": True})
            elif self.path == "/api/session":
                raw_session = payload.get("session_json", "").strip()
                parsed = json.loads(raw_session)
                if "cookies" not in parsed:
                    raise ValueError("Invalid session JSON: missing 'cookies' key.")
                SESSION_PATH.write_text(json.dumps(parsed, indent=2), encoding="utf-8")
                log("Saved Instagram session (ig_session.json).")
                self._send_json({"ok": True})
            elif self.path == "/api/preview":
                results = _run_preview_or_auto(
                    auto_send=False, only_username=payload.get("username")
                )
                self._send_json({"ok": True, "results": results})
            elif self.path == "/api/auto-send":
                results = _run_preview_or_auto(
                    auto_send=True, only_username=payload.get("username")
                )
                self._send_json({"ok": True, "results": results})
            elif self.path == "/api/send-one":
                ok = _send_single_message(
                    username=payload["username"], message=payload["message"]
                )
                self._send_json({"ok": ok})
            else:
                self._send_json({"error": "Unknown endpoint"}, status=404)
        except Exception as exc:
            log(f"[Error] {exc}")
            self._send_json({"ok": False, "error": str(exc)}, status=500)


def main() -> None:
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", os.getenv("GUI_PORT", "8765")))
    server = ThreadingHTTPServer((host, port), GuiHandler)
    print(f"Auto Flirt server listening on http://{host}:{port}", flush=True)
    if os.getenv("OPEN_BROWSER", "").strip().lower() in ("1", "true", "yes"):
        threading.Timer(0.6, lambda: webbrowser.open(f"http://127.0.0.1:{port}")).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
        server.shutdown()


if __name__ == "__main__":
    main()
