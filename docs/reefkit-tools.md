# Intégration avec ReefKit Tools (MCP et CLI)

Depuis la version 1.0.0, un assistant peut piloter **le vrai JellyTimer** par ReefKit Tools (connecteur `jellytimer`, 12 outils
MCP et groupe `reefkit-tools jellytimer`). ReefKit Tools ne contient ni horloge ni minuteur : il envoie des demandes à
l'application, qui reste la seule à compter le temps, à sonner et à écrire dans sa base.

```
assistant ─MCP─▶ ReefKit Tools ─ JellyTimer.exe --api requête.json réponse.json ─▶ canal local ─▶ JellyTimer qui tourne
                 (permissions,    (processus court, fichiers : l'exécutable           (QLocalServer,   (service unique :
                  dossiers)        n'a pas de console)                                 même utilisateur) fenêtres et API)
```

## Le contrat (`api` = 1)

| Élément | Valeur |
| --- | --- |
| Marqueur lu **sans lancer** l'application | `_internal\jellytimer\assets\agent.json` (`{"api": 1, "version": "1.0.0"}`), à côté de `JellyTimer.exe` ; testé : il égale `__version__` |
| Ligne de commande | `JellyTimer.exe --api REQUÊTE.json RÉPONSE.json` (développement : `python -m jellytimer --api …`) |
| Requête | `{"api": 1, "op": "domaine.action", "args": {…}, "start_app": bool, "timeout_s": n}` |
| Réponse | `{"ok": true, "result": {…}}` ou `{"ok": false, "error": {"code", "message", "data"}}` ; `started_app` et `pid` si l'application a été démarrée pour la demande |
| Canal | `QLocalServer` nommé d'après le dossier de données (`….api`), **réservé à l'utilisateur Windows courant** ; une ligne JSON par connexion, 2 Mo au plus ; le serveur tourne dans le fil de l'interface : une seule horloge, aucun verrou |
| Accès | réglage **Paramètres → Assistants IA** (coché par défaut). Décoché : toute opération sauf `app.info` répond `disabled` |

**Application fermée.** Si personne n'écoute et que `start_app` est vrai, `--api` démarre `JellyTimer.exe --background`
(25 s au plus), **hors du processus et du « job » de l'assistant** (fils du shell Windows) : fermer la connexion de
l'assistant n'arrête ni minuteur ni alarme. Sinon : `not_running`, `app_unavailable` ou `connection_error` — jamais une
réponse inventée. `app.status` sans application répond `{"running": false}` et ne démarre rien.

**Horloge.** Démarrer quoi que ce soit est refusé (`engine_unavailable`) si l'horloge de la fenêtre ne tourne pas (arrêtée
ou sans tick depuis 5 s) : rien n'est « lancé » sans moteur capable de sonner. Sans moteur audio, la demande réussit avec
`warnings`.

## Politique de confirmation

Une demande explicite est l'autorisation d'agir : **démarrer, suspendre, reprendre, arrêter ou modifier** un minuteur, le
chronomètre, une sieste, un Pomodoro, un programme, une sonnerie ; **créer ou modifier** une alarme ou un programme ; **lancer**
un programme enregistré ou temporaire, n'ouvrent aucune confirmation. Une **suppression** (`timer.delete`, `alarm.delete`,
`program.delete`, `sound.delete`) répond `{"done": false, "needs_confirmation": true, "action", "preview", "message"}` et ne
change rien tant que `confirm=true` n'accompagne pas la demande. Le message dit à l'assistant de demander **une fois**, sauf
accord déjà donné (« je valide », « fais-le directement »), puis de rappeler avec `confirm=true`. Un nom ambigu (`ambiguous`,
liste de candidats) ou un son inconnu (`not_found`, liste des sons existants) se règle en interrogeant l'utilisateur. ReefKit
Tools applique en plus `read_only` et les dossiers autorisés : ces règles ne les contournent jamais.

## Fenêtres réduites

Démarrer un minuteur, un Pomodoro, une sieste, un programme ou le chronomètre ouvre **la mini-fenêtre native** (pas une
fenêtre propre aux assistants), sans montrer la fenêtre principale ni sortir l'application de la zone de notification.
`show_popup=false` la garde fermée (elle ne s'ouvrira pas toute seule). `*.popup` (`show`) montre ou cache celle d'un
élément existant. Clés : `t:<id>` (minuteur), `r:<id>` (session), `sw` (chronomètre). Une reprise (`resume`) ne rouvre pas de
force une fenêtre fermée à la main. Les actions de l'assistant et de la fenêtre se reflètent des deux côtés (test avec la
vraie fenêtre).

## Opérations

Les listes sont paginées (`limit` ≤ 200, 50 par défaut ; `offset` ; réponse `total`, `has_more`). Les durées sont en
secondes, les heures `HH:MM`, les dates ISO 8601 locales. Un élément se désigne par son **id** ou son **nom** (exact, puis par
mots) ; `id` omis = l'unique élément actif pour les sessions et les sonneries. Les paramètres de son (`sound`, `volume`,
`loop`, `max_seconds`, `fade_in_s`) valent pour tout ce qui sonne ; `sound` = id, nom (sans accent ni casse), `default` ou
`none`.

