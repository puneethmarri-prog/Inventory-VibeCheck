"""Step 3 — AI Trust / Hygiene Score (spoofing & anomaly detection).

Signals are collected deterministically (homepage ad-tech scan, RDAP domain
age, store metadata vs monetization). The final risk assessment is produced by
Claude when configured; otherwise a transparent rule-based score is used.
"""

import datetime
import json
import re

from . import llm
from .util import fetch

AD_SCRIPT_PATTERNS = {
    "googletag/gpt": r"googletagservices\.com|securepubads\.g\.doubleclick|gpt\.js",
    "adsense": r"adsbygoogle",
    "prebid": r"prebid",
    "amazon-tam": r"amazon-adsystem|apstag",
    "criteo": r"criteo",
    "taboola": r"taboola",
    "outbrain": r"outbrain",
    "index-exchange": r"casalemedia|indexww",
    "magnite": r"rubiconproject",
}
VIDEO_PATTERNS = r"jwplayer|video\.js|videojs|vast|ima3|imasdk|brightcove"
AD_SLOT_PATTERNS = r'data-ad-slot|data-ad-unit|id="[^"]*\bad[-_][^"]*"|class="[^"]*\bad-slot[^"]*"'

RISK_SCHEMA = {
    "type": "object",
    "properties": {
        "trust_score": {"type": "integer"},
        "risk_level": {"type": "string", "enum": ["Low", "Medium", "High"]},
        "confidence": {"type": "number"},
        "anomalies": {"type": "array", "items": {"type": "string"}},
        "reason": {"type": "string"},
        "recommendation": {"type": "string"},
    },
    "required": ["trust_score", "risk_level", "confidence", "anomalies", "reason", "recommendation"],
    "additionalProperties": False,
}


def domain_age(domain: str) -> str:
    """Registration date via RDAP (free, JSON). Returns ISO date or ''."""
    resp = fetch(f"https://rdap.org/domain/{domain}", timeout=10)
    if resp is None or resp.status_code != 200:
        return ""
    try:
        for event in resp.json().get("events", []):
            if event.get("eventAction") == "registration":
                return event.get("eventDate", "")[:10]
    except ValueError:
        pass
    return ""


def scan_website_ads(html: str) -> dict:
    """Static homepage scan approximating ad-request / ad-slot / video signals."""
    detected = [name for name, pat in AD_SCRIPT_PATTERNS.items() if re.search(pat, html, re.I)]
    ad_requests = sum(len(re.findall(pat, html, re.I)) for pat in AD_SCRIPT_PATTERNS.values())
    ad_slots = len(re.findall(AD_SLOT_PATTERNS, html, re.I))
    video_hits = len(re.findall(VIDEO_PATTERNS, html, re.I))
    refresh = bool(re.search(r"refresh(?:Interval|Rate|Ads)|setRefresh|pubads\(\)\.refresh", html, re.I))
    return {
        "ad_tech_detected": detected,
        "ad_requests": ad_requests,
        "ad_slots": ad_slots,
        "video_inventory": "high" if video_hits > 20 else "present" if video_hits else "none",
        "refresh_detected": refresh,
    }


def collect_signals(inventory_type: str, meta: dict, ads: dict, ssp_results: list[dict], overall: str) -> dict:
    signals = {
        "ads_txt": ads["found"] if inventory_type == "Website" else None,
        "app_ads_txt": ads["found"] if inventory_type != "Website" else None,
        "sellers_json": any(r["verification"] == "Verified" for r in ssp_results),
        "downloads": meta.get("downloads") or 0,
        "ratings": meta.get("rating") or 0,
        "review_count": meta.get("review_count") or 0,
        "domain_age": "",
        "https": bool(meta.get("https")),
        "ad_requests": 0,
        "ad_slots": 0,
        "video_inventory": "",
        "refresh_detected": False,
        "ads_txt_entry_count": len(ads["entries"]),
        "ssp_verified": sum(1 for r in ssp_results if r["verification"] == "Verified"),
        "ssp_not_verified": sum(1 for r in ssp_results if r["verification"] == "Not Verified"),
        "ssp_unverifiable": sum(1 for r in ssp_results if r["verification"] == "Unable to Verify"),
        "direct_entries": sum(1 for e in ads["entries"] if e["relationship"] == "DIRECT"),
        "reseller_entries": sum(1 for e in ads["entries"] if e["relationship"] == "RESELLER"),
        "overall_verification": overall,
    }
    if inventory_type == "Website":
        signals["domain_age"] = domain_age(meta.get("domain", ""))
        signals.update(scan_website_ads(meta.get("html", "")))
    else:
        signals["app_release_date"] = meta.get("release_date", "")
    return signals


