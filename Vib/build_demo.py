"""Inject output/report.json into demo.html -> demo_dist.html (self-contained demo page)."""

import json

data = json.load(open("output/report.json", encoding="utf-8"))
payload = json.dumps(data, ensure_ascii=True, separators=(",", ":")).replace("</", "<\\/")
tpl = open("demo.html", encoding="utf-8").read()
out = tpl.replace("__REPORT_JSON__", payload)
open("demo_dist.html", "w", encoding="utf-8").write(out)
print("demo_dist.html written,", len(out), "bytes")
