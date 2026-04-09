import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch


ROOT_DIR = os.path.dirname(os.path.dirname(__file__))
SRC_DIR = os.path.join(ROOT_DIR, "src")

if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from src import youtube_operator


def _default_state() -> dict[str, object]:
    return {
        "schema_version": 1,
        "status": "idle",
        "account_uuid": "",
        "active_run_id": "",
        "lock_expires_at": "",
        "run_started_at": "",
        "run_heartbeat_at": "",
        "last_completed_run_at": "",
        "last_successful_upload_at": "",
        "last_upload_attempt_at": "",
        "last_publish_verified_at": "",
        "last_analytics_sync_at": "",
        "last_analysis_report_at": "",
        "next_upload_due_at": "",
        "next_analytics_sync_due_at": "",
        "next_analysis_due_at": "",
        "next_retry_at": "",
        "retry_target_run_id": "",
        "consecutive_failures": 0,
        "last_error": "",
        "last_error_step": "",
    }


class YouTubeOperatorTests(unittest.TestCase):
    def test_operator_runs_creation_and_analysis_when_due(self) -> None:
        state = _default_state()

        def save_state(update: dict[str, object]) -> dict[str, object]:
            state.update(update)
            return dict(state)

        with (
            patch.object(
                youtube_operator,
                "load_youtube_operator_state",
                return_value=dict(state),
            ),
            patch.object(
                youtube_operator, "save_youtube_operator_state", side_effect=save_state
            ),
            patch.object(
                youtube_operator, "_resolve_account", return_value={"id": "acc-1"}
            ),
            patch.object(
                youtube_operator,
                "load_video_metadata_history",
                return_value=[],
            ),
            patch.object(youtube_operator, "_get_retry_candidate", return_value=None),
            patch.object(
                youtube_operator,
                "_run_creation_cycle",
                return_value={
                    "upload_status": "success",
                    "upload_url": "https://www.youtube.com/watch?v=abc123",
                    "run_id": "run-1",
                },
            ),
            patch.object(
                youtube_operator,
                "run_channel_analysis",
                return_value={"markdown_path": "/tmp/report.md"},
            ) as run_channel_analysis,
            patch.object(
                youtube_operator,
                "get_youtube_operator_upload_interval_hours",
                return_value=56,
            ),
            patch.object(
                youtube_operator,
                "get_youtube_operator_analysis_interval_hours",
                return_value=168,
            ),
            patch.object(
                youtube_operator,
                "get_youtube_operator_sync_interval_hours",
                return_value=24,
            ),
            patch.object(
                youtube_operator, "get_youtube_operator_lock_minutes", return_value=120
            ),
            patch.object(
                youtube_operator,
                "get_youtube_operator_retry_delay_minutes",
                return_value=60,
            ),
        ):
            result = youtube_operator.run_youtube_operator()

        self.assertEqual(result["status"], "idle")
        self.assertEqual(result["actions"], ["create-upload", "channel-analysis"])
        self.assertEqual(state["account_uuid"], "acc-1")
        self.assertEqual(state["retry_target_run_id"], "")
        self.assertEqual(state["analysis_report_path"], "/tmp/report.md")
        run_channel_analysis.assert_called_once_with(lookback_days=120, sync=False)

    def test_operator_retries_pending_upload_before_creating_new_video(self) -> None:
        now = datetime.now(timezone.utc)
        state = _default_state()
        state["next_upload_due_at"] = (now - timedelta(hours=1)).isoformat()
        state["next_analysis_due_at"] = (now + timedelta(hours=24)).isoformat()
        retry_candidate = {
            "run_id": "run-pending",
            "upload_status": "failed",
            "video_path": "/tmp/video.mp4",
        }

        def save_state(update: dict[str, object]) -> dict[str, object]:
            state.update(update)
            return dict(state)

        with (
            patch.object(
                youtube_operator,
                "load_youtube_operator_state",
                return_value=dict(state),
            ),
            patch.object(
                youtube_operator, "save_youtube_operator_state", side_effect=save_state
            ),
            patch.object(
                youtube_operator, "_resolve_account", return_value={"id": "acc-1"}
            ),
            patch.object(
                youtube_operator, "_get_retry_candidate", return_value=retry_candidate
            ),
            patch.object(
                youtube_operator,
                "_retry_existing_upload",
                return_value={
                    "upload_status": "success",
                    "upload_url": "https://www.youtube.com/watch?v=retry1",
                    "run_id": "run-pending",
                },
            ) as retry_upload,
            patch.object(youtube_operator, "_run_creation_cycle") as create_cycle,
            patch.object(
                youtube_operator,
                "get_youtube_operator_upload_interval_hours",
                return_value=56,
            ),
            patch.object(
                youtube_operator,
                "get_youtube_operator_analysis_interval_hours",
                return_value=168,
            ),
            patch.object(
                youtube_operator,
                "get_youtube_operator_sync_interval_hours",
                return_value=24,
            ),
            patch.object(
                youtube_operator, "get_youtube_operator_lock_minutes", return_value=120
            ),
            patch.object(
                youtube_operator,
                "get_youtube_operator_retry_delay_minutes",
                return_value=60,
            ),
        ):
            result = youtube_operator.run_youtube_operator()

        self.assertEqual(result["actions"], ["retry-upload"])
        retry_upload.assert_called_once()
        create_cycle.assert_not_called()
        self.assertEqual(state["retry_target_run_id"], "")

    def test_operator_skips_when_lock_is_active(self) -> None:
        future = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()
        state = _default_state()
        state["active_run_id"] = "run-active"
        state["lock_expires_at"] = future

        with patch.object(
            youtube_operator, "load_youtube_operator_state", return_value=state
        ):
            result = youtube_operator.run_youtube_operator()

        self.assertEqual(result["status"], "skipped")
        self.assertEqual(result["reason"], "locked")

    def test_bootstrap_state_uses_last_successful_upload_time(self) -> None:
        now = datetime(2026, 4, 10, 12, 0, tzinfo=timezone.utc)
        state = _default_state()

        with (
            patch.object(
                youtube_operator,
                "load_video_metadata_history",
                return_value=[
                    {
                        "upload_status": "success",
                        "published_at": "2026-04-09T12:00:00+00:00",
                    }
                ],
            ),
            patch.object(
                youtube_operator,
                "get_youtube_operator_upload_interval_hours",
                return_value=56,
            ),
        ):
            bootstrapped = youtube_operator._bootstrap_state_from_history(state, now)

        self.assertEqual(
            bootstrapped["next_upload_due_at"], "2026-04-11T20:00:00+00:00"
        )
        self.assertEqual(
            bootstrapped["last_successful_upload_at"],
            "2026-04-09T12:00:00+00:00",
        )

    def test_retry_candidate_skips_legacy_failure_superseded_by_success(self) -> None:
        history = [
            {
                "timestamp": "2026-04-01T17:39:53.441181",
                "video_path": "/tmp/video.mp4",
                "upload_status": "failed",
            },
            {
                "run_id": "run-success",
                "timestamp": "2026-04-01T17:41:34.131004",
                "video_path": "/tmp/video.mp4",
                "upload_status": "success",
                "uploaded_video_url": "https://www.youtube.com/watch?v=abc123",
            },
        ]

        with patch.object(
            youtube_operator,
            "load_video_metadata_history",
            return_value=history,
        ):
            candidate = youtube_operator._get_retry_candidate()

        self.assertIsNone(candidate)

    def test_retry_candidate_adds_run_id_for_legacy_entry(self) -> None:
        history = [
            {
                "timestamp": "2026-04-01T17:39:53.441181",
                "video_path": "/tmp/video.mp4",
                "title": "Legacy upload",
                "upload_status": "failed",
            }
        ]

        with patch.object(
            youtube_operator,
            "load_video_metadata_history",
            return_value=history,
        ):
            candidate = youtube_operator._get_retry_candidate()

        self.assertIsNotNone(candidate)
        if candidate is None:
            self.fail("Expected a retry candidate for legacy metadata")
        self.assertTrue(str(candidate.get("run_id", "")).strip())


if __name__ == "__main__":
    unittest.main()
