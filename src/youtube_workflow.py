from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Callable, Mapping
from uuid import uuid4

try:
    from .analytics import YouTubeAnalyticsAPI, load_theme_benchmark_context
    from .cache import get_video_metadata_path, upsert_video_metadata
    from .config import get_script_sentence_length
    from .story_planning import StoryGenerator, StoryPlan, StoryPlanner
except ImportError:
    from analytics import YouTubeAnalyticsAPI, load_theme_benchmark_context
    from cache import get_video_metadata_path, upsert_video_metadata
    from config import get_script_sentence_length
    from story_planning import StoryGenerator, StoryPlan, StoryPlanner


TOPIC_STRATEGY: dict[str, str] = {
    "dna_family_secret": (
        "Stories driven by DNA results, adoption files, switched-at-birth reveals, "
        "hidden parentage, ancestry surprises, or family-identity collapse."
    ),
    "historical_discovery": (
        "Stories driven by a found object or forgotten record such as a time capsule, "
        "diary, letter, cassette, photo, archive, attic box, or storage unit that collides with the present."
    ),
    "mystery_creepy": (
        "Stories driven by eerie proof, impossible messages, wrong numbers, voicemails, "
        "imaginary friends, missing-person clues, reality glitches, or dread with a concrete reveal."
    ),
    "emotional_drama": (
        "Stories driven by grief, betrayal, sacrifice, courtroom truths, funerals, "
        "estranged family, or late confessions that end in an emotional gut-punch."
    ),
}

STORY_THEME_WEIGHTS = {
    "dna_family_secret": 0.32,
    "historical_discovery": 0.28,
    "mystery_creepy": 0.22,
    "emotional_drama": 0.18,
}

CHANNEL_SEO_KEYWORDS = [
    "dna test reveal",
    "time capsule opening",
    "mystery story",
    "emotional storytelling",
    "plot twist story",
    "horror story shorts",
]

RETENTION_HOOKS: dict[str, list[str]] = {
    "family_secret_reveal": [
        "What if a DNA test rewrote your entire family overnight?",
        "How would you react if your brother's name appeared where your father's should be?",
        "What would you do if your wedding day exposed the secret your family buried for years?",
    ],
    "historical_discovery": [
        "What if a 1950s time capsule already knew your name?",
        "How would you react if an old diary described something that happens tomorrow?",
        "What would you do if a photo from decades ago showed your face before you were born?",
    ],
    "mystery_creepy": [
        "What if a dead person's phone still knew your secrets?",
        "How would you react if your imaginary friend left proof behind?",
        "What would you do if your voicemail described something you hadn't lived yet?",
    ],
    "emotional_drama": [
        "What if the person you blamed was the one who sacrificed everything for you?",
        "How would you feel if one voicemail changed your whole memory of someone you lost?",
        "What would you do if the truth arrived only after the funeral?",
    ],
}

CTA_QUESTIONS: list[str] = [
    "Would you open the DNA result if it could destroy your family?",
    "What would you do if a time capsule exposed a secret meant for you?",
    "Would you keep listening if the voicemail proved the impossible?",
    "What would you do if the truth arrived too late to say goodbye?",
    "Would you tell your family if one test changed who everyone was to each other?",
    "What would you do if an old photo proved your life started with a lie?",
    "Would you read the letter if it named you before you were born?",
    "What would you do if grief was the only thing keeping the truth hidden?",
]


@dataclass(frozen=True)
class PlannedVideoRun:
    run_id: str
    story_plan: StoryPlan
    validation_score: float


def should_use_story_planning(niche: str) -> bool:
    niche_lower = niche.lower()
    keywords = [
        "story",
        "storytelling",
        "mystery",
        "emotional",
        "dna",
        "family",
        "time capsule",
        "historical",
        "drama",
    ]
    return any(keyword in niche_lower for keyword in keywords)


def sync_recent_analytics(logger: Callable[[str], None] | None = None) -> int:
    analytics_client = YouTubeAnalyticsAPI()
    if not analytics_client.is_configured():
        return 0

    synced_metrics = analytics_client.sync_recent_performance(lookback_days=30)
    _emit(logger, f"Synced {len(synced_metrics)} analytics records for planning.")
    return len(synced_metrics)


