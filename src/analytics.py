from __future__ import annotations

import json
import os
import re
import importlib

from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Iterable, List, Mapping, Sequence, cast

try:
    from .cache import (
        get_analysis_reports_path,
        load_topic_benchmark,
        load_topic_benchmarks,
        load_story_performance,
        load_video_metadata_history,
        merge_story_performance_records,
        upsert_topic_benchmark,
        upsert_video_metadata,
    )
    from .llm_provider import generate_text
except ImportError:
    from cache import (
        get_analysis_reports_path,
        load_topic_benchmark,
        load_topic_benchmarks,
        load_story_performance,
        load_video_metadata_history,
        merge_story_performance_records,
        upsert_topic_benchmark,
        upsert_video_metadata,
    )
    from llm_provider import generate_text


@dataclass(frozen=True)
class VideoMetrics:
    video_id: str
    title: str
    upload_date: str
    views: int
    likes: int
    comments: int
    average_view_duration: float
    average_view_percentage: float
    estimated_minutes_watched: float
    subscribers_gained: int
    subscribers_lost: int
    url: str = ""
    theme: str = ""
    subject: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


THEME_BENCHMARK_QUERIES: dict[str, str] = {
    "dna_family_secret": "dna test reveal story",
    "historical_discovery": "time capsule mystery story",
    "mystery_creepy": "creepy mystery story short",
    "emotional_drama": "emotional family drama short",
}

BENCHMARK_CACHE_MAX_AGE_HOURS = 72


def _safe_float(value: object) -> float:
    try:
        if value is None:
            return 0.0
        if isinstance(value, (int, float)):
            return float(value)
        if isinstance(value, str):
            return float(value)
        return 0.0
    except (TypeError, ValueError):
        return 0.0


def _safe_int(value: object) -> int:
    return int(_safe_float(value))


def _parse_datetime(value: object) -> datetime | None:
    if not value:
        return None
    normalized = str(value).strip()
    if not normalized:
        return None
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def classify_title_pattern(title: str) -> str:
    lower_title = title.lower()
    if any(
        token in lower_title
        for token in [
            "wrong number",
            "imaginary friend",
            "voicemail",
            "abandoned storage",
            "grave",
            "dead",
        ]
    ):
        return "mystery_creepy"
    if any(
        token in lower_title
        for token in [
            "dna",
            "siblings",
            "uncle",
            "adoption",
            "biological",
        ]
    ):
        return "family_reveal"
    if any(
        token in lower_title
        for token in ["time capsule", "1950", "letter", "photo", "artifact", "history"]
    ):
        return "historical_discovery"
    if any(
        token in lower_title
        for token in [
            "until",
            "funeral",
            "played for",
            "forgave",
            "goodbye",
            "has his eyes",
            "killed her father",
        ]
    ):
        return "emotional_reveal"
    return "general_reveal"


def classify_question_pattern(text: str, fallback: str) -> str:
    lower_text = text.lower()
    if not lower_text.strip():
        return ""
    if "what if" in lower_text:
        return "what_if"
    if "would you" in lower_text:
        return "would_you"
    if "how would you" in lower_text:
        return "how_would_you"
    if "who" in lower_text or "why" in lower_text:
        return "curiosity_question"
    return fallback


def _normalize_title_for_match(title: object) -> str:
    raw = str(title or "").lower()
    raw = re.sub(r"#\w+", " ", raw)
    raw = re.sub(r"[^a-z0-9\s]", " ", raw)
    return " ".join(raw.split()).strip()


def _infer_theme_from_metadata(metadata: Mapping[str, object]) -> str:
    explicit_theme = str(metadata.get("theme") or metadata.get("pillar") or "").strip()
    if explicit_theme:
        return explicit_theme

    mood = str(metadata.get("mood", "")).strip().lower()
    title = str(metadata.get("title", "")).strip().lower()
    subject = str(metadata.get("subject", "")).strip().lower()
    combined = f"{title} {subject}"

    if any(
        token in combined
        for token in [
            "wrong number",
            "imaginary friend",
            "voicemail",
            "abandoned storage",
            "grave",
            "dead",
        ]
    ):
        return "mystery_creepy"
    if any(
        token in combined
        for token in ["time capsule", "1950", "artifact", "history", "family history"]
    ):
        return "historical_discovery"
    if any(
        token in combined
        for token in ["dna", "siblings", "uncle", "adoption", "biological"]
    ):
        return "dna_family_secret"
    if any(
        token in combined
        for token in ["has his eyes", "killed her father", "played for", "goodbye"]
    ):
        return "emotional_drama"

    if mood in {"dramatic", "sad"}:
        if any(
            token in combined
            for token in ["dna", "siblings", "uncle", "adoption", "biological"]
        ):
            return "dna_family_secret"
        return "emotional_drama"
    if mood == "neutral" and any(
        token in combined
        for token in ["time capsule", "1950", "diary", "artifact", "history"]
    ):
        return "historical_discovery"
    if mood in {"weird", "scary", "creepy", "mysterious"}:
        return "mystery_creepy"
    if any(
        token in combined for token in ["time capsule", "1950", "diary", "artifact"]
    ):
        return "historical_discovery"
    if any(
        token in combined for token in ["played for", "forgave", "goodbye", "daughter"]
    ):
        return "emotional_drama"
    return ""


def _as_mapping_sequence(value: object) -> list[Mapping[str, object]]:
    if not isinstance(value, list):
        return []
    raw_items = cast(list[object], value)
    return [item for item in raw_items if isinstance(item, Mapping)]


def derive_performance_snapshot(
    record: Mapping[str, object],
    now: datetime | None = None,
) -> dict[str, object]:
    current_time = now or datetime.now(UTC)
    published_at = _parse_datetime(
        record.get("published_at")
        or record.get("upload_date")
        or record.get("timestamp")
    )
    age_days = 1.0
    if published_at is not None:
        age_days = max((current_time - published_at).total_seconds() / 86400, 1.0)

    views = _safe_int(record.get("views"))
    likes = _safe_int(record.get("likes"))
    comments = _safe_int(record.get("comments"))
    subscribers_gained = _safe_int(record.get("subscribers_gained"))
    subscribers_lost = _safe_int(record.get("subscribers_lost"))
    average_view_percentage = _safe_float(record.get("average_view_percentage"))
    estimated_minutes_watched = _safe_float(record.get("estimated_minutes_watched"))

    views_per_day = views / age_days
    like_rate = likes / max(views, 1)
    comment_rate = comments / max(views, 1)
    sub_net = subscribers_gained - subscribers_lost
    watch_minutes_per_view = estimated_minutes_watched / max(views, 1)

    package_score = min(views_per_day, 120.0) * 0.55
    package_score += min(like_rate * 1000.0, 100.0) * 0.30
    package_score += min(comment_rate * 4000.0, 100.0) * 0.15

    hold_score = min(average_view_percentage, 100.0) * 0.75
    hold_score += min(watch_minutes_per_view * 120.0, 100.0) * 0.25

    performance_score = (package_score * 0.45) + (hold_score * 0.55)
    title = str(record.get("title", "")).strip()
    hook = str(record.get("hook", "")).strip()
    cta = str(record.get("cta_question", "")).strip()

    return {
        "views_per_day": round(views_per_day, 2),
        "like_rate": round(like_rate, 4),
        "comment_rate": round(comment_rate, 4),
        "sub_net": sub_net,
        "watch_minutes_per_view": round(watch_minutes_per_view, 4),
        "package_score": round(package_score, 2),
        "hold_score": round(hold_score, 2),
        "performance_score": round(performance_score, 2),
        "title_pattern": classify_title_pattern(title),
        "hook_pattern": classify_question_pattern(hook, "question_hook"),
        "cta_pattern": classify_question_pattern(cta, "comment_prompt"),
    }


