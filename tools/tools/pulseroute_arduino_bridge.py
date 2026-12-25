"""Read existing Arduino RFID serial output and mirror detection events to PulseRoute.
Does not upload or modify the Arduino sketch. Close Arduino Serial Monitor first.
"""
import argparse
import json
import re
import time
import uuid
from datetime import datetime, timezone

import requests
import serial
from serial.tools import list_ports

UID_PATTERN = re.compile(r"UID\s*tag\s*:\s*([0-9A-Fa-f ]{4,80})", re.IGNORECASE)


def main():
    parser = argparse.ArgumentParser(description="PulseRoute Arduino USB serial bridge")
    parser.add_argument("--port", default="COM3", help="Arduino serial port (default: COM3)")
    parser.add_argument("--baud", type=int, default=9600)
    parser.add_argument("--api", default="http://127.0.0.1:8000", help="PulseRoute backend base URL")
    args = parser.parse_args()
    api = args.api.rstrip("/")

    print("Available serial ports:")
    for p in list_ports.comports():
        print(f"  {p.device}: {p.description}")
    print(f"\nOpening {args.port} at {args.baud} baud. Close Arduino Serial Monitor before continuing.")
    try:
        ser = serial.Serial(args.port, args.baud, timeout=1)
    except Exception as exc:
        print(f"Could not open {args.port}: {exc}")
        print("Check Device Manager/Arduino IDE port, close Serial Monitor, then retry.")
        raise SystemExit(2)

    print("Connected. Waiting for RFID UID lines. Press Ctrl+C to stop.")
    last_uid = None
    last_seen = 0.0
    try:
        while True:
            raw = ser.readline().decode("utf-8", errors="replace").strip()
            if not raw:
                continue
            print(f"Arduino: {raw}")
            match = UID_PATTERN.search(raw)
            if not match:
                continue
            uid = " ".join(match.group(1).upper().split())
            # Avoid duplicate posts if serial output repeats the same scan immediately.
            now = time.monotonic()
            if uid == last_uid and now - last_seen < 3:
                continue
            last_uid, last_seen = uid, now
            authorised = uid in {"CC E6 66 82", "73 25 D6 2E"}
            event = {
                "id": str(uuid.uuid4()),
                "type": "Hardware RFID Detection",
                "detail": f"RFID tag detected: {uid} ({'authorised tag in configured demo list' if authorised else 'unknown tag; no priority should be granted'})",
                "time": datetime.now(timezone.utc).isoformat(),
                "journeyId": None,
                "payload": {
                    "source": "arduino_usb_serial",
                    "port": args.port,
                    "uid": uid,
                    "authorised_demo_tag": authorised,
                    "raw_serial_line": raw,
                    "signal_state": "not reported by current Arduino serial output"
                }
            }
            try:
                response = requests.post(f"{api}/api/events", json=event, timeout=4)
                response.raise_for_status()
                print(f"PulseRoute event saved: UID={uid}, authorised_demo_tag={authorised}")
            except requests.RequestException as exc:
                print(f"Could not send event to PulseRoute API: {exc}")
                print("Check that FastAPI is running at", api)
    except KeyboardInterrupt:
        print("\nStopping bridge.")
    finally:
        ser.close()


if __name__ == "__main__":
    main()
