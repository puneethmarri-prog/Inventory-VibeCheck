"""Step 1a — Inventory Discovery: classify an identifier as Website / Android / iOS.

Order of attack:
1. Cheap regex heuristics (domains, numeric iTunes ids).
2. Store probing for reverse-DNS bundle ids (iTunes lookup API, Play Store page).
3. LLM tie-breaker when configured and the identifier is still ambiguous.
"""

import re

from . import llm
from .util import fetch, looks_like_bundle, looks_like_domain

WEBSITE, ANDROID, IOS, UNKNOWN = "Website", "Android", "iOS", "Unknown"


def _itunes_has(bundle_or_id: str, by_bundle: bool) -> dict | None:
    param = "bundleId" if by_bundle else "id"
    resp = fetch(f"https://itunes.apple.com/lookup?{param}={bundle_or_id}&country=us")
    if resp is None or resp.status_code != 200:
        return None
    try:
        data = resp.json()
    except ValueError:
        return None
    if data.get("resultCount", 0) > 0:
        return data["results"][0]
    return None


def _play_exists(bundle: str) -> bool:
    resp = fetch(f"https://play.google.com/store/apps/details?id={bundle}&hl=en")
    return resp is not None and resp.status_code == 200


def detect_inventory(identifier: str, app_name: str = "") -> tuple[str, dict]:
    """Returns (inventory_type, hints). hints may carry a pre-fetched iTunes record."""
    ident = identifier.strip()

    if re.match(r"^id\d+$", ident) or ident.isdigit():
        itunes_id = ident.lstrip("id")
        record = _itunes_has(itunes_id, by_bundle=False)
        return IOS, {"itunes": record, "itunes_id": itunes_id}

    if ident.startswith(("http://", "https://")) or looks_like_domain(ident):
        return WEBSITE, {}

    if looks_like_bundle(ident) or "." in ident:
        # Reverse-DNS bundle: both stores use this format, so probe each.
        if _play_exists(ident):
            return ANDROID, {}
        record = _itunes_has(ident, by_bundle=True)
        if record:
            return IOS, {"itunes": record}
        # Fall through to the LLM for odd cases (delisted apps, exotic TLDs).

    answer = llm.structured_completion(
        f"Classify this ad-inventory identifier as one of Website, Android, iOS.\n"
        f"Identifier: {ident!r}\nApp name (may be empty): {app_name!r}\n"
        f"Android bundle ids are reverse-DNS Play Store package names; iOS ids are "
        f"numeric ('id123...') or reverse-DNS bundle ids; websites are domains.",
        schema={
            "type": "object",
            "properties": {"inventory_type": {"type": "string", "enum": [WEBSITE, ANDROID, IOS]}},
            "required": ["inventory_type"],
            "additionalProperties": False,
        },
        max_tokens=1024,
    )
    if answer:
        return answer["inventory_type"], {}

    if looks_like_bundle(ident):
        return ANDROID, {}  # most bundle-shaped ids are Play packages
    return UNKNOWN, {}
