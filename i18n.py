"""Réglages, et langue des messages, français ou anglais, choisie dans « setup »."""
import json
from pathlib import Path

CONFIG = Path.home() / "Library/Application Support/vlc-refract/config.json"
LANGUAGES = ("fr", "en")

language = "fr"


def _saved():
    try:
        saved = json.loads(CONFIG.read_text())
    except (OSError, ValueError):
        return {}
    return saved if isinstance(saved, dict) else {}


def setting(name, default=None):
    return _saved().get(name, default)


def store(name, value):
    """Change un réglage sans perdre les autres."""
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps({**_saved(), name: value}))


def load():
    global language
    saved = setting("language")
    if saved in LANGUAGES:
        language = saved


def save(chosen):
    global language
    language = chosen
    store("language", chosen)


def tr(french, english):
    return french if language == "fr" else english
