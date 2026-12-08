from contextlib import closing
from pathlib import Path
from shutil import copytree

import pytest
import yaml

from sim2.api.service import ControlService
from sim2.api.text import TextWorldSession
from sim2.world.behavior.offers import BehaviorCatalog
from sim2.platform.instances.offers import compile_offers
from sim2.platform.instances.service import create_instance
from sim2.bridge.prompts.sections_character import executable_behavior_lines
from worlds import world_path


def test_world_authors_can_define_a_new_flow_and_intent_in_yaml():
    templates = yaml.safe_load("""
      - id: wait_twice
        ports: {pauses: {type: array, items: {type: integer, minimum: 1}}}
        nodes:
          - for_each: pauses
            as: duration
            emit: {type: wait, minutes: {arg: duration}}
    """)
    choices = yaml.safe_load("""
      offers:
        - {id: watch_tide, label: Watch the tide, bt: wait_twice, args: {pauses: [4, 8]}}
    """)
    plans, offers = compile_offers(choices, templates, [], set())
    assert len(plans) == 1 and "nodes" not in offers[0]
    assert BehaviorCatalog(plans, offers)["watch_tide"]["nodes"] == [
        {"type": "wait", "minutes": 4}, {"type": "wait", "minutes": 8},
    ]
    choices["offers"][0]["args"]["pauses"] = [4, "8"]
    with pytest.raises(ValueError, match="watch_tide"):
        compile_offers(choices, templates, [], set())


def test_another_world_can_use_the_same_gather_contract_from_the_text_client(tmp_path: Path):
    package = copytree(world_path("starter_village"), tmp_path / "village")

    def amend(file, update):
        path = package / file
        data = yaml.safe_load(path.read_text())
        update(data)
        path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False))

    amend("manifest.yaml", lambda d: d["sources"].extend(["offers.yaml", "shore.yaml"]))
    amend("behavior_trees.yaml", lambda d: d.update(templates=[{"id": "common.go_and_act", "from": "common"}]))
    amend("actions.yaml", lambda d: d.update(common_actions={"gather": {}}, variant_includes=[{"family": "shore.yaml"}]))
    amend("player_template.yaml", lambda d: d["initial_bt_ids"].append("pick_reeds"))
    amend("world_state.yaml", lambda d: d["world_state"]["properties"].update(reed_patch=12))
    amend("objects.yaml", lambda d: d["objects"].append({
        "type": "resource", "id": "reed_patch", "name": "Bridge reeds", "initial_state": {"quantity": 12},
    }))
    (package / "shore.yaml").write_text("""
extends: gathering
rows:
  reeds: {offer: pick_reeds, label: Gather reeds, summary: Take three reeds, at: river_bridge,
          stock: reed_patch, item: reed, units: 3, minutes: 2}
""")
    (package / "offers.yaml").write_text("travel_action: travel_to\nincludes: [{family: shore.yaml}]\n")
    with closing(ControlService(create_instance(package, "shore", tmp_path))) as service:
        actor = "reed_picker"
        assert service.enter_player(actor, "courier", "Picker")["status"] == "accepted"
        entities = service.platform.store.repositories.entities
        assert entities.behavior_definition("pick_reeds")["nodes"][-1] == {
            "type": "action", "action_id": "gather", "parameters": {"kind": "reeds"},
        }
        for field, value in (("parameters", {"kind": "herb"}), ("target", {"location_id": "old_quarry"})):
            result = service.player_act({"player_id": actor, "behavior_ref": "behavior:pick_reeds", field: value})
            assert result["failed_check"] == "parameters"
        client = TextWorldSession(service.platform, player_id=actor)
        assert client.execute("do behavior:pick_reeds").startswith("status=accepted")
        client.execute("wait 4")
        assert entities.get_agent(actor)["inventory"]["reed"] == 3
        assert entities.resource_amounts()["reed_patch"] == 9


def test_compact_choices_keep_needs_and_delivery_in_a_large_catalog():
    def choice(label, **fields):
        return {"choice": label, "name": label, "ref": label, **fields}

    rows = [choice(f"goods-{i}") for i in range(1000)]
    rows.extend([choice("drink-water", drive_tags=["water"]), choice("deliver-cargo", continuation=True)])
    text = "\n".join(executable_behavior_lines({
        "drives": [{"id": "water", "urgency": 1}], "executable_behaviors": rows, "behavior_prompt_limit": 8,
    }))
    assert "drink-water" in text and "deliver-cargo" in text and "goods-999" not in text


