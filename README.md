# vlc-refract

Envoie à [Refract](https://getrefract.app) ce que vous regardez dans VLC sur Mac.

*Scrobble what you watch in VLC on macOS to Refract. Python standard library only. [English below](#english).*

- À la pause ou à l'arrêt : la position de reprise.
- À 90 % : « vu ».
- Sans réseau, les envois sont gardés et repris plus tard. Une position vieille de plus de 6 heures est abandonnée.

## Prérequis

macOS, VLC 3, Python 3.10 ou plus (`brew install python`), un compte Refract et un compte TMDB.

## Installation

```bash
git clone <adresse de ce dépôt> vlc-refract
cd vlc-refract
python3 vlc_refract.py setup
```

`setup` demande la langue (français ou anglais), indique où obtenir chaque clé, la vérifie et la range dans le trousseau du Mac. Rien n'est écrit dans le dossier du projet.

### La clé Refract

Dans Refract : Integrations, « Access and connected apps », puis « Créer une clé », nommée par exemple `vlc-refract`.

| Autorisation | Réglage |
|---|---|
| Voir ta bibliothèque et le statut de chaque titre | activé |
| Ajouter, retirer et déplacer des titres dans ta bibliothèque | **désactivé** |
| Voir ce que tu as regardé et quand | activé |
| Marquer des épisodes et des films comme vus | activé |
| Voir ton profil public | activé |
| Notes et listes (les quatre autres) | désactivé |

La clé ne s'affiche qu'une fois.

Essayez d'abord sans rien envoyer à Refract, en lisant une vidéo dans VLC :

```bash
python3 vlc_refract.py run --dry-run
```

Puis installez le démarrage automatique avec la session :

```bash
python3 vlc_refract.py install
```

L'outil reste en veille tant que VLC est fermé. Pour le retirer : `python3 vlc_refract.py uninstall`. `install` copie l'outil dans `~/Library/Application Support/vlc-refract/app` : relancez-le après une mise à jour.

Journal : `~/Library/Logs/vlc-refract.log`.

## Noms de fichiers

Refract ne cherche pas par titre : l'outil lit le nom du fichier, le cherche sur TMDB, puis demande la fiche à Refract.

- Film : `Dune Part Two (2024).mkv`
- Épisode : `Silo.S02E03.mkv`, ou `Silo/Saison 2/03.mkv`

Au moindre doute, rien n'est envoyé. Pour tester vos fichiers :

```bash
python3 vlc_refract.py identify ~/Movies/*.mkv
```

## Règles

- Les fichiers de moins de 5 minutes et les fichiers audio sont ignorés.
- Il faut avoir réellement lu 1 minute pour envoyer une position, 2 minutes pour marquer « vu ».
- VLC ne reprend pas là où un autre appareil s'est arrêté : l'envoi va du Mac vers Refract seulement.

## Vie privée

L'outil ne parle qu'à VLC (sur votre Mac, `127.0.0.1`), à TMDB (le titre lu dans le nom du fichier) et à Refract. Aucune télémétrie.

Le port choisi dans les réglages de VLC est lu automatiquement (`--port` pour en forcer un autre).

L'interface web de VLC peut écouter sur tout le réseau local. Choisissez un mot de passe solide, ou limitez-la à votre Mac avec le réglage « HTTP server address » mis à `127.0.0.1`.

## Développement

```bash
python3 -m unittest
```

## Mentions

This product uses the TMDB API but is not endorsed or certified by TMDB.

Projet indépendant, sans lien avec Refract, TMDB ou VideoLAN.

Licence [MIT](LICENSE).

## English

Sends what you watch in VLC on macOS to Refract: the resume position on pause or stop, and "watched" at 90%.

Needs macOS, VLC 3, Python 3.10+, a Refract account and a TMDB account.

```bash
python3 vlc_refract.py setup              # language, VLC password, Refract key, TMDB key
python3 vlc_refract.py run --dry-run      # sends nothing to Refract
python3 vlc_refract.py install            # start at login
```

Refract key permissions: turn on `library:read`, `history:read`, `history:write` and `profile:read`. Leave `library:write`, ratings and lists off.

Titles are read from file names (`Dune Part Two (2024).mkv`, `Silo.S02E03.mkv`). When in doubt, nothing is sent. No telemetry.
