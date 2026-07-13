"""Step 1c — Publisher category classification (IAB Content Taxonomy v3.0).

Primary path: Claude with a structured-output schema. Fallback: keyword
matching against a compact tier-1 IAB v3.0 map so runs without an API key
still produce a usable (lower-confidence) classification.
"""

from . import llm

CLASSIFY_SCHEMA = {
    "type": "object",
    "properties": {
        "primary_category": {"type": "string"},
        "primary_iab_category": {"type": "string"},
        "top_iab_categories": {"type": "array", "items": {"type": "string"}},
        "confidence": {"type": "number"},
        "keywords": {"type": "array", "items": {"type": "string"}},
        "reasoning": {"type": "string"},
    },
    "required": ["primary_category", "primary_iab_category", "top_iab_categories",
                 "confidence", "keywords", "reasoning"],
    "additionalProperties": False,
}

# Compact IAB Content Taxonomy v3.0 tier-1 keyword map (fallback only)
IAB_KEYWORDS = {
    "Sports": ["sport", "football", "soccer", "nba", "nfl", "cricket", "score", "league", "match"],
    "News and Politics": ["news", "breaking", "politics", "headline", "journalist", "report"],
    "Video Gaming": ["game", "gaming", "puzzle", "arcade", "rpg", "shooter", "play", "level"],
    "Entertainment": ["movie", "music", "celebrity", "tv", "show", "stream", "video", "song"],
    "Business and Finance": ["finance", "invest", "stock", "market", "business", "bank", "trading"],
    "Technology & Computing": ["tech", "software", "gadget", "computer", "app", "developer", "ai"],
    "Shopping": ["shop", "deal", "coupon", "buy", "store", "ecommerce", "price"],
    "Travel": ["travel", "flight", "hotel", "booking", "vacation", "trip"],
    "Health and Fitness": ["health", "fitness", "workout", "diet", "medical", "wellness"],
    "Food & Drink": ["recipe", "food", "cooking", "restaurant", "drink"],
    "Education": ["learn", "education", "course", "school", "study", "tutorial"],
    "Weather": ["weather", "forecast", "radar", "temperature", "storm"],
    "Communication": ["chat", "message", "messaging", "call", "social"],
    "Automotive": ["car", "auto", "vehicle", "driving", "motor"],
}


# Store category → IAB tier-1 mapping (strongest signal in fallback mode)
STORE_CATEGORY_MAP = {
    "game": "Video Gaming", "social": "Communication", "communication": "Communication",
    "music": "Entertainment", "entertainment": "Entertainment", "video": "Entertainment",
    "weather": "Weather", "news": "News and Politics", "magazine": "News and Politics",
    "sport": "Sports", "finance": "Business and Finance", "business": "Business and Finance",
    "shopping": "Shopping", "travel": "Travel", "health": "Health and Fitness",
    "fitness": "Health and Fitness", "education": "Education", "food": "Food & Drink",
    "auto": "Automotive", "maps": "Travel",
}


def _store_category_iab(meta: dict) -> str:
    cat = (meta.get("category") or "").lower().replace("_", " ")
    for key, iab in STORE_CATEGORY_MAP.items():
        if key in cat:
            return iab
    return ""


def classify_publisher(inventory_type: str, meta: dict) -> dict:
    summary = _summarize(inventory_type, meta)

    result = llm.structured_completion(
        "You are classifying an ad-inventory publisher for supply-path verification.\n"
        "Using IAB Content Taxonomy v3.0, return the primary publisher category, the "
        "single best primary IAB category name, the top 3 IAB category names, a "
        "confidence between 0 and 1, up to 8 detected keywords/topics, and one or two "
        "sentences of reasoning.\n\nPublisher metadata:\n" + summary,
        schema=CLASSIFY_SCHEMA,
    )
    if result:
        result["top_iab_categories"] = result["top_iab_categories"][:3]
        result["method"] = "llm"
        return result

    # Keyword fallback (whole-word matches only — "ai" must not match "again")
    import re
    text = summary.lower()
    scores = {
        cat: sum(len(re.findall(r"\b" + re.escape(kw) + r"s?\b", text)) for kw in kws)
        for cat, kws in IAB_KEYWORDS.items()
    }
    ranked = sorted((c for c in scores if scores[c] > 0), key=lambda c: -scores[c])
    store_cat = _store_category_iab(meta)
    if store_cat:  # the store's own category outranks keyword counting
        ranked = [store_cat] + [c for c in ranked if c != store_cat]
    top = ranked[:3] or ["Uncategorized"]
    hits = scores.get(top[0], 0)
    confidence = 0.75 if store_cat else (round(min(0.3 + hits * 0.05, 0.7), 2) if ranked else 0.1)
    return {
        "primary_category": top[0],
        "primary_iab_category": top[0],
        "top_iab_categories": top,
        "confidence": confidence,
        "keywords": [kw for kw in IAB_KEYWORDS.get(top[0], []) if kw in text][:8],
        "reasoning": ("Mapped from the app store's own category listing."
                      if store_cat else "Keyword-based fallback classification (no LLM credential configured)."),
        "method": "keyword-fallback",
    }


def _summarize(inventory_type: str, meta: dict) -> str:
    fields = [
        ("Inventory type", inventory_type),
        ("Title", meta.get("title")),
        ("Domain", meta.get("domain")),
        ("Bundle ID", meta.get("bundle_id")),
        ("Developer", meta.get("developer")),
        ("Developer website", meta.get("developer_website")),
        ("Store category", meta.get("category")),
        ("Description", meta.get("description")),
        ("Publisher", meta.get("publisher")),
        ("Structured data types", ", ".join(meta.get("structured_types", []) or [])),
        ("Page content sample", (meta.get("content_sample") or "")[:1500]),
    ]
    return "\n".join(f"{k}: {v}" for k, v in fields if v)
