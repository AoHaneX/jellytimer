# JellyTimer — tests manuels

**178 tests** : 67 essentiels (★), 91 importants (◆), 20 de confort (○). 30 d'entre eux doivent provoquer un message d'erreur ou d'avertissement (⚠).

Cocher la dernière colonne quand le résultat est conforme ; noter l'écart sinon. Les essentiels seuls prennent grossièrement 1 h 30 à 2 h (estimation, attentes comprises).

## Préparation (une fois)

Pour ne pas toucher à tes vraies données, les tests destructifs (restauration, effacement, base corrompue) se font dans un dossier de données de test. Le dossier habituel est `%LOCALAPPDATA%\BlueShrimp\JellyTimer`.

```powershell
# Dossier de données de test + fichiers piégés
$d = "$env:TEMP\jt-essais"
New-Item -ItemType Directory -Force "$d\fichiers" | Out-Null
Set-Content "$d\fichiers\faux.mp3" "ceci n'est pas un mp3"
Set-Content "$d\fichiers\vide.wav" ""
Set-Content "$d\fichiers\sauvegarde-invalide.zip" "pas une archive"
```

```powershell
# Lancer JellyTimer avec les données de test (à faire pour les tests marqués ⚠ destructifs)
cd "C:\chemin\vers\JellyTimer"
$env:JELLYTIMER_DATA_DIR = "$env:TEMP\jt-essais\donnees"; .\Lancer-JellyTimer.bat
```

```powershell
# Lancement normal (tes vraies données)
cd "C:\chemin\vers\JellyTimer"; Remove-Item Env:JELLYTIMER_DATA_DIR -ErrorAction SilentlyContinue; .\Lancer-JellyTimer.bat
```

```powershell
# Démarrage en arrière-plan (test A3) et auto-test (test A4)
$env:PYTHONPATH = "src"; .\.venv\Scripts\pythonw.exe -m jellytimer --background
.\.venv\Scripts\python.exe -m jellytimer --self-test
```

Pour l'installeur et le zip portable (A6, A7), il faut d'abord reconstruire : `powershell -NoProfile -File scripts\build_windows.ps1`.

Pour les tests d'heure : prévoir quelques minutes d'attente (alarme à +2 min, minuteur de 30 s, session Pomodoro courte).


## A. Lancement, installation, démarrage (8)

