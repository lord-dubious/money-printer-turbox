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

from src import cron


class CronAnalysisTests(unittest.TestCase):
    def test_youtube_analysis_does_not_require_account_id(self) -> None:
        with (
            patch.object(cron, "run_channel_analysis") as run_channel_analysis,
            patch.object(cron, "get_verbose", return_value=False),
            patch.object(sys, "argv", ["cron.py", "youtube-analysis"]),
        ):
            cron.main()

        run_channel_analysis.assert_called_once_with(lookback_days=120)

    def test_youtube_operator_does_not_require_account_id(self) -> None:
        run_youtube_operator = lambda account_id="": {
            "status": "idle",
            "account_id": account_id,
        }

        with (
            patch.object(cron, "get_verbose", return_value=False),
            patch.object(sys, "argv", ["cron.py", "youtube-operator"]),
            patch.dict(
                sys.modules,
                {
                    "youtube_operator": SimpleNamespace(
                        run_youtube_operator=run_youtube_operator
                    )
                },
            ),
        ):
            cron.main()


if __name__ == "__main__":
    unittest.main()
