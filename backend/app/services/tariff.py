"""Search over the full tariff (tariff_lines.csv, built from official PDFs by scripts/build_tariff.py).

An 8-digit line often just says "Other" or "Of seed quality", so a line is matched on its own words, the words of its 6-digit
sub-heading (where the build found them, see build_tariff.py) and the words of its 4-digit heading.
How the ranking works, in plain terms:

* Every query word is weighted by how rare it is across tariff headings (a word found in few headings tells more than "fresh").
* A word found in the line's own text earns full credit, a word found only in its sub-heading earns SUB_CREDIT (0.9), a word found only
  in its 4-digit heading earns HEAD_CREDIT (0.8), and the score is the share of the
  query's weight that the line covers. Long tariff descriptions are therefore not punished for words the query does not use.
* Clauses such as "not crushed or ground", "non-parboiled" or "other than X" are removed from the positive words. A line that states
  the negated thing is pushed down. The same reading is applied to the tariff text itself ("excluding fish fillets").
* Lines called "Other" rank below a specific line that names the product, but above specific lines that do not describe it.
* A product state in the query (fresh, frozen, dried ...) lowers lines that state a different state and never the asked one.
* Everyday words map to the tariff's words (see SYNONYMS); hyphen and spacing variants (hand-bag, handbag, hand bag) are the same.

The score says how much of the product description is covered. It is a text match, not a classification ruling, so it never reaches
the confidence at which the app would skip asking the exporter (MAX_SCORE).
"""
from __future__ import annotations

import csv
import math
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from rapidfuzz import fuzz, process

CSV = Path(__file__).resolve().parents[1] / "knowledge" / "tariff_lines.csv"
STOP = set("of and or the a an in for with without not other others than whether to from by on as at is are be its their per "
           "including excluding containing made used kind type like thereof nes new export exporting shipment goods product products up upto "
           "suitable similar having which that this these such any all into onto also etc".split())
# Words about packing, size or quality that say nothing about what the goods are
NOISE = set("pack packs packed packing packet packets box boxes carton cartons bottle bottles sachet sachets retail grade quality premium "
            "kg kgs gm gms gram grams ml litre litres liter liters mm cm mtr meter metre size sweep count piece pieces pcs lot genuine "
            "original best finest pure standard regular quantity wholesale supplier manufacturer branded unit units net weight content".split())
