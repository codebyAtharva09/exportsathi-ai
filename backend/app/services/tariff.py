"""Search over the full tariff (tariff_lines.csv, built from official PDFs by scripts/build_tariff.py).

An 8-digit line often just says "Other", so a line is matched on its own words plus the words of its 4-digit heading.
The score says how much of the product description is covered. It is a text match, not a classification ruling, so it
never reaches the confidence at which the app would skip asking the exporter.
"""
from __future__ import annotations

import csv
import math
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

CSV = Path(__file__).resolve().parents[1] / "knowledge" / "tariff_lines.csv"
STOP = set("of and or the a an in for with without not other others than whether to from by on as at is are be its their per "
           "including excluding containing made used kind type like thereof nes new export exporting shipment goods product products".split())
# Everyday words -> the tariff's own words
SYNONYMS = {"shoe": "footwear", "sneaker": "footwear", "tshirt": "t-shirt", "tee": "t-shirt", "laptop": "computer",
            "mobile": "telephone", "smartphone": "smartphones telephone", "phone": "telephone", "cumin": "cumin", "jeera": "cumin",
            "haldi": "turmeric", "elaichi": "cardamom", "prawn": "shrimp", "bike": "motorcycle", "car": "motor car", "medicine": "medicament",
            "tablet": "medicament", "sofa": "seat", "bedsheet": "bed linen", "curd": "yogurt", "ghee": "butter ghee", "jewelry": "jewellery",
            "aluminum": "aluminium", "tyre": "tyre", "tire": "tyre", "pipe": "pipe tube", "agarbatti": "agarbatti odoriferous"}
MAX_SCORE = 74


def stem(w: str) -> str:
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 4 and w.endswith(("shes", "ches", "xes", "sses")):
        return w[:-2]
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w


def words(text: str) -> list[str]:
    return [stem(w) for w in re.findall(r"[a-z][a-z-]*[a-z]", text.lower()) if w not in STOP]


@lru_cache
def lines() -> dict[str, dict]:
    with open(CSV, encoding="utf-8") as fh:
        return {r["hs_code"]: r for r in csv.DictReader(fh)}


def get(code: str | None) -> dict | None:
    return lines().get(code or "")


@lru_cache
def _index():
    post: dict[str, dict[str, float]] = defaultdict(dict)  # word -> {code: where it was found}
    for code, r in lines().items():
        if r["status"] != "current":
            continue
        for text, main in ((r["heading"], 0.8), (r["description"], 1.0)):
            # words after "for / used in" name the purpose ("polishes for footwear"), not the goods
            goods, *purpose = re.split(r"(?i)\b(?:for|used (?:in|on|with)|of a kind used)\b", text, maxsplit=1)
            for part, place in ((" ".join(purpose), main * 0.5), (goods, main)):
                for w in set(words(part)):
                    post[w][code] = max(post[w].get(code, 0), place)
    n = len(lines())
    return post, {w: math.log(1 + n / len(c)) for w, c in post.items()}


def known(word: str) -> bool:
    return word in _index()[0]


def search(query: str, limit: int = 5) -> list[dict]:
    post, idf = _index()
    terms = []
    for w in dict.fromkeys(words(query)):
        terms.append([w] + ([stem(x) for x in SYNONYMS[w].split()] if w in SYNONYMS else []))
    if not terms:
        return []
    unknown = max(idf.values()) * 0.5  # a word the tariff never uses lowers the score, but less than a missed known word
    weight = [max((idf[a] for a in alts if a in idf), default=unknown) for alts in terms]
    weight[-1] *= 1.6  # in "stainless steel bolts" the last word names the thing itself
    total, scores, hit = sum(weight), defaultdict(float), defaultdict(list)
    for alts, wt in zip(terms, weight):
        best: dict[str, float] = {}
        for a in alts:
            for code, place in post.get(a, {}).items():
                best[code] = max(best.get(code, 0), place)
        for code, place in best.items():
            scores[code] += wt * place
            hit[code].append(alts[0])
    q = {a for alts in terms for a in alts}
    out = []
    for code, sc in scores.items():
        r = lines()[code]
        own = words(r["description"])
        focus = len(q & set(own)) / (len(own) or 1)  # prefer lines that are about the product, not lists that mention it
        lead = 4 if set(words(r["heading"])[:2]) & q else 0
        score = round(min(MAX_SCORE, MAX_SCORE * min(1, sc / total) - 6 * (1 - focus) + lead))
        heading_only = not q & set(own)
        out.append(dict(r, score=min(score, 55) if heading_only else score, matched=hit[code], heading_only=heading_only))
    return sorted(out, key=lambda r: (-r["score"], r["hs_code"]))[:limit]


def siblings(code: str) -> list[str]:
    """Current lines under the same 6-digit sub-heading (or heading), for a code that no longer exists."""
    cur = [c for c, r in lines().items() if r["status"] == "current"]
    return [c for c in cur if c[:6] == code[:6]][:4] or [c for c in cur if c[:4] == code[:4]][:4]
