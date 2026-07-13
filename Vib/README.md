# PubVerify — AI Publisher Verification & Intelligence Platform

Validates publishers across **Web, Android, and iOS** inventories: auto-detects the
inventory type, extracts metadata, classifies the publisher against **IAB Content
Taxonomy v3.0**, validates **ads.txt / app-ads.txt** against every SSP's
**sellers.json**, and produces a **Trust/Hygiene Score** with anomaly detection.
Ships with an enterprise web dashboard (dark/light), CSV upload, verification
history, app intelligence lookup, and CSV/JSON/Excel exports.

## Quick start

```powershell
pip install -r requirements.txt

# Optional — enables AI classification & AI risk analysis (Claude claude-opus-4-8).
# Without it, deterministic heuristic fallbacks are used and everything still runs.
$env:ANTHROPIC_API_KEY = "sk-ant-..."

python seed_db.py                          # optional: seed demo data
python -m uvicorn api:app --port 8000      # web app + API
# App:  http://localhost:8000            (Dashboard / Results / Domain / Apps / Reports / Settings)
# API:  http://localhost:8000/docs
#   GET  /api/verify/one?identifier=espn.com
#   POST /api/verify   {"identifiers": ["espn.com", "com.spotify.music"]}
#   POST /api/upload   (multipart CSV)
#   GET  /api/stats · /api/history · /api/apps/search?query=… · /api/export/{csv|json|xlsx}

# Headless batch mode: CSV in -> output/report.json + output/report.csv
python -m pubverify.cli sample_input.csv --out output
```

**Web app pages:** Dashboard (summary cards, inventory/IAB/SSP distributions,
trend, CSV upload with drag & drop, recent history) · Verification Results
(search, filters, sorting, pagination, row detail, exports) · Domain Verification ·
App Intelligence (bundle-ID/name search with icons, View + Download actions) ·
Reports · Settings.

**Prototype substitutions vs the production spec:** SQLite instead of PostgreSQL,
static homepage scan instead of Scrapy+Playwright, Claude instead of GPT,
vanilla SPA served by FastAPI instead of Next.js (no Node.js on this machine);
auth (Clerk/Auth0), S3 storage, and Docker/AWS deployment are on the roadmap
(see the Settings page).

## Input CSV

Flexible headers — any of `Domain`, `Android Bundle ID`, `iOS Bundle ID`,
`App Name` (see `sample_input.csv`), or a single `identifier` column. Each
non-empty identifier cell becomes one verification job.

## Pipeline

```
CSV / API input
   ↓  detect.py    — inventory detection: regex heuristics → store probing
   |                 (iTunes Lookup + Play Store) → LLM tie-breaker
   ↓  scrape.py    — Website: homepage title/meta/JSON-LD/content sample
   |                 Android: Play Store listing (title, developer, downloads,
   |                 ratings, category, developer website)
   |                 iOS: Apple iTunes Lookup API
   ↓  classify.py  — IAB Content Taxonomy v3.0: primary + top-3 categories,
   |                 confidence, keywords, reasoning (Claude structured output;
   |                 keyword fallback without a key)
   ↓  adstxt.py    — ads.txt (web) / app-ads.txt (apps, at the developer domain,
   |                 following one redirect hop) parsed per IAB spec
   ↓  sellers.py   — per-SSP sellers.json fetch (cached across the batch; giant
   |                 files like Google's are substring-searched) → per-entry
   |                 Verified / Not Verified / Unable to Verify + overall status
   ↓  trust.py     — signal collection (HTTPS, RDAP domain age, homepage ad-tech
   |                 scan: ad requests/slots/video/refresh, downloads vs
   |                 monetization footprint) → AI risk analysis (Claude) or
   |                 transparent rule-based scoring
   ↓  report.json / report.csv
```

## Output schema (per publisher)

Matches the design doc: `inventory_type`, `publisher_name`, `developer`,
`developer_domain`, `verification_status` (Verified | Partially Verified |
Not Verified), `primary_iab_category`, `secondary_iab_categories`,
`trust_score` (0–100), `risk_level` (Low | Medium | High), `confidence`,
`signals` (ads_txt, app_ads_txt, sellers_json, downloads, ratings,
review_count, domain_age, https, ad_requests, ad_slots, video_inventory,
refresh_detected), `ssps` (name, publisher_id, relationship, verification),
`anomalies`, `reason`, `recommendation`.

## AI usage

- Model: **`claude-opus-4-8`** with adaptive thinking and structured outputs
  (`output_config.format` JSON schema) — used for inventory-type tie-breaking,
  IAB classification, and the trust/risk assessment.
- Every AI step has a deterministic fallback (store probing, keyword
  classification, rule-based scoring), so the pipeline degrades gracefully when
  no `ANTHROPIC_API_KEY` is configured. `report.json` records which method was
  used per row under `methods`.

## Prototype limitations / next steps

- Website ad-intelligence (ad requests, slots, video, refresh) comes from a
  **static homepage scan**; production should use Cloudflare URL Scanner or
  Playwright to observe live ad requests, as in the design doc.
- `--max-ssps` (default 20) caps distinct sellers.json fetches per publisher;
  entries beyond the cap report "Unable to Verify". Raise it for full coverage.
- Domain age uses RDAP (rdap.org), which is rate-limited; batch runs at scale
  should cache or use a commercial WHOIS source.
- Play Store scraping is best-effort HTML parsing and can break when Google
  changes markup; a production system should use a store-data provider.
- No persistence/queueing — each request is processed synchronously. For batch
  scale, add a job queue and per-domain politeness/rate limits.