# Everyday or trade words -> the tariff's own words (all matched after stemming)
SYNONYMS = {
    "shoe": "footwear", "sneaker": "footwear", "sandal": "footwear", "slipper": "footwear", "boot": "footwear",
    "tshirt": "t-shirt", "tee": "t-shirt", "laptop": "computer portable", "pc": "personal computer", "desktop": "computer personal",
    "mobile": "telephone", "smartphone": "smartphones telephone", "phone": "telephone", "android": "smartphones telephone", "iphone": "smartphones",
    "tv": "television", "fridge": "refrigerator", "ac": "air conditioning", "aircon": "air conditioning",
    "jeera": "cumin", "haldi": "turmeric", "elaichi": "cardamom", "dhaniya": "coriander", "methi": "fenugreek", "hing": "asafoetida",
    "mirch": "chilli capsicum", "chilli": "chilly capsicum", "chili": "chilly capsicum", "kesar": "saffron", "adrak": "ginger", "lahsun": "garlic",
    "atta": "wheat flour", "maida": "wheat flour", "besan": "gram flour", "suji": "semolina", "rava": "semolina", "poha": "rice flattened",
    "dal": "pulses leguminous", "urad": "mungo vigna", "moong": "radiata vigna mung", "chana": "channa gram", "toor": "pigeon cajanus", "masoor": "lentil",
    "ghee": "butter ghee", "paneer": "cheese", "curd": "yogurt", "jaggery": "jaggery", "sambar": "", "namkeen": "savoury snack",
    "prawn": "shrimp", "bike": "motorcycle", "car": "motor car", "medicine": "medicament", "medicines": "medicament", "drug": "medicament",
    "tablet": "medicament", "capsule": "medicament", "syrup": "medicament", "pharmaceutical": "medicament", "ointment": "medicament",
    "sofa": "seat", "bedsheet": "bed linen", "jewelry": "jewellery", "aluminum": "aluminium", "tyre": "tyre", "tire": "tyre",
    "pipe": "pipe tube", "agarbatti": "agarbatti odoriferous", "incense": "agarbatti odoriferous", "handicraft": "artware art",
    "hdpe": "polyethylene ethylene polymer", "ldpe": "polyethylene ethylene polymer", "polythene": "polyethylene ethylene",
    "pp": "polypropylene propylene", "pvc": "polyvinyl vinyl chloride", "pet": "polyethylene terephthalate polyester",
    "brass": "copper alloy", "bronze": "copper alloy", "copper": "copper", "steel": "steel", "ss": "stainless steel",
    "cloth": "fabric", "textile": "fabric", "denim": "denim", "silk": "silk", "sari": "saree", "saris": "saree", "kurta": "apparel",
    "utensil": "kitchenware tableware household", "tiffin": "kitchenware tableware household", "cookware": "kitchenware household",
    "figurine": "statuette ornament", "statue": "statuette ornament", "idol": "statuette ornament", "showpiece": "ornament statuette",
    "carpet": "carpet floor covering", "rug": "carpet floor covering", "durrie": "floor covering", "dhurrie": "floor covering",
    "mat": "mat matting floor covering", "doormat": "mat matting floor covering",
    "diesel": "compression-ignition", "petrol": "spark-ignition", "transformer": "transformer", "bulb": "lamp", "led": "light-emitting diode lamp",
    "notebook": "note book", "copybook": "note book exercise", "ball": "ball", "fan": "fan", "tank": "reservoir tank",
    "wooden": "wood", "plastic": "plastic", "rubber": "rubber", "leather": "leather", "cotton": "cotton", "jute": "jute", "coir": "coir",
    "herbal": "herbal plant", "ayurvedic": "ayurvedic", "organic": "", "natural": "",
    "chilled": "fresh", "dehydrated": "dried", "dry": "dried", "frozen": "frozen", "refrigerated": "chilled",
    "kernel": "kernel", "cashewnut": "cashew", "groundnut": "ground-nut", "peanut": "ground-nut", "sugarcane": "cane",
    "polish": "polished worked", "cutlery": "knife spoon fork", "spanner": "spanner wrench", "wrench": "spanner wrench",
    "battery": "accumulator battery", "cell": "cell battery", "lithium": "lithium", "gloves": "glove", "glove": "glove",
    "syringe": "syringe", "soap": "soap", "perfume": "perfume", "attar": "perfume", "scent": "perfume",
}
# Words that name a state of the goods. A query that asks for one state should not land on a line that only names another.
STATES = [{"fresh", "chilled"}, {"frozen"}, {"dried", "dehydrated", "dry"}, {"preserved", "canned", "pickled", "prepared", "tinned"},
          {"cooked", "boiled"}, {"roasted"}, {"smoked"}, {"salted", "brine"}]
OTHER_AXES = [({"crude"}, {"refined"}), ({"whole"}, {"ground", "crushed", "powder", "pulverised", "flour"})]
MAX_SCORE = 74
SUB_CREDIT = 0.9  # a word found only in the 6-digit sub-heading text (between the line's own text and the 4-digit heading)
HEAD_CREDIT = 0.8  # a word found only in the 4-digit heading (own text always ranks above)
LOOSE_CREDIT = 0.75  # a word found only inside a hyphen compound
KW_CREDIT = 0.9  # a word found only in the curated keywords of a line
PREPOSITIONS = {"for", "of", "with", "in", "from", "made", "used", "having", "by", "containing", "packed", "on", "to", "suitable", "from", "using", "at"}
# Category words that add little once a more specific word is present
GENERIC = {"fruit", "vegetable", "whole", "item", "article", "material", "equipment", "set", "kit", "natural", "organic"}
# Words that turn a line into machinery or parts for the goods rather than the goods; a query without them should not land there
CLASS_WORDS = {"machinery", "machine", "apparatus", "equipment", "plant", "part", "accessory", "tool", "mould"}
NEG_CUES = {"not", "no", "without", "excluding", "except", "neither", "nor", "exclude", "unlike"}


