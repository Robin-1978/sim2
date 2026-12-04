from __future__ import annotations

import pytest

from sim2.api.web import web_asset
from worlds import world_path


def test_bundled_worlds_are_importable_world_packages():
    for world_id in ("starter_village", "tidebound_commons", "riverbend_market"):
        path = world_path(world_id)
        assert (path / "manifest.yaml").is_file()
        assert (path / "actions.yaml").is_file()
    return


def test_bundled_starter_village_is_an_importable_world_package():
    path = world_path("starter_village")

    assert (path / "manifest.yaml").is_file()
    assert (path / "actions.yaml").is_file()
    assert (path / "prompts" / "agent.yaml").is_file()


def test_only_the_native_player_and_workbench_assets_are_served():
    for path in ("/", "/admin.html", "/js/app.js", "/js/render_stories.js"):
        assert web_asset(path) is not None
    for path in ("/v2", "/v2/", "/v2/index.html", "/v2/admin.html"):
        assert web_asset(path) is None


@pytest.mark.parametrize("world_id", ["", "../starter_village", "Starter-Village"])
def test_bundled_world_lookup_rejects_invalid_ids(world_id: str):
    with pytest.raises(ValueError, match="invalid bundled world id"):
        world_path(world_id)
