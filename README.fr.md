# VLC for Refract

Envoie à [Refract](https://getrefract.app) ce que vous regardez dans VLC sur Mac.

Outil non officiel pour VLC, fonctionne avec Refract. Sans lien avec VideoLAN ni Refract.

*Scrobble what you watch in VLC on macOS to Refract. Python standard library only. [English version](README.md).*

- À la pause ou à l'arrêt : la position de reprise.
- À 90 % : « vu ». Finir plus tard les dernières minutes d'un film ne le compte pas deux fois.
- À l'ouverture d'un fichier : si Refract garde une position plus récente (venue de la télé, par exemple), VLC s'y place, en une dizaine de secondes au plus.
- Sans réseau, les envois sont gardés et repris plus tard. Une position vieille de plus de 6 heures est abandonnée. Si Refract ou TMDB refuse votre clé, une notification vous prévient, et les envois partent dès que vous la changez.

## Prérequis

macOS, VLC 3, Python 3.10 ou plus (`brew install python`), un compte Refract et un compte TMDB.

## Installation

```bash
git clone https://github.com/2803media/vlc-refract.git
cd vlc-refract
python3 vlc_refract.py setup
```

`setup` demande la langue (français ou anglais), indique où obtenir chaque clé, la vérifie et la range dans le trousseau du Mac. Rien n'est écrit dans le dossier du projet.

### L'interface web de VLC

1. Dans VLC : Réglages, « Tout afficher », Interface, Interfaces principales, cochez « Web ».
2. Dessous, dans Lua, choisissez un mot de passe (Lua HTTP).
3. Enregistrez, puis quittez et rouvrez VLC.

### La clé TMDB

Créez un compte gratuit sur [themoviedb.org](https://www.themoviedb.org), puis demandez une clé dans [les réglages de l'API](https://www.themoviedb.org/settings/api). La « clé API » comme le « jeton d'accès en lecture » conviennent.

### La clé Refract

Dans Refract : Paramètres, Connexions, Clés personnelles, « Créer une clé », nommée par exemple `VLC for Refract`.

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

Pour voir les 20 derniers envois (`-n 50` pour en voir davantage) :

```bash
python3 vlc_refract.py history
```

## Mises à jour

Une fois par jour, l'outil demande à GitHub la dernière version publiée. S'il y en a une plus récente, vous recevez une notification macOS, une seule fois. Rien ne s'installe tout seul :

```bash
python3 vlc_refract.py update
```

`update` demande un dossier obtenu par `git clone`. `--version` affiche votre version, et `python3 vlc_refract.py updates off` coupe la vérification.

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
- Pas de saut si ce Mac a vu le titre plus récemment que la position de Refract, si l'écart est de moins de 30 secondes, ou au-delà de 90 %.

## Vie privée

L'outil ne parle qu'à VLC (sur votre Mac, `127.0.0.1`), à TMDB (le titre lu dans le nom du fichier), à Refract, et à GitHub pour la vérification quotidienne de version. GitHub voit votre adresse IP, jamais ce que vous regardez. Aucune télémétrie.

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
