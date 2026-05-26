import asyncio
import subprocess
import json
import os

BATCH_PROCESSOR_BIN = os.environ.get("BATCH_PROCESSOR_BIN", "")

async def call_batch_processor(command, users, message=None, reason=None):
    """Call Rust batch processor for fast multi-user operations."""
    if not os.path.exists(BATCH_PROCESSOR_BIN):
        print(f"ERROR: Batch processor not found at {BATCH_PROCESSOR_BIN}")
        return None
    
    payload = {
        "command": command,
        "users": users,
    }
    if message:
        payload["message"] = message
    if reason:
        payload["reason"] = reason
    
    try:
        json_input = json.dumps(payload).encode('utf-8')
        print(f"[DEBUG] Input: {json_input}")
        
        proc = await asyncio.create_subprocess_exec(
            BATCH_PROCESSOR_BIN,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(json_input), timeout=30.0)
        
        print(f"[DEBUG] Return code: {proc.returncode}")
        print(f"[DEBUG] Stdout: {stdout}")
        print(f"[DEBUG] Stderr: {stderr}")
        
        if proc.returncode != 0:
            return None
        
        output = stdout.decode('utf-8', errors='ignore').strip()
        if not output:
            print("Empty output")
            return None
            
        return json.loads(output)
    except Exception as e:
        print(f"Error: {type(e).__name__}: {e}")
        import traceback
        traceback.print_exc()
        return None

async def main():
    result = await call_batch_processor("message", ["123456789012345678"], message="test")
    print(f"\nFinal result: {result}")

asyncio.run(main())
