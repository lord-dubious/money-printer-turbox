import os
import json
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


class CacheStoryDataTests(unittest.TestCase):
    def test_upsert_video_metadata_updates_existing_run(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(cache, "ROOT_DIR", temp_dir):
                cache.upsert_video_metadata({"run_id": "run-1", "title": "First"})
                cache.upsert_video_metadata({"run_id": "run-1", "title": "Updated"})
                history = cache.load_video_metadata_history()

        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["title"], "Updated")

    def test_merge_story_performance_records_replaces_by_video_id(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(cache, "ROOT_DIR", temp_dir):
                cache.merge_story_performance_records(
                    [
                        {"video_id": "abc", "views": 10},
                        {"video_id": "def", "views": 20},
                    ]
                )
                cache.merge_story_performance_records(
                    [
                        {"video_id": "abc", "views": 99},
                    ]
                )
                performance = cache.load_story_performance()

        indexed = {entry["video_id"]: entry["views"] for entry in performance}
        self.assertEqual(indexed["abc"], 99)
        self.assertEqual(indexed["def"], 20)

    def test_upsert_topic_benchmark_replaces_same_query(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(cache, "ROOT_DIR", temp_dir):
                cache.upsert_topic_benchmark(
                    {
                        "query": "DNA Test Reveal Story",
                        "captured_at": "2026-04-09T00:00:00+00:00",
                        "sample_size": 3,
                    }
                )
                cache.upsert_topic_benchmark(
                    {
                        "query": "dna   test reveal story",
                        "captured_at": "2026-04-10T00:00:00+00:00",
                        "sample_size": 5,
                    }
                )
                stored = cache.load_topic_benchmark("dna test reveal story")

        self.assertEqual(stored["sample_size"], 5)
        self.assertEqual(stored["captured_at"], "2026-04-10T00:00:00+00:00")

    def test_topic_benchmark_store_reads_legacy_mapping_shape(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(cache, "ROOT_DIR", temp_dir):
                os.makedirs(os.path.join(temp_dir, ".mp"), exist_ok=True)
                with open(
                    cache.get_topic_benchmarks_path(), "w", encoding="utf-8"
                ) as handle:
                    json.dump(
                        {
                            "dna test reveal story": {
                                "query": "DNA Test Reveal Story",
                                "captured_at": "2026-04-10T00:00:00+00:00",
                                "sample_size": 5,
                            }
                        },
                        handle,
                        indent=2,
                    )

                stored = cache.load_topic_benchmark("dna   test reveal story")

        self.assertEqual(stored["sample_size"], 5)
        self.assertEqual(stored["query"], "DNA Test Reveal Story")

    def test_upsert_topic_benchmark_writes_versioned_payload(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(cache, "ROOT_DIR", temp_dir):
                cache.upsert_topic_benchmark(
                    {
                        "query": "DNA Test Reveal Story",
                        "captured_at": "2026-04-10T00:00:00+00:00",
                        "sample_size": 5,
                    }
                )

                with open(
                    cache.get_topic_benchmarks_path(), "r", encoding="utf-8"
                ) as handle:
                    payload = json.load(handle)

        self.assertEqual(
            payload["schema_version"], cache.TOPIC_BENCHMARK_SCHEMA_VERSION
        )
        self.assertIn("benchmarks", payload)
        self.assertIn("dna test reveal story", payload["benchmarks"])

    def test_topic_benchmark_store_tolerates_malformed_json(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(cache, "ROOT_DIR", temp_dir):
                os.makedirs(os.path.join(temp_dir, ".mp"), exist_ok=True)
                with open(
                    cache.get_topic_benchmarks_path(), "w", encoding="utf-8"
                ) as handle:
                    handle.write("{ definitely-not-valid-json")

                stored = cache.load_topic_benchmark("dna test reveal story")
                all_benchmarks = cache.load_topic_benchmarks()

        self.assertEqual(stored, {})
        self.assertEqual(all_benchmarks, {})

    def test_youtube_operator_state_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(cache, "ROOT_DIR", temp_dir):
                cache.save_youtube_operator_state(
                    {
                        "status": "running",
                        "account_uuid": "acc-1",
                        "next_upload_due_at": "2026-04-12T00:00:00+00:00",
                    }
                )
                state = cache.load_youtube_operator_state()

        self.assertEqual(state["schema_version"], cache.YOUTUBE_OPERATOR_SCHEMA_VERSION)
        self.assertEqual(state["status"], "running")
        self.assertEqual(state["account_uuid"], "acc-1")
        self.assertEqual(state["next_upload_due_at"], "2026-04-12T00:00:00+00:00")

    def test_youtube_operator_state_tolerates_malformed_json(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(cache, "ROOT_DIR", temp_dir):
                os.makedirs(os.path.join(temp_dir, ".mp"), exist_ok=True)
                with open(
                    cache.get_youtube_operator_state_path(), "w", encoding="utf-8"
                ) as handle:
                    handle.write("{ malformed-state")

                state = cache.load_youtube_operator_state()

        self.assertEqual(state["status"], "idle")
        self.assertEqual(state["schema_version"], cache.YOUTUBE_OPERATOR_SCHEMA_VERSION)

    def test_upsert_video_metadata_migrates_legacy_entry_without_run_id(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(cache, "ROOT_DIR", temp_dir):
                os.makedirs(os.path.join(temp_dir, ".mp"), exist_ok=True)
                with open(
                    cache.get_video_metadata_path(), "w", encoding="utf-8"
                ) as handle:
                    json.dump(
                        [
                            {
                                "timestamp": "2026-04-01T17:39:53.441181",
                                "video_path": "/tmp/video.mp4",
                                "title": "Legacy title",
                                "upload_status": "failed",
                            }
                        ],
                        handle,
                        indent=2,
                    )

                cache.upsert_video_metadata(
                    {
                        "timestamp": "2026-04-01T17:39:53.441181",
                        "video_path": "/tmp/video.mp4",
                        "title": "Updated title",
                        "upload_status": "success",
                    }
                )
                history = cache.load_video_metadata_history()

        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["upload_status"], "success")
        self.assertTrue(str(history[0].get("run_id", "")).strip())


if __name__ == "__main__":
    unittest.main()
