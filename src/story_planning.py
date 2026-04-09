from __future__ import annotations

import random
import re

from dataclasses import asdict, dataclass
from typing import Dict, Iterable, List, Mapping, Sequence, cast

try:
    from .analytics import build_recommendation_context, build_strategy_brief
    from .cache import load_story_performance, load_video_metadata_history
    from .llm_provider import generate_text
    from .quality_gates import ScriptValidator, ValidationResult
except ImportError:
    from analytics import build_recommendation_context, build_strategy_brief
    from cache import load_story_performance, load_video_metadata_history
    from llm_provider import generate_text
    from quality_gates import ScriptValidator, ValidationResult


def _normalize_tokens(value: str) -> set[str]:
    return {
        token for token in re.findall(r"[a-z0-9']+", value.lower()) if len(token) > 2
    }


def _jaccard_similarity(left: str, right: str) -> float:
    left_tokens = _normalize_tokens(left)
    right_tokens = _normalize_tokens(right)
    if not left_tokens or not right_tokens:
        return 0.0
    intersection = left_tokens & right_tokens
    union = left_tokens | right_tokens
    return len(intersection) / max(len(union), 1)


def _extract_candidates(completion: str) -> list[str]:
    candidates: list[str] = []
    for line in completion.splitlines():
        cleaned = re.sub(r"^[-*\d\.)\s]+", "", line).strip()
        if cleaned:
            candidates.append(cleaned)
    return candidates[:4]


def _as_float(value: object) -> float:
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


def _as_mapping_list(value: object) -> list[Mapping[str, object]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, Mapping)]


def detect_hook_category(subject: str) -> str:
    subject_lower = subject.lower()

    if (
        "dna" in subject_lower
        or "sibling" in subject_lower
        or "parent" in subject_lower
        or "adopt" in subject_lower
        or "birth" in subject_lower
        or "father" in subject_lower
        or "mother" in subject_lower
    ):
        return "family_secret_reveal"
    if (
        "time capsule" in subject_lower
        or "diary" in subject_lower
        or "letter" in subject_lower
        or "photo" in subject_lower
        or "storage" in subject_lower
        or "1950" in subject_lower
        or "194" in subject_lower
        or "cassette" in subject_lower
    ):
        return "historical_discovery"
    if (
        "betray" in subject_lower
        or "funeral" in subject_lower
        or "courtroom" in subject_lower
        or "forgave" in subject_lower
        or "grieving" in subject_lower
        or "goodbye" in subject_lower
    ):
        return "emotional_drama"
    return "mystery_creepy"


@dataclass(frozen=True)
class StoryPlan:
    theme: str
    subject: str
    hook: str
    hook_category: str
    cta: str
    novelty_reason: str
    emotional_core: str
    reveal_style: str
    pacing_note: str
    recent_subjects: List[str]
    suppressed_subjects: List[str]

    def to_dict(self) -> dict:
        return asdict(self)


