"""Run Gate Town purchases, crafting, and resale against the same world ledger."""

import pytest
import yaml

from test_gate_town import PLAYER, WORLD, cash_total, finish, stage_inn_actor, start, town  # noqa: F401


def test_published_shop_catalog_reconciles_stock_cash_and_receipts(town):
    products = [
        ("water_court", "buy_water", "town.retail_water", "water", "water_stock", "coop_cash", 1, 10, {}),
        ("river_kitchen", "buy_meal", "town.retail_meal", "meal", "kitchen_meals", "kitchen_cash", 1, 35, {}),
        ("south_clinic", "buy_medicine", "town.retail_medicine", "medicine", "clinic_medicine", "clinic_cash", 1, 65, {}),
        ("old_workshop", "buy_tool", "town.retail_tool", "repair_kit", "workshop_tools", "workshop_cash", 1, 145, {}),
        ("stone_bay", "buy_cloth", "town.cloth_purchased", "cloth", "bay_cloth", "bay_cash", 2, 60, {"quantity": 2}),
        ("reed_bank", "buy_reed_grain", "town.retail_grain", "grain", "reed_grain", "reed_cash", 2, 70, {}),
        ("reed_bank", "buy_reed_fuel", "town.retail_fuel", "fuel", "reed_fuel", "reed_cash", 2, 40, {}),
    ]
    shops = yaml.safe_load((WORLD / "economy/goods.yaml").read_text())["retail"]["shops"]
    assert {row[1] for row in products} == {item["id"] for shop in shops.values() for item in shop["products"]}
    repo = town.platform.store.repositories
    for location, action, event, item, stock, account, units, price, parameters in products:
        stage_inn_actor(town, PLAYER, location, rested=True)
        with town.platform.store.transaction():
            town.platform._services["tick"].set_world_property(stock, units)
        before = town.player_view(PLAYER)
        start(town, action, parameters=parameters)
        after = finish(town)
        sale, = repo.events.recent_events_by_types([event], actor_id=PLAYER)
        assert (sale["item_id"], sale["resource_id"], sale["account_id"]) == (item, stock, account)
        assert (sale["buyer_id"], sale["location_id"], sale["units"], sale["paid"]) == (PLAYER, location, units, price)
        assert after["inventory"][item] - before["inventory"].get(item, 0) == units
        assert before["inventory"]["coin"] - after["inventory"]["coin"] == price
        assert before["world_properties"][stock] - after["world_properties"][stock] == units
        assert after["world_properties"][account] - before["world_properties"][account] == price
        completed, _ = repo.events.behavior_outcome_evidence(PLAYER, sale["execution_id"])
        assert completed["event_type"] == "behavior.completed"


