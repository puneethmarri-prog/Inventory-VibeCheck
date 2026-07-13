"""Step 2a — ads.txt / app-ads.txt retrieval and parsing (IAB spec)."""

from .util import fetch, normalize_domain


def fetch_ads_txt(domain: str, app: bool = False) -> dict:
    """Returns {url, found, entries: [{ssp_domain, publisher_id, relationship, cert_id}]}"""
    domain = normalize_domain(domain)
    filename = "app-ads.txt" if app else "ads.txt"
    result = {"domain": domain, "url": None, "found": False, "entries": [], "variables": {}}

    for scheme in ("https", "http"):
        url = f"{scheme}://{domain}/{filename}"
        resp = fetch(url, max_bytes=5_000_000)
        if resp is None:
            continue
        content_type = resp.headers.get("Content-Type", "")
        if resp.status_code == 200 and "html" not in content_type.lower():
            result["url"], result["found"] = resp.url, True
            _parse(resp.text, result)
            return result
        # Some sites serve ads.txt as text/html but with valid content
        if resp.status_code == 200 and _plausible(resp.text):
            result["url"], result["found"] = resp.url, True
            _parse(resp.text, result)
            return result
    return result


def _plausible(text: str) -> bool:
    head = text[:2000].lower()
    return "<html" not in head and ("direct" in head or "reseller" in head)


def _parse(text: str, result: dict) -> None:
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if "=" in line and "," not in line:  # variables: contact=, subdomain=, ownerdomain=
            key, _, value = line.partition("=")
            result["variables"].setdefault(key.strip().lower(), value.strip())
            continue
        fields = [f.strip() for f in line.split(",")]
        if len(fields) < 3:
            continue
        relationship = fields[2].upper()
        if relationship not in ("DIRECT", "RESELLER"):
            continue
        result["entries"].append({
            "ssp_domain": normalize_domain(fields[0]),
            "publisher_id": fields[1],
            "relationship": relationship,
            "cert_id": fields[3] if len(fields) > 3 else "",
        })
