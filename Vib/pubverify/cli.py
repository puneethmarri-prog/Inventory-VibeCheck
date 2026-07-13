"""Batch CLI: CSV in -> enriched CSV + JSON report out.

Usage:
    python -m pubverify.cli sample_input.csv --out output
"""

import argparse
import csv
import json
import sys
import time
from pathlib import Path

from . import llm, pipeline

CSV_COLUMNS = [
    "identifier", "inventory_type", "publisher_name", "developer", "developer_domain",
    "store_category", "primary_iab_category", "secondary_iab_categories",
    "classification_confidence", "classification_keywords",
    "verification_status", "ads_txt_status", "ads_txt_url",
    "trust_score", "risk_level", "confidence",
    "ssp_count", "ssp_verified", "anomalies", "reason", "recommendation",
]


def flatten(report: dict) -> dict:
    ssps = report.get("ssps", [])
    return {
        **{k: report.get(k, "") for k in CSV_COLUMNS if k not in
           ("secondary_iab_categories", "classification_keywords", "ssp_count", "ssp_verified", "anomalies")},
        "secondary_iab_categories": "; ".join(report.get("secondary_iab_categories", [])),
        "classification_keywords": "; ".join(report.get("classification_keywords", []) or []),
        "ssp_count": len(ssps),
        "ssp_verified": sum(1 for s in ssps if s["verification"] == "Verified"),
        "anomalies": "; ".join(report.get("anomalies", [])),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AI Publisher Verification & Intelligence pipeline")
    parser.add_argument("input_csv", help="CSV with Domain / Android Bundle ID / iOS Bundle ID / App Name columns")
    parser.add_argument("--out", default="output", help="Output directory (default: output)")
    parser.add_argument("--max-ssps", type=int, default=20, help="Max distinct SSP sellers.json files fetched per publisher")
    args = parser.parse_args(argv)

    with open(args.input_csv, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    jobs = pipeline.rows_to_jobs(rows)
    if not jobs:
        print("No identifiers found in input CSV.", file=sys.stderr)
        return 1

    mode = "Claude API (claude-opus-4-8)" if llm.llm_available() else "heuristic fallback (set ANTHROPIC_API_KEY for AI classification/risk analysis)"
    print(f"Processing {len(jobs)} identifier(s) — AI steps: {mode}\n")

    reports = []
    for i, (identifier, app_name) in enumerate(jobs, 1):
        start = time.time()
        print(f"[{i}/{len(jobs)}] {identifier} ... ", end="", flush=True)
        try:
            report = pipeline.process(identifier, app_name, max_ssps=args.max_ssps)
        except Exception as exc:  # keep the batch going
            report = pipeline._error_report(identifier, f"Pipeline error: {exc}")
        reports.append(report)
        print(f"{report['inventory_type']} | {report['verification_status']} | "
              f"trust={report['trust_score']} ({report['risk_level']}) "
              f"[{time.time() - start:.1f}s]")

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "report.json"
    csv_path = out_dir / "report.csv"

    json_path.write_text(json.dumps(reports, indent=2, default=str), encoding="utf-8")
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(flatten(r) for r in reports)

    print(f"\nWrote {json_path} and {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
