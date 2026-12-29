#!/usr/bin/env python3
"""Envoie à Refract ce que VLC lit sur ce Mac."""
import argparse
import getpass
import json
import logging
import logging.handlers
import os
import plistlib
import re
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

import i18n
import services
import updates
from i18n import tr
from names import identify, is_video

POLL_SECONDS = 10
WATCHED_AT = 0.90
MIN_DURATION = 300          # plus court : bande-annonce ou extrait
MIN_PLAYED_PROGRESS = 60    # un coup d'œil ne doit pas écraser la reprise de la télé
MIN_PLAYED_WATCHED = 120    # sauter à la fin ne vaut pas « vu »
STALE_PROGRESS = 6 * 3600
RESUME_GAP = 30             # un écart plus petit ne vaut pas un saut
REFUSED_RETRY = 3600        # une clé refusée ne redevient pas bonne d'elle-même
MARKED_FOR = 30 * 86400     # au-delà, revoir la fin d'un film est un nouveau visionnage
CLOCK_MARGIN = 60           # la dernière position envoyée par ce Mac n'est pas « plus récente »

LABEL = "fr.media2803.vlc-refract"
SUPPORT = Path.home() / "Library/Application Support/vlc-refract"
QUEUE = SUPPORT / "pending.json"
SEEN = SUPPORT / "seen.json"
MARKED = SUPPORT / "marked.json"
LOG = Path.home() / "Library/Logs/vlc-refract.log"
PLIST = Path.home() / f"Library/LaunchAgents/{LABEL}.plist"

log = logging.getLogger("vlc-refract")


class Session:
    """Suit un fichier en cours de lecture et dit quoi envoyer."""

    def __init__(self):
        self.item = None
        self.played = 0.0
        self.played_before_end = 0.0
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
                if previous["position"] < previous["duration"] * WATCHED_AT:
                    self.played_before_end += min(moved, now - self.seen)
        self.item, self.seen = item, now
        ended = item["position"] >= item["duration"] * WATCHED_AT
        if ended and not self.watched and self.played >= MIN_PLAYED_WATCHED:
            self.watched = True
            events.append(self._event("watched", item, now))
        elif previous and previous["state"] == "playing" and item["state"] == "paused":
            events += self._progress(item, now)
        return events

    def held_back(self):
        """Pourquoi une pause n'envoie rien, pour le dire à l'écran."""
        item = self.item
        if self.watched:
            return tr("déjà marqué « vu »", "already marked as watched")
        if item["position"] >= item["duration"] * WATCHED_AT:
            return tr(f"au-delà de 90 %, « vu » demande {MIN_PLAYED_WATCHED} s de lecture suivie",
                      f"past 90%, watched needs {MIN_PLAYED_WATCHED} s of actual playback")
        if self.played < MIN_PLAYED_PROGRESS:
            return tr(f"moins de {MIN_PLAYED_PROGRESS} s de lecture suivie",
                      f"less than {MIN_PLAYED_PROGRESS} s of actual playback")
        return tr("position déjà envoyée", "position already sent")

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
            "only_end": self.played_before_end < MIN_PLAYED_PROGRESS,
        }


def media_of(event):
    from names import MediaName
    return MediaName(event["title"], event["year"], event["season"], event["episode"])


def deliver(event, refract, tmdb_key):
    """Vrai si l'envoi est terminé (réussi ou abandonné)."""
    media = media_of(event)
    if event["kind"] == "progress" and time.time() - event["at"] > STALE_PROGRESS:
        log.info(tr("Position trop ancienne, abandonnée : %s", "Position too old, dropped: %s"), media)
        return True
    try:
        tmdb = services.tmdb_id(media, tmdb_key)
        identifier = refract.identifier(tmdb, media.is_series) if tmdb else None
        if not identifier:
            log.warning(tr("Titre non reconnu, rien envoyé : %s (fichier « %s »)",
                           "Title not recognised, nothing sent: %s (file \"%s\")"), media, event["file"])
            return True
        refract.send(event, identifier)
    except services.Rejected as error:
        log.error(tr("Envoi abandonné pour %s : %s", "Gave up sending %s: %s"), media, error)
        return True
    except services.KeyRefused:
        raise
    except services.Retry as error:
        log.warning(tr("Envoi reporté pour %s : %s", "Will retry %s: %s"), media, error)
        return False
    what = tr("vu", "watched") if event["kind"] == "watched" else tr("reprise à", "resume at") + f" {event['position']} s"
    log.info(tr("Envoyé : %s, %s", "Sent: %s, %s"), media, what)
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