def stem(w: str) -> str:
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 4 and w.endswith(("shes", "ches", "xes", "sses", "zes", "oes")):
        return w[:-2]
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")) else w


_CLAUSE = re.compile(r"[,:()\[\]]|\s-\s|\s/\s|\.(?=\s|$)")
_WORD = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
PACK_CUES = {"packed", "packaged", "wrapped", "bagged", "bottled", "boxed"}


# Hindi and Marathi product words (Devanagari and common romanised forms) -> English, so an exporter can search in their own words.
# Applied to search text only; tariff text is English. Longer phrases first, so "kali mirch" becomes black pepper, not chilli.
LOCAL_WORDS = {
    "काली मिर्च": "black pepper", "kali mirch": "black pepper", "टी-शर्ट": "t-shirt", "बासमती": "basmati", "चावल": "rice", "तांदूळ": "rice",
    "chawal": "rice", "जीरा": "cumin", "जिरे": "cumin", "हल्दी": "turmeric", "हळद": "turmeric", "इलायची": "cardamom", "वेलची": "cardamom",
    "धनिया": "coriander", "धणे": "coriander", "मिर्च": "chilli", "मिरची": "chilli", "चाय": "tea", "चहा": "tea", "chai": "tea",
    "अदरक": "ginger", "आले": "ginger", "लहसुन": "garlic", "लसूण": "garlic", "कपास": "cotton", "कापूस": "cotton", "सूती": "cotton",
    "kapas": "cotton", "चीनी": "sugar", "साखर": "sugar", "गेहूं": "wheat", "गहू": "wheat", "आम": "mango", "आंबा": "mango", "केला": "banana",
    "केळी": "banana", "सेब": "apple", "सफरचंद": "apple", "अंगूर": "grapes", "द्राक्षे": "grapes", "प्याज": "onion", "कांदा": "onion",
    "आलू": "potato", "बटाटा": "potato", "झींगा": "shrimp", "कोळंबी": "shrimp", "मछली": "fish", "मासे": "fish", "चमड़ा": "leather",
    "चामडे": "leather", "जूते": "footwear", "दवा": "medicament", "औषध": "medicament",
    "पावडर": "powder", "पाउडर": "powder", "ताजे": "fresh", "ताजा": "fresh", "सूखा": "dried", "सुका": "dried", "बीज": "seeds", "बिया": "seeds",
}
_LOCAL_RX = re.compile("|".join(re.escape(k) for k in sorted(LOCAL_WORDS, key=len, reverse=True)), re.I)


def to_english(text: str) -> str:
    """Replace known Hindi/Marathi product words with the English the tariff uses; other text is left as it is."""
    return _LOCAL_RX.sub(lambda m: f" {LOCAL_WORDS[m.group(0).lower()] if m.group(0).lower() in LOCAL_WORDS else LOCAL_WORDS[m.group(0)]} ", text or "")


def analyse(text: str) -> dict:
    """Read a piece of tariff or product text.

    pos: [(stem, segment, low)] in reading order, without negated, stop or numeric words. A segment ends at ";" (the first segment names the
         goods, later ones qualify them); low is True for words after "packed in / supplied as", which describe packing, not the goods;
    neg: stems that the text rules out ("not crushed", "non-parboiled", "other than X", "excluding Y");
    joins: hyphen compounds written as one word (hand-bag -> handbag);
    loose: words that occur only inside a hyphen compound (the "apple" of "custard-apple"), which name the goods less surely."""
    t = (text or "").lower().replace("\u2019", "'").replace("'s ", " ")
    pos, neg, joins, parted, alone = [], set(), set(), set(), set()
    for si, segment in enumerate(t.split(";")):
        low = False
        for clause in (c for c in _CLAUSE.split(segment) if c.strip()):
            negate, prev = False, ""
            for word in _WORD.findall(clause.replace("/", " ")):
                if word in NEG_CUES or (word == "than" and prev == "other"):
                    negate = True
                    prev = word
                    continue
                if word in PACK_CUES:
                    low = True
                parts = word.split("-")
                prev = word
                if parts[0] == "non" and len(parts) > 1:
                    neg.update(stem(x) for x in parts[1:] if x.isalpha() and len(x) > 1 and x not in STOP)
                    continue
                compound = len(parts) > 1 and all(x.isalpha() for x in parts)
                if compound:
                    joins.add(stem("".join(parts)))
                for x in parts:
                    if not x.isalpha() or len(x) < 2 or x in STOP:
                        continue
                    s = stem(x)
                    (parted if compound else alone).add(s)
                    if negate:
                        neg.add(s)
                    else:
                        pos.append((s, si, low))
    return {"pos": pos, "neg": neg, "joins": joins, "loose": parted - alone}


