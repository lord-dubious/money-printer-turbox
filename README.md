# Money Printer Turbox

Money Printer Turbox is a polished YouTube-focused branch of MoneyPrinterV2. It keeps the original Selenium upload path, but adds a benchmark-backed planning loop, strategy reporting, and an unattended operator that can keep the channel running on a controlled cadence with analytics sync, retry handling, and health state.

## Branched From

- Upstream base: `MoneyPrinterV2`
- Branch intent: extract the most mature YouTube automation slice into a showcase repo
- What stayed the same: the underlying Python/Selenium upload approach
- What changed: planning, reporting, scheduling, recovery, and operator orchestration

See [`docs/branch-differences.md`](docs/branch-differences.md) for the exact branch story and major changes.

## What Turbox Adds

### 1. Benchmark-backed planning
- topic benchmark snapshots stored in `.mp/topic_benchmarks.json`
- benchmark briefs injected into story planning and metadata generation
- strategy reports rendered to `.mp/analysis_reports/*.json` and `.md`

### 2. Autonomous YouTube operator
- 30-minute cron heartbeat via `src/cron.py youtube-operator`
- upload cadence controlled by operator state, not hardcoded sparse cron uploads
- retry-first behavior for failed/pending uploads
- analytics sync and channel-analysis scheduling built into the same control plane
- operator health persisted in `.mp/youtube_operator_state.json`

### 3. Runtime hardening
- versioned JSON-backed benchmark storage abstraction
- malformed benchmark/operator state tolerance
- configurable publish visibility (`public`, `unlisted`, `private`)
- legacy metadata compatibility for retry recovery

## Architecture

The YouTube flow is split into three layers:

1. **Planning and learning**
   - `src/analytics.py`
   - `src/story_planning.py`
   - benchmark cache + strategy report generation
2. **Operator control plane**
   - `src/youtube_operator.py`
   - `src/cron.py`
   - `.mp/youtube_operator_state.json`
3. **Upload execution**
   - `src/classes/YouTube.py`
   - Selenium/Firefox upload flow preserved from MoneyPrinter

## Key Files

- `src/youtube_operator.py` — unattended create/upload/sync/report scheduler
- `src/analytics.py` — benchmark-backed analysis + report engine
- `src/story_planning.py` — benchmark-aware planning and metadata prompts
- `src/youtube_workflow.py` — planned video generation flow
- `src/cache.py` — benchmark store + operator state persistence
- `docs/YouTube.md` — YouTube/operator operating guide

## Configuration

Start from `config.example.json` and provide your own local `config.json`.

Important fields for Turbox:

```json
{
  "firefox_profile": "",
  "headless": false,
  "youtube_publish_visibility": "public",
  "youtube_operator_account_id": "",
  "youtube_operator_upload_interval_hours": 56,
  "youtube_operator_sync_interval_hours": 24,
  "youtube_operator_analysis_interval_hours": 168,
  "youtube_operator_retry_delay_minutes": 60,
  "youtube_operator_lock_minutes": 120
}
```

## Installation

```bash
git clone https://github.com/lord-dubious/money-printer-turbox.git
cd money-printer-turbox
cp config.example.json config.json
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Local Verification

```bash
python3 scripts/preflight_local.py
python3 -m unittest \
  tests.test_youtube_operator \
  tests.test_cache_story_data \
  tests.test_cron_analysis \
  tests.test_youtube_workflow \
  tests.test_analytics_feedback \
  tests.test_story_planning -v
python3 -c "from src.analytics import run_channel_analysis; result = run_channel_analysis(); print(result['markdown_path'])"
```

## Operating Model

- Cron should call the operator frequently.
- The operator decides whether upload, retry, analytics sync, or analysis is due.
- Uploads are **not** performed every cron tick.
- Selenium upload remains the publishing mechanism.

## Why This Repo Exists

This repo exists as a cleaner showcase of the most agentically developed part of the MoneyPrinter codebase:

- benchmark learning
- strategy reporting
- unattended operator design
- failure recovery and runtime hardening

It is meant to show the evolution from a scheduled script into a benchmark-aware autonomous YouTube operator.

## License

This branch inherits the upstream MoneyPrinter licensing model unless replaced explicitly in this repository.
