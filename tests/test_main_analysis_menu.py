import builtins
import os
import sys
import unittest
from unittest.mock import patch


ROOT_DIR = os.path.dirname(os.path.dirname(__file__))
SRC_DIR = os.path.join(ROOT_DIR, "src")

if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from src import main


class MainAnalysisMenuTests(unittest.TestCase):
    def test_analysis_menu_path_does_not_create_youtube_client(self) -> None:
        youtube_accounts = [
            {
                "id": "acct-1",
                "nickname": "@channel",
                "firefox_profile": "/tmp/profile",
                "niche": "emotional storytelling",
                "language": "English",
            }
        ]
        analysis_result = {
            "json_path": "/tmp/report.json",
            "markdown_path": "/tmp/report.md",
            "report": {"llm_summary": "- Focus on DNA reveals"},
        }

        with (
            patch.object(builtins, "input", side_effect=["1"]),
            patch.object(main, "question", side_effect=["1", "3", "5"]),
            patch.object(main, "get_accounts", return_value=youtube_accounts),
            patch.object(main, "run_channel_analysis", return_value=analysis_result),
            patch.object(main, "rem_temp_files"),
            patch.object(main, "YouTube") as youtube_class,
        ):
            main.main()

        youtube_class.assert_not_called()


if __name__ == "__main__":
    unittest.main()