def build_evaluation_48h_update(
    metadata_entry: Mapping[str, object],
    performance_record: Mapping[str, object],
    now: datetime | None = None,
) -> dict[str, object] | None:
    current_time = now or datetime.now(UTC)
    raw_evaluation = metadata_entry.get("evaluation_48h")
    evaluation = raw_evaluation if isinstance(raw_evaluation, dict) else {}
    if evaluation.get("captured_at"):
        return None

    published_at = _parse_datetime(
        metadata_entry.get("published_at") or metadata_entry.get("timestamp")
    )
    if published_at is None:
        return None

    due_at = _parse_datetime(evaluation.get("due_at"))
    if due_at is None:
        due_at = published_at + timedelta(hours=48)
    if current_time < due_at:
        return None

    return {
        "due_at": due_at.isoformat(),
        "captured_at": current_time.isoformat(),
        "views": _safe_int(performance_record.get("views")),
        "views_per_day": _safe_float(performance_record.get("views_per_day")),
        "average_view_percentage": _safe_float(
            performance_record.get("average_view_percentage")
        ),
        "likes": _safe_int(performance_record.get("likes")),
        "comments": _safe_int(performance_record.get("comments")),
    }


def build_recommendation_context(
    performance_records: Sequence[Mapping[str, object]],
    limit: int = 3,
) -> dict[str, object]:
    enriched = []
    for record in performance_records:
        if _safe_int(record.get("views")) <= 0:
            continue
        merged = dict(record)
        merged.update(derive_performance_snapshot(record))
        enriched.append(merged)

    themed_records = [
        item
        for item in enriched
        if str(item.get("theme") or item.get("pillar") or "").strip()
    ]
    strategy_records = themed_records or enriched

    package_winners = sorted(
        strategy_records,
        key=lambda item: _safe_float(item.get("package_score")),
        reverse=True,
    )[:limit]
    hold_winners = sorted(
        strategy_records,
        key=lambda item: _safe_float(item.get("hold_score")),
        reverse=True,
    )[:limit]

    theme_stats: dict[str, dict[str, float]] = {}
    for item in enriched:
        theme = str(item.get("theme") or item.get("pillar") or "").strip()
        if not theme:
            continue
        stats = theme_stats.setdefault(
            theme,
            {"video_count": 0.0, "package_total": 0.0, "hold_total": 0.0},
        )
        stats["video_count"] += 1
        stats["package_total"] += _safe_float(item.get("package_score"))
        stats["hold_total"] += _safe_float(item.get("hold_score"))

    for theme, stats in theme_stats.items():
        count = max(stats["video_count"], 1.0)
        stats["avg_package_score"] = round(stats["package_total"] / count, 2)
        stats["avg_hold_score"] = round(stats["hold_total"] / count, 2)

    def aggregate_patterns(field: str, score_field: str) -> list[dict[str, object]]:
        buckets: dict[str, dict[str, float]] = {}
        for item in strategy_records:
            key = str(item.get(field, "")).strip()
            if not key:
                continue
            bucket = buckets.setdefault(key, {"count": 0.0, "score_total": 0.0})
            bucket["count"] += 1
            bucket["score_total"] += _safe_float(item.get(score_field))
        ranked = []
        for key, bucket in buckets.items():
            ranked.append(
                {
                    "pattern": key,
                    "count": int(bucket["count"]),
                    "avg_score": round(
                        bucket["score_total"] / max(bucket["count"], 1.0), 2
                    ),
                }
            )
        return sorted(ranked, key=lambda item: item["avg_score"], reverse=True)[:limit]

    return {
        "package_winners": package_winners,
        "hold_winners": hold_winners,
        "theme_stats": theme_stats,
        "top_title_patterns": aggregate_patterns("title_pattern", "package_score"),
        "top_hook_patterns": aggregate_patterns("hook_pattern", "hold_score"),
        "top_cta_patterns": aggregate_patterns("cta_pattern", "package_score"),
    }


