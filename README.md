# VLC for Refract

Sends what you watch in VLC on macOS to [Refract](https://getrefract.app). Python standard library only.

Unofficial tool for VLC, works with Refract. Not affiliated with VideoLAN or Refract.

*[Version française](README.fr.md)*

- On pause or stop: the resume position.
- At 90%: "watched". Finishing the last minutes of a film later does not count it twice.
- When you open a file: if Refract holds a newer position (from your TV, for instance), VLC jumps to it, within about 10 seconds.
- Offline, sends are kept and retried later. A position older than 6 hours is dropped. If Refract or TMDB rejects your key, a notification tells you, and the sends leave once you change it.

## Requirements

macOS, VLC 3, Python 3.10 or later (`brew install python`), a Refract account and a TMDB account.

## Installation

```bash
git clone https://github.com/2803media/vlc-refract.git
cd vlc-refract
python3 vlc_refract.py setup
```

`setup` asks for your language (French or English), shows where to get each key, checks it and stores it in the macOS Keychain. Nothing secret is written to the project folder.

### VLC's web interface

1. In VLC: Preferences, "Show All", Interface, Main interfaces, tick "Web".
2. Below it, under Lua, choose a password (Lua HTTP).
3. Save, then quit and reopen VLC.

### The TMDB key

Create a free account on [themoviedb.org](https://www.themoviedb.org), then request a key in [the API settings](https://www.themoviedb.org/settings/api). Either the "API Key" or the "API Read Access Token" works.

### The Refract key

In Refract: Settings, Connections, Personal keys (under "Apps & API"), "Create a key", for example named `VLC for Refract`.

| Permission | Setting |
|---|---|
| See your library and the status of each title | on |
| Add, remove and move titles in your library | **off** |
| See what you watched and when | on |
| Mark episodes and movies as watched | on |
| See your public profile | on |
| Ratings and lists (the other four) | off |

The key is shown only once.

First try without sending anything to Refract, while playing a video in VLC:

```bash
python3 vlc_refract.py run --dry-run
```

Then start the tool automatically at login:

```bash
python3 vlc_refract.py install
```

It stays idle while VLC is closed. To remove it: `python3 vlc_refract.py uninstall`. `install` copies the tool to `~/Library/Application Support/vlc-refract/app`, so run it again after an update.

Log: `~/Library/Logs/vlc-refract.log`.

To see the last 20 sends (`-n 50` for more):

```bash
python3 vlc_refract.py history
```

## Updates

Once a day, the tool asks GitHub for the latest release. If there is a newer one, you get one macOS notification. Nothing is installed by itself:

```bash
python3 vlc_refract.py update
```

`update` needs a folder made with `git clone`. `--version` shows your version, and `python3 vlc_refract.py updates off` stops the check.

## File names

Refract cannot search by title, so the tool reads the file name, looks it up on TMDB, then asks Refract for the matching entry.

- Film: `Dune Part Two (2024).mkv`
- Episode: `Silo.S02E03.mkv`, or `Silo/Season 2/03.mkv`

When in doubt, nothing is sent. To test your files:

```bash
python3 vlc_refract.py identify ~/Movies/*.mkv
```

## Rules

- Files shorter than 5 minutes and audio files are ignored.
- You need 1 minute of actual playback before a position is sent, 2 minutes before "watched". Skipping does not count.
- No jump if this Mac saw the title more recently than Refract's position, if the gap is under 30 seconds, or past 90%.
- If Refract is linked to Trakt, new entries reach Trakt at Refract's next sync, not instantly.

## Privacy

The tool only talks to VLC (on your Mac, `127.0.0.1`), TMDB (the title read from the file name), Refract, and GitHub for the daily version check. GitHub sees your IP address, never what you watch. No telemetry.

The port set in VLC is read automatically (`--port` forces another one).

VLC's web interface may listen on your whole local network. Pick a strong password, or restrict it to your Mac by setting "HTTP server address" to `127.0.0.1`.

## Development

```bash
python3 -m unittest
```

## Notices

This product uses the TMDB API but is not endorsed or certified by TMDB.

Independent project, not affiliated with Refract, TMDB or VideoLAN.

[MIT](LICENSE) licence.
