# Changelog

## 1.0.0

Pilotage par les assistants (ReefKit Tools, MCP et ligne de commande), sans second moteur de temps.

- `JellyTimer.exe --api` : une demande JSON, une réponse JSON, adressées à l'instance qui tourne par un canal local réservé
  à l'utilisateur courant. Fermé, JellyTimer est démarré en arrière-plan à la demande (jamais pour une simple question
  d'état) et survit à la déconnexion de l'assistant. Rien n'est annoncé démarré sans horloge qui tourne.
- Minuteurs (création, démarrage, pause, reprise, relance, ±temps, modification, suppression), chronomètre (tours,
  suppression d'un tour, export), alarmes (uniques, datées, plusieurs dates ou jours, lot de 50, copie, activation,
  suppression), sonneries (arrêt, report), Pomodoro (profil ou paramètres), sieste (heure de réveil), programmes (liste,
  création, modification, copie, favori, suppression, lancement d'un programme temporaire sans polluer la bibliothèque),
  bibliothèque de sons (recherche, import, nom, catégorie, extrait, gain, son par défaut, écoute, usages, suppression),
  historique (filtres, pages, export), statistiques et comparaison de périodes, réglages.
- Démarrer ouvre la mini-fenêtre native (jamais la fenêtre principale) ; `show_popup` la garde fermée ; les actions de
  l'assistant et de la fenêtre se reflètent des deux côtés.
- Suppressions : aperçu (`needs_confirmation`) puis `confirm=true` ; le reste n'attend aucune confirmation.
- Paramètres → Assistants IA : case cochée par défaut qui coupe tout pilotage ; liste blanche des réglages modifiables
  (jamais cette case, le démarrage automatique ni les raccourcis).
- Marqueur `assets/agent.json` (`api` 1, version) lu par ReefKit Tools sans lancer l'application.
- Interne : `services/api.py` éclaté en `api_*.py` (signatures historiques conservées), `agent.py`, `platform/api_channel.py`,
  `platform/detach.py`, `ui/remote_port.py` ; `JELLYTIMER_NO_AUDIO=1` enregistre les sons au lieu de les jouer (essais
  automatiques) ; `app.status` donne le `pid`.

### Fonctions principales

Première version de JellyTimer, minuteurs, chronomètre, alarmes et sessions de ReefKit, 100 % local.

- Neuf sections : Accueil, Minuteurs, Chronomètre, Alarmes, Pomodoro, Programmes, Bibliothèque de sons, Historique, Paramètres.
- Minuteurs simultanés : démarrage, pause, reprise, arrêt, réinitialisation, ±temps, heure de fin estimée, nom, son
  et notification propres, création d'un programme à partir d'un minuteur.
- Chronomètre sur l'horloge monotone : tours, meilleur et pire tour, export CSV, copie dans le presse-papiers.
- Alarmes unique, datée, quotidienne, jours choisis, jours ouvrés ou week-end, avec répétition (snooze), fenêtre de
  sonnerie à la mascotte, rattrapage des alarmes manquées (15 minutes par défaut) et gestion des changements d'heure
  et d'horloge (voir `docs/temps.md`).
- Pomodoro configurable avec plusieurs profils et historique de concentration.
- Programmes : préréglages (pauses, concentration, siestes), séquences de phases, favoris, mode sieste avec marge
  d'endormissement (sans prétendre détecter le sommeil).
- Bibliothèque de sons : quatre sons originaux fournis (CC0), import WAV et MP3 (lecture par Windows MCI), renommage,
  catégories, volume, boucle, durée maximale, forme d'onde des WAV, MP3, FLAC et OGG (décodage par miniaudio), extrait début/fin sans toucher à l'original, gestion des références à la
  suppression.
- Mode compact toujours au premier plan, position mémorisée ; zone de notification (menu des minuteurs actifs,
  prochaines alarmes, programmes favoris, arrêt des sonneries, quitter).
- Raccourcis clavier configurables, avec option globale (`RegisterHotKey` uniquement, détection des conflits ; aucune
  surveillance générale du clavier).
- Historique, statistiques légères, export CSV, sauvegarde et restauration ZIP des données.
- Reprise après fermeture : les minuteurs en cours sont restaurés par leur échéance, ceux terminés pendant l'absence sont
  signalés sans sonner.
- Lancement avec Windows jamais activé automatiquement ; une seule instance de l'interface ; `--self-test`.
- Aucun compte, aucun réseau, aucune télémétrie. Variable `JELLYTIMER_DATA_DIR` pour déplacer les données.