def generate_planned_video(
    youtube: Any,
    tts: Any,
    logger: Callable[[str], None] | None = None,
) -> PlannedVideoRun:
    benchmark_context = load_theme_benchmark_context(
        list(STORY_THEME_WEIGHTS.keys()),
        refresh_if_stale=True,
    )
    planner = StoryPlanner(
        story_themes={},
        theme_weights=STORY_THEME_WEIGHTS,
        retention_hooks=RETENTION_HOOKS,
        cta_questions=CTA_QUESTIONS,
        topic_strategy=TOPIC_STRATEGY,
        seo_keywords=CHANNEL_SEO_KEYWORDS,
        benchmark_context=benchmark_context,
    )
    story_plan = planner.create_plan()
    story_generator = StoryGenerator()
    run_id = str(uuid4())
    benchmark_brief = planner.get_benchmark_brief(story_plan.theme)

    _emit(logger, f"Theme: {story_plan.theme}")
    _emit(logger, f"Subject: {story_plan.subject}")
    if benchmark_brief:
        _emit(
            logger,
            f"Benchmark topic: {str(benchmark_brief.get('query', '')).strip()}",
        )

    youtube.subject = story_plan.subject
    script, validation_result = story_generator.generate_script(
        plan=story_plan,
        language=youtube.language,
        sentence_length=get_script_sentence_length(),
    )
    youtube.script = script
    youtube.metadata = story_generator.generate_metadata(
        story_plan,
        youtube.script,
        benchmark_brief=benchmark_brief,
    )

    if not youtube.metadata.get("title") or not youtube.metadata["title"].strip():
        youtube.metadata["title"] = (
            story_plan.subject[:80].strip() or story_plan.hook[:80].strip()
        )

    hashtags = _hashtags_for_theme(story_plan.theme)
    youtube.metadata["hashtags"] = hashtags
    youtube.metadata["description"] = (
        youtube.metadata.get("description", "").strip()
        + f"\n\n{story_plan.cta}\n\n{' '.join(hashtags)}"
    )

    youtube.generate_prompts()
    for prompt in youtube.image_prompts:
        youtube.generate_image(prompt)

    if not youtube.images:
        raise RuntimeError("No images were generated. Aborting planned workflow.")

    youtube.generate_script_to_speech(tts)
    video_path = youtube.combine()
    if not video_path:
        raise RuntimeError("Video combination failed in planned workflow.")

    youtube.video_path = video_path
    persist_video_metadata(
        run_id=run_id,
        youtube_instance=youtube,
        story_plan=story_plan,
        upload_status="pending",
        validation_score=validation_result.score,
    )

    return PlannedVideoRun(
        run_id=run_id,
        story_plan=story_plan,
        validation_score=validation_result.score,
    )


def finalize_upload(
    youtube: Any,
    run: PlannedVideoRun,
) -> dict[str, str | bool]:
    upload_success = bool(youtube.upload_video())
    upload_url = str(getattr(youtube, "uploaded_video_url", "")).strip()
    published_at = datetime.now().isoformat() if upload_success else ""

    if upload_success and upload_url:
        upload_status = "success"
        verified = True
    elif upload_success:
        upload_status = "uploaded_url_pending"
        verified = False
    else:
        upload_status = "failed"
        verified = False

    persist_video_metadata(
        run_id=run.run_id,
        youtube_instance=youtube,
        story_plan=run.story_plan,
        upload_status=upload_status,
        upload_url=upload_url,
        validation_score=run.validation_score,
        published_at=published_at,
    )

    return {
        "upload_success": upload_success,
        "upload_verified": verified,
        "upload_status": upload_status,
        "upload_url": upload_url,
    }


def persist_video_metadata(
    run_id: str,
    youtube_instance: Any,
    story_plan: StoryPlan,
    upload_status: str = "pending",
    upload_url: str = "",
    validation_score: float | None = None,
    published_at: str = "",
    extra_fields: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    evaluation_due_at = ""
    if published_at:
        evaluation_due_at = (
            datetime.fromisoformat(published_at) + timedelta(hours=48)
        ).isoformat()

    metadata = {
        "run_id": run_id,
        "timestamp": datetime.now().isoformat(),
        "published_at": published_at,
        "video_path": str(getattr(youtube_instance, "video_path", "")),
        "theme": story_plan.theme,
        "pillar": story_plan.theme,
        "mood": story_plan.theme,
        "subject": str(getattr(youtube_instance, "subject", "")),
        "script": str(getattr(youtube_instance, "script", "")),
        "title": str(getattr(youtube_instance, "metadata", {}).get("title", "")),
        "description": str(
            getattr(youtube_instance, "metadata", {}).get("description", "")
        ),
        "hook": story_plan.hook,
        "hook_category": story_plan.hook_category,
        "cta_question": story_plan.cta,
        "hashtags": list(getattr(youtube_instance, "metadata", {}).get("hashtags", [])),
        "story_plan": story_plan.to_dict(),
        "validation_score": validation_score,
        "upload_status": upload_status,
        "uploaded_video_url": upload_url,
        "evaluation_48h": {
            "due_at": evaluation_due_at,
            "captured_at": "",
            "views": None,
            "views_per_day": None,
            "average_view_percentage": None,
            "likes": None,
            "comments": None,
        },
        "image_count": len(getattr(youtube_instance, "images", [])),
        "account_uuid": str(getattr(youtube_instance, "_account_uuid", "")),
        "account_nickname": str(getattr(youtube_instance, "_account_nickname", "")),
        "firefox_profile_path": str(getattr(youtube_instance, "_fp_profile_path", "")),
        "language": str(getattr(youtube_instance, "language", "")),
        "niche": str(getattr(youtube_instance, "niche", "")),
    }
    if extra_fields:
        metadata.update(dict(extra_fields))
    upsert_video_metadata(metadata)
    return metadata


def get_metadata_path() -> str:
    return get_video_metadata_path()


def _emit(logger: Callable[[str], None] | None, message: str) -> None:
    if logger is not None:
        logger(message)


def _hashtags_for_theme(theme: str) -> list[str]:
    return {
        "dna_family_secret": [
            "#DNATest",
            "#FamilySecret",
            "#ShockingReveal",
            "#Shorts",
        ],
        "historical_discovery": [
            "#TimeCapsule",
            "#HistoricalDiscovery",
            "#Mystery",
            "#Shorts",
        ],
        "mystery_creepy": ["#Mystery", "#CreepyStory", "#PlotTwist", "#Shorts"],
        "emotional_drama": ["#EmotionalStory", "#HumanDrama", "#PlotTwist", "#Shorts"],
    }.get(theme, ["#Storytime", "#PlotTwist", "#EmotionalStory", "#Shorts"])
