"""Seed the platform database from the last batch run, plus a fresh live row."""

import json

from pubverify import db, pipeline

db.init()

existing = {r["identifier"] for r in db.all_reports()}

for report in json.load(open("output/report.json", encoding="utf-8")):
    if report["identifier"] not in existing:
        db.save_report(report)
        print("seeded:", report["identifier"])

if "skysports.com" not in existing:
    print("running live: skysports.com ...")
    report = pipeline.process("skysports.com", max_ssps=6)
    db.save_report(report)
    print("seeded: skysports.com |", report["verification_status"], "| trust", report["trust_score"])

print("db rows:", len(db.all_reports()))