def title_key(media):
    return f"{media.title.lower()}|{media.year}|{media.season}|{media.episode}"


def already_counted(event, marked):
    """La fin d'un film déjà marqué « vu » par ce Mac : la renvoyer compterait un second visionnage."""
    return (event["kind"] == "watched" and event["season"] is None and event["only_end"]
            and event["at"] - marked.get(title_key(media_of(event)), float("-inf")) < MARKED_FOR)


def load_times(path):
    """Un instant par titre : la dernière lecture (SEEN) ou le dernier « vu » envoyé (MARKED) sur ce Mac."""
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def save_times(path, times):
    SUPPORT.mkdir(parents=True, exist_ok=True)
    recent = dict(sorted(times.items(), key=lambda entry: entry[1])[-500:])
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(recent))
    temporary.replace(path)


def resume_point(item, found, last_seen):
    """Où placer VLC d'après Refract, ou None pour ne pas bouger."""
    if not found:
        return None
    position, updated = found
    if updated <= last_seen + CLOCK_MARGIN or abs(position - item["position"]) <= RESUME_GAP:
        return None
    if position >= item["duration"] * WATCHED_AT:
        return None
    return int(position)


def resume(vlc, refract, tmdb_key, item, media, last_seen, dry_run):
    try:
        tmdb = services.tmdb_id(media, tmdb_key)
        found = refract.resume(tmdb, media.season, media.episode) if tmdb else None
        position = resume_point(item, found, last_seen)
        if position is None:
            return
        where = f"{position // 60}:{position % 60:02d}"
        if dry_run:
            log.info(tr("À blanc, reprise depuis Refract à %s : %s", "Dry run, would resume from Refract at %s: %s"),
                     where, media)
            return
        vlc.seek(position)
        log.info(tr("Reprise depuis Refract à %s : %s", "Resumed from Refract at %s: %s"), where, media)
    except (services.Retry, services.Rejected, OSError, ValueError) as error:
        log.warning(tr("Reprise impossible pour %s : %s", "Could not resume %s: %s"), media, error)


def vlc_is_open():
    return subprocess.run(["/usr/bin/pgrep", "-x", "VLC"], capture_output=True).returncode == 0


