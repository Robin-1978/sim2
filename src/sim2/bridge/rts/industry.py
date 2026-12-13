"""Offline synthesis uses the same public records and admission checks as the council."""
from __future__ import annotations

from ...world.rts.industry import Charter


def propose_charter(work: dict) -> dict | None:
    previous = work["predecessors"]
    shortage = work["market_short"] or work["pressure"] == "order.expired"
    # Once an industry is used, the next season can use its output as feedstock.
    wood = shortage or not previous or (previous[-1].get("uses") and previous[-1]["material"] == "grain")
    material = "wood" if wood else "grain"
    admission = "relief" if shortage else "open" if not previous else "carrier"
    allocation = "shortage" if shortage or not previous else "harvest"
    suffix = str(work["season"])
    proposal = {"statute": ("济困令" if shortage else "同业约") + suffix,
            "industry": "农具业" if wood else "营林业", "material": material,
            "building": "水碓坊" if wood else "山行栈", "product": ("耕具" if wood else "山粮") + suffix,
            "admission": admission, "allocation": allocation, "reserve": 1 + (work["season"] - 1) % 3,
            "target": 6 if wood else 4, "form": "hall" if wood else "tower"}

    if previous and "uses" in previous[-1]:
        proposal["process"] = [{"module": "mill", "name": "风磨"}]
        if previous[-1]["uses"]:
            proposal["process"].append({"module": "loft" if allocation == "harvest" else "dryer", "name": "晾制"})
    excluded = {tuple(item) for item in work.get("older_signatures", [])}
    for prior in previous:
        excluded.add(Charter.model_validate({k: prior[k] for k in Charter.model_fields if k in prior}).signature)
    for method in (allocation, "harvest" if allocation == "shortage" else "shortage"):
        for target in dict.fromkeys((proposal["target"], 5, 6, 4, 3, 2, 1)):
            for reserve in dict.fromkeys((proposal["reserve"], 1, 2, 3, 4, 5)):
                candidate = dict(proposal, allocation=method, reserve=reserve, target=target)
                if method != allocation:
                    candidate["process"] = [{"module": "press", "name": "合压"}]
                if Charter.model_validate(candidate).signature not in excluded:
                    return candidate
    return None


def investment(view: dict) -> dict | None:
    industry = view.get("industry", {})
    side = view["faction"]
    if side in industry.get("branches", {}):
        return None
    home = view["stocks"][view["factions"][side]["home"]]
    for offer in industry.get("options", []):
        law = industry["charters"][offer["parameters"]["charter"]]
        required = law["reserve"] + int(law["material"] == "wood")
        if (home.get("wood", 0) >= 2 and home.get(law["material"], 0) >= required + law["input_amount"]
                and home.get(law["output"], 0) < law["target"]):
            return offer
    return None
