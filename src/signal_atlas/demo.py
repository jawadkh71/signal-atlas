"""Replay invented prices and a fictional earnings release."""
import argparse
import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from .config import Settings
from .memory import MemoryAudit
from .replay import replay

def synthetic_records():
    start = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)

    def stamp(seconds):
        return (start + timedelta(seconds=seconds)).isoformat()

    def quote(second, mid):
        return {"kind": "quote", "data": {"asset": "DEMO", "source": "synthetic",
            "timestamp": stamp(second), "received_at": stamp(second),
            "bid": mid - .01, "ask": mid + .01, "bid_size": 100000,
            "ask_size": 100000, "trade_volume": 100000, "market": "24/7",
            "halted": False, "feed": "synthetic"}}

    return [
        quote(-1, 100),
        {"kind": "event", "data": {"event_id": "demo-earnings", "source": "synthetic",
            "url": "https://example.invalid/demo-earnings", "title": "Fictional company earnings",
            "published_at": stamp(0), "received_at": stamp(1), "verified_at": stamp(2),
            "verification": "synthetic", "event_type": "earnings", "subject_key": "demo",
            "affected_assets": ["DEMO"], "facts": {"eps_actual": 2, "eps_consensus": 1,
                "revenue_actual": 200, "revenue_consensus": 100, "eps_unit": "USD/share",
                "revenue_unit": "USD", "consensus_asof": stamp(-60)}}},
        quote(59, 100.03), quote(61, 100.04), quote(62, 100.05),
        quote(63, 100.12), quote(241, 100.10), quote(242, 100.10),
    ]

def run(path=None):
    settings, audit = Settings(), MemoryAudit()
    if path is not None:
        return asyncio.run(replay(path, settings, audit))
    # Synthetic venue assumptions exercise a complete paper entry/exit.
    settings = Settings(minimum_commission=.01, commission_per_share=.001)
    with TemporaryDirectory() as temp:
        fixture = Path(temp) / "synthetic.ndjson"
        fixture.write_text("\n".join(map(json.dumps, synthetic_records())), encoding="utf-8")
        return asyncio.run(replay(fixture, settings, audit))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, nargs="?", help="optional local NDJSON input")
    args = parser.parse_args()
    print(json.dumps(run(args.path), indent=2, sort_keys=True))

if __name__ == "__main__":
    main()
