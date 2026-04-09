# YouTube Shorts Automater

MPV2 uses a similar implementation of V1 (see [MPV1](https://github.com/FujiwaraChoki/MoneyPrinter)), to generate Video-Files and upload them to YouTube Shorts.

In contrast to V1, V2 uses AI generated images as the visuals for the video, instead of using stock footage. This makes the videos more unique and less likely to be flagged by YouTube. V2 also supports music right from the get-go.

## Current Architecture

The YouTube flow now has two distinct layers:

1. **Planning and learning**
   - syncs recent channel analytics when available
   - builds strategy reports under `.mp/analysis_reports/`
   - refreshes topic benchmark snapshots under `.mp/topic_benchmarks.json`
   - feeds a distilled benchmark brief into story planning and metadata generation
2. **Upload execution**
    - still uses the existing Selenium/Firefox upload flow
    - is intentionally unchanged by the benchmark-learning work

The unattended operator now sits above both layers. It is responsible for:

- deciding when a create/upload run is actually due
- retrying failed or pending uploads before creating a new video
- scheduling analytics sync and channel analysis/report generation
- persisting operator health to `.mp/youtube_operator_state.json`
- keeping cron as a simple frequent tick instead of a hardcoded upload schedule

The benchmark layer stays JSON-backed for now. Each topic keeps only the latest cached snapshot, and the file is versioned with `schema_version` so the storage layer can evolve later without breaking old data.

## Relevant Configuration

In your `config.json`, you need the following attributes filled out, so that the bot can function correctly.

```json
{
  "firefox_profile": "The path to your Firefox profile (used to log in to YouTube)",
  "headless": true,
  "llm": "The Large Language Model you want to use to generate the video script.",
  "image_model": "What AI Model you want to use to generate images.",
  "threads": 4,
  "is_for_kids": true,
  "youtube_publish_visibility": "public",
  "youtube_operator_account_id": "",
  "youtube_operator_upload_interval_hours": 56,
  "youtube_operator_sync_interval_hours": 24,
  "youtube_operator_analysis_interval_hours": 168,
  "youtube_operator_retry_delay_minutes": 60,
  "youtube_operator_lock_minutes": 120
}
```

You do **not** need a separate vector database, reranker, or SQL setup for the current benchmark-learning MVP. The benchmark cache is local JSON and reuses the existing YouTube analytics/auth setup already used by the project.

## Benchmark Learning Outputs

The current benchmark-learning loop writes and reads these local artifacts:

- `.mp/topic_benchmarks.json`
  - latest benchmark snapshot per normalized topic query
  - versioned with `schema_version`
- `.mp/analysis_reports/*.json`
- `.mp/analysis_reports/*.md`
- `.mp/youtube_operator_state.json`
  - current operator lock and last successful lifecycle timestamps
  - next upload / sync / analysis due times
  - retry target and last error state for unattended recovery

The strategy report markdown includes a `Search Benchmarks` section when benchmark context is available.

## Operational Smoke Check

Use this lightweight sequence when you want to verify the benchmark-learning loop without redesigning the upload stack:

1. Run `python3 scripts/preflight_local.py`.
2. Run channel analysis and confirm a report is generated:
   - `python3 -c "from src.analytics import run_channel_analysis; result = run_channel_analysis(); print(result['markdown_path'])"`
3. Confirm `.mp/topic_benchmarks.json` exists and contains `schema_version` plus benchmark entries.
4. Confirm the generated markdown report contains `## Search Benchmarks`.
5. Run the normal planned-video path and confirm metadata generation still succeeds with benchmark context present.
6. Keep Selenium upload verification as a normal operational smoke test; the upload implementation itself is intentionally unchanged.

## Unattended Operator

The OS cron schedule should now tick the operator frequently instead of scheduling direct uploads at fixed times. The operator decides when uploads, retries, syncs, and reports are due.

- active cron target: `src/cron.py youtube-operator`
- compatibility wrapper: `auto_upload.py`
- recommended tick frequency: every 30 minutes

The operator uses existing upload history to bootstrap its next upload time, so switching from the old schedule does not immediately force a new upload on the first tick.

## Roadmap

Here are some features that are planned for the future:

- [ ] Subtitles (using either AssemblyAI or locally assembling them)