class StoryPlanner:
    def __init__(
        self,
        story_themes: Mapping[str, Sequence[str]] | None,
        theme_weights: Mapping[str, float] | None,
        retention_hooks: Mapping[str, Sequence[str]],
        cta_questions: Sequence[str],
        topic_strategy: Mapping[str, str] | None = None,
        seo_keywords: Sequence[str] | None = None,
        history_limit: int = 25,
        benchmark_context: Mapping[str, Mapping[str, object]] | None = None,
    ) -> None:
        self.story_themes: dict[str, list[str]] = {
            str(theme): [str(option) for option in options]
            for theme, options in (story_themes or {}).items()
        }
        self.topic_strategy: dict[str, str] = {
            str(theme): str(description)
            for theme, description in (topic_strategy or {}).items()
        }
        all_themes = list(
            dict.fromkeys([*self.story_themes.keys(), *self.topic_strategy.keys()])
        )
        self.theme_weights: dict[str, float] = {
            str(theme): float(weight) for theme, weight in (theme_weights or {}).items()
        }
        if not self.theme_weights:
            self.theme_weights = {
                theme: 1.0 / max(len(all_themes), 1) for theme in all_themes
            }
        self.retention_hooks = dict(retention_hooks)
        self.cta_questions = list(cta_questions)
        self.seo_keywords = list(seo_keywords or [])
        self.history_limit = history_limit
        self.benchmark_context: dict[str, dict[str, object]] = {
            str(theme): dict(value)
            for theme, value in (benchmark_context or {}).items()
            if isinstance(theme, str) and isinstance(value, Mapping)
        }

    def get_benchmark_brief(self, theme: str) -> Mapping[str, object]:
        brief = self.benchmark_context.get(theme, {})
        return brief if isinstance(brief, Mapping) else {}

    def create_plan(self) -> StoryPlan:
        recent_history = load_video_metadata_history(limit=self.history_limit)
        performance_records = load_story_performance(limit=self.history_limit)
        recommendation_context = build_recommendation_context(performance_records)
        strategy_brief = build_strategy_brief(
            performance_records,
            recent_history,
        )

        selected_theme = self._select_theme(
            recent_history,
            performance_records,
            recommendation_context,
            strategy_brief,
        )
        benchmark_brief = self.get_benchmark_brief(selected_theme)
        subject, suppressed_subjects, novelty_reason = self._select_subject(
            selected_theme,
            recent_history,
            performance_records,
            recommendation_context,
            strategy_brief,
            benchmark_brief,
        )
        hook_category = detect_hook_category(subject)
        hook = self._generate_question_variant(
            variant_type="hook",
            theme=selected_theme,
            subject=subject,
            recent_values=[entry.get("hook", "") for entry in recent_history],
            recommendation_context=recommendation_context,
            strategy_brief=strategy_brief,
            benchmark_brief=benchmark_brief,
            fallback_options=self.retention_hooks.get(
                hook_category,
                next(iter(self.retention_hooks.values())),
            ),
        )
        cta = self._generate_question_variant(
            variant_type="cta",
            theme=selected_theme,
            subject=subject,
            recent_values=[entry.get("cta_question", "") for entry in recent_history],
            recommendation_context=recommendation_context,
            strategy_brief=strategy_brief,
            benchmark_brief=benchmark_brief,
            fallback_options=self.cta_questions,
        )

        emotional_core = {
            "dna_family_secret": "identity and trust collapsing at the same time",
            "historical_discovery": "a forgotten object reopening a buried truth",
            "mystery_creepy": "dread rising as reality stops making sense",
            "emotional_drama": "a private wound turning into a public revelation",
        }.get(selected_theme, "personal reality slipping out of place")
        reveal_style = {
            "family_secret_reveal": "reveal a family fact that permanently changes identity or trust",
            "historical_discovery": "reveal why the discovered object or record matters to the present-day character",
            "mystery_creepy": "reveal the one detail that makes the whole story feel impossible",
            "emotional_drama": "reveal the emotional truth that reframes every earlier choice",
        }[hook_category]

        pacing_note = "Start with the emotional punch immediately, escalate every beat, and land the final reveal in the last line."

        return StoryPlan(
            theme=selected_theme,
            subject=subject,
            hook=hook,
            hook_category=hook_category,
            cta=cta,
            novelty_reason=novelty_reason,
            emotional_core=emotional_core,
            reveal_style=reveal_style,
            pacing_note=pacing_note,
            recent_subjects=[entry.get("subject", "") for entry in recent_history[:5]],
            suppressed_subjects=suppressed_subjects,
        )

    def _select_theme(
        self,
        recent_history: List[dict],
        performance_records: List[dict],
        recommendation_context: Mapping[str, object],
        strategy_brief: Mapping[str, object],
    ) -> str:
        recent_themes = [str(entry.get("theme", "")) for entry in recent_history[:5]]
        performance_by_theme: Dict[str, List[float]] = {}
        for record in performance_records:
            theme = str(record.get("theme", "")).strip()
            retention = record.get("average_view_percentage", record.get("retention"))
            if theme and isinstance(retention, (int, float)):
                performance_by_theme.setdefault(theme, []).append(float(retention))

        theme_scores: Dict[str, float] = {}
        theme_stats = recommendation_context.get("theme_stats", {})
        for theme, base_weight in self.theme_weights.items():
            score = float(base_weight)
            if recent_themes and recent_themes[0] == theme:
                score *= 0.35
            if recent_themes.count(theme) >= 2:
                score *= 0.6

            history_share = recent_themes.count(theme) / max(len(recent_themes), 1)
            score *= max(0.45, 1.0 - (history_share * 0.4))

            if performance_by_theme.get(theme):
                average_retention = sum(performance_by_theme[theme]) / len(
                    performance_by_theme[theme]
                )
                if average_retention >= 70:
                    score *= 1.15
                elif average_retention <= 45:
                    score *= 0.9

            theme_insight = (
                theme_stats.get(theme, {}) if isinstance(theme_stats, dict) else {}
            )
            average_hold = float(theme_insight.get("avg_hold_score", 0) or 0)
            average_package = float(theme_insight.get("avg_package_score", 0) or 0)
            if average_hold >= 60:
                score *= 1.18
            elif average_hold <= 35:
                score *= 0.82
            if average_package >= 55:
                score *= 1.08

            evaluation_theme_stats = strategy_brief.get("evaluation_theme_stats", {})
            evaluation_insight = (
                evaluation_theme_stats.get(theme, {})
                if isinstance(evaluation_theme_stats, dict)
                else {}
            )
            average_48h_views = _as_float(
                evaluation_insight.get("avg_48h_views_per_day")
            )
            average_48h_hold = _as_float(
                evaluation_insight.get("avg_48h_average_view_percentage")
            )
            if average_48h_views >= 15:
                score *= 1.08
            elif average_48h_views <= 4 and average_48h_views > 0:
                score *= 0.9
            if average_48h_hold >= 45:
                score *= 1.08
            elif 0 < average_48h_hold <= 28:
                score *= 0.88

            theme_scores[theme] = score

        ranked = sorted(theme_scores.items(), key=lambda item: item[1], reverse=True)
        top_band = ranked[: min(2, len(ranked))]
        return random.choices(
            [theme for theme, _ in top_band],
            weights=[score for _, score in top_band],
            k=1,
        )[0]

    def _select_subject(
        self,
        theme: str,
        recent_history: List[dict],
        performance_records: List[dict],
        recommendation_context: Mapping[str, object],
        strategy_brief: Mapping[str, object],
        benchmark_brief: Mapping[str, object],
    ) -> tuple[str, List[str], str]:
        recent_subjects = [
            str(entry.get("subject", ""))
            for entry in recent_history
            if entry.get("subject")
        ]
        if theme in self.topic_strategy:
            generated_subject = self._generate_subject_with_llm(
                theme,
                recent_subjects,
                performance_records,
                recommendation_context,
                strategy_brief,
                benchmark_brief,
            )
            novelty_reason = self._build_novelty_reason(
                generated_subject, recent_subjects
            )
            suppressed = [
                subject
                for subject in recent_subjects[:5]
                if _jaccard_similarity(generated_subject, subject) >= 0.35
            ]
            return generated_subject, suppressed, novelty_reason

        candidates = list(self.story_themes[theme])
        scored_candidates: List[tuple[str, float]] = []

        for candidate in candidates:
            score = 100.0
            similarity_scores = [
                _jaccard_similarity(candidate, recent_subject)
                for recent_subject in recent_subjects[:10]
            ]
            max_similarity = max(similarity_scores, default=0.0)
            score -= max_similarity * 80

            if candidate in recent_subjects[:15]:
                score -= 1000

            first_three_words = " ".join(candidate.split()[:3]).lower()
            repeated_opening = any(
                recent_subject.lower().startswith(first_three_words)
                for recent_subject in recent_subjects[:10]
                if recent_subject
            )
            if repeated_opening:
                score -= 15

            scored_candidates.append((candidate, score))

        scored_candidates.sort(key=lambda item: item[1], reverse=True)
        selected_subject, _ = scored_candidates[0]
        suppressed = [
            subject for subject, score in scored_candidates[-3:] if score < 50
        ]

        novelty_reason = self._build_novelty_reason(selected_subject, recent_subjects)

        return selected_subject, suppressed, novelty_reason

    def _generate_subject_with_llm(
        self,
        theme: str,
        recent_subjects: Sequence[str],
        performance_records: Sequence[dict],
        recommendation_context: Mapping[str, object],
        strategy_brief: Mapping[str, object],
        benchmark_brief: Mapping[str, object],
    ) -> str:
        fallback = self._fallback_subject(theme)
        try:
            prompt = self._build_subject_prompt(
                theme,
                recent_subjects,
                performance_records,
                recommendation_context,
                strategy_brief,
                benchmark_brief,
            )
            completion = generate_text(prompt).strip()
            candidates = _extract_candidates(completion)
            if not candidates:
                return fallback

            ranked = sorted(
                candidates,
                key=lambda candidate: self._score_subject_candidate(
                    candidate,
                    recent_subjects,
                    theme,
                ),
                reverse=True,
            )
            return ranked[0]
        except Exception:
            return fallback

    def _build_subject_prompt(
        self,
        theme: str,
        recent_subjects: Sequence[str],
        performance_records: Sequence[dict],
        recommendation_context: Mapping[str, object],
        strategy_brief: Mapping[str, object],
        benchmark_brief: Mapping[str, object],
    ) -> str:
        recent_text = " | ".join(recent_subjects[:8]) or "none"
        high_signal_examples = []
        for record in performance_records[:10]:
            if str(record.get("theme", "")).strip() != theme:
                continue
            title = str(record.get("title", "")).strip()
            subject = str(record.get("subject", "")).strip()
            metric = record.get("average_view_percentage")
            if title or subject:
                summary = title or subject
                if isinstance(metric, (int, float)):
                    summary += f" ({metric:.0f}% avg view %)"
                high_signal_examples.append(summary)
        performance_text = " | ".join(high_signal_examples[:3]) or "none"
        keywords_text = ", ".join(self.seo_keywords[:6]) or "none"
        package_winners_source = _as_mapping_list(
            recommendation_context.get("package_winners", [])
        )
        hold_winners_source = _as_mapping_list(
            recommendation_context.get("hold_winners", [])
        )
        package_winners = self._format_theme_examples(
            package_winners_source,
            theme,
            field="title",
            score_field="package_score",
        )
        hold_winners = self._format_theme_examples(
            hold_winners_source,
            theme,
            field="title",
            score_field="hold_score",
        )
        packaging_summary = str(strategy_brief.get("packaging_summary", "none")).strip()
        hold_summary = str(strategy_brief.get("hold_summary", "none")).strip()
        fast_start_source = _as_mapping_list(
            strategy_brief.get("fast_start_examples", [])
        )
        high_hold_source = _as_mapping_list(
            strategy_brief.get("high_hold_examples", [])
        )
        fast_start_examples = self._format_theme_examples(
            fast_start_source,
            theme,
            field="title",
            score_field="views_per_day",
        )
        high_hold_examples = self._format_theme_examples(
            high_hold_source,
            theme,
            field="title",
            score_field="average_view_percentage",
        )
        benchmark_query = str(benchmark_brief.get("query", "none")).strip() or "none"
        raw_benchmark_titles = benchmark_brief.get("top_titles", [])
        benchmark_title_values = cast(
            list[object],
            raw_benchmark_titles if isinstance(raw_benchmark_titles, list) else [],
        )
        benchmark_titles = (
            " | ".join(
                str(item).strip()
                for item in benchmark_title_values
                if str(item).strip()
            )
            or "none"
        )
        benchmark_packaging = (
            str(benchmark_brief.get("packaging_takeaway", "none")).strip() or "none"
        )
        benchmark_gap = (
            str(benchmark_brief.get("opportunity_gap", "none")).strip() or "none"
        )

        return f"""
Generate 6 fresh YouTube Shorts story topic options for this channel.

Creative lane: {theme}
Lane guidance: {self.topic_strategy.get(theme, theme)}
Search-interest keywords to weave in naturally where relevant: {keywords_text}
Recent subjects to avoid repeating or lightly rephrasing: {recent_text}
High-signal examples from prior channel performance for tone only: {performance_text}
Package winners in this lane for packaging inspiration only: {package_winners}
Hold winners in this lane for story-structure inspiration only: {hold_winners}
Fast-starting 48-hour examples in this lane: {fast_start_examples}
High-hold 48-hour examples in this lane: {high_hold_examples}
Current packaging lesson: {packaging_summary}
Current hold lesson: {hold_summary}
Current search benchmark topic: {benchmark_query}
Current search winners for inspiration only: {benchmark_titles}
Current search packaging takeaway: {benchmark_packaging}
Current search opportunity gap: {benchmark_gap}

Requirements:
- Return exactly 6 topic options
- One option per line
- Each option must be one sentence
- Each option must feel creative, specific, and built for a 35-50 second Short
- Use a concrete object, relationship, setting, year, record, or reveal
- Avoid generic filler like 'go viral', 'touch your heart', or 'changes everything'
- Do not copy or lightly paraphrase the recent subjects
- Keep the channel fit strong, but prefer novelty over repetition
"""

    def _score_subject_candidate(
        self,
        candidate: str,
        recent_subjects: Sequence[str],
        theme: str,
    ) -> float:
        candidate = candidate.strip()
        if not candidate:
            return -100.0

        score = 100.0
        lower_candidate = candidate.lower()
        score += min(len(candidate.split()), 18)

        for banned in [
            "go viral",
            "touch your heart",
            "changes everything",
            "you won't believe",
            "watch until the end",
        ]:
            if banned in lower_candidate:
                score -= 30

        max_similarity = max(
            (
                _jaccard_similarity(candidate, recent_subject)
                for recent_subject in recent_subjects
            ),
            default=0.0,
        )
        score -= max_similarity * 90

        if not any(char.isdigit() for char in candidate) and not any(
            token in lower_candidate
            for token in [
                "dna",
                "letter",
                "diary",
                "photo",
                "voicemail",
                "grave",
                "adoption",
                "cassette",
                "court",
                "time capsule",
            ]
        ):
            score -= 12

        if theme == "dna_family_secret" and not any(
            token in lower_candidate
            for token in ["dna", "adoption", "father", "mother", "sibling", "birth"]
        ):
            score -= 12
        elif theme == "historical_discovery" and not any(
            token in lower_candidate
            for token in [
                "time capsule",
                "diary",
                "photo",
                "letter",
                "archive",
                "attic",
                "cassette",
            ]
        ):
            score -= 12
        elif theme == "mystery_creepy" and not any(
            token in lower_candidate
            for token in [
                "wrong number",
                "voicemail",
                "imaginary",
                "dead",
                "future",
                "message",
            ]
        ):
            score -= 10
        elif theme == "emotional_drama" and not any(
            token in lower_candidate
            for token in [
                "funeral",
                "courtroom",
                "grief",
                "father",
                "mother",
                "sister",
                "brother",
            ]
        ):
            score -= 10

        return score

    def _fallback_subject(self, theme: str) -> str:
        fallback_by_theme = {
            "dna_family_secret": "Opening a sealed adoption file exposes a family tie nobody survived telling the truth about",
            "historical_discovery": "A time capsule reveals a letter addressed to someone who should not exist yet",
            "mystery_creepy": "A voicemail from an impossible number knows the one secret nobody else was told",
            "emotional_drama": "A funeral confession forces the family to rethink who was abandoned and why",
        }
        if theme in fallback_by_theme:
            return fallback_by_theme[theme]
        if self.story_themes.get(theme):
            return self.story_themes[theme][0]
        return "A private secret becomes impossible to hide once one piece of proof finally surfaces"

    def _build_novelty_reason(
        self,
        selected_subject: str,
        recent_subjects: Sequence[str],
    ) -> str:
        if recent_subjects:
            return (
                f"Chosen to avoid near-duplicate angles from recent subjects like '{recent_subjects[0]}' "
                f"while keeping a new concrete reveal at the center."
            )
        return "Chosen as a fresh channel-fit concept with a concrete reveal and comment-driving twist."

    def _select_non_repeating_variant(
        self,
        options: Iterable[str],
        recent_values: Iterable[str],
    ) -> str:
        normalized_recent = {
            str(value).strip().lower() for value in recent_values if value
        }
        fresh_options = [
            option
            for option in options
            if str(option).strip().lower() not in normalized_recent
        ]
        pool = fresh_options or list(options)
        return random.choice(pool)

    def _generate_question_variant(
        self,
        variant_type: str,
        theme: str,
        subject: str,
        recent_values: Iterable[str],
        recommendation_context: Mapping[str, object],
        strategy_brief: Mapping[str, object],
        benchmark_brief: Mapping[str, object],
        fallback_options: Sequence[str],
    ) -> str:
        recent_list = [str(value).strip() for value in recent_values if value]
        fallback = self._select_non_repeating_variant(fallback_options, recent_list)
        try:
            prompt = self._build_question_prompt(
                variant_type=variant_type,
                theme=theme,
                subject=subject,
                recent_values=recent_list,
                recommendation_context=recommendation_context,
                strategy_brief=strategy_brief,
                benchmark_brief=benchmark_brief,
                fallback_options=fallback_options,
            )
            completion = generate_text(prompt).strip()
            candidates = _extract_candidates(completion)
            if not candidates:
                return fallback

            ranked = sorted(
                candidates,
                key=lambda candidate: self._score_question_candidate(
                    candidate,
                    recent_list,
                    variant_type,
                ),
                reverse=True,
            )
            return ranked[0]
        except Exception:
            return fallback

    def _build_question_prompt(
        self,
        variant_type: str,
        theme: str,
        subject: str,
        recent_values: Sequence[str],
        recommendation_context: Mapping[str, object],
        strategy_brief: Mapping[str, object],
        benchmark_brief: Mapping[str, object],
        fallback_options: Sequence[str],
    ) -> str:
        recent_text = " | ".join(recent_values[:5]) or "none"
        examples = " | ".join(fallback_options[:3])
        insight_key = (
            "top_hook_patterns" if variant_type == "hook" else "top_cta_patterns"
        )
        winner_pattern_source = _as_mapping_list(
            recommendation_context.get(insight_key, [])
        )
        winner_patterns = self._format_pattern_examples(winner_pattern_source)
        hold_summary = str(strategy_brief.get("hold_summary", "none")).strip()
        packaging_summary = str(strategy_brief.get("packaging_summary", "none")).strip()
        benchmark_query = str(benchmark_brief.get("query", "none")).strip() or "none"
        benchmark_packaging = (
            str(benchmark_brief.get("packaging_takeaway", "none")).strip() or "none"
        )
        if variant_type == "hook":
            instruction = (
                "Generate 4 opening hook questions for a YouTube Short. "
                "Each hook must stop the scroll immediately, feel specific to the story, "
                "and create dread, shock, or emotional urgency in the first line."
            )
        else:
            instruction = (
                "Generate 4 final CTA questions for a YouTube Short. "
                "Each CTA should make viewers want to comment with what they would do or believe."
            )

        return f"""
{instruction}

Pillar: {theme}
Subject: {subject}
Recent lines to avoid repeating: {recent_text}
Reference examples for tone only: {examples}
Observed winning pattern labels: {winner_patterns}
Current packaging lesson: {packaging_summary}
Current hold lesson: {hold_summary}
Current benchmark topic: {benchmark_query}
Current benchmark packaging takeaway: {benchmark_packaging}

Requirements:
- Return exactly 4 options
- One option per line
- Each option must be a question
- Under 18 words
- No emojis
- No generic filler like 'wait for the ending' or 'you won't believe this'
- Sound human, specific, and emotionally charged
"""

    def _score_question_candidate(
        self,
        candidate: str,
        recent_values: Sequence[str],
        variant_type: str,
    ) -> float:
        if "?" not in candidate:
            return -100.0

        score = 100.0
        score += min(len(candidate.split()), 18)

        lower_candidate = candidate.lower()
        for banned in [
            "wait for the ending",
            "you won't believe",
            "watch until the end",
        ]:
            if banned in lower_candidate:
                score -= 40

        max_similarity = max(
            (
                _jaccard_similarity(candidate, recent_value)
                for recent_value in recent_values
            ),
            default=0.0,
        )
        score -= max_similarity * 80

        if variant_type == "hook" and not any(
            token in lower_candidate
            for token in [
                "dna",
                "family",
                "time",
                "letter",
                "photo",
                "voicemail",
                "truth",
                "funeral",
            ]
        ):
            score -= 10

        return score

    def _format_theme_examples(
        self,
        winners: Sequence[Mapping[str, object]],
        theme: str,
        field: str,
        score_field: str,
    ) -> str:
        examples: list[str] = []
        for winner in winners:
            if str(winner.get("theme", "")).strip() != theme:
                continue
            value = str(winner.get(field, "")).strip()
            if not value:
                continue
            score = _as_float(winner.get(score_field, 0))
            examples.append(f"{value} ({score:.0f})")
        return " | ".join(examples[:3]) or "none"

    def _format_pattern_examples(self, patterns: Sequence[Mapping[str, object]]) -> str:
        examples: list[str] = []
        for pattern in patterns[:3]:
            label = str(pattern.get("pattern", "")).strip()
            if not label:
                continue
            score = _as_float(pattern.get("avg_score", 0))
            examples.append(f"{label} ({score:.0f})")
        return " | ".join(examples) or "none"


