import redis
import json
import time
import sys
import traceback
from orchestrator_lib.subprocess_sandbox import dispatch_to_copilot 

print("🚀 Starting persistent Redis listener...", flush=True)

# Connect to the Redis container
try:
    r = redis.Redis(host='redis', port=6379, db=0)
    # Test connection immediately
    r.ping()
    print("✅ Successfully connected to Redis.", flush=True)
except redis.ConnectionError as e:
    print(f"❌ FATAL: Could not connect to Redis: {e}", flush=True)
    sys.exit(1)

while True:
    try:
        print("⏳ Waiting for tasks in 'agent_tasks' queue...", flush=True)
        # Block indefinitely until a task arrives (timeout=0)
        raw_task = r.brpop('agent_tasks', timeout=0)
        
        if raw_task:
            task = json.loads(raw_task[1].decode('utf-8'))
            prompt = task.get('prompt', 'Unknown task')
            print(f"📥 Received task: {prompt}", flush=True)
            
            # Fire the Copilot GitHub issue logic
            print("⚙️ Dispatching to GitHub Copilot...", flush=True)
            dispatch_to_copilot(task)

            # Write task manifest so the DFA bot can pick it up on restart
            task_file = "/tmp/recovery-task.json"
            with open(task_file, "w") as f:
                json.dump(task, f)
            print(f"📝 Task written to {task_file}", flush=True)

            # Wake up the dormant bot container
            import subprocess as _sp
            import os as _os
            project = _os.environ.get("COMPOSE_PROJECT_NAME", "orchestrator-test-copy")
            bot_container = f"{project}_bot_1"
            try:
                _sp.run(
                    ["docker", "restart", bot_container],
                    check=True,
                    timeout=15
                )
                print(f"✅ Bot container '{bot_container}' restarted successfully.", flush=True)
            except _sp.CalledProcessError as e:
                print(f"⚠️  Failed to restart bot container: {e}", flush=True)
            except FileNotFoundError:
                print("⚠️  docker CLI not found in PATH inside worker container.", flush=True)

            print("✅ Task dispatched to Copilot successfully.", flush=True)
            
    except Exception as e:
        print(f"❌ Error in worker loop: {e}", flush=True)
        print(traceback.format_exc(), flush=True)
        time.sleep(5) # Prevent aggressive spinning on crash
