"""On-demand Instagram DM auto-flirt & conversation-keeper CLI."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from ig_browser import InstagramBrowser, human_pause
from replier import generate_reply
from state import StateStore


def load_targets(path: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return data.get("my_persona", {}), data.get("targets", [])


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Safely keep Instagram DM conversations active on-demand."
    )
    parser.add_argument(
        "--login",
        action="store_true",
        help="Open Instagram in Chrome so you can log in manually and save your session.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Read chats and generate replies without actually sending messages.",
    )
    parser.add_argument(
        "--approve",
        action="store_true",
        help="Ask for confirmation before sending each generated message.",
    )
    parser.add_argument(
        "--target",
        type=str,
        default=None,
        help="Run only for a specific username from targets.json.",
    )
    return parser.parse_args()


def main() -> None:
    load_dotenv()
    args = parse_args()

    profile_dir = os.getenv("CHROME_PROFILE_DIR", "./chrome_profile")
    state_file = os.getenv("STATE_FILE", "./state.json")
    targets_file = os.getenv("TARGETS_FILE", "./targets.json")
    max_per_run = int(os.getenv("MAX_MESSAGES_PER_RUN", "3"))

    persona, targets = load_targets(targets_file)
    state = StateStore(state_file)

    active_targets = [
        t
        for t in targets
        if t.get("active")
        and (args.target is None or t["username"].lstrip("@") == args.target.lstrip("@"))
    ]

    if not args.login and not active_targets:
        print(
            "No active targets found. Edit targets.json and set 'active': true for the usernames you want."
        )
        return

    with InstagramBrowser(profile_dir=profile_dir, headless=False) as ig:
        if not ig.ensure_logged_in(interactive_login=args.login):
            print("Not logged in. Run `python3 main.py --login` first.")
            return

        if args.login:
            ig.export_storage_state("ig_session.json")
            print("Session saved to chrome_profile/ and ig_session.json! You can upload ig_session.json to your hosted server.")
            return

        sent_this_run = 0
        for target in active_targets:
            if sent_this_run >= max_per_run:
                print(f"\nReached MAX_MESSAGES_PER_RUN ({max_per_run}). Stopping safely.")
                break

            username = target["username"].lstrip("@")
            print(f"\n--- Checking @{username} ---")

            hours_since = state.hours_since_last_sent(username)
            min_hours = float(target.get("min_hours_between_replies", 2))
            if hours_since is not None and hours_since < min_hours:
                print(
                    f"  [Skip] Sent a message {hours_since:.1f}h ago (cooldown: {min_hours}h)."
                )
                continue

            if not ig.open_dm_thread(username):
                continue

            messages = ig.read_recent_messages(limit=12)
            if not messages:
                print("  [Skip] Could not read any messages in this thread.")
                continue

            last_msg = messages[-1]
            print(f"  Last message ({last_msg.sender}): {last_msg.text!r}")

            if last_msg.sender == "them":
                mode = "reply"
            else:
                if not target.get("allow_revive_double_text", False):
                    print("  [Skip] You sent the last message and revive is disabled.")
                    continue
                revive_hours = float(target.get("revive_after_hours", 36))
                if hours_since is not None and hours_since < revive_hours:
                    print(
                        f"  [Skip] Waiting {revive_hours}h before reviving ({hours_since:.1f}h elapsed)."
                    )
                    continue
                mode = "revive"

            reply = generate_reply(target=target, persona=persona, messages=messages, mode=mode)
            print(f"  Generated ({mode}): {reply}")

            if args.approve and not args.dry_run:
                choice = input("  Send this message? [y/N/edit]: ").strip().lower()
                if choice == "edit":
                    reply = input("  Enter your message: ").strip()
                elif choice != "y":
                    print("  [Skipped by user]")
                    continue

            if ig.send_message(reply, dry_run=args.dry_run):
                if not args.dry_run:
                    state.record_sent(username, reply)
                sent_this_run += 1

            # Pause between different conversations to stay human-paced
            human_pause(4.0, 8.0)

        print(f"\nDone. Processed {sent_this_run} message(s).")


if __name__ == "__main__":
    main()
