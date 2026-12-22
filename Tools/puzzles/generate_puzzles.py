#!/usr/bin/env python3
"""Generate the 100 timed duels from ``canon_boards.py``.

    python Tools/puzzles/generate_puzzles.py            # write Content/Data/Puzzles
    python Tools/puzzles/generate_puzzles.py --check    # report files that differ, write nothing
    python Tools/puzzles/generate_puzzles.py --no-canon # leave the documented solutions out

The solutions are the original game's; its starting boards are not documented, so the boards are this port's.
Whether a line really wins is the engine's to say: ``duel_runner puzzles`` replays every one of them.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from canon_boards import BOARDS, Board  # noqa: E402

ROOT_DEFAULT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))

TIME_BY_LEVEL = {1: 45, 2: 60, 3: 75, 4: 90, 5: 120}

ACTIONS = {
    "summon": "normal_summon", "setmonster": "set_monster", "special": "special_summon", "flip": "flip_summon",
    "spell": "activate_spell", "set": "set_spell_trap", "trap": "activate_trap", "effect": "activate_effect",
    "contact": "contact_fusion", "position": "change_position", "attack": "attack", "main2": "main_phase_2",
}


class BoardError(ValueError):
    pass


def load_cards(root: str) -> dict[int, dict]:
    with open(os.path.join(root, "DuelAcademyIsland", "Content", "Data", "cards.json"), encoding="utf-8") as handle:
        return {card["id"]: card for card in json.load(handle)}


class Reader:
    """Turns the text of a board into the puzzle format."""

    def __init__(self, cards: dict[int, dict]) -> None:
        self.ids: dict[str, int] = {}
        for card_id, card in cards.items():
            self.ids.setdefault(card["name"], card_id)
        self.revivers = {self.ids.get(name) for name in ("Call of the Haunted", "Premature Burial", "Autonomous Action Unit")}

    def card(self, name: str) -> int:
        if name not in self.ids:
            raise BoardError(f"unknown card {name!r}")
        return self.ids[name]

    def split(self, text: str) -> list[str]:
        """Splits at commas, but not at one inside a card's name."""
        parts: list[str] = []
        for part in text.split(", "):
            joined = f"{parts[-1]}, {part}" if parts else ""
            if joined and "/" not in parts[-1] and re.sub(r"/.*", "", joined) in self.ids:
                parts[-1] = joined
            else:
                parts.append(part)
        return [part.strip() for part in parts if part.strip()]

    def side(self, lp: int, text: str) -> dict[str, Any]:
        side: dict[str, Any] = {"lp": lp, "hand": [], "field": [], "spell_traps": [], "graveyard": [], "deck": [], "extra": []}
        for zone_text in filter(None, (part.strip() for part in text.split(";"))):
            zone, _, listed = zone_text.partition(": ")
            zone = "spell_traps" if zone == "spells" else zone
            if zone not in side:
                raise BoardError(f"unknown zone {zone!r}")
            for item in self.split(listed):
                times = re.search(r" x(\d)$", item)
                item = item[:times.start()] if times else item
                name, *flags = item.split("/")
                for _ in range(int(times.group(1)) if times else 1):
                    side[zone].append(self.entry(zone, self.card(name), flags))
        # What a card on the board revived was Special Summoned.
        for card in side["spell_traps"]:
            if "attached_to" in card and card["card_id"] in self.revivers:
                side["field"][card["attached_to"]].setdefault("special_summoned", True)
        return side

    def entry(self, zone: str, card_id: int, flags: list[str]) -> Any:
        if zone == "field":
            entry: dict[str, Any] = {"card_id": card_id, "position": "defense" if {"d", "s"} & set(flags) else "attack",
                                     "face_up": "s" not in flags}
            if "owned" in flags:
                entry["stolen"] = True
            if "special" in flags:
                entry["special_summoned"] = True
            return entry
        if zone == "spell_traps":
            entry = {"card_id": card_id, "face_up": bool(flags), "set_turn": 0}
            if flags and "@" in flags[0]:
                entry["attached_to"] = int(flags[0].split("@")[1])
            return entry
        return card_id

    def answer(self, text: str) -> list[str]:
        items = []
        for item in text.split(" + "):
            prefix, name = ("foe:", item[4:]) if item.startswith("foe:") else ("", item)
            items.append(name[1:] if name.startswith("=") else prefix + str(self.card(name)))
        return items

    def step(self, text: str) -> dict[str, Any]:
        text, *answers = [part.strip() for part in text.split(" ? ")]
        verb, _, rest = text.partition(" ")
        if verb not in ACTIONS:
            raise BoardError(f"unknown step {text!r}")
        step: dict[str, Any] = {"action": ACTIONS[verb]}
        if verb == "attack":
            attacker, _, target = rest.partition(" -> ")
            if attacker in self.ids:
                step["attacker_card_id"] = self.card(attacker)
            else:
                step["attacker_name"] = attacker
            step["target"] = self.card(target) if target else "direct"
        elif verb == "position":
            name, _, position = rest.rpartition(" ")
            step.update(card_id=self.card(name), position=position)
        elif verb != "main2":
            name, _, tributes = rest.partition(" < ")
            step["card_id"] = self.card(name)
            if tributes:
                step["tribute_card_ids"] = [self.card(tribute) for tribute in self.split(tributes)]
        if answers:
            step["choose"] = [self.answer(answer) for answer in answers]
        return step


