"""Optional LLM layer (free tiers: Gemini, Groq, or a local Ollama model).

The LLM never decides compliance. It only (a) fills extraction fields the rules missed and
(b) writes plain-language explanations. If no provider is configured, every call returns None
and the system keeps working on rules alone.
"""
from __future__ import annotations

import json
import logging
import re

import httpx

from ..core.config import get_settings

log = logging.getLogger(__name__)
DEFAULT_MODELS = {"gemini": "gemini-2.0-flash", "groq": "llama-3.3-70b-versatile", "ollama": "llama3.1"}

EXTRACT_PROMPT = """You extract data from an export trade document. Return ONLY JSON with these keys
(use null when absent, numbers without commas, weights in kg, hs codes as digits):
{"doc_no":null,"date":null,"buyer":{"name":null,"address":null,"country":null},
 "seller":{"name":null,"address":null,"iec":null,"gstin":null},"currency":null,"incoterm":null,
 "port_loading":null,"port_discharge":null,"destination_country":null,"payment_terms":null,
 "items":[{"description":null,"hs_code":null,"qty":null,"unit":null,"unit_price":null,"amount":null,
 "net_wt_kg":null,"gross_wt_kg":null,"packages":null}],
 "totals":{"qty":null,"amount":null,"net_wt_kg":null,"gross_wt_kg":null,"packages":null}}
Document type: {doc_type}
Document text:
---
{text}
---"""


def enabled() -> bool:
    s = get_settings()
    return s.llm_provider in {"gemini", "groq", "ollama"} and (s.llm_provider == "ollama" or bool(s.llm_api_key))


def _call(prompt: str) -> str | None:
    s = get_settings()
    model = s.llm_model or DEFAULT_MODELS.get(s.llm_provider, "")
    try:
        with httpx.Client(timeout=s.llm_timeout) as c:
            if s.llm_provider == "gemini":
                r = c.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                           params={"key": s.llm_api_key},
                           json={"contents": [{"parts": [{"text": prompt}]}],
                                 "generationConfig": {"temperature": 0, "responseMimeType": "application/json"}})
                r.raise_for_status()
                return r.json()["candidates"][0]["content"]["parts"][0]["text"]
            if s.llm_provider == "groq":
                r = c.post("https://api.groq.com/openai/v1/chat/completions",
                           headers={"Authorization": f"Bearer {s.llm_api_key}"},
                           json={"model": model, "temperature": 0, "response_format": {"type": "json_object"},
                                 "messages": [{"role": "user", "content": prompt}]})
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"]
            if s.llm_provider == "ollama":
                r = c.post(f"{s.ollama_url}/api/generate", json={"model": model, "prompt": prompt, "stream": False, "format": "json"})
                r.raise_for_status()
                return r.json()["response"]
    except Exception as exc:  # network / quota problems must not break the pipeline
        log.warning("LLM call failed: %s", exc)
    return None


def _json(raw: str | None) -> dict | None:
    if not raw:
        return None
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        return json.loads(m.group(0)) if m else None
    except json.JSONDecodeError:
        return None


def extract(text: str, doc_type: str) -> dict | None:
    if not enabled():
        return None
    return _json(_call(EXTRACT_PROMPT.replace("{doc_type}", doc_type).replace("{text}", text[:14000])))


def explain(prompt: str) -> str | None:
    if not enabled():
        return None
    raw = _call(prompt + '\nReturn JSON: {"text": "..."}')
    data = _json(raw)
    return data.get("text") if data else None


def merge(rule_fields: dict, rule_conf: dict, llm_fields: dict | None) -> tuple[dict, dict, bool]:
    """Fill only what rules missed; never overwrite a rule-extracted value."""
    if not llm_fields:
        return rule_fields, rule_conf, False
    used = False
    for key, val in llm_fields.items():
        empty = val in (None, "", [], {}) or (isinstance(val, dict) and not any(val.values()))
        if empty:
            continue
        if key not in rule_fields or rule_fields[key] in (None, "", [], {}):
            rule_fields[key], rule_conf[key], used = val, 0.65, True
        elif isinstance(val, dict) and isinstance(rule_fields[key], dict):
            for k2, v2 in val.items():
                if v2 not in (None, "") and not rule_fields[key].get(k2):
                    rule_fields[key][k2], used = v2, True
    return rule_fields, rule_conf, used