def test_god_creation_registers_playable_intents_and_rolls_back_invalid_interactions(tmp_path):
    from sim2.bridge.tool_executor import AgentToolExecutor
    from sim2.platform.view.world_index import inspect_definition

    database = create_instance(world_path("gate_town"), "evolving", tmp_path)
    with closing(ControlService(database)) as service:
        platform = service.platform
        god = AgentToolExecutor(platform, role="god", actor_id="god")
        original = platform.store.repositories.entities.behavior_catalog()
        result = god.execute("propose_entity", {
            "entity_type": "location", "name": "东桥凉亭", "description": "从水庭步行可到的小亭。",
            "state": {"routes": ["water_court"], "route_distances": {"water_court": 3}, "public": True, "safe": True},
        })
        assert result["status"] == "accepted", result
        assert result["registered_intents"] == ["前往东桥凉亭"]
        created, = platform.store.repositories.events.recent_events_by_types(["entity.created"], limit=1)
        place = created["entity_id"]
        visit, = created["registered_intents"]
        food = god.execute("propose_entity", {
            "entity_type": "material", "name": "青团", "location": "东桥凉亭",
            "description": "可作点心的青团。", "interactions": ["use_provision"],
        })
        assert food["status"] == "accepted", food
        assert food["registered_intents"] == ["查看青团", "食用青团"]
        created, = platform.store.repositories.events.recent_events_by_types(["entity.created"], limit=1)
        item = created["entity_id"]
        inspect, eat = created["registered_intents"]
        detail = inspect_definition(platform.store, name=eat, kind="intent")["definition"]
        assert detail["bt"] == "common.act"
        assert detail["args"]["operation"]["params"] == {"kind": item}
        entities = platform.store.repositories.entities
        assert len(entities.behavior_catalog().templates) == len(original.templates)
        assert len(entities.get_definitions("action_def")) == 29
        auto_food = platform.submit_entity_proposal("god", {
            "entity_id": "spring_cake", "entity_type": "material", "name": "春饼",
            "location_id": place, "state": {"edible": True},
        })
        assert auto_food["registered_intents"] == ["inspect_spring_cake", "eat_spring_cake"]
        hidden_food = platform.submit_entity_proposal("god", {
            "entity_id": "hidden_meal", "entity_type": "material", "name": "私藏糕点",
            "location_id": place, "state": {"edible": True, "hidden": True},
        })
        assert hidden_food["status"] == "accepted" and not hidden_food.get("registered_intents")
        assert entities.behavior_definition("inspect_hidden_meal") is None
        assert entities.behavior_definition("eat_hidden_meal") is None
        rejected = platform.submit_entity_proposal("god", {
            "entity_type": "location", "entity_id": "invalid_interaction_site", "name": "未成立的新站",
            "state": {"routes": ["water_court"], "public": True}, "interactions": ["use_provision"],
        })
        assert rejected["failed_check"] == "entity_interactions", rejected
        with pytest.raises(KeyError):
            entities.get_entity("invalid_interaction_site")
        assert entities.behavior_definition("visit_invalid_interaction_site") is None
        # The first profile succeeds; a conflict in the second must undo that write too.
        occupied = dict(entities.behavior_catalog().entries[eat], id="eat_festival_cake")
        with platform.store.transaction():
            entities.put_definition("offer_def", occupied["id"], occupied)
        conflict = platform.submit_entity_proposal("god", {
            "entity_id": "festival_cake", "entity_type": "material", "name": "节糕",
            "location_id": place, "state": {"edible": True},
        })
        assert conflict["failed_check"] == "entity_interactions"
        with pytest.raises(KeyError):
            entities.get_entity("festival_cake")
        assert entities.behavior_definition("inspect_festival_cake") is None
        assert entities.behavior_catalog().entries["eat_festival_cake"] == occupied
        use = next(row for row in entities.get_definitions("action_def") if row["id"] == "use_item")
        assert "festival_cake" not in use["variants"]
    with closing(ControlService(database)) as service:
        # A player entering after creation inherits the same grants as an existing resident.
        assert service.enter_player("hero", "entrepreneur", "旅人")["status"] == "accepted"
        client = TextWorldSession(service.platform, player_id="hero")
        assert client.execute(f"do behavior:{visit}").startswith("status=accepted")
        client.execute("wait 55")
        repo = service.platform.store.repositories
        assert repo.entities.get_agent("hero")["initial_state"]["location_id"] == place
        assert client.execute(f"do behavior:{inspect}").startswith("status=accepted")
        client.execute("wait 6")
        receipt, = repo.events.recent_events_by_types(["town.object_inspected"], actor_id="hero")
        assert receipt["object_id"] == item
        assert repo.entities.get_agent("hero")["inventory"].get(item, 0) == 0
        with service.platform.store.transaction():
            hero = repo.entities.get_agent("hero")
            hero["inventory"][item] = 1
            hero["needs"]["satiety"] = 30
            repo.entities.update_agent("hero", hero)
        assert client.execute(f"do behavior:{eat}").startswith("status=accepted")
        client.execute("wait 5")
        hero = repo.entities.get_agent("hero")
        assert hero["inventory"].get(item, 0) == 0 and hero["needs"]["satiety"] > 45
