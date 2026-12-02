"""Lower package roles, cast and contracts to existing runtime definitions."""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .layout import document_reference
from .snapshot import package_document


class Position(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    location: str
    occupancy: Literal["single", "multiple"] = "single"
    members: list[str] = Field(min_length=1)
    capabilities: list[str] = []
    offers: list[str] = []
    routine: str | None = None
    legacy_member: str | None = None


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    buyer_position: str | None = None
    escrow_resource: str | None = None
    initial_state: dict[str, int | str]
    storage_keys: dict[str, str]


class People(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    positions: dict[str, Position] = {}
    cast: dict[str, str] = {}
    contracts: dict[str, Contract] = {}
    names: dict[str, str] = {}

    def defaults(self) -> dict:
        return {
            contract.storage_keys[field]: value
            for contract in self.contracts.values()
            for field, value in contract.initial_state.items()
        }

    def grants(self, member: str) -> list[str]:
        return list(dict.fromkeys(
            offer for role in self.positions.values() if member in role.members for offer in role.offers
        ))

    def capabilities_for(self, member: str) -> set[str]:
        return {
            capability for role in self.positions.values() if member in role.members for capability in role.capabilities
        }


@package_document
def package_people(root, _name) -> People:
    # Import lazily because content expansion also consumes these declarations.
    from .content import read_package_yaml

    manifest = read_package_yaml(root / "manifest.yaml") if (root / "manifest.yaml").is_file() else {}
    if not isinstance(manifest, dict):
        return People()
    reference = document_reference(root, manifest, "people.yaml")
    if not reference:
        return People()
    filename, marker, section = reference.partition("#")
    path = root / filename
    if not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
        return People()
    body = read_package_yaml(path, section if marker else None)
    if not isinstance(body, dict):
        raise ValueError("people.yaml must be a mapping")
    people = People.model_validate({key: body[key] for key in ("positions", "cast", "contracts") if key in body})
    if agent_source := document_reference(root, manifest, "agents.yaml"):
        filename, marker, section = agent_source.partition("#")
        agent_path = root / filename
        if agent_path.is_file() and agent_path.resolve().is_relative_to(root.resolve()):
            agents = read_package_yaml(agent_path, section if marker else None)
            if isinstance(agents, dict):
                people.names = {
                    row["id"]: row.get("name", row["id"])
                    for row in agents.get("agents", [])
                    if isinstance(row, dict) and isinstance(row.get("id"), str)
                }
    keys: set[str] = set()
    for position, role in people.positions.items():
        if len(set(role.members)) != len(role.members) or (role.occupancy == "single" and len(role.members) != 1):
            raise ValueError(f"people.yaml positions.{position}: invalid position occupancy")
    for name, contract in people.contracts.items():
        values = set(contract.storage_keys.values())
        if (
            contract.initial_state.keys() != contract.storage_keys.keys()
            or len(values) != len(contract.storage_keys) or keys & values
            or (contract.buyer_position and contract.buyer_position not in people.positions)
        ):
            raise ValueError(f"people.yaml contracts.{name}: invalid or duplicate contract state mapping")
        keys.update(values)
    return people


_REFERENCE = re.compile(r"(?<![A-Za-z0-9_])(?:cast\.[a-zA-Z_0-9]+|position\.[a-zA-Z_0-9]+\.(?:holder_name|holder)|contract\.[a-zA-Z_0-9]+\.[a-zA-Z_0-9]+)(?![A-Za-z0-9_])")


def lower_references(value, people: People, *, field: str = ""):
    if not (people.positions or people.cast or people.contracts):
        return value
    if isinstance(value, dict):
        result = {key: lower_references(item, people, field=key) for key, item in value.items()}
        if "cast" in result and isinstance(result["cast"], str):
            cast = result.pop("cast")
            if cast not in people.cast:
                raise ValueError(f"unknown cast {cast}")
            for key in ("label", "agent_label"):
                if isinstance(result.get(key), str):
                    result[key] = result[key].replace("{actor.name}", people.names[people.cast[cast]])
        return result
    if isinstance(value, list):
        return [lower_references(item, people, field=field) for item in value]
    if not isinstance(value, str):
        return value

    def resolve(match):
        parts = match[0].split(".")
        if parts[0] == "cast":
            return repr(people.cast[parts[1]])
        if parts[0] == "position":
            role = people.positions[parts[1]]
            if role.occupancy != "single":
                raise ValueError(f"position {parts[1]} must be single to reference its holder")
            member = role.members[0]
            return people.names[member] if parts[2] == "holder_name" else member
        storage = people.contracts[parts[1]].storage_keys[parts[2]]
        return storage if field in {"property", "state_property", "protected_properties"} else f"world.{storage}"

    try:
        return _REFERENCE.sub(resolve, value)
    except KeyError as exc:
        raise ValueError(f"unknown package reference in {value}") from exc


def apply_positions(body: dict, people: People) -> None:
    for agent in body.get("agents", []):
        if not isinstance(agent, dict) or not isinstance(agent.get("id"), str):
            continue
        member = agent["id"]
        offers = people.grants(member)
        capabilities = people.capabilities_for(member)
        if offers:
            agent["initial_bt_ids"] = list(dict.fromkeys([*agent.get("initial_bt_ids", []), *offers]))
        if capabilities:
            agent["capabilities"] = dict(agent.get("capabilities", {}))
            for capability in sorted(capabilities):
                agent["capabilities"].setdefault(capability, 1)


def apply_position_routines(body: dict, people: People) -> None:
    if not (routines := body.get("resident_routines")):
        if any(role.routine for role in people.positions.values()):
            raise ValueError("position routines require rules.resident_routines")
        return
    for position, role in people.positions.items():
        if not role.routine:
            continue
        if role.routine not in routines.get("profiles", {}):
            raise ValueError(f"position {position}: unknown resident routine {role.routine}")
        members = routines.setdefault("members", {})
        for member in role.members:
            if member in members and members[member] != role.routine:
                profiles = routines["profiles"]
                assigned = profiles[role.routine]
                personal = profiles[members[member]]
                profile_id = f"{position}__{member}"
                if profile_id in profiles:
                    raise ValueError(f"position {position}: duplicate generated profile {profile_id}")
                profiles[profile_id] = {
                    **personal,
                    "activities": [
                        *assigned["activities"],
                        *(row for row in personal["activities"] if row not in assigned["activities"]),
                    ],
                }
                members[member] = profile_id
            else:
                members[member] = role.routine


_IDENTITY = re.compile(r"""\bactor\.id\s*(?:==|!=)\s*['"]([A-Za-z_0-9]+)['"]""")


def authored_people_diagnostics(root, files, people):
    from .content import read_package_yaml

    mechanics = []
    properties = []
    prefixes = {part for agent in people.names for part in agent.split("_")[1:] if len(part) >= 4}
    mapped = set(people.defaults())

    def scan(value, path, file):
        if isinstance(value, dict):
            if path and path[-1] == "properties":
                for key in value:
                    if isinstance(key, str) and key.split("_", 1)[0] in prefixes and key not in mapped:
                        properties.append({"file": file, "path": ".".join([*path, key])})
            for key, item in value.items():
                scan(item, [*path, str(key)], file)
        elif isinstance(value, list):
            for index, item in enumerate(value):
                scan(item, [*path, str(index)], file)
        elif isinstance(value, str):
            for person in _IDENTITY.findall(value):
                mechanics.append({"file": file, "path": ".".join(path), "agent": person})

    if people.names:
        for name in files:
            scan(read_package_yaml(root / name), [], name)
    return {"mechanical_person_refs": mechanics, "person_named_world_properties": properties}