| Domaine | Opérations (arguments principaux) |
| --- | --- |
| `app` | `info` (toujours permis), `status` (état complet : horloge, audio, minuteurs, chronomètre, sessions, sonneries, prochaines alarmes, réglages, `pid`) |
| `settings` | `get`, `update` (`master_volume`, `default_sound`, `default_snooze_minutes`, `stopwatch_precision`, `quick_add_minutes`, fenêtres et notifications ; **jamais** `assistant_api`, démarrage automatique ni raccourcis) |
| `timer` | `list` (`state`), `get`, `create` (`seconds`, `name`, `start`, `show_popup`, son), `start`, `resume`, `restart`, `pause`, `stop`, `reset`, `add_time` (`seconds` négatif = retirer ; retirer tout le temps restant fait sonner le minuteur), `update`, `delete`, `popup` |
| `stopwatch` | `get`, `start`, `resume`, `pause`, `stop`, `reset`, `lap`, `delete_lap` (`index`), `popup`, `export` (`csv`, `json`, `text` : renvoie `content`) |
| `ring` | `list`, `stop` (`id` ou `all`), `snooze` (`minutes`, ou `seconds` pour un minuteur ; alarme : 180 minutes au plus) |
| `alarm` | `list` (`enabled`, `query`), `get` (+ cinq prochaines occurrences), `upcoming` (`days`), `create` (`time`, `date`, `dates`, `days` en nombres ou noms, `repeat` déduit si absent, `snooze_minutes`, `ring_seconds`, son), `create_many` (50 au plus, tout ou rien), `update`, `duplicate`, `enable`, `disable`, `delete` (`id` ou `ids`) |
| `session` | `list`, `get`, `start_pomodoro` (`program` = profil, `focus_min`, `short_min`, `long_min`, `long_every`, `cycles`, `goal`, `auto_advance`, `start_sound`, `end_sound`), `start_nap` (`rest_min`, `margin_min`, `ramp_s`, `snooze_min`, son ; renvoie `wake_at`), `start_program` (`program` enregistré, ou `phases` **temporaires** jamais ajoutées à la bibliothèque), `pause`, `resume`, `next`, `stop`, `popup` |
| `program` | `list` (`query`, `type`, `category`, `favorite`), `get`, `create`, `update`, `duplicate`, `favorite`, `delete` |
| `sound` | `list` (`query`, `category`, `builtin`), `get` (avec `used_by`), `import` (`path` absolu déjà contrôlé par ReefKit Tools, `name`, `category`), `update` (nom, catégorie, gain, `clip_start_ms`, `clip_end_ms` ; les sons fournis sont en lecture seule), `set_default`, `preview`, `stop_preview`, `delete` |
| `history` | `list` (`type`, `status`, `since`, `until`, `text`, `goal`), `export` (`csv`, `json` : `content`), `stats` (`days` ou `since`/`until`), `compare` (période précédente ou `against_since`/`against_until`) |

Codes d'erreur : `invalid_input`, `not_found`, `ambiguous`, `invalid_state`, `never_rings`, `not_snoozable`, `read_only`,
`sound_unavailable`, `audio_error`, `audio_unavailable`, `engine_unavailable`, `disabled`, `incompatible`, `not_running`,
`app_unavailable`, `connection_error`, `unknown_operation`, `internal` (sans trace : le détail va dans `jellytimer.log`).

## Ce que fait ReefKit Tools, ce que fait JellyTimer

| ReefKit Tools | JellyTimer |
| --- | --- |
| Détection (launcher, registre), version et marqueur, `doctor` | Marqueur `agent.json`, `app.info` |
| Permissions lecture/écriture, `read_only`, `start_app`, dossiers autorisés | Réglage « Assistants IA », liste blanche des réglages |
| Validation stricte des paramètres (une action n'accepte que les siens) | Validation de chaque valeur, de l'état et de la cible |
| Écrit les exports (`.csv`, `.json`, `.txt` ; remplacement avec `confirm`), contrôle `path` des sons importés | Renvoie le contenu, copie le son dans sa bibliothèque après l'avoir fait lire |
| `--dry-run` : montre l'appel sans l'envoyer | Aucune simulation côté application |

## Compatibilité de l'API Python

La façade historique de la 1.0 (`list_active_timers`, `start_timer`, `pause_timer`, `resume_timer`, `list_alarms`,
`propose_alarm`, `confirm_alarm`, `list_programs`, `run_program`, `focus_history`) est conservée avec les mêmes signatures :
`JellyTimerApi(service)` s'utilise comme avant. Les opérations `domaine.action` passent par `call(op, args)` ou `handle(message)`.
Ne pas casser ces signatures ni le contrat ci-dessus sans changer `API_VERSION` (et `agent.json`).

## Limites connues

- Pas de vrai son joué ni de zone de notification dans les essais automatiques (`JELLYTIMER_NO_AUDIO=1` : les sons sont
  enregistrés, jamais joués) ; à vérifier à la main (`docs/tests-manuels.md`, section O).
- `sound.import` suppose que l'appelant a contrôlé le chemin (ReefKit Tools le fait) ; le canal est réservé à
  l'utilisateur courant, mais un autre programme de cet utilisateur peut aussi s'y connecter : c'est le niveau de confiance du profil.
- Un `JellyTimer.exe` démarré par une demande n'est pas lié à la session de l'assistant : il reste ouvert (zone de
  notification) jusqu'à « Quitter ».
