# Packaging Windows

`scripts\build_windows.ps1 [-Tag vX.Y.Z] [-SkipInstaller]` crée `.venv` si besoin, installe l'extra `build` aux
versions de `requirements-tested.txt`, puis :

1. vérifie la version (`packaging\reefkit_release.py version`, et le tag s'il est donné) ;
2. construit avec PyInstaller (`packaging\jellytimer.spec`, dossier, sans console, version Windows intégrée) ;
3. copie `LICENSE.txt`, `THIRD_PARTY_NOTICES.md` et les textes de licence (`packaging\collect_licenses.py`) ;
4. crée `release\JellyTimer-vX.Y.Z-win64.zip` (`JellyTimer.exe` à la racine) et le teste : extraction dans un dossier avec
   espaces et accents, `--self-test` sans Python dans le PATH ni variable `PYTHON*` ;
5. compile l'installeur Inno Setup (`packaging\jellytimer.iss`) : `JellyTimer-vX.Y.Z-setup.exe` ;
6. écrit `SHA256SUMS.txt` et `release-notes.md` (section du `CHANGELOG.md`) et lance l'interface depuis l'archive.

## Installeur

- `AppId` stable `{6CBE0493-0B43-4F21-8BD2-0EA1B35FBF4D}` : ne jamais le changer.
- Sans droits administrateur par défaut (`PrivilegesRequiredOverridesAllowed=dialog`), aucun Python requis.
- Mises à jour et désinstallation conservent `%LOCALAPPDATA%\BlueShrimp\JellyTimer` ; la désinstallation interactive
  propose de la supprimer (défaut : non) et retire toujours la valeur `Run` « JellyTimer ».
- Installation silencieuse : `/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CURRENTUSER`.

## Convention ReefKit

`packaging\release.json` + `packaging\reefkit_release.py` (identique à celui des autres applications) produisent des
fichiers lus par ReefKit Launcher. Les workflows `.github/workflows/checks.yml` et `release.yml` rejouent tout sur
GitHub ; la publication crée seulement un **brouillon**, à publier à la main. Rien n'est publié depuis cette version
du dépôt : le catalogue ReefKit garde JellyTimer à l'état « planned » tant qu'aucune release n'existe.

## Non fait

Signature de code des exécutables ; dépôt GitHub `AoHaneX/jellytimer` (à créer) ; entrée « available » du catalogue.
