# server/app/hitl_client.py
import asyncio
import websockets
import json

SESSION_ID = "session_123"  # same session as DAG

async def hitl_client():
    uri = "ws://127.0.0.1:9000/connect"
    async with websockets.connect(uri) as ws:
        # Send hello with session_id
        await ws.send(json.dumps({"session_id": SESSION_ID}))
        print(f"[CLIENT] Connected as {SESSION_ID}")

        while True:
            msg = await ws.recv()
            data = json.loads(msg)
            print("[SERVER -> CLIENT]:", data)

            if data.get("type") == "hitl_request":
                req_id = data["request_id"]
                prompt = data["payload"]["prompt"]
                print(f"\n⚡ HITL Request: {prompt}")

                # Here you can decide the response
                # Example: approving MFA
                response_text = input("Enter your response: ")

                reply = {
                    "type": "hitl_response",
                    "request_id": req_id,
                    "response": response_text
                }
                await ws.send(json.dumps(reply))
                print("[CLIENT -> SERVER]:", reply)

asyncio.run(hitl_client())
