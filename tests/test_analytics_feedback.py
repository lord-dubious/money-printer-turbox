import json
import os
import sys
import tempfile
import unittest
from typing import cast
from unittest.mock import patch


ROOT_DIR = os.path.dirname(os.path.dirname(__file__))
SRC_DIR = os.path.join(ROOT_DIR, "src")

if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from src import analytics
from src import cache


class AnalyticsFeedbackTests(unittest.TestCase):
    def test_extract_video_id_supports_short_and_watch_urls(self) -> None:
        self.assertEqual(
            analytics.extract_video_id("https://www.youtube.com/shorts/abc123XYZ09"),
            "abc123XYZ09",
        )
        self.assertEqual(
            analytics.extract_video_id("https://www.youtube.com/watch?v=abc123XYZ09"),
            "abc123XYZ09",
        )
        self.assertEqual(analytics.extract_video_id("abc123XYZ09"), "abc123XYZ09")

    def test_sync_returns_empty_when_not_configured(self) -> None:
        client = analytics.YouTubeAnalyticsAPI(
            client_secrets_path="/missing/client.json"
        )
        self.assertEqual(client.sync_recent_performance(), [])

    def test_collect_target_video_ids_uses_recent_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            os.makedirs(os.path.join(temp_dir, ".mp"), exist_ok=True)
            metadata_path = os.path.join(temp_dir, ".mp", "video_metadata.json")
            with open(metadata_path, "w", encoding="utf-8") as handle:
                json.dump(
                    [
                        {
                            "run_id": "recent",
                            "timestamp": "2099-01-10T12:00:00",
                            "uploaded_video_url": "https://www.youtube.com/shorts/abc123XYZ09",
                        },
                        {
                            "run_id": "old",
                            "timestamp": "2000-01-10T12:00:00",
                            "uploaded_video_url": "https://www.youtube.com/shorts/old456XYZ09",
                        },
                    ],
                    handle,
                    indent=2,
                )

            client = analytics.YouTubeAnalyticsAPI(
                client_secrets_path=os.path.join(temp_dir, "client.json")
            )

            with (
                patch.object(cache, "ROOT_DIR", temp_dir),
                patch.object(
                    analytics,
                    "load_video_metadata_history",
                    wraps=cache.load_video_metadata_history,
                ),
            ):
                target_ids = client._collect_target_video_ids(None, lookback_days=3650)

        self.assertEqual(target_ids, ["abc123XYZ09"])

    def test_resolve_metadata_entry_falls_back_to_normalized_title(self) -> None:
        client = analytics.YouTubeAnalyticsAPI(
            client_secrets_path="/missing/client.json"
        )
        metadata_entry = {
            "title": "DNA Test Reveals Best Friends Are Actually Biological Siblings #DNAtest #emotional",
            "mood": "dramatic",
            "subject": "DNA reveal story",
            "upload_status": "success",
        }
        title_index = client._load_title_metadata_index({})
        title_index[analytics._normalize_title_for_match(metadata_entry["title"])] = (
            metadata_entry
        )

        resolved = client._resolve_metadata_entry(
            video_id="missing123",
            title="DNA Test Reveals Best Friends Are Actually Biological Siblings",
            metadata_index={},
            title_index=title_index,
        )

        self.assertEqual(resolved, metadata_entry)

    def test_infer_theme_from_legacy_mood_and_title(self) -> None:
        self.assertEqual(
            analytics._infer_theme_from_metadata(
                {
                    "mood": "neutral",
                    "title": "Opening 1950s Time Capsule & Interviewing Relatives",
                }
            ),
            "historical_discovery",
        )
        self.assertEqual(
            analytics._infer_theme_from_metadata(
                {
                    "mood": "dramatic",
                    "title": "DNA Test Reveals Best Friends Are Actually Biological Siblings",
                }
            ),
            "dna_family_secret",
        )

    def test_infer_theme_prefers_mystery_for_wrong_number_titles(self) -> None:
        self.assertEqual(
            analytics._infer_theme_from_metadata(
                {
                    "mood": "neutral",
                    "title": "Wrong Number Texted My Imaginary Friend's Name... I Found My Diary In Abandoned Storage #creepy",
                }
            ),
            "mystery_creepy",
        )

    def test_infer_theme_from_title_without_mood(self) -> None:
        self.assertEqual(
            analytics._infer_theme_from_metadata(
                {
                    "title": "The Moment My DNA Test Proved Everything My Family Told Me Was Wrong",
                }
            ),
            "dna_family_secret",
        )

    def test_title_pattern_avoids_false_family_match(self) -> None:
        self.assertEqual(
            analytics.classify_title_pattern(
                "He Killed Her Father. Now She Has His Eyes."
            ),
            "emotional_reveal",
        )

    def test_blank_question_pattern_stays_blank(self) -> None:
        self.assertEqual(analytics.classify_question_pattern("", "question_hook"), "")

    def test_recommendation_context_ignores_unthemed_outlier_winners(self) -> None:
        context = analytics.build_recommendation_context(
            [
                {
                    "video_id": "off-strategy",
                    "title": "Deaf 16YO Trains in Ice Pool for US Olympic Trials vs Million$",
                    "theme": "",
                    "pillar": "",
                    "views": 10,
                    "likes": 0,
                    "comments": 0,
                    "average_view_percentage": 57.07,
                    "estimated_minutes_watched": 1.0,
                    "upload_date": "2026-04-03T21:05:43Z",
                },
                {
                    "video_id": "on-strategy-1",
                    "title": "Opening 1950s Time Capsule & Interviewing Relatives",
                    "theme": "historical_discovery",
                    "pillar": "historical_discovery",
                    "views": 180,
                    "likes": 0,
                    "comments": 0,
                    "average_view_percentage": 28.86,
                    "estimated_minutes_watched": 5.0,
                    "upload_date": "2026-04-02T23:20:00Z",
                },
                {
                    "video_id": "on-strategy-2",
                    "title": "DNA Test Reveals Best Friends Are Actually Biological Siblings",
                    "theme": "dna_family_secret",
                    "pillar": "dna_family_secret",
                    "views": 114,
                    "likes": 0,
                    "comments": 1,
                    "average_view_percentage": 48.39,
                    "estimated_minutes_watched": 5.0,
                    "upload_date": "2026-04-02T23:29:32Z",
                },
            ]
        )

        hold_winners = cast(list[dict[str, object]], context["hold_winners"])
        package_winners = cast(list[dict[str, object]], context["package_winners"])

        winner_ids = [item["video_id"] for item in hold_winners]
        self.assertNotIn("off-strategy", winner_ids)
        self.assertIn(
            "on-strategy-1",
            [item["video_id"] for item in package_winners],
        )
        self.assertIn("on-strategy-2", winner_ids)

    def test_strategy_brief_uses_48h_snapshots_and_summaries(self) -> None:
        brief = analytics.build_strategy_brief(
            performance_records=[
                {
                    "video_id": "hist-1",
                    "title": "Opening 1950s Time Capsule & Interviewing Relatives",
                    "theme": "historical_discovery",
                    "pillar": "historical_discovery",
                    "views": 180,
                    "likes": 0,
                    "comments": 0,
                    "average_view_percentage": 28.86,
                    "estimated_minutes_watched": 5.0,
                    "upload_date": "2026-04-02T23:20:00Z",
                },
                {
                    "video_id": "dna-1",
                    "title": "DNA Test Reveals Best Friends Are Actually Biological Siblings",
                    "theme": "dna_family_secret",
                    "pillar": "dna_family_secret",
                    "views": 114,
                    "likes": 0,
                    "comments": 1,
                    "average_view_percentage": 48.39,
                    "estimated_minutes_watched": 5.0,
                    "upload_date": "2026-04-02T23:29:32Z",
                },
            ],
            metadata_history=[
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
        )

        packaging_summary = cast(str, brief["packaging_summary"])
        hold_summary = cast(str, brief["hold_summary"])
        self.assertIn("Opening 1950s Time Capsule", packaging_summary)
        self.assertIn("DNA Test Reveals Best Friends", hold_summary)
        evaluation_theme_stats = cast(
            dict[str, dict[str, float]], brief["evaluation_theme_stats"]
        )
        self.assertEqual(
            evaluation_theme_stats["historical_discovery"]["avg_48h_views_per_day"],
            28.0,
        )

    def test_strategy_report_includes_recommendations_and_summary(self) -> None:
        with patch.object(
            analytics,
            "generate_text",
            return_value="- Double down on historical discovery packaging",
        ):
            report = analytics.build_strategy_report(
                performance_records=[
                    {
                        "video_id": "hist-1",
                        "title": "Opening 1950s Time Capsule & Interviewing Relatives",
                        "theme": "historical_discovery",
                        "pillar": "historical_discovery",
                        "views": 180,
                        "likes": 1,
                        "comments": 0,
                        "average_view_percentage": 28.86,
                        "estimated_minutes_watched": 5.0,
                        "upload_date": "2026-04-02T23:20:00Z",
                    },
                    {
                        "video_id": "dna-1",
                        "title": "DNA Test Reveals Best Friends Are Actually Biological Siblings",
                        "theme": "dna_family_secret",
                        "pillar": "dna_family_secret",
                        "views": 114,
                        "likes": 0,
                        "comments": 1,
                        "average_view_percentage": 48.39,
                        "estimated_minutes_watched": 5.0,
                        "upload_date": "2026-04-02T23:29:32Z",
                    },
                ],
                metadata_history=[],
                lookback_days=120,
            )

        recommendations = cast(list[str], report["recommendations"])
        self.assertTrue(recommendations)
        self.assertIn("historical_discovery", json.dumps(report["theme_stats"]))
        self.assertIn("Double down", cast(str, report["llm_summary"]))

    def test_strategy_report_sanitizes_reasoning_heavy_llm_output(self) -> None:
        noisy_summary = """
Let me analyze the data first.

Recommendations:
1. Prioritize DNA family secret narratives because they drive the strongest retention.
2. Improve packaging for DNA titles so the strongest stories win more clicks.
3. Use specific relationship reveals instead of vague mystery hooks.
""".strip()

        with patch.object(analytics, "generate_text", return_value=noisy_summary):
            report = analytics.build_strategy_report(
                performance_records=[
                    {
                        "video_id": "hist-1",
                        "title": "Opening 1950s Time Capsule & Interviewing Relatives",
                        "theme": "historical_discovery",
                        "pillar": "historical_discovery",
                        "views": 180,
                        "likes": 1,
                        "comments": 0,
                        "average_view_percentage": 28.86,
                        "estimated_minutes_watched": 5.0,
                        "upload_date": "2026-04-02T23:20:00Z",
                    },
                    {
                        "video_id": "dna-1",
                        "title": "DNA Test Reveals Best Friends Are Actually Biological Siblings",
                        "theme": "dna_family_secret",
                        "pillar": "dna_family_secret",
                        "views": 114,
                        "likes": 0,
                        "comments": 1,
                        "average_view_percentage": 48.39,
                        "estimated_minutes_watched": 5.0,
                        "upload_date": "2026-04-02T23:29:32Z",
                    },
                ],
                metadata_history=[],
                lookback_days=120,
            )

        llm_summary = cast(str, report["llm_summary"])
        self.assertNotIn("Let me analyze", llm_summary)
        self.assertNotIn("Recommendations:", llm_summary)
        self.assertIn("- Prioritize DNA family secret narratives", llm_summary)

    def test_strategy_report_markdown_uses_synced_count_label(self) -> None:
        with patch.object(
            analytics,
            "generate_text",
            return_value="- Double down on historical discovery packaging",
        ):
            report = analytics.build_strategy_report(
                performance_records=[
                    {
                        "video_id": "hist-1",
                        "title": "Opening 1950s Time Capsule & Interviewing Relatives",
                        "theme": "historical_discovery",
                        "pillar": "historical_discovery",
                        "views": 180,
                        "likes": 1,
                        "comments": 0,
                        "average_view_percentage": 28.86,
                        "estimated_minutes_watched": 5.0,
                        "upload_date": "2026-04-02T23:20:00Z",
                    },
                    {
                        "video_id": "dna-1",
                        "title": "DNA Test Reveals Best Friends Are Actually Biological Siblings",
                        "theme": "dna_family_secret",
                        "pillar": "dna_family_secret",
                        "views": 114,
                        "likes": 0,
                        "comments": 1,
                        "average_view_percentage": 48.39,
                        "estimated_minutes_watched": 5.0,
                        "upload_date": "2026-04-02T23:29:32Z",
                    },
                ],
                metadata_history=[],
                lookback_days=120,
            )

        report["synced_count"] = 2
        markdown = analytics.render_strategy_report_markdown(report)

        self.assertIn("- Records synced this run: 2", markdown)
        self.assertIn("- Analytics records loaded: 2", markdown)
        self.assertNotIn("- Synced records: 2", markdown)

    def test_load_theme_benchmark_context_uses_cached_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(cache, "ROOT_DIR", temp_dir):
                cache.upsert_topic_benchmark(
                    {
                        "query": "dna test reveal story",
                        "captured_at": "2026-04-09T00:00:00+00:00",
                        "sample_size": 4,
                        "summary": {
                            "top_titles": [
                                "DNA Test Reveals Best Friends Are Actually Biological Siblings"
                            ],
                            "top_channels": ["DramaLab"],
                            "top_title_patterns": [
                                {
                                    "pattern": "family_reveal",
                                    "count": 4,
                                    "avg_score": 25.0,
                                }
                            ],
                            "packaging_takeaway": "Family reveal packaging is dominating search winners.",
                            "opportunity_gap": "Use a fresher relationship detail than the obvious sibling reveal.",
                        },
                    }
                )

                context = analytics.load_theme_benchmark_context(
                    ["dna_family_secret"],
                )

        self.assertIn("dna_family_secret", context)
        self.assertEqual(
            context["dna_family_secret"]["query"],
            "dna test reveal story",
        )
        self.assertIn(
            "Family reveal packaging",
            str(context["dna_family_secret"]["packaging_takeaway"]),
        )

    def test_strategy_report_markdown_renders_search_benchmarks(self) -> None:
        benchmark_brief = {
            "dna_family_secret": {
                "query": "dna test reveal story",
                "captured_at": "2026-04-09T00:00:00+00:00",
                "sample_size": 4,
                "top_titles": [
                    "DNA Test Reveals Best Friends Are Actually Biological Siblings"
                ],
                "packaging_takeaway": "Family reveal packaging is dominating search winners.",
                "opportunity_gap": "Use a fresher relationship detail than the obvious sibling reveal.",
            }
        }

        with patch.object(
            analytics,
            "generate_text",
            return_value="- Double down on historical discovery packaging",
        ):
            report = analytics.build_strategy_report(
                performance_records=[
                    {
                        "video_id": "dna-1",
                        "title": "DNA Test Reveals Best Friends Are Actually Biological Siblings",
                        "theme": "dna_family_secret",
                        "pillar": "dna_family_secret",
                        "views": 114,
                        "likes": 0,
                        "comments": 1,
                        "average_view_percentage": 48.39,
                        "estimated_minutes_watched": 5.0,
                        "upload_date": "2026-04-02T23:29:32Z",
                    }
                ],
                metadata_history=[],
                lookback_days=120,
                topic_benchmarks=benchmark_brief,
            )

        markdown = analytics.render_strategy_report_markdown(report)
        self.assertIn("## Search Benchmarks", markdown)
        self.assertIn("dna test reveal story", markdown)
        self.assertIn("Family reveal packaging is dominating", markdown)


if __name__ == "__main__":
    unittest.main()