class StoryGenerator:
    def __init__(self, validator: ScriptValidator | None = None) -> None:
        self.validator = validator or ScriptValidator()

    def generate_script(
        self,
        plan: StoryPlan,
        language: str,
        sentence_length: int,
        max_attempts: int = 4,
    ) -> tuple[str, ValidationResult]:
        body_sentence_target = max(sentence_length, 4)
        feedback_notes: list[str] = []
        last_result = self.validator.validate(plan.hook, plan.hook, plan.theme)

        for _ in range(max_attempts):
            prompt = self._build_script_prompt(
                plan=plan,
                language=language,
                body_sentence_target=body_sentence_target,
                feedback_notes=feedback_notes,
            )
            completion = generate_text(prompt).strip()
            cleaned_body = self._clean_generated_body(
                completion,
                hook=plan.hook,
                body_sentence_target=body_sentence_target,
            )
            script = self._ensure_hook_first(plan.hook, cleaned_body)
            result = self.validator.validate(script, plan.hook, plan.theme)
            if result.is_valid:
                return script, result
            last_result = result
            feedback_notes = result.issues[:4]

        return self._build_fallback_script(plan), last_result

    def generate_metadata(
        self,
        plan: StoryPlan,
        script: str,
        benchmark_brief: Mapping[str, object] | None = None,
    ) -> dict:
        performance_records = load_story_performance(limit=80)
        recommendation_context = build_recommendation_context(performance_records)
        recent_history = load_video_metadata_history(limit=20)
        strategy_brief = build_strategy_brief(performance_records, recent_history)
        recent_titles = [
            entry.get("title", "") for entry in recent_history[:8] if entry.get("title")
        ]
        recent_titles_text = " | ".join(recent_titles[:5]) or "none"
        package_winners_source = _as_mapping_list(
            recommendation_context.get("package_winners", [])
        )
        hold_winners_source = _as_mapping_list(
            recommendation_context.get("hold_winners", [])
        )
        title_patterns_source = _as_mapping_list(
            recommendation_context.get("top_title_patterns", [])
        )
        package_examples = self._format_theme_winner_examples(
            package_winners_source,
            theme=plan.theme,
            field="title",
            score_field="package_score",
        )
        hold_examples = self._format_theme_winner_examples(
            hold_winners_source,
            theme=plan.theme,
            field="title",
            score_field="hold_score",
        )
        fast_start_examples = self._format_theme_winner_examples(
            _as_mapping_list(strategy_brief.get("fast_start_examples", [])),
            theme=plan.theme,
            field="title",
            score_field="views_per_day",
        )
        high_hold_examples = self._format_theme_winner_examples(
            _as_mapping_list(strategy_brief.get("high_hold_examples", [])),
            theme=plan.theme,
            field="title",
            score_field="average_view_percentage",
        )
        title_patterns = self._format_pattern_examples(title_patterns_source)
        packaging_summary = str(strategy_brief.get("packaging_summary", "none")).strip()
        hold_summary = str(strategy_brief.get("hold_summary", "none")).strip()
        typed_benchmark_brief = (
            benchmark_brief if isinstance(benchmark_brief, Mapping) else {}
        )
        raw_benchmark_titles = typed_benchmark_brief.get("top_titles", [])
        benchmark_titles = (
            " | ".join(
                str(item).strip()
                for item in cast(
                    list[object],
                    raw_benchmark_titles
                    if isinstance(raw_benchmark_titles, list)
                    else [],
                )
                if str(item).strip()
            )
            or "none"
        )
        benchmark_query = (
            str(typed_benchmark_brief.get("query", "none")).strip() or "none"
        )
        benchmark_packaging = (
            str(typed_benchmark_brief.get("packaging_takeaway", "none")).strip()
            or "none"
        )
        benchmark_gap = (
            str(typed_benchmark_brief.get("opportunity_gap", "none")).strip() or "none"
        )

        title_prompt = f"""
Write 4 YouTube Shorts title options for this story.

Pillar: {plan.theme}
Subject: {plan.subject}
Hook: {plan.hook}
Novelty reason: {plan.novelty_reason}
Avoid repeating patterns from these recent titles: {recent_titles_text}
High-package title examples from the channel for structure only: {package_examples}
High-hold examples from the same pillar for story promise only: {hold_examples}
Fast-starting 48-hour examples from the same pillar: {fast_start_examples}
High-hold 48-hour examples from the same pillar: {high_hold_examples}
Observed winning title pattern labels: {title_patterns}
Current packaging lesson: {packaging_summary}
Current hold lesson: {hold_summary}
Current search benchmark topic: {benchmark_query}
Current search winners for packaging inspiration only: {benchmark_titles}
Current search packaging takeaway: {benchmark_packaging}
Current search opportunity gap: {benchmark_gap}

Requirements:
- Under 80 characters
- Lead with the emotional punch or reveal
- Make the title feel specific and real, not generic
- Use one concrete detail like a relationship, time period, object, or reveal
- No hashtags
- No quotation marks
- No markdown
- Return one title per line
"""
        description_prompt = f"""
Write one concise YouTube Shorts description for this story.

Pillar: {plan.theme}
Story summary:
{script}

Requirements:
- 2 short lines max before any hashtags are appended later
- The first line should clearly describe what the story is about
- Keep the first line concrete and easy to understand in the Shorts feed
- Naturally include one or two search-friendly keywords related to the story topic
- No hashtags
- No subscribe call to action
- Return only the description
"""

        title_response = generate_text(title_prompt).strip()
        description = generate_text(description_prompt).strip()

        title_candidates = _extract_candidates(title_response)
        safe_title = self._choose_title(title_candidates, recent_titles, plan)
        if not safe_title:
            safe_title = plan.hook[:80].strip()

        return {
            "title": safe_title,
            "description": description or plan.subject,
        }

    def _choose_title(
        self,
        candidates: Sequence[str],
        recent_titles: Sequence[str],
        plan: StoryPlan,
    ) -> str:
        if not candidates:
            return plan.subject[:80].strip()

        ranked = sorted(
            candidates,
            key=lambda candidate: self._score_title_candidate(candidate, recent_titles),
            reverse=True,
        )
        return ranked[0][:80].strip()

    def _format_winner_examples(
        self,
        winners: Sequence[Mapping[str, object]],
        field: str,
        score_field: str,
    ) -> str:
        examples: list[str] = []
        for winner in winners[:3]:
            value = str(winner.get(field, "")).strip()
            if not value:
                continue
            score = _as_float(winner.get(score_field, 0))
            examples.append(f"{value} ({score:.0f})")
        return " | ".join(examples) or "none"

    def _format_theme_winner_examples(
        self,
        winners: Sequence[Mapping[str, object]],
        theme: str,
        field: str,
        score_field: str,
    ) -> str:
        themed_examples = [
            winner
            for winner in winners
            if str(winner.get("theme") or winner.get("pillar") or "").strip() == theme
        ]
        return self._format_winner_examples(
            themed_examples or winners,
            field=field,
            score_field=score_field,
        )

    def _format_pattern_examples(self, patterns: Sequence[Mapping[str, object]]) -> str:
        examples: list[str] = []
        for pattern in patterns[:3]:
            label = str(pattern.get("pattern", "")).strip()
            if not label:
                continue
            score = _as_float(pattern.get("avg_score", 0))
            examples.append(f"{label} ({score:.0f})")
        return " | ".join(examples) or "none"

    def _score_title_candidate(
        self,
        candidate: str,
        recent_titles: Sequence[str],
    ) -> float:
        candidate = candidate.strip()
        if not candidate:
            return -100.0

        score = 100.0
        if len(candidate) > 80:
            score -= 50
        if "#" in candidate:
            score -= 50
        if candidate.lower().startswith(("a ", "the ")):
            score -= 10

        max_similarity = max(
            (
                _jaccard_similarity(candidate, recent_title)
                for recent_title in recent_titles
            ),
            default=0.0,
        )
        score -= max_similarity * 80

        if not any(char.isdigit() for char in candidate) and not any(
            token in candidate.lower()
            for token in [
                "dna",
                "father",
                "mother",
                "time",
                "diary",
                "voicemail",
                "grave",
                "photo",
            ]
        ):
            score -= 8

        return score

    def _build_script_prompt(
        self,
        plan: StoryPlan,
        language: str,
        body_sentence_target: int,
        feedback_notes: Sequence[str],
    ) -> str:
        recent_subjects = "; ".join(plan.recent_subjects) or "none"
        suppressed_subjects = "; ".join(plan.suppressed_subjects) or "none"
        feedback_block = (
            "\nFix these issues from the previous draft: " + "; ".join(feedback_notes)
            if feedback_notes
            else ""
        )
        return f"""
Write a YouTube Shorts script in {language}.

Story plan:
- Theme: {plan.theme}
- Subject seed: {plan.subject}
- Opening hook (must be the exact first sentence of the final script): {plan.hook}
- Emotional core: {plan.emotional_core}
- Twist guidance: {plan.reveal_style}
- Freshness note: {plan.novelty_reason}
- Pacing note: {plan.pacing_note}
- Recently used subjects to avoid copying: {recent_subjects}
- Suppressed stale subjects: {suppressed_subjects}

Requirements:
- Return the full script only
- The first sentence must be exactly: {plan.hook}
- After the hook, write exactly {body_sentence_target} additional short sentences
- Total script should feel like 45-55 seconds spoken aloud
- Keep each sentence punchy and easy to narrate
- The script must match the pillar: DNA/family secret reveal, historical discovery, mystery/creepy, or emotional human drama
- Escalate curiosity, emotion, or dread every sentence
- End with a reveal or emotional turn that changes how the viewer reads the story
- No markdown, no labels, no title, no bullet points
{feedback_block}
"""

    def _clean_generated_body(
        self,
        completion: str,
        hook: str,
        body_sentence_target: int,
    ) -> str:
        cleaned = completion.replace("```", " ").replace("*", " ").strip()
        cleaned = cleaned.replace("\r", "\n")

        hook_lower = hook.lower()
        lower_cleaned = cleaned.lower()
        if hook_lower in lower_cleaned:
            hook_index = lower_cleaned.rfind(hook_lower)
            cleaned = cleaned[hook_index:]

        lines = []
        for raw_line in cleaned.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            line = re.sub(r"^[-*\d.)\s]+", "", line)
            if not line:
                continue
            lower_line = line.lower()
            if lower_line.startswith(
                (
                    "requirements",
                    "let me ",
                    "wait ",
                    "actually",
                    "story plan",
                    "theme:",
                    "subject:",
                    "hook:",
                )
            ):
                continue
            lines.append(line)

        cleaned = " ".join(lines)
        cleaned = re.sub(r"\s+", " ", cleaned)

        sentences = self._split_sentences(cleaned)
        if not sentences:
            return ""

        normalized_sentences = [
            re.sub(r"^[-*\d.)\s]+", "", sentence).strip() for sentence in sentences
        ]
        normalized_sentences = [
            sentence for sentence in normalized_sentences if sentence
        ]
        if not normalized_sentences:
            return ""

        target_sentence_count = body_sentence_target + 1
        if normalized_sentences[0].lower().startswith(hook_lower):
            normalized_sentences[0] = hook
        else:
            normalized_sentences.insert(0, hook)

        normalized_sentences = normalized_sentences[:target_sentence_count]
        return " ".join(normalized_sentences).strip()

    def _split_sentences(self, text: str) -> list[str]:
        pieces = re.split(r"(?<=[.!?])\s+", text)
        return [piece.strip() for piece in pieces if piece.strip()]

    def _ensure_hook_first(self, hook: str, body: str) -> str:
        normalized_body = body.strip()
        if normalized_body.lower().startswith(hook.lower()):
            return normalized_body
        return f"{hook} {normalized_body}".strip()

    def _build_fallback_script(self, plan: StoryPlan) -> str:
        return (
            f"{plan.hook} The message felt too personal to ignore. "
            f"Every clue pointed back to {plan.subject}. "
            "The details kept getting more impossible. "
            "By the time the truth surfaced, the fear felt intimate. "
            "Then the final proof showed the danger had been with them the whole time."
        )
