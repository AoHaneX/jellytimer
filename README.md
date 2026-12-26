# JellyTimer

Minuteurs, chronomètre, alarmes, Pomodoro et programmes de temps personnalisés pour Windows, 100 % local. JellyTimer
fait partie de la suite [ReefKit](https://github.com/AoHaneX/reefkit) (mascotte : une méduse pixel-art).

- **Local d'abord** : pas de compte, pas de réseau, pas de télémétrie, pas de publicité. Les données restent dans
  `%LOCALAPPDATA%\BlueShrimp\JellyTimer` (SQLite).
- **Neuf sections** : Accueil, Minuteurs, Chronomètre, Alarmes, Pomodoro, Sieste, Bibliothèque de sons, Historique,
  Paramètres.
- **Fiable dans le temps** : durées mesurées sur l'horloge monotone, alarmes en heure locale, reprise après veille,
  changements d'heure et alarmes manquées documentés ([`docs/temps.md`](docs/temps.md)).
- **Ouvert aux assistants** : avec ReefKit Tools, un assistant (MCP) ou la ligne de commande pilote le vrai JellyTimer —
  minuteurs, alarmes, Pomodoro, programmes, sons, historique — avec les mêmes mini-fenêtres que la souris (voir
  [`docs/reefkit-tools.md`](docs/reefkit-tools.md)). Désactivable dans Paramètres → Assistants IA.

## Lancer depuis les sources

Prérequis : Windows 10/11 64 bits, Python 3.11 ou plus récent.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,audit]" -c requirements-tested.txt
.\.venv\Scripts\pythonw.exe -m jellytimer
```

Sans environnement virtuel : `$env:PYTHONPATH = "src"; python -m jellytimer`.

Options : `--version`, `--background` (démarre dans la zone de notification, quand elle est disponible ; l'entrée de démarrage Windows le passe),
`--self-test [fichier]` (vérifie les fichiers, la police, la lecture audio, le stockage et les neuf pages, hors écran,
dans un dossier de données temporaire).

`JELLYTIMER_DATA_DIR` remplace le dossier de données (profil isolé, usage portable).

## Vérifications

```powershell
powershell -NoProfile -File scripts\check.ps1      # ruff, format, mypy, pytest (Qt hors écran)
powershell -NoProfile -File scripts\security.ps1   # pip check, bandit, pip-audit
```

Les tests n'émettent aucun son, n'écrivent pas dans le registre réel, ne touchent pas au profil de l'utilisateur et
n'enregistrent aucun raccourci global.

## Windows : installeur et archive

```powershell
powershell -NoProfile -File scripts\build_windows.ps1
```

Produit dans `release\` : `JellyTimer-vX.Y.Z-win64.zip` (`JellyTimer.exe` à la racine), `JellyTimer-vX.Y.Z-setup.exe`
(sans droits administrateur, données conservées à la mise à jour et à la désinstallation), `SHA256SUMS.txt` et les
notes de version. Détails : [`docs/packaging.md`](docs/packaging.md).

## Documentation

[`docs/usage.md`](docs/usage.md) · [`docs/specification.md`](docs/specification.md) ·
[`docs/architecture.md`](docs/architecture.md) · [`docs/temps.md`](docs/temps.md) ·
[`docs/reefkit-tools.md`](docs/reefkit-tools.md) · [`docs/packaging.md`](docs/packaging.md) ·
[`ASSETS.md`](ASSETS.md) · [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) · [`CHANGELOG.md`](CHANGELOG.md)

## Licence

Code sous licence MIT ; illustrations (mascotte, icônes, fonds) tous droits réservés ; sons fournis CC0 ; police
Chakra Petch sous SIL OFL 1.1. Voir [`LICENSE`](LICENSE).