| N° | Prio | Action | Résultat attendu | OK |
|---|---|---|---|---|
| A1 | ★ | Lancer avec `Lancer-JellyTimer.bat`. | Fenêtre portrait ~400 × 700 sans cadre, fond marin, mascotte qui flotte doucement ; l'icône apparaît dans la zone de notification. | ☐ |
| A2 | ★ | Relancer le `.bat` pendant que l'application tourne (aussi quand elle est cachée dans la zone de notification). | Aucune deuxième instance : la fenêtre existante réapparaît au premier plan. | ☐ |
| A3 | ◆ | Lancer avec `--background` (commande dans la préparation). | Seule l'icône de la zone de notification apparaît, pas de fenêtre ; un clic sur l'icône l'ouvre. | ☐ |
| A4 | ○ | Lancer `python -m jellytimer --self-test` (commande dans la préparation). | Rapport JSON avec 7 contrôles « ok » (fichiers, police, audio, décodeur, stockage, fenêtre…). | ☐ |
| A5 | ◆ | Dossier de données vide (essai avec `JELLYTIMER_DATA_DIR` sur un dossier neuf) : lancer. | L'application démarre ; les programmes préréglés (Pomodoro classique, Pause 5 min, Sieste 2 h…) sont présents ; aucun message d'erreur. | ☐ |
| A6 | ◆ | Après reconstruction : installer avec l'installeur `JellyTimer-v1.0.0-setup.exe`, lancer, puis désinstaller. | Raccourci créé, application fonctionnelle, désinstallation propre (dossier d'installation supprimé ; données utilisateur conservées). | ☐ |
| A7 | ◆ | Après reconstruction : décompresser le zip portable dans un dossier avec espaces et accents (ex. `C:\Essais é\JT`), lancer `JellyTimer.exe`. | L'application démarre, sons et polices présents, formes d'onde MP3/FLAC/OGG affichées. | ☐ |
| A8 | ○ | Si possible : lancer sur Windows 10. | Même comportement que sous Windows 11 (jamais testé sur Windows 10 jusqu'ici). | ☐ |

## B. Fenêtre principale (14)

| N° | Prio | Action | Résultat attendu | OK |
|---|---|---|---|---|
| B1 | ★ | Glisser la barre de titre. | La fenêtre se déplace (aimantation Windows comprise). | ☐ |
| B2 | ★ | Redimensionner par la poignée en bas à droite, jusqu'au minimum. | Minimum 360 × 480 ; aucune barre de défilement horizontale sur aucune page ; rien n'est coupé. | ☐ |
| B3 | ◆ | Rendre la fenêtre large, puis visiter chaque page. | Le contenu s'adapte, sans débordement. | ☐ |
| B4 | ◆ | Cliquer l'épingle de la barre de titre, ouvrir une autre fenêtre par-dessus, quitter/relancer. | Épinglée : reste au premier plan ; l'état est mémorisé au redémarrage ; désépinglée : peut passer derrière. | ☐ |
| B5 | ◆ | Cliquer « Réduire ». | La fenêtre se réduit ; elle revient par la barre des tâches ou l'icône. | ☐ |
| B6 | ★ | Avec « Fermer la fenêtre sans arrêter l'application » coché : cliquer la croix. | La fenêtre disparaît, l'application continue (icône présente, minuteurs et alarmes actifs). La première fois : bulle « JellyTimer continue en arrière-plan… ». | ☐ |
| B7 | ★ | Même réglage décoché, rien en cours : cliquer la croix. | L'application se ferme, sans question. | ☐ |
| B8 | ★⚠ | Même réglage décoché, un minuteur en cours : cliquer la croix. | Question « Quitter JellyTimer » avec le bouton « Quitter » en rouge et « Rester » ; « Rester » annule, « Quitter » ferme et ne laisse aucun processus (Gestionnaire des tâches). | ☐ |
| B9 | ★ | Onglets du bas : Accueil, Minuteurs, Chrono, Alarmes, Pomodoro. | Chaque onglet ouvre sa page, l'onglet actif est surligné. | ☐ |
| B10 | ◆ | Cliquer « Plus ». | Un tiroir glisse depuis la droite avec Sieste, Sons, Historique, Paramètres ; clic en dehors, Échap ou second clic sur « Plus » le ferme. | ☐ |
| B11 | ○ | Cliquer l'engrenage de la barre de titre. | Ouvre les Paramètres. | ☐ |
| B12 | ○ | Page Accueil : cliquer la mascotte ; la laisser flotter ; désactiver les animations dans les Paramètres. | Le GIF joue une fois à la taille de l'image fixe ; la mascotte flotte en continu sans saut ; animations désactivées : elle reste immobile. | ☐ |
| B13 | ○ | Provoquer un message (ex. relancer avec un chrono qui tournait). | Une bulle à côté de la mascotte apparaît au-dessus des onglets, disparaît seule, un clic la ferme. | ☐ |
| B14 | ◆ | Déplacer/redimensionner la fenêtre, quitter, relancer. | Position mémorisée, format portrait conservé. | ☐ |

## C. Accueil (5)

| N° | Prio | Action | Résultat attendu | OK |
|---|---|---|---|---|
| C1 | ★ | Cartes « Actions rapides » : Minuteur 1/5/10 min, Chronomètre, Pomodoro, Sieste. | Chaque bouton lance l'élément correspondant (minuteur démarré + mini-fenêtre, chrono, session…). | ☐ |
| C2 | ★ | « Programmes favoris » : lancer un favori ; sans favori. | Le favori démarre ; sans favori, le texte invite à en marquer un (★). | ☐ |
| C3 | ◆ | Carte « En cours » avec un minuteur, une session, le chrono. | Les éléments actifs s'affichent avec leur temps, mis à jour en direct ; « (en pause) » pour une pause. | ☐ |
| C4 | ◆ | Carte « Prochaine alarme ». | Affiche la prochaine sonnerie correcte ; sans alarme : « Aucune alarme programmée. ». | ☐ |
| C5 | ○ | Cartes « Activité récente » et « Concentration aujourd'hui ». | Se remplissent après un minuteur/une session ; vide : « Pas encore d'activité. » et « Rien en cours. ». | ☐ |

## D. Minuteurs (20)

| N° | Prio | Action | Résultat attendu | OK |
|---|---|---|---|---|
| D1 | ★ | Saisir 5 min + un nom, « Créer et démarrer ». | Carte créée, compte à rebours, mini-fenêtre ouverte, « Fin estimée à HH:MM » correcte. | ☐ |
| D2 | ◆ | « Créer sans démarrer ». | Carte « Prêt », rien ne démarre, pas de mini-fenêtre. | ☐ |
| D3 | ★⚠ | Durée à 0 puis « Créer et démarrer ». | Message d'erreur « Durée invalide — Choisissez une durée d'au moins une seconde. » ; aucun minuteur créé. | ☐ |
| D4 | ○⚠ | Durée maximum (24 h) puis dépasser la limite. | 24 h acceptées ; au-delà impossible à saisir ou refusé avec un message. | ☐ |
| D5 | ★ | Pause puis Reprendre. | Le décompte s'arrête puis reprend au même temps ; libellés « En pause » / « En cours ». | ☐ |
| D6 | ★ | « Arrêter ». | Le minuteur revient à sa durée initiale ; la mini-fenêtre se ferme ; l'historique note « annulé ». | ☐ |
| D7 | ◆ | « Réinitialiser » sur un minuteur en cours. | Le décompte repart de la durée complète et continue. | ☐ |
| D8 | ◆ | Flèche ▾ d'une carte de minuteur : ajuster de −5, −1, +1, +5 et +10 min ; retirer plus que le temps restant (en marche, en pause, jamais lancé). | Le temps change de la valeur annoncée et la fin estimée suit ; au-delà du temps restant, le minuteur sonne aussitôt. | ☐ |
| D9 | ★ | Lancer 3 minuteurs en même temps. | Chacun a sa carte et sa mini-fenêtre, les temps sont indépendants et justes. | ☐ |
| D10 | ★ | Laisser un minuteur (30 s) arriver à zéro. | Fenêtre de sonnerie, son, notification Windows ; « Arrêter » coupe le son ; le minuteur apparaît « Terminé » avec « Relancer » ; l'historique « terminé ». | ☐ |
| D11 | ◆ | Minuteur avec son en boucle et durée maximale courte (ex. 10 s), ne pas répondre. | La sonnerie s'arrête seule à la durée maximale ; la fenêtre de sonnerie se ferme ou l'indique. | ☐ |
| D12 | ◆⚠ | Crayon « Modifier » (nom, durée, son) minuteur à l'arrêt, puis en cours. | À l'arrêt : modifications enregistrées. En cours : durée verrouillée avec « La durée ne peut être modifiée que lorsque le minuteur est arrêté. ». | ☐ |
| D13 | ◆ | Choisir un son, « Silencieux », « Son par défaut » dans « Son de fin » ; bouton « Son… ». | Le son choisi est utilisé à la fin ; silencieux : aucun son mais la fenêtre apparaît. | ☐ |
| D14 | ◆ | Bouton disquette « Enregistrer comme programme ». | Message « Programme « … » créé (…) » ; le programme apparaît dans les favoris de l'Accueil s'il est marqué favori. | ☐ |
| D15 | ◆ | Supprimer un minuteur (en cours, puis arrêté). | Disparaît ; le minuteur en cours supprimé n'apparaît plus dans les mini-fenêtres ni la zone de notification. | ☐ |
| D16 | ★ | Bouton « Ouvrir dans une mini-fenêtre » d'un minuteur. | La mini-fenêtre s'ouvre (ou revient) ; fermée à la main, elle ne se rouvre pas toute seule. | ☐ |
| D17 | ★ | Minuteur en cours, quitter l'application (avec confirmation), relancer. | Le minuteur est restauré avec le bon temps restant (ou « Terminé » s'il a dépassé). | ☐ |
| D18 | ◆ | Minuteur de 1 min, quitter, attendre 2 min, relancer. | Au relancement : le minuteur apparaît terminé / l'historique est cohérent, aucune erreur. | ☐ |
| D19 | ◆ | Minuteur en cours puis mise en veille du PC quelques minutes. | Au réveil, le temps restant tient compte de la veille (pas de blocage ni de valeur absurde). | ☐ |
| D20 | ◆ | Molette de la souris au-dessus du champ de durée (sans cliquer), puis après avoir cliqué dedans. | Sans clic : la page défile, la valeur ne bouge pas. Après clic : la molette modifie la valeur. | ☐ |

