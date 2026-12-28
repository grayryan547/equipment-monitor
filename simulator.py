"""Sends realistic readings to a running server so the dashboard has something to show.

    API_KEY=dev-key python simulator.py

Every so often one machine develops a fault (its temperature climbs), which should
open an alert and then resolve it once the machine recovers.
"""

import argparse
import math
import os
import random
import time
from datetime import UTC, datetime, timedelta

import httpx

MACHINES = [
    ("Rooftop Unit 1", "rooftop_unit", "Building A roof"),
    ("Chiller 2", "chiller", "Plant room"),
    ("Air Handler 3", "air_handler", "Building B, floor 2"),
]
# metric: (normal value, natural variation)
METRICS = {"supply_temp_f": (55.0, 0.6), "compressor_amps": (18.0, 0.4)}
CYCLE, FAULT_LENGTH = 90, 15


def value_at(step: int, machine: int, metric: str) -> float:
    normal, noise = METRICS[metric]
    value = normal + math.sin(step / 12 + machine) * noise + random.gauss(0, noise / 3)
    into_fault = (step + machine * 30) % CYCLE - (CYCLE - FAULT_LENGTH)
    if into_fault >= 0:
        value += normal * 0.02 * min(into_fault, 10)
    return round(value, 2)


def setup(client: httpx.Client) -> list[int]:
    existing = {e["name"]: e["id"] for e in client.get("/api/equipment").raise_for_status().json()}
    ids = []
    for name, kind, location in MACHINES:
        if name not in existing:
            body = {"name": name, "kind": kind, "location": location}
            created = client.post("/api/equipment", json=body).raise_for_status().json()
            existing[name] = created["id"]
            for rule in (
                {"metric": "supply_temp_f", "condition": "above", "threshold": 60},
                {"metric": "compressor_amps", "condition": "anomaly", "threshold": 4},
            ):
                client.post(f"/api/equipment/{created['id']}/rules", json=rule).raise_for_status()
        ids.append(existing[name])
    return ids


def readings_for(step: int, ids: list[int], when: datetime) -> list[dict]:
    return [
        {
            "equipment_id": equipment_id,
            "metric": metric,
            "value": value_at(step, machine, metric),
            "recorded_at": when.isoformat(),
        }
        for machine, equipment_id in enumerate(ids)
        for metric in METRICS
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--interval", type=float, default=2.0, help="seconds between readings")
    parser.add_argument("--backfill", type=int, default=100, help="past readings to send first")
    parser.add_argument("--once", action="store_true", help="exit after the backfill")
    args = parser.parse_args()

    headers = {"X-API-Key": os.environ["API_KEY"]}
    with httpx.Client(base_url=args.url, headers=headers, timeout=10) as client:
        ids = setup(client)
        start = datetime.now(UTC) - timedelta(seconds=args.interval * args.backfill)
        for step in range(args.backfill):
            when = start + timedelta(seconds=args.interval * step)
            body = {"readings": readings_for(step, ids, when)}
            client.post("/api/readings", json=body).raise_for_status()
        step = args.backfill
        while not args.once:
            body = {"readings": readings_for(step, ids, datetime.now(UTC))}
            print(client.post("/api/readings", json=body).raise_for_status().json())
            step += 1
            time.sleep(args.interval)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
