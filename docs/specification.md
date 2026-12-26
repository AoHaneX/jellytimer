# Spécification de JellyTimer 1.0

## Produit

Application Windows 10/11 x64 de la suite ReefKit : minuteurs, chronomètre, alarmes, Pomodoro et programmes de temps.
Local d'abord (aucun compte, réseau, télémétrie ni publicité), libre (MIT), interface en français.

## Sections

| Section | Contenu |
|---|---|
| Accueil | mascotte, actions rapides, éléments en cours, prochaine alarme, favoris, activité récente |
| Minuteurs | plusieurs minuteurs simultanés : nom, durée, son, pause/reprise/arrêt/réinitialisation, ±temps, heure de fin, progression, création d'un programme |
| Chronomètre | horloge monotone, tours, meilleur/pire, export CSV, copie, précision 1/100 ou 1/1000 s (présentation) |
| Alarmes | unique, dates précises (une ou plusieurs),  quotidienne, jours choisis, jours ouvrés, week-end ; report ; fenêtre de sonnerie ; alarmes manquées |
| Pomodoro | profils multiples (concentration, pauses courtes/longues, cycles, enchaînement), objectif de session, historique |
| Sieste | préparer une sieste (repos, marge d'endormissement, report, sonnerie), « Mes siestes » (préréglages 30/60/120, favoris, ordre) ; les programmes (pauses, Pomodoro, séquences) n'ont plus de page : favoris sur l'Accueil, Pomodoro et assistants |
| Bibliothèque de sons | 4 sons fournis (« Réveil progressif » par défaut), import WAV/MP3 (autres formats si lisibles), renommer, catégorie, supprimer (références remplacées), préécoute, volume, boucle, durée maximale, extrait début/fin sans modifier l'original |
| Historique | minuteurs, chronomètres, alarmes, sessions ; filtres ; statistiques légères ; export CSV ; effacement |
| Paramètres | volume, son par défaut, notifications, zone de notification, démarrage, illustrations/animations, raccourcis, sauvegarde/restauration, mentions légales |

## Transversal

- Mini-fenêtres (260 × 196, au premier plan en option, ouverture automatique en option) : une par minuteur, chronomètre ou session, avec Pause, Arrêter, Réinitialiser.
- Zone de notification : fermer cache la fenêtre (option), menu avec minuteurs actifs, prochaines alarmes, favoris, arrêt des sonneries, quitter.
- Raccourcis configurables (application) et globaux optionnels (`RegisterHotKey`, conflits détectés, pas de surveillance du clavier).
- Lancement avec Windows : clé `Run` de l'utilisateur, **jamais activé automatiquement**, retiré à la désinstallation.
- Une seule instance de l'interface ; `--self-test`, `--version`, `--background`.
- Persistance : SQLite dans `%LOCALAPPDATA%\BlueShrimp\JellyTimer` ou `JELLYTIMER_DATA_DIR`.
- Identité Reef : panneaux bleu nuit translucides, actions cyan, laiton/cuivre, Segoe UI, titres Chakra Petch, coche
  officielle ReefKit, fond marin provisoire, lisible avec illustrations désactivées.

## Hors périmètre de la 1.0

Anglais (préparé par `tr()`), serveur MCP/CLI ReefKit Tools (livré en 1.1), détection du sommeil, synchronisation, réveil du PC depuis
la veille, signature des exécutables.
