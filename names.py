"""Lit un nom de fichier vidéo : titre, année, saison et épisode.

Reprend la logique de MediaName.kt de l'application télé.
"""
import re
from dataclasses import dataclass, replace

VIDEO_EXTENSIONS = {"mkv", "mp4", "m4v", "avi", "mov", "ts", "m2ts", "webm", "wmv", "mpg", "mpeg", "iso"}

_EPISODE = re.compile(r"(?:^|\s)(?:s(\d{1,2})e(\d{1,3})|(\d{1,2})x(\d{1,3}))\b", re.I)
_YEAR = re.compile(r"(?<!\d)(?:19\d{2}|20\d{2})(?!\d)")
_TECHNICAL = re.compile(
    r"(?:^|\s)(?:(?i:480p|720p|1080[pi]|2160p|4k|uhd|blu[- ]?ray|bdrip|web[- ]?(?:dl|rip)|hdtv|[hx]26[45]|hevc"
    r"|hdr10\+?|hdr|dv|dts|aac|remux|dvdrip|xvid|truefrench|vostfr)|FRENCH|MULTI)\b"
)
_SEASON_FOLDER = re.compile(r"^(?:saison|season|s)[ ._-]*0*(\d{1,2})$", re.I)
_NUMBERED = re.compile(r"^(?:e|ep|[eé]pisode)?[ ._-]*0*(\d{1,3})(?!\d)", re.I)
_COMMON_FOLDERS = {"films", "movies", "series", "séries", "tv", "tv shows", "download", "downloads", "vidéos", "videos"}


@dataclass(frozen=True)
class MediaName:
    title: str
    year: int | None = None
    season: int | None = None
    episode: int | None = None

    @property
    def is_series(self):
        return self.season is not None

    def __str__(self):
        year = f" ({self.year})" if self.year else ""
        episode = f" S{self.season:02d}E{self.episode:02d}" if self.is_series else ""
        return f"{self.title}{year}{episode}"


def _clean(name):
    return re.sub(r"[._]+", " ", name).strip()


def _stem(name):
    return name.rsplit(".", 1)[0] if "." in name else name


def is_video(name):
    return "." in name and name.rsplit(".", 1)[1].lower() in VIDEO_EXTENSIONS


def _from_name(name):
    clean = _clean(_stem(name))
    episode = _EPISODE.search(clean)
    technical = _TECHNICAL.search(clean)
    end = min([m.start() for m in (episode, technical) if m] + [len(clean)])
    prefix = clean[:end]
    years = [m for m in _YEAR.finditer(prefix) if m.start() > 0]
    year = years[-1] if years else None
    title = prefix[: year.start() if year else len(prefix)].strip(" -()[]")
    season = number = None
    if episode:
        season = int(episode.group(1) or episode.group(3))
        number = int(episode.group(2) or episode.group(4))
    return MediaName(title or clean or name, int(year.group()) if year else None, season, number)


def identify(folder, name):
    """Lit aussi les dossiers, pour les séries rangées en « Nom/Saison 1/02.mkv »."""
    own = _from_name(name)
    folders = [f for f in folder.split("/") if f.strip()]
    found = _SEASON_FOLDER.match(folders[-1].strip()) if folders else None
    season = int(found.group(1)) if found else None
    shows = [f for f in folders if not _SEASON_FOLDER.match(f.strip())]
    show = _from_name(shows[-1] + ".dossier") if shows and shows[-1].lower() not in _COMMON_FOLDERS else None
    stem = _clean(_stem(name))
    if own.is_series:
        marker = _EPISODE.search(stem)
        if marker and marker.start() == 0 and show:
            return replace(own, title=show.title, year=show.year)
        return own
    number = _NUMBERED.match(stem)
    if season is not None and number and show:
        return MediaName(show.title, show.year, season, int(number.group(1)))
    return own
