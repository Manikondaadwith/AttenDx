"""Server-only settings for the single AttenDx assistant, AMOEBA."""
import os
from dotenv import dotenv_values

DEFAULT_URL = "https://api.groq.com/openai/v1/chat/completions"
SETTINGS = ("AMOEBA_PROVIDER", "AMOEBA_MODEL", "AMOEBA_API_URL", "GROQ_API_KEY")


def configure_from_env():
    from amoeba import configure
    extra_file = os.getenv("ATTENDX_AMOEBA_ENV_FILE", "").strip()
    extra = dotenv_values(extra_file) if extra_file else {}

    def read(name, default=""):
        return (os.getenv(name) or extra.get(name) or default).strip()

    provider = read("AMOEBA_PROVIDER", "groq").lower()
    url = read("AMOEBA_API_URL", DEFAULT_URL)
    model = read("AMOEBA_MODEL")
    key = read("GROQ_API_KEY")
    # AMOEBA's existing transport supports Groq only. Never send the key to an
    # arbitrary URL, including an alternate path or an embedded credential.
    if provider == "groq" and url == DEFAULT_URL and model and key:
        configure(provider, url, key, model)
    else:
        configure("", "", "", "")
