"""Safe deterministic natural-language property search parsing."""
import re

from .seed import LOCALITIES

ALLOWED = {"transaction_type", "property_type", "bedrooms", "locality", "max_amount", "min_amount", "vacant_this_month"}
PROPERTY_TYPES = {"apartment": "Apartment", "flat": "Apartment", "house": "House", "builder floor": "Builder Floor"}


def validate_filters(data):
    """Return only well-typed, allow-listed search filters."""
    if not isinstance(data, dict):
        return {}
    result = {}
    if data.get("transaction_type") in ("rent", "sale"):
        result["transaction_type"] = data["transaction_type"]
    if data.get("property_type") in ("Apartment", "Builder Floor", "House"):
        result["property_type"] = data["property_type"]
    bedrooms = data.get("bedrooms")
    if type(bedrooms) is int and 1 <= bedrooms <= 10:
        result["bedrooms"] = bedrooms
    locality = data.get("locality")
    if isinstance(locality, str):
        known = next((name for name in LOCALITIES if name.casefold() == locality.strip().casefold()), None)
        if known:
            result["locality"] = known
    for key in ("max_amount", "min_amount"):
        value = data.get(key)
        if type(value) is int and value > 0:
            result[key] = value
    if type(data.get("vacant_this_month")) is bool and data["vacant_this_month"]:
        result["vacant_this_month"] = True
    return result


def _amount(value):
    text = value.lower().replace(",", "").strip()
    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(crore|cr|lakh|lac|k)?", text)
    if not match:
        return None
    number = float(match.group(1))
    multiplier = {"k": 1_000, "lakh": 100_000, "lac": 100_000, "crore": 10_000_000, "cr": 10_000_000}.get(match.group(2), 1)
    total = int(number * multiplier)
    return total if total > 0 else None


def parse_search(text):
    """Extract supported fields from plain text; text is never treated as code."""
    if not isinstance(text, str):
        return {}
    source = text.casefold()
    filters = {}
    m = re.search(r"\b(\d{1,2})\s*(?:bhk|bedrooms?|beds?)\b", source)
    if m:
        filters["bedrooms"] = int(m.group(1))
    if re.search(r"\b(rent|to\s+let|rental)\b", source):
        filters["transaction_type"] = "rent"
    elif re.search(r"\b(sale|buy|for\s+sale)\b", source):
        filters["transaction_type"] = "sale"
    for phrase, kind in PROPERTY_TYPES.items():
        if re.search(r"\b" + re.escape(phrase) + r"s?\b", source):
            filters["property_type"] = kind
            break
    amount_re = r"(\d+(?:\.\d+)?\s*(?:crore|cr|lakh|lac|k)?)"
    m = re.search(r"\b(?:under|below|up\s+to|max(?:imum)?)\s+" + amount_re, source)
    if m:
        amount = _amount(m.group(1))
        if amount:
            filters["max_amount"] = amount
    else:
        m = re.search(r"\b" + amount_re + r"\b", source)
        if m:
            amount = _amount(m.group(1))
            if amount:
                filters["max_amount"] = amount
    for locality in LOCALITIES:
        if re.search(r"\b" + re.escape(locality.casefold()) + r"\b", source):
            filters["locality"] = locality
            break
    elif_unknown = False
    loc = re.search(r"\b(?:in|at)\s+([a-z][a-z ]{2,30}?)(?=\s+(?:under|below|up\s+to|for|with)\b|[,.!?]|$)", source)
    if loc and not any(name.casefold() in loc.group(1).strip() for name in LOCALITIES):
        elif_unknown = True
    if re.search(r"\b(?:vacant|available)\s+this\s+month\b", source):
        filters["vacant_this_month"] = True
    return validate_filters(filters)
