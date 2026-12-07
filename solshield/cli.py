"""CLI entrypoint for SolShield (`python3 -m solshield <cmd>`)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from .decentralization import fetch_mainnet_snapshot
from .rpc_router import CensorshipResistantRouter


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="solshield",
        description="Solana Decentralization Telemetry, Nakamoto Monitor & Censorship-Resistant Multi-RPC Router",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    psnap = sub.add_parser("snapshot", help="Fetch live Solana Mainnet-Beta Nakamoto + Multi-RPC snapshot")
    psnap.add_argument("--out", default="", help="Optional JSON file path to write snapshot")

    proute = sub.add_parser("route", help="Probe independent Solana RPC endpoints for slot-skew & censorship divergence")
    proute.add_argument("--commitment", default="confirmed", choices=["processed", "confirmed", "finalized"])

    prebal = sub.add_parser("rebalance", help="List top outside-superminority validators to increase Nakamoto coefficient")
    prebal.add_argument("--limit", "-n", type=int, default=10)

    args = parser.parse_args(argv)
    if args.cmd == "route":
        res = CensorshipResistantRouter().probe_endpoints(commitment=args.commitment)
        print(json.dumps(res, indent=2))
        return 0 if res.get("ok") else 1

    snap = fetch_mainnet_snapshot()
    if args.cmd == "rebalance":
        out = {
            "ok": snap.get("ok"),
            "epoch": snap.get("epoch"),
            "nakamoto_coefficient": (snap.get("metrics") or {}).get("nakamoto_coefficient"),
            "recommended_validators": (snap.get("recommended_rebalance_validators") or [])[: args.limit],
        }
        print(json.dumps(out, indent=2))
        return 0 if out.get("ok") else 1

    if args.out:
        p = Path(args.out)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(snap, indent=2), encoding="utf-8")
    print(json.dumps({
        "ok": snap.get("ok"),
        "epoch": snap.get("epoch"),
        "slot": snap.get("absolute_slot"),
        "ms": snap.get("ms"),
        "metrics": snap.get("metrics"),
        "healthy_rpcs": (snap.get("rpc_probe") or {}).get("healthy_count"),
        "out": args.out,
    }, indent=2))
    return 0 if snap.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
