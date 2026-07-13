"""Step 1b — Metadata extraction for Website / Android / iOS inventories.

Websites and the Play Store are crawled with Scrapy (see fetcher.py, which
falls back to requests when Scrapy is unavailable) and parsed with
BeautifulSoup; iOS metadata comes from Apple's public iTunes Lookup API.
"""

import json
import re

from bs4 import BeautifulSoup

from .fetcher import fetch_pages
from .util import fetch, normalize_domain, registrable_domain

HTML_CAP = 2_000_000  # bytes of homepage HTML to download


def scrape_website(domain: str) -> dict:
    domain = normalize_domain(domain)
    meta = {"domain": domain, "url": None, "https": False, "html": ""}
    # Some CDNs answer bare domains with empty 202/challenge bodies — crawl the
    # variants in one Scrapy batch and prefer a response carrying a real document.
    candidates = [f"https://{domain}/", f"https://www.{domain}/", f"http://{domain}/"]
    pages, engine = fetch_pages(candidates)
    meta["fetcher"] = engine
    resp = None
    for url in candidates:
        page = pages.get(url)
        if page is not None and page.status_code == 200 and len(page.text) > 500:
            resp = page
            break
        if resp is None and page is not None and page.status_code < 400:
            resp = page  # keep best-effort fallback
    if resp is None or resp.status_code >= 400 or len(resp.text) <= 500:
        meta["error"] = "homepage unreachable or empty (possible bot protection)"
        if resp is not None:
            meta["url"] = resp.url
            meta["https"] = resp.url.startswith("https://")
        return meta
    meta["url"] = resp.url
    meta["https"] = resp.url.startswith("https://")

    html = resp.text
    meta["html"] = html
    soup = BeautifulSoup(html, "html.parser")

    meta["title"] = (soup.title.get_text(strip=True) if soup.title else "") or _og(soup, "og:title")
    desc = soup.find("meta", attrs={"name": "description"})
    meta["description"] = (desc.get("content", "").strip() if desc else "") or _og(soup, "og:description")

    # Structured metadata (JSON-LD) and publisher hints
    ld_types, publisher = [], ""
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
        except (ValueError, TypeError):
            continue
        for node in data if isinstance(data, list) else [data]:
            if isinstance(node, dict):
                ld_types.append(str(node.get("@type", "")))
                pub = node.get("publisher")
                if isinstance(pub, dict) and pub.get("name"):
                    publisher = pub["name"]
    meta["structured_types"] = [t for t in ld_types if t]
    author = soup.find("meta", attrs={"name": "author"})
    meta["publisher"] = publisher or _og(soup, "og:site_name") or (author.get("content", "") if author else "")

    # Visible text sample for classification
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))
    meta["content_sample"] = text[:3000]
    return meta


def scrape_android(bundle_id: str) -> dict:
    meta = {"bundle_id": bundle_id, "store_url": f"https://play.google.com/store/apps/details?id={bundle_id}&hl=en"}
    pages, engine = fetch_pages([meta["store_url"]])
    meta["fetcher"] = engine
    resp = pages.get(meta["store_url"])
    if resp is None or resp.status_code != 200:
        meta["error"] = "Play Store listing unreachable"
        return meta

    html = resp.text
    soup = BeautifulSoup(html, "html.parser")
    meta["title"] = _og(soup, "og:title").replace(" - Apps on Google Play", "")
    meta["description"] = _og(soup, "og:description")

    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
        except (ValueError, TypeError):
            continue
        node = data[0] if isinstance(data, list) and data else data
        if isinstance(node, dict) and node.get("@type") == "SoftwareApplication":
            meta["title"] = node.get("name", meta.get("title", ""))
            meta["description"] = node.get("description", meta.get("description", ""))[:3000]
            meta["category"] = node.get("applicationCategory", "")
            rating = node.get("aggregateRating") or {}
            meta["rating"] = rating.get("ratingValue")
            meta["review_count"] = rating.get("ratingCount")
            author = node.get("author") or {}
            meta["developer"] = author.get("name", "")
            dev_url = author.get("url", "")
            if "play.google.com" not in dev_url:
                meta["developer_website"] = dev_url

    # Downloads badge, e.g. "10M+" / "500,000,000+" rendered near a "Downloads" label
    m = re.search(r'>([\d.,]+[KMB]?\+)</div>\s*(?:<[^>]+>)*\s*Downloads', html)
    if not m:
        m = re.search(r'Downloads[^0-9]{0,80}([\d.,]+[KMB]?\+)', html)
    if m:
        meta["downloads"] = m.group(1)

    meta["icon"] = _og(soup, "og:image")
    m = re.search(r'href="mailto:([^"?]+)"', html)
    if m:
        meta["developer_email"] = m.group(1)
    m = re.search(r"Updated on\s*(?:<[^>]+>)*\s*([A-Z][a-z]{2} \d{1,2}, \d{4})", html)
    if m:
        meta["last_updated"] = m.group(1)

    # Developer website often appears as a plain outbound link
    if not meta.get("developer_website"):
        m = re.search(r'href="(https?://(?!play\.google|google\.com|policies\.google)[^"]+)"[^>]*>\s*(?:<[^>]+>)*\s*(?:Visit website|Website)', html, re.I)
        if m:
            meta["developer_website"] = m.group(1)
    if meta.get("developer_website"):
        meta["developer_domain"] = registrable_domain(meta["developer_website"])
    return meta


