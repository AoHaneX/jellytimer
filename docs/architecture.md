# Architecture

```
src/jellytimer/
  app.py, __main__.py   bootstrap : arguments, instance unique, câblage, --self-test
  paths.py, i18n.py     dossiers (données, ressources), traduction (le français est la clé)
  models/               données validées sans Qt : alarm, program, sound, history, settings, common
  core/                 moteurs de temps : clock, countdown, timers, stopwatch, alarms, programs, stats, formatting
  storage/database.py   SQLite : tables JSON (alarms, programs, sounds), kv, history typée
  agent.py              `JellyTimer.exe --api REQUÊTE RÉPONSE` : une demande d'assistant, démarrage à la demande
  services/             app_service (service d'application), audio, library, backup, events, api (+ api_base, api_timers,
                        api_alarms, api_sessions, api_sounds, api_history : opérations `domaine.action` des assistants)
  platform/             Windows : mci (audio), autostart (Run), hotkeys, winevents, single_instance, api_channel, detach
  ui/                   Qt : theme, icons (pictogrammes communs), widgets, dialogs, main_window, popup (mini-fenêtres), drawer (tiroir « Plus »), tray, notifier, pages/
  assets/               branding, backgrounds, icons, design, fonts, sounds, legal, licenses
```

## Principes

1. **Le service d'abord.** `JellyTimerService` détient toute la logique d'application (minuteurs, chronomètre,
   alarmes, programmes, sonneries, historique, réglages). L'interface appelle ses méthodes et écoute ses événements
   (`RingStarted`, `RingEnded`, `Notice`, `MissedAlarms`). Rien d'autre n'est nécessaire pour piloter JellyTimer sans
   fenêtre : c'est ce que réutilise `services/api.py`.
2. **Un temps injectable.** `Clock` (`SystemClock`/`FakeClock`) fournit `mono_ns()`, `utc()` et `now()`. Les tests
   avancent l'horloge, la suspendent, la reculent ou simulent un changement d'heure sans attendre.
3. **Audio sans dépendance lourde.** La lecture passe par un `AudioBackend` : `MciBackend` (winmm via `ctypes`, WAV et MP3
   vérifiés), `NullBackend` (repli silencieux) et `FakeAudioBackend` (tests). `QtMultimedia` n'est pas installé : le
   paquet reste `PySide6-Essentials`, ce qui allège l'installeur. Seul `miniaudio` (MIT, léger) est ajouté, et
   seulement pour décoder MP3, FLAC et OGG afin de dessiner la forme d'onde (`core/waveform.py`) : il ne joue rien. `probe()` décide de ce qui est « réellement lisible ».
4. **Stockage simple et réparable.** Les entités sont stockées en JSON dans SQLite ; les lignes invalides sont ignorées
   avec un avertissement ; une base corrompue est mise de côté, jamais écrasée.
5. **Interface sans logique.** `ui/pages/*` construisent des widgets et délèguent. `main_window.MainWindow` est le
   contexte (`ctx`) des pages : `goto`, `toast`, `open_compact`/`open_popup`, `refresh_all`, `apply_settings`, `tray_message`.
   Une minuterie Qt de 100 ms (250 ms si la fenêtre est cachée) appelle `service.tick()`.

## Flux d'une sonnerie

`tick()` → un minuteur/une alarme/une phase arrive à échéance → `RingInfo` + historique → `RingStarted` →
`Notifier` ouvre `RingWindow` (si `dialog`) et/ou un message de la zone de notification → l'audio démarre si aucune autre
sonnerie ne joue → `stop_ring`/`snooze_ring` ou expiration (`limit_s`) → `RingEnded` ferme la fenêtre.

## Instance unique et arrière-plan

Un serveur local (`QLocalServer`) nommé d'après le dossier de données reçoit « show »/« compact » d'une seconde
instance. La fermeture de la fenêtre peut ne faire que la cacher (zone de notification) ; « Quitter » demande
confirmation s'il reste des minuteurs, sessions ou alarmes actifs.

## Intégration ReefKit Tools

Un second `QLocalServer` (`platform/api_channel.py`, nom `….api`, réservé à l'utilisateur courant) reçoit une ligne JSON par
connexion et la remet à `JellyTimerApi.handle` **dans le fil de l'interface** : le service reste unique, sans verrou. Les
effets sur les fenêtres passent par le port `UiPort` (`ui/remote_port.py` : mini-fenêtres, rafraîchissement, état du moteur) ;
les tests utilisent `NoUi`. `agent.py` est la porte d'entrée de `--api` : il parle à l'instance qui tourne, ou la démarre en
arrière-plan hors du « job » de l'appelant (`platform/detach.py`), puis répond par fichier. Voir [`reefkit-tools.md`](reefkit-tools.md).
