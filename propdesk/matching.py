"""Deterministic requirement-to-property matching using database fields only."""


def match_requirement(requirement, properties):
    """Return ``[(property, reasons), ...]`` for available property matches."""
    if getattr(requirement, "status", "Active") != "Active":
        return []

    matches = []
    for prop in properties:
        if prop.status != "Available" or prop.transaction_type != requirement.transaction_type:
            continue
        if requirement.property_type and prop.property_type != requirement.property_type:
            continue
        if requirement.locality and prop.locality != requirement.locality:
            continue
        if requirement.bedrooms_min is not None and prop.bedrooms < requirement.bedrooms_min:
            continue
        if requirement.bedrooms_max is not None and prop.bedrooms > requirement.bedrooms_max:
            continue
        if requirement.area_min is not None and prop.area_sqft < requirement.area_min:
            continue
        if requirement.area_max is not None and prop.area_sqft > requirement.area_max:
            continue
        amount = prop.asking_price if prop.transaction_type == "sale" else prop.asking_rent
        if amount is None:
            continue
        if requirement.budget_min is not None and amount < requirement.budget_min:
            continue
        if requirement.budget_max is not None and amount > requirement.budget_max:
            continue
        if requirement.needed_by is not None and prop.available_from > requirement.needed_by:
            continue

        reasons = []
        if requirement.locality:
            reasons.append("Locality OK")
        if requirement.budget_min is not None or requirement.budget_max is not None:
            reasons.append("Budget OK")
        if requirement.bedrooms_min is not None or requirement.bedrooms_max is not None:
            reasons.append(f"{prop.bedrooms} bedrooms OK")
        if requirement.property_type:
            reasons.append("Property type OK")
        if requirement.area_min is not None or requirement.area_max is not None:
            reasons.append("Area OK")
        if requirement.needed_by is not None:
            reasons.append("Available by needed date OK")
        matches.append((prop, reasons))
    return matches


def match_property(prop, requirements):
    """Return active matching requirements for one property, with reasons."""
    return [(requirement, reasons) for requirement in requirements
            for matched_prop, reasons in match_requirement(requirement, [prop])
            if matched_prop is prop]
