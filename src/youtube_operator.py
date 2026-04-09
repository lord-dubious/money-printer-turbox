from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Mapping
from uuid import uuid4

try:
    from .analytics import run_channel_analysis
    from .cache import (
        get_accounts,
        load_video_metadata_history,
        load_youtube_operator_state,
        save_youtube_operator_state,
        upsert_video_metadata,
    )
    from .classes.Tts import TTS
    from .classes.YouTube import YouTube
    from .config import (
        get_youtube_operator_account_id,
        get_youtube_operator_analysis_interval_hours,
        get_youtube_operator_lock_minutes,
        get_youtube_operator_retry_delay_minutes,
        get_youtube_operator_sync_interval_hours,
        get_youtube_operator_upload_interval_hours,
        get_youtube_publish_visibility,
    )
    from .youtube_workflow import (
        finalize_upload,
        generate_planned_video,
        sync_recent_analytics,
    )
except ImportError:
    from analytics import run_channel_analysis
    from cache import (
        get_accounts,
        load_video_metadata_history,
        load_youtube_operator_state,
        save_youtube_operator_state,
        upsert_video_metadata,
    )
    from classes.Tts import TTS
    from classes.YouTube import YouTube
    from config import (
        get_youtube_operator_account_id,
        get_youtube_operator_analysis_interval_hours,
        get_youtube_operator_lock_minutes,
        get_youtube_operator_retry_delay_minutes,
        get_youtube_operator_sync_interval_hours,
        get_youtube_operator_upload_interval_hours,
        get_youtube_publish_visibility,
    )
    from youtube_workflow import (
        finalize_upload,
        generate_planned_video,
        sync_recent_analytics,
    )


