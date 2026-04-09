import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT_DIR = os.path.dirname(os.path.dirname(__file__))
SRC_DIR = os.path.join(ROOT_DIR, "src")

if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from src import cache
from src import story_planning


class StoryPlanningTests(unittest.TestCase):
    def test_planner_avoids_recent_duplicate_subjects(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            os.makedirs(os.path.join(temp_dir, ".mp"), exist_ok=True)
            history_path = os.path.join(temp_dir, ".mp", "video_metadata.json")
            with open(history_path, "w", encoding="utf-8") as handle:
                json.dump(
                    [
                        {
                            "run_id": "1",
                            "theme": "mystery_creepy",
                            "subject": "wrong number text from deceased loved one's old phone number with impossible knowledge",
                            "hook": "Would you answer a text from someone who died last year?",
                            "cta_question": "What would you do?",
                        }
                    ],
                    handle,
                    indent=2,
                )

            planner = story_planning.StoryPlanner(
                story_themes={
                    "mystery_creepy": [
                        "wrong number text from deceased loved one's old phone number with impossible knowledge",
                        "finding your own childhood drawings predicting events that just happened",
                    ]
                },
                theme_weights={"mystery_creepy": 1.0},
                retention_hooks={
                    "mystery_creepy": [
                        "Would you answer a text from someone who died last year?"
                    ],
                    "historical_discovery": [
                        "What would you do if tomorrow warned you first?"
                    ],
                },
                cta_questions=["What would you do?", "Would you keep reading?"],
            )

            with (
                patch.object(cache, "ROOT_DIR", temp_dir),
                patch.object(
                    story_planning,
                    "load_video_metadata_history",
                    wraps=cache.load_video_metadata_history,
                ),
                patch.object(story_planning, "load_story_performance", return_value=[]),
            ):
                plan = planner.create_plan()

        self.assertEqual(
            plan.subject,
            "finding your own childhood drawings predicting events that just happened",
        )
        self.assertNotEqual(plan.cta, "What would you do?")

    def test_generator_uses_fallback_after_failed_attempts(self) -> None:
        plan = story_planning.StoryPlan(
            theme="mystery_creepy",
            subject="finding old voicemails from someone who hasn't called yet",
            hook="Would you play a voicemail from tomorrow?",
            hook_category="mystery_creepy",
            cta="What would you do next?",
            novelty_reason="Fresh angle",
            emotional_core="grief colliding with the impossible",
            reveal_style="reveal proof that time or memory has already been altered",
            pacing_note="Fast escalation",
            recent_subjects=[],
            suppressed_subjects=[],
        )
        generator = story_planning.StoryGenerator()

        invalid_result = story_planning.ValidationResult(
            is_valid=False,
            score=20.0,
            issues=["too weak"],
            strengths=[],
        )

        with (
            patch.object(story_planning, "generate_text", return_value="flat draft"),
            patch.object(generator.validator, "validate", return_value=invalid_result),
        ):
            script, result = generator.generate_script(
                plan, language="English", sentence_length=4
            )

        self.assertTrue(script.startswith(plan.hook))
        self.assertIn("The message felt too personal to ignore.", script)
        self.assertEqual(result.score, 20.0)

    def test_metadata_prefers_same_theme_winner_examples(self) -> None:
        plan = story_planning.StoryPlan(
            theme="historical_discovery",
            subject="A 1950s time capsule reveals a letter meant for a granddaughter who was never born",
            hook="What if a 1950s time capsule knew your name before you were born?",
            hook_category="historical_discovery",
            cta="Would you open the next envelope?",
            novelty_reason="Fresh angle",
            emotional_core="a forgotten object reopening a buried truth",
            reveal_style="reveal why the discovered object matters right now",
            pacing_note="Fast escalation",
            recent_subjects=[],
            suppressed_subjects=[],
        )
        generator = story_planning.StoryGenerator()
        prompts: list[str] = []

        def fake_generate_text(prompt: str) -> str:
            prompts.append(prompt)
            if "Write 4 YouTube Shorts title options" in prompt:
                return "Opening 1950s Time Capsule Letter\nA Diary Predicted Her Return"
            return "She opens a 1950s time capsule and finds a letter addressed to her by name."

        with (
            patch.object(
                story_planning,
                "load_story_performance",
                return_value=[
                    {
                        "theme": "historical_discovery",
                        "pillar": "historical_discovery",
                        "title": "Opening 1950s Time Capsule & Interviewing Relatives",
                        "package_score": 16.68,
                        "hold_score": 22.48,
                        "views": 180,
                    },
                    {
                        "theme": "dna_family_secret",
                        "pillar": "dna_family_secret",
                        "title": "DNA Test Reveals Best Friends Are Actually Biological Siblings",
                        "package_score": 15.84,
                        "hold_score": 37.61,
                        "views": 114,
                    },
                ],
            ),
            patch.object(
                story_planning, "load_video_metadata_history", return_value=[]
            ),
            patch.object(
                story_planning, "generate_text", side_effect=fake_generate_text
            ),
        ):
            metadata = generator.generate_metadata(plan, "Story body")

        title_prompt = prompts[0]
        self.assertIn(
            "Opening 1950s Time Capsule & Interviewing Relatives", title_prompt
        )
        self.assertNotIn(
            "DNA Test Reveals Best Friends Are Actually Biological Siblings",
            title_prompt,
        )
        self.assertEqual(metadata["title"], "Opening 1950s Time Capsule Letter")

    def test_metadata_prompt_includes_48h_same_theme_examples(self) -> None:
        plan = story_planning.StoryPlan(
            theme="historical_discovery",
            subject="A hidden family letter inside a 1950s capsule rewrites the town's history",
            hook="What if a 1950s time capsule exposed your family first?",
            hook_category="historical_discovery",
            cta="Would you read the second letter?",
            novelty_reason="Fresh angle",
            emotional_core="a forgotten object reopening a buried truth",
            reveal_style="reveal why the discovered object matters right now",
            pacing_note="Fast escalation",
            recent_subjects=[],
            suppressed_subjects=[],
        )
        generator = story_planning.StoryGenerator()
        prompts: list[str] = []

        def fake_generate_text(prompt: str) -> str:
            prompts.append(prompt)
            if "Write 4 YouTube Shorts title options" in prompt:
                return (
                    "Opening 1950s Capsule Letter\nThe Letter Inside the Time Capsule"
                )
            return "She opens a 1950s time capsule and finds the letter everyone hid."

        with (
            patch.object(
                story_planning,
                "load_story_performance",
                return_value=[
                    {
                        "theme": "historical_discovery",
                        "pillar": "historical_discovery",
                        "title": "Opening 1950s Time Capsule & Interviewing Relatives",
                        "package_score": 16.68,
                        "hold_score": 22.48,
                        "views": 180,
                    }
                ],
            ),
            patch.object(
                story_planning,
                "load_video_metadata_history",
                return_value=[
                    {
                        "title": "Opening 1950s Time Capsule & Interviewing Relatives",
                        "theme": "historical_discovery",
                        "evaluation_48h": {
                            "captured_at": "2026-04-05T00:00:00+00:00",
                            "views_per_day": 28.0,
                            "average_view_percentage": 31.0,
                        },
                    },
                    {
                        "title": "DNA Test Reveals Best Friends Are Actually Biological Siblings",
                        "theme": "dna_family_secret",
                        "evaluation_48h": {
                            "captured_at": "2026-04-05T00:00:00+00:00",
                            "views_per_day": 18.0,
                            "average_view_percentage": 47.0,
                        },
                    },
                ],
            ),
            patch.object(
                story_planning, "generate_text", side_effect=fake_generate_text
            ),
        ):
            metadata = generator.generate_metadata(plan, "Story body")

        title_prompt = prompts[0]
        self.assertIn(
            "Fast-starting 48-hour examples from the same pillar: Opening 1950s Time Capsule & Interviewing Relatives",
            title_prompt,
        )
        self.assertNotIn(
            "DNA Test Reveals Best Friends Are Actually Biological Siblings (18)",
            title_prompt,
        )
        self.assertIn(
            metadata["title"],
            {
                "Opening 1950s Capsule Letter",
                "The Letter Inside the Time Capsule",
            },
        )

    def test_metadata_prompt_includes_benchmark_brief(self) -> None:
        plan = story_planning.StoryPlan(
            theme="historical_discovery",
            subject="A hidden family letter inside a 1950s capsule rewrites the town's history",
            hook="What if a 1950s time capsule exposed your family first?",
            hook_category="historical_discovery",
            cta="Would you read the second letter?",
            novelty_reason="Fresh angle",
            emotional_core="a forgotten object reopening a buried truth",
            reveal_style="reveal why the discovered object matters right now",
            pacing_note="Fast escalation",
            recent_subjects=[],
            suppressed_subjects=[],
        )
        generator = story_planning.StoryGenerator()
        prompts: list[str] = []

        def fake_generate_text(prompt: str) -> str:
            prompts.append(prompt)
            if "Write 4 YouTube Shorts title options" in prompt:
                return "Opening 1950s Capsule Letter"
            return "She opens a 1950s time capsule and finds the letter everyone hid."

        with (
            patch.object(story_planning, "load_story_performance", return_value=[]),
            patch.object(
                story_planning, "load_video_metadata_history", return_value=[]
            ),
            patch.object(
                story_planning, "generate_text", side_effect=fake_generate_text
            ),
        ):
            generator.generate_metadata(
                plan,
                "Story body",
                benchmark_brief={
                    "query": "time capsule mystery story",
                    "top_titles": [
                        "Time Capsule Opens With a Letter Written to a Stranger"
                    ],
                    "packaging_takeaway": "Historical discovery winners are leading with a named object and one impossible twist.",
                    "opportunity_gap": "Differentiate with a more personal family stake than the obvious archive reveal.",
                },
            )

        title_prompt = prompts[0]
        self.assertIn("time capsule mystery story", title_prompt)
        self.assertIn(
            "Historical discovery winners are leading with a named object",
            title_prompt,
        )
        self.assertIn(
            "Time Capsule Opens With a Letter Written to a Stranger", title_prompt
        )


if __name__ == "__main__":
    unittest.main()
