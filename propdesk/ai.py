"""Safe description drafts and deterministic natural-language search parsing."""
import os
import re

from .seed import LOCALITIES

DESCRIPTION_FIELDS = ("transaction_type", "property_type", "bedrooms", "bathrooms", "area_sqft",
                      "locality", "furnishing", "age_years", "asking_price", "asking_rent")
TEMPLATE_LABEL = "Template draft (no AI model used)"


def build_description_prompt(prop, amenities=""):
    """Build a Gemini prompt from an explicit allowlist of non-personal listing fields."""
    fields = {name: getattr(prop, name, None) for name in DESCRIPTION_FIELDS}
    return ("Write a concise property listing description using only the supplied facts. "
            "Do not invent amenities, distances, nearby places, or facilities. Do not add facts not supplied.\n"
            f"Property fields: {fields}\nUser-provided amenity text: {amenities.strip()}")


def generate_description(prop, amenities=""):
    """Generate an unapproved description using Gemini when configured, else a labelled template."""
    prompt = build_description_prompt(prop, amenities)
    key, model = os.getenv("GEMINI_API_KEY"), os.getenv("GEMINI_MODEL")
    if key and model:
        try:
            from google import genai
            response = genai.Client(api_key=key).models.generate_content(model=model, contents=prompt)
            result = (response.text or "").strip()
            if result:
                return result
        except Exception:
            pass
    room_text = f"{prop.bedrooms} bedroom, {prop.bathrooms} bathroom"
    amount = prop.asking_price if prop.transaction_type == "sale" else prop.asking_rent
    amount_label = "asking price" if prop.transaction_type == "sale" else "monthly rent"
    facts = f"{prop.property_type} in {prop.locality}, {room_text}, {prop.area_sqft} sq ft, {prop.furnishing.lower()} furnishing."
    if amount:
        facts += f" {amount_label.title()}: ₹{amount:,}."
    if amenities.strip():
        facts += f" User-provided amenities: {amenities.strip()}."
    return f"{TEMPLATE_LABEL}\n\n{facts}"


def approve_description(prop, approved_at):
    """Approve a current draft; reject every other status."""
    if prop.description_status != "draft":
        raise ValueError("Only a draft description can be approved.")
    prop.description_status = "approved"
    prop.description_approved_at = approved_at


def discard_description(prop):
    if prop.description_status != "draft":
        raise ValueError("Only a draft description can be discarded.")
    prop.description = None
    prop.description_status = "none"
    prop.description_approved_at = None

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
