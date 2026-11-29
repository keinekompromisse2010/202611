"""
Hokuyo UST-10LX / UST-20LX (Ethernet, SCIP2.0 over TCP) -> WebSocket bridge
for particle_projector.html

The browser cannot talk to the LiDAR directly, so this script connects to
the sensor over the network, reads distance scans, and re-broadcasts them
as JSON over a local WebSocket server that the HTML page connects to.

Install:
    pip install hokuyolx websockets numpy

Run (replace the IP with your sensor's address; factory default is
192.168.0.10):
    python hokuyo_bridge.py --host 192.168.0.10 --ws-port 8765

Then in particle_projector.html, open the "LiDAR" section, set the
WebSocket URL to ws://localhost:8765 (default), and click "接続".

Message format sent to the browser (one JSON object per scan):
    {
      "type": "lidar",
      "t": <unix timestamp>,
      "points": [ {"a": <angle in radians>, "d": <distance in mm>}, ... ]
    }
"""

import argparse
import asyncio
import json
import time

from hokuyolx import HokuyoLX
import websockets

clients = set()


async def register(websocket, path=None):
    clients.add(websocket)
    try:
        async for _ in websocket:
            pass  # this bridge is send-only; ignore anything the client sends
    finally:
        clients.discard(websocket)


async def broadcast(message):
    if not clients:
        return
    dead = []
    for ws in list(clients):
        try:
            await ws.send(message)
        except Exception:
            dead.append(ws)
    for ws in dead:
        clients.discard(ws)


async def lidar_loop(host, port, dmin, dmax, rate_hz):
    laser = HokuyoLX(addr=(host, port), timeout=5)
    loop = asyncio.get_event_loop()
    interval = 1.0 / rate_hz

    def read_once():
        # returns (timestamp, scan) where scan rows are [angle_rad, dist_mm]
        _, scan = laser.get_filtered_dist(dmin=dmin, dmax=dmax)
        return scan

    print(f"[hokuyo_bridge] connected to {host}:{port}, streaming to ws clients...")
    while True:
        t0 = time.time()
        try:
            scan = await loop.run_in_executor(None, read_once)
            points = [{"a": round(float(a), 4), "d": round(float(d), 1)} for a, d in scan]
            payload = json.dumps({"type": "lidar", "points": points, "t": time.time()})
            await broadcast(payload)
        except Exception as e:
            print(f"[hokuyo_bridge] read error: {e}")
            await asyncio.sleep(1.0)
            continue
        elapsed = time.time() - t0
        await asyncio.sleep(max(0.0, interval - elapsed))


async def main():
    parser = argparse.ArgumentParser(description="Hokuyo UST series -> WebSocket bridge")
    parser.add_argument("--host", default="192.168.0.10", help="LiDAR IP address")
    parser.add_argument("--port", type=int, default=10940, help="LiDAR TCP port (default 10940)")
    parser.add_argument("--ws-port", type=int, default=8765, help="WebSocket port exposed to the browser")
    parser.add_argument("--dmin", type=float, default=50, help="minimum valid distance in mm")
    parser.add_argument("--dmax", type=float, default=10000, help="maximum valid distance in mm")
    parser.add_argument("--rate", type=float, default=15, help="target scan broadcasts per second")
    args = parser.parse_args()

    server = await websockets.serve(register, "0.0.0.0", args.ws_port)
    print(f"[hokuyo_bridge] WebSocket server listening on ws://0.0.0.0:{args.ws_port}")
    try:
        await lidar_loop(args.host, args.port, args.dmin, args.dmax, args.rate)
    finally:
        server.close()
        await server.wait_closed()


if __name__ == "__main__":
    asyncio.run(main())
