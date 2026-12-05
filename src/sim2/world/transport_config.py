"""Validation for authored transport maps and time windows."""

from __future__ import annotations

from typing import Any


def transport_errors(config: Any, locations: set[str], agents: set[str]) -> list[str]:
    if not isinstance(config, dict):
        return ["scheduled_transport must be an object"]
    fields = ("places", "people", "roles", "cargo", "time", "labels", "commands", "messages", "supplies")
    if any(not isinstance(config.get(key), dict) or not config[key] for key in fields):
        return ["scheduled_transport needs places, people, roles, cargo, time and presentation maps"]
    places, people, roles, cargo, time = (config[name] for name in fields[:5])
    errors = []

    def point(value: Any) -> bool:
        return isinstance(value, list) and len(value) == 2 and all(type(item) in (int, float) and 0 <= item <= 100 for item in value)

    if any(not point(config.get(name)) for name in ("bridge_point", "boat_point")):
        errors.append("scheduled_transport bridge_point and boat_point must be percentage coordinates")
    if any(not isinstance(row, dict) or not isinstance(row.get("name"), str) or not point(row.get("point"))
           for row in places.values()):
        errors.append("scheduled_transport places need names and percentage coordinates")
    if any(not isinstance(row, dict) or not isinstance(row.get("place"), str)
           or row["place"] not in locations or not point(row.get("point"))
           for row in people.values()) or set(people) - agents:
        errors.append("scheduled_transport people need known agents, places and percentage coordinates")
    if any(not isinstance(roles.get(role), str) or roles[role] not in people
           for role in ("keeper", "pilot", "owner", "receiver", "apprentice", "relief")):
        errors.append("scheduled_transport roles must bind each required position to a resident")
    if any(not isinstance(config.get(key), str) or config[key] not in places for key in ("origin", "landing", "berth")):
        errors.append("scheduled_transport origin, landing and berth must use map places")
    if any(not isinstance(config.get(key), str) or config[key] not in cargo for key in ("boat_cargo", "repair_cargo")):
        errors.append("scheduled_transport boat_cargo and repair_cargo must use declared cargo")
    if len(cargo) != 2 or any(not isinstance(row, dict) or not isinstance(row.get("destination"), str)
                              or row["destination"] not in places
                              or not isinstance(row.get("label"), str)
                              or any(type(row.get(key)) is not int or row[key] < 1 for key in ("units", "load"))
                              for row in cargo.values()):
        errors.append("scheduled_transport needs two cargo loads with named destinations and positive sizes")
    slots = [time.get(key) for key in ("start", "lock", "land", "return", "back", "close")]
    if (any(type(value) is not int or not 0 <= value < 1440 for value in slots)
            or slots != sorted(set(slots)) or type(time.get("action")) is not int or time["action"] < 1):
        errors.append("scheduled_transport times must form an ordered daily schedule")
    nights = config.get("nights", [])
    if (not isinstance(nights, list) or not 2 <= len(nights) <= 14
            or any(not isinstance(row, dict) or not isinstance(row.get("title"), str)
                   or not isinstance(row.get("brief"), str) or any(
                       type(row.get(key)) is not int or row[key] < 0 for key in (*cargo, "oil")
                   ) for row in nights)):
        errors.append("scheduled_transport nights must declare titles, briefings and nonnegative arrivals")
    for key in ("initial_oil", "bridge_capacity", "repair_quantity", "extra_slot_night", "restricted_walk_night", "upkeep_night"):
        if type(config.get(key)) is not int or config[key] < int(key != "initial_oil"):
            errors.append(f"scheduled_transport {key} needs a valid integer")
    if "campaign" in config:
        from .campaign_config import campaign_errors
        errors.extend(campaign_errors(config["campaign"], set(people)))
    return errors
