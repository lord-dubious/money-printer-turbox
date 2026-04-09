import os
import json

from typing import List, Mapping
from uuid import uuid5, NAMESPACE_URL

try:
    from .config import ROOT_DIR
except ImportError:
    from config import ROOT_DIR


def get_cache_path() -> str:
    """
    Gets the path to the cache file.

    Returns:
        path (str): The path to the cache folder
    """
    return os.path.join(ROOT_DIR, ".mp")


def get_afm_cache_path() -> str:
    """
    Gets the path to the Affiliate Marketing cache file.

    Returns:
        path (str): The path to the AFM cache folder
    """
    return os.path.join(get_cache_path(), "afm.json")


def get_twitter_cache_path() -> str:
    """
    Gets the path to the Twitter cache file.

    Returns:
        path (str): The path to the Twitter cache folder
    """
    return os.path.join(get_cache_path(), "twitter.json")


def get_youtube_cache_path() -> str:
    """
    Gets the path to the YouTube cache file.

    Returns:
        path (str): The path to the YouTube cache folder
    """
    return os.path.join(get_cache_path(), "youtube.json")


def get_video_metadata_path() -> str:
    return os.path.join(get_cache_path(), "video_metadata.json")


def get_story_performance_path() -> str:
    return os.path.join(get_cache_path(), "story_performance.json")


def get_analysis_reports_path() -> str:
    return os.path.join(get_cache_path(), "analysis_reports")


def get_topic_benchmarks_path() -> str:
    return os.path.join(get_cache_path(), "topic_benchmarks.json")


def get_youtube_operator_state_path() -> str:
    return os.path.join(get_cache_path(), "youtube_operator_state.json")


TOPIC_BENCHMARK_SCHEMA_VERSION = 1
YOUTUBE_OPERATOR_SCHEMA_VERSION = 1


def _load_json_list(path: str) -> List[dict]:
    if not os.path.exists(path):
        return []

    with open(path, "r", encoding="utf-8") as file:
        parsed = json.load(file)

    if isinstance(parsed, list):
        return [item for item in parsed if isinstance(item, dict)]

    return []