## E. Mini-fenêtres (12)

| N° | Prio | Action | Résultat attendu | OK |
|---|---|---|---|---|
| E1 | ★ | Démarrer un minuteur depuis la page. | Mini-fenêtre 260 × 196 sans cadre, coin droit de l'écran où se trouve la souris, gros chiffres lisibles, barre de progression. | ☐ |
| E2 | ★ | Boutons Pause/Reprendre, Arrêter (rouge), Réinitialiser. | Chacun agit sur le minuteur ; « Arrêter » ferme la mini-fenêtre ; les textes sont lisibles. | ☐ |
| E3 | ★ | Croix de la mini-fenêtre. | Elle se ferme sans arrêter le minuteur et ne se rouvre pas ; le minuteur continue dans la page. | ☐ |
| E4 | ★ | Épingle on/off, avec une autre application plein écran ou une fenêtre qui la recouvre. | Épinglée : reste au-dessus ; désépinglée : peut passer derrière ; le choix est conservé pour les prochaines mini-fenêtres. | ☐ |
| E5 | ◆ | Glisser la mini-fenêtre avec la souris. | Elle se déplace n'importe où (clic sur le fond), sans clignotement. | ☐ |
| E6 | ◆ | Lancer 3 minuteurs. | Les mini-fenêtres s'empilent sans se chevaucher. | ☐ |
| E7 | ◆ | Deux écrans : démarrer un favori depuis le menu de l'icône, puis depuis la page, en ayant la souris sur l'un puis l'autre écran. | La mini-fenêtre s'ouvre sur l'écran où est la souris. | ☐ |
| E8 | ◆ | Décocher « Ouvrir une mini-fenêtre au lancement… » dans les Paramètres, démarrer un minuteur. | Aucune mini-fenêtre ne s'ouvre ; le bouton de la page l'ouvre toujours. | ☐ |
| E9 | ◆ | Chronomètre : le démarrer ; puis bouton « ouvrir dans une fenêtre » ; boutons Tour et Pause de la mini-fenêtre. | Le chrono ne s'ouvre jamais seul ; le bouton l'ouvre ; Tour enregistre un tour visible dans la page. | ☐ |
| E10 | ◆ | Session Pomodoro : mini-fenêtre, « Continuer » et « Phase suivante ». | S'ouvre au lancement ; les boutons agissent sur la session. | ☐ |
| E11 | ◆ | Raccourci Ctrl+Maj+K (fenêtre active, puis application en arrière-plan). | Masque toutes les mini-fenêtres si elles sont visibles, sinon en ouvre une par élément actif ; rien en cours : message « Rien en cours. ». | ☐ |
| E12 | ◆ | Laisser le minuteur finir avec la mini-fenêtre ouverte. | La mini-fenêtre se ferme et la fenêtre de sonnerie prend le relais. | ☐ |

