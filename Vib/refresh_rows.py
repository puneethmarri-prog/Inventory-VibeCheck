"""Re-verify the app rows so they pick up the store-category classification fix."""

import sqlite3

from pubverify import db, pipeline

TARGETS = ["com.king.candycrushsaga", "id284882215", "com.spotify.music"]

with sqlite3.connect(db.DB_PATH) as conn:
    for ident in TARGETS:
        conn.execute("DELETE FROM verifications WHERE identifier = ?", (ident,))

for ident in TARGETS:
    report = pipeline.process(ident, max_ssps=6)
    db.save_report(report)
    print(ident, "|", report["primary_iab_category"], "|", report["verification_status"], "| trust", report["trust_score"])