def build_puzzle(pid: str, board: Board, reader: Reader, canon: dict | None) -> dict[str, Any]:
    number = int(pid[1:])
    level = (number - 1) // 20 + 1
    puzzle: dict[str, Any] = {
        "schema_version": 1,
        "id": pid,
        "level": level,
        "title": board.title,
        "opponent": "mimicry",
        "seed": 1000 + number,
        "turn_limit": 1,
        "time_limit": TIME_BY_LEVEL[level],
        "objective": "win_this_turn",
        "player": reader.side(board.lp, board.me),
        "opponent_state": reader.side(board.foe_lp, board.foe),
        "solution": [reader.step(step.strip()) for step in board.line.split(";")],
        "reward": {"dp": 100 + (level - 1) * 40, "cards": []},
        "engine_ready": True,
        "confidence": "medium",
        "source": ("The original game's documented solution on a board of this port (Tools/puzzles/canon_boards.py); "
                   "the original starting board, Life Points, time and reward are not documented."),
        "notes": board.note or "Plays the documented solution.",
    }
    if canon and pid in canon:
        documented = canon[pid]
        puzzle["canon_reference"] = {
            "source": "DuelAcademyIsland/Content/Data/Canon/puzzles.json (A01 extraction)",
            "source_url": documented.get("source"),
            "setup_status": "starting board undocumented; this board is written around the documented solution",
            "solution_card_ids": documented.get("solution_card_ids", []),
            "solution_card_names": documented.get("solution_card_names", []),
            "solution_steps": [step.get("text", "") for step in documented.get("solution_steps", [])],
            "confidence": documented.get("confidence", {}),
            "note": "The solution is the original's; the board, time limit and reward are not.",
        }
    return puzzle


def _write_json(path: str, value: Any) -> None:
    """Write json.dump(indent=2) + newline bytes atomically (same format as before)."""
    payload = json.dumps(value, indent=2) + "\n"
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=os.path.basename(path) + ".", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            try:
                os.unlink(temp_name)
            except OSError:
                pass


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Generate the 100 timed duels.")
    parser.add_argument("--root", default=ROOT_DEFAULT)
    parser.add_argument("--out", default="", help="Write here instead of Content/Data/Puzzles")
    parser.add_argument("--check", action="store_true", help="Compare with the files on disk, write nothing")
    parser.add_argument("--canon", default="", help="Optional Canon/puzzles.json path")
    parser.add_argument("--no-canon", action="store_true", help="Do not attach the documented solutions")
    args = parser.parse_args(argv)

    root = os.path.abspath(args.root)
    try:
        reader = Reader(load_cards(root))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"error: cannot load cards: {exc}", file=sys.stderr)
        return 2

    canon = None
    canon_path = args.canon or os.path.join(root, "DuelAcademyIsland", "Content", "Data", "Canon", "puzzles.json")
    if not args.no_canon and os.path.exists(canon_path):
        try:
            with open(canon_path, encoding="utf-8") as handle:
                canon = {p["id"]: p for p in json.load(handle).get("puzzles", [])}
        except (OSError, json.JSONDecodeError) as exc:
            print(f"error: cannot load canon puzzles: {exc}", file=sys.stderr)
            return 2

    puzzles: dict[str, dict] = {}
    for pid, board in BOARDS.items():
        try:
            puzzles[pid] = build_puzzle(pid, board, reader, canon)
        except BoardError as exc:
            print(f"error: {pid}: {exc}", file=sys.stderr)
            return 1

    puzzle_dir = args.out or os.path.join(root, "DuelAcademyIsland", "Content", "Data", "Puzzles")
    if args.check:
        stale = []
        for pid, puzzle in puzzles.items():
            try:
                with open(os.path.join(puzzle_dir, pid + ".json"), encoding="utf-8") as handle:
                    if json.load(handle) != puzzle:
                        stale.append(pid)
            except (OSError, json.JSONDecodeError):
                stale.append(pid)
        print(f"{len(stale)} of {len(puzzles)} puzzles differ from their boards{': ' + ', '.join(stale) if stale else ''}")
        return 1 if stale else 0

    for pid, puzzle in puzzles.items():
        _write_json(os.path.join(puzzle_dir, pid + ".json"), puzzle)
    print(f"wrote {len(puzzles)} puzzles")
    print(f"attached the documented solutions from {canon_path}" if canon else "no documented solutions attached")
    return 0


if __name__ == "__main__":
    sys.exit(main())
