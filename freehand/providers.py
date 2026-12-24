"""The services Freehand can think with, and how to reach them. Any other OpenAI-style service can be added by address."""
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit

from .config import CLOUDFLARE_USER, DEEPSEEK_MODEL, DEEPSEEK_USER, KEYRING_USER, OPENROUTER_USER, Settings, get_api_key, get_deepseek_key

WORDS = "Freehand reads your screen on this PC and sends only the words on it, never pictures. "


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    about: str
    privacy: str
    kind: str = "api"  # "api" speaks the OpenAI chat format; the others have their own code
    base: str = ""
    key_user: str = ""
    key_from: str = ""
    model: str = ""  # used until the user picks one


def _api(id: str, name: str, base: str, key_from: str, about: str = "", privacy: str = "", model: str = "", key_user: str = "") -> Provider:
    return Provider(id, name, about or f"Uses your own {name} account.", WORDS + (privacy or f"They go to {name}, under its own privacy terms."),
                    "api", base, key_user or f"{id}-api-key", key_from, model)


PROVIDERS = [
    _api("deepseek", "DeepSeek", "https://api.deepseek.com", "platform.deepseek.com", "Quick and low cost. You pay for what you use.",
         "They go to DeepSeek, which stores data in China.", DEEPSEEK_MODEL, DEEPSEEK_USER),
    Provider("claude", "Claude", "Sees your screen, so it also understands pictures and icons.",
             "Pictures of your main screen and your words go to Anthropic while a task runs.", "claude", key_user=KEYRING_USER,
             key_from="platform.claude.com"),
    _api("openai", "OpenAI", "https://api.openai.com/v1", "platform.openai.com"),
    _api("gemini", "Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai", "aistudio.google.com",
         privacy="They go to Google. On its free plan, Google uses them to improve its products."),
    _api("openrouter", "OpenRouter", "https://openrouter.ai/api/v1", "openrouter.ai/keys",
         "One key for many models. Leave the model empty to use its free ones, 50 steps a day.",
         "They go through OpenRouter, only to companies listed as not keeping them.", key_user=OPENROUTER_USER),
    _api("groq", "Groq", "https://api.groq.com/openai/v1", "console.groq.com"),
    _api("mistral", "Mistral", "https://api.mistral.ai/v1", "console.mistral.ai"),
    _api("xai", "xAI Grok", "https://api.x.ai/v1", "console.x.ai"),
    _api("together", "Together AI", "https://api.together.ai/v1", "api.together.ai"),
    _api("fireworks", "Fireworks AI", "https://api.fireworks.ai/inference/v1", "fireworks.ai"),
    _api("cerebras", "Cerebras", "https://api.cerebras.ai/v1", "cloud.cerebras.ai"),
    Provider("cloudflare", "Cloudflare", "Your own worker, with a free daily allowance. Setup steps are in the README.",
             WORDS + "They go to your own Cloudflare worker. Cloudflare says it does not keep them or train on them.", "cloudflare",
             key_user=CLOUDFLARE_USER, key_from="the API_KEY secret you set on the worker"),
    Provider("local", "On this PC", "A free model through Ollama. Works without internet, and uses your graphics card.",
             "Nothing leaves this PC.", "local"),
    Provider("free", "Free online", "No key and no account. Slower, and makes more mistakes.",
             "Pictures and words from your screen go to several free AI companies, which may keep them and train on them. "
             "Close anything private first.", "free"),
    Provider("custom", "Another service", "Any service that uses the OpenAI chat format, such as LM Studio on this PC or a company server.",
             WORDS + "They go to the address you enter.", "api"),
]
BY_ID = {p.id: p for p in PROVIDERS}


def valid_base(url: str) -> bool:
    """https anywhere; plain http only on this PC, because the key and your screen's words travel with every request."""
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        return False
    return bool(host) and not parts.username and not parts.query and (
        parts.scheme == "https" or (parts.scheme == "http" and host in ("localhost", "127.0.0.1", "::1")))


def base_url(s: Settings, p: Provider) -> str:
    return (s.custom_url if p.id == "custom" else p.base).strip().rstrip("/").removesuffix("/chat/completions")


def key_user(s: Settings, p: Provider) -> str:
    """A key for another service belongs to its address, so changing the address never sends it somewhere else."""
    return f"custom-api-key:{urlsplit(base_url(s, p)).netloc.lower()}" if p.id == "custom" else p.key_user


def key_for(s: Settings, p: Provider) -> str | None:
    if p.id == "custom" and not valid_base(base_url(s, p)):
        return None
    return get_deepseek_key() if p.id == "deepseek" else get_api_key(key_user(s, p)) if key_user(s, p) else None


def model_for(s: Settings, p: Provider) -> str:
    return str(s.models.get(p.id) or p.model)
