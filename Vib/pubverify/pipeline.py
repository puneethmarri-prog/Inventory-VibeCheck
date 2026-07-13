"""End-to-end pipeline: identifier -> final verification report (output schema)."""

from . import adstxt, classify, detect, scrape, sellers, trust
from .util import normalize_domain


def process(identifier: str, app_name: str = "", max_ssps: int = 20) -> dict:
    inventory_type, hints = detect.detect_inventory(identifier, app_name)

    # --- Step 1: metadata ---
    if inventory_type == "Website":
        meta = scrape.scrape_website(identifier)
        developer_domain = meta["domain"]
    elif inventory_type == "Android":
        meta = scrape.scrape_android(identifier)
        developer_domain = meta.get("developer_domain", "")
    elif inventory_type == "iOS":
        meta = scrape.scrape_ios(identifier, prefetched=hints.get("itunes"))
        developer_domain = meta.get("developer_domain", "")
    else:
        return _error_report(identifier, "Could not determine inventory type")

    classification = classify.classify_publisher(inventory_type, meta)

    # --- Step 2: ads.txt / app-ads.txt + sellers.json ---
    is_app = inventory_type != "Website"
    if developer_domain:
        ads = adstxt.fetch_ads_txt(developer_domain, app=is_app)
        if is_app and not ads["found"]:
            # Developer sites often redirect to a parent-company domain that
            # hosts the actual app-ads.txt — follow the hop once.
            redirected = _redirect_domain(developer_domain)
            if redirected and redirected != developer_domain:
                retry = adstxt.fetch_ads_txt(redirected, app=True)
                if retry["found"]:
                    ads, developer_domain = retry, redirected
    else:
        ads = {"domain": "", "url": None, "found": False, "entries": [], "variables": {}}
    ssp_results, overall = sellers.verify_entries(ads["entries"], max_ssps=max_ssps)

    # --- Step 3: trust / hygiene ---
    signals = trust.collect_signals(inventory_type, meta, ads, ssp_results, overall)
    assessment = trust.assess(inventory_type, signals, meta, classification)

    verification_status = {
        "Verified": "Verified",
        "Partially Verified": "Partially Verified",
    }.get(overall, "Not Verified")

    return {
        "identifier": identifier,
        "inventory_type": inventory_type,
        "publisher_name": meta.get("title") or app_name or identifier,
        "developer": meta.get("developer") or meta.get("publisher", ""),
        "developer_domain": developer_domain,
        "verification_status": verification_status,
        "ads_txt_status": overall,
        "ads_txt_url": ads.get("url"),
        "store_category": meta.get("category", ""),
        "primary_iab_category": classification["primary_iab_category"],
        "secondary_iab_categories": classification["top_iab_categories"][1:3],
        "classification_confidence": classification["confidence"],
        "classification_keywords": classification["keywords"],
        "classification_reasoning": classification["reasoning"],
        "trust_score": assessment["trust_score"],
        "risk_level": assessment["risk_level"],
        "confidence": assessment["confidence"],
        "signals": {
            "ads_txt": bool(signals["ads_txt"]) if signals["ads_txt"] is not None else None,
            "app_ads_txt": bool(signals["app_ads_txt"]) if signals["app_ads_txt"] is not None else None,
            "sellers_json": signals["sellers_json"],
            "downloads": signals["downloads"],
            "ratings": signals["ratings"],
            "review_count": signals["review_count"],
            "domain_age": signals["domain_age"] or signals.get("app_release_date", ""),
            "https": signals["https"],
            "ad_requests": signals["ad_requests"],
            "ad_slots": signals["ad_slots"],
            "video_inventory": signals["video_inventory"],
            "refresh_detected": signals["refresh_detected"],
        },
        "ssps": ssp_results,
        "anomalies": assessment["anomalies"],
        "reason": assessment["reason"],
        "recommendation": assessment["recommendation"],
        "methods": {"classification": classification.get("method"), "risk": assessment.get("method")},
    }


def _redirect_domain(domain: str) -> str:
    from .util import fetch, registrable_domain
    resp = fetch(f"https://{domain}/", max_bytes=1)
    if resp is None:
        return ""
    return registrable_domain(normalize_domain(resp.url))


def _error_report(identifier: str, message: str) -> dict:
    return {
        "identifier": identifier,
        "inventory_type": "Unknown",
        "publisher_name": identifier,
        "developer": "",
        "developer_domain": "",
        "verification_status": "Not Verified",
        "trust_score": 0,
        "risk_level": "High",
        "confidence": 0.0,
        "signals": {},
        "ssps": [],
        "anomalies": [message],
        "reason": message,
        "recommendation": "Manual review required.",
    }


def detect_columns(headers: list[str]) -> dict:
    """Map flexible CSV headers to roles."""
    mapping = {}
    for h in headers:
        key = h.strip().lower().replace(" ", "_")
        if key in ("domain", "website"):
            mapping[h] = "domain"
        elif "android" in key:
            mapping[h] = "android"
        elif "ios" in key or "itunes" in key or "apple" in key:
            mapping[h] = "ios"
        elif "bundle" in key or key in ("identifier", "id", "publisher"):
            mapping[h] = "identifier"
        elif "name" in key:
            mapping[h] = "app_name"
    return mapping


def rows_to_jobs(rows: list[dict]) -> list[tuple[str, str]]:
    """Flatten CSV rows into (identifier, app_name) jobs."""
    if not rows:
        return []
    mapping = detect_columns(list(rows[0].keys()))
    jobs = []
    for row in rows:
        name = next((row[h] for h, role in mapping.items() if role == "app_name" and row.get(h)), "")
        found = False
        for header, role in mapping.items():
            value = (row.get(header) or "").strip()
            if value and role in ("domain", "android", "ios", "identifier"):
                jobs.append((value, name))
                found = True
        if not found:  # no recognized columns — take first non-empty cell
            for value in row.values():
                if value and value.strip():
                    jobs.append((value.strip(), name))
                    break
    return jobs