def run(dry_run, port, interval):
    password = services.secret("vlc")
    refract_key = services.secret("refract")
    tmdb_key = services.secret("tmdb")
    if not password or not (dry_run or (refract_key and tmdb_key)):
        sys.exit(tr("Clés manquantes. Lancez d'abord : ", "Missing keys. Run first: ") + "python3 vlc_refract.py setup")
    vlc = services.Vlc(password, port)
    refract = services.Refract(refract_key)
    session, queue = Session(), [] if dry_run else load_queue()
    next_try, refused, unreachable, key_refused = 0.0, False, 0, False
    seen, marked = load_times(SEEN), load_times(MARKED)
    log.info(tr("En veille, en attente de VLC", "Waiting for VLC") + (tr(" (essai à blanc)", " (dry run)") if dry_run else ""))
    while True:
        try:
            item = vlc.now_playing()
            refused = False
        except services.Rejected as error:
            if not refused:
                log.error(tr("%s. Relancez « setup ».", "%s. Run \"setup\" again."), error)
            item, refused = None, True
        if not vlc.reachable and vlc_is_open():
            unreachable += 1
            # Attendre le troisième essai : VLC reste « ouvert » un instant quand on le quitte.
            if unreachable == 3:
                log.warning(tr("VLC est ouvert mais son interface web ne répond pas sur le port %s. "
                               "Cochez « Web » dans ses réglages puis relancez VLC.",
                               "VLC is open but its web interface does not answer on port %s. "
                               "Tick \"Web\" in its settings, then restart VLC."), port)
        else:
            unreachable = 0
        now = time.time()
        before = session.item
        events = session.update(item, now)
        current = session.item
        if current:
            media = identify(current["folder"], current["name"])
            if not before or before["key"] != current["key"]:
                log.info(tr("Lecture suivie : %s, à %s s sur %s s", "Following: %s, at %s s of %s s"),
                         media, int(current["position"]), int(current["duration"]))
                # Une position de ce Mac encore en attente est plus récente que celle de Refract.
                pending = any(title_key(media_of(e)) == title_key(media) for e in queue)
                if refract_key and tmdb_key and not pending:
                    resume(vlc, refract, tmdb_key, current, media, seen.get(title_key(media), 0), dry_run)
            elif before["state"] == "playing" and current["state"] == "paused" and not events:
                log.info(tr("Pause, rien à envoyer : %s", "Paused, nothing to send: %s"), session.held_back())
            if not dry_run:
                seen[title_key(media)] = now
                save_times(SEEN, seen)
        for event in events:
            if already_counted(event, marked):
                log.info(tr("Fin d'un film déjà marqué « vu », rien envoyé : %s",
                            "End of a film already marked as watched, nothing sent: %s"), media_of(event))
            elif dry_run:
                log.info(tr("À blanc, %s : %s", "Dry run, %s: %s"), event["kind"], describe(event, tmdb_key))
            else:
                enqueue(queue, event)
                next_try = 0.0
                if event["kind"] == "watched":
                    marked[title_key(media_of(event))] = now
                    save_times(MARKED, marked)
        if events and not dry_run:
            save_queue(queue)
        if key_refused:
            keys = services.secret("refract"), services.secret("tmdb")
            if all(keys) and keys != (refract_key, tmdb_key):
                refract_key, tmdb_key = keys
                refract = services.Refract(refract_key)
                next_try, key_refused = 0.0, False
        if queue and now >= next_try:
            next_try = now + 60
            try:
                while queue and deliver(queue[0], refract, tmdb_key):
                    queue.pop(0)
                    save_queue(queue)
                    key_refused = False
            except services.KeyRefused as error:
                next_try = now + REFUSED_RETRY
                if not key_refused:
                    message = f"{error}. " + tr("Envois gardés : relancez « setup » pour changer la clé.",
                                                "Nothing is lost: run \"setup\" again to change the key.")
                    log.error(message)
                    updates.notify(message)
                key_refused = True
        if not dry_run:
            updates.check(now)
        time.sleep(interval)


def describe(event, tmdb_key):
    media = media_of(event)
    where = f"{media}, {event['position']} s " + tr("sur", "of") + f" {event['duration']} s"
    if not tmdb_key:
        return f"{where} " + tr("(pas de clé TMDB, titre non vérifié)", "(no TMDB key, title not checked)")
    try:
        tmdb = services.tmdb_id(media, tmdb_key)
    except (services.Retry, services.Rejected) as error:
        return f"{where} ({error})"
    return f"{where}, TMDB {tmdb}" if tmdb else f"{where}, " + tr("non reconnu", "not recognised")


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
                found = f" -> TMDB {tmdb}" if tmdb else " -> " + tr("non reconnu", "not recognised")
            except (services.Retry, services.Rejected) as error:
                found = f" -> {error}"
        print(f"{path.name} : {media}{found}")


def steps():
    return (
        ("vlc", tr("Mot de passe de l'interface web de VLC", "VLC web interface password"), tr("""
1. Dans VLC : Réglages, « Tout afficher », Interface, Interfaces principales, cochez « Web ».
2. Dessous, dans Lua, choisissez un mot de passe (Lua HTTP).
3. Enregistrez, puis quittez et rouvrez VLC.""", """
1. In VLC: Preferences, "Show All", Interface, Main interfaces, tick "Web".
2. Below it, under Lua, choose a password (Lua HTTP).
3. Save, then quit and reopen VLC.""")),
        ("refract", tr("Clé personnelle Refract (rfk_…)", "Refract personal key (rfk_…)"), tr("""
1. Dans Refract : Paramètres, Connexions, Clés personnelles, « Créer une clé ».
2. Nom : VLC for Refract
3. Activez seulement ces autorisations :
     [x] Voir ta bibliothèque et le statut de chaque titre
     [ ] Ajouter, retirer et déplacer des titres (à DÉSACTIVER)
     [x] Voir ce que tu as regardé et quand
     [x] Marquer des épisodes et des films comme vus
     [x] Voir ton profil public
     [ ] Notes et listes (les quatre autres)
4. Copiez la clé : elle ne s'affiche qu'une fois.""", """
1. In Refract: Settings, Connections, Personal keys, "Create a key".
2. Name: VLC for Refract
3. Turn on these permissions only:
     [x] See your library and the status of each title
     [ ] Add, remove and move titles in your library (turn it OFF)
     [x] See what you watched and when
     [x] Mark episodes and movies as watched
     [x] See your public profile
     [ ] Ratings and lists (the other four)
4. Copy the key: it is shown only once.""")),
        ("tmdb", tr("Clé API TMDB ou jeton de lecture", "TMDB API key or read access token"), tr("""
1. Créez un compte gratuit sur https://www.themoviedb.org
2. Ouvrez https://www.themoviedb.org/settings/api et demandez une clé.
3. Copiez la « clé API » ou le « jeton d'accès en lecture ».""", """
1. Create a free account on https://www.themoviedb.org
2. Open https://www.themoviedb.org/settings/api and request a key.
3. Copy the "API Key" or the "API Read Access Token".""")),
    )


