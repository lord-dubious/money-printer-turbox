# How Money Printer Turbox Differs From MoneyPrinterV2

Money Printer Turbox is a branch-style extraction of the most mature YouTube automation work from MoneyPrinterV2.

## Upstream baseline

The upstream project already had:

- Selenium-based YouTube upload
- planned video generation
- analytics sync foundations
- a broader multi-feature repo structure beyond YouTube

## What was added in Turbox

### Benchmark-backed learning loop
- topic benchmark snapshots under `.mp/topic_benchmarks.json`
- benchmark-aware strategy reports under `.mp/analysis_reports/`
- benchmark brief injection into planning and metadata prompts

### Unattended operator control plane
- `src/youtube_operator.py`
- 30-minute cron heartbeat via `src/cron.py youtube-operator`
- file-backed operator state under `.mp/youtube_operator_state.json`
- retry-first behavior for failed/pending uploads
- analytics sync and scheduled channel analysis in the same operator loop

### Runtime hardening
- versioned benchmark store boundary
- malformed JSON tolerance for benchmark/operator state
- legacy metadata migration for retry safety
- configurable publish visibility instead of a hardcoded unlisted upload default

## What was intentionally not changed

- Selenium/Firefox remains the upload mechanism
- no SQL/vector/reranking layer was added
- no broader rewrite of the whole MoneyPrinter multi-product repo was attempted

## Why branch it out

The YouTube operator became polished enough to stand on its own as a showcase project. This branch isolates the strongest agentic-development story from the larger MoneyPrinter codebase and makes the architecture easier to evaluate on its own merits.
