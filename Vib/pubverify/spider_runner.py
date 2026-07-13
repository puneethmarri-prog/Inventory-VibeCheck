"""Scrapy crawler subprocess: fetches a batch of URLs and writes page items to JSON.

Invoked as:  python -m pubverify.spider_runner '{"urls": [...], "out": "<path>"}'

Runs in its own process because Scrapy's Twisted reactor can't be restarted
inside a long-lived server process.
"""

import json
import sys

import scrapy
from scrapy.crawler import CrawlerProcess

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 pubverify/0.1"
)

SETTINGS = {
    "USER_AGENT": USER_AGENT,
    "ROBOTSTXT_OBEY": False,
    "LOG_ENABLED": False,
    "TELNETCONSOLE_ENABLED": False,
    "DOWNLOAD_TIMEOUT": 20,
    "DOWNLOAD_MAXSIZE": 3_000_000,
    "RETRY_TIMES": 1,
    "HTTPERROR_ALLOW_ALL": True,          # deliver non-2xx responses too
    "DEFAULT_REQUEST_HEADERS": {"Accept-Language": "en-US,en;q=0.9"},
    "REQUEST_FINGERPRINTER_IMPLEMENTATION": "2.7",
}


class PageSpider(scrapy.Spider):
    name = "pubverify_pages"

    def __init__(self, urls: list[str], outfile: str, **kwargs):
        super().__init__(**kwargs)
        self._urls = urls
        self._outfile = outfile
        self._items: list[dict] = []

    async def start(self):  # Scrapy >= 2.13
        for request in self._requests():
            yield request

    def start_requests(self):  # older Scrapy
        yield from self._requests()

    def _requests(self):
        for url in self._urls:
            yield scrapy.Request(url, callback=self.parse, errback=self.on_error,
                                 dont_filter=True, meta={"orig": url})

    def parse(self, response):
        try:
            body = response.text
        except AttributeError:  # non-text response
            body = ""
        self._items.append({
            "url": response.meta["orig"],
            "final_url": response.url,
            "status": response.status,
            "body": body,
        })

    def on_error(self, failure):
        self._items.append({"url": failure.request.meta["orig"], "error": repr(failure.value)})

    def closed(self, reason):
        with open(self._outfile, "w", encoding="utf-8") as f:
            json.dump(self._items, f)


def main() -> None:
    args = json.loads(sys.argv[1])
    process = CrawlerProcess(settings=SETTINGS, install_root_handler=False)
    process.crawl(PageSpider, urls=args["urls"], outfile=args["out"])
    process.start()


if __name__ == "__main__":
    main()
