"""Numéro de version et avis de mise à jour. Rien n'est installé sans la commande « update »."""
import json
import logging
import re
import subprocess
import urllib.request
from pathlib import Path

import i18n
from i18n import tr

VERSION = "1.0.1"
REPOSITORY = "2803media/vlc-refract"
LATEST = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
STATE = Path.home() / "Library/Application Support/vlc-refract/update.json"
EVERY = 24 * 3600

log = logging.getLogger("vlc-refract")


def number(tag):
    """(1, 2, 0) pour « v1.2.0 », None pour toute autre forme."""
    found = re.fullmatch(r"v?(\d{1,4})\.(\d{1,4})\.(\d{1,4})", str(tag).strip())
    return tuple(map(int, found.groups())) if found else None


def latest():
    request = urllib.request.Request(LATEST, headers={"User-Agent": f"vlc-refract/{VERSION}",
                                                      "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(request, timeout=5) as answer:
        return number(json.load(answer).get("tag_name"))


def notify(message):
    # Le texte passe en argument, il n'est jamais interprété comme du script.
    subprocess.run(["/usr/bin/osascript", "-e", "on run argv",
                    "-e", 'display notification (item 1 of argv) with title "VLC for Refract"',
                    "-e", "end run", message], capture_output=True)


def check(now):
    """Une fois par jour au plus. N'avertit qu'une fois par version."""
    try:
        state = json.loads(STATE.read_text())
    except (OSError, ValueError):
        state = {}
    if not i18n.setting("check_updates", True) or now - state.get("checked", 0) < EVERY:
        return
    state["checked"] = now
    try:
        found = latest()
    except (OSError, ValueError, AttributeError):
        found = None      # hors ligne, ou aucune version publiée : on réessaie demain
    if found and found > number(VERSION):
        name = ".".join(map(str, found))
        if state.get("notified") != name:
            message = tr(f"La version {name} est disponible. Lancez : python3 vlc_refract.py update",
                         f"Version {name} is available. Run: python3 vlc_refract.py update")
            log.info(message)
            notify(message)
            state["notified"] = name
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state))
