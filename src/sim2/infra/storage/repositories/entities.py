from __future__ import annotations

import json
from typing import Any, Iterator

from ....world.behavior.bindings import expand_behavior_binding
from ....world.behavior.offers import BehaviorCatalog, bind_offer
from ..store import json_dumps


class EntitiesRepository:
    """Persistence owner for the configured entities domain."""

    def __init__(self, store: Any) -> None:
        self.store = store

    def sync_world_property_from_resource(self, entity_id: str, amount: Any) -> dict[str, Any] | None:
        """Keep a shared resource and configured world-property projections equal."""

        _, changes = self.sync_world_properties_from_resources({entity_id: amount})
        if changes:
            return changes[0] if len(changes) == 1 else {"projections": changes}
        return None

    def sync_world_properties_from_resources(self, amounts: dict[str, Any]) -> tuple[dict, list[dict]]:
        """Reconcile a resource snapshot in one read and one metadata write."""

        properties = dict(self.store.repositories.metadata.get("world_properties", {}) or {})
        rules = self.store.repositories.metadata.get("rules", {}) or {}
        mappings = rules.get("resource_property_projections", {}) if isinstance(rules, dict) else {}
        changes = []
        for entity_id, amount in amounts.items():
            if not isinstance(amount, (int, float)) or isinstance(amount, bool):
                continue
            keys = [str(entity_id)]
            configured = mappings.get(str(entity_id)) if isinstance(mappings, dict) else None
            if isinstance(configured, str):
                keys.append(configured)
            elif isinstance(configured, list):
                keys.extend(str(item) for item in configured if str(item))
            for key in dict.fromkeys(keys):
                if key in properties and properties[key] != amount:
                    changes.append({"world_property": key, "before": properties[key], "after": amount})
                    properties[key] = amount
        if changes:
            self.store.repositories.metadata.set("world_properties", properties)
        return properties, changes

    def resource_amounts(self) -> dict[str, int | float]:
        rows = self.store.connection.execute(
            "SELECT id,data_json FROM entity WHERE entity_type='resource' ORDER BY id",
        )
        result = {}
        for row in rows:
            data = json.loads(row["data_json"])
            amount = data.get("amount", (data.get("initial_state") or {}).get("quantity"))
            if isinstance(amount, (int, float)):
                result[row["id"]] = amount
        return result

    def put_entity(self, entity_id: str, entity_type: str, name: str, data: dict[str, Any]) -> None:
        if entity_type == "agent" and self.agent_exists(entity_id):
            self.update_agent(entity_id, {**data, "id": entity_id, "name": name})
            data = {}
        self._put_entity_record(entity_id, entity_type, name, data)

    def _put_entity_record(self, entity_id: str, entity_type: str, name: str, data: dict[str, Any]) -> None:
        self.store.connection.execute(
            "INSERT INTO entity(id,entity_type,name,data_json) VALUES (?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET entity_type=excluded.entity_type,name=excluded.name,data_json=excluded.data_json",
            (entity_id, entity_type, name, json_dumps(data)),
        )

    def put_agent(self, agent_id: str, data: dict[str, Any], name: str) -> None:
        data = dict(data)
        data.setdefault("agent_revision", 0)
        self._put_entity_record(agent_id, "agent", name, {})
        self.store.connection.execute(
            "INSERT OR REPLACE INTO agent_state(id,data_json) VALUES (?,?)",
            (agent_id, json_dumps(data)),
        )

    def put_definition(self, table: str, definition_id: str, data: dict[str, Any]) -> None:
        if table not in {"action_def", "bt_def", "offer_def", "recipe_def", "capability_def"}:
            raise ValueError(f"unsupported definition table: {table}")
        data = dict(data)
        definition_version = int(data.get("definition_version", data.get("version", 1)) or 1)
        data.setdefault("definition_version", definition_version)
        data.setdefault("status", "active")
        data.setdefault("created_revision", int(self.store.repositories.metadata.get("world_revision", 0) or 0))
        self.store.connection.execute(
            f"INSERT OR REPLACE INTO {table}(id,data_json) VALUES (?,?)",
            (definition_id, json_dumps(data)),
        )

    def delete_offer(self, offer_id: str) -> None:
        self.store.connection.execute("DELETE FROM offer_def WHERE id=?", (offer_id,))

    def put_relationship(self, from_id: str, to_id: str, relation_type: str, data: dict[str, Any]) -> None:
        self.store.connection.execute(
            "INSERT OR REPLACE INTO relationship(from_id,to_id,relation_type,data_json) VALUES (?,?,?,?)",
            (from_id, to_id, relation_type, json_dumps(data)),
        )

    def get_relationship(self, source_id: str | None, target_id: str | None, relation: str) -> dict[str, Any] | None:
        row = self.store.connection.execute(
            "SELECT data_json FROM relationship WHERE from_id=? AND to_id=? AND relation_type=?",
            (source_id, target_id, relation),
        ).fetchone()
        return json.loads(row[0]) if row else None

    def relationship_count(self) -> int:
        return self.store.connection.execute("SELECT COUNT(*) FROM relationship").fetchone()[0]

    def relationship_keys(self) -> list[tuple[str, str, str]]:
        return [tuple(row) for row in self.store.connection.execute("SELECT from_id,to_id,relation_type FROM relationship")]

    def get_relationships(self, from_id: str, *, limit: int = 8) -> list[dict[str, Any]]:
        rows = self.store.connection.execute(
            "SELECT to_id,relation_type,data_json FROM relationship WHERE from_id=? ORDER BY to_id LIMIT ?",
            (from_id, max(1, min(int(limit), 50))),
        ).fetchall()
        return [{"person": row["to_id"], "relation": row["relation_type"], **json.loads(row["data_json"])} for row in rows]

    def relationship_strength(self, source_id: str, target_id: str, relation: str) -> float:
        row = self.store.connection.execute(
            "SELECT data_json FROM relationship WHERE from_id=? AND to_id=? AND relation_type=?",
            (source_id, target_id, relation),
        ).fetchone()
        data = json.loads(row["data_json"]) if row else {}
        value = data.get("relation_strength", data.get("value", 0))
        return float(value) if isinstance(value, (int, float)) else 0

    def get_related_relationships(self, entity_id: str, *, limit: int = 8) -> list[dict[str, Any]]:
        rows = self.store.connection.execute(
            "SELECT from_id,to_id,relation_type,data_json FROM relationship WHERE from_id=? OR to_id=? ORDER BY from_id,to_id LIMIT ?",
            (entity_id, entity_id, max(1, min(int(limit), 50))),
        ).fetchall()
        result = []
        for row in rows:
            other = row["to_id"] if row["from_id"] == entity_id else row["from_id"]
            relation = json.loads(row["data_json"])
            result.append({"person": other, "relation": row["relation_type"], "direction": "outgoing" if row["from_id"] == entity_id else "incoming", **relation})
        return result

    def stewardship_targets(self, from_id: str) -> list[str]:
        rows = self.store.connection.execute(
            "SELECT to_id FROM relationship WHERE from_id=? AND relation_type='stewardship' ORDER BY to_id",
            (str(from_id),),
        ).fetchall()
        return [str(row["to_id"]) for row in rows if row["to_id"]]

    def list_relationships(self) -> list[dict[str, Any]]:
        rows = self.store.connection.execute("SELECT from_id,to_id,relation_type,data_json FROM relationship ORDER BY from_id,to_id").fetchall()
        return [{"from": row["from_id"], "to": row["to_id"], "type": row["relation_type"], **json.loads(row["data_json"])} for row in rows]

    def get_agent(self, agent_id: str) -> dict[str, Any]:
        row = self.store.connection.execute("SELECT data_json FROM agent_state WHERE id=?", (agent_id,)).fetchone()
        if row is None:
            raise KeyError(f"agent not found: {agent_id}")
        return json.loads(row["data_json"])

    def list_agents(self) -> list[dict[str, Any]]:
        rows = self.store.connection.execute("SELECT id,data_json FROM agent_state ORDER BY id").fetchall()
        return [{"id": row["id"], **json.loads(row["data_json"])} for row in rows]

    def agent_exists(self, agent_id: str) -> bool:
        return self.store.connection.execute("SELECT 1 FROM agent_state WHERE id=?", (agent_id,)).fetchone() is not None

    def agent_ids(self, *, exclude_player: bool = False) -> list[str]:
        where = " WHERE COALESCE(json_extract(data_json,'$.role'),'') != 'player'" if exclude_player else ""
        return [row[0] for row in self.store.connection.execute("SELECT id FROM agent_state" + where)]

    def active_behavior_count(self) -> int:
        return self.store.connection.execute(
            "SELECT COUNT(*) FROM agent_state WHERE json_extract(data_json,'$.initial_state.status') IN ('executing','paused')"
        ).fetchone()[0]

    def agents_with_goals(self) -> list[dict[str, Any]]:
        rows = self.store.connection.execute(
            "SELECT id,json_extract(data_json,'$.goals') AS goals FROM agent_state "
            "WHERE json_array_length(data_json,'$.goals') > 0 ORDER BY id",
        )
        return [{"id": row["id"], "goals": json.loads(row["goals"])} for row in rows]

    def agent_runtime_states(self) -> list[dict[str, Any]]:
        rows = self.store.connection.execute(
            """SELECT id, json_object('agent_revision', json_extract(data_json,'$.agent_revision'),
                     'initial_state', json_extract(data_json,'$.initial_state'),
                     'needs', json_extract(data_json,'$.needs'), 'inventory', json_extract(data_json,'$.inventory')) AS runtime
               FROM agent_state ORDER BY id"""
        ).fetchall()
        return [{"id": row["id"], **json.loads(row["runtime"])} for row in rows]

    def get_entity(self, entity_id: str) -> dict[str, Any]:
        row = self.store.connection.execute("SELECT entity_type,name,data_json FROM entity_state WHERE id=?", (entity_id,)).fetchone()
        if row is None:
            raise KeyError(f"entity not found: {entity_id}")
        data = json.loads(row["data_json"])
        data.update({"id": entity_id, "entity_type": row["entity_type"], "name": row["name"]})
        return data

    def exact_entity_label(self, label: str) -> dict[str, str] | None:
        row = self.store.connection.execute("SELECT id,name FROM entity WHERE id=? OR name=? LIMIT 1", (label, label)).fetchone()
        return dict(row) if row else None

    def entity_exists(self, entity_id: str) -> bool:
        return self.store.connection.execute("SELECT 1 FROM entity WHERE id=?", (entity_id,)).fetchone() is not None

    def named_entities(self, *, exclude: str | None = None, limit: int | None = None) -> list[dict[str, str]]:
        where = " AND id != ?" if exclude is not None else ""
        params = [exclude] if exclude is not None else []
        bound = " ORDER BY name,id LIMIT ?" if limit is not None else ""
        if limit is not None:
            params.append(limit)
        return [dict(row) for row in self.store.connection.execute(
            "SELECT id,entity_type,name FROM entity WHERE name IS NOT NULL" + where + bound, params,
        )]

    def entity_records(self) -> Iterator[dict[str, Any]]:
        rows = self.store.connection.execute("SELECT id,entity_type,name,data_json FROM entity_state ORDER BY entity_type,name")
        for row in rows:
            item = dict(row)
            try:
                item["data"] = json.loads(item.pop("data_json") or "{}")
            except (TypeError, ValueError):
                item["data"] = {}
            yield item

    def entities_at_location(self, location_id: str) -> list[dict[str, Any]]:
        return [
            {
                "id": item["id"], "type": item["entity_type"], "entity_type": item["entity_type"],
                "name": item["name"], "summary": item.get("role", item.get("type", item["entity_type"])),
                "role": item.get("role"), "initial_state": item["initial_state"], "amount": item.get("amount"),
            }
            for item in self.entity_records_at_location(location_id)
        ]

    def entity_records_at_location(self, location_id: str) -> list[dict[str, Any]]:
        if not location_id:
            return []
        rows = self.store.connection.execute(
            "SELECT id,entity_type,name,data_json FROM entity_state WHERE json_extract(data_json,'$.initial_state.location_id')=?",
            (location_id,),
        ).fetchall()
        return [
            {**json.loads(row["data_json"]), "id": row["id"], "entity_type": row["entity_type"], "name": row["name"]}
            for row in rows
        ]

    def list_facilities(self) -> list[dict[str, Any]]:
        """Return entities that declare public facility metadata.

        Only fields needed by the presentation layer are exposed.  The raw
        entity payload can hold internal flags and behavior bindings, so the
        repository deliberately projects a small, explicit view.
        """

        rows = self.store.connection.execute(
            "SELECT id,entity_type,name,data_json FROM entity_state ORDER BY id"
        ).fetchall()
        result = []
        for row in rows:
            data = json.loads(row["data_json"])
            facility = data.get("facility")
            if not isinstance(facility, dict):
                continue
            state = data.get("initial_state") if isinstance(data.get("initial_state"), dict) else {}
            result.append({
                "id": row["id"],
                "entity_type": row["entity_type"],
                "name": row["name"],
                "description": str(data.get("description") or ""),
                "initial_state": state,
                "amount": data.get("amount"),
                "facility": facility,
            })
        return result

    def entities_of_type(self, entity_type: str) -> list[dict[str, Any]]:
        rows = self.store.connection.execute(
            "SELECT id,entity_type,name,data_json FROM entity_state WHERE entity_type=? ORDER BY id",
            (entity_type,),
        ).fetchall()
        result = []
        for row in rows:
            data = json.loads(row["data_json"])
            result.append({"id": row["id"], "entity_type": row["entity_type"], "name": row["name"], "summary": data.get("description", data.get("role", entity_type))})
        return result

    def locations_with_state_flag(self, flag: str) -> list[str]:
        rows = self.store.connection.execute(
            """SELECT id FROM entity WHERE entity_type='location'
               AND json_type(data_json, ?)='true'
               AND coalesce(json_type(data_json,'$.initial_state.open'),'true') != 'false'
               AND coalesce(json_type(data_json,'$.initial_state.closed'),'false') != 'true'
               AND coalesce(json_extract(data_json,'$.public'),1)=1 ORDER BY id""",
            (f"$.initial_state.{flag}",),
        ).fetchall()
        return [row["id"] for row in rows]

    def remove_offers(self, offer_ids: set[str]) -> None:
        self.store.connection.executemany("DELETE FROM offer_def WHERE id=?", [(key,) for key in sorted(offer_ids)])

    def get_definitions(self, table: str) -> list[dict[str, Any]]:
        if table not in {"action_def", "bt_def", "offer_def", "recipe_def", "capability_def"}:
            raise ValueError(f"unsupported definition table: {table}")
        if table == "bt_def":
            return list(self.behavior_catalog().values())
        return self._definition_rows(table)

    def _definition_rows(self, table: str) -> list[dict]:
        return [json.loads(row[0]) for row in self.store.connection.execute(f"SELECT data_json FROM {table} ORDER BY id")]

    def behavior_catalog(self) -> BehaviorCatalog:
        return BehaviorCatalog(self._definition_rows("bt_def"), self._definition_rows("offer_def"))

    def action_definition(self, name: str) -> dict | None:
        row = self.store.connection.execute("SELECT data_json FROM action_def WHERE id=?", (name,)).fetchone()
        return json.loads(row[0]) if row else None

    def behavior_definition(self, name: str) -> dict | None:
        row = self.store.connection.execute(
            "SELECT o.data_json, t.data_json FROM offer_def o JOIN bt_def t "
            "ON t.id=json_extract(o.data_json,'$.bt') WHERE o.id=?", (name,),
        ).fetchone()
        if row:
            return bind_offer(json.loads(row[0]), json.loads(row[1]))
        row = self.store.connection.execute("SELECT data_json FROM bt_def WHERE id=?", (name,)).fetchone()
        if row:
            definition = json.loads(row[0])
            if not definition.get("template_only"):
                return expand_behavior_binding(definition)
        return None

    def get_generated_actions(self) -> list[dict[str, Any]]:
        return [json.loads(row[0]) for row in self.store.connection.execute(
            "SELECT data_json FROM action_def WHERE json_extract(data_json,'$.definition_source')='god_proposal'"
        )]

    def update_agent(self, agent_id: str, data: dict[str, Any]) -> None:
        data = dict(data)
        data["agent_revision"] = int(data.get("agent_revision", 0) or 0) + 1
        self.store.connection.execute("UPDATE agent_state SET data_json=? WHERE id=?", (json_dumps(data), agent_id))

    def update_agent_runtime_bulk(self, agents: list[dict[str, Any]]) -> None:
        """Persist mutable minute-effect fields without encoding the whole resident again."""
        if not agents:
            return
        rows = []
        for agent in agents:
            revision = int(agent.get("agent_revision", 0) or 0) + 1
            agent["agent_revision"] = revision
            runtime = {name: agent.get(name) or {} for name in ("initial_state", "needs", "inventory")}
            rows.append((json_dumps(runtime), revision, agent["id"]))
        self.store.connection.executemany(
            "UPDATE agent_state SET data_json=json_set(data_json, '$.initial_state', json_extract(?1, '$.initial_state'), "
            "'$.needs', json_extract(?1, '$.needs'), '$.inventory', json_extract(?1, '$.inventory'), "
            "'$.agent_revision', ?2) WHERE id=?3", rows,
        )

