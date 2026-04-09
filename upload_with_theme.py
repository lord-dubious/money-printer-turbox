#!/usr/bin/env python3
"""
Quick script to manually trigger an upload with a specific theme.
Usage: python3 upload_with_theme.py [sad|hopeful|dramatic|peaceful|neutral]
"""

import sys
import os

sys.path.insert(0, "/home/violet/workspace/MoneyPrinterV2/src")
os.chdir("/home/violet/workspace/MoneyPrinterV2")
os.environ["DISPLAY"] = ":99"

from auto_upload import main, get_random_theme, STORY_THEMES

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in STORY_THEMES:
        # Override with specific theme
        import auto_upload

        mood = sys.argv[1]
        niche = __import__("random").choice(STORY_THEMES[mood])
        print(f"🎯 Manual upload with {mood.upper()} theme: {niche}")
        # Monkey patch for this run
        original_get_random = get_random_theme

        def forced_theme():
            return mood, niche

        import auto_upload

        auto_upload.get_random_theme = forced_theme

    sys.exit(main())
