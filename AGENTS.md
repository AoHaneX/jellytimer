# Consignes de développement — JellyTimer

- Application pour Windows 10/11 x64 (PySide6 Widgets, Python 3.11+) ; interface en français, code, identifiants,
  commentaires et docstrings en anglais. Le texte français est la clé de traduction (`i18n.tr`) : l'anglais viendra
  dans `CATALOGUES["en"]`.
- Lire `README.md`, `docs/specification.md`, `docs/architecture.md` et `docs/temps.md` avant de coder.
- Couches : `models/` (données validées, sans Qt), `core/` (moteurs de temps : horloge, compte à rebours, minuteurs,
  chronomètre, alarmes, programmes), `storage/` (SQLite), `services/` (service d'application, audio, bibliothèque de
  sons, sauvegarde, `api.py` et `api_*.py`), `agent.py` (`--api`), `platform/` (Windows : MCI, registre, raccourcis globaux, instance unique),
  `ui/` (Qt). Rien hors `ui/` n'importe Qt, sauf `platform/winevents.py`, `platform/single_instance.py`, `platform/api_channel.py` et `app.py` (imports Qt différés au démarrage). `agent.py` n'importe Qt que dans `_default_call`, à l'appel.
- Le temps passe toujours par l'interface `Clock` (`SystemClock` en production, `FakeClock` en test) ; la durée se
  mesure sur l'horloge monotone, jamais par différence d'horloge murale.
- Les tests ne doivent jamais jouer de vrai son, toucher au vrai registre ou au profil de l'utilisateur, ni enregistrer
  de raccourci global : `tests/conftest.py` isole le profil et interdit `MciBackend`.
- Respecter le Reef Design System (`Reefkit/reef-design/`) sans chemin vers lui en production : les ressources
  utilisées sont copiées dans `src/jellytimer/assets/` avec leur provenance (`ASSETS.md`). La mascotte officielle est
  `Shrimpy/Mascottes/Jellytimer.png` : ne pas la redessiner ni la déformer (`scripts/make_icons.py`).
- Pas de surveillance générale du clavier ; les raccourcis globaux passent uniquement par `RegisterHotKey`.
- Le lancement avec Windows ne s'active jamais tout seul.
- Ne pas ajouter de dépendance inutile ; vérifier licences et compatibilité Windows.
- `services/api.py` (et `api_*.py`) est le contrat de ReefKit Tools, `API_VERSION` dans `assets/agent.json` : ne pas casser
  ses signatures ni ses opérations sans mettre à jour `docs/reefkit-tools.md` (et la version de l'API si le contrat change).
  Un assistant agit **par le service qui tourne** (`JellyTimerApi.call`) : jamais d'écriture directe dans la base,
  jamais de seconde horloge. Suppression = `needs_confirmation` tant que `confirm=true` manque ; réglages d'un assistant =
  liste blanche (jamais `assistant_api`, démarrage automatique ni raccourcis).
- Lancer `scripts/check.ps1` et `scripts/security.ps1` ; signaler explicitement les tests non exécutés. Un correctif de
  bogue s'accompagne d'un test de non-régression.
- Après chaque chantier, une note « fait / pas fait » dans `docs/chantiers/`.
- Ne pas modifier les dépôts d'autres applications sans demande explicite. Ne rien publier (tag, release, distant)
  sans validation.
- Commits : `feat|fix|chore: phrase` en anglais, sans mention d'outil d'IA ni trailer `Co-Authored-By`.
