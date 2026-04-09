#!/bin/bash
# Helper script to check daily upload cron job status

echo "====================================="
echo "📅 DAILY YOUTUBE UPLOAD CRON STATUS"
echo "====================================="
echo ""

# Show current cron job
echo "Current cron job:"
crontab -l | grep -v "^#" | grep -v "^$" || echo "No cron jobs found"
echo ""

# Check if log file exists
if [ -f /home/violet/workspace/MoneyPrinterV2/cron.log ]; then
    echo "Last cron run: $(tail -5 /home/violet/workspace/MoneyPrinterV2/cron.log | grep -E "AUTOMATION COMPLETE|AUTOMATION FAILED" | tail -1)"
    echo ""
    echo "Last 10 lines of log:"
    tail -10 /home/violet/workspace/MoneyPrinterV2/cron.log
else
    echo "No cron.log yet - cron hasn't run or no output captured"
fi

echo ""
echo "====================================="
echo "Next run: Today at 10:00 AM (or tomorrow if past 10 AM)"
echo "To change time: crontab -e"
echo "To stop: crontab -r"
echo "====================================="
