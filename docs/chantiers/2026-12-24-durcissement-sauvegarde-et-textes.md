# Chantier JellyTimer — durcissement de la restauration et des textes — 2026-12-24

## Fait

- **Noms de fichiers des sons** : `Sound.from_dict` n'accepte plus qu'un nom simple (lettres, chiffres, espace, `.`, `-`, `_`, parenthèses) terminé par une extension audio connue (`models/sound.py`). Avant, un nom de la forme `D:x.wav` passait le contrôle ; joint au dossier des sons, il désignait un fichier du dossier courant d'un autre lecteur (écriture à la restauration d'une sauvegarde, suppression d'un son, export). La règle vaut pour les sauvegardes et pour les lignes de la base : un son refusé est ignoré, avec un avertissement.
- **Textes** : les noms saisis ou restaurés (alarmes, programmes, minuteurs, sons) ne sont plus interprétés comme du HTML par Qt. `label()`, `WrapCheck`, la bulle de notification, `ask()` et `inform()` passent en texte brut (`ui/widgets.py`, `ui/bubble.py`). Aucun libellé n'utilisait de HTML.
- **Tests de non-régression** (18, tous en échec avant la correction) : noms refusés et acceptés ; restauration qui n'écrit pas hors du dossier des sons (l'écriture est remplacée par un espion, donc le test ne touche jamais un vrai disque) ; ligne de base hostile ignorée au chargement ; libellés et boîtes de message en texte brut.
- `scripts\check.ps1` : ruff, format, mypy, 180 tests réussis (162 auparavant). `scripts\security.ps1` : OK, même exception Pillow. `--self-test` : 9 pages rendues.

## Pas fait

- Rien commité, rien publié. `release/` et `dist/` ne sont pas régénérés : les livrables existants n'ont pas ce correctif.
- Autres points relevés par la revue de sécurité, non traités : préfixes `\t` et `\r` de l'export CSV, chargement d'images distantes par un nom, décodage de fichiers audio non fiables, instance unique sur une machine partagée.
- Aucun test sur un bureau réel. Les sons créés par l'application (`<12 caractères>.<extension>`) respectent la règle ; un son importé autrement dans une base modifiée à la main serait ignoré.
