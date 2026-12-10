"""Translate visible construction funding options into existing faction commands."""

from __future__ import annotations


def closed_project_funding(projects: dict, action: str, object_id: str, parameters: dict) -> bool:
    if action == "invest":
        project_id = object_id
    elif action in {"haul", "offer_exchange"}:
        project_id = parameters.get("project")
    else:
        return False
    if not isinstance(project_id, str) or not project_id:
        return False
    project = projects.get(project_id, {})
    return project.get("state") != "approved" or project.get("funding", {}).get("wood_needed") == 0


def project_orders(view: dict, entrances: list[str]) -> dict:
    town = view["market"]["node"]
    result = {}
    for project in view["projects"].values():
        if not (funding := project.get("funding")):
            continue
        key, site = project["id"], project["site"]
        new_entries = [edge for edge in project["built_edges"] if edge not in entrances
                       and town in view["edges"][edge]["ends"]]
        drafts = []
        delivery_seconds = {}
        if local := funding["available_local_wood"]:
            drafts.append({"action": "invest", "object_id": key, "parameters": {"wood": local}})
        work = funding["work"]
        worker = ""
        if work:
            worker, next_step = min(work.items(), key=lambda item: (
                item[1].get("return_to_site", item[1]["finish"]), item[0]))
            drafts.append({"action": next_step["action"], "object_id": worker, "parameters": {"project": key}})
        for unit, offer in funding["deliveries"].items():
            if unit == worker:
                continue
            build = (offer["can_build"] and not any(shipment["will_build"] for shipment in funding["shipments"]))
            delivery_seconds[unit] = offer["seconds_to_contribute"]
            draft = {"action": "haul", "object_id": unit,
                     "parameters": {"source": offer["source"], "target": site, "resource": "wood",
                                    "amount": offer["wood"], "already_loaded": offer["already_loaded"],
                                    "project": key, "build_after_funding": build}}
            active = view["units"][unit]["job"]
            if active:
                draft["replaces"] = active["command_id"]
            drafts.append(draft)
        if drafts or funding["shipments"]:
            result[key] = {"site": site, "unfunded_wood": funding["wood_needed"], "new_entries": new_entries,
                           "wood_in_transit": funding["shipments"], "delivery_seconds": delivery_seconds,
                           "work": work, "survey_required": bool(project["survey_node"] and not project["surveyed"]),
                           "remaining_work_seconds": project["work_seconds"] - project["progress"], "drafts": drafts}
    return result
