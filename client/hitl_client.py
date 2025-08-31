# client/hitl_client.py
import asyncio, json, os, websockets

WS_URL = os.environ.get("HITL_WS", "ws://127.0.0.1:9000/connect")
SESSION_ID = os.environ.get("SESSION_ID", "session_123")

async def run():
    async with websockets.connect(WS_URL) as ws:
        # send hello
        await ws.send(json.dumps({"session_id": SESSION_ID}))
        print("Connected as", SESSION_ID)
        while True:
            txt = await ws.recv()
            msg = json.loads(txt)
            if msg.get("type") == "hitl_request":
                req = msg["payload"]
                print("\n== HITL REQUEST ==")
                print("prompt:", req.get("prompt"))
                resp = input("Your response (or leave blank to timeout): ")
                response_payload = {"type":"hitl_response", "request_id": msg["request_id"], "response": resp}
                await ws.send(json.dumps(response_payload))
                print("Response sent")
            elif msg.get("type") == "progress_update":
                print("PROGRESS:", json.dumps(msg["payload"], indent=2))
            else:
                print("MSG:", msg)

if __name__ == "__main__":
    asyncio.run(run())
