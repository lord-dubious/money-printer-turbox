#!/usr/bin/env python3
"""
Pre-download geckodriver to avoid network issues in cron
Run this once before setting up cron jobs
"""

import sys

sys.path.insert(0, "/home/violet/workspace/MoneyPrinterV2/src")

print("🔧 Pre-downloading geckodriver for cron jobs...")
print("   This ensures cron never needs network access to GitHub")

try:
    from webdriver_manager.firefox import GeckoDriverManager

    driver_path = GeckoDriverManager().install()
    print(f"✅ Geckodriver cached at: {driver_path}")
    print("✅ Cron jobs can now run without network issues!")
except Exception as e:
    print(f"❌ Error: {e}")
    sys.exit(1)
