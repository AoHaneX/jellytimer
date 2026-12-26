# Ressources graphiques et sonores de JellyTimer

| Ressource | Fichiers | Origine | Licence |
|---|---|---|---|
| Mascotte méduse pixel-art | `assets/branding/jellytimer.png`, `mascot-home.png`, `mascot-notification.png`, `icon-*.png`, `tray-*.png`, `jellytimer.ico` | Dérivées (recadrage à la silhouette, centrage sur toile carrée, réduction Lanczos, proportions conservées ; `scripts/make_icons.py`) de `Shrimpy/Mascottes/Jellytimer.png` | Tous droits réservés (voir `LICENSE`) |
| Animation de la mascotte (clic sur l'Accueil) | `assets/branding/JellyTimer-horloge.gif` (1254 × 1254, 37 images, 3,7 s) | Fournie par l'auteur à partir de la mascotte | Tous droits réservés |
| Fond marin | `assets/backgrounds/ocean.jpeg` (2624 × 1532) | Fond fourni par l'auteur pour JellyTimer. L'application prend le premier fichier trouvé parmi `jellytimer.webp/png/jpeg`, `ocean.jpeg/png/webp` | Tous droits réservés |
| Fond de la fenêtre principale et rayons de lumière | `assets/backgrounds/jellytimer.webp` (941 × 1672), `sunrays.webp` (941 × 1672, transparent) | Fournis par l'auteur le 2026-12-25 (origine de création non précisée), compressés avec Shrimp'It (WebP, qualité 80, sans redimensionnement) ; dessinés en neuf parties puis rayons en mode Screen (`ui/seascape.py`) ; `ocean.jpeg` reste le fond de secours | Tous droits réservés |
| Fond de la fenêtre d'un profil Pomodoro | `assets/backgrounds/pomodoro.webp` (756 × 1344) | Fourni par l'auteur le 2026-12-25 (origine de création non précisée), compressé avec Shrimp'It (WebP, qualité 80, sans redimensionnement) ; dessiné par `ProgramDialog` pour le type Pomodoro seulement | Tous droits réservés |
| Fond des fenêtres d'alarme et de programme (minuteur, séquence, sieste) | `assets/backgrounds/minuteur.webp` (765 × 1312) | Fourni par l'auteur le 2026-12-25 (origine de création non précisée), compressé avec Shrimp'It (WebP, qualité 80, sans redimensionnement) ; dessiné par `AlarmDialog` et par `ProgramDialog` hors Pomodoro | Tous droits réservés |
| Fond de la fenêtre de fin de minuteur ou d'alarme | `assets/backgrounds/fin-sonnerie.webp` (680 × 734) | Fourni par l'auteur le 2026-12-25 (origine de création non précisée), compressé avec Shrimp'It (WebP, qualité 80, sans redimensionnement) ; dessiné par `RingWindow` | Tous droits réservés |
| Fond de la fenêtre d'un son de la bibliothèque | `assets/backgrounds/son.webp` (886 × 1152) | Fourni par l'auteur le 2026-12-25 (origine de création non précisée), compressé avec Shrimp'It (WebP, qualité 80, sans redimensionnement) ; dessiné par `SoundDialog` | Tous droits réservés |
| Fond de la fenêtre de modification d'un minuteur | `assets/backgrounds/minuteur-edition.webp` (932 × 716) | Fourni par l'auteur le 2026-12-25 (origine de création non précisée), compressé avec Shrimp'It (WebP, qualité 80, sans redimensionnement) ; dessiné par `TimerEditDialog` | Tous droits réservés |
| Fond de la fenêtre de choix de dates d'une alarme | `assets/backgrounds/choix-dates.webp` (588 × 686) | Fourni par l'auteur le 2026-12-25 (origine de création non précisée), compressé avec Shrimp'It (WebP, qualité 80, sans redimensionnement) ; dessiné par `DatesPicker` | Tous droits réservés |
| Fond des mini-fenêtres (minuteur, chronomètre, programme) | `assets/backgrounds/mini-fenetre.webp` (960 × 1048) | Fourni par l'auteur le 2026-12-25 (origine de création non précisée), compressé avec Shrimp'It (WebP, qualité 80, sans redimensionnement) ; dessiné par `RunPopup` | Tous droits réservés |
| Fond des fenêtres d'erreur | `assets/backgrounds/error.png` (2000 × 706) | Copie octet pour octet du fond d'erreur d'OctoTap | Tous droits réservés |
| Coche, icônes Accueil, Historique et Réglages ReefKit | `assets/icons/check.png`, `home.png`, `history.png`, `settings.png` | Ressources officielles de ReefKit, copies octet pour octet, identiques dans toutes les applications (`reef-design`, Shrimp'It, ReefKit Launcher, SquidLink) ; un PNG `assets/icons/<nom>.png` l'emporte sur le dessin du même nom | Tous droits réservés |
| Pictogrammes de commande (lecture, arrêt, modifier, dupliquer, supprimer…) | dessinés par `ui/icons.py` | Même géométrie 64 px que Narwhave et SquidLink | MIT |
| Icônes de navigation Minuteurs, Chronomètre, Alarmes, Pomodoro, Programmes, Sons | `assets/icons/timers.png`, `stopwatch.png`, `alarms.png`, `pomodoro.png`, `programs.png`, `sounds.png` | Fournies par l'auteur | Tous droits réservés |
| Boutons de la barre de titre (épingle, fermer, réduire) | `assets/icons/pin.png`, `close.png` (CoralPick/OctoTap, identiques), `minimize.png` (OctoTap) | Ressources ReefKit, copies octet pour octet | Tous droits réservés |
| Sons d'alarme (Douce, Cloche, Énergique, Aquatique, Lever de soleil) et tic-tac de la mascotte (`clock.wav`, hors bibliothèque) | `assets/sounds/*.wav` | Synthèse originale par `scripts/make_sounds.py` (aucun échantillon tiers) | CC0 1.0 |
| Police Chakra Petch Bold | `assets/fonts/chakra-petch-bold.ttf` | Projet Chakra Petch (Cadson Demak) | SIL Open Font License 1.1 (`assets/licenses/chakra-petch-OFL.txt`) |
| Jetons de style Reef | `assets/design/design-tokens.json` | Copie des jetons du système de design Reef | Tous droits réservés |

SHA-256 de la mascotte source utilisée : `e4e00892a5f4dcf8015dcaa577ab42ec6cfa43c215b671e2eb7c304dccb232a3`.

## À créer ou remplacer

- Alléger `pomodoro.png` et `sounds.png` (≈ 4 Mo chacune) si la taille du paquet compte.
- Variantes de la mascotte (sieste, alarme) si souhaité : emplacements `assets/branding/` à ajouter.
