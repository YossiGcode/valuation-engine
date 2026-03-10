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
            
            print("✅ Task dispatched to Copilot successfully.", flush=True)
            
    except Exception as e:
        print(f"❌ Error in worker loop: {e}", flush=True)
        print(traceback.format_exc(), flush=True)
        time.sleep(5) # Prevent aggressive spinning on crash
