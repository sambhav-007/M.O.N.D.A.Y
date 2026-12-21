# Adapted from OpenUltron, Copyright 2026 Nitish. Apache-2.0. See LICENSE and NOTICE.
# M.O.N.D.A.Y. changes: synchronous text stream, fixed destinations, no implicit context, cancellation.
"""Explicit hosted text requests only."""

import json
import os
import time

from core.providers import cancelled, metric, remote_allowed

SERVICES = {
    "openai": ("https://api.openai.com/v1", "OPENAI_API_KEY"),
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"),
}


def stream_answer(provider, model, instruction, question, on_token=None):
    import httpx

    if not remote_allowed() or cancelled() or not model or provider not in SERVICES:
        return None
    base_url, api_key_name = SERVICES[provider]
    api_key = os.environ.get(api_key_name, "").strip()
    if not api_key:
        return None
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": instruction}, {"role": "user", "content": question}],
        "stream": True,
    }
    if provider == "openai":
        payload.update(max_completion_tokens=4096, store=False)
    else:
        payload["max_tokens"] = 4096
    started = time.monotonic()
    parts = []
    with httpx.Client(timeout=45, trust_env=False) as client:
        with client.stream(
            "POST",
            f"{base_url}/chat/completions",
            json=payload,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
        ) as resp:
            resp.raise_for_status()
            for line in resp.iter_lines():
                if cancelled() or time.monotonic() - started > 120:
                    return None
                if not line.startswith("data: "):
                    continue
                data = line[6:].strip()
                if data == "[DONE]":
                    return "".join(parts).strip() or None
                try:
                    chunk = json.loads(data)
                    if "error" in chunk:
                        return None
                    if not chunk.get("choices"):
                        continue
                    if chunk["choices"][0].get("finish_reason") in {"length", "content_filter"}:
                        return None
                    delta = chunk["choices"][0]["delta"].get("content") or ""
                    if delta:
                        if not parts:
                            metric("first_token_ms")
                        parts.append(delta)
                        if on_token:
                            on_token(delta)
                except (ValueError, KeyError, IndexError, TypeError):
                    return None
    return None  # disconnected before the final event