def run_youtube_operator(
    account_id: str = "",
    logger: Callable[[str], None] | None = None,
) -> dict[str, object]:
    now = _utc_now()
    state = load_youtube_operator_state()

    if _lock_is_active(state, now):
        return {
            "status": "skipped",
            "reason": "locked",
            "active_run_id": str(state.get("active_run_id", "")).strip(),
        }

    operator_run_id = str(uuid4())
    lock_minutes = get_youtube_operator_lock_minutes()
    state = save_youtube_operator_state(
        {
            "status": "running",
            "active_run_id": operator_run_id,
            "run_started_at": _to_iso(now),
            "run_heartbeat_at": _to_iso(now),
            "lock_expires_at": _to_iso(now + timedelta(minutes=lock_minutes)),
            "last_error": "",
            "last_error_step": "",
        }
    )

    actions: list[str] = []
    try:
        resolved_account = _resolve_account(account_id)
        state = _bootstrap_state_from_history(state, now)
        state_updates: dict[str, object] = {
            "account_uuid": resolved_account["id"],
            "run_heartbeat_at": _to_iso(_utc_now()),
        }

        retry_candidate = _get_retry_candidate()
        upload_due = _is_due(state.get("next_upload_due_at", ""), now)
        sync_due = _is_due(state.get("next_analytics_sync_due_at", ""), now)
        analysis_due = _is_due(state.get("next_analysis_due_at", ""), now)

        did_sync = False

        if retry_candidate and _is_due(state.get("next_retry_at", ""), now):
            retry_result = _retry_existing_upload(resolved_account, retry_candidate)
            actions.append("retry-upload")
            state_updates.update(_state_updates_from_upload_result(retry_result, now))
        elif upload_due:
            upload_result = _run_creation_cycle(resolved_account)
            actions.append("create-upload")
            state_updates.update(_state_updates_from_upload_result(upload_result, now))
            did_sync = True
        elif sync_due:
            synced_count = sync_recent_analytics(logger)
            actions.append("analytics-sync")
            state_updates.update(
                {
                    "last_analytics_sync_at": _to_iso(now),
                    "next_analytics_sync_due_at": _to_iso(
                        now
                        + timedelta(hours=get_youtube_operator_sync_interval_hours())
                    ),
                    "run_heartbeat_at": _to_iso(_utc_now()),
                    "last_error": ""
                    if synced_count >= 0
                    else str(state.get("last_error", "")),
                }
            )
            did_sync = True

        if analysis_due:
            analysis_result = run_channel_analysis(lookback_days=120, sync=not did_sync)
            actions.append("channel-analysis")
            state_updates.update(
                {
                    "last_analysis_report_at": _to_iso(_utc_now()),
                    "next_analysis_due_at": _to_iso(
                        now
                        + timedelta(
                            hours=get_youtube_operator_analysis_interval_hours()
                        )
                    ),
                    "run_heartbeat_at": _to_iso(_utc_now()),
                    "last_error": "",
                    "last_error_step": "",
                }
            )
            if "analysis_report_path" not in state_updates:
                state_updates["analysis_report_path"] = str(
                    analysis_result.get("markdown_path", "")
                ).strip()

        if not actions:
            actions.append("idle")

        completed_at = _utc_now()
        state_updates.update(
            {
                "status": "idle",
                "active_run_id": "",
                "lock_expires_at": "",
                "last_completed_run_at": _to_iso(completed_at),
                "run_heartbeat_at": _to_iso(completed_at),
            }
        )
        final_state = save_youtube_operator_state(state_updates)
        return {
            "status": str(final_state.get("status", "idle")),
            "actions": actions,
            "active_run_id": operator_run_id,
        }
    except Exception as exc:
        failed_at = _utc_now()
        current_failures = state.get("consecutive_failures", 0)
        failure_count = current_failures if isinstance(current_failures, int) else 0
        final_state = save_youtube_operator_state(
            {
                "status": "failed",
                "active_run_id": "",
                "lock_expires_at": "",
                "run_heartbeat_at": _to_iso(failed_at),
                "last_completed_run_at": _to_iso(failed_at),
                "consecutive_failures": failure_count + 1,
                "last_error": str(exc),
                "last_error_step": actions[-1] if actions else "operator-start",
                "next_retry_at": _to_iso(
                    failed_at
                    + timedelta(minutes=get_youtube_operator_retry_delay_minutes())
                ),
            }
        )
        return {
            "status": str(final_state.get("status", "failed")),
            "actions": actions,
            "error": str(exc),
            "active_run_id": operator_run_id,
        }


def _run_creation_cycle(account: Mapping[str, object]) -> Mapping[str, object]:
    sync_recent_analytics()
    tts = TTS()
    youtube = _build_youtube_client(account)
    planned_run = generate_planned_video(youtube, tts)
    upload_result: dict[str, object] = {
        key: value for key, value in finalize_upload(youtube, planned_run).items()
    }
    upload_result["run_id"] = planned_run.run_id
    upload_result["upload_url"] = str(upload_result.get("upload_url", "")).strip()
    upload_result["visibility_target"] = getattr(youtube, "publish_visibility", "")
    return upload_result