def scrape_ios(identifier: str, prefetched: dict | None = None) -> dict:
    """identifier is either a numeric id, 'id123...', or a bundle id."""
    record = prefetched
    if record is None:
        ident = identifier.strip().lstrip("id") if re.match(r"^id?\d+$", identifier.strip()) else identifier.strip()
        param = "id" if ident.isdigit() else "bundleId"
        resp = fetch(f"https://itunes.apple.com/lookup?{param}={ident}&country=us")
        if resp is not None and resp.status_code == 200:
            try:
                results = resp.json().get("results", [])
                record = results[0] if results else None
            except ValueError:
                record = None
    if not record:
        return {"bundle_id": identifier, "error": "App Store lookup failed"}

    meta = {
        "bundle_id": record.get("bundleId", identifier),
        "itunes_id": record.get("trackId"),
        "title": record.get("trackName", ""),
        "developer": record.get("artistName", ""),
        "developer_website": record.get("sellerUrl", ""),
        "description": (record.get("description") or "")[:3000],
        "category": record.get("primaryGenreName", ""),
        "rating": record.get("averageUserRating"),
        "review_count": record.get("userRatingCount"),
        "release_date": record.get("releaseDate", ""),
        "last_updated": (record.get("currentVersionReleaseDate") or "")[:10],
        "icon": record.get("artworkUrl512") or record.get("artworkUrl100", ""),
        "store_url": record.get("trackViewUrl", ""),
    }
    if meta["developer_website"]:
        meta["developer_domain"] = registrable_domain(meta["developer_website"])
    return meta


def search_apps(query: str, limit: int = 8) -> list[dict]:
    """App Intelligence search: bundle ID / iTunes ID direct lookup on both stores,
    or free-text name search via the iTunes Search API (iOS catalog)."""
    q = query.strip()
    results = []

    if re.match(r"^id?\d+$", q) or re.match(r"^[A-Za-z][\w-]*(\.[\w-]+)+$", q):
        android = scrape_android(q) if "." in q else {"error": "not a package name"}
        if not android.get("error"):
            android["platform"] = "Android"
            results.append(android)
        ios = scrape_ios(q)
        if not ios.get("error"):
            ios["platform"] = "iOS"
            results.append(ios)
        if results:
            return results

    resp = fetch(f"https://itunes.apple.com/search?term={q}&entity=software&limit={limit}&country=us")
    if resp is not None and resp.status_code == 200:
        try:
            for record in resp.json().get("results", []):
                meta = scrape_ios(record.get("bundleId", ""), prefetched=record)
                meta["platform"] = "iOS"
                results.append(meta)
        except ValueError:
            pass
    return results


def _og(soup: BeautifulSoup, prop: str) -> str:
    tag = soup.find("meta", attrs={"property": prop})
    return tag.get("content", "").strip() if tag else ""
