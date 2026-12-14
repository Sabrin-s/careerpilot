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


BUSY = {500, 502, 503, 504}          # temporary server problems -> retry
GEMINI_MODELS = ["gemini-flash-latest", "gemini-2.5-flash", "gemini-flash-lite-latest",
                 "gemini-2.5-flash-lite"]
GROQ_MODELS = ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"]


class _Busy(LLMError):
    """All models of a provider were busy or out of free quota."""


def _gemini(prompt: str, system: str) -> str:
    key = _get("GEMINI_API_KEY")
    models = list(dict.fromkeys([_get("GEMINI_MODEL", GEMINI_MODELS[0])] + GEMINI_MODELS))
    body = {
        "system_instruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.3},
    }
    busy = 0
    for model in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        for attempt in range(2):               # retry once on a busy server
            try:
                r = requests.post(url, params={"key": key}, json=body, timeout=90)
            except requests.RequestException:
                busy += 1
                time.sleep(2)
                continue
            if r.status_code in BUSY:
                busy += 1
                time.sleep(2 + attempt * 3)
                continue
            if r.status_code in (404, 429):    # retired model / this model's free limit used
                busy += r.status_code == 429
                break                          # -> try the next model
            if r.status_code in (400, 401, 403):
                raise LLMError("Your Gemini key was rejected. Check it in My Profile → ③ AI key.")
            if not r.ok:
                raise LLMError(f"Gemini error {r.status_code}: {r.text[:200]}")
            try:
                parts = r.json()["candidates"][0]["content"]["parts"]
                return "".join(p.get("text", "") for p in parts)
            except (KeyError, IndexError, ValueError):
                break                          # empty/blocked answer -> next model
    raise _Busy("Gemini is busy or its free limit is used up")


def _groq(prompt: str, system: str) -> str:
    models = list(dict.fromkeys([_get("GROQ_MODEL", GROQ_MODELS[0])] + GROQ_MODELS))
    for model in models:
        for attempt in range(2):
            try:
                r = requests.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {_get('GROQ_API_KEY')}"},
                    json={"model": model, "temperature": 0.3,
                          "messages": [{"role": "system", "content": system},
                                       {"role": "user", "content": prompt}]},
                    timeout=90)
            except requests.RequestException:
                time.sleep(2)
                continue
            if r.status_code in BUSY:
                time.sleep(2 + attempt * 3)
                continue
            if r.status_code in (404, 429):
                break
            if r.status_code in (400, 401, 403):
                raise LLMError("Your Groq key was rejected. Check it in My Profile → ③ AI key.")
            if not r.ok:
                raise LLMError(f"Groq error {r.status_code}: {r.text[:200]}")
            return r.json()["choices"][0]["message"]["content"]
    raise _Busy("Groq is busy or its free limit is used up")


def ask(prompt: str, system: str = "You are a helpful career assistant.") -> str:
    """Tries Gemini (several models, with retries), then Groq. Only fails if all are busy."""
    provider = _get("LLM_PROVIDER", "gemini").lower()
    order = [provider] + [p for p in ("gemini", "groq") if p != provider]
    tried, errors = [], []
    for p in order:
        fn = {"gemini": _gemini, "groq": _groq}.get(p)
        if not fn or not _get(f"{p.upper()}_API_KEY"):
            continue
        tried.append(p)
        try:
            return fn(prompt, system)
        except _Busy:
            continue
        except LLMError as e:
            errors.append(str(e))
    if not tried:
        raise LLMError("No AI key yet. Add your free Gemini key in My Profile → ③ AI key.")
    if errors:
        raise LLMError(" ".join(errors))
    tip = "" if "groq" in tried else (" Tip: add a free Groq key in My Profile → ③ AI key "
                                       "as a backup, and the app will switch to it automatically.")
    raise LLMError("The free AI servers are very busy right now. Please wait a minute and "
                   "click again." + tip)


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
