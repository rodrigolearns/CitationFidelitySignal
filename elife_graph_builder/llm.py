"""Model configuration shared by screening, verification and paper analysis."""

from openai import OpenAI

from .config import Config


def create_client(
    provider: str | None = None,
    model: str | None = None,
    api_key: str | None = None,
) -> tuple[str, str, OpenAI]:
    """Resolve exactly one provider. Never fall back to another paid service."""
    provider = provider or Config.LLM_PROVIDER
    if provider == "deepseek":
        key = api_key or Config.DEEPSEEK_API_KEY
        model = model or Config.DEEPSEEK_MODEL
        options = {"base_url": Config.DEEPSEEK_BASE_URL}
    elif provider == "openai":
        key = api_key or Config.OPENAI_API_KEY
        model = model or Config.OPENAI_MODEL
        options = {}
    else:
        raise ValueError("LLM_PROVIDER must be 'deepseek' or 'openai'")
    if not key:
        raise ValueError(f"Set {provider.upper()}_API_KEY in .env to use {provider}.")
    return provider, model, OpenAI(api_key=key, **options)


def completion_options(
    provider: str,
    model: str,
    *,
    max_tokens: int,
    thinking: bool = False,
    temperature: float = 0.0,
) -> dict:
    """Map chat completion parameters to the selected provider's API."""
    if provider == "deepseek":
        options = {
            "max_tokens": max_tokens,
            "extra_body": {"thinking": {"type": "enabled" if thinking else "disabled"}},
        }
        if not thinking:
            options["temperature"] = temperature
        return options
    if provider == "openai":
        options = {"max_completion_tokens": max_tokens}
        if not model.startswith(("gpt-5", "o1", "o3", "o4")):
            options["temperature"] = temperature
        return options
    raise ValueError("LLM_PROVIDER must be 'deepseek' or 'openai'")
