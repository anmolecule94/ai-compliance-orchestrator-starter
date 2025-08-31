import asyncio, argparse, json, websockets

async def run(session_id: str):
    url = f"ws://localhost:9000/connect"  # 9000 not 8000, matches hitl_server
    async with websockets.connect(url) as ws:
        await ws.send(json.dumps({"session_id": session_id}))
        print(f"Connected to HITL server for session: {session_id}")
        while True:
            msg = await ws.recv()
            data = json.loads(msg)
            t = data.get("type")
            if t == "hitl_request":
                payload = data.get("payload", {})
                prompt = payload.get("prompt")
                print(f"\n[HITL REQUEST] {prompt}")
                resp = input("Type your response: ").strip()
                await ws.send(json.dumps({
                    "type": "hitl_response",
                    "request_id": data.get("request_id"),
                    "response": resp
                }))
            elif t == "progress_update":
                print(f"[{data['payload']['stage']}] {data['payload']['status']} → {data['payload']['meta']}")
            else:
                print("[MSG]", data)

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--session-id", default="demo-1")
    args = ap.parse_args()
    asyncio.run(run(args.session_id))
