#!/usr/bin/env python3
"""Envoie à Refract ce que VLC lit sur ce Mac."""
import argparse
import getpass
import json
import logging
import logging.handlers
import os
import plistlib
import subprocess
import sys
import time
import uuid
from pathlib import Path

import services
from names import identify, is_video

POLL_SECONDS = 10
WATCHED_AT = 0.90
MIN_DURATION = 300          # plus court : bande-annonce ou extrait
MIN_PLAYED_PROGRESS = 60    # un coup d'œil ne doit pas écraser la reprise de la télé
MIN_PLAYED_WATCHED = 120    # sauter à la fin ne vaut pas « vu »
STALE_PROGRESS = 6 * 3600

LABEL = "fr.media2803.vlc-refract"
SUPPORT = Path.home() / "Library/Application Support/vlc-refract"
QUEUE = SUPPORT / "pending.json"
LOG = Path.home() / "Library/Logs/vlc-refract.log"
PLIST = Path.home() / f"Library/LaunchAgents/{LABEL}.plist"

log = logging.getLogger("vlc-refract")


class Session:
    """Suit un fichier en cours de lecture et dit quoi envoyer."""

    def __init__(self):
        self.item = None
        self.played = 0.0
        self.watched = False
        self.sent_position = None
        self.seen = 0.0

    def update(self, item, now):
        """item est la réponse de VLC, ou None. Rend la liste des envois à faire."""
        events = []
        if self.item and (item is None or item["key"] != self.item["key"]):
            events += self._progress(self.item, now)
            self.__init__()
        if item is None or item["duration"] < MIN_DURATION or not is_video(item["name"]):
            return events
        previous = self.item
        if previous and previous["state"] == "playing":
            # Seul le temps réellement lu compte, pas les sauts.
            moved = item["position"] - previous["position"]
            if 0 < moved <= (now - self.seen) * 4 + 5:
                self.played += min(moved, now - self.seen)
        self.item, self.seen = item, now
        ended = item["position"] >= item["duration"] * WATCHED_AT
        if ended and not self.watched and self.played >= MIN_PLAYED_WATCHED:
            self.watched = True
            events.append(self._event("watched", item, now))
        elif previous and previous["state"] == "playing" and item["state"] == "paused":
            events += self._progress(item, now)
        return events

    def _progress(self, item, now):
        position = int(item["position"])
        if (self.watched or self.played < MIN_PLAYED_PROGRESS or position == self.sent_position
                or position >= item["duration"] * WATCHED_AT):
            return []
        self.sent_position = position
        return [self._event("progress", item, now)]

    def _event(self, kind, item, now):
        media = identify(item["folder"], item["name"])
        return {
            "id": str(uuid.uuid4()), "kind": kind, "at": now, "file": item["name"],
            "title": media.title, "year": media.year, "season": media.season, "episode": media.episode,
            "position": int(item["position"]), "duration": int(item["duration"]),
        }


def media_of(event):
    from names import MediaName
    return MediaName(event["title"], event["year"], event["season"], event["episode"])


def deliver(event, refract, tmdb_key):
    """Vrai si l'envoi est terminé (réussi ou abandonné)."""
    media = media_of(event)
    if event["kind"] == "progress" and time.time() - event["at"] > STALE_PROGRESS:
        log.info("Position trop ancienne, abandonnée : %s", media)
        return True
    try:
        tmdb = services.tmdb_id(media, tmdb_key)
        identifier = refract.identifier(tmdb, media.is_series) if tmdb else None
        if not identifier:
            log.warning("Titre non reconnu, rien envoyé : %s (fichier « %s »)", media, event["file"])
            return True
        refract.send(event, identifier)
    except services.Rejected as error:
        log.error("Envoi abandonné pour %s : %s", media, error)
        return True
    except services.Retry as error:
        log.warning("Envoi reporté pour %s : %s", media, error)
        return False
    log.info("Envoyé : %s, %s", media, "vu" if event["kind"] == "watched" else f"reprise à {event['position']} s")
    return True


def enqueue(queue, event):
    """Une nouvelle position, ou un « vu », remplace la position en attente du même titre."""
    same = lambda other: all(other[k] == event[k] for k in ("title", "year", "season", "episode"))
    queue[:] = [e for e in queue if not (e["kind"] == "progress" and same(e))]
    queue.append(event)


def load_queue():
    try:
        return json.loads(QUEUE.read_text())
    except (OSError, ValueError):
        return []


def save_queue(queue):
    SUPPORT.mkdir(parents=True, exist_ok=True)
    temporary = QUEUE.with_suffix(".tmp")
    temporary.write_text(json.dumps(queue))
    temporary.replace(QUEUE)


def run(dry_run, port, interval):
    password = services.secret("vlc")
    refract_key = services.secret("refract")
    tmdb_key = services.secret("tmdb")
    if not password or not (dry_run or (refract_key and tmdb_key)):
        sys.exit("Clés manquantes. Lancez d'abord : python3 vlc_refract.py setup")
    vlc = services.Vlc(password, port)
    refract = services.Refract(refract_key)
    session, queue = Session(), [] if dry_run else load_queue()
    next_try, refused = 0.0, False
    log.info("En veille, en attente de VLC%s", " (essai à blanc)" if dry_run else "")
    while True:
        try:
            item = vlc.now_playing()
            refused = False
        except services.Rejected as error:
            if not refused:
                log.error("%s. Relancez « setup ».", error)
            item, refused = None, True
        now = time.time()
        events = session.update(item, now)
        for event in events:
            if dry_run:
                log.info("À blanc, %s : %s", event["kind"], describe(event, tmdb_key))
            else:
                enqueue(queue, event)
                next_try = 0.0
        if events and not dry_run:
            save_queue(queue)
        if queue and now >= next_try:
            while queue and deliver(queue[0], refract, tmdb_key):
                queue.pop(0)
                save_queue(queue)
            next_try = now + 60
        time.sleep(interval)


