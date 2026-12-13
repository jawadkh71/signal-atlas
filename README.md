# Signal Atlas

An offline research toolkit for replaying timestamped events and market quotes. It orders records by availability, checks event quality, selects only quotes known at the decision time, and simulates fills under explicit cost and latency assumptions. It cannot place orders.

## Quick start

Use Python 3.12+. From the repository root:

    python -m pip install .
    signal-atlas
    python -m unittest discover -s tests -v

The demo creates one fictional earnings release for the invented asset DEMO and seven invented quotes. The JSON report includes dataset and implementation hashes, event and quote counts, simulated results and assumptions. Replay is offline; dependency installation may require network access.

Pass a local NDJSON file with your own licensed data using `signal-atlas path/to/capture.ndjson`. Each line contains a kind (event or quote) and data; see src/signal_atlas/demo.py for a complete example and domain.py for the schema. Timestamps must include offsets. For other assets or strategies, call replay with an explicit Settings and MemoryAudit; the demo CLI defaults to DEMO and the reaction strategy. The audit store is in memory only.

Synthetic results exercise mechanics, not profitability. This edition includes no real observations, raw archives, live feed adapters, external model calls, service deployments, or broker integrations. Do not use its fill model as a broker reconstruction or rely on it for investment decisions.

Project source and synthetic demo: MIT. Dependencies retain their own licenses.
