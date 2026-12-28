# vlc-refract

Envoie à [Refract](https://getrefract.app) ce que vous regardez dans VLC sur Mac.

*Scrobble what you watch in VLC on macOS to Refract. Python standard library only. The messages are in French.*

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

`setup` indique où obtenir chaque clé, la vérifie et la range dans le trousseau du Mac. Rien n'est écrit dans le dossier du projet.

Essayez d'abord sans rien envoyer à Refract, en lisant une vidéo dans VLC :

```bash
python3 vlc_refract.py run --dry-run
```

Puis installez le démarrage automatique avec la session :

```bash
python3 vlc_refract.py install
```

L'outil reste en veille tant que VLC est fermé. Pour le retirer : `python3 vlc_refract.py uninstall`. Ne déplacez pas le dossier après `install`, ou relancez `install`.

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

L'interface web de VLC peut écouter sur tout le réseau local. Choisissez un mot de passe solide, ou limitez-la à votre Mac avec le réglage « HTTP server address » mis à `127.0.0.1`.

## Développement

```bash
python3 -m unittest
```

## Mentions

This product uses the TMDB API but is not endorsed or certified by TMDB.

Projet indépendant, sans lien avec Refract, TMDB ou VideoLAN.

Licence [MIT](LICENSE).
