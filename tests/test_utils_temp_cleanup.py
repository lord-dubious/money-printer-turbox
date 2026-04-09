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

from src import utils


class TempCleanupTests(unittest.TestCase):
    def test_rem_temp_files_preserves_directories(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            mp_dir = os.path.join(temp_dir, ".mp")
            os.makedirs(os.path.join(mp_dir, "analysis_reports"), exist_ok=True)

            temp_file = os.path.join(mp_dir, "temp.tmp")
            json_file = os.path.join(mp_dir, "state.json")
            with open(temp_file, "w", encoding="utf-8") as handle:
                handle.write("temporary")
            with open(json_file, "w", encoding="utf-8") as handle:
                handle.write("{}")

            with patch.object(utils, "ROOT_DIR", temp_dir):
                utils.rem_temp_files()

            self.assertFalse(os.path.exists(temp_file))
            self.assertTrue(os.path.exists(json_file))
            self.assertTrue(os.path.isdir(os.path.join(mp_dir, "analysis_reports")))


if __name__ == "__main__":
    unittest.main()
