"""SQLite persistence for verification runs (prototype stand-in for PostgreSQL)."""

import datetime
import json
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "pubverify.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS verifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    identifier TEXT NOT NULL,
    inventory_type TEXT,
    publisher_name TEXT,
    developer TEXT,
    verification_status TEXT,
    primary_iab_category TEXT,
    trust_score INTEGER,
    risk_level TEXT,
    report TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_verif_identifier ON verifications (identifier);
CREATE INDEX IF NOT EXISTS idx_verif_created ON verifications (created_at);
"""


def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init() -> None:
    with _conn() as conn:
        conn.executescript(SCHEMA)


def save_report(report: dict) -> int:
    init()
    with _conn() as conn:
        cur = conn.execute(
            "INSERT INTO verifications (identifier, inventory_type, publisher_name, developer,"
            " verification_status, primary_iab_category, trust_score, risk_level, report, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                report.get("identifier", ""),
                report.get("inventory_type", ""),
                report.get("publisher_name", ""),
                report.get("developer", ""),
                report.get("verification_status", ""),
                report.get("primary_iab_category", ""),
                int(report.get("trust_score", 0)),
                report.get("risk_level", ""),
                json.dumps(report, default=str),
                datetime.datetime.now(datetime.timezone.utc).isoformat(),
            ),
        )
        return cur.lastrowid


SORTABLE = {"created_at", "trust_score", "publisher_name", "identifier", "risk_level", "verification_status", "inventory_type"}


def list_reports(q: str = "", inventory: str = "", risk: str = "", status: str = "",
                 sort: str = "created_at", order: str = "desc",
                 page: int = 1, page_size: int = 20) -> dict:
    init()
    where, params = [], []
    if q:
        where.append("(identifier LIKE ? OR publisher_name LIKE ? OR developer LIKE ?)")
        params += [f"%{q}%"] * 3
    for col, val in (("inventory_type", inventory), ("risk_level", risk), ("verification_status", status)):
        if val:
            where.append(f"{col} = ?")
            params.append(val)
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    sort = sort if sort in SORTABLE else "created_at"
    order = "ASC" if order.lower() == "asc" else "DESC"

    with _conn() as conn:
        total = conn.execute(f"SELECT COUNT(*) c FROM verifications {clause}", params).fetchone()["c"]
        rows = conn.execute(
            f"SELECT id, identifier, inventory_type, publisher_name, developer, verification_status,"
            f" primary_iab_category, trust_score, risk_level, created_at, report"
            f" FROM verifications {clause} ORDER BY {sort} {order} LIMIT ? OFFSET ?",
            params + [page_size, (page - 1) * page_size],
        ).fetchall()
    items = []
    for r in rows:
        item = dict(r)
        item["report"] = json.loads(item["report"])
        items.append(item)
    return {"total": total, "page": page, "page_size": page_size, "items": items}


def get_report(report_id: int) -> dict | None:
    init()
    with _conn() as conn:
        row = conn.execute("SELECT * FROM verifications WHERE id = ?", (report_id,)).fetchone()
    if row is None:
        return None
    item = dict(row)
    item["report"] = json.loads(item["report"])
    return item


def all_reports() -> list[dict]:
    init()
    with _conn() as conn:
        rows = conn.execute("SELECT report FROM verifications ORDER BY created_at DESC").fetchall()
    return [json.loads(r["report"]) for r in rows]


def stats() -> dict:
    init()
    with _conn() as conn:
        rows = conn.execute(
            "SELECT inventory_type, verification_status, risk_level, trust_score,"
            " primary_iab_category, report, substr(created_at, 1, 10) AS day FROM verifications"
        ).fetchall()

    total = len(rows)
    by_type, by_status, by_risk, by_iab, by_day, ssp_counts = {}, {}, {}, {}, {}, {}
    trust_sum = 0
    for r in rows:
        by_type[r["inventory_type"]] = by_type.get(r["inventory_type"], 0) + 1
        by_status[r["verification_status"]] = by_status.get(r["verification_status"], 0) + 1
        by_risk[r["risk_level"]] = by_risk.get(r["risk_level"], 0) + 1
        by_iab[r["primary_iab_category"]] = by_iab.get(r["primary_iab_category"], 0) + 1
        by_day[r["day"]] = by_day.get(r["day"], 0) + 1
        trust_sum += r["trust_score"] or 0
        for ssp in json.loads(r["report"]).get("ssps", []):
            ssp_counts[ssp["name"]] = ssp_counts.get(ssp["name"], 0) + 1

    top = lambda d, n: sorted(d.items(), key=lambda kv: -kv[1])[:n]
    return {
        "total": total,
        "verified": by_status.get("Verified", 0),
        "partially_verified": by_status.get("Partially Verified", 0),
        "failed": by_status.get("Not Verified", 0),
        "avg_trust": round(trust_sum / total) if total else 0,
        "high_risk": by_risk.get("High", 0),
        "by_type": by_type,
        "by_status": by_status,
        "by_risk": by_risk,
        "top_iab": top(by_iab, 6),
        "top_ssps": top(ssp_counts, 8),
        "trend": sorted(by_day.items()),
    }