def describe(event, tmdb_key):
    media = media_of(event)
    where = f"{media}, {event['position']} s sur {event['duration']} s"
    if not tmdb_key:
        return f"{where} (pas de clé TMDB, titre non vérifié)"
    try:
        tmdb = services.tmdb_id(media, tmdb_key)
    except (services.Retry, services.Rejected) as error:
        return f"{where} ({error})"
    return f"{where}, TMDB {tmdb}" if tmdb else f"{where}, non reconnu"


def identify_files(paths):
    """Montre comment des fichiers seraient reconnus, sans rien envoyer à Refract."""
    tmdb_key = services.secret("tmdb")
    for given in paths:
        path = Path(given).expanduser().resolve()
        media = identify(str(path.parent), path.name)
        found = ""
        if tmdb_key:
            try:
                tmdb = services.tmdb_id(media, tmdb_key)
                found = f" -> TMDB {tmdb}" if tmdb else " -> non reconnu"
            except (services.Retry, services.Rejected) as error:
                found = f" -> {error}"
        print(f"{path.name} : {media}{found}")


STEPS = (
    ("vlc", "Mot de passe de l'interface web de VLC", """
1. Dans VLC : Réglages, « Tout afficher », Interface, Interfaces principales, cochez « Web ».
2. Dessous, dans Lua, choisissez un mot de passe (Lua HTTP).
3. Enregistrez, puis quittez et rouvrez VLC."""),
    ("refract", "Clé personnelle Refract (rfk_…)", """
1. Dans Refract : Integrations, « Access and connected apps ».
2. Créez une clé avec les droits profile:read, library:read et history:write.
3. Copiez-la : elle ne s'affiche qu'une fois."""),
    ("tmdb", "Clé API TMDB ou jeton de lecture", """
1. Créez un compte gratuit sur https://www.themoviedb.org
2. Ouvrez https://www.themoviedb.org/settings/api et demandez une clé.
3. Copiez la « clé API » ou le « jeton d'accès en lecture »."""),
)


def setup(port):
    print("Les valeurs saisies ne s'affichent pas. Entrée seule : garder la valeur actuelle, ou passer.")
    for account, label, help_text in STEPS:
        current = services.secret(account)
        print(f"\n{label}{' (déjà enregistré)' if current else ''}{help_text}")
        while True:
            value = getpass.getpass("> ").strip()
            if not value:
                break
            valid, message = services.check(account, value, port)
            print(f"  {message}")
            if valid is not False:
                services.store_secret(account, value)
                print("  enregistré dans le trousseau")
                break
    missing = [label for account, label, _ in STEPS if not services.secret(account)]
    if missing:
        print("\nIl manque encore : " + ", ".join(missing))
    else:
        print("\nTout est prêt. Essai sans rien envoyer : python3 vlc_refract.py run --dry-run")


def launchctl(*arguments, check=True):
    subprocess.run(["/bin/launchctl", *arguments], check=check, capture_output=not check)


def install():
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    PLIST.write_bytes(plistlib.dumps({
        "Label": LABEL,
        "ProgramArguments": [sys.executable, str(Path(__file__).resolve()), "run"],
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "ThrottleInterval": 60,
        "ProcessType": "Background",
    }))
    domain = f"gui/{os.getuid()}"
    launchctl("bootout", f"{domain}/{LABEL}", check=False)
    launchctl("bootstrap", domain, str(PLIST))
    print(f"Démarrage automatique installé. Journal : {LOG}")


def uninstall():
    launchctl("bootout", f"gui/{os.getuid()}/{LABEL}", check=False)
    PLIST.unlink(missing_ok=True)
    print("Démarrage automatique retiré.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (("setup", "enregistrer les clés"), ("install", "démarrer avec la session"),
                       ("uninstall", "retirer le démarrage automatique")):
        command = commands.add_parser(name, help=text)
        if name == "setup":
            command.add_argument("--port", type=int, default=8080)
    runner = commands.add_parser("run", help="suivre VLC")
    runner.add_argument("--dry-run", action="store_true", help="ne rien envoyer à Refract")
    runner.add_argument("--port", type=int, default=8080)
    runner.add_argument("--interval", type=float, default=POLL_SECONDS)
    checker = commands.add_parser("identify", help="tester la reconnaissance de fichiers")
    checker.add_argument("files", nargs="+")
    options = parser.parse_args()

    LOG.parent.mkdir(parents=True, exist_ok=True)
    handlers = [logging.handlers.RotatingFileHandler(LOG, maxBytes=500_000, backupCount=1)]
    if sys.stderr.isatty() or os.environ.get("VLC_REFRACT_CONSOLE"):
        handlers = [logging.StreamHandler()]
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", handlers=handlers)

    if options.command == "run":
        try:
            run(options.dry_run, options.port, options.interval)
        except KeyboardInterrupt:
            pass
    elif options.command == "identify":
        identify_files(options.files)
    elif options.command == "setup":
        setup(options.port)
    else:
        {"install": install, "uninstall": uninstall}[options.command]()


if __name__ == "__main__":
    main()
