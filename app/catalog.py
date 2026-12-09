"""Product search over the catalogue, tolerant of how retailers talk.

Retailers say "Parachute small bottle", "Saffola paanch litre", "Set Wet
gel", or the speech recogniser returns Devanagari ("पैराशूट 500 एमएल").
This module turns such phrases into ranked SKU candidates and says when the
phrase is ambiguous, so that the agent asks instead of guessing (CS12).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .data_store import DataStore, Product

# Spoken / transliterated aliases -> canonical tokens.
ALIASES = {
    "पैराशूट": "parachute", "पैराशुट": "parachute", "parashoot": "parachute", "parashut": "parachute",
    "सफोला": "saffola", "सफ़ोला": "saffola", "safola": "saffola",
    "लिवॉन": "livon", "लिवोन": "livon", "लिवान": "livon",
    "सेटवेट": "setwet", "सेट": "set", "वेट": "wet",
    "निहार": "nihar",
    "तेल": "oil", "नारियल": "coconut", "nariyal": "coconut", "tel": "oil",
    "ओट्स": "oats", "मसाला": "masala", "शहद": "honey", "shahad": "honey", "जेल": "gel", "डियो": "deo",
    "क्रीम": "cream", "सीरम": "serum", "गोल्ड": "gold", "एक्टिव": "active", "जैस्मिन": "jasmine",
    "चमेली": "jasmine", "chameli": "jasmine", "एलोवेरा": "aloe", "aloevera": "aloe", "पीनट": "peanut",
    "बटर": "butter", "deodorant": "deo", "deodrant": "deo", "spray": "deo",
    "litre": "l", "liter": "l", "ltr": "l", "लीटर": "l", "litres": "l", "liters": "l",
    "ml": "ml", "एमएल": "ml", "gm": "g", "gram": "g", "grams": "g", "ग्राम": "g", "kilo": "kg", "किलो": "kg",
    "chhota": "small", "chota": "small", "छोटा": "small", "chhoti": "small", "छोटी": "small",
    "bada": "big", "badi": "big", "बड़ा": "big", "बड़ी": "big", "large": "big",
}
SIZE_WORDS = {"small", "big", "medium"}

# Keywords that identify a product line (beyond the brand).
LINE_KEYWORDS = {
    "P001": {"coconut", "oil"}, "P002": {"coconut", "oil"}, "P003": {"coconut", "oil"},
    "P004": {"jasmine", "advansed", "advanced"}, "P005": {"aloe", "vera", "advansed", "advanced"},
    "P006": {"gold"}, "P007": {"gold"}, "P008": {"active"},
    "P009": {"oats"}, "P010": {"oats"}, "P011": {"masala", "oats"},
    "P012": {"serum"}, "P013": {"serum"}, "P014": {"gel", "hair"}, "P015": {"deo"},
    "P016": {"cream", "hair"}, "P017": {"coconut", "oil", "naturals"}, "P018": {"coconut", "oil", "naturals"},
    "P019": {"honey"}, "P020": {"peanut", "butter"},
}


@dataclass
class SearchHit:
    sku_id: str
    product: str
    pack_size: str
    score: float
    matched: list[str]


def _pack_quantity(pack_size: str) -> tuple[float, str]:
    """'500 ml' -> (500, 'ml'); '1 litre' -> (1000, 'ml'); '1 kg' -> (1000, 'g')."""
    m = re.match(r"\s*([\d.]+)\s*([a-zA-Z]+)", pack_size)
    if not m:
        return 0.0, ""
    num, unit = float(m.group(1)), m.group(2).lower()
    if unit.startswith("l"):
        return num * 1000, "ml"
    if unit == "kg":
        return num * 1000, "g"
    return num, unit


def normalise(text: str) -> list[str]:
    text = text.lower().replace("-", " ")
    text = re.sub(r"(\d)\s*(ml|l|ltr|litre|liter|g|gm|kg)\b", r"\1 \2", text)
    tokens = re.findall(r"[\wऀ-ॿ]+", text)
    out = []
    for t in tokens:
        t = ALIASES.get(t, t)
        out.extend(t.split())
    joined = " ".join(out).replace("set wet", "setwet")
    return joined.split()


def _requested_size(tokens: list[str]) -> tuple[float, str] | None:
    for i, t in enumerate(tokens):
        if re.fullmatch(r"[\d.]+", t) and i + 1 < len(tokens) and tokens[i + 1] in {"ml", "l", "g", "kg"}:
            num, unit = float(t), tokens[i + 1]
            if unit == "l":
                return num * 1000, "ml"
            if unit == "kg":
                return num * 1000, "g"
            return num, unit
    if "half" in tokens and "l" in tokens:
        return 500.0, "ml"
    return None


class Catalog:
    def __init__(self, store: DataStore):
        self.store = store

    def search(self, query: str, limit: int = 5) -> dict:
        tokens = normalise(query)
        size = _requested_size(tokens)
        size_word = next((t for t in tokens if t in SIZE_WORDS), None)
        hits: list[SearchHit] = []
        for p in self.store.products.values():
            score, matched = 0.0, []
            brand_tok = p.brand.lower().replace(" ", "")
            if brand_tok in tokens:
                score += 3
                matched.append("brand")
            kw = LINE_KEYWORDS.get(p.sku_id, set())
            k = len(kw & set(tokens))
            if k:
                score += 1.5 * k
                matched.append("product line")
            if "naturals" not in tokens and p.brand == "Nihar" and brand_tok not in tokens:
                score -= 1  # "coconut oil" alone means Parachute in most outlets
            if size:
                q, unit = _pack_quantity(p.pack_size)
                if unit == size[1] and abs(q - size[0]) < 1e-6:
                    score += 3
                    matched.append("pack size")
                elif score > 0:
                    score -= 1.5
            if score > 0:
                hits.append(SearchHit(p.sku_id, p.display, p.pack_size, round(score, 2), matched))
        hits.sort(key=lambda h: -h.score)
        hits = hits[:limit]

        ambiguous = False
        note = ""
        if hits:
            top = hits[0].score
            tied = [h for h in hits if abs(h.score - top) < 0.01]
            if len(tied) > 1:
                ambiguous = True
                note = "Several SKUs match equally; ask which one (pack size / variant)."
            if size_word and not size:
                ambiguous = True
                note = f"Retailer said '{size_word}' without a pack size; confirm the exact pack."
        else:
            note = "No catalogue match. Ask the retailer to repeat the product name."
        return {
            "query": query,
            "candidates": [h.__dict__ for h in hits],
            "needs_clarification": ambiguous or not hits,
            "note": note,
        }

    def product(self, sku_id: str) -> Product | None:
        return self.store.products.get(sku_id)
