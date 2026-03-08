"""
telegram_bridge.py — Human-in-the-Loop (HITL) Telegram approval bridge.

Provides synchronous Telegram-based notifications and approval polling for production
orchestrator sessions. Credentials are read strictly from environment variables and
credentials must be provided (fail-fast on missing env vars).

Environment variables are loaded from /home/orchestrator/orchestrator-work/orchestrator_lib/.env
using dotenv, ensuring absolute path configuration.

Architecture:
- Instantiate TelegramHITL once per session.
- Both send_notification() and wait_for_approval() are synchronous (blocking).
- Polling uses true long-polling via Telegram's getUpdates with network timeout.
- Maintains self.last_update_id state to prevent reprocessing messages.
"""

import os
import time
import requests
from pathlib import Path
from typing import Optional
from dotenv import load_dotenv


class TelegramHITL:
    """
    Telegram-based human-in-the-loop approval bridge.

    Reads TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID from environment.
    Fails fast if credentials are missing.

    Methods are synchronous (blocking). Use async wrappers at call site if
    the caller requires Awaitable interface.
    """

    def __init__(self) -> None:
        """Initialize Telegram bridge. Fail fast if credentials missing."""
        # Load environment variables from absolute path
        # Production path: /home/orchestrator/orchestrator-work/orchestrator_lib/.env
        # Development fallback: orchestrator_lib/.env (relative to project root)
        env_path = Path("/home/orchestrator/orchestrator-work/orchestrator_lib/.env")
        if not env_path.exists():
            # Fallback for development: try relative path from module directory
            dev_env_path = Path(__file__).parent.parent.parent / ".env"
            if dev_env_path.exists():
                env_path = dev_env_path

        load_dotenv(dotenv_path=env_path, override=False)

        self.bot_token: str = os.environ.get('TELEGRAM_BOT_TOKEN', '')
        self.chat_id: str = os.environ.get('TELEGRAM_CHAT_ID', '')

        if not self.bot_token:
            raise ValueError(
                "TELEGRAM_BOT_TOKEN environment variable not set. "
                "Set it to your Telegram bot API token."
            )
        if not self.chat_id:
            raise ValueError(
                "TELEGRAM_CHAT_ID environment variable not set. "
                "Set it to your Telegram chat/user ID for approval messages."
            )

        self.api_url: str = f"https://api.telegram.org/bot{self.bot_token}"
        self.last_update_id: int = 0

    def send_notification(self, message: str) -> None:
        """
        Send a one-way notification to the Telegram chat.

        Args:
            message: Text message to send (HTML-formatted).

        Does not raise on error; logs and continues (fire-and-forget).
        """
        try:
            endpoint = f"{self.api_url}/sendMessage"
            payload = {
                "chat_id": self.chat_id,
                "text": message,
                "parse_mode": "HTML",
            }
            response = requests.post(endpoint, json=payload, timeout=10)
            if response.status_code != 200:
                print(
                    f"[Telegram] Notification send failed (HTTP {response.status_code}): "
                    f"{response.text[:200]}",
                    flush=True,
                )
        except Exception as e:
            print(f"[Telegram] Notification error: {e}", flush=True)

    def wait_for_approval(
        self, prompt_message: str, timeout_sec: float = 3600.0
    ) -> bool:
        """
        Poll Telegram for user approval via true long-polling.

        Sends a prompt message and enters a polling loop waiting for the user
        to reply with an affirmative (yes/y/approve) or negative (no/n/reject).

        Uses Telegram's getUpdates with network-level timeout for efficient polling.

        Args:
            prompt_message: Message to send asking for approval (HTML-formatted).
            timeout_sec: Total timeout in seconds before giving up (returns False).

        Returns:
            True if user replied with affirmative keyword (yes/y/approve).
            False if user replied with negative keyword (no/n/reject) or timeout elapsed.

        Raises:
            ValueError: If TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID not set (from __init__).
        """
        # Send the approval prompt
        try:
            endpoint = f"{self.api_url}/sendMessage"
            payload = {
                "chat_id": self.chat_id,
                "text": prompt_message,
                "parse_mode": "HTML",
            }
            response = requests.post(endpoint, json=payload, timeout=10)
            if response.status_code != 200:
                print(
                    f"[Telegram] Failed to send approval prompt (HTTP {response.status_code})",
                    flush=True,
                )
                return False
        except Exception as e:
            print(f"[Telegram] Error sending approval prompt: {e}", flush=True)
            return False

        # Poll for approval response
        # Drain stale messages before entering approval loop.
        try:
            drain_resp = requests.get(
                f"{self.api_url}/getUpdates",
                params={"offset": self.last_update_id + 1, "timeout": 0},
                timeout=10
            )
            if drain_resp.status_code == 200:
                drain_data = drain_resp.json()
                if drain_data.get("ok") and drain_data.get("result"):
                    for upd in drain_data["result"]:
                        uid = upd.get("update_id")
                        if uid:
                            self.last_update_id = max(self.last_update_id, uid)
                    import sys
                    print(
                        f"[Telegram] Drained {len(drain_data['result'])} stale update(s). "
                        f"Offset now: {self.last_update_id + 1}",
                        file=sys.stderr, flush=True
                    )
        except Exception as drain_err:
            import sys
            print(f"[Telegram] Drain warning: {drain_err}", file=sys.stderr, flush=True)

        start_time: float = time.time()
        affirmative_keywords = {"yes", "y", "approve"}
        negative_keywords = {"no", "n", "reject"}

        while (time.time() - start_time) < timeout_sec:
            try:
                # Use true long-polling: getUpdates with network timeout
                # offset = last_update_id + 1 to skip already-processed messages
                endpoint = f"{self.api_url}/getUpdates"
                params = {
                    "offset": self.last_update_id + 1,
                    "timeout": 30,  # Telegram long-polling timeout (seconds)
                    "allowed_updates": ["message"],
                }
                # requests timeout must be longer than Telegram timeout
                response = requests.get(endpoint, params=params, timeout=35)

                if response.status_code != 200:
                    print(
                        f"[Telegram] getUpdates failed (HTTP {response.status_code})",
                        flush=True,
                    )
                    # Retry on error
                    time.sleep(1)
                    continue

                data = response.json()
                if not data.get("ok", False):
                    print(
                        f"[Telegram] getUpdates returned error: {data.get('description', 'unknown')}",
                        flush=True,
                    )
                    time.sleep(1)
                    continue

                updates = data.get("result", [])

                # Process each new update
                for update in updates:
                    update_id = update.get("update_id")
                    message = update.get("message", {})
                    text = message.get("text", "").strip().lower()
                    msg_chat_id = message.get("chat", {}).get("id")

                    # Update offset to mark this message as processed
                    if update_id:
                        self.last_update_id = max(self.last_update_id, update_id)

                    # Only process messages from the authorized chat
                    if msg_chat_id != int(self.chat_id):
                        continue

                    # Check for approval/rejection keywords
                    if text in affirmative_keywords:
                        return True
                    elif text in negative_keywords:
                        return False

            except requests.Timeout:
                # Timeout in getUpdates is normal (long-polling). Continue loop.
                pass
            except Exception as e:
                print(f"[Telegram] Polling error: {e}", flush=True)
                # Retry on error
                time.sleep(1)

        # Timeout elapsed without user response
        return False
