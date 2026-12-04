"""Validate and reproduce the area editor's custom weights for saved snapshots."""

from fastapi import HTTPException

from common.catalog import grade


def weighted_score(terms):
    """Use integer tenths and half-weight units. Round adjusted scores half-up."""
    terms = [(round(score * 10), round(weight * 2)) for score, weight in terms if score is not None and weight > 0]
    total = sum(weight for _, weight in terms)
    if not total:
        return None
    numerator = sum(score * weight for score, weight in terms)
    return ((2 * numerator + total) // (2 * total)) / 10


def apply_parameter_weights(report: dict, weights: dict[str, float]) -> dict:
    eligible = {p["key"]: p["default_weight"] for c in report["categories"] for p in c["params"]
                if p["score"] is not None and p.get("default_weight", 0) > 0}
    if weights.keys() - eligible.keys():
        raise HTTPException(422, "Weights can only be changed for scored indicators in this area.")
    changes = {key: value for key, value in weights.items() if value != eligible[key]}
    if not changes:
        return report

    categories = []
    for category in report["categories"]:
        if not any(p["key"] in changes for p in category["params"]):
            categories.append(category)
            continue
        params = [dict(p, weight=changes[p["key"]]) if p["key"] in changes else p for p in category["params"]]
        score = weighted_score((p["score"], p.get("weight", p.get("default_weight", 0))) for p in params)
        letter, level = grade(score)
        categories.append(dict(category, params=params, score=score, grade=letter, level=level))

    score = weighted_score((c["score"], round(c["weight"] * 100)) for c in categories)
    letter, level = grade(score)
    return dict(report, categories=categories, overall=dict(report["overall"], score=score, grade=letter, level=level),
                score_adjustment=dict(weights=changes, default_score=report["overall"]["score"]))
