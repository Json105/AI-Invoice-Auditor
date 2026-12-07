#!/usr/bin/env python3
"""On-demand live smoke test for OpenRouter free model (openrouter/free) invoice recognition."""

import json
import sys
import tempfile
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.auditor import InvoiceAuditor
from src.extractors.openrouter_extractor import OpenRouterExtractor
from src.services.env_loader import load_env_file


def main() -> int:
    load_env_file()
    samples = [
        PROJECT_ROOT / "sample_data" / "sample_b2b_invoice.png",
        PROJECT_ROOT / "sample_data" / "sample_thsr_ticket.png",
        PROJECT_ROOT / "sample_data" / "sample_taxi_receipt.png",
    ]

    extractor = OpenRouterExtractor(model="openrouter/free", enable_fallback=True)
    if not extractor.api_key:
        print("ERROR: OPENROUTER_API_KEY is not configured in environment or .env", file=sys.stderr)
        return 2

    failures = 0
    with tempfile.TemporaryDirectory() as tmpdir:
        auditor = InvoiceAuditor(db_path=Path(tmpdir) / "live_openrouter_smoke.db")
        for sample_path in samples:
            if not sample_path.exists():
                print(f"SKIP missing sample: {sample_path}", file=sys.stderr)
                continue
            t0 = time.perf_counter()
            try:
                inv = extractor.extract(sample_path)
                report = auditor.audit(inv, file_path=str(sample_path))
                elapsed = round(time.perf_counter() - t0, 2)
                print(
                    json.dumps(
                        {
                            "file": sample_path.name,
                            "status": "OK",
                            "used_model": extractor.last_used_model,
                            "latency_sec": elapsed,
                            "document_type": str(
                                inv.document_type.value
                                if hasattr(inv.document_type, "value")
                                else inv.document_type
                            ),
                            "invoice_number": inv.invoice_number,
                            "currency": inv.currency,
                            "total_amount": inv.total_amount,
                            "audit_status": report.status.value,
                        },
                        ensure_ascii=False,
                    )
                )
            except Exception as exc:
                failures += 1
                elapsed = round(time.perf_counter() - t0, 2)
                print(
                    json.dumps(
                        {
                            "file": sample_path.name,
                            "status": "ERROR",
                            "latency_sec": elapsed,
                            "error": str(exc)[:300],
                        },
                        ensure_ascii=False,
                    ),
                    file=sys.stderr,
                )

    return 1 if failures > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
