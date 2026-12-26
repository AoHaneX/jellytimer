# Chantier JellyTimer — fonds marins en calques — 2026-12-25

## Fait

- **Fond de la fenêtre principale** (`ui/seascape.py`) : image dessinée en neuf parties (marges 30/30/15/30, pixel art net), rayons de lumière en mode Screen, voile de lisibilité. Images mises à l'échelle en cache.
- **Animation** (`SeascapeAnimator`) : opacité et dérive des rayons (±2 px) sur des cycles de 8 à 14 s, 10 images par seconde au plus, repeinture limitée à la partie haute et seulement si le dessin change ; arrêtée quand la fenêtre est cachée ou réduite, ou quand « Activer les animations » est décoché. Mesure : environ 2 % d'un cœur de plus.
- **Fenêtre d'un profil Pomodoro** (`ProgramDialog`, type Pomodoro seulement) : une seule image (`pomodoro.webp`) sous un voile léger. Un essai avec trois calques (fond, statue, rayons) sur la page Pomodoro et la fenêtre de profil a été fait puis annulé : la page Pomodoro garde le fond principal.
- **Images** compressées avec Shrimp'It, provenance dans `ASSETS.md` (et sa copie embarquée).
- **Bogue corrigé** : le bouton « Plus » n'est plus encadré en même temps que l'onglet ouvert ; il se rallume correctement quand le tiroir est fermé par Échap ou un clic à côté.
- Tests : `tests/test_seascape.py` (bornes de l'animation, image manquante, animation suspendue), bouton « Plus », fenêtre de profil.

## Pas fait

- Les mini-fenêtres gardent l'ancien fond recadré (260 × 196 : des coins de 30 % n'y tiennent pas).
- Rien vu sur le vrai bureau (échelle d'affichage élevée, fluidité à l'œil) ; WebP non vérifié dans l'installateur reconstruit ; `release/` et `dist/` non régénérés.
- Rien publié ; commits locaux seulement.
