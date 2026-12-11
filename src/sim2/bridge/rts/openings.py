"""Build a playable opening from ordinary, replayable faction commands."""

from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

from ...platform.rts.service import Session
from ...platform.rts.state import Command
from ...world.rts.openings import fair_source
from ...world.rts.scenario import Scenario


def create_opening(package: Path, name: str, destination: Path, *, scoring: str | None) -> None:
    config = package / "openings.yaml"
    if not config.is_file():
        raise ValueError("This map has no authored openings")
    book = yaml.safe_load(config.read_text(encoding="utf-8"))
    manifest = yaml.safe_load((package / "manifest.yaml").read_text(encoding="utf-8"))
    fair = fair_source(book, manifest["sources"])
    opening = book["openings"].get(name)
    if not opening or scoring != book["scoring"]:
        raise ValueError("This opening is unavailable for the selected map and rules")
    if destination.exists():
        raise FileExistsError("An opening requires a new save slot")
    scenario = Scenario.from_package(package, scoring=scoring)
    # Stage a complete history first so a rejected command cannot leave a partial campaign.
    with TemporaryDirectory() as folder, closing(Session(scenario, Path(folder) / "opening.sqlite")) as session:
        session.set_clock(False)
        commands = sorted(book["commands"] + opening["commands"], key=lambda row: row[0])
        for index, (second, faction, target, action, parameters) in enumerate(commands):
            now = session.clock()["world_second"]
            if second > now:
                session.advance(second - now)
            view = session.view(faction)
            unit = view["units"].get(target)
            control = view["control"][faction]
            current = (unit["replacement"] or unit["job"]) if unit else None
            session.submit(faction, control["kind"], Command(
                command_id=f"opening-{index}", controller_epoch=control["epoch"],
                object_id=target, action=action, parameters=parameters,
                if_version=unit["version"] if unit else None, replaces=current["command_id"] if current else "",
            ))
        session.advance(opening["second"] - session.clock()["world_second"])
        if fair:
            session.open_fair(book["player"], yaml.safe_load((package / fair).read_text(encoding="utf-8")))
        session.set_controller(book["player"], "player")
        session.set_clock(True)
        if any(e.kind == "command.rejected" for e in session.game.state.events):
            raise ValueError("Opening contains a rejected order")
        session.save_copy(destination)
