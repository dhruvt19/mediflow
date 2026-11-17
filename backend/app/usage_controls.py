"""Trusted local operator commands; never an HTTP reconciliation endpoint."""

from __future__ import annotations

import argparse
import json

from app.core.config import get_settings
from app.core.traffic import TrafficControls, TrafficUnavailable, get_traffic_controls


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("initialize", "status", "reconcile"))
    parser.add_argument("--lease-id")
    parser.add_argument("--confirm-provider-terminal", action="store_true")
    args = parser.parse_args()
    if args.action == "reconcile" and not (args.lease_id and args.confirm_provider_terminal):
        parser.error(
            "Reconciliation requires a lease ID and independent provider termination confirmation."
        )
    try:
        controls = (
            TrafficControls(get_settings(), initialize=True)
            if args.action == "initialize"
            else get_traffic_controls()
        )
        if controls is None:
            print(json.dumps({"enabled": False}))
            return 1
        if args.action == "reconcile":
            controls.reconcile(args.lease_id, provider_confirmed_terminal=True)
        with controls.transaction() as db:
            # Random lease IDs are operational handles, not user or patient IDs.
            leases = db.execute("SELECT id,expires,uncertain FROM leases").fetchall()
        print(
            json.dumps(
                {
                    "enabled": True,
                    "leases": [
                        {"lease_id": row[0], "expires_utc_epoch": row[1], "uncertain": bool(row[2])}
                        for row in leases
                    ],
                }
            )
        )
        return 0
    except TrafficUnavailable:
        print(json.dumps({"error_code": "usage_controls_unavailable"}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