def _retry_existing_upload(
    account: Mapping[str, object],
    metadata: Mapping[str, object],
) -> Mapping[str, object]:
    video_path = str(metadata.get("video_path", "")).strip()
    if not video_path:
        updated_metadata = dict(metadata)
        updated_metadata["upload_status"] = "failed"
        updated_metadata["last_error"] = "Missing video_path for retry"
        updated_metadata["retry_count"] = _as_int(metadata.get("retry_count")) + 1
        upsert_video_metadata(updated_metadata)
        return {
            "upload_success": False,
            "upload_verified": False,
            "upload_status": "failed",
            "upload_url": "",
            "run_id": str(metadata.get("run_id", "")).strip(),
        }

    youtube = _build_youtube_client(account)
    youtube.subject = str(metadata.get("subject", "")).strip()
    youtube.script = str(metadata.get("script", "")).strip()
    youtube.metadata = {
        "title": str(metadata.get("title", "")).strip(),
        "description": str(metadata.get("description", "")).strip(),
        "hashtags": _as_string_list(metadata.get("hashtags")),
    }
    youtube.video_path = video_path

    upload_success = bool(youtube.upload_video())
    upload_url = str(getattr(youtube, "uploaded_video_url", "")).strip()
    published_at = _to_iso(_utc_now()) if upload_success and upload_url else ""
    upload_status = "success" if upload_success and upload_url else "failed"

    updated_metadata = dict(metadata)
    updated_metadata["upload_status"] = upload_status
    updated_metadata["uploaded_video_url"] = upload_url
    updated_metadata["published_at"] = published_at
    updated_metadata["last_retry_at"] = _to_iso(_utc_now())
    updated_metadata["retry_count"] = _as_int(metadata.get("retry_count")) + 1
    updated_metadata["visibility_target"] = getattr(youtube, "publish_visibility", "")
    updated_metadata["last_error"] = "" if upload_success else "Retry upload failed"
    upsert_video_metadata(updated_metadata)

    return {
        "upload_success": upload_success,
        "upload_verified": bool(upload_success and upload_url),
        "upload_status": upload_status,
        "upload_url": upload_url,
        "run_id": str(metadata.get("run_id", "")).strip(),
        "visibility_target": getattr(youtube, "publish_visibility", ""),
    }


def _build_youtube_client(account: Mapping[str, object]) -> YouTube:
    youtube = YouTube(
        str(account.get("id", "")).strip(),
        str(account.get("nickname", "")).strip(),
        str(account.get("firefox_profile", "")).strip(),
        str(account.get("niche", "emotional storytelling")).strip(),
        str(account.get("language", "English")).strip(),
    )
    youtube.publish_visibility = get_youtube_publish_visibility()
    return youtube


def _resolve_account(requested_account_id: str) -> Mapping[str, object]:
    accounts = get_accounts("youtube")
    if not accounts:
        raise RuntimeError("No YouTube accounts configured for operator")

    desired_account_id = (
        requested_account_id.strip()
        or get_youtube_operator_account_id()
        or (str(accounts[0].get("id", "")).strip() if len(accounts) == 1 else "")
    )

    if not desired_account_id and len(accounts) > 1:
        raise RuntimeError(
            "Multiple YouTube accounts found. Set youtube_operator_account_id in config.json."
        )

    for account in accounts:
        if str(account.get("id", "")).strip() == desired_account_id:
            return account

    raise RuntimeError(f"YouTube operator account not found: {desired_account_id}")


def _get_retry_candidate() -> Mapping[str, object] | None:
    history = list(load_video_metadata_history())
    resolved_identities = {
        identity
        for metadata in history
        for identity in [_metadata_identity(metadata)]
        if identity
        and (
            str(metadata.get("upload_status", "")).strip() == "success"
            or str(metadata.get("uploaded_video_url", "")).strip()
        )
    }

    for metadata in history:
        upload_status = str(metadata.get("upload_status", "")).strip()
        upload_url = str(metadata.get("uploaded_video_url", "")).strip()
        identity = _metadata_identity(metadata)

        if upload_status == "success" or upload_url:
            continue

        if (
            upload_status in {"pending", "failed", "uploaded_url_pending"}
            and not upload_url
        ):
            if identity and identity in resolved_identities:
                continue
            return _with_run_id(metadata)
    return None


def _bootstrap_state_from_history(
    state: Mapping[str, object],
    now: datetime,
) -> dict[str, object]:
    bootstrapped = dict(state)
    if str(bootstrapped.get("next_upload_due_at", "")).strip():
        return bootstrapped

    for metadata in load_video_metadata_history():
        upload_status = str(metadata.get("upload_status", "")).strip()
        if upload_status != "success":
            continue
        published_at = _parse_datetime(
            str(metadata.get("published_at") or metadata.get("timestamp") or "").strip()
        )
        if published_at is None:
            continue
        bootstrapped["last_successful_upload_at"] = _to_iso(published_at)
        bootstrapped["next_upload_due_at"] = _to_iso(
            published_at + timedelta(hours=get_youtube_operator_upload_interval_hours())
        )
        break

    if not str(bootstrapped.get("next_analytics_sync_due_at", "")).strip():
        bootstrapped["next_analytics_sync_due_at"] = _to_iso(now)
    if not str(bootstrapped.get("next_analysis_due_at", "")).strip():
        bootstrapped["next_analysis_due_at"] = _to_iso(now)
    return bootstrapped