def choose_language():
    while True:
        answer = input(f"Langue / Language [fr/en] ({i18n.language}) : ").strip().lower() or i18n.language
        if answer in i18n.LANGUAGES:
            i18n.save(answer)
            return


def setup(port):
    choose_language()
    print(tr("Les valeurs saisies ne s'affichent pas. Entrée seule : garder la valeur actuelle, ou passer.",
             "What you type is hidden. Press Enter alone to keep the current value, or to skip."))
    for account, label, help_text in steps():
        current = services.secret(account)
        saved = tr(" (déjà enregistré)", " (already saved)") if current else ""
        print(f"\n{label}{saved}{help_text}")
        while True:
            value = getpass.getpass("> ").strip()
            if not value:
                break
            valid, message = services.check(account, value, port)
            print(f"  {message}")
            if valid is not False:
                services.store_secret(account, value)
                print(tr("  enregistré dans le trousseau", "  saved in the Keychain"))
                break
    missing = [label for account, label, _ in steps() if not services.secret(account)]
    if missing:
        print(tr("\nIl manque encore : ", "\nStill missing: ") + ", ".join(missing))
    else:
        print(tr("\nTout est prêt. Essai sans rien envoyer : ", "\nAll set. Try it without sending anything: ")
              + "python3 vlc_refract.py run --dry-run")


def update():
    """Récupère la dernière version du dépôt cloné, puis réinstalle la copie en arrière-plan."""
    folder = Path(__file__).resolve().parent
    if not (folder / ".git").is_dir():
        sys.exit(tr("Ce dossier ne vient pas de « git clone ». Téléchargez la dernière version sur ",
                    "This folder was not made with \"git clone\". Download the latest version from ")
                 + f"https://github.com/{updates.REPOSITORY}/releases")
    if subprocess.run(["git", "-C", str(folder), "pull", "--ff-only"]).returncode != 0:
        sys.exit(tr("La mise à jour a échoué, rien n'a été réinstallé.",
                    "The update failed, nothing was reinstalled."))
    if PLIST.exists():
        # Un nouveau processus, pour installer le code qui vient d'arriver.
        sys.exit(subprocess.run([sys.executable, str(folder / "vlc_refract.py"), "install"]).returncode)


def launchctl(*arguments, check=True, verify=False):
    subprocess.run(["/bin/launchctl", *arguments], check=check or verify, capture_output=not check)


def install():
    # macOS peut interdire à une tâche de fond de lire « Documents » : on en exécute une copie.
    application = SUPPORT / "app"
    application.mkdir(parents=True, exist_ok=True)
    for source in ("vlc_refract.py", "services.py", "names.py", "i18n.py", "updates.py"):
        shutil.copyfile(Path(__file__).resolve().with_name(source), application / source)
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    PLIST.write_bytes(plistlib.dumps({
        "Label": LABEL,
        # « python3 » du PATH survit aux mises à jour, contrairement au chemin versionné.
        "ProgramArguments": [shutil.which("python3") or sys.executable, str(application / "vlc_refract.py"), "run"],
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "ThrottleInterval": 60,
        "ProcessType": "Background",
    }))
    domain = f"gui/{os.getuid()}"
    launchctl("bootout", f"{domain}/{LABEL}", check=False)
    # « bootout » rend la main avant la fin de l'arrêt : un chargement immédiat peut échouer.
    for _ in range(10):
        try:
            launchctl("bootstrap", domain, str(PLIST), check=False)
            launchctl("print", f"{domain}/{LABEL}", check=False, verify=True)
            break
        except subprocess.CalledProcessError:
            time.sleep(1)
    else:
        sys.exit(tr("Démarrage automatique non chargé, relancez « install ».",
                    "Automatic start was not loaded, run \"install\" again."))
    print(tr("Démarrage automatique installé. Journal : ", "Automatic start installed. Log: ") + str(LOG))


