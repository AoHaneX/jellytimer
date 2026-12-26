# Composants tiers

Le code de JellyTimer est distribué sous licence MIT ; ses illustrations (mascotte, icônes, fond marin) sont réservées
et ses sons sont CC0 (voir [`LICENSE`](LICENSE), livré sous le nom `LICENSE.txt` à côté de `JellyTimer.exe`).

La version Windows autonome (installeur et archive portable) redistribue les composants ci-dessous, chacun sous sa
propre licence. Leurs textes complets sont livrés dans le dossier `licenses\` de l'application installée ou
décompressée ; `scripts\build_windows.ps1` le construit à partir des paquets réellement embarqués.

| Composant | Version | Licence | Emplacement dans la build | Texte complet |
|---|---|---|---|---|
| Qt (QtCore, QtGui, QtWidgets, QtNetwork, QtSvg, greffons) | 6.12.1 | GNU LGPL v3 | `_internal\PySide6\Qt6*.dll`, `plugins\` | `licenses\LGPL-3.0.txt`, `licenses\GPL-3.0.txt` |
| Greffon d'image WebP de Qt (`qwebp`, libwebp) | celui de Qt 6.12.1 | LGPL v3 (greffon), BSD 3 clauses (libwebp) | `_internal\PySide6\plugins\imageformats\` | `licenses\LGPL-3.0.txt` ; libwebp : <https://chromium.googlesource.com/webm/libwebp/+/refs/heads/main/COPYING> |
| PySide6-Essentials, Shiboken6 | 6.12.1 | GNU LGPL v3 | `_internal\PySide6\`, `_internal\shiboken6\` | `licenses\LGPL-3.0.txt`, `licenses\GPL-3.0.txt` |
| Python (interpréteur et bibliothèque standard), avec SQLite, OpenSSL, zlib… | 3.13 | PSF License Version 2, plus les licences de ces composants | `_internal\python313.dll`, `*.pyd`, `base_library.zip` | `licenses\Python-LICENSE.txt` |
| Chargeur de PyInstaller (bootloader) | 6.22.3 | GPL v2 ou ultérieure, avec exception autorisant la distribution de programmes construits | `JellyTimer.exe` | `licenses\PyInstaller-COPYING.txt` |
| miniaudio (liaison Python, avec miniaudio de David Reid et stb_vorbis de Sean Barrett) | 1.73 | MIT | `_internal\_miniaudio*.pyd` | `licenses\miniaudio-LICENSE.txt` |
| cffi (chargement de miniaudio) | 2.1.1 | MIT-0 | `_internal\_cffi_backend*.pyd` | `licenses\cffi-LICENSE.txt` |
| Police Chakra Petch Bold | — | SIL Open Font License 1.1 | `_internal\jellytimer\assets\fonts\` | `licenses\ChakraPetch-OFL.txt` |
| Microsoft Visual C++ Runtime | 14.x | Microsoft Distributable Code | `_internal\VCRUNTIME140*.dll`, `_internal\PySide6\MSVCP140*.dll` | Conditions rappelées dans `licenses\Python-LICENSE.txt` |

La lecture des sons utilise l'API Windows MCI (`winmm.dll`), fournie par le système : rien n'est embarqué pour cela.
miniaudio ne sert qu'à décoder les MP3, FLAC et OGG pour dessiner leur forme d'onde ; il ne joue aucun son.
Pillow sert seulement à fabriquer les icônes pendant le développement et n'est pas embarqué.

Qt est lié dynamiquement (DLL séparées) : un utilisateur peut les remplacer par une version modifiée de la même
bibliothèque, comme l'exige la LGPL v3. Le code source de Qt et de PySide6 est disponible sur <https://code.qt.io/> et
<https://pypi.org/project/PySide6-Essentials/>.
