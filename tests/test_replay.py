import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from signal_atlas.config import Settings
from signal_atlas.demo import run, synthetic_records
from signal_atlas.domain import Quote, ts
from signal_atlas.market import MarketBook
from signal_atlas.memory import MemoryAudit
from signal_atlas.replay import replay

class ReplayTests(unittest.TestCase):
    def test_synthetic_demo(self):
        result = run()
        self.assertEqual(result["counts"]["events"], 1)
        self.assertEqual(result["counts"]["quotes"], 7)
        self.assertEqual(result["counts"]["eligible"], 1)
        self.assertEqual(result["closed_trades"], 1)
        self.assertEqual(result["failed_orders"], 0)
        self.assertFalse(result["live_orders_enabled"])

    def test_replay_sorts_and_is_idempotent(self):
        rows = synthetic_records()
        with tempfile.TemporaryDirectory() as temp:
            fixture = Path(temp) / "case.ndjson"
            fixture.write_text("\n".join(map(json.dumps, reversed(rows))), encoding="utf-8")
            audit = MemoryAudit()
            first = asyncio.run(replay(fixture, Settings(), audit))
            self.assertEqual(first, asyncio.run(replay(fixture, Settings(), audit)))
            self.assertEqual(len(audit.records(first["run_id"], "raw")), len(rows))

    def test_rejects_naive_times(self):
        with self.assertRaisesRegex(ValueError, "Timezone"):
            ts("2026-01-01T12:00:00")

    def test_quote_requires_receipt(self):
        details = synthetic_records()[0]["data"]
        details["received_at"] = "2026-01-01T12:00:00+00:00"
        quote = Quote.model_validate(details)
        book = MarketBook()
        book.add(quote)
        self.assertIsNone(book.asof(quote.asset, quote.timestamp))
        self.assertEqual(book.asof(quote.asset, quote.received_at), quote)
