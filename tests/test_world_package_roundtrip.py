from contextlib import closing
from pathlib import Path
import shutil

import pytest
import yaml

from sim2.platform.instances.service import create_instance, validate_config, world_package_template, write_world_package_from_template
from sim2.platform.instances.template_validation import validate_world_template
from sim2.platform.runtime import Platform


WORLDS = sorted(path.parent for path in (Path(__file__).parents[1] / "worlds").glob("*/manifest.yaml"))


def test_old_package_format_is_rejected(tmp_path):
    original = next(path for path in WORLDS if path.name == "starter_village")
    source = tmp_path / "legacy"
    shutil.copytree(original, source)
    manifest = source / "manifest.yaml"
    data = yaml.safe_load(manifest.read_text())
    data["format_version"] = 1
    data["files"] = data.pop("sources") + data.get("files", [])
    manifest.write_text(yaml.safe_dump(data))
    assert validate_config(source)["errors"] == ["manifest.format_version must be 2"]


def test_manifest_uses_one_authored_version(tmp_path):
    original = next(path for path in WORLDS if path.name == "starter_village")
    source = shutil.copytree(original, tmp_path / "package")
    manifest = source / "manifest.yaml"
    data = yaml.safe_load(manifest.read_text())
    data["config_version"] = data["content_version"]
    manifest.write_text(yaml.safe_dump(data))
    assert validate_config(source)["errors"] == ["use manifest.content_version"]


@pytest.mark.parametrize("source", WORLDS, ids=lambda path: path.name)
def test_existing_world_uses_the_same_contract_after_export(tmp_path, source):
    template = world_package_template(source)
    report = validate_world_template(template)
    assert report["valid"], report["errors"]
    exported = write_world_package_from_template(template, tmp_path / "exported")
    assert validate_config(exported)["valid"]
    assert world_package_template(exported) == template

    if source.name in {"windward_skyfall", "tidebound_commons"}:
        with closing(Platform(create_instance(source, "original", tmp_path))) as original:
            with closing(Platform(create_instance(exported, "imported", tmp_path))) as imported:
                assert imported.store.repositories.metadata.get("world_properties") == original.store.repositories.metadata.get("world_properties")
                assert imported.store.repositories.metadata.get("setting")["ui"] == original.store.repositories.metadata.get("setting")["ui"]
                actor_id = original.store.repositories.entities.list_agents()[0]["id"]
                refs = lambda platform: {item["ref"] for item in platform.decision_view(actor_id)["executable_behaviors"]}
                assert refs(imported) == refs(original)
