"""Repeatable end-to-end demo against a RUNNING Resync server.

    python -m resync --port 8000                         # terminal 1
    python scripts/demo_end_to_end.py [out_dir] [--url http://127.0.0.1:8000]

Uploads the two synthetic sample PDFs, prints the summary and ranked gaps,
selects every confirmed contractor-higher item plus the reviewed countertop
item, and saves the comparison report PDF and supplement drafts (PDF + TXT).
It exercises the same HTTP endpoints as the web UI.
"""

from __future__ import annotations

import argparse
from decimal import Decimal
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out_dir", nargs="?", default=str(ROOT / "demo_output"))
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    args = ap.parse_args()
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)

    with httpx.Client(base_url=args.url, timeout=60) as client:
        files = {
            "contractor_pdf": ("contractor.pdf", (ROOT / "samples/sample_contractor_estimate.pdf").read_bytes(), "application/pdf"),
            "adjuster_pdf": ("adjuster.pdf", (ROOT / "samples/sample_adjuster_estimate.pdf").read_bytes(), "application/pdf"),
        }
        r = client.post("/api/compare", files=files)
        r.raise_for_status()
        data = r.json()
        cid, s = data["comparison_id"], data["summary"]
        print(f"1. Compared: contractor ${s['contractor_total']} vs adjuster ${s['adjuster_total']} "
              f"(net {s['net_difference']}); counts {s['counts']}")
        print("2. Ranked contractor-higher gaps:")
        for row in data["rows"]:
            if row["category"] == "contractor_higher":
                print(f"   #{row['rank']:<2} {row['gap']:>8}  {row['contractor']['description']}")

        rep = client.get(f"/api/comparisons/{cid}/report.pdf")
        rep.raise_for_status()
        (out / "comparison_report.pdf").write_bytes(rep.content)

        selections = [
            {"row_id": row["id"], "requested_amount": row["gap"]}
            for row in data["rows"] if row["category"] == "contractor_higher"
        ]
        counter = next(r for r in data["rows"] if "incompatible_units" in r["discrepancy_types"])
        selections.append({
            "row_id": counter["id"], "requested_amount": "54.00", "reviewed": True,
            "note": "Synthetic demo note: countertop measured as 12 LF on site.",
        })
        body = {"selections": selections, "claim_info": {"claim_number": "SAMPLE-0001", "carrier": "Sample Mutual (fictional)"}}
        draft = client.post(f"/api/comparisons/{cid}/supplement", json=body)
        draft.raise_for_status()
        d = draft.json()
        expected = sum(Decimal(x["requested_amount"]) for x in selections)
        assert Decimal(d["total"]) == expected, (d["total"], expected)
        print(f"3. Supplement draft: {d['item_count']} items, server total ${d['total']} (independently summed: ${expected})")

        body["text"] = d["text"]
        for fmt in ("pdf", "txt"):
            resp = client.post(f"/api/comparisons/{cid}/supplement.{fmt}", json=body)
            resp.raise_for_status()
            (out / f"supplement_draft.{fmt}").write_bytes(resp.content)
    print(f"4. Saved comparison_report.pdf, supplement_draft.pdf, supplement_draft.txt to {out}")


if __name__ == "__main__":
    main()
