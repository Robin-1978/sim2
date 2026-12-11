from scripts.check_three_banners_valley_balance import summarize


def test_season_awards_and_campaign_routes_use_separate_counts():
    def season(honors, champions=(), delivered=None):
        return {"honors": honors, "campaign": list(champions), "deliveries": delivered or {}}

    books = [
        season({"commerce": "trader", "works": "builder"}),
        season({"commerce": "trader", "works": "builder"}, delivered={"builder": 1}),
        season({"commerce": "rival", "works": "builder"}, ["builder"]),
        season({"defense": "guard", "works": ""}),
        season({"defense": "", "works": "guard"}),
        season({"defense": "guard", "works": ""}, ["guard"]),
        season({"defense": "builder"}), season({"defense": "trader"}),
        season({"defense": ""}, ["builder", "trader"]),
    ]
    result = summarize([{"world": "test", "mode": "valley", "assignment_index": 0,
                         "seed": 83, "seasons": books}])["valley"]
    assert result["season_awards_by_faction"]["test/works/builder"] == 3
    assert result["season_awards"]["test/works"] == 4
    assert result["campaign_winners_by_faction"] == {"test/builder": 1, "test/guard": 1}
    assert result["campaign_winners_by_honors"] == {"test/works": 1, "test/defense+works": 1}
    assert result["campaign_ties"] == 1
    assert result["independent_zero_freight_champions"] == []