def build_strategy_brief(
    performance_records: Sequence[Mapping[str, object]],
    metadata_history: Sequence[Mapping[str, object]],
    limit: int = 3,
) -> dict[str, object]:
    recommendation_context = build_recommendation_context(
        performance_records,
        limit=limit,
    )

    evaluation_examples: list[dict[str, object]] = []
    evaluation_theme_stats: dict[str, dict[str, float]] = {}
    for entry in metadata_history:
        theme = _infer_theme_from_metadata(entry)
        raw_evaluation = entry.get("evaluation_48h")
        evaluation = raw_evaluation if isinstance(raw_evaluation, Mapping) else None
        if not theme or evaluation is None or not evaluation.get("captured_at"):
            continue

        title = str(entry.get("title", "")).strip()
        views_per_day = _safe_float(evaluation.get("views_per_day"))
        average_view_percentage = _safe_float(evaluation.get("average_view_percentage"))
        example = {
            "theme": theme,
            "title": title,
            "views_per_day": views_per_day,
            "average_view_percentage": average_view_percentage,
        }
        evaluation_examples.append(example)

        stats = evaluation_theme_stats.setdefault(
            theme,
            {
                "count": 0.0,
                "views_per_day_total": 0.0,
                "average_view_percentage_total": 0.0,
            },
        )
        stats["count"] += 1
        stats["views_per_day_total"] += views_per_day
        stats["average_view_percentage_total"] += average_view_percentage

    for theme, stats in evaluation_theme_stats.items():
        count = max(stats["count"], 1.0)
        stats["avg_48h_views_per_day"] = round(stats["views_per_day_total"] / count, 2)
        stats["avg_48h_average_view_percentage"] = round(
            stats["average_view_percentage_total"] / count,
            2,
        )

    fast_start_examples = sorted(
        evaluation_examples,
        key=lambda item: _safe_float(item.get("views_per_day")),
        reverse=True,
    )[:limit]
    high_hold_examples = sorted(
        evaluation_examples,
        key=lambda item: _safe_float(item.get("average_view_percentage")),
        reverse=True,
    )[:limit]

    raw_top_title_patterns = recommendation_context.get("top_title_patterns", [])
    top_title_patterns = (
        raw_top_title_patterns if isinstance(raw_top_title_patterns, list) else []
    )
    title_pattern_mappings = [
        item for item in top_title_patterns if isinstance(item, Mapping)
    ]
    top_pattern_labels = [
        str(item.get("pattern", "")).strip()
        for item in title_pattern_mappings
        if str(item.get("pattern", "")).strip()
    ]
    raw_package_winners = recommendation_context.get("package_winners", [])
    package_winners = (
        raw_package_winners if isinstance(raw_package_winners, list) else []
    )
    raw_hold_winners = recommendation_context.get("hold_winners", [])
    hold_winners = raw_hold_winners if isinstance(raw_hold_winners, list) else []

    package_title = ""
    if package_winners:
        first = package_winners[0]
        if isinstance(first, Mapping):
            package_title = str(first.get("title", "")).strip()

    hold_title = ""
    if hold_winners:
        first = hold_winners[0]
        if isinstance(first, Mapping):
            hold_title = str(first.get("title", "")).strip()

    packaging_summary = "none"
    if top_pattern_labels or package_title:
        pattern_text = ", ".join(top_pattern_labels[:2]) or "specific reveal-led titles"
        packaging_summary = f"Lean on {pattern_text} packaging, anchored by winners like {package_title or 'the best recent package pull'}"

    hold_summary = "none"
    if hold_title or high_hold_examples:
        hold_anchor = hold_title or str(high_hold_examples[0].get("title", "")).strip()
        hold_summary = f"Stories holding best sustain emotional tension and a clean reveal, like {hold_anchor or 'the strongest recent hold example'}"

    return {
        "evaluation_theme_stats": evaluation_theme_stats,
        "fast_start_examples": fast_start_examples,
        "high_hold_examples": high_hold_examples,
        "packaging_summary": packaging_summary,
        "hold_summary": hold_summary,
    }