## F. Chronomètre (10)

| N° | Prio | Action | Résultat attendu | OK |
|---|---|---|---|---|
| F1 | ★ | Démarrer, Pause, Reprendre. | Centièmes affichés, temps juste, boutons cohérents. | ☐ |
| F2 | ★ | « Tour » plusieurs fois. | Lignes N° / Tour / Cumulé ajoutées ; meilleur et pire tours repérés. | ☐ |
| F3 | ◆ | « Arrêter ». | Le chrono s'arrête et une entrée « chronomètre » apparaît dans l'Historique. | ☐ |
| F4 | ◆ | « Réinitialiser ». | Retour à 00:00.00, tours effacés. | ☐ |
| F5 | ◆ | Sélectionner un tour : « Supprimer le tour » ; « Copier », puis coller dans un éditeur. | Le tour disparaît ; le texte collé contient les tours. | ☐ |
| F6 | ◆ | « Exporter en CSV » dans un dossier normal. | Fichier créé ; ouvert dans Excel, accents corrects. | ☐ |
| F7 | ◆⚠ | « Exporter en CSV » vers un emplacement refusé (ex. `C:\Windows\System32`) ou un fichier ouvert dans Excel. | Message « Export impossible » avec la raison ; l'application reste utilisable. | ☐ |
| F8 | ○ | Chrono à l'arrêt : regarder Tour et Arrêter. | Textes lisibles même désactivés. | ☐ |
| F9 | ○ | Laisser tourner plus d'une heure (ou simuler). | Affichage au format heures:minutes:secondes correct, sans décalage visible. | ☐ |
| F10 | ◆ | Chrono en marche, quitter, relancer. | Restauré en pause à son dernier temps enregistré, avec une bulle d'explication. | ☐ |

## G. Alarmes (22)

