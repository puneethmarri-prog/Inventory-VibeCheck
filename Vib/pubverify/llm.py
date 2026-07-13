"""Thin wrapper around the Anthropic SDK.

All LLM-backed steps degrade gracefully: if no credential is configured (or the
`anthropic` package is missing), callers receive None and fall back to
heuristics, so the pipeline always completes.
"""

import json
import os

MODEL = "claude-opus-4-8"

_client = None
_client_checked = False


def get_client():
    """Return a cached Anthropic client, or None when unavailable."""
    global _client, _client_checked
    if _client_checked:
        return _client
    _client_checked = True
    if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")):
        return None
    try:
        import anthropic
        _client = anthropic.Anthropic()
    except Exception:
        _client = None
    return _client


def structured_completion(prompt: str, schema: dict, max_tokens: int = 4096) -> dict | None:
    """One-shot structured call: returns the validated JSON object, or None."""
    client = get_client()
    if client is None:
        return None
    try:
        response = client.messages.create(
            model=MODEL,
            max_tokens=max_tokens,
            thinking={"type": "adaptive"},
            output_config={"format": {"type": "json_schema", "schema": schema}},
            messages=[{"role": "user", "content": prompt}],
        )
        if response.stop_reason == "refusal":
            return None
        text = next(b.text for b in response.content if b.type == "text")
        return json.loads(text)
    except Exception:
        return None


def llm_available() -> bool:
    return get_client() is not None
