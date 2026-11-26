"""python scripts/run_maintenance.py --once, or --interval 30 (dedicated worker)."""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.maintenance import MaintenanceService

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=int, default=30)
    parser.add_argument("--actor-id", type=int)
    args = parser.parse_args()
    if args.once:
        print(json.dumps(MaintenanceService.run_once(actor_id=args.actor_id)))
    else:
        os.environ["MAINTENANCE_INTERVAL_SECONDS"] = str(args.interval)
        if args.actor_id:
            os.environ["MAINTENANCE_ACTOR_ID"] = str(args.actor_id)
        try:
            asyncio.run(MaintenanceService.serve(asyncio.Event()))
        except KeyboardInterrupt:
            pass
