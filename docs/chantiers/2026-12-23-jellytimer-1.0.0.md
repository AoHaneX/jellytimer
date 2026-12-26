# Chantier JellyTimer 1.0.0 — 2026-12-23

## Fait

- Moteurs (horloge injectable, minuteurs, chronomètre, alarmes, programmes), stockage SQLite, services, API prête pour ReefKit Tools.
- Audio Windows MCI (WAV/MP3 vérifiés), 4 sons originaux CC0 (le son « Sonnerie dynamique » a été retiré).
- Interface : 9 sections, mode compact, zone de notification, fenêtre de sonnerie, raccourcis (globaux optionnels), instance unique.
- Tests : 162 réussis (baseline avant refonte : 139) (`scripts\check.ps1` : ruff, format, mypy, pytest) ; `scripts\security.ps1` : bandit, pip-audit (une exception Pillow documentée).
- Build Windows réel : zip + installeur + SHA256SUMS ; `--self-test` du gel sans Python dans le PATH ; installation silencieuse, auto-test installé et désinstallation vérifiés ; lancement depuis l'archive.
- Interface repensée au format « petit module » (fenêtre sans cadre 400 × 700, minimum 360 × 480, barre de titre, onglets en bas, menu « Plus ») ; chaque page tient à 360 px (test `test_every_page_fits_the_phone_sized_window`) ; 141 tests réussis.
- Mini-fenêtres 260 × 196 ouvertes au lancement d'un minuteur / chrono / session (Pause, Arrêter rouge, Réinitialiser), tiroir « Plus » coulissant, GIF de la mascotte au clic (même taille que l'image fixe, flottant).
- Forme d'onde des MP3, FLAC et OGG (en plus des WAV) via `miniaudio` 1.73 (MIT, + `cffi` MIT-0) : dépendance, notices, `collect_licenses.py`, `security.ps1`, `hiddenimports` du `.spec`, contrôle « waveform decoder » dans `--self-test`, 3 fichiers de test de 2 à 10 Ko dans `tests/data/`.
- Bibliothèque de sons : clé à molette à côté de ▶ (ouvre les réglages du son) ; la molette de la souris ne change plus un champ (spin, liste, curseur) tant qu'il n'est pas cliqué : elle fait défiler la page (`WheelGuard`, filtre d'application).
- Alarmes : l'interrupteur d'une alarme dont toutes les dates sont passées ne se « décochait » pas proprement (elle était réarmée puis rangée aussitôt) : il revient maintenant en arrière et propose de modifier les dates ; l'éditeur refuse d'enregistrer une alarme activée sans date à venir. Nouvelle carte d'alarme : heure en grand avec la date à côté, interrupteur à bascule à droite, pastilles des jours L M M J V S D, prochaine sonnerie et boutons en bas.
- Mini-fenêtres : épingle (premier plan) dans leur en-tête, ouverture sur l'écran du curseur (menu de l'icône inclus), entrée « Afficher / Masquer les mini-fenêtres » du menu de l'icône grisée quand rien ne tourne.
- Documentation complète dans `README.md` et `docs/`.

- Ressources communes ReefKit réutilisées (copies octet pour octet) : jetons, coche, police, icônes Accueil/Historique/Réglages, fond `ocean.png` de Shrimp'It ; pictogrammes de commande à la géométrie partagée avec Narwhave/SquidLink (`ui/icons.py`).

## Pas fait

- Aucune release publiée, aucun tag, aucun dépôt distant ; catalogue ReefKit inchangé (« planned »).
- Pas de forme d'onde pour M4A, AAC, WMA (miniaudio ne les décode pas) : frise simple avec message.
- Signature des exécutables ; anglais ; serveur MCP/CLI ReefKit Tools.
- Test d'écoute réel d'une sonnerie à volume audible, test des raccourcis globaux et de la zone de notification sur le bureau, test sur Windows 10 : non effectués.
- Fond propre à JellyTimer (voir `ASSETS.md`).
- Build `release/` à régénérer : il contient encore l'ancien fond et les anciennes icônes.
