#!/bin/bash
crontab << 'EOF'
# ============================================
# YouTube Shorts - AUTONOMOUS OPERATOR
# Frequent tick + self-managed scheduling/retries
# ============================================

# Tick every 30 minutes. The operator decides whether a creation/upload,
# retry, analytics sync, or analysis/report run is actually due.
*/30 * * * * cd /home/violet/workspace/MoneyPrinterV2 && DISPLAY=:99 /home/violet/workspace/MoneyPrinterV2/.venv/bin/python3 /home/violet/workspace/MoneyPrinterV2/src/cron.py youtube-operator >> /home/violet/workspace/MoneyPrinterV2/cron_operator.log 2>&1

# VNC Auto-Management (keep these)
@reboot /home/violet/start-vnc.sh >> /home/violet/vnc-reboot.log 2>&1
*/5 * * * * /home/violet/check-vnc.sh >> /home/violet/vnc-check.log 2>&1
EOF

echo "✅ Cron updated to autonomous operator mode"
echo "   Operator tick: every 30 minutes"
echo ""
echo "New schedule:"
crontab -l | grep -E "^\*/30|^#"