def _write_json_list(path: str, items: List[dict]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as file:
        json.dump(items, file, indent=2)


def _load_json_mapping(path: str) -> dict[str, dict]:
    if not os.path.exists(path):
        return {}

    with open(path, "r", encoding="utf-8") as file:
        parsed = json.load(file)

    if isinstance(parsed, dict):
        return {
            str(key): value
            for key, value in parsed.items()
            if isinstance(key, str) and isinstance(value, dict)
        }

    return {}


def _write_json_mapping(path: str, items: dict[str, dict]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as file:
        json.dump(items, file, indent=2)


def _normalize_topic_benchmark_key(query: str) -> str:
    return " ".join(str(query).strip().lower().split())


class BenchmarkStore:
    def list_benchmarks(self) -> dict[str, dict]:
        raise NotImplementedError

    def get_benchmark(self, query: str) -> dict:
        raise NotImplementedError

    def upsert_benchmark(
        self,
        entry: Mapping[str, object],
        key: str = "query",
    ) -> None:
        raise NotImplementedError


class JsonBenchmarkStore(BenchmarkStore):
    def __init__(self, path: str) -> None:
        self.path = path

    def _load_payload(self) -> dict[str, object]:
        if not os.path.exists(self.path):
            return self._build_payload({})

        try:
            with open(self.path, "r", encoding="utf-8") as file:
                parsed = json.load(file)
        except (OSError, json.JSONDecodeError):
            return self._build_payload({})

        if not isinstance(parsed, dict):
            return self._build_payload({})

        raw_benchmarks = parsed.get("benchmarks")
        if isinstance(raw_benchmarks, dict):
            return self._build_payload(raw_benchmarks, parsed.get("schema_version"))

        legacy_benchmarks = {
            str(key): value
            for key, value in parsed.items()
            if isinstance(key, str) and isinstance(value, dict)
        }
        return self._build_payload(legacy_benchmarks)

    def _build_payload(
        self,
        raw_benchmarks: Mapping[str, object],
        schema_version: object = TOPIC_BENCHMARK_SCHEMA_VERSION,
    ) -> dict[str, object]:
        benchmarks = {
            str(key): dict(value)
            for key, value in raw_benchmarks.items()
            if isinstance(key, str) and isinstance(value, Mapping)
        }
        normalized_version = (
            int(schema_version)
            if isinstance(schema_version, int) and schema_version > 0
            else TOPIC_BENCHMARK_SCHEMA_VERSION
        )
        return {
            "schema_version": normalized_version,
            "benchmarks": benchmarks,
        }

    def _write_payload(self, payload: Mapping[str, object]) -> None:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as file:
            json.dump(dict(payload), file, indent=2)

    def list_benchmarks(self) -> dict[str, dict]:
        payload = self._load_payload()
        raw_benchmarks = payload.get("benchmarks", {})
        if not isinstance(raw_benchmarks, dict):
            return {}
        return {
            str(key): dict(value)
            for key, value in raw_benchmarks.items()
            if isinstance(key, str) and isinstance(value, Mapping)
        }

    def get_benchmark(self, query: str) -> dict:
        normalized_key = _normalize_topic_benchmark_key(query)
        benchmark = self.list_benchmarks().get(normalized_key, {})
        return dict(benchmark) if isinstance(benchmark, Mapping) else {}

    def upsert_benchmark(
        self,
        entry: Mapping[str, object],
        key: str = "query",
    ) -> None:
        if key not in entry:
            raise ValueError(
                f"Benchmark entry must include '{key}' for upsert operations."
            )

        benchmarks = self.list_benchmarks()
        normalized_key = _normalize_topic_benchmark_key(str(entry[key]))
        benchmarks[normalized_key] = dict(entry)
        self._write_payload(self._build_payload(benchmarks))


def get_benchmark_store() -> BenchmarkStore:
    return JsonBenchmarkStore(get_topic_benchmarks_path())


def load_video_metadata_history(limit: int | None = None) -> List[dict]:
    entries = list(reversed(_load_json_list(get_video_metadata_path())))
    if limit is None:
        return entries
    return entries[:limit]


def _video_metadata_identity(entry: Mapping[str, object]) -> str:
    video_path = str(entry.get("video_path", "")).strip()
    run_id = str(entry.get("run_id", "")).strip()
    timestamp = str(entry.get("timestamp", "")).strip()
    subject = str(entry.get("subject", "")).strip()
    title = str(entry.get("title", "")).strip()

    if video_path:
        return f"video:{video_path}"
    if run_id:
        return f"run:{run_id}"
    if timestamp or title or subject:
        seed = "|".join([timestamp, title, subject])
        return f"legacy:{seed}"
    return ""


def _normalize_video_metadata_entry(entry: Mapping[str, object]) -> dict[str, object]:
    normalized = dict(entry)
    if str(normalized.get("run_id", "")).strip():
        return normalized

    identity = _video_metadata_identity(normalized)
    if identity:
        normalized["run_id"] = str(uuid5(NAMESPACE_URL, identity))
    return normalized


def _video_metadata_legacy_matches(
    existing: Mapping[str, object],
    entry: Mapping[str, object],
) -> bool:
    existing_identity = _video_metadata_identity(existing)
    entry_identity = _video_metadata_identity(entry)
    return bool(
        existing_identity and entry_identity and existing_identity == entry_identity
    )


def upsert_video_metadata(entry: dict, key: str = "run_id") -> None:
    normalized_entry = _normalize_video_metadata_entry(entry)

    if key not in normalized_entry:
        raise ValueError(f"Metadata entry must include '{key}' for upsert operations.")

    entries = _load_json_list(get_video_metadata_path())
    updated = False
    for index, existing in enumerate(entries):
        if existing.get(key) == normalized_entry[key] or (
            key == "run_id"
            and _video_metadata_legacy_matches(existing, normalized_entry)
        ):
            entries[index] = normalized_entry
            updated = True
            break

    if not updated:
        entries.append(normalized_entry)

    _write_json_list(get_video_metadata_path(), entries)


def load_story_performance(limit: int | None = None) -> List[dict]:
    entries = list(reversed(_load_json_list(get_story_performance_path())))
    if limit is None:
        return entries
    return entries[:limit]


def merge_story_performance_records(records: List[dict], key: str = "video_id") -> None:
    existing = _load_json_list(get_story_performance_path())
    index_by_key = {
        item.get(key): position
        for position, item in enumerate(existing)
        if isinstance(item, dict) and item.get(key)
    }

    for record in records:
        record_key = record.get(key)
        if not record_key:
            continue
        if record_key in index_by_key:
            existing[index_by_key[record_key]] = record
        else:
            existing.append(record)

    _write_json_list(get_story_performance_path(), existing)


def load_topic_benchmarks() -> dict[str, dict]:
    return get_benchmark_store().list_benchmarks()


def load_topic_benchmark(query: str) -> dict:
    return get_benchmark_store().get_benchmark(query)


def upsert_topic_benchmark(entry: dict, key: str = "query") -> None:
    get_benchmark_store().upsert_benchmark(entry, key=key)


def load_youtube_operator_state() -> dict[str, object]:
    default_state: dict[str, object] = {
        "schema_version": YOUTUBE_OPERATOR_SCHEMA_VERSION,
        "status": "idle",
        "account_uuid": "",
        "active_run_id": "",
        "lock_expires_at": "",
        "run_started_at": "",
        "run_heartbeat_at": "",
        "last_completed_run_at": "",
        "last_successful_upload_at": "",
        "last_upload_attempt_at": "",
        "last_publish_verified_at": "",
        "last_analytics_sync_at": "",
        "last_analysis_report_at": "",
        "next_upload_due_at": "",
        "next_analytics_sync_due_at": "",
        "next_analysis_due_at": "",
        "next_retry_at": "",
        "retry_target_run_id": "",
        "consecutive_failures": 0,
        "last_error": "",
        "last_error_step": "",
    }

    path = get_youtube_operator_state_path()
    if not os.path.exists(path):
        return default_state

    try:
        with open(path, "r", encoding="utf-8") as file:
            parsed = json.load(file)
    except (OSError, json.JSONDecodeError):
        return default_state

    if not isinstance(parsed, dict):
        return default_state

    merged_state = dict(default_state)
    for key, value in parsed.items():
        if key in merged_state:
            merged_state[key] = value

    schema_version = merged_state.get("schema_version")
    if not isinstance(schema_version, int) or schema_version <= 0:
        merged_state["schema_version"] = YOUTUBE_OPERATOR_SCHEMA_VERSION

    failures = merged_state.get("consecutive_failures")
    if not isinstance(failures, int) or failures < 0:
        merged_state["consecutive_failures"] = 0

    return merged_state


def save_youtube_operator_state(state: Mapping[str, object]) -> dict[str, object]:
    merged_state = load_youtube_operator_state()
    merged_state.update(dict(state))
    merged_state["schema_version"] = YOUTUBE_OPERATOR_SCHEMA_VERSION

    path = get_youtube_operator_state_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as file:
        json.dump(merged_state, file, indent=2)

    return merged_state


def get_provider_cache_path(provider: str) -> str:
    """
    Gets the cache path for a supported account provider.

    Args:
        provider (str): The provider name ("twitter" or "youtube")

    Returns:
        path (str): The provider-specific cache path

    Raises:
        ValueError: If the provider is unsupported
    """
    if provider == "twitter":
        return get_twitter_cache_path()
    if provider == "youtube":
        return get_youtube_cache_path()

    raise ValueError(
        f"Unsupported provider '{provider}'. Expected 'twitter' or 'youtube'."
    )


def get_accounts(provider: str) -> List[dict]:
    """
    Gets the accounts from the cache.

    Args:
        provider (str): The provider to get the accounts for

    Returns:
        account (List[dict]): The accounts
    """
    cache_path = get_provider_cache_path(provider)

    if not os.path.exists(cache_path):
        # Create the cache file
        with open(cache_path, "w") as file:
            json.dump({"accounts": []}, file, indent=4)

    with open(cache_path, "r") as file:
        parsed = json.load(file)

        if parsed is None:
            return []

        if "accounts" not in parsed:
            return []

        # Get accounts dictionary
        return parsed["accounts"]


def add_account(provider: str, account: dict) -> None:
    """
    Adds an account to the cache.

    Args:
        provider (str): The provider to add the account to ("twitter" or "youtube")
        account (dict): The account to add

    Returns:
        None
    """
    cache_path = get_provider_cache_path(provider)

    # Get the current accounts
    accounts = get_accounts(provider)

    # Add the new account
    accounts.append(account)

    # Write the new accounts to the cache
    with open(cache_path, "w") as file:
        json.dump({"accounts": accounts}, file, indent=4)


def remove_account(provider: str, account_id: str) -> None:
    """
    Removes an account from the cache.

    Args:
        provider (str): The provider to remove the account from ("twitter" or "youtube")
        account_id (str): The ID of the account to remove

    Returns:
        None
    """
    # Get the current accounts
    accounts = get_accounts(provider)

    # Remove the account
    accounts = [account for account in accounts if account["id"] != account_id]

    # Write the new accounts to the cache
    cache_path = get_provider_cache_path(provider)

    with open(cache_path, "w") as file:
        json.dump({"accounts": accounts}, file, indent=4)


def get_products() -> List[dict]:
    """
    Gets the products from the cache.

    Returns:
        products (List[dict]): The products
    """
    if not os.path.exists(get_afm_cache_path()):
        # Create the cache file
        with open(get_afm_cache_path(), "w") as file:
            json.dump({"products": []}, file, indent=4)

    with open(get_afm_cache_path(), "r") as file:
        parsed = json.load(file)

        # Get the products
        return parsed["products"]


def add_product(product: dict) -> None:
    """
    Adds a product to the cache.

    Args:
        product (dict): The product to add

    Returns:
        None
    """
    # Get the current products
    products = get_products()

    # Add the new product
    products.append(product)

    # Write the new products to the cache
    with open(get_afm_cache_path(), "w") as file:
        json.dump({"products": products}, file, indent=4)


def get_results_cache_path() -> str:
    """
    Gets the path to the results cache file.

    Returns:
        path (str): The path to the results cache folder
    """
    return os.path.join(get_cache_path(), "scraper_results.csv")