| N° | Prio | Action | Résultat attendu | OK |
|---|---|---|---|---|
| G1 | ★ | « Nouvelle alarme » : ouvrir le formulaire. | Fenêtre portrait à droite de la principale ; valeurs par défaut 08:00, sonnerie 30 s, report 5 min ; son par défaut « Réveil progressif ». | ☐ |
| G2 | ★ | Mode « prochaine fois » : régler l'heure à +2 min, enregistrer, attendre. | La carte indique « Prochaine : aujourd'hui à HH:MM » ; à l'heure : fenêtre de sonnerie + son + notification ; l'alarme se désactive ensuite. | ☐ |
| G3 | ◆ | Mode « dates » : ajouter une date avec « + », avec le calendrier (clic ajoute, second clic retire), retirer une date. | La liste se met à jour (« {n} date(s) choisie(s) ») ; la date tapée est ajoutée même sans avoir appuyé sur « + ». | ☐ |
| G4 | ★ | Mode « jours » : cocher/décocher des jours. | Les pastilles L M M J V S D de la carte suivent ; « Tous les jours », « Jours ouvrés », « Week-end » reconnus. | ☐ |
| G5 | ★⚠ | Mode « jours » sans aucun jour, enregistrer. | Message « Choisissez au moins un jour » ; rien n'est enregistré. | ☐ |
| G6 | ◆⚠ | Mode « dates » sans date, enregistrer. | Message « Ajoutez au moins une date » ; rien n'est enregistré. | ☐ |
| G7 | ★⚠ | Alarme à dates toutes passées, « Alarme activée » cochée, enregistrer. | Refus avec « Alarme sans date à venir : toutes les dates sont passées… » ; rien n'est enregistré. | ☐ |
| G8 | ★⚠ | Interrupteur d'une alarme dont toutes les dates sont passées. | L'interrupteur revient sur désactivé et la question « Modifier ses dates pour l'activer ? » s'affiche ; « Modifier » ouvre le formulaire, « Plus tard » ferme. | ☐ |
| G9 | ★ | Interrupteur on/off d'une alarme normale. | Basculement immédiat ; « Prochaine : … » correct ; « Désactivée » quand elle est éteinte ; état mémorisé après redémarrage. | ☐ |
| G10 | ◆ | Regarder la carte : heure en grand, date/répétition à côté, nom, pastilles, boutons. | Tout est lisible, rien ne déborde ; nom de 80 caractères sans espace : pas de barre horizontale. | ☐ |
| G11 | ◆ | Bouton Dupliquer. | Nouvelle alarme « … (copie) » identique. | ☐ |
| G12 | ◆ | Bouton Supprimer. | Confirmation puis suppression ; « Annuler » ne supprime pas. | ☐ |
| G13 | ★ | Sonnerie : « Arrêter » (rouge) ; puis « Reporter » 5/10/15 min. | Arrêter coupe le son et ferme ; Reporter ferme et l'alarme sonne à nouveau après le délai choisi. | ☐ |
| G14 | ◆ | Ne pas répondre à une sonnerie (durée 30 s). | La sonnerie s'arrête seule ; l'alarme est notée comme sans réponse (« La sonnerie s'est arrêtée sans réponse de votre part. »). | ☐ |
| G15 | ◆ | Alarme quotidienne et alarme jours : laisser passer une sonnerie. | Quotidienne/jours : se réarme pour la suivante. Unique/dates : se désactive après la dernière. | ☐ |
| G16 | ★ | Application cachée dans la zone de notification (croix), alarme à +2 min. | Elle sonne quand même, la fenêtre de sonnerie apparaît au premier plan. | ☐ |
| G17 | ★ | Application fermée puis relancée 5 min après l'heure (dans la grâce de 15 min). | L'alarme sonne en retard au lancement. | ☐ |
| G18 | ★⚠ | Application fermée puis relancée plus de 15 min après l'heure. | Message « Alarmes manquées » avec le détail ; la liste est visible sur la page Alarmes. | ☐ |
| G19 | ○ | « Effacer cette liste » dans « Alarmes manquées récemment ». | La liste disparaît. | ☐ |
| G20 | ◆ | Choisir un son, régler le volume, préécouter dans le formulaire. | Le son se joue ; « Silencieux » : aucun son. | ☐ |
| G21 | ○ | Texte « JellyTimer ne peut pas sonner si l'ordinateur est éteint… ». | Le message d'information est présent en bas de page. | ☐ |
| G22 | ○ | Changer l'heure de Windows de +1 h puis −1 h (ensuite la remettre). | Pas de sonnerie folle ni de plantage ; les alarmes à venir sont recalculées. | ☐ |

## H. Pomodoro (11)

| N° | Prio | Action | Résultat attendu | OK |
|---|---|---|---|---|
| H1 | ★ | Profil « classique » : « Démarrer une session ». | Phase de concentration démarre, « Session 1/4 », mini-fenêtre ; les phases s'enchaînent. | ☐ |
| H2 | ◆ | Saisir un objectif (facultatif) avant de démarrer. | L'objectif apparaît dans l'Historique. | ☐ |
| H3 | ◆ | Pause, Reprendre. | Fonctionnent ; libellés corrects. | ☐ |
| H4 | ◆ | Décocher « Enchaîner automatiquement », finir une phase. | La session attend ; « Continuer » lance la phase suivante. | ☐ |
| H5 | ◆ | « Phase suivante ». | Termine la phase en cours maintenant ; passe à la suivante. | ☐ |
| H6 | ◆⚠ | « Réinitialiser » (abandonner) la session. | Question « Abandonner la session en cours ? » ; confirmée : enregistrée comme annulée ; « Annuler » : continue. | ☐ |
| H7 | ◆⚠ | Nouveau / Modifier / Dupliquer profil (durées, cycles, sons). | Le profil est enregistré et utilisable ; valeurs absurdes refusées avec « Programme invalide ». | ☐ |
| H8 | ◆⚠ | Supprimer un profil, puis tous. | Confirmation ; le dernier supprimé : « Aucun profil Pomodoro : créez-en un. ». | ☐ |
| H9 | ◆ | Sons de « début de pause » et de « fin de concentration ». | Chaque transition joue le son choisi. | ☐ |
| H10 | ★ | Terminer une session complète (profil court de test, ex. 1 min). | Historique « terminée », « Concentration aujourd'hui » mis à jour sur l'Accueil. | ☐ |
| H11 | ◆ | Session en cours, quitter l'application, relancer. | La session est restaurée avec la bonne phase et le bon temps. | ☐ |

## I. Sieste (7)

| N° | Prio | Action | Résultat attendu | OK |
|---|---|---|---|---|
| I1 | ★ | Plus > Sieste. | « Préparer une sieste » puis « Mes siestes » (30 min, 1 h, 2 h) avec leurs boutons. | ☐ |
| I2 | ★ | Durée de repos, marge d'endormissement, report de sonnerie ; lire le texte récapitulatif. | « Endormissement : X min + repos : Y min → sonnerie après Z min, vers HH:MM » correct ; aucune prétention de détecter le sommeil. | ☐ |
| I3 | ◆ | « Démarrer la sieste » avec une durée courte (2 min). | Compte à rebours, sonnerie progressive qui monte en volume, report possible si réglé. | ☐ |
| I4 | ◆ | « Enregistrer ». | Message « Sieste enregistrée dans « Mes siestes ». » ; elle apparaît dans la liste et sur l'Accueil. | ☐ |
| I5 | ◆ | Dans « Mes siestes » : Lancer, Modifier, Dupliquer, Monter, Descendre, Supprimer (ou clic droit). | Chaque action fonctionne ; la suppression demande confirmation. | ☐ |
| I6 | ◆ | Supprimer une sieste prédéfinie puis « Restaurer les siestes prédéfinies » ; le refaire sans rien à restaurer. | Message « {n} sieste(s) restaurée(s). » avec le bon nombre ; 0 si rien à restaurer. | ☐ |
| I7 | ★ | Menu de l'icône > « Démarrer un favori » > un favori de type minuteur, puis de type Pomodoro. | Le minuteur ou la session démarre ; la mini-fenêtre s'ouvre ; la page correspondante est à jour. | ☐ |

## J. Bibliothèque de sons (14)

| N° | Prio | Action | Résultat attendu | OK |
|---|---|---|---|---|
| J1 | ★ | Ouvrir la page. | Quatre sons fournis (Notification douce, Cloche, Son aquatique, Réveil progressif) avec leur durée ; pas de « Sonnerie dynamique ». | ☐ |
| J2 | ★ | ▶ sur un son, ▶ sur un autre, puis changer de page. | Un seul son à la fois ; le second clic sur le même arrête ; quitter la page arrête la lecture. | ☐ |
| J3 | ★ | « Importer des sons… » avec un WAV, un MP3, un FLAC, un OGG (sélection multiple). | Les fichiers apparaissent avec leur durée ; l'original n'est pas modifié ; ils sont jouables. | ☐ |
| J4 | ◆⚠ | Importer un M4A, un WMA et un AAC. | Importés si Windows sait les lire (sinon message d'erreur clair) ; la fenêtre du son affiche « Pas de forme d'onde pour ce format ». | ☐ |
| J5 | ★⚠ | Importer un faux fichier (`faux.mp3` créé par la préparation) et un fichier vide. | Message « Import impossible pour certains fichiers » avec le nom et la raison ; les bons fichiers de la sélection sont importés. | ☐ |
| J6 | ◆ | Importer un fichier situé dans un dossier avec accents/espaces. | Importé ; forme d'onde affichée (MP3/FLAC/OGG). | ☐ |
| J7 | ★ | Clé à molette (ou double-clic) sur un son. | Fenêtre du son : nom, forme d'onde (WAV/MP3/FLAC/OGG), lignes verte et rouge, volume, usage, supprimer, enregistrer. | ☐ |
| J8 | ★ | Déplacer les lignes verte (début) et rouge (fin), « Préécouter », « Enregistrer ». | La préécoute joue la partie choisie avec une tête de lecture ; après enregistrement, une alarme/un minuteur qui l'utilise ne joue que cette partie. | ☐ |
| J9 | ◆ | Changer le volume du son et préécouter. | Le volume change à l'écoute et sur l'usage réel. | ☐ |
| J10 | ◆ | Renommer un son. | Le nouveau nom apparaît dans la liste et dans les choix de son des alarmes/minuteurs. | ☐ |
| J11 | ★⚠ | Supprimer un son utilisé par une alarme ou un minuteur. | Message listant l'usage (« Utilisé par … ») et « Ces réglages passeront au son par défaut. » ; confirmé : références remplacées, fichier supprimé, original intact. | ☐ |
| J12 | ◆⚠ | Supprimer à la main le fichier d'un son importé (dossier des données > sounds), puis ▶ dans la page. | Ligne marquée ⚠ ; « Lecture impossible — Le fichier audio est introuvable. » ; pas de plantage. | ☐ |
| J13 | ◆ | Ouvrir un son fourni. | Le nom et les réglages s'affichent ; il n'est pas supprimable (ou la suppression est refusée proprement) ; « Son fourni avec JellyTimer… ». | ☐ |
| J14 | ◆⚠ | Aucun périphérique audio (casque débranché/son désactivé) puis ▶. | Message « Lecture impossible » ou lecture silencieuse sans plantage. | ☐ |

## K. Historique (8)

| N° | Prio | Action | Résultat attendu | OK |
|---|---|---|---|---|
| K1 | ★ | Terminer, annuler un minuteur, faire un chrono et une session. | Une ligne par événement avec type, nom, date, durée prévue/réelle, état (terminé/annulé). | ☐ |
| K2 | ◆ | Filtres : type, recherche par nom, « Entre le … et le … ». | La liste se filtre correctement ; effacer les filtres la restaure. | ☐ |
| K3 | ◆ | Lire le résumé « Temps de concentration » : « Aujourd'hui », « Sur 7 jours », « Séances terminées ». | Les chiffres correspondent aux entrées. | ☐ |
| K4 | ○ | Section « Par programme, sur 90 jours ». | S'affiche et totalise correctement. | ☐ |
| K5 | ◆ | Sélectionner des entrées : « Supprimer la sélection ». | Confirmation « Supprimer {n} entrée(s) ? » ; les lignes disparaissent. | ☐ |
| K6 | ◆⚠ | « Tout effacer… ». | Confirmation « Effacer tout l'historique ? Cette action est définitive. » ; confirmée : vide ; « Annuler » : rien ne change. | ☐ |
| K7 | ◆⚠ | « Exporter en CSV… » vers un dossier normal, puis vers un fichier ouvert dans Excel ou un dossier refusé. | Normal : CSV correct, accents lisibles, un nom commençant par « = » n'est pas interprété comme formule. Sinon : message « Export impossible ». | ☐ |
| K8 | ○ | Historique vide. | Page vide sans erreur, résumé à zéro. | ☐ |

## L. Paramètres (17)

| N° | Prio | Action | Résultat attendu | OK |
|---|---|---|---|---|
| L1 | ★ | « Volume général » + « Tester ». | Le curseur change le volume ; « Tester » joue le son par défaut à ce volume. | ☐ |
| L2 | ★ | Changer « Son de notification par défaut », créer une alarme/un minuteur « Son par défaut ». | Le nouveau son par défaut est utilisé ; la valeur est conservée au redémarrage. | ☐ |
| L3 | ★ | « Fermer la fenêtre sans arrêter l'application » : cocher/décocher. | Voir B6 à B8 : la croix cache ou quitte selon le réglage. | ☐ |
| L4 | ◆⚠ | « Démarrer avec Windows (en arrière-plan) » : cocher, vérifier dans Gestionnaire des tâches > Démarrage, décocher. | Entrée JellyTimer ajoutée puis retirée ; au redémarrage de Windows, l'icône apparaît sans fenêtre quand c'est coché. | ☐ |
| L5 | ◆ | « Notifications Windows » décoché, laisser finir un minuteur. | Plus de notification système ; la fenêtre de sonnerie et le son restent. | ☐ |
| L6 | ◆ | « Ouvrir une mini-fenêtre au lancement… » décoché/coché. | Voir E8 : l'ouverture automatique suit le réglage. | ☐ |
| L7 | ○ | « Activer les animations » décoché. | La mascotte et les transitions arrêtent de bouger. | ☐ |
| L8 | ◆ | Raccourcis : consulter la liste, modifier un raccourci, ajouter, retirer (« Aucun raccourci »), « Rétablir les raccourcis ». | Les changements sont enregistrés ; « Rétablir » remet les valeurs d'origine. | ☐ |
| L9 | ◆⚠ | Donner le même raccourci à deux actions, ou un raccourci déjà pris par Windows. | Avertissement « ⚠ Conflit avec : … » ; le raccourci global ne s'active pas. | ☐ |
| L10 | ★ | Raccourcis globaux (« Global actif ») avec JellyTimer en arrière-plan. | Les actions (afficher/masquer, mini-fenêtres…) fonctionnent même sans le focus. | ☐ |
| L11 | ◆ | « Sauvegarder… » vers un dossier normal. | Message « Sauvegarde enregistrée. » ; un fichier `jellytimer-sauvegarde-AAAAMMJJ.zip` existe. | ☐ |
| L12 | ◆⚠ | « Sauvegarder… » vers un dossier refusé. | Message « Sauvegarde impossible » avec la raison. | ☐ |
| L13 | ★ | « Restaurer… » avec la sauvegarde précédente (dans un dossier de données de test). | Question de confirmation ; confirmée : alarmes, programmes, sons, historique, réglages retrouvés ; message de réussite. | ☐ |
| L14 | ★⚠ | « Restaurer… » avec un fichier qui n'est pas une sauvegarde (`sauvegarde-invalide.zip` de la préparation). | Message « Restauration impossible » ; les données actuelles ne sont pas touchées. | ☐ |
| L15 | ◆ | « Réinitialiser les préférences ». | Confirmation ; préférences d'origine ; alarmes, programmes, historique, sons conservés. | ☐ |
| L16 | ○ | « Ouvrir le dossier » des données. | L'Explorateur s'ouvre sur le bon dossier. | ☐ |
| L17 | ○ | « Licences et mentions » et « À propos ». | Fenêtre de licences complète (Qt, Python, miniaudio…) ; version 1.0.0 affichée. | ☐ |

## M. Zone de notification (clic droit sur l'icône) (8)

| N° | Prio | Action | Résultat attendu | OK |
|---|---|---|---|---|
| M1 | ★ | Clic gauche sur l'icône. | La fenêtre s'ouvre et passe au premier plan. | ☐ |
| M2 | ★ | Clic droit : lire le menu. | Entrées : Ouvrir JellyTimer, Afficher/Masquer les mini-fenêtres, Minuteurs actifs (n), Prochaines alarmes, Démarrer un favori, Arrêter les sonneries, Quitter JellyTimer ; survol bleu et texte aligné. | ☐ |
| M3 | ◆ | « Afficher/Masquer les mini-fenêtres » : rien en cours, puis avec un minuteur. | Grisé quand rien ne tourne ; sinon bascule et le libellé change (« Masquer » / « Afficher »). | ☐ |
| M4 | ◆ | « Minuteurs actifs (n) » et « Prochaines alarmes » avec du contenu, puis sans. | Listes exactes ; sans contenu : « Aucun minuteur actif » / « Aucune alarme programmée » grisés ; un clic ouvre la page. | ☐ |
| M5 | ★ | « Démarrer un favori » (cf. I11). | Le minuteur/la session démarre et la mini-fenêtre apparaît. | ☐ |
| M6 | ◆ | « Arrêter les sonneries » pendant qu'une alarme sonne, puis sans sonnerie. | Coupe le son et ferme la fenêtre ; sinon l'entrée est grisée. | ☐ |
| M7 | ★ | « Quitter JellyTimer » avec un minuteur en cours, puis sans. | Avec : confirmation (« Quitter » rouge) ; sans : ferme directement ; l'icône disparaît de la zone de notification. | ☐ |
| M8 | ○ | Passer la souris sur l'icône. | L'infobulle résume ce qui tourne (minuteurs, prochaine alarme). | ☐ |

## N. Robustesse et cas d'erreur système (10)

| N° | Prio | Action | Résultat attendu | OK |
|---|---|---|---|---|
| N1 | ★⚠ | Dans un dossier de test : fermer l'application, remplacer `jellytimer.db` par du texte (préparation), relancer. | L'application démarre ; message « La base de données était endommagée… » ; l'ancien fichier est conservé sous `*.corrupt-<date>`. | ☐ |
| N2 | ◆⚠ | Rendre le dossier de données inaccessible (dossier de test en lecture seule) et lancer. | Message « Impossible d'ouvrir les données de JellyTimer » ; pas de plantage silencieux. | ☐ |
| N3 | ★ | Tuer `pythonw.exe`/`JellyTimer.exe` dans le Gestionnaire des tâches pendant un minuteur, relancer. | Le minuteur est restauré ; aucune corruption ; message éventuel d'alarme manquée. | ☐ |
| N4 | ◆⚠ | Alarme utilisant un son importé dont le fichier a été supprimé. | Elle sonne quand même avec le son par défaut (un message « Son introuvable ou illisible » peut s'afficher). | ☐ |
| N5 | ◆⚠ | Désactiver tout périphérique audio (ou sortie coupée) et faire sonner un minuteur. | La fenêtre de sonnerie apparaît quand même ; l'application reste utilisable et indique « Aucun son n'a pu être joué ». | ☐ |
| N6 | ◆ | Mise à l'échelle Windows 125 % et 150 %. | Tout reste lisible, aucun bouton coupé dans la fenêtre principale, les mini-fenêtres et les formulaires. | ☐ |
| N7 | ◆ | Avec un nom d'utilisateur Windows/chemin contenant des accents, lancer et importer un MP3. | Fonctionne, forme d'onde affichée. | ☐ |
| N8 | ○ | Mode sombre/clair de Windows. | L'interface reste identique (thème marin propre à ReefKit). | ☐ |
| N9 | ◆ | Changer l'heure de Windows pendant un minuteur. | Le minuteur suit l'horloge monotone : durée juste, pas de saut. | ☐ |
| N10 | ○ | Laisser l'application ouverte plusieurs heures avec une mini-fenêtre. | Mémoire stable, pas de ralentissement ni de clignotement. | ☐ |

## O. Assistants IA et ReefKit Tools (8)

Avec ReefKit Tools configuré (`reefkit-tools doctor` : `jellytimer` disponible) et un assistant connecté, ou en ligne de commande (`reefkit-tools jellytimer …`). Données de test conseillées.

| N° | Prio | Action | Résultat attendu | OK |
|---|---|---|---|---|
| O1 | ★ | JellyTimer fermé : demander « un minuteur de 2 minutes qui s'appelle Thé ». | JellyTimer démarre sans fenêtre principale (icône dans la zone de notification), la mini-fenêtre du minuteur s'affiche avec le compte à rebours. | ☐ |
| O2 | ★ | Fermer l'assistant (ou la conversation) pendant ce minuteur. | JellyTimer reste lancé ; le minuteur continue ; il sonne à l'heure. | ☐ |
| O3 | ★ | Demander la pause du minuteur, puis la reprise, puis cliquer Pause dans la mini-fenêtre et demander son état. | La mini-fenêtre suit chaque demande ; l'assistant voit la pause faite à la main. | ☐ |
| O4 | ★ | Demander une alarme « tous les lundis à 7 h 30 », puis de la passer à 8 h. | Créée puis modifiée sans demander de confirmation ; visible dans la page Alarmes avec la bonne prochaine occurrence. | ☐ |
| O5 | ★ | Demander de supprimer cette alarme sans rien préciser, puis redemander en disant « je valide ». | Premier cas : l'assistant demande une fois, puis supprime. Second : il supprime directement, sans redemander. | ☐ |
| O6 | ◆ | Importer un son depuis un dossier autorisé, puis un fichier d'un dossier non autorisé. | Le premier apparaît dans la bibliothèque et peut servir à un minuteur ; le second est refusé par ReefKit Tools. | ☐ |
| O7 | ◆⚠ | Décocher Paramètres → Assistants IA, puis demander un minuteur. | L'assistant reçoit un refus qui renvoie vers ce réglage ; rien ne démarre. Recocher : cela refonctionne. | ☐ |
| O8 | ◆ | Demander un Pomodoro de 25 minutes avec un objectif, puis « passe à la phase suivante » et « arrête ». | La session et sa mini-fenêtre suivent ; l'arrêt ferme la fenêtre et l'historique note une session annulée. | ☐ |

## À signaler en cas de problème

Le numéro du test, ce que tu as vu, et si le dossier de données était le vrai ou celui de test. Les messages d'erreur peuvent être copiés avec Ctrl+C quand la fenêtre est active.
