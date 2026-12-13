import json
from pathlib import Path
from signal_atlas.domain import digest, ts, implementation_digest
from signal_atlas.engine import ResearchEngine


async def replay(path, settings, store, label="main"):
    content = Path(path).read_text(encoding="utf-8-sig")
    records = [json.loads(line) for line in content.splitlines() if line.strip()]
    # A strict capture has receipt timestamps. No silently synthesized publication/receipt delays.
    for r in records:
        ts(r["data"]["received_at"])
    def available(r):
        data = r["data"]
        return max(ts(data["received_at"]), ts(data["verified_at"])) if data.get("verified_at") else ts(data["received_at"])
    records.sort(key=available)
    code_sha = implementation_digest()
    run_id = digest(["replay-v1", code_sha, digest(records), settings.research_config(), label])
    if not store.start_run(run_id, "replay", settings.research_config()):
        existing = next(r for r in store.runs() if r.id == run_id)
        if existing.status != "complete":
            raise RuntimeError("Run is incomplete; preserved for audit. Use a distinct --label to retry.")
        return existing.report
    engine = ResearchEngine(settings, store, run_id)
    try:
        for r in records:
            await engine.ingest(r)
        if engine.last_at:
            engine.advance(engine.last_at)
        report = engine.report()
        report["dataset_sha256"] = digest(records)
        report["implementation_sha256"] = code_sha
        report["receipt_latency"] = "recorded; no inferred historical receipts"
        store.finish_run(run_id, report)
        return report
    except Exception:
        store.finish_run(run_id, engine.report(), status="failed")
        raise
