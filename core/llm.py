"""Free AI providers: Google Gemini (free tier) or Groq (free tier).

Every AI feature in the app has a non-AI fallback, so the app still works
(with simpler results) if no key is set or a free limit is reached.
"""
import json
import re
import threading
import time

import requests

from .config import env


class LLMError(Exception):
    pass


_local = threading.local()


def use_keys(keys: dict | None):
    """Use this person's own AI keys for the current page load (falls back to .env)."""
    _local.keys = {k: v for k, v in (keys or {}).items() if v}


def _get(name: str, default: str = "") -> str:
    return (getattr(_local, "keys", None) or {}).get(name) or env(name, default)


def available() -> bool:
    return bool(_get("GEMINI_API_KEY") or _get("GROQ_API_KEY"))


def _gemini(prompt: str, system: str) -> str:
    key = _get("GEMINI_API_KEY")
    models = [_get("GEMINI_MODEL", "gemini-flash-latest"), "gemini-flash-latest",
              "gemini-2.5-flash"]
    last = None
    for model in dict.fromkeys(models):  # unique, keep order
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        body = {
            "system_instruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.3},
        }
        r = requests.post(url, params={"key": key}, json=body, timeout=90)
        if r.status_code == 404:  # model name retired - try the next one
            last = r.text
            continue
        if r.status_code == 429:
            raise LLMError("Gemini free limit reached for now. Try again later.")
        if not r.ok:
            raise LLMError(f"Gemini error {r.status_code}: {r.text[:300]}")
        data = r.json()
        try:
            return "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
        except (KeyError, IndexError):
            raise LLMError(f"Gemini returned no text: {str(data)[:300]}")
    raise LLMError(f"No Gemini model available: {str(last)[:300]}")


def _groq(prompt: str, system: str) -> str:
    r = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {_get('GROQ_API_KEY')}"},
        json={"model": _get("GROQ_MODEL", "llama-3.3-70b-versatile"), "temperature": 0.3,
              "messages": [{"role": "system", "content": system},
                           {"role": "user", "content": prompt}]},
        timeout=90,
    )
    if r.status_code == 429:
        raise LLMError("Groq free limit reached for now. Try again later.")
    if not r.ok:
        raise LLMError(f"Groq error {r.status_code}: {r.text[:300]}")
    return r.json()["choices"][0]["message"]["content"]


def ask(prompt: str, system: str = "You are a helpful career assistant.") -> str:
    provider = _get("LLM_PROVIDER", "gemini").lower()
    order = [provider] + [p for p in ("gemini", "groq") if p != provider]
    errors = []
    for p in order:
        if p == "gemini" and _get("GEMINI_API_KEY"):
            try:
                return _gemini(prompt, system)
            except (LLMError, requests.RequestException) as e:
                errors.append(str(e))
        if p == "groq" and _get("GROQ_API_KEY"):
            try:
                return _groq(prompt, system)
            except (LLMError, requests.RequestException) as e:
                errors.append(str(e))
    if not errors:
        raise LLMError("No AI key set. Add GEMINI_API_KEY or GROQ_API_KEY in .env (both free).")
    raise LLMError(" | ".join(errors))


def ask_json(prompt: str, system: str = "You are a precise data extractor.", retries: int = 1):
    """Ask for JSON and parse it robustly."""
    full = prompt + "\n\nReturn ONLY valid JSON. No markdown, no explanation."
    for attempt in range(retries + 1):
        text = ask(full, system)
        parsed = parse_json(text)
        if parsed is not None:
            return parsed
        time.sleep(1)
    raise LLMError("AI did not return valid JSON. Please try again.")


def parse_json(text: str):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.MULTILINE).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"(\{.*\}|\[.*\])", text, flags=re.DOTALL)
        if m:
            try:
                return json.loads(m.group(1))
            except json.JSONDecodeError:
                return None
    return None
