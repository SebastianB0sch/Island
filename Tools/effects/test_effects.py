#!/usr/bin/env python3
"""Small regression suite for the effect data pipeline.

Run:
    python Tools/effects/test_effects.py
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import audit
import build_manifest
import effect_data as data
import validate_effects


class EffectDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cards = data.load_cards()
        # Keep the test read-only: build the manifest in memory instead of
        # rewriting the committed data file as a side effect of running tests.
        cls.manifest = build_manifest.build(write=False)

    def test_manifest_covers_every_card(self) -> None:
        entries = self.manifest["cards"]
        self.assertEqual(len(entries), 1200)
        self.assertEqual({entry["id"] for entry in entries}, set(range(1, 1201)))
        self.assertEqual(
            self.manifest["summary"]["total"],
            len(self.cards),
        )

    def test_tier_zero_is_green(self) -> None:
        tier0 = [entry for entry in self.manifest["cards"] if entry["tier"] == 0]
        self.assertEqual(len(tier0), 137)
        bad = [
            entry
            for entry in tier0
            if entry["status"] not in ("scripted", "vanilla")
        ]
        self.assertEqual(bad, [])

    def test_tier_one_is_scripted(self) -> None:
        tier1 = [entry for entry in self.manifest["cards"] if entry["tier"] == 1]
        self.assertEqual(len(tier1), 10)
        self.assertTrue(all(entry["status"] == "scripted" for entry in tier1))

    def test_runtime_schema_and_validator_share_one_vocabulary(self) -> None:
        """A word only one side knows is a script that validates and then fails to load (or the reverse)."""
        source = (
            data.ROOT / "DuelAcademyIsland/Source/DuelAcademyIsland/Private/DAEffectRuntime.cpp"
        ).read_text(encoding="utf-8")
        defs = json.loads(
            (data.ROOT / "DuelAcademyIsland/Content/Data/Effects/schema.json").read_text(encoding="utf-8")
        )["$defs"]

        def runtime(function: str) -> set[str]:
            body = source[source.index(f"bool {function}("):]
            return set(re.findall(r'TEXT\("([^"]+)"\)', body[: body.index("return Known")]))

        self.assertEqual(runtime("IsKnownOp"), set(defs["op"]["enum"]))
        self.assertEqual(runtime("IsKnownOp"), set(validate_effects.OP_SPECS))
        self.assertEqual(runtime("IsKnownCostOp"), set(defs["cost"]["properties"]["op"]["enum"]))
        self.assertEqual(runtime("IsKnownCostOp"), set(validate_effects.COST_SPECS))
        self.assertEqual(runtime("IsKnownZone"), set(defs["zone"]["enum"]))
        self.assertEqual(
            runtime("IsKnownTargetRef"),
            set(defs["operation"]["properties"]["target"]["oneOf"][1]["enum"]),
        )

    def test_all_scripts_and_recipes_validate(self) -> None:
        report, stats = validate_effects.validate()
        self.assertEqual(report.errors, [])
        self.assertEqual(stats["fusion"]["total"], 76)
        self.assertEqual(stats["ritual"]["total"], 22)
        self.assertEqual(stats["fusion"]["resolved"], 76)
        self.assertEqual(stats["ritual"]["resolved"], 22)

    def test_unknown_operation_is_rejected_by_schema(self) -> None:
        schema = data.load_json(data.SCHEMA_PATH)
        payload = data.load_json(data.SCRIPTS_DIR / "29.json")
        payload["scripts"][0]["operations"][0]["op"] = "teleport"
        errors = validate_effects.validate_json_schema(payload, schema)
        self.assertTrue(any("teleport" in error for error in errors))

    @unittest.skipIf(validate_effects.Draft202012Validator is None, "jsonschema is not installed")
    def test_compiled_schema_agrees_with_jsonschema(self) -> None:
        """What the quick check accepts is never shown to jsonschema, so it must not accept more (or less)."""
        schema = data.load_json(data.SCHEMA_PATH)
        accepts = validate_effects.compile_schema(schema)
        self.assertIsNotNone(accepts, "the schema uses a keyword compile_schema does not know")
        slow = validate_effects.Draft202012Validator(schema)
        script = data.load_json(data.SCRIPTS_DIR / "29.json")
        self.assertTrue(accepts(script))

        def places(node):
            for key in list(node) if isinstance(node, dict) else range(len(node)):
                yield node, key
                if isinstance(node[key], (dict, list)):
                    yield from places(node[key])

        verdicts = set()
        for node, key in list(places(script)):
            kept = node[key]
            for odd in (None, True, 1, 1.0, 2.5, -1, "", "all", "$self", [], {}, {"min": 1, "max": 2}):
                node[key] = odd
                quick = accepts(script)
                verdicts.add(quick)
                self.assertEqual(quick, slow.is_valid(script), f"{key} = {odd!r}")
            node[key] = kept
        self.assertEqual(verdicts, {True, False})
        self.assertIsNone(validate_effects.compile_schema({"type": "string", "format": "date"}))

    def test_manifest_build_is_deterministic(self) -> None:
        self.assertEqual(self.manifest, build_manifest.build(write=False))

    def test_ids_from_only_reads_card_fields(self) -> None:
        self.assertEqual(data._ids_from([1, 2, 1200]), {1, 2, 1200})
        self.assertEqual(data._ids_from({"cards": [1, 2], "amount": 500}), {1, 2})
        self.assertEqual(
            data._ids_from({"rewards": [{"type": "dp", "amount": 500}]}), set()
        )
        self.assertEqual(
            data._ids_from({"reward": {"card_id": 42, "count": 3}}), {42}
        )

    def test_duplicate_script_files_fail_loudly(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            (directory / "1.json").write_text('{"card_id": 1}', encoding="utf-8")
            (directory / "2.json").write_text('{"card_id": 1}', encoding="utf-8")
            with mock.patch.object(data, "SCRIPTS_DIR", directory):
                with self.assertRaises(ValueError):
                    data.script_files()

    def test_recipe_totals_are_derived_from_cards(self) -> None:
        cards = [
            {"card_type": "Fusion Monster"},
            {"card_type": "Ritual Monster"},
            {"card_type": "Spell"},
        ]
        self.assertEqual(audit._expected_recipe_totals(cards), (1, 1))


if __name__ == "__main__":
    unittest.main(verbosity=2)