def uninstall():
    launchctl("bootout", f"gui/{os.getuid()}/{LABEL}", check=False)
    PLIST.unlink(missing_ok=True)
    shutil.rmtree(SUPPORT / "app", ignore_errors=True)
    print(tr("Démarrage automatique retiré.", "Automatic start removed."))


# Les lignes écrites par « deliver », en français ou en anglais selon la langue du moment.
SENT_LINE = re.compile(r"^(\d{4})-(\d\d)-(\d\d) (\d\d:\d\d):\d\d,\d+ (?:Envoyé :|Sent:) (.+), "
                       r"(?:(vu|watched)|(?:reprise à|resume at) (\d+) s)$")


def history(count):
    """Les derniers envois, relus dans le journal, du plus ancien au plus récent."""
    sent = []
    for path in (Path(f"{LOG}.1"), LOG):
        try:
            lines = path.read_text(errors="replace").splitlines()
        except OSError:
            continue
        for found in filter(None, map(SENT_LINE.match, lines)):
            year, month, day, clock, media, watched, position = found.groups()
            what = tr("vu", "watched") if watched else (
                tr("pause à ", "paused at ") + "{}:{:02d}".format(*divmod(int(position), 60)))
            sent.append(f"{tr(f'{day}/{month}/{year}', f'{year}-{month}-{day}')} {clock}  {media}, {what}")
    return sent[-count:]


def main():
    i18n.load()
    parser = argparse.ArgumentParser(description=tr(__doc__, "Sends what VLC plays on this Mac to Refract."))
    parser.add_argument("--version", action="version", version=f"VLC for Refract {updates.VERSION}")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("update", help=tr("mettre l'outil à jour", "update the tool"))
    notices = commands.add_parser("updates", help=tr("activer ou couper l'avis de mise à jour",
                                                     "turn update notices on or off"))
    notices.add_argument("state", choices=("on", "off"))
    for name, text in (("setup", tr("langue et clés", "language and keys")),
                       ("install", tr("démarrer avec la session", "start at login")),
                       ("uninstall", tr("retirer le démarrage automatique", "remove automatic start"))):
        command = commands.add_parser(name, help=text)
        if name == "setup":
            command.add_argument("--port", type=int)
    runner = commands.add_parser("run", help=tr("suivre VLC", "follow VLC"))
    runner.add_argument("--dry-run", action="store_true", help=tr("ne rien envoyer à Refract", "send nothing to Refract"))
    runner.add_argument("--port", type=int)
    runner.add_argument("--interval", type=float, default=POLL_SECONDS)
    past = commands.add_parser("history", help=tr("les derniers envois", "what was sent lately"))
    past.add_argument("-n", "--number", type=int, default=20, help=tr("combien de lignes", "how many lines"))
    checker = commands.add_parser("identify", help=tr("tester la reconnaissance de fichiers", "test how files are recognised"))
    checker.add_argument("files", nargs="+")
    options = parser.parse_args()
    if getattr(options, "port", 0) is None:
        options.port = services.vlc_port()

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
    elif options.command == "history":
        lines = history(max(options.number, 1))
        print("\n".join(lines) if lines else tr("Rien d'envoyé pour le moment.", "Nothing sent yet."))
    elif options.command == "identify":
        identify_files(options.files)
    elif options.command == "update":
        update()
    elif options.command == "updates":
        i18n.store("check_updates", options.state == "on")
        print(tr("Avis de mise à jour : ", "Update notices: ") + options.state)
    elif options.command == "setup":
        try:
            setup(options.port)
        except (KeyboardInterrupt, EOFError):
            print(tr("\nSetup interrompu. Ce qui a déjà été enregistré est gardé, relancez « setup » pour finir.",
                     "\nSetup interrupted. What was already saved is kept, run \"setup\" again to finish."))
            sys.exit(130)
    else:
        {"install": install, "uninstall": uninstall}[options.command]()


if __name__ == "__main__":
    main()
