#!/usr/bin/env python3
"""
telegram_listener.py — Persistent Telegram /build command listener.

This script runs in the telegram_listener container and provides the long-running
event loop that keeps the container alive while listening for /build commands from Telegram.

When a /build command arrives, it:
1. Parses the command and extracts the prompt
2. Creates a task JSON object
3. Pushes the task to the Redis 'agent_tasks' queue
4. Returns to listening

Environment variables:
  TELEGRAM_BOT_TOKEN    Telegram bot API token
  TELEGRAM_CHAT_ID      Chat ID to listen for commands from
  REDIS_HOST            Redis host (default: redis)
  REDIS_PORT            Redis port (default: 6379)
"""

import os
import sys
import time
import json
import redis
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
REDIS_HOST = os.environ.get("REDIS_HOST", "redis")
REDIS_PORT = int(os.environ.get("REDIS_PORT", 6379))
REDIS_QUEUE = "agent_tasks"

print("🚀 Starting Telegram /build listener...", flush=True)

# Validate Telegram credentials
if not TELEGRAM_BOT_TOKEN:
    print("❌ FATAL: TELEGRAM_BOT_TOKEN not set", flush=True)
    sys.exit(1)
if not TELEGRAM_CHAT_ID:
    print("❌ FATAL: TELEGRAM_CHAT_ID not set", flush=True)
    sys.exit(1)

# Connect to Redis
try:
    redis_client = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, db=0, decode_responses=True)
    redis_client.ping()
    print(f"✅ Connected to Redis at {REDIS_HOST}:{REDIS_PORT}", flush=True)
except redis.ConnectionError as e:
    print(f"❌ FATAL: Could not connect to Redis: {e}", flush=True)
    sys.exit(1)

# Set up Telegram API
TELEGRAM_API_URL = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}"
last_update_id = 0

print(f"✅ Telegram bot token configured", flush=True)
print(f"✅ Listening for commands from chat {TELEGRAM_CHAT_ID}", flush=True)
print("⏳ Waiting for /build commands from Telegram...", flush=True)

# Main polling loop
import requests

while True:
    try:
        # Use long-polling to listen for updates
        response = requests.get(
            f"{TELEGRAM_API_URL}/getUpdates",
            params={
                "offset": last_update_id + 1,
                "timeout": 30,  # Long-polling timeout
                "allowed_updates": ["message"],
            },
            timeout=35,
        )

        if response.status_code != 200:
            print(f"⚠️  getUpdates returned HTTP {response.status_code}", flush=True)
            time.sleep(2)
            continue

        data = response.json()
        if not data.get("ok"):
            print(f"⚠️  Telegram API error: {data.get('description', 'unknown')}", flush=True)
            time.sleep(2)
            continue

        updates = data.get("result", [])

        for update in updates:
            update_id = update.get("update_id")
            message = update.get("message", {})
            text = message.get("text", "").strip()
            msg_chat_id = message.get("chat", {}).get("id")
            msg_from_id = message.get("from", {}).get("id")

            # Update offset to mark this message as processed
            if update_id:
                last_update_id = max(last_update_id, update_id)

            # Only process messages from the authorized chat
            if msg_chat_id != int(TELEGRAM_CHAT_ID):
                continue

            # Check if it's a /build command
            if text.startswith("/build"):
                # Extract the prompt (everything after /build)
                prompt = text[6:].strip()  # Remove '/build' and leading space
                if not prompt:
                    prompt = "Build default valuation"

                print(f"📥 Received /build command: {prompt[:80]}", flush=True)

                # Create task JSON
                task = {
                    "prompt": prompt,
                    "command": "/build",
                    "user_id": msg_from_id,
                    "chat_id": msg_chat_id,
                }

                # Push to Redis queue
                try:
                    redis_client.lpush(REDIS_QUEUE, json.dumps(task))
                    print(f"✅ Task pushed to Redis queue: {prompt[:50]}", flush=True)

                    # Send confirmation back to Telegram
                    try:
                        requests.post(
                            f"{TELEGRAM_API_URL}/sendMessage",
                            json={
                                "chat_id": msg_chat_id,
                                "text": f"✅ Build command received: <code>{prompt[:100]}</code>",
                                "parse_mode": "HTML",
                            },
                            timeout=10,
                        )
                    except Exception as e:
                        print(f"⚠️  Could not send confirmation: {e}", flush=True)

                except Exception as e:
                    print(f"❌ Failed to push task to Redis: {e}", flush=True)

    except requests.Timeout:
        # Timeout in getUpdates is normal (long-polling)
        pass
    except redis.ConnectionError:
        print("⚠️  Redis connection lost, attempting to reconnect...", flush=True)
        time.sleep(2)
        try:
            redis_client = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, db=0, decode_responses=True)
            redis_client.ping()
            print("✅ Reconnected to Redis", flush=True)
        except Exception as e:
            print(f"❌ Reconnection failed: {e}", flush=True)
    except Exception as e:
        print(f"❌ Error in listener loop: {e}", flush=True)
        time.sleep(2)