@pytest.mark.parametrize(
    "item, stage, materials, units, allocated_cost, sale_price, communal",
    [
        ("meal", 3, {"grain": 2, "fuel": 1, "water": 1}, 6, 100, 35, False),
        ("meal", 3, {"grain": 1, "fuel": 1, "water": 1}, 4, 65, 35, True),
        ("medicine", 4, {"herb": 2, "cloth": 1, "water": 1}, 3, 90, 65, False),
    ],
)
def test_storefront_crafting_quote_matches_stock_and_real_sale(town, item, stage, materials, units, allocated_cost, sale_price, communal):
    shop = "gate_shop_plot"
    buyer = "cook_xunlian"
    production = "make_plot_meal_small" if communal else f"make_plot_{item}"
    stock = "plot_meals" if item == "meal" else "plot_medicine"
    repo = town.platform.store.repositories
    supplies = {**materials, **({"fuel": 2} if item == "meal" else {})}
    stage_inn_actor(town, PLAYER, shop, supplies, rested=True)
    with town.platform.store.transaction():
        tick = town.platform._services["tick"]
        for key, value in {
            "plot_owner": PLAYER, "plot_stage": stage, "plot_capacity": 4 if communal else 6,
            "plot_has_workbench": 1, "plot_communal_table": int(communal),
            stock: 1,
        }.items():
            tick.set_world_property(key, value)
    if item == "meal":
        rejected = town.player_act({"player_id": PLAYER, "behavior_ref": f"behavior:{production}"})
        assert rejected["status"] == "rejected"
        start(town, "collect_plot_meal")
        assert finish(town)["world_properties"][stock] == 0
    before = town.player_view(PLAYER)
    guide = next(row for row in before["action_guide"]["entries"] if row["ref"] == f"behavior:{production}")
    quote = guide["production_quote"]
    assert (quote["units"], quote["material_cost"], quote["unit_price"], quote["revenue"]) == (
        units, allocated_cost, sale_price, units * sale_price
    )
    assert quote["gross_margin_pct"] >= 50

    start(town, production)
    for _ in range(4):
        if repo.metadata.world_properties()["plot_shift_slot"] == 0:
            break
        town.platform.step()
    assert repo.metadata.world_properties()["plot_shift_slot"] == 0
    produced = finish(town)
    assert produced["world_properties"]["plot_shift_slot"] == 1
    batch, = repo.events.recent_events_by_types(["town.plot_stocked"], actor_id=PLAYER)
    assert (batch["stock_id"], batch["units"], batch["inputs"]) == (stock, units, materials)
    assert produced["world_properties"][stock] == before["world_properties"][stock] + units
    for key, used in materials.items():
        assert before["inventory"][key] - produced["inventory"].get(key, 0) == used

    stage_inn_actor(town, buyer, shop, rested=True)
    with town.platform.store.transaction():
        person = repo.entities.get_agent(buyer)
        extra = max(0, quote["revenue"] - person["inventory"].get("coin", 0))
        person["inventory"]["coin"] = person["inventory"].get("coin", 0) + extra
        tick.set_world_property("public_cash", repo.metadata.world_properties()["public_cash"] - extra)
        repo.entities.update_agent(buyer, person)
    buyer_before = person["inventory"]["coin"]
    for _ in range(units):
        with town.platform.store.transaction():
            person = repo.entities.get_agent(buyer)
            person["needs"]["satiety"] = 40
            person["initial_state"]["integrity"] = 68
            repo.entities.update_agent(buyer, person)
        start(town, f"buy_plot_{item}", buyer)
        after = finish(town, buyer)
    sales = repo.events.recent_events_by_types(["town.plot_sale"], actor_id=buyer)
    assert len(sales) == units
    assert all((sale["resource_id"], sale["item_id"], sale["units"], sale["paid"])
               == (stock, item, 1, sale_price) for sale in sales)
    assert len({sale["execution_id"] for sale in sales}) == units
    assert after["world_properties"][stock] == before["world_properties"][stock]
    assert after["world_properties"]["plot_funds"] - produced["world_properties"]["plot_funds"] == quote["revenue"]
    assert buyer_before - repo.entities.get_agent(buyer)["inventory"]["coin"] == quote["revenue"]
    assert cash_total(town) == 20000


def test_professional_recipe_catalog_matches_the_production_orders():
    goods = yaml.safe_load((WORLD / "economy/goods.yaml").read_text())
    recipes = {row["id"]: row for row in goods["recipes"]["recipes"]}
    production = yaml.safe_load((WORLD / "economy/production.yaml").read_text())["production_orders"]["rows"]
    routes = [
        ("town_meals", "cook_shift", {"grain": "kitchen_grain", "fuel": "kitchen_fuel", "water": "kitchen_water"}, "meal"),
        ("town_tools", "forge_shift", {"ore": "workshop_ore", "fuel": "workshop_fuel"}, "repair_kit"),
        ("town_medicine", "brew_shift", {"herb": "clinic_herbs", "cloth": "clinic_cloth", "water": "clinic_water"}, "medicine"),
    ]
    assert set(recipes) == {route[0] for route in routes}
    for recipe_id, action_id, stock, item in routes:
        recipe, order = recipes[recipe_id], production[action_id]
        assert {stock[line["item"]]: line["quantity"] for line in recipe["inputs"]} == order["inputs"]
        assert recipe["outputs"] == [{"item": item, "quantity": order["units"]}]
        assert recipe["duration_minutes"] == order["minutes"]