def words(text: str) -> list[str]:
    a = analyse(text)
    return [w for w, _, _ in a["pos"] if w not in NOISE]


@lru_cache
def lines() -> dict[str, dict]:
    with open(CSV, encoding="utf-8") as fh:
        return {r["hs_code"]: r for r in csv.DictReader(fh)}


def get(code: str | None) -> dict | None:
    return lines().get(code or "")


class _Index:
    """Everything the search needs, built once from the current lines (and the curated supplement)."""

    def __init__(self, supplement: tuple):
        self.codes, self.rows = [], []
        self.own, self.own_pairs, self.kw, self.own_neg, self.head_of, self.loose = [], [], [], [], [], []
        self.is_other, self.residual = [], []
        self.heads: list[dict] = []  # per heading: tokens, pairs, neg, rows
        head_ids: dict[str, int] = {}
        self.post: dict[str, dict[int, float]] = defaultdict(dict)  # token -> {row: credit}
        self.headpost: dict[str, list[int]] = defaultdict(list)  # token -> [heading ids]
        fam: dict[str, set] = defaultdict(set)  # token -> headings that mention it anywhere
        extra = {c: (t, k) for c, t, k in supplement}
        todo = [(c, r) for c, r in lines().items() if r["status"] == "current"]
        todo += [(c, dict(hs_code=c, description=t, heading="", status="curated")) for c, (t, k) in extra.items() if c not in lines() or lines()[c]["status"] != "current"]
        for code, r in todo:
            hid = head_ids.setdefault(r["heading"] or f"~{code}", len(head_ids))
            if hid == len(self.heads):
                a = analyse(r["heading"])
                toks = [w for w, _, _ in a["pos"] if w not in NOISE] + list(a["joins"])
                self.heads.append(dict(tokens=set(toks), pairs={f"{x} {y}" for (x, _, _), (y, _, _) in zip(a["pos"], a["pos"][1:])}, neg=a["neg"], rows=[]))
            d = len(self.codes)
            a = analyse(r["description"])
            own = [w for w, _, _ in a["pos"] if w not in NOISE]
            kw = []
            if code in extra:
                ka = analyse(extra[code][1].replace(";", " , "))
                kw = [w for w, _, _ in ka["pos"]] + list(ka["joins"])
                if r["status"] == "curated":
                    own = own + kw
                    kw = []
            self.codes.append(code)
            self.rows.append(r)
            self.own.append(frozenset(own) | a["joins"])
            self.loose.append(a["loose"])
            self.own_pairs.append({f"{x} {y}" for x, y in zip(own, own[1:])})
            self.kw.append(frozenset(kw))
            sub = analyse(r.get("subheading", ""))
            sub_words = [w for w, _, _ in sub["pos"] if w not in NOISE]
            self.own_neg.append(a["neg"] | sub["neg"])
            self.head_of.append(hid)
            self.heads[hid]["rows"].append(d)
            text = r["description"].strip().lower()
            self.is_other.append(bool(re.match(r"^others?\b", text)) or not own)
            self.residual.append(len(code) - len(code.rstrip("9")))
            for w in self.own[d]:
                self.post[w][d] = LOOSE_CREDIT if w in self.loose[d] else 1.0
                fam[w].add(hid)
            for w in sub_words:
                if self.post[w].get(d, 0) < SUB_CREDIT:
                    self.post[w][d] = SUB_CREDIT
                fam[w].add(hid)
            for w in self.kw[d]:
                self.post[w][d] = max(self.post[w].get(d, 0), KW_CREDIT)
                fam[w].add(hid)
        for hid, h in enumerate(self.heads):
            for w in h["tokens"]:
                self.headpost[w].append(hid)
                fam[w].add(hid)
        self.n_heads = len(self.heads)
        self.rarity = {w: min(7.0, max(0.7, math.log(1 + self.n_heads / len(h)))) for w, h in fam.items()}
        self.vocab = [w for w in self.rarity if len(w) >= 5]