def _state_updates_from_upload_result(
    upload_result: Mapping[str, object],
    now: datetime,
) -> dict[str, object]:
    updates: dict[str, object] = {
        "last_upload_attempt_at": _to_iso(_utc_now()),
        "run_heartbeat_at": _to_iso(_utc_now()),
    }

    upload_status = str(upload_result.get("upload_status", "")).strip()
    run_id = str(upload_result.get("run_id", "")).strip()
    upload_url = str(upload_result.get("upload_url", "")).strip()

    if upload_status == "success" and upload_url:
        updates.update(
            {
                "last_successful_upload_at": _to_iso(now),
                "last_publish_verified_at": _to_iso(now),
                "next_upload_due_at": _to_iso(
                    now + timedelta(hours=get_youtube_operator_upload_interval_hours())
                ),
                "next_retry_at": "",
                "retry_target_run_id": "",
                "consecutive_failures": 0,
                "last_error": "",
                "last_error_step": "",
            }
        )
    else:
        updates.update(
            {
                "next_retry_at": _to_iso(
                    now + timedelta(minutes=get_youtube_operator_retry_delay_minutes())
                ),
                "retry_target_run_id": run_id,
                "last_error": f"Upload status: {upload_status or 'unknown'}",
                "last_error_step": "upload",
            }
        )

    if not str(updates.get("next_analytics_sync_due_at", "")).strip():
        updates["next_analytics_sync_due_at"] = _to_iso(
            now + timedelta(hours=get_youtube_operator_sync_interval_hours())
        )
    if not str(updates.get("next_analysis_due_at", "")).strip():
        updates["next_analysis_due_at"] = _to_iso(
            now + timedelta(hours=get_youtube_operator_analysis_interval_hours())
        )

    return updates


def _lock_is_active(state: Mapping[str, object], now: datetime) -> bool:
    lock_expires_at = _parse_datetime(str(state.get("lock_expires_at", "")).strip())
    active_run_id = str(state.get("active_run_id", "")).strip()
    return bool(active_run_id and lock_expires_at and lock_expires_at > now)


def _is_due(raw_value: object, now: datetime) -> bool:
    due_at = _parse_datetime(str(raw_value).strip())
    if due_at is None:
        return True
    return due_at <= now


def _parse_datetime(value: str) -> datetime | None:
    if not value:
        return None
    normalized = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _to_iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _as_int(value: object) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return 0
    return 0


def _as_string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _metadata_identity(metadata: Mapping[str, object]) -> str:
    video_path = str(metadata.get("video_path", "")).strip()
    run_id = str(metadata.get("run_id", "")).strip()
    timestamp = str(metadata.get("timestamp", "")).strip()
    subject = str(metadata.get("subject", "")).strip()
    title = str(metadata.get("title", "")).strip()

    if video_path:
        return f"video:{video_path}"
    if run_id:
        return f"run:{run_id}"
    if timestamp or title or subject:
        return f"legacy:{timestamp}|{title}|{subject}"
    return ""


def _with_run_id(metadata: Mapping[str, object]) -> dict[str, object]:
    normalized = dict(metadata)
    if str(normalized.get("run_id", "")).strip():
        return normalized

    identity = _metadata_identity(normalized)
    if identity:
        from uuid import uuid5, NAMESPACE_URL

        normalized["run_id"] = str(uuid5(NAMESPACE_URL, identity))
    return normalized
