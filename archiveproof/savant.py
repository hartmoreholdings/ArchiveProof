"""SubQ Savant API client (OpenAI-compatible), stdlib only.

Hard-won API facts baked in (docs.subq.ai, verified Dec 13, 2026):
- Model is pinned to `subq-savant-1.4`, never `-latest` (the alias does not
  inherit the versioned model's separate rate-limit pool).
- Temperature is fixed at 1; sending any other value returns HTTP 400.
  So we send no temperature at all.
- Reasoning tokens count against `max_tokens` and bill as output. A 32K cap
  returned EMPTY content for a competitor at 1.25M input tokens — reasoning
  ate the whole budget. We therefore OMIT max_tokens by default (the
  response may use the remaining context), and reject caps below 128K.
- Context is 4M tokens SHARED between input and output.
- `reasoning_effort` is low/high/max (default high); it cannot be disabled.

The API key is read ONLY from the SUBQ_API_KEY environment variable.
It is never accepted on the command line, never logged, never written to disk.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from .core import Archive, build_messages, estimate_cost_usd, parse_model_json

API_URL = "https://api.subq.ai/v1/chat/completions"
MODEL = "subq-savant-1.4"  # pinned; never subq-savant-latest
MIN_MAX_TOKENS = 131_072   # 128K floor if a cap is set at all
REASONING_EFFORTS = ("low", "high", "max")

# Strict structured-output schema (docs: root object, all properties
# required, additionalProperties:false). If the API rejects it, we retry
# once without it and rely on the robust JSON parser + verifier.
_CLAIM = {
    "type": "object",
    "additionalProperties": False,
    "required": ["doc_id", "claim", "quote"],
    "properties": {
        "doc_id": {"type": "string"},
        "claim": {"type": "string"},
        "quote": {"type": "string"},
    },
}
_CITED = lambda extra: {  # noqa: E731
    "type": "object",
    "additionalProperties": False,
    "required": list(extra) + ["doc_id", "quote"],
    "properties": {**{k: {"type": "string"} for k in extra},
                   "doc_id": {"type": "string"}, "quote": {"type": "string"}},
}
RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "archive_analysis",
        "strict": True,
        "schema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["summary", "contradictions", "timeline",
                         "entities", "overlooked_facts"],
            "properties": {
                "summary": {"type": "string"},
                "contradictions": {"type": "array", "items": {
                    "type": "object", "additionalProperties": False,
                    "required": ["topic", "claim_a", "claim_b", "why_it_matters"],
                    "properties": {
                        "topic": {"type": "string"},
                        "claim_a": _CLAIM, "claim_b": _CLAIM,
                        "why_it_matters": {"type": "string"},
                    }}},
                "timeline": {"type": "array",
                             "items": _CITED(["date", "event"])},
                "entities": {"type": "array", "items": {
                    "type": "object", "additionalProperties": False,
                    "required": ["name", "type", "relationships",
                                 "doc_id", "quote"],
                    "properties": {
                        "name": {"type": "string"},
                        "type": {"type": "string"},
                        "relationships": {"type": "array", "items": {
                            "type": "object", "additionalProperties": False,
                            "required": ["relation", "target"],
                            "properties": {
                                "relation": {"type": "string"},
                                "target": {"type": "string"},
                            }}},
                        "doc_id": {"type": "string"},
                        "quote": {"type": "string"},
                    }}},
                "overlooked_facts": {"type": "array",
                                     "items": _CITED(["fact", "why_it_matters"])},
            },
        },
    },
}


class SavantError(RuntimeError):
    pass


def build_payload(messages: list[dict], reasoning_effort: str = "high",
                  max_tokens: int | None = None,
                  structured: bool = True) -> dict:
    if reasoning_effort not in REASONING_EFFORTS:
        raise ValueError(
            f"reasoning_effort must be one of {REASONING_EFFORTS}, "
            f"got {reasoning_effort!r}"
        )
    if max_tokens is not None and max_tokens < MIN_MAX_TOKENS:
        raise ValueError(
            f"max_tokens={max_tokens} is dangerously low: reasoning tokens "
            "count against it and a 32K cap returned empty output at 1.25M "
            f"input tokens. Omit it or use >= {MIN_MAX_TOKENS} (128K)."
        )
    payload: dict = {
        "model": MODEL,
        "messages": messages,
        "reasoning_effort": reasoning_effort,
        # No temperature: Savant fixes it at 1 and 400s on anything else.
        # No max_tokens unless explicitly set >=128K (see module docstring).
    }
    if max_tokens is not None:
        payload["max_tokens"] = max_tokens
    if structured:
        payload["response_format"] = RESPONSE_FORMAT
    return payload


def _post(payload: dict, api_key: str, timeout: int) -> dict:
    request = urllib.request.Request(
        API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def call_savant(messages: list[dict], est_input_tokens: int,
                reasoning_effort: str = "high",
                max_tokens: int | None = None,
                timeout: int = 1800) -> dict:
    """One Savant request. Returns parsed analysis with _meta attached."""
    api_key = os.environ.get("SUBQ_API_KEY", "").strip()
    if not api_key:
        raise SavantError(
            "SUBQ_API_KEY is not set. Get a key at https://console.subq.ai, then:\n"
            "  export SUBQ_API_KEY=...   (never commit it)\n"
            "Or run with --mock to see the full pipeline with canned output."
        )
    payload = build_payload(messages, reasoning_effort, max_tokens)
    try:
        body = _post(payload, api_key, timeout)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        if exc.code == 400 and "response_format" in payload:
            # Structured output rejected: retry once without it. A 400 is
            # not billed; the JSON parser + verifier still guard the output.
            payload = build_payload(messages, reasoning_effort, max_tokens,
                                    structured=False)
            try:
                body = _post(payload, api_key, timeout)
            except urllib.error.HTTPError as exc2:
                detail2 = exc2.read().decode("utf-8", errors="replace")[:500]
                raise SavantError(
                    f"Savant API HTTP {exc2.code}: {detail2}") from exc2
            except urllib.error.URLError as exc2:
                raise SavantError(
                    f"Could not reach Savant API: {exc2.reason}") from exc2
        else:
            raise SavantError(f"Savant API HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise SavantError(f"Could not reach Savant API: {exc.reason}") from exc
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise SavantError(f"Unreadable Savant API response: {exc}") from exc

    try:
        choice = body["choices"][0]
        content = choice["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise SavantError(
            f"Unexpected Savant API response shape: {str(body)[:500]}"
        ) from exc
    if not content:
        raise SavantError(
            "Savant returned empty content "
            f"(finish_reason={choice.get('finish_reason')!r}). This is the "
            "known reasoning-budget trap: omit max_tokens or raise it to "
            ">=128K, and/or lower reasoning_effort."
        )

    analysis = parse_model_json(content)
    usage = body.get("usage") or {}
    prompt_tokens = int(usage.get("prompt_tokens") or est_input_tokens)
    completion_tokens = int(usage.get("completion_tokens") or 0)
    analysis["_meta"] = {
        "engine": f"SubQ Savant ({MODEL}) via {API_URL}",
        "mode": "live",
        "requests": 1,
        "reasoning_effort": reasoning_effort,
        "max_tokens": max_tokens,  # None = omitted on purpose
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "estimated_cost_usd": round(
            estimate_cost_usd(prompt_tokens, completion_tokens), 6
        ),
    }
    return analysis


def analyze_with_savant(archive: Archive, reasoning_effort: str = "high",
                        max_tokens: int | None = None) -> dict:
    """Send the ENTIRE archive in ONE Savant request."""
    return call_savant(build_messages(archive), archive.est_tokens,
                       reasoning_effort=reasoning_effort, max_tokens=max_tokens)
