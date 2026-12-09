"""Check how Resync reads one estimate PDF, without the web app.

Use it on the redacted real estimates before a demo:

    python scripts/check_estimate.py ../private_estimates/contractor.pdf
    python scripts/check_estimate.py ../private_estimates/adjuster.pdf --source adjuster --mode ai

Prints the reading method, every line item read, the totals cross-check and
warnings. With --mode ai or auto the PDF is sent to the Anthropic API
(requires ANTHROPIC_API_KEY in the environment). Nothing is written to disk.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from resync.envfile import load_env_file  # noqa: E402

load_env_file()

from resync.ai.client import AIError, ai_available, model_name  # noqa: E402
from resync.compare import read_document  # noqa: E402
from resync.extraction import ExtractionError  # noqa: E402
from resync.money import usd  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf", type=Path)
    ap.add_argument("--source", choices=["contractor", "adjuster"], default="contractor")
    ap.add_argument("--mode", choices=["auto", "standard", "ai"], default="auto")
    args = ap.parse_args()

    print(f"AI available: {ai_available()} ({model_name()})")
    start = time.monotonic()
    try:
        doc = read_document(args.pdf.read_bytes(), args.source, args.mode)
    except (ExtractionError, AIError) as exc:
        print(f"ERROR [{exc.code}]: {exc.message}")
        return 1
    elapsed = time.monotonic() - start

    print(f"Read by: {doc.method}  |  pages: {doc.page_count}  |  items: {len(doc.items)}  |  {elapsed:.1f}s\n")
    for i in doc.items:
        qty = f"{i.quantity}" if i.quantity is not None else "-"
        price = usd(i.unit_price) if i.unit_price is not None else "-"
        total = usd(i.effective_total) if i.effective_total is not None else "-"
        print(f"{i.id:>4} p{i.page:<3} {(i.room or '')[:14]:<14} {i.description[:52]:<52} "
              f"{qty:>9} {i.unit or '':<3} {price:>11} {total:>12}")
        for n in i.notes:
            print(f"{'':>10}note: {n}")
    print(f"\nSum of items read: {usd(doc.items_total)}")
    print(f"Printed total:     {usd(doc.stated_total) if doc.stated_total is not None else 'not found'}")
    for w in doc.warnings:
        print(f"WARNING: {w}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
