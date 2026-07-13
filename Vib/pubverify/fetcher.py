"""Page-fetch layer: Scrapy crawler subprocess with a requests fallback.

`fetch_pages(urls)` returns ({url: Page | None}, engine_used). Scrapy is the
primary engine (per the platform spec); if it is unavailable or the crawl
fails, the plain requests session from util.py takes over transparently.
"""

import json
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from importlib.util import find_spec
from pathlib import Path

from .util import fetch as requests_fetch

HTML_CAP = 2_000_000
SCRAPY_AVAILABLE = find_spec("scrapy") is not None
PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Page:
    status_code: int
    url: str
    text: str


def fetch_pages(urls: list[str], timeout: int = 120) -> tuple[dict, str]:
    if SCRAPY_AVAILABLE:
        pages = _scrapy_fetch(urls, timeout)
        if pages is not None:
            return pages, "scrapy"
    pages = {}
    for url in urls:
        resp = requests_fetch(url, max_bytes=HTML_CAP)
        pages[url] = None if resp is None else Page(resp.status_code, resp.url, resp.text)
    return pages, "requests"


def _scrapy_fetch(urls: list[str], timeout: int) -> dict | None:
    tmp = tempfile.NamedTemporaryFile(suffix=".json", delete=False)
    tmp.close()
    try:
        args = json.dumps({"urls": urls, "out": tmp.name})
        proc = subprocess.run(
            [sys.executable, "-m", "pubverify.spider_runner", args],
            capture_output=True, timeout=timeout, cwd=PROJECT_ROOT,
        )
        if proc.returncode != 0:
            return None
        with open(tmp.name, encoding="utf-8") as f:
            items = json.load(f)
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return None
    finally:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass

    pages: dict = {url: None for url in urls}
    for item in items:
        if "error" in item:
            continue
        pages[item["url"]] = Page(item["status"], item["final_url"], item["body"])
    return pages


def engine_name() -> str:
    return "scrapy" if SCRAPY_AVAILABLE else "requests"
