import os
import requests
import ollama

try:
    from .config import (
        get_ollama_base_url,
        ROOT_DIR,
    )
except ImportError:
    from config import (
        get_ollama_base_url,
        ROOT_DIR,
    )

_selected_model: str | None = None


def _load_llm_config() -> dict:
    """Load LLM configuration from config.json."""
    import json

    with open(os.path.join(ROOT_DIR, "config.json"), "r") as file:
        config = json.load(file)
    return config.get("llm", {})


def _ollama_client() -> ollama.Client:
    return ollama.Client(host=get_ollama_base_url())


def list_models() -> list[str]:
    """
    Lists all models available on the configured LLM provider.

    Returns:
        models (list[str]): Sorted list of model names.
    """
    llm_config = _load_llm_config()
    providers = llm_config.get("providers", {})

    # Check if using OpenAI-compatible provider
    default_provider = llm_config.get("default_provider", "ollama")
    if default_provider in providers:
        provider_config = providers[default_provider]
        if provider_config.get("type") == "openai_compatible":
            model = provider_config.get("model", "")
            return [model] if model else []

    # Default to Ollama
    try:
        response = _ollama_client().list()
        models = [m.model for m in response.models if isinstance(m.model, str)]
        return sorted(models)
    except Exception as e:
        print(f"Warning: Could not list Ollama models: {e}")
        return []


def select_model(model: str) -> None:
    """
    Sets the model to use for all subsequent generate_text calls.

    Args:
        model (str): A model name (Ollama or OpenAI-compatible).
    """
    global _selected_model
    _selected_model = model


def get_active_model() -> str | None:
    """
    Returns the currently selected model, or None if none has been selected.
    """
    return _selected_model


def generate_text(prompt: str, model_name: str | None = None) -> str:
    """
    Generates text using the configured LLM provider.
    Supports both Ollama and OpenAI-compatible APIs (Fireworks, OpenAI, etc.).

    Args:
        prompt (str): User prompt
        model_name (str): Optional model name override

    Returns:
        response (str): Generated text
    """
    llm_config = _load_llm_config()
    providers = llm_config.get("providers", {})
    default_provider = llm_config.get("default_provider", "ollama")

    # Get provider config
    if default_provider in providers:
        provider_config = providers[default_provider]
        provider_type = provider_config.get("type", "ollama")

        if provider_type == "openai_compatible":
            return _generate_text_openai_compatible(prompt, model_name, provider_config)

    # Default to Ollama
    return _generate_text_ollama(prompt, model_name)


def _generate_text_ollama(prompt: str, model_name: str | None = None) -> str:
    """Generate text using Ollama."""
    llm_config = _load_llm_config()
    providers = llm_config.get("providers", {})
    ollama_config = providers.get("ollama", {})

    model = model_name or _selected_model or ollama_config.get("model", "")
    if not model:
        raise RuntimeError(
            "No Ollama model configured. Set llm.providers.ollama.model in config.json or call select_model()"
        )

    response = _ollama_client().chat(
        model=model,
        messages=[{"role": "user", "content": prompt}],
    )

    return response["message"]["content"].strip()


def _generate_text_openai_compatible(
    prompt: str,
    model_name: str | None = None,
    provider_config: dict[str, object] | None = None,
) -> str:
    """Generate text using OpenAI-compatible API (Fireworks, OpenAI, etc.)."""
    if not provider_config:
        llm_config = _load_llm_config()
        providers = llm_config.get("providers", {})
        default_provider = llm_config.get("default_provider", "fireworks")
        provider_config = providers.get(default_provider, {})

    provider_settings: dict[str, object] = dict(provider_config or {})

    api_key = provider_settings.get("api_key", "")
    if not api_key:
        raise RuntimeError(
            "OpenAI-compatible API key not configured. "
            "Set llm.providers.<provider>.api_key in config.json"
        )

    base_url = provider_settings.get(
        "base_url", "https://api.fireworks.ai/inference/v1"
    )
    model = (
        model_name
        or _selected_model
        or provider_settings.get("model", "accounts/fireworks/routers/kimi-k2p5-turbo")
    )
    timeout = provider_settings.get("timeout", 120)

    # Remove trailing slash and add endpoint
    base_url = base_url.rstrip("/")
    if "/chat/completions" not in base_url:
        endpoint = f"{base_url}/chat/completions"
    else:
        endpoint = base_url

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.7,
        "max_tokens": 2000,
    }

    try:
        response = requests.post(
            endpoint,
            headers=headers,
            json=payload,
            timeout=timeout,
        )
        response.raise_for_status()
        data = response.json()

        if "choices" in data and len(data["choices"]) > 0:
            return data["choices"][0]["message"]["content"].strip()
        else:
            raise RuntimeError(f"Unexpected response format: {data}")

    except requests.exceptions.RequestException as e:
        raise RuntimeError(f"OpenAI-compatible API request failed: {e}")
