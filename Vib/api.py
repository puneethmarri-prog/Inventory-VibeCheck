"""AI Publisher Verification & Intelligence Platform — FastAPI backend.

Serves both the JSON API (under /api) and the single-page web app (from ./web).

Run:  python -m uvicorn api:app --port 8000   →  http://localhost:8000
"""

import csv
import io
import json

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from pubverify import db, fetcher, llm, pipeline, scrape

app = FastAPI(
    title="AI Publisher Verification & Intelligence API",
    description="Validates publishers across Web, Android, and iOS inventories: "
                "metadata extraction, IAB v3.0 classification, ads.txt/app-ads.txt + "
                "sellers.json verification, and an AI trust/hygiene score.",
    version="0.2.0",
)


class VerifyRequest(BaseModel):
    identifiers: list[str]
    app_names: list[str] | None = None
    max_ssps: int = 20


def _run_and_store(identifier: str, app_name: str = "", max_ssps: int = 20) -> dict:
    try:
        report = pipeline.process(identifier, app_name, max_ssps=max_ssps)
    except Exception as exc:
        report = pipeline._error_report(identifier, f"Pipeline error: {exc}")
    report["id"] = db.save_report(report)
    return report


# ---------- verification ----------

@app.post("/api/verify")
def verify(req: VerifyRequest):
    names = req.app_names or [""] * len(req.identifiers)
    return [_run_and_store(i, n, req.max_ssps) for i, n in zip(req.identifiers, names)]


@app.get("/api/verify/one")
def verify_one(identifier: str, app_name: str = "", max_ssps: int = 20):
    return _run_and_store(identifier, app_name, max_ssps)


@app.post("/api/upload")
async def upload_csv(file: UploadFile, max_ssps: int = 10):
    content = (await file.read()).decode("utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(content)))
    jobs = pipeline.rows_to_jobs(rows)
    if not jobs:
        raise HTTPException(400, "No identifiers found in the CSV — expected Domain / "
                                 "Android Bundle ID / iOS Bundle ID columns.")
    return [_run_and_store(i, n, max_ssps) for i, n in jobs]


# ---------- dashboard data ----------

@app.get("/api/stats")
def stats():
    data = db.stats()
    data["ai_mode"] = "claude" if llm.llm_available() else "heuristic"
    data["scraper"] = fetcher.engine_name()
    return data


@app.get("/api/history")
def history(q: str = "", inventory: str = "", risk: str = "", status: str = "",
            sort: str = "created_at", order: str = "desc", page: int = 1, page_size: int = 20):
    return db.list_reports(q, inventory, risk, status, sort, order, page, min(page_size, 200))


@app.get("/api/report/{report_id}")
def report(report_id: int):
    item = db.get_report(report_id)
    if item is None:
        raise HTTPException(404, "Report not found")
    return item


# ---------- app intelligence ----------

@app.get("/api/apps/search")
def apps_search(query: str):
    return scrape.search_apps(query)


# ---------- exports ----------

EXPORT_COLUMNS = [
    "identifier", "inventory_type", "publisher_name", "developer", "developer_domain",
    "verification_status", "ads_txt_status", "primary_iab_category", "secondary_iab_categories",
    "trust_score", "risk_level", "confidence", "anomalies", "recommendation",
]


def _flat(r: dict) -> dict:
    return {
        **{k: r.get(k, "") for k in EXPORT_COLUMNS if k not in ("secondary_iab_categories", "anomalies")},
        "secondary_iab_categories": "; ".join(r.get("secondary_iab_categories", []) or []),
        "anomalies": "; ".join(r.get("anomalies", []) or []),
    }


@app.get("/api/export/{fmt}")
def export(fmt: str):
    reports = db.all_reports()
    if fmt == "json":
        return Response(json.dumps(reports, indent=2, default=str), media_type="application/json",
                        headers={"Content-Disposition": "attachment; filename=verifications.json"})
    if fmt == "csv":
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=EXPORT_COLUMNS)
        writer.writeheader()
        writer.writerows(_flat(r) for r in reports)
        return Response(buf.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": "attachment; filename=verifications.csv"})
    if fmt == "xlsx":
        try:
            from openpyxl import Workbook
        except ImportError:
            raise HTTPException(501, "openpyxl not installed")
        wb = Workbook()
        ws = wb.active
        ws.title = "Verifications"
        ws.append(EXPORT_COLUMNS)
        for r in reports:
            flat = _flat(r)
            ws.append([flat[c] for c in EXPORT_COLUMNS])
        out = io.BytesIO()
        wb.save(out)
        return Response(out.getvalue(),
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": "attachment; filename=verifications.xlsx"})
    raise HTTPException(400, "Format must be one of: csv, json, xlsx (PDF: use the print view)")


@app.get("/api/health")
def health():
    return {"status": "ok"}


# ---------- web app (mounted last so /api routes win) ----------

app.mount("/", StaticFiles(directory="web", html=True), name="web")