def rule_based_assessment(inventory_type: str, signals: dict, meta: dict) -> dict:
    score, anomalies = 100, []

    has_ads_file = signals["ads_txt"] if inventory_type == "Website" else signals["app_ads_txt"]
    label = "ads.txt" if inventory_type == "Website" else "app-ads.txt"
    if not has_ads_file:
        score -= 35
        anomalies.append(f"Missing {label}")
    else:
        if signals["ssp_not_verified"] > 0:
            share = signals["ssp_not_verified"] / max(signals["ssp_not_verified"] + signals["ssp_verified"], 1)
            score -= int(10 + 30 * share)
            anomalies.append(
                f"sellers.json mismatch: {signals['ssp_not_verified']} SSP entr"
                f"{'y' if signals['ssp_not_verified'] == 1 else 'ies'} could not be matched to a seller account"
            )
        if signals["direct_entries"] == 0 and signals["reseller_entries"] > 0:
            score -= 10
            anomalies.append("Only RESELLER entries declared — no DIRECT relationships")
        if signals["ads_txt_entry_count"] > 800:
            score -= 5
            anomalies.append(f"Unusually large {label} ({signals['ads_txt_entry_count']} entries)")

    if inventory_type == "Website":
        if not signals["https"]:
            score -= 15
            anomalies.append("Homepage not served over HTTPS")
        if signals["ad_requests"] > 40:
            score -= 10
            anomalies.append(f"Excessive ad-tech references on homepage ({signals['ad_requests']})")
        if signals["video_inventory"] == "high":
            score -= 5
            anomalies.append("Abnormally high video inventory signals for a display-first page")
        if signals["refresh_detected"]:
            score -= 5
            anomalies.append("Ad refresh behaviour detected")
        age = signals.get("domain_age", "")
        if age:
            try:
                registered = datetime.date.fromisoformat(age)
                if (datetime.date.today() - registered).days < 365:
                    score -= 15
                    anomalies.append(f"Domain registered recently ({age})")
            except ValueError:
                pass
    else:
        downloads = str(signals.get("downloads") or "")
        low_downloads = bool(re.match(r"^[\d,.]+\+?$", downloads)) and _to_number(downloads) < 10_000
        if low_downloads and signals["ads_txt_entry_count"] > 100:
            score -= 20
            anomalies.append("Very low downloads but a large monetization footprint")
        if not signals.get("review_count"):
            score -= 5
            anomalies.append("No user reviews found")
        release = signals.get("app_release_date", "")
        if release and release[:4].isdigit() and int(release[:4]) >= datetime.date.today().year and signals["ads_txt_entry_count"] > 50:
            score -= 10
            anomalies.append("New app already generating a large monetization footprint")

    if meta.get("error"):
        score -= 20
        anomalies.append(f"Metadata collection issue: {meta['error']}")

    score = max(0, min(100, score))
    risk = "Low" if score >= 75 else "Medium" if score >= 45 else "High"
    action = {
        "Low": "Approve inventory; routine periodic re-verification.",
        "Medium": "Approve with monitoring; investigate flagged anomalies before scaling spend.",
        "High": "Block or manually review before transacting; strong spoofing/mislabeling indicators.",
    }[risk]
    return {
        "trust_score": score,
        "risk_level": risk,
        "confidence": 0.6,
        "anomalies": anomalies,
        "reason": "; ".join(anomalies) if anomalies else "No significant anomalies detected by rule-based checks.",
        "recommendation": action,
        "method": "rules",
    }


def assess(inventory_type: str, signals: dict, meta: dict, classification: dict) -> dict:
    baseline = rule_based_assessment(inventory_type, signals, meta)

    payload = {k: v for k, v in signals.items() if k != "html"}
    result = llm.structured_completion(
        "You are an ad-fraud analyst scoring publisher inventory for spoofing risk.\n"
        "Evaluate the signals below and return a trust score (0-100, higher = more "
        "trustworthy), risk level, confidence (0-1), a list of detected anomalies, "
        "brief reasoning, and a recommended action for a DSP/buyer.\n\n"
        f"Inventory type: {inventory_type}\n"
        f"Publisher: {meta.get('title') or meta.get('domain') or meta.get('bundle_id')}\n"
        f"Classification: {classification.get('primary_iab_category')}\n"
        f"Rule-based baseline (for reference): {baseline['trust_score']} ({baseline['risk_level']})\n"
        f"Signals:\n{json.dumps(payload, indent=2, default=str)}",
        schema=RISK_SCHEMA,
    )
    if result:
        result["trust_score"] = max(0, min(100, int(result["trust_score"])))
        result["method"] = "llm"
        return result
    return baseline


def _to_number(text: str) -> float:
    text = text.replace(",", "").rstrip("+")
    mult = {"K": 1e3, "M": 1e6, "B": 1e9}.get(text[-1:].upper(), 1)
    try:
        return float(text.rstrip("KMBkmb")) * mult
    except ValueError:
        return 0.0
