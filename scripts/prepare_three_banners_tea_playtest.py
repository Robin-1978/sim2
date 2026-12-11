"""Prepare blinded individual desktop saves for the eight-player tea-pass protocol."""

import argparse
import json
import shutil
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from sim2.bridge.rts.openings import create_opening
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.world.rts.scenario import Scenario
from worlds import world_path


def prepare(destination: Path) -> None:
    package = world_path("three_banners_tea_pass")
    scenario = Scenario.from_package(package, scoring="valley")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as temp, ZipFile(destination, "x", ZIP_DEFLATED) as archive:
        root = Path(temp)
        slots = []
        for number in range(1, 9):
            subject = f"P{number:02d}"
            opening = "west_relief" if number % 2 else "east_detour"
            folder = root / subject
            folder.mkdir()
            save = folder / "first.sqlite"
            create_opening(package, opening, save, scoring="valley")
            replay = Replay.read(save)
            assert replay.verify()["verified"]
            with closing(Session(scenario, save)) as session:
                view = session.view("mabang")
                assert view["paused"] and view["fair"]["next"] and session.player_faction() == "mabang"
                epoch = view["world_epoch"]
            slots.append({"slot": subject, "opening": opening, "instance": epoch})
            shutil.copyfile(save, folder / "replay.sqlite")
            (folder / "试玩说明.txt").write_text(
                "你在云岫茶关指挥马帮。请照你自己的想法处理眼前的运输，并决定接下来做什么。\n"
                "可以看游戏内提示，可以暂停，也可以随时结束。首场最多十分钟。\n"
                "首场关闭后，你可以重开一局，也可以结束。\n", encoding="utf-8")
            for filename in ["first.sqlite", "replay.sqlite", "试玩说明.txt"]:
                archive.write(folder / filename, f"{subject}/{filename}")
        assert len({item["instance"] for item in slots}) == len(slots)
        archive.writestr("观察员/分配表.json", json.dumps(slots, ensure_ascii=False, indent=2))
        archive.writestr("观察员/记录说明.txt",
            "每个代号交给一名未玩过本作的玩家，只发该代号的试玩说明。\n"
            "解压试玩包，在发行版中运行 ./three-banners --db /绝对路径/P01/first.sqlite。\n"
            "先记录玩家是否主动要求重开；另一次受邀复玩单独记录，用同目录的 replay.sqlite。\n"
            "在场观察员记录实际起止时间、暂停、提示、首个决定和玩家原话。保存实际操作后的存档。\n"
            "按项目 playtest.md 的观察表登记真实事件编号，使用 playtest-report 核对该局。\n"
            "首场结束后再问：刚才考虑过哪些做法？你选了什么？结果和你预想的有什么差别？\n"
            "识别至少两个选项、独立下令、并正确解释一项可核对后果才计通过。未完成单列。\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    prepare(parser.parse_args().destination)
