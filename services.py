"""Trousseau, VLC, TMDB et Refract. Aucun secret n'est journalisé."""
import base64
import json
import os
import subprocess
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from i18n import tr

SERVICE = "vlc-refract"
REFRACT = "https://getrefract.app/v1"
TMDB = "https://api.themoviedb.org/3"
VLCRC = Path.home() / "Library/Preferences/org.videolan.vlc/vlcrc"


class Retry(Exception):
    """Échec passager : réseau, quota, serveur ou clé refusée. L'envoi est gardé."""


class KeyRefused(Retry):
    """Clé révoquée, expirée ou sans le droit voulu : seule une autre clé débloque l'envoi."""


class Rejected(Exception):
    """Échec définitif : réessayer ne servirait à rien."""


def secret(account):
    override = os.environ.get(f"VLC_REFRACT_{account.upper()}")
    if override:
        return override
    found = subprocess.run(
        ["/usr/bin/security", "find-generic-password", "-s", SERVICE, "-a", account, "-w"],
        capture_output=True, text=True,
    )
    return found.stdout.rstrip("\n") if found.returncode == 0 else None


def store_secret(account, value):
    """Passe la valeur par l'entrée standard, pour qu'elle n'apparaisse pas dans la liste des processus."""
    quoted = value.replace("\\", "\\\\").replace('"', '\\"')
    command = f'add-generic-password -U -s {SERVICE} -a {account} -w "{quoted}"\n'
    subprocess.run(["/usr/bin/security", "-i"], input=command, text=True, check=True, capture_output=True)


def check(account, value, port):
    """Essaie une valeur saisie. Rend (True valide, False refusée, None invérifiable) et un message."""
    try:
        if account == "vlc":
            _http(f"http://127.0.0.1:{port}/requests/status.json", Vlc(value, port).headers, timeout=5)
        elif account == "refract":
            headers = Refract(value).headers
            _http(f"{REFRACT}/me", headers)
            _http(f"{REFRACT}/search/tmdb/27205?type=movie", headers)
        else:
            query, headers = ("", {"Authorization": f"Bearer {value}"}) if len(value) > 40 else (
                "?" + urllib.parse.urlencode({"api_key": value}), {})
            _http(f"{TMDB}/configuration{query}", headers)
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            return False, tr("refusé, vérifiez la valeur et les droits, puis recommencez",
                             "rejected, check the value and its permissions, then try again")
        return None, tr("impossible à vérifier", "could not be checked") + f" (HTTP {error.code})"
    except (OSError, ValueError):
        hint = tr(" : ouvrez VLC pour le tester", ": open VLC to test it") if account == "vlc" else ""
        return None, tr("impossible à vérifier", "could not be checked") + hint
    return True, tr("vérifié", "checked")


def _http(url, headers, method="GET", body=None, timeout=15):
    data = json.dumps(body).encode() if body is not None else None
    if data is not None:
        headers = {**headers, "Content-Type": "application/json"}
    request = urllib.request.Request(url, data=data, headers={"User-Agent": "vlc-refract/1.0", **headers}, method=method)
    with urllib.request.urlopen(request, timeout=timeout) as answer:
        text = answer.read().decode("utf-8", "replace")
    return json.loads(text) if text.strip() else {}


def _api(url, headers, method="GET", body=None):
    try:
        return _http(url, headers, method, body)
    except urllib.error.HTTPError as error:
        where = urllib.parse.urlsplit(url).netloc
        if error.code in (401, 403):
            raise KeyRefused(f"{where} " + tr("refuse la clé", "rejects the key") + f" (HTTP {error.code})") from None
        if error.code in (408, 409, 429) or error.code >= 500:
            raise Retry(f"{where} " + tr("indisponible", "unavailable") + f" (HTTP {error.code})") from None
        if method == "DELETE" and error.code == 404:
            return {}
        raise Rejected(f"{where} " + tr("a répondu", "answered") + f" HTTP {error.code}") from None
    except (OSError, ValueError) as error:
        raise Retry(tr("réseau : ", "network: ") + type(error).__name__) from None


# VLC

def vlc_port(settings=VLCRC):
    """Le port choisi dans les réglages de VLC, 8080 par défaut. Rien d'autre n'y est lu."""
    try:
        with open(settings, encoding="utf-8", errors="replace") as lines:
            for line in lines:
                key, _, value = line.strip().partition("=")
                if key == "http-port" and value.isdigit():
                    return int(value)
    except OSError:
        pass
    return 8080


