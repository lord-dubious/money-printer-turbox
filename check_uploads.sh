#!/bin/bash
# Check daily YouTube upload cron status and themes

echo "=============================================="
echo "📅 YOUTUBE SHORTS DAILY UPLOAD SYSTEM"
echo "=============================================="
echo ""

echo "⏰ SCHEDULE:"
echo "   • Morning: 10:00 AM"
echo "   • Afternoon: 4:00 PM (16:00)"
echo ""

echo "🎭 AVAILABLE STORY THEMES:"
echo ""
echo "SAD (Anguish, Melancholy):"
echo "   • Heartbreaking love stories"
echo "   • Family separation/reunion"
echo "   • Regret and redemption"
echo "   • Loneliness to connection"
echo "   • Sacrifice stories"
echo ""
echo "HOPEFUL (Carefree, Uplifting):"
echo "   • Overcoming impossible odds"
echo "   • Second chance transformations"
echo "   • Unexpected kindness chains"
echo "   • Dreams coming true"
echo "   • Forgiveness and healing"
echo ""
echo "DRAMATIC (Night, Reunited):"
echo "   • Mystery/thriller twists"
echo "   • Life-changing discoveries"
echo "   • Race against time"
echo "   • High stakes moments"
echo "   • Secret identity reveals"
echo ""
echo "PEACEFUL (Calm, Serene):"
echo "   • Nature healing stories"
echo "   • Simple life wisdom"
echo "   • Trauma recovery journeys"
echo "   • Mindful moments"
echo "   • Animal bonds"
echo ""
echo "NEUTRAL (Clean, Clear):"
echo "   • Incredible true stories"
echo "   • Bizarre coincidences"
echo "   • Science wonders"
echo "   • Hidden worlds"
echo "   • Time capsule discoveries"
echo ""

echo "=============================================="
echo "📊 CURRENT CRON JOBS:"
crontab -l | grep -v "^#" | grep -v "^$"
echo ""

if [ -f /home/violet/workspace/MoneyPrinterV2/cron_morning.log ]; then
    echo "🌅 LAST MORNING UPLOAD:"
    tail -3 /home/violet/workspace/MoneyPrinterV2/cron_morning.log | grep -E "COMPLETE|FAILED|Theme" | tail -1
    echo ""
fi

if [ -f /home/violet/workspace/MoneyPrinterV2/cron_afternoon.log ]; then
    echo "🌆 LAST AFTERNOON UPLOAD:"
    tail -3 /home/violet/workspace/MoneyPrinterV2/cron_afternoon.log | grep -E "COMPLETE|FAILED|Theme" | tail -1
    echo ""
fi

echo "=============================================="
echo "🛠️  COMMANDS:"
echo "   Check status: ./check_uploads.sh"
echo "   View all logs: tail -f cron_*.log"
echo "   Edit schedule: crontab -e"
echo "   Stop uploads: crontab -r"
echo "   Manual upload: python3 auto_upload.py"
echo "=============================================="
