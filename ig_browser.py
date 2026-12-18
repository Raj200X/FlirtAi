"""Browser-based Instagram DM reader and sender (supports local profile & hosted headless storage_state)."""

from __future__ import annotations

import os
import random
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from playwright.sync_api import Browser, BrowserContext, Page, sync_playwright


@dataclass
class ChatMessage:
    sender: Literal["me", "them"]
    text: str


def human_pause(min_sec: float = 1.2, max_sec: float = 3.0) -> None:
    """Sleep for a randomized human-like duration."""
    time.sleep(random.uniform(min_sec, max_sec))


class InstagramBrowser:
    """Manages an Instagram browser session (local persistent profile or hosted storage_state)."""

    def __init__(
        self,
        profile_dir: str = "./chrome_profile",
        headless: bool | None = None,
        storage_state_path: str | None = None,
    ) -> None:
        self.profile_dir = str(Path(profile_dir).resolve())
        if headless is None:
            env_headless = os.getenv("HEADLESS", "").strip().lower()
            if env_headless in ("1", "true", "yes"):
                self.headless = True
            elif env_headless in ("0", "false", "no"):
                self.headless = False
            else:
                # Auto-detect server environment (no DISPLAY on Linux/Docker)
                self.headless = os.name != "nt" and not os.getenv("DISPLAY") and os.uname().sysname != "Darwin"
        else:
            self.headless = headless

        self.storage_state_path = storage_state_path
        self._pw = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None

    def __enter__(self) -> "InstagramBrowser":
        self._pw = sync_playwright().start()
        args = ["--disable-blink-features=AutomationControlled", "--no-sandbox"]

        if self.storage_state_path and Path(self.storage_state_path).exists():
            self._browser = self._pw.chromium.launch(headless=self.headless, args=args)
            self._context = self._browser.new_context(
                storage_state=self.storage_state_path,
                viewport={"width": 1280, "height": 840},
                user_agent=(
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
                ),
            )
        else:
            launch_kwargs = {
                "user_data_dir": self.profile_dir,
                "headless": self.headless,
                "viewport": {"width": 1280, "height": 840},
                "args": args,
            }
            try:
                self._context = self._pw.chromium.launch_persistent_context(
                    channel="chrome", **launch_kwargs
                )
            except Exception:
                self._context = self._pw.chromium.launch_persistent_context(**launch_kwargs)

        self._page = (
            self._context.pages[0]
            if self._context.pages
            else self._context.new_page()
        )
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        if self._context:
            if self.storage_state_path:
                try:
                    self._context.storage_state(path=self.storage_state_path)
                except Exception:
                    pass
            self._context.close()
        if self._browser:
            self._browser.close()
        if self._pw:
            self._pw.stop()

    @property
    def page(self) -> Page:
        if not self._page:
            raise RuntimeError("Browser is not started.")
        return self._page

    def export_storage_state(self, path: str) -> None:
        if self._context:
            self._context.storage_state(path=path)

    def ensure_logged_in(self, interactive_login: bool = False) -> bool:
        """Navigate to Instagram and verify an authenticated session exists."""
        self.page.goto("https://www.instagram.com/", wait_until="domcontentloaded")
        human_pause(2.5, 4.0)

        self._dismiss_popups()

        if self._is_login_page():
            if not interactive_login:
                return False
            print(
                "\n[Login Required] Please log into Instagram in the opened browser window."
            )
            print("Complete any 2FA/checkpoint if prompted, then press ENTER here...")
            input()
            human_pause(1.5, 2.5)
            self._dismiss_popups()
            return not self._is_login_page()

        return True

    def _is_login_page(self) -> bool:
        return (
            "accounts/login" in self.page.url
            or self.page.locator('input[name="username"]').count() > 0
        )

    def _dismiss_popups(self) -> None:
        """Dismiss common 'Save Login Info' or 'Turn on Notifications' modals."""
        for label in ("Not Now", "Not now"):
            btn = self.page.get_by_role("button", name=label)
            if btn.count() > 0:
                try:
                    btn.first.click(timeout=2000)
                    human_pause(0.8, 1.5)
                except Exception:
                    pass

    def open_dm_thread(self, username: str) -> bool:
        """Open the DM thread with a specific username via their profile page."""
        profile_url = f"https://www.instagram.com/{username.lstrip('@')}/"
        self.page.goto(profile_url, wait_until="domcontentloaded")
        human_pause(2.5, 4.2)

        if self.page.get_by_text("Sorry, this page isn't available.").count() > 0:
            print(f"  [!] Profile @{username} not found or unavailable.")
            return False

        msg_btn = self.page.get_by_role("button", name="Message")
        if msg_btn.count() == 0:
            msg_btn = self.page.locator('div[role="button"]:has-text("Message")')

        if msg_btn.count() == 0:
            print(f"  [!] 'Message' button not found on @{username}'s profile.")
            return False

        msg_btn.first.click()
        human_pause(2.5, 4.5)
        self._dismiss_popups()

        return self._find_message_input() is not None

    def _find_message_input(self):
        selectors = [
            'div[role="textbox"][contenteditable="true"]',
            'textarea[placeholder*="Message"]',
            'div[aria-label="Message"][contenteditable="true"]',
        ]
        for sel in selectors:
            loc = self.page.locator(sel)
            if loc.count() > 0 and loc.last.is_visible():
                return loc.last
        return None

    def read_recent_messages(self, limit: int = 12) -> list[ChatMessage]:
        """Read the last `limit` text messages from the open DM thread."""
        human_pause(1.0, 1.8)
        raw_items = self.page.evaluate(
            """(maxItems) => {
                const textbox = document.querySelector('div[role="textbox"][contenteditable="true"], textarea[placeholder*="Message"]');
                if (!textbox) return [];

                let container = textbox.parentElement;
                for (let i = 0; i < 10 && container; i++) {
                    if (container.querySelectorAll('div[dir="auto"]').length >= 1) {
                        const rect = container.getBoundingClientRect();
                        if (rect.height > 300) break;
                    }
                    container = container.parentElement;
                }
                if (!container) return [];

                const cRect = container.getBoundingClientRect();
                const midX = cRect.left + cRect.width / 2;

                const nodes = Array.from(container.querySelectorAll('div[dir="auto"], span[dir="auto"]'));
                const seen = new Set();
                const results = [];

                for (const el of nodes) {
                    const text = (el.innerText || '').trim();
                    if (!text || text.length > 1000) continue;
                    if (/^(Seen|Delivered|Sent|Active|Today|Yesterday|\\d{1,2}:\\d{2})/.test(text)) continue;

                    const r = el.getBoundingClientRect();
                    if (r.width === 0 || r.height === 0) continue;
                    if (r.top < cRect.top + 60) continue;

                    const key = `${Math.round(r.top)}:${text}`;
                    if (seen.has(key)) continue;
                    seen.add(key);

                    const centerX = r.left + r.width / 2;
                    const sender = centerX > midX ? 'me' : 'them';
                    results.push({ sender, text, top: r.top });
                }

                results.sort((a, b) => a.top - b.top);
                return results.slice(-maxItems).map(({ sender, text }) => ({ sender, text }));
            }""",
            limit,
        )

        return [ChatMessage(sender=item["sender"], text=item["text"]) for item in raw_items]

    def send_message(self, text: str, dry_run: bool = False) -> bool:
        """Type a message with human-like keystroke delays and send it."""
        box = self._find_message_input()
        if not box:
            print("  [!] Could not locate message input box.")
            return False

        if dry_run:
            print(f"  [DRY RUN] Would send: {text}")
            return True

        box.click()
        human_pause(0.5, 1.1)

        for ch in text:
            self.page.keyboard.type(ch, delay=random.randint(45, 115))

        human_pause(0.6, 1.4)
        self.page.keyboard.press("Enter")
        human_pause(1.8, 3.2)
        return True
