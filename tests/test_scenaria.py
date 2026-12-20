"""Automated verification tests for ScenarIA (core DB/prompt unit tests + optional FastAPI integration tests)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from app.database import db_session, parse_block_ids, parse_tags, slugify
from app.init_db import BASE_CATEGORIES, init_and_seed
from app.prompt_utils import assemble_raw_prompt, clean_ai_output, get_system_prompt


class CoreUnitTests(unittest.TestCase):
    def test_prompt_assembly_cleans_commas_and_duplicates(self) -> None:
        raw = assemble_raw_prompt([
            "  rain-slicked cyberpunk alley , ",
            "",
            " , ",
            "Rain-slicked cyberpunk alley",
            "35mm anamorphic lens;;",
            "neon cyan lighting , , glowing mist.",
        ])
        self.assertEqual(
            raw,
            "rain-slicked cyberpunk alley, 35mm anamorphic lens, neon cyan lighting, glowing mist",
        )
        self.assertNotIn(",,", raw)

    def test_clean_ai_output_strips_wrappers_and_thinking(self) -> None:
        dirty = '<think>internal reasoning</think>\nPrompt: "A cinematic dolly-in shot.\n\nSoft rain falls."'
        self.assertEqual(clean_ai_output(dirty), "A cinematic dolly-in shot. Soft rain falls.")

    def test_system_prompts_en_and_fr(self) -> None:
        self.assertIn("English", get_system_prompt("en"))
        self.assertIn("français", get_system_prompt("fr"))

    def test_database_helpers(self) -> None:
        self.assertEqual(slugify("Lumière & Ambiance"), "lumiere-ambiance")
        self.assertEqual(parse_tags("nuit, Cinéma, nuit, pluie"), ["nuit", "Cinéma", "pluie"])
        self.assertEqual(parse_block_ids('[1, 2, 2, "3", "bad"]'), [1, 2, 3])

    def test_init_and_seed_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.db"
            first = init_and_seed(db_path)
            self.assertEqual(first["categories_created"], len(BASE_CATEGORIES))
            self.assertEqual(first["categories_created"], 11)
            self.assertGreaterEqual(first["blocks_created"], 55)
            self.assertEqual(first["projects_created"], 1)
            self.assertEqual(first["scenes_created"], 2)

            # Second run must be idempotent
            second = init_and_seed(db_path)
            self.assertEqual(second["categories_created"], 0)
            self.assertEqual(second["blocks_created"], 0)
            self.assertEqual(second["projects_created"], 0)
            self.assertEqual(second["scenes_created"], 0)

            # Verify every base category has sample blocks and demo scenes preserve selected_block_ids & final_prompt
            with db_session(db_path) as conn:
                cat_counts = conn.execute(
                    """
                    SELECT c.name, COUNT(b.id) AS cnt
                    FROM categories c
                    LEFT JOIN blocks b ON b.category_id = c.id
                    GROUP BY c.id
                    """
                ).fetchall()
                for row in cat_counts:
                    self.assertGreaterEqual(row["cnt"], 5, f"Category {row['name']} should have >= 5 sample blocks")

                scenes = conn.execute("SELECT * FROM scenes ORDER BY id ASC").fetchall()
                self.assertEqual(len(scenes), 2)
                self.assertEqual(len(json.loads(scenes[0]["selected_block_ids"])), 11)
                self.assertTrue(len(scenes[0]["final_prompt"]) > 100)


if __name__ == "__main__":
    unittest.main()