@lru_cache(maxsize=4)
def _index(supplement: tuple = ()) -> _Index:
    return _Index(supplement)


def known(word: str) -> bool:
    return stem(word.lower()) in _index().rarity


def _expand(token: str, idx: _Index) -> list[tuple[str, float]]:
    """The token itself plus everyday synonyms and a spelling repair for a word the tariff does not use."""
    alts = [(token, 1.0)]
    for syn in SYNONYMS.get(token, "").split():
        for w, _, _ in analyse(syn)["pos"]:
            alts.append((w, 0.85))
    if token not in idx.rarity and len(token) >= 5:
        hit = process.extractOne(token, idx.vocab, scorer=fuzz.ratio, score_cutoff=88)
        if hit:
            alts.append((hit[0], 0.8))
    return alts


def _parse_query(query: str, idx: _Index) -> dict:
    inner = " ".join(re.findall(r"\(([^)]*)\)", query))  # synonyms or varieties given in brackets: they help, never hurt
    main = re.sub(r"\([^)]*\)", " ", query).strip() or inner
    a = analyse(main)
    joined = a["joins"]
    # head noun: last word before the first preposition of the opening phrase ("face cream for women" -> cream)
    head_noun = None
    for x in _WORD.findall(_CLAUSE.split(main.lower().split(";")[0])[0].replace("/", " ")):
        if x in PREPOSITIONS or x in PACK_CUES:
            break
        if x.split("-")[0] != "non" and x.isalpha() and x not in STOP and stem(x) not in NOISE:
            head_noun = stem(x)
    adjacent = {f"{x}{y}" for (x, _, _), (y, _, _) in zip(a["pos"], a["pos"][1:])}  # "hand bag" may be written handbag in the tariff
    opt_words = [w for w, _, _ in analyse(inner)["pos"] if w not in NOISE] if inner and main != inner else []
    entries = [(w, seg, low, True) for w, seg, low in a["pos"] if w not in NOISE] + [(o, 0, False, False) for o in opt_words]
    terms, seen = [], set()
    for w, seg, low, required in entries:
        if w in seen:
            continue
        seen.add(w)
        alts = _expand(w, idx)
        alts += [(j, 0.95) for j in (joined | adjacent) if j in idx.rarity and (j.startswith(w) or j.endswith(w))]
        have = [idx.rarity[t] for t, _ in alts if t in idx.rarity]
        terms.append(dict(label=w, alts=alts, required=required, known=bool(have), rarity=max(have, default=0.0), weight=0.0,
                          seg=seg, low=low, head=(w == head_noun), generic=w in GENERIC))
    known_w = [t["rarity"] for t in terms if t["known"] and t["required"]]
    if not known_w:
        return {"terms": [], "neg": set(), "pairs": [], "states": set()}
    unknown_w = max(1.0, 0.3 * max(known_w))
    for t in terms:
        base = t["rarity"] if t["known"] else unknown_w
        t["weight"] = (base * (0.5 if t["seg"] else 1.0) * (0.35 if t["low"] else 1.0) * (1.4 if t["head"] else 1.0)
                       * (0.5 if t["generic"] else 1.0) * (1.0 if t["required"] else 0.5))
    pos_words = {t["label"] for t in terms}
    neg = {n for n in a["neg"] if n not in pos_words}
    pairs = [f"{x} {y}" for (x, s1, _), (y, s2, _) in zip(a["pos"], a["pos"][1:]) if s1 == s2 and x not in NOISE and y not in NOISE]
    states = {s for g in STATES for s in g if s in pos_words}
    return {"terms": terms, "neg": neg, "pairs": pairs, "states": states}