def _as_string_sequence(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    raw_items = cast(list[object], value)
    return [str(item).strip() for item in raw_items if str(item).strip()]


def _normalize_benchmark_query(query: str) -> str:
    return " ".join(query.strip().lower().split())


def _is_topic_benchmark_stale(
    snapshot: Mapping[str, object],
    max_age_hours: int = BENCHMARK_CACHE_MAX_AGE_HOURS,
) -> bool:
    captured_at = _parse_datetime(snapshot.get("captured_at"))
    if captured_at is None:
        return True
    age = datetime.now(UTC) - captured_at
    return age > timedelta(hours=max_age_hours)


def _select_report_benchmark_themes(
    theme_stats: Mapping[str, object],
    limit: int = 2,
) -> list[str]:
    typed_theme_stats = {
        theme: value
        for theme, value in theme_stats.items()
        if isinstance(theme, str)
        and theme in THEME_BENCHMARK_QUERIES
        and isinstance(value, Mapping)
    }
    if not typed_theme_stats:
        return list(THEME_BENCHMARK_QUERIES)[:limit]

    ranked = sorted(
        typed_theme_stats.items(),
        key=lambda item: (
            _safe_float(item[1].get("avg_package_score"))
            + _safe_float(item[1].get("avg_hold_score"))
        ),
        reverse=True,
    )
    return [theme for theme, _ in ranked[:limit]]


def _build_topic_benchmark_brief(snapshot: Mapping[str, object]) -> dict[str, object]:
    sample_size = _safe_int(snapshot.get("sample_size"))
    if sample_size <= 0:
        return {}

    summary = snapshot.get("summary", {})
    summary_mapping = summary if isinstance(summary, Mapping) else {}
    top_title_patterns = _as_mapping_sequence(
        summary_mapping.get("top_title_patterns", [])
    )
    packaging_takeaway = str(summary_mapping.get("packaging_takeaway", "")).strip()
    opportunity_gap = str(summary_mapping.get("opportunity_gap", "")).strip()

    return {
        "query": str(snapshot.get("query", "")).strip(),
        "captured_at": str(snapshot.get("captured_at", "")).strip(),
        "sample_size": sample_size,
        "top_titles": _as_string_sequence(summary_mapping.get("top_titles", []))[:3],
        "top_channels": _as_string_sequence(summary_mapping.get("top_channels", []))[
            :3
        ],
        "top_title_patterns": top_title_patterns[:3],
        "packaging_takeaway": packaging_takeaway
        or "Search winners are still too sparse to summarize.",
        "opportunity_gap": opportunity_gap or "none",
    }


def load_theme_benchmark_context(
    themes: Sequence[str],
    refresh: bool = False,
    refresh_if_stale: bool = False,
    max_age_hours: int = BENCHMARK_CACHE_MAX_AGE_HOURS,
) -> dict[str, dict[str, object]]:
    selected_themes = [
        theme
        for theme in themes
        if isinstance(theme, str) and theme in THEME_BENCHMARK_QUERIES
    ]
    if not selected_themes:
        return {}

    client = YouTubeAnalyticsAPI()
    can_refresh = client.is_configured()
    benchmark_context: dict[str, dict[str, object]] = {}
    build_topic_benchmark = getattr(client, "build_topic_benchmark", None)

    for theme in selected_themes:
        query = THEME_BENCHMARK_QUERIES[theme]
        cached_snapshot = load_topic_benchmark(query)
        should_refresh = False
        if refresh:
            should_refresh = True
        elif refresh_if_stale and (
            not cached_snapshot
            or _is_topic_benchmark_stale(cached_snapshot, max_age_hours=max_age_hours)
        ):
            should_refresh = True

        snapshot: dict[str, object] = cast(
            dict[str, object],
            dict(cached_snapshot) if isinstance(cached_snapshot, dict) else {},
        )
        if should_refresh and can_refresh and callable(build_topic_benchmark):
            fresh_result = build_topic_benchmark(query=query)
            fresh_snapshot: dict[str, object] = cast(
                dict[str, object],
                dict(fresh_result) if isinstance(fresh_result, dict) else {},
            )
            if fresh_snapshot:
                upsert_topic_benchmark(fresh_snapshot)
                snapshot = fresh_snapshot

        if not snapshot and not refresh and load_topic_benchmarks():
            fallback_snapshot = load_topic_benchmark(query)
            snapshot = cast(
                dict[str, object],
                dict(fallback_snapshot) if isinstance(fallback_snapshot, dict) else {},
            )

        brief = _build_topic_benchmark_brief(snapshot)
        if brief:
            benchmark_context[theme] = brief

    return benchmark_context


def build_strategy_report(
    performance_records: Sequence[Mapping[str, object]],
    metadata_history: Sequence[Mapping[str, object]],
    lookback_days: int,
    limit: int = 3,
    topic_benchmarks: Mapping[str, Mapping[str, object]] | None = None,
) -> dict[str, object]:
    recommendation_context = build_recommendation_context(
        performance_records, limit=limit
    )
    strategy_brief = build_strategy_brief(
        performance_records,
        metadata_history,
        limit=limit,
    )

    package_winners = _as_mapping_sequence(
        recommendation_context.get("package_winners", [])
    )
    hold_winners = _as_mapping_sequence(recommendation_context.get("hold_winners", []))
    top_title_patterns = _as_mapping_sequence(
        recommendation_context.get("top_title_patterns", [])
    )
    top_hook_patterns = _as_mapping_sequence(
        recommendation_context.get("top_hook_patterns", [])
    )
    top_cta_patterns = _as_mapping_sequence(
        recommendation_context.get("top_cta_patterns", [])
    )
    theme_stats = recommendation_context.get("theme_stats", {})
    theme_stats_dict = theme_stats if isinstance(theme_stats, dict) else {}
    topic_benchmarks_dict = {
        str(theme): dict(value)
        for theme, value in (topic_benchmarks or {}).items()
        if isinstance(theme, str) and isinstance(value, Mapping)
    }
    recommendations = _build_heuristic_recommendations(
        theme_stats_dict,
        package_winners,
        hold_winners,
        strategy_brief,
    )
    recommendations.extend(_build_benchmark_recommendations(topic_benchmarks_dict))

    report: dict[str, object] = {
        "generated_at": datetime.now(UTC).isoformat(),
        "lookback_days": lookback_days,
        "record_count": len(performance_records),
        "theme_stats": theme_stats_dict,
        "package_winners": package_winners,
        "hold_winners": hold_winners,
        "top_title_patterns": top_title_patterns,
        "top_hook_patterns": top_hook_patterns,
        "top_cta_patterns": top_cta_patterns,
        "strategy_brief": strategy_brief,
        "topic_benchmarks": topic_benchmarks_dict,
        "recommendations": _dedupe_strings(recommendations, limit=7),
    }
    report["llm_summary"] = _generate_llm_strategy_summary(report)
    return report


def save_strategy_report(report: Mapping[str, object]) -> dict[str, str]:
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    reports_dir = get_analysis_reports_path()
    os.makedirs(reports_dir, exist_ok=True)

    json_path = os.path.join(reports_dir, f"strategy-report-{timestamp}.json")
    markdown_path = os.path.join(reports_dir, f"strategy-report-{timestamp}.md")

    with open(json_path, "w", encoding="utf-8") as file:
        json.dump(dict(report), file, indent=2)

    with open(markdown_path, "w", encoding="utf-8") as file:
        file.write(render_strategy_report_markdown(report))

    return {
        "json_path": json_path,
        "markdown_path": markdown_path,
    }


def render_strategy_report_markdown(report: Mapping[str, object]) -> str:
    strategy_brief = report.get("strategy_brief", {})
    brief = strategy_brief if isinstance(strategy_brief, Mapping) else {}
    package_winners = _as_mapping_sequence(report.get("package_winners", []))
    hold_winners = _as_mapping_sequence(report.get("hold_winners", []))
    top_title_patterns = _as_mapping_sequence(report.get("top_title_patterns", []))
    raw_recommendations = report.get("recommendations", [])
    recommendation_values = (
        raw_recommendations if isinstance(raw_recommendations, list) else []
    )
    recommendations = [
        str(item).strip() for item in recommendation_values if str(item).strip()
    ]
    llm_summary = str(report.get("llm_summary", "")).strip()
    raw_topic_benchmarks = report.get("topic_benchmarks", {})
    topic_benchmarks = (
        raw_topic_benchmarks if isinstance(raw_topic_benchmarks, Mapping) else {}
    )

    lines = [
        "# MoneyPrinter Strategy Report",
        "",
        f"- Generated: {report.get('generated_at', '')}",
        f"- Lookback window: {report.get('lookback_days', 0)} days",
        f"- Records synced this run: {report.get('synced_count', 0)}",
        f"- Analytics records loaded: {report.get('record_count', 0)}",
        "",
        "## Strategy Brief",
        f"- Packaging lesson: {brief.get('packaging_summary', 'none')}",
        f"- Hold lesson: {brief.get('hold_summary', 'none')}",
        "",
        "## Top Package Winners",
    ]
    lines.extend(_format_markdown_winners(package_winners, "package_score"))
    lines.extend(["", "## Top Hold Winners"])
    lines.extend(_format_markdown_winners(hold_winners, "hold_score"))
    lines.extend(["", "## Title Patterns"])
    lines.extend(_format_markdown_patterns(top_title_patterns))
    if topic_benchmarks:
        lines.extend(["", "## Search Benchmarks"])
        lines.extend(_format_markdown_topic_benchmarks(topic_benchmarks))
    lines.extend(["", "## Recommendations"])
    lines.extend([f"- {item}" for item in recommendations] or ["- none"])
    if llm_summary:
        lines.extend(["", "## AI Summary", llm_summary])
    return "\n".join(lines) + "\n"


def run_channel_analysis(
    lookback_days: int = 120,
    limit: int = 3,
    sync: bool = True,
) -> dict[str, object]:
    client = YouTubeAnalyticsAPI()
    synced = client.sync_recent_performance(lookback_days=lookback_days) if sync else []
    performance_records = load_story_performance(limit=None)
    metadata_history = load_video_metadata_history(limit=400)
    recommendation_context = build_recommendation_context(
        performance_records, limit=limit
    )
    raw_theme_stats = recommendation_context.get("theme_stats", {})
    selected_themes = _select_report_benchmark_themes(
        raw_theme_stats if isinstance(raw_theme_stats, Mapping) else {},
        limit=min(limit, 2),
    )
    topic_benchmarks = load_theme_benchmark_context(selected_themes, refresh=sync)
    report = build_strategy_report(
        performance_records=performance_records,
        metadata_history=metadata_history,
        lookback_days=lookback_days,
        limit=limit,
        topic_benchmarks=topic_benchmarks,
    )
    report["synced_count"] = len(synced)
    saved_paths = save_strategy_report(report)
    return {
        "synced_count": len(synced),
        "report": report,
        **saved_paths,
    }


def _build_heuristic_recommendations(
    theme_stats: Mapping[str, object],
    package_winners: Sequence[Mapping[str, object]],
    hold_winners: Sequence[Mapping[str, object]],
    strategy_brief: Mapping[str, object],
) -> list[str]:
    recommendations: list[str] = []

    typed_theme_stats = {
        theme: value
        for theme, value in theme_stats.items()
        if isinstance(theme, str) and isinstance(value, Mapping)
    }
    if typed_theme_stats:
        strongest_package = max(
            typed_theme_stats.items(),
            key=lambda item: _safe_float(item[1].get("avg_package_score")),
        )
        strongest_hold = max(
            typed_theme_stats.items(),
            key=lambda item: _safe_float(item[1].get("avg_hold_score")),
        )
        recommendations.append(
            f"Do more {strongest_package[0]} packaging because it is pulling the best click momentum right now."
        )
        if strongest_hold[0] != strongest_package[0]:
            recommendations.append(
                f"Borrow story pacing from {strongest_hold[0]} because it is holding attention better than the rest."
            )

    if package_winners:
        title = str(package_winners[0].get("title", "")).strip()
        if title:
            recommendations.append(
                f"Use titles closer to '{title}' in specificity and reveal structure; do not copy it verbatim."
            )
    if hold_winners:
        title = str(hold_winners[0].get("title", "")).strip()
        if title:
            recommendations.append(
                f"Shape scripts more like '{title}' in emotional escalation and payoff because it is sustaining stronger hold."
            )

    packaging_summary = str(strategy_brief.get("packaging_summary", "")).strip()
    hold_summary = str(strategy_brief.get("hold_summary", "")).strip()
    if packaging_summary and packaging_summary != "none":
        recommendations.append(packaging_summary)
    if hold_summary and hold_summary != "none":
        recommendations.append(hold_summary)

    return _dedupe_strings(recommendations, limit=5)


def _build_benchmark_recommendations(
    topic_benchmarks: Mapping[str, Mapping[str, object]],
) -> list[str]:
    recommendations: list[str] = []
    for theme, brief in topic_benchmarks.items():
        packaging_takeaway = str(brief.get("packaging_takeaway", "")).strip()
        opportunity_gap = str(brief.get("opportunity_gap", "")).strip()
        query = str(brief.get("query", "")).strip() or theme
        if packaging_takeaway:
            recommendations.append(
                f"Benchmark {theme} against current search winners for '{query}': {packaging_takeaway}"
            )
        if opportunity_gap and opportunity_gap != "none":
            recommendations.append(opportunity_gap)
    return _dedupe_strings(recommendations, limit=4)


def _dedupe_strings(values: Sequence[str], limit: int) -> list[str]:
    deduped: list[str] = []
    seen: set[str] = set()
    for item in values:
        normalized = item.strip()
        if normalized and normalized not in seen:
            deduped.append(normalized)
            seen.add(normalized)
    return deduped[:limit]


def _generate_llm_strategy_summary(report: Mapping[str, object]) -> str:
    package_winners = _as_mapping_sequence(report.get("package_winners", []))
    hold_winners = _as_mapping_sequence(report.get("hold_winners", []))
    top_title_patterns = _as_mapping_sequence(report.get("top_title_patterns", []))
    theme_stats = report.get("theme_stats", {})
    topic_benchmarks = report.get("topic_benchmarks", {})

    prompt = """
You are writing a short strategy note for an autonomous YouTube Shorts storytelling system.
Summarize what the channel should do more of next based on package winners, hold winners, theme stats, title patterns, and current search benchmarks.
Return 3-5 concise bullet points. No intro, no markdown heading.

Package winners:
{package_winners}

Hold winners:
{hold_winners}

Theme stats:
{theme_stats}

Top title patterns:
{top_title_patterns}

Topic benchmarks:
{topic_benchmarks}
""".strip().format(
        package_winners=[
            str(item.get("title", "")).strip() for item in package_winners
        ],
        hold_winners=[str(item.get("title", "")).strip() for item in hold_winners],
        theme_stats=theme_stats,
        top_title_patterns=[
            str(item.get("pattern", "")).strip() for item in top_title_patterns
        ],
        topic_benchmarks=topic_benchmarks,
    )

    try:
        completion = generate_text(prompt)
    except Exception:
        return _fallback_strategy_summary(report)
    return _sanitize_llm_strategy_summary(completion, report)


def _sanitize_llm_strategy_summary(
    completion: str,
    report: Mapping[str, object],
) -> str:
    bullet_lines: list[str] = []
    for raw_line in completion.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if not re.match(r"^(?:[-*•]\s+|\d+[.)]\s+)", line):
            continue
        cleaned = re.sub(r"^(?:[-*•]\s+|\d+[.)]\s+)", "", line).strip()
        if cleaned:
            bullet_lines.append(f"- {cleaned}")

    deduped: list[str] = []
    seen: set[str] = set()
    for line in bullet_lines:
        if line not in seen:
            deduped.append(line)
            seen.add(line)

    if deduped:
        return "\n".join(deduped[:5])
    return _fallback_strategy_summary(report)


def _fallback_strategy_summary(report: Mapping[str, object]) -> str:
    raw_recommendations = report.get("recommendations", [])
    recommendation_values = (
        raw_recommendations if isinstance(raw_recommendations, list) else []
    )
    recommendations = [
        str(item).strip() for item in recommendation_values if str(item).strip()
    ]
    if not recommendations:
        return ""
    return "\n".join(f"- {item}" for item in recommendations[:5])


def _format_markdown_winners(
    winners: Sequence[Mapping[str, object]],
    score_field: str,
) -> list[str]:
    lines: list[str] = []
    for winner in winners:
        title = str(winner.get("title", "")).strip() or "untitled"
        theme = str(winner.get("theme") or winner.get("pillar") or "unknown").strip()
        score = _safe_float(winner.get(score_field))
        lines.append(f"- {title} ({theme}, {score_field}={score:.2f})")
    return lines or ["- none"]


def _format_markdown_patterns(patterns: Sequence[Mapping[str, object]]) -> list[str]:
    lines: list[str] = []
    for pattern in patterns:
        label = str(pattern.get("pattern", "")).strip() or "unknown"
        count = _safe_int(pattern.get("count"))
        avg_score = _safe_float(pattern.get("avg_score"))
        lines.append(f"- {label} (count={count}, avg_score={avg_score:.2f})")
    return lines or ["- none"]


def _format_markdown_topic_benchmarks(
    topic_benchmarks: Mapping[str, object],
) -> list[str]:
    lines: list[str] = []
    for theme, raw_brief in topic_benchmarks.items():
        if not isinstance(raw_brief, Mapping):
            continue
        query = str(raw_brief.get("query", "")).strip() or theme
        captured_at = str(raw_brief.get("captured_at", "")).strip() or "unknown"
        sample_size = _safe_int(raw_brief.get("sample_size"))
        packaging_takeaway = str(raw_brief.get("packaging_takeaway", "none")).strip()
        opportunity_gap = str(raw_brief.get("opportunity_gap", "none")).strip()
        top_titles = _as_string_sequence(raw_brief.get("top_titles", []))
        lines.extend(
            [
                f"### {theme} — {query}",
                f"- Snapshot: {captured_at} ({sample_size} search winners)",
                f"- Packaging takeaway: {packaging_takeaway or 'none'}",
                f"- Opportunity gap: {opportunity_gap or 'none'}",
                f"- Top search winners: {' | '.join(top_titles[:3]) if top_titles else 'none'}",
            ]
        )
    return lines or ["- none"]


def extract_video_id(value: str) -> str | None:
    patterns = [
        r"(?:v=|/shorts/|youtu\.be/)([A-Za-z0-9_-]{6,})",
        r"/watch\?v=([A-Za-z0-9_-]{6,})",
    ]
    for pattern in patterns:
        match = re.search(pattern, value)
        if match:
            return match.group(1)
    if re.fullmatch(r"[A-Za-z0-9_-]{6,}", value):
        return value
    return None


class YouTubeAnalyticsAPI:
    def __init__(
        self,
        client_secrets_path: str | None = None,
        token_path: str | None = None,
        allow_interactive_auth: bool | None = None,
    ) -> None:
        default_client_secrets = os.path.join(
            os.getcwd(), ".secrets", "youtube-oauth-client.json"
        )
        self.client_secrets_path = (
            client_secrets_path
            or os.environ.get("YOUTUBE_CLIENT_SECRETS")
            or default_client_secrets
        )
        self.token_path = token_path or os.environ.get(
            "YOUTUBE_ANALYTICS_TOKEN",
            os.path.join(os.getcwd(), ".mp", "youtube_analytics_token.json"),
        )
        interactive_env = os.environ.get(
            "YOUTUBE_ANALYTICS_ALLOW_INTERACTIVE_AUTH", ""
        ).lower()
        self.allow_interactive_auth = (
            allow_interactive_auth
            if allow_interactive_auth is not None
            else interactive_env in {"1", "true", "yes"}
        )

    def is_configured(self) -> bool:
        return bool(
            self.client_secrets_path and os.path.exists(self.client_secrets_path)
        )

    def sync_recent_performance(
        self,
        lookback_days: int = 30,
        video_ids: Sequence[str] | None = None,
    ) -> List[VideoMetrics]:
        if not self.is_configured():
            return []

        analytics_service, youtube_service = self._build_services()
        target_ids = self._collect_target_video_ids(
            explicit_video_ids=video_ids,
            lookback_days=lookback_days,
            youtube_service=youtube_service,
        )
        if not target_ids:
            return []

        start_date = (date.today() - timedelta(days=lookback_days)).isoformat()
        end_date = date.today().isoformat()

        metadata_index = self._load_metadata_index()
        title_index = self._load_title_metadata_index(metadata_index)
        synced_metrics: List[VideoMetrics] = []
        derived_records: List[dict] = []
        current_time = datetime.now(UTC)
        for chunk in self._chunked(target_ids, 20):
            analytics_rows = self._query_video_metrics(
                analytics_service=analytics_service,
                start_date=start_date,
                end_date=end_date,
                video_ids=chunk,
            )
            titles = self._fetch_video_details(youtube_service, chunk)
            for row in analytics_rows:
                video_id = str(row.get("video", "")).strip()
                if not video_id:
                    continue
                title = titles.get(video_id, {}).get("title", "")
                metadata = self._resolve_metadata_entry(
                    video_id=video_id,
                    title=title,
                    metadata_index=metadata_index,
                    title_index=title_index,
                )
                published_at = titles.get(video_id, {}).get("publishedAt", "")
                theme_metadata = dict(metadata)
                if title and not str(theme_metadata.get("title", "")).strip():
                    theme_metadata["title"] = title
                resolved_theme = _infer_theme_from_metadata(theme_metadata)
                metrics = VideoMetrics(
                    video_id=video_id,
                    title=title or metadata.get("title", ""),
                    upload_date=published_at
                    or metadata.get("published_at", metadata.get("timestamp", "")),
                    views=_safe_int(row.get("views", 0)),
                    likes=_safe_int(row.get("likes", 0)),
                    comments=_safe_int(row.get("comments", 0)),
                    average_view_duration=_safe_float(
                        row.get("averageViewDuration", 0)
                    ),
                    average_view_percentage=_safe_float(
                        row.get("averageViewPercentage", 0)
                    ),
                    estimated_minutes_watched=_safe_float(
                        row.get("estimatedMinutesWatched", 0)
                    ),
                    subscribers_gained=_safe_int(row.get("subscribersGained", 0)),
                    subscribers_lost=_safe_int(row.get("subscribersLost", 0)),
                    url=str(metadata.get("uploaded_video_url", "")).strip(),
                    theme=resolved_theme,
                    subject=str(metadata.get("subject", "")).strip(),
                )
                synced_metrics.append(metrics)

                derived_record = metrics.to_dict()
                derived_record.update(
                    {
                        "hook": metadata.get("hook", ""),
                        "hook_category": metadata.get("hook_category", ""),
                        "cta_question": metadata.get("cta_question", ""),
                        "pillar": metadata.get("pillar") or resolved_theme,
                        "hashtags": metadata.get("hashtags", []),
                        "published_at": metadata.get(
                            "published_at", metrics.upload_date
                        ),
                        "timestamp": metadata.get("timestamp", metrics.upload_date),
                        "theme": resolved_theme,
                    }
                )
                derived_record.update(
                    derive_performance_snapshot(derived_record, now=current_time)
                )
                derived_records.append(derived_record)

                evaluation_update = build_evaluation_48h_update(
                    metadata,
                    derived_record,
                    now=current_time,
                )
                if evaluation_update is not None:
                    updated_metadata = dict(metadata)
                    updated_metadata["evaluation_48h"] = evaluation_update
                    if not updated_metadata.get("published_at"):
                        updated_metadata["published_at"] = metrics.upload_date
                    if updated_metadata.get("run_id"):
                        upsert_video_metadata(updated_metadata)

        merge_story_performance_records(derived_records)
        return synced_metrics

    def build_topic_benchmark(
        self,
        query: str,
        max_results: int = 6,
        lookback_days: int = 90,
    ) -> dict[str, object]:
        normalized_query = _normalize_benchmark_query(query)
        if not normalized_query or not self.is_configured():
            return {}

        _, youtube_service = self._build_services()
        video_ids = self._search_topic_video_ids(
            youtube_service,
            normalized_query,
            max_results=max_results,
            lookback_days=lookback_days,
        )
        if not video_ids:
            return {}

        videos = self._fetch_benchmark_video_details(youtube_service, video_ids)
        if not videos:
            return {}

        return self._summarize_topic_benchmark(normalized_query, videos)

    def _search_topic_video_ids(
        self,
        youtube_service,
        query: str,
        max_results: int,
        lookback_days: int,
    ) -> list[str]:
        published_after = (
            (datetime.now(UTC) - timedelta(days=lookback_days))
            .isoformat()
            .replace("+00:00", "Z")
        )
        response = (
            youtube_service.search()
            .list(
                part="snippet",
                q=query,
                type="video",
                order="viewCount",
                maxResults=max_results,
                publishedAfter=published_after,
                videoDuration="short",
            )
            .execute()
        )
        collected: list[str] = []
        for item in response.get("items", []):
            video_id = str(item.get("id", {}).get("videoId", "")).strip()
            if video_id and video_id not in collected:
                collected.append(video_id)
        return collected

    def _fetch_benchmark_video_details(
        self,
        youtube_service,
        video_ids: Sequence[str],
    ) -> list[dict[str, object]]:
        response = (
            youtube_service.videos()
            .list(
                part="snippet,statistics",
                id=",".join(video_ids),
                maxResults=len(video_ids),
            )
            .execute()
        )

        current_time = datetime.now(UTC)
        videos: list[dict[str, object]] = []
        for item in response.get("items", []):
            snippet = item.get("snippet", {})
            statistics = item.get("statistics", {})
            title = str(snippet.get("title", "")).strip()
            published_at = str(snippet.get("publishedAt", "")).strip()
            published_time = _parse_datetime(published_at)
            age_days = 1.0
            if published_time is not None:
                age_days = max(
                    (current_time - published_time).total_seconds() / 86400,
                    1.0,
                )

            view_count = _safe_int(statistics.get("viewCount"))
            like_count = _safe_int(statistics.get("likeCount"))
            comment_count = _safe_int(statistics.get("commentCount"))
            engagement_rate = (like_count + comment_count) / max(view_count, 1)
            videos.append(
                {
                    "video_id": str(item.get("id", "")).strip(),
                    "title": title,
                    "channel_id": str(snippet.get("channelId", "")).strip(),
                    "channel_title": str(snippet.get("channelTitle", "")).strip(),
                    "published_at": published_at,
                    "description": str(snippet.get("description", "")).strip(),
                    "tags": [
                        str(tag).strip()
                        for tag in snippet.get("tags", [])
                        if str(tag).strip()
                    ],
                    "view_count": view_count,
                    "like_count": like_count,
                    "comment_count": comment_count,
                    "views_per_day": round(view_count / age_days, 2),
                    "engagement_rate": round(engagement_rate, 4),
                    "title_pattern": classify_title_pattern(title),
                    "url": f"https://www.youtube.com/watch?v={str(item.get('id', '')).strip()}",
                }
            )
        return videos

    def _summarize_topic_benchmark(
        self,
        query: str,
        videos: Sequence[Mapping[str, object]],
    ) -> dict[str, object]:
        sample_size = len(videos)
        if sample_size == 0:
            return {}

        avg_views = (
            sum(_safe_int(item.get("view_count")) for item in videos) / sample_size
        )
        avg_views_per_day = (
            sum(_safe_float(item.get("views_per_day")) for item in videos) / sample_size
        )
        avg_engagement_rate = (
            sum(_safe_float(item.get("engagement_rate")) for item in videos)
            / sample_size
        )

        pattern_buckets: dict[str, dict[str, float]] = {}
        for item in videos:
            pattern = (
                str(item.get("title_pattern", "general_reveal")).strip()
                or "general_reveal"
            )
            bucket = pattern_buckets.setdefault(
                pattern,
                {"count": 0.0, "views_per_day_total": 0.0},
            )
            bucket["count"] += 1
            bucket["views_per_day_total"] += _safe_float(item.get("views_per_day"))

        ranked_patterns = sorted(
            [
                {
                    "pattern": pattern,
                    "count": int(values["count"]),
                    "avg_score": round(
                        values["views_per_day_total"] / max(values["count"], 1.0),
                        2,
                    ),
                }
                for pattern, values in pattern_buckets.items()
            ],
            key=lambda item: _safe_float(item.get("avg_score")),
            reverse=True,
        )
        dominant_pattern = (
            str(ranked_patterns[0].get("pattern", "general_reveal"))
            if ranked_patterns
            else "general_reveal"
        )
        top_titles = [
            str(item.get("title", "")).strip()
            for item in videos[:3]
            if str(item.get("title", "")).strip()
        ]
        top_channels = _dedupe_strings(
            [str(item.get("channel_title", "")).strip() for item in videos],
            limit=3,
        )
        packaging_takeaway = f"Search winners for '{query}' are leaning on {dominant_pattern} packaging with about {avg_views_per_day:.1f} views/day on average."
        opportunity_gap = f"Keep the {dominant_pattern} reveal structure, but differentiate with a fresher concrete detail than search winners like {top_titles[0] if top_titles else 'the top current result'}."

        return {
            "query": query,
            "captured_at": datetime.now(UTC).isoformat(),
            "sample_size": sample_size,
            "videos": [dict(item) for item in videos],
            "summary": {
                "avg_views": round(avg_views, 2),
                "avg_views_per_day": round(avg_views_per_day, 2),
                "avg_engagement_rate": round(avg_engagement_rate, 4),
                "top_titles": top_titles,
                "top_channels": top_channels,
                "top_title_patterns": ranked_patterns[:3],
                "packaging_takeaway": packaging_takeaway,
                "opportunity_gap": opportunity_gap,
            },
        }

    def _build_services(self):
        try:
            Request = importlib.import_module("google.auth.transport.requests").Request
            Credentials = importlib.import_module(
                "google.oauth2.credentials"
            ).Credentials
            InstalledAppFlow = importlib.import_module(
                "google_auth_oauthlib.flow"
            ).InstalledAppFlow
            build = importlib.import_module("googleapiclient.discovery").build
        except ImportError as exc:
            raise RuntimeError(
                "Install google-api-python-client, google-auth, google-auth-oauthlib, and google-auth-httplib2 to use YouTube analytics sync."
            ) from exc

        scopes = [
            "https://www.googleapis.com/auth/youtube.readonly",
            "https://www.googleapis.com/auth/yt-analytics.readonly",
        ]

        credentials = None
        if os.path.exists(self.token_path):
            credentials = Credentials.from_authorized_user_file(self.token_path, scopes)

        if not credentials or not credentials.valid:
            if credentials and credentials.expired and credentials.refresh_token:
                credentials.refresh(Request())
            else:
                if not self.client_secrets_path:
                    raise RuntimeError(
                        "YouTube Analytics client secrets path is not configured."
                    )
                if not self.allow_interactive_auth:
                    raise RuntimeError(
                        "YouTube analytics token missing or invalid. Set YOUTUBE_ANALYTICS_ALLOW_INTERACTIVE_AUTH=1 to authorize manually, then rerun."
                    )
                flow = InstalledAppFlow.from_client_secrets_file(
                    self.client_secrets_path,
                    scopes,
                )
                credentials = flow.run_local_server(port=0)

            os.makedirs(os.path.dirname(self.token_path), exist_ok=True)
            with open(self.token_path, "w", encoding="utf-8") as file:
                file.write(credentials.to_json())

        analytics_service = build(
            "youtubeAnalytics",
            "v2",
            credentials=credentials,
            cache_discovery=False,
        )
        youtube_service = build(
            "youtube",
            "v3",
            credentials=credentials,
            cache_discovery=False,
        )
        return analytics_service, youtube_service

    def _query_video_metrics(
        self,
        analytics_service,
        start_date: str,
        end_date: str,
        video_ids: Sequence[str],
    ) -> List[dict]:
        response = (
            analytics_service.reports()
            .query(
                ids="channel==MINE",
                startDate=start_date,
                endDate=end_date,
                dimensions="video",
                metrics=(
                    "views,likes,comments,averageViewDuration,averageViewPercentage,"
                    "estimatedMinutesWatched,subscribersGained,subscribersLost"
                ),
                filters=f"video=={','.join(video_ids)}",
                maxResults=len(video_ids),
            )
            .execute()
        )

        headers = [header["name"] for header in response.get("columnHeaders", [])]
        rows = response.get("rows", [])
        return [dict(zip(headers, row)) for row in rows]

    def _fetch_video_details(
        self, youtube_service, video_ids: Sequence[str]
    ) -> dict[str, dict]:
        response = (
            youtube_service.videos()
            .list(part="snippet", id=",".join(video_ids), maxResults=len(video_ids))
            .execute()
        )
        results: dict[str, dict] = {}
        for item in response.get("items", []):
            snippet = item.get("snippet", {})
            results[item.get("id", "")] = {
                "title": str(snippet.get("title", "")).strip(),
                "publishedAt": str(snippet.get("publishedAt", "")).strip(),
            }
        return results

    def _collect_target_video_ids(
        self,
        explicit_video_ids: Sequence[str] | None,
        lookback_days: int,
        youtube_service=None,
    ) -> List[str]:
        if explicit_video_ids:
            return [video_id for video_id in explicit_video_ids if video_id]

        cutoff = datetime.now(UTC) - timedelta(days=lookback_days)
        collected: List[str] = []
        for entry in load_video_metadata_history(limit=100):
            uploaded_url = str(entry.get("uploaded_video_url", "")).strip()
            video_id = extract_video_id(uploaded_url)
            timestamp = str(
                entry.get("published_at") or entry.get("timestamp") or ""
            ).strip()
            if not video_id or not timestamp:
                continue
            parsed_timestamp = _parse_datetime(timestamp)
            if parsed_timestamp is None:
                continue
            if parsed_timestamp >= cutoff and video_id not in collected:
                collected.append(video_id)

        if youtube_service is not None:
            for video_id in self._fetch_recent_channel_video_ids(
                youtube_service, cutoff
            ):
                if video_id not in collected:
                    collected.append(video_id)
        return collected

    def _load_metadata_index(self) -> dict[str, dict]:
        index: dict[str, dict] = {}
        for entry in load_video_metadata_history(limit=200):
            uploaded_url = str(entry.get("uploaded_video_url", "")).strip()
            video_id = extract_video_id(uploaded_url)
            if video_id and video_id not in index:
                index[video_id] = entry
        return index

    def _load_title_metadata_index(
        self,
        metadata_index: Mapping[str, dict],
    ) -> dict[str, dict]:
        title_index: dict[str, dict] = {}
        for entry in load_video_metadata_history(limit=400):
            normalized_title = _normalize_title_for_match(entry.get("title", ""))
            if not normalized_title:
                continue
            existing = title_index.get(normalized_title)
            if existing is None:
                title_index[normalized_title] = entry
                continue
            if (
                str(entry.get("upload_status", "")).strip() == "success"
                and str(existing.get("upload_status", "")).strip() != "success"
            ):
                title_index[normalized_title] = entry

        for entry in metadata_index.values():
            normalized_title = _normalize_title_for_match(entry.get("title", ""))
            if normalized_title:
                title_index[normalized_title] = entry
        return title_index

    def _resolve_metadata_entry(
        self,
        video_id: str,
        title: str,
        metadata_index: Mapping[str, dict],
        title_index: Mapping[str, dict],
    ) -> dict:
        direct_match = metadata_index.get(video_id)
        if direct_match is not None:
            return direct_match

        normalized_title = _normalize_title_for_match(title)
        if normalized_title:
            title_match = title_index.get(normalized_title)
            if title_match is not None:
                return title_match
        return {}

    def _fetch_recent_channel_video_ids(
        self,
        youtube_service,
        cutoff: datetime,
    ) -> List[str]:
        channels_response = (
            youtube_service.channels()
            .list(part="contentDetails", mine=True, maxResults=1)
            .execute()
        )
        items = channels_response.get("items", [])
        if not items:
            return []

        uploads_playlist = (
            items[0]
            .get("contentDetails", {})
            .get("relatedPlaylists", {})
            .get("uploads", "")
        )
        if not uploads_playlist:
            return []

        collected: List[str] = []
        page_token = None
        while True:
            response = (
                youtube_service.playlistItems()
                .list(
                    part="contentDetails",
                    playlistId=uploads_playlist,
                    maxResults=50,
                    pageToken=page_token,
                )
                .execute()
            )
            should_stop = False
            for item in response.get("items", []):
                details = item.get("contentDetails", {})
                video_id = str(details.get("videoId", "")).strip()
                published_at = _parse_datetime(details.get("videoPublishedAt", ""))
                if published_at is not None and published_at < cutoff:
                    should_stop = True
                    continue
                if video_id and video_id not in collected:
                    collected.append(video_id)

            if should_stop or not response.get("nextPageToken"):
                break
            page_token = response.get("nextPageToken")

        return collected

    def _chunked(self, values: Sequence[str], size: int) -> Iterable[Sequence[str]]:
        for start in range(0, len(values), size):
            yield values[start : start + size]


def fetch_latest_metrics(
    client_secrets_path: str | None = None,
    lookback_days: int = 30,
) -> List[dict]:
    client = YouTubeAnalyticsAPI(client_secrets_path=client_secrets_path)
    return [
        metrics.to_dict()
        for metrics in client.sync_recent_performance(lookback_days=lookback_days)
    ]