class Vlc:
    def __init__(self, password, port):
        token = base64.b64encode(f":{password}".encode()).decode()
        self.headers = {"Authorization": f"Basic {token}"}
        self.base = f"http://127.0.0.1:{port}/requests"
        self.reachable = True

    def seek(self, seconds):
        _http(f"{self.base}/status.json?command=seek&val={int(seconds)}", self.headers, timeout=5)

    def now_playing(self):
        """Ce que VLC lit, ou None si VLC est fermé ou ne lit rien."""
        self.reachable = True
        try:
            status = _http(f"{self.base}/status.json", self.headers, timeout=5)
            if status.get("state") not in ("playing", "paused"):
                return None
            playlist = _http(f"{self.base}/playlist.json", self.headers, timeout=5)
        except urllib.error.HTTPError as error:
            if error.code == 401:
                raise Rejected(tr("VLC refuse le mot de passe", "VLC rejects the password")) from None
            return None
        except (OSError, ValueError):
            self.reachable = False
            return None
        meta = status.get("information", {}).get("category", {}).get("meta", {})
        uri = _current_uri(playlist) or ""
        path = urllib.parse.unquote(urllib.parse.urlsplit(uri).path)
        name = os.path.basename(path) or meta.get("filename", "")
        length = status.get("length") or 0
        if not name or length <= 0:
            return None
        return {
            "key": uri or name, "name": name, "folder": os.path.dirname(path),
            "state": status["state"], "position": float(status.get("time") or 0), "duration": float(length),
        }


def _current_uri(node):
    if node.get("current") == "current":
        return node.get("uri")
    for child in node.get("children", []):
        found = _current_uri(child)
        if found:
            return found
    return None


# TMDB

def _plain(title):
    text = unicodedata.normalize("NFKD", title.casefold().replace("&", " and "))
    return "".join(c for c in text if c.isalnum())


def pick(results, media):
    """L'identifiant TMDB si un seul résultat correspond sans ambiguïté, sinon None."""
    titles = ("name", "original_name") if media.is_series else ("title", "original_title")
    date = "first_air_date" if media.is_series else "release_date"
    wanted = _plain(media.title)
    if not wanted:
        return None
    exact = [r for r in results if any(_plain(r.get(k) or "") == wanted for k in titles)]
    if media.year:
        exact = [r for r in exact if (r.get(date) or "").startswith(str(media.year))]
    if len(exact) > 1:
        known = [r for r in exact if r.get("vote_count", 0) >= 50]
        exact = known if len(known) == 1 else exact
    return exact[0]["id"] if len(exact) == 1 else None


def tmdb_id(media, key):
    kind = "tv" if media.is_series else "movie"
    headers, params = {}, {"query": media.title}
    if len(key) > 40:
        headers["Authorization"] = f"Bearer {key}"
    else:
        params["api_key"] = key
    if media.year:
        params["first_air_date_year" if media.is_series else "year"] = media.year
    for language in ("fr-FR", "en-US"):
        query = urllib.parse.urlencode({**params, "language": language})
        found = pick(_api(f"{TMDB}/search/{kind}?{query}", headers).get("results", []), media)
        if found:
            return found
    return None


# Refract

def _progress_of(entry, tmdb, season, episode):
    number = entry.get("episode")
    if (season is None) != (number is None):
        return None
    if number and (number.get("season"), number.get("number")) != (season, episode):
        return None
    title = entry.get("movie" if season is None else "show") or {}
    position = entry.get("position_seconds") or 0
    if (title.get("ids") or {}).get("tmdb") != tmdb or position <= 0:
        return None
    return position, _instant(entry.get("updated_at"))


def _instant(value):
    """Un instant, ou l'heure locale et le fuseau du membre."""
    text = value.get("local") if isinstance(value, dict) else value
    try:
        moment = datetime.fromisoformat(text)
        if moment.tzinfo is None and isinstance(value, dict):
            moment = moment.replace(tzinfo=ZoneInfo(value["tz"]))
        return moment.timestamp()
    except (TypeError, ValueError, KeyError):
        return 0


class Refract:
    def __init__(self, key):
        self.headers = {"Authorization": f"Bearer {key}"}

    def _call(self, path, method="GET", body=None, extra=None):
        return _api(f"{REFRACT}/{path}", {**self.headers, **(extra or {})}, method, body)

    def identifier(self, tmdb, series):
        data = self._call(f"search/tmdb/{tmdb}?type={'show' if series else 'movie'}").get("data") or []
        return data[0].get("ids", {}).get("refract") if data else None

    def resume(self, tmdb, season, episode):
        """La position gardée par Refract, (secondes, date de mise à jour), ou None."""
        cursor = ""
        for _ in range(20):
            page = self._call(f"progress?limit=200{cursor}")
            for entry in page.get("data") or []:
                found = _progress_of(entry, tmdb, season, episode)
                if found:
                    return found
            if not page.get("has_more"):
                break
            cursor = "&cursor=" + urllib.parse.quote(str(page.get("next_cursor")))
        return None

    def send(self, event, identifier):
        if event["season"] is None:
            path = f"movies/{identifier}"
        else:
            path = f"episodes/{identifier}/{event['season']}/{event['episode']}"
        if event["kind"] == "progress":
            self._call(f"progress/{path}", "PUT", {
                "position_seconds": event["position"], "duration_seconds": event["duration"], "state": "paused",
            })
            return
        at = datetime.fromtimestamp(event["at"], timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        if event["season"] is None:
            self._call("history/movies", "POST", {"movie_id": identifier, "watched_at": at},
                       {"Idempotency-Key": event["id"]})
        else:
            self._call(f"history/{path}", "PUT", {"watched_at": at})
        # Enregistrer un visionnage ne retire pas la position de reprise.
        self._call(f"progress/{path}", "DELETE")
