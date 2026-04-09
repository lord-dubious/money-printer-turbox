import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch


ROOT_DIR = os.path.dirname(os.path.dirname(__file__))
SRC_DIR = os.path.join(ROOT_DIR, "src")

if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from src.story_planning import StoryPlan
from src.youtube_workflow import (
    PlannedVideoRun,
    finalize_upload,
    generate_planned_video,
    persist_video_metadata,
    should_use_story_planning,
)


class DummyYouTube:
    def __init__(self) -> None:
        self.video_path = "/tmp/video.mp4"
        self.subject = "finding old voicemails from someone who hasn't called yet"
        self.script = (
            "Would you play a voicemail from tomorrow? The call knew too much."
        )
        self.metadata = {"title": "Test title", "description": "Test description"}
        self.images = ["a.png", "b.png"]
        self._account_uuid = "acc-1"
        self._account_nickname = "@channel"
        self._fp_profile_path = "/profiles/test"
        self.language = "English"
        self.niche = "emotional horror storytelling"

    def upload_video(self) -> bool:
        return True

    def generate_prompts(self) -> None:
        self.image_prompts = ["prompt-1"]

    def generate_image(self, prompt: str) -> None:
        self.images.append(f"{prompt}.png")

    def generate_script_to_speech(self, tts) -> None:
        return None

    def combine(self) -> str:
        return self.video_path


class YouTubeWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.plan = StoryPlan(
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

    def test_story_workflow_detection_matches_storytelling_niches(self) -> None:
        self.assertTrue(should_use_story_planning("emotional horror storytelling"))
        self.assertFalse(should_use_story_planning("cooking tutorials"))

    def test_persist_video_metadata_keeps_theme_and_mood_compatible(self) -> None:
        youtube = DummyYouTube()

        with patch("src.youtube_workflow.upsert_video_metadata") as upsert_mock:
            metadata = persist_video_metadata(
                "run-1", youtube, self.plan, "pending", ""
            )

        self.assertEqual(metadata["theme"], "mystery_creepy")
        self.assertEqual(metadata["mood"], "mystery_creepy")
        self.assertEqual(metadata["account_uuid"], "acc-1")
        upsert_mock.assert_called_once()

    def test_finalize_upload_marks_missing_url_as_pending_verification(self) -> None:
        youtube = DummyYouTube()
        run = PlannedVideoRun(
            run_id="run-2", story_plan=self.plan, validation_score=82.0
        )

        with patch("src.youtube_workflow.persist_video_metadata") as persist_mock:
            result = finalize_upload(youtube, run)

        self.assertTrue(result["upload_success"])
        self.assertFalse(result["upload_verified"])
        self.assertEqual(result["upload_status"], "uploaded_url_pending")
        persist_mock.assert_called_once()

    def test_generate_planned_video_passes_benchmark_brief_to_metadata(self) -> None:
        youtube = DummyYouTube()
        benchmark_brief = {
            "query": "creepy mystery story short",
            "packaging_takeaway": "Mystery search winners lead with one impossible detail.",
        }

        with (
            patch(
                "src.youtube_workflow.load_theme_benchmark_context",
                return_value={
                    "mystery_creepy": benchmark_brief,
                },
            ),
            patch("src.youtube_workflow.StoryPlanner") as planner_cls,
            patch("src.youtube_workflow.StoryGenerator") as generator_cls,
            patch("src.youtube_workflow.persist_video_metadata"),
            patch("src.youtube_workflow.get_script_sentence_length", return_value=4),
        ):
            planner = planner_cls.return_value
            planner.create_plan.return_value = self.plan
            planner.get_benchmark_brief.return_value = benchmark_brief

            generator = generator_cls.return_value
            generator.generate_script.return_value = (
                "Would you play a voicemail from tomorrow? The call knew too much.",
                SimpleNamespace(score=91.0),
            )
            generator.generate_metadata.return_value = {
                "title": "Test title",
                "description": "Test description",
            }

            generate_planned_video(youtube, object())

        generator.generate_metadata.assert_called_once()
        self.assertEqual(
            generator.generate_metadata.call_args.kwargs["benchmark_brief"]["query"],
            "creepy mystery story short",
        )


if __name__ == "__main__":
    unittest.main()
