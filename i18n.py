"""Langue des messages, français ou anglais, choisie dans « setup »."""
import json
from pathlib import Path

CONFIG = Path.home() / "Library/Application Support/vlc-refract/config.json"
LANGUAGES = ("fr", "en")

language = "fr"


def load():
    global language
    try:
        saved = json.loads(CONFIG.read_text()).get("language")
    except (OSError, ValueError, AttributeError):
        saved = None
    if saved in LANGUAGES:
        language = saved


def save(chosen):
    global language
    language = chosen
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps({"language": chosen}))


def tr(french, english):
    return french if language == "fr" else english
