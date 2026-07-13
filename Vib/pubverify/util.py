"""Shared HTTP session, domain helpers, and simple caching."""

import re
from urllib.parse import urlparse

import requests

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 pubverify/0.1"
)

DEFAULT_TIMEOUT = 15

# TLDs used for domain-vs-bundle heuristics (not exhaustive; probing covers the rest)
COMMON_TLDS = {
    "com", "net", "org", "io", "co", "app", "dev", "ai", "tv", "me", "info",
    "biz", "us", "uk", "de", "fr", "es", "it", "nl", "in", "jp", "cn", "br",
    "ru", "au", "ca", "gg", "gov", "edu", "news", "media", "games", "xyz",
}

# Second-level registries where the registrable domain has 3 labels
SECOND_LEVEL = {"co.uk", "com.au", "co.jp", "com.br", "co.in", "com.mx", "co.nz", "org.uk"}


def make_session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"})
    return s


SESSION = make_session()


def fetch(url: str, timeout: int = DEFAULT_TIMEOUT, max_bytes: int | None = None) -> requests.Response | None:
    """GET with sane defaults; returns None on any network failure."""
    try:
        resp = SESSION.get(url, timeout=timeout, allow_redirects=True, stream=max_bytes is not None)
        if max_bytes is not None:
            content = b""
            for chunk in resp.iter_content(chunk_size=65536):
                content += chunk
                if len(content) >= max_bytes:
                    break
            resp._content = content
        return resp
    except requests.RequestException:
        return None


def normalize_domain(value: str) -> str:
    """Strip scheme/path/www from a domain-ish string."""
    value = value.strip().lower()
    if "://" not in value:
        value = "http://" + value
    host = urlparse(value).netloc.split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    return host


def registrable_domain(host: str) -> str:
    """Best-effort eTLD+1 (e.g. news.bbc.co.uk -> bbc.co.uk)."""
    host = normalize_domain(host)
    parts = host.split(".")
    if len(parts) <= 2:
        return host
    if ".".join(parts[-2:]) in SECOND_LEVEL:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


DOMAIN_RE = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$")


def looks_like_domain(value: str) -> bool:
    v = normalize_domain(value)
    if not DOMAIN_RE.match(v):
        return False
    parts = v.split(".")
    # Reverse-DNS smell: "com.duolingo" starts with a TLD but doesn't end in one —
    # that's an app bundle, not a domain.
    if parts[0] in COMMON_TLDS and parts[-1] not in COMMON_TLDS:
        return False
    return parts[-1] in COMMON_TLDS or len(parts) == 2


def looks_like_bundle(value: str) -> bool:
    """Reverse-DNS style bundle id, e.g. com.spotify.music."""
    v = value.strip().lower()
    if not re.match(r"^[a-z][a-z0-9_]*(\.[a-z0-9_]+)+$", v):
        return False
    return v.split(".")[0] in COMMON_TLDS