def _state_conflict(q_states: set, doc_words: set) -> bool:
    for g in STATES:
        asked = g & q_states
        if asked and not (g & doc_words) and any(o & doc_words for o in STATES if o is not g):
            return True
    for a, b in OTHER_AXES:
        for x, y in ((a, b), (b, a)):
            if (x & q_states) and not (x & doc_words) and (y & doc_words):
                return True
    return False


def search(query: str, limit: int = 5, supplement: tuple = ()) -> list[dict]:
    """Up to `limit` current tariff lines, best first. supplement: curated (code, text, keywords) rows to match as well."""
    idx = _index(supplement)
    q = _parse_query(to_english(query), idx)
    terms = q["terms"]
    if not terms:
        return []
    req_total = sum(t["weight"] for t in terms if t["required"])
    acc: dict[int, float] = defaultdict(float)
    hit: dict[int, list[tuple[int, float]]] = defaultdict(list)
    for ti, t in enumerate(terms):
        best: dict[int, float] = {}
        for tok, f in t["alts"]:
            for d, lv in idx.post.get(tok, {}).items():
                if best.get(d, 0) < lv * f:
                    best[d] = lv * f
            for hid in idx.headpost.get(tok, ()):
                v = HEAD_CREDIT * f
                for d in idx.heads[hid]["rows"]:
                    if best.get(d, 0) < v:
                        best[d] = v
        share = t["weight"] * (1.0 if t["required"] else 1.0)
        for d, c in best.items():
            acc[d] += share * c
            hit[d].append((ti, c))
    ranked = sorted(acc, key=lambda d: -acc[d])[:200]
    out = []
    for d in ranked:
        s = min(1.0, acc[d] / req_total)
        h = idx.heads[idx.head_of[d]]
        own_hit = [ti for ti, c in hit[d] if c >= KW_CREDIT * 0.8 and terms[ti]["required"]]
        matched = [terms[ti]["label"] for ti, c in sorted(hit[d]) if terms[ti]["required"]]
        # a pair of query words that sit side by side in the line's text ("ceiling fan") is stronger than the two words apart
        bonus = 0.0
        for p in q["pairs"]:
            bonus += 0.05 if p in idx.own_pairs[d] else 0.025 if p in h["pairs"] else 0
        s += min(bonus, 0.12)
        text_words = idx.own[d] | idx.kw[d] | h["tokens"]
        pen = 0.0
        for n in q["neg"]:  # the product is stated not to be this
            pen += 0.15 if n in idx.own[d] else 0.05 if n in h["tokens"] else 0
        s -= min(pen, 0.3)
        doc_neg = idx.own_neg[d] | h["neg"]  # the tariff line itself rules this out ("excluding fish fillets")
        if any(terms[ti]["label"] in doc_neg and terms[ti]["label"] not in text_words for ti, _ in hit[d] if terms[ti]["required"]):
            s -= 0.2
        if q["states"] and _state_conflict(q["states"], text_words):
            s -= 0.18
        if not (CLASS_WORDS & {t["label"] for t in terms}) and CLASS_WORDS & (idx.own[d] | h["tokens"]):
            s -= 0.15
        heading_only = not own_hit
        if heading_only and not idx.is_other[d]:
            s -= 0.04  # a specific line that does not describe the product ranks below the catch-all "Other"
        s += 0.002 * idx.residual[d] if idx.is_other[d] else 0
        score = round(MAX_SCORE * max(0.0, min(1.0, s)))
        out.append((s, idx.codes[d], dict(idx.rows[d], score=min(score, 55) if heading_only else score, matched=matched, heading_only=heading_only)))
    out.sort(key=lambda x: (-x[0], x[1]))
    return [r for _, _, r in out[:limit]]


def siblings(code: str) -> list[str]:
    """Current lines under the same 6-digit sub-heading (or heading), for a code that no longer exists."""
    cur = [c for c, r in lines().items() if r["status"] == "current"]
    return [c for c in cur if c[:6] == code[:6]][:4] or [c for c in cur if c[:4] == code[:4]][:4]
