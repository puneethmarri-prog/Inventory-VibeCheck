"""Step 2b — sellers.json verification.

For each SSP referenced in ads.txt/app-ads.txt, download that SSP's
sellers.json and confirm the publisher's seller account exists. sellers.json
files are cached per SSP for the whole batch run; very large files (Google's
is ~100MB) are searched by substring instead of fully parsed.
"""

import json
import re

from .util import fetch

VERIFIED = "Verified"
NOT_VERIFIED = "Not Verified"
UNABLE = "Unable to Verify"

# SSPs whose sellers.json is not at https://<domain>/sellers.json
LOCATION_OVERRIDES = {
    "google.com": "https://storage.googleapis.com/adx-rtb-dictionaries/sellers.json",
    "advertising.com": "https://dragon-advertising.com/sellers.json",
}

FULL_PARSE_CAP = 20_000_000   # parse JSON fully below this size
DOWNLOAD_CAP = 150_000_000

_cache: dict[str, dict] = {}  # ssp_domain -> {"status": ok|missing|error, "ids": set|None, "text": str|None}


def _load_sellers(ssp_domain: str) -> dict:
    if ssp_domain in _cache:
        return _cache[ssp_domain]

    url = LOCATION_OVERRIDES.get(ssp_domain, f"https://{ssp_domain}/sellers.json")
    resp = fetch(url, timeout=25, max_bytes=DOWNLOAD_CAP)
    if resp is None or resp.status_code != 200:
        entry = {"status": "missing" if resp is not None and resp.status_code == 404 else "error"}
    else:
        body = resp.content
        if len(body) <= FULL_PARSE_CAP:
            try:
                data = json.loads(body)
                ids = {str(s.get("seller_id", "")).strip().lower() for s in data.get("sellers", [])}
                entry = {"status": "ok", "ids": ids}
            except ValueError:
                entry = {"status": "error"}
        else:
            # Too big to parse comfortably — keep raw text for substring search.
            entry = {"status": "ok", "ids": None, "text": body.decode("utf-8", errors="ignore")}
    _cache[ssp_domain] = entry
    return entry


def verify_seller(ssp_domain: str, publisher_id: str) -> str:
    entry = _load_sellers(ssp_domain)
    if entry["status"] != "ok":
        return UNABLE
    pid = publisher_id.strip().lower()
    if entry.get("ids") is not None:
        return VERIFIED if pid in entry["ids"] else NOT_VERIFIED
    pattern = re.compile(r'"seller_id"\s*:\s*"?' + re.escape(publisher_id.strip()) + r'"?\s*[,}]', re.I)
    return VERIFIED if pattern.search(entry["text"]) else NOT_VERIFIED


def verify_entries(entries: list[dict], max_ssps: int = 20) -> tuple[list[dict], str]:
    """Verify unique (ssp, publisher_id) pairs; returns (ssp results, overall status).

    max_ssps caps how many distinct SSP domains are fetched per publisher to keep
    prototype runtime bounded; skipped SSPs are reported as Unable to Verify.
    """
    if not entries:
        return [], "Missing ads.txt/app-ads.txt"

    seen_pairs, checked_domains, results = set(), set(), []
    for e in entries:
        pair = (e["ssp_domain"], e["publisher_id"])
        if pair in seen_pairs:
            continue
        seen_pairs.add(pair)
        if e["ssp_domain"] not in checked_domains and len(checked_domains) >= max_ssps:
            status = UNABLE
        else:
            checked_domains.add(e["ssp_domain"])
            status = verify_seller(e["ssp_domain"], e["publisher_id"])
        results.append({
            "name": e["ssp_domain"],
            "publisher_id": e["publisher_id"],
            "relationship": e["relationship"],
            "verification": status,
        })

    decided = [r for r in results if r["verification"] != UNABLE]
    verified = [r for r in decided if r["verification"] == VERIFIED]
    if not decided:
        overall = "Unable to Verify"
    elif len(verified) == len(decided):
        overall = "Verified"
    elif verified:
        overall = "Partially Verified"
    else:
        overall = "Not Verified"
    return results, overall
