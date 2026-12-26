# Chantier : pilotage par les assistants, 1.1.0 (2026-12-25)

## Fait
- `JellyTimer.exe --api REQUÊTE RÉPONSE` (`agent.py`) : une demande JSON adressée à l'instance qui tourne par un canal local (`platform/api_channel.py`, `QLocalServer`, même utilisateur, une ligne JSON par connexion, dans le fil de l'interface : une seule horloge). Fermé : démarrage en arrière-plan si la demande l'autorise, jamais pour `app.status`, jamais de réponse inventée.
- API `domaine.action` éclatée en `services/api_base`, `api_timers`, `api_alarms`, `api_sessions`, `api_sounds`, `api_history` (+ `api.py`, signatures de la 1.0 conservées) : minuteurs, chronomètre, sonneries, alarmes (lot, copie, report), Pomodoro, sieste, programmes (temporaires sans pollution), sons, historique, statistiques, comparaison, réglages en liste blanche.
- Fenêtres réduites natives pilotées par le port `UiPort` (`ui/remote_port.py`) : ouverture au démarrage, `show_popup`, `*.popup`, synchronisation dans les deux sens ; la fenêtre principale ne s'ouvre pas.
- Suppressions : `needs_confirmation` + aperçu ; rien d'autre n'attend. Garde « horloge arrêtée » (`engine_unavailable`). Réglage Paramètres → Assistants IA (coché par défaut).
- Lancement **hors du « job »** de l'appelant (`platform/detach.py` : fils du shell) : constaté avec le SDK MCP Python, dont le job tue tout à la fin de la session ; échapper par `CREATE_BREAKAWAY_FROM_JOB` ne sort que d'un niveau de job imbriqué (l'application était quand même tuée).
- Marqueur `assets/agent.json` (livré par PyInstaller : vérifié dans `_internal\jellytimer\assets\`), version 1.1.0, `app.status` donne le `pid`, `JELLYTIMER_NO_AUDIO=1` enregistre les sons sans les jouer (import et lecture simulés).
- Tests : 254 verts (dont 24 d'opérations, 11 du canal avec vrai sous-processus `--api` et vraie fenêtre hors écran, 1 de lancement hors job) ; ruff, format, mypy, bandit, pip-audit propres (`scripts/check.ps1`, `scripts/security.ps1`).
- Docs : `reefkit-tools.md` (contrat complet), `architecture.md`, `usage.md`, `tests-manuels.md` (section O, 8 tests), `AGENTS.md` (exception Qt `platform/api_channel.py`), `README.md`, `CHANGELOG.md` (1.1.0), notes de release.
- Exe gelé construit à la main (PyInstaller, hors `dist/` et `release/`), avec ReefKit Tools : détection par le launcher, démarrage à la demande, fenêtre masquée, icône de la zone de notification, minuteur et alarme créés. `--self-test` passe depuis un chemin court.

## Pas fait / à vérifier
- Rien commité ni poussé ; aucune release, aucun tag. `__version__` = 1.1.0 sur la branche `feat/reefkit-tools-integration` seulement. Installateur Inno non reconstruit (`scripts/build_windows.ps1` non lancé pour ne pas écraser `release\` de la 1.0.0).
- Section O de `tests-manuels.md` à passer à la main (vrais sons, vraie zone de notification, assistant réel).
- `--self-test` échoue (« audio probe ») depuis un chemin d'installation très long (MCI refuse la sonde) : limite de la 1.0, pas due à cette version ; à régler à part.
- `sound.import` fait confiance au chemin contrôlé par ReefKit Tools ; le canal est réservé à l'utilisateur Windows courant, pas à un programme précis.
- Pas essayé avec les hôtes MCP en Node (Claude Desktop, Claude Code) : le lancement hors job vaut pour n'importe quel hôte, mais n'a été constaté qu'avec le SDK Python.
- Sans bureau Windows (pas d'explorateur), le lancement retombe sur un démarrage ordinaire : il peut alors suivre la fin de la session de l'assistant.
