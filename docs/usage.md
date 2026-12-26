# Utilisation

## La fenêtre

JellyTimer vous parle par une petite bulle à côté de la mascotte (quelques secondes, ou un clic pour la fermer).

JellyTimer a le format d'un petit module (comme OctoTap) : 400 × 700 par défaut, 360 × 480 au minimum, agrandissable à
la poignée en bas à droite. La barre de titre porte l'épingle (garder au premier plan), les réglages, réduire et fermer ;
elle se déplace à la souris. En bas : Accueil, Minuteurs, Chrono, Alarmes, Pomodoro, et « Plus », un tiroir qui glisse depuis la droite
(Sieste, Bibliothèque de sons, Historique, Paramètres).

La molette de la souris défile la page ; elle ne change un champ (durée, liste, curseur) qu'une fois ce champ cliqué.

Un clic sur la mascotte de l'Accueil joue son GIF une fois (le premier `assets/branding/*.gif`, s'il existe).

## Premiers pas

1. **Minuteur rapide** : Accueil → durée → « Démarrer un minuteur », ou Minuteurs → « Démarrage rapide ».
2. **Alarme** : Alarmes → « Nouvelle alarme » (fenêtre étroite, à droite de l'application) : nom, heure (8 h par défaut),
   répétition (une fois, date(s) précise(s) ou jours de la semaine à cocher), son, durée de sonnerie (30 s), report (5 min). « Date(s) précise(s) » : choisir un jour avec les flèches,
   « + » l'ajoute à la liste ; le bouton calendrier permet de cocher plusieurs jours d'un coup, puis OK. Elle sonne tant que JellyTimer est
   lancé (zone de notification comprise) et que le PC est allumé et éveillé.
3. **Pomodoro** : choisir ou créer un profil, indiquer un objectif facultatif, « Démarrer une session ».
4. **Sieste** : Plus → Sieste : durée de repos, marge d'endormissement (silencieuse), report et sonnerie de réveil ; « Enregistrer »
   la garde dans « Mes siestes » et sur l'Accueil. JellyTimer ne détecte pas le sommeil.
5. **Programme** : il n'y a plus de page Programmes. Les favoris (★ « Enregistrer comme programme » sur un minuteur, ou une
   sieste enregistrée) apparaissent sur l'Accueil et dans le menu de la zone de notification.

## Sons

Bibliothèque de sons : une liste (▶ écouter, clé à molette pour les réglages, nom, durée) et « Importer des sons… » (WAV, MP3, M4A, WMA, AAC, FLAC, OGG).
Le fichier est copié dans le dossier de données ; l'original n'est jamais modifié. Clé à molette ou double-clic sur un son : sa fenêtre
(nom, volume, partie jouée sur une frise avec deux lignes à déplacer ; la forme d'onde s'affiche pour les WAV, MP3, FLAC et OGG ; M4A, AAC et WMA n'ont pas de forme d'onde). Supprimer
un son utilisé remplace ses références par le son par défaut, après confirmation. Le son par défaut est « Réveil
progressif ».

## Mini-fenêtres et zone de notification

Quand un minuteur ou une session démarre, une mini-fenêtre (260 × 196) s'ouvre : gros chiffres, **Pause**,
**Arrêter** (rouge ; arrête et ferme) et un petit « Réinitialiser » dessous (« Tour » pour le chrono, « Phase suivante »
pour une session). Une mini-fenêtre par minuteur ; la croix la ferme sans arrêter le minuteur. Le bouton ▭ d'un
minuteur la rouvre. Le chronomètre n'ouvre jamais de mini-fenêtre tout seul : bouton « ouvrir dans une fenêtre » (carré à flèche). Épingle de la mini-fenêtre : la garde au premier plan (activée par défaut, choix mémorisé). Ouverture automatique : Paramètres. Ctrl+Maj+K, ou « Afficher / Masquer les mini-fenêtres » du menu de l'icône, pour tout masquer ou afficher ; elles s'ouvrent sur l'écran où se trouve le curseur. L'icône de la zone de notification rouvre la fenêtre ;
clic droit : minuteurs actifs, prochaines alarmes, favoris, arrêt des sonneries, **Quitter** (vraie fermeture, qui
demande confirmation s'il reste des échéances).

## Assistants IA

Avec ReefKit Tools installé, un assistant peut démarrer des minuteurs, créer des alarmes, lancer un Pomodoro ou une
sieste, importer un son que vous lui désignez, ou consulter votre historique. JellyTimer fait le travail : ses mini-fenêtres
s'ouvrent comme si vous aviez cliqué, et ce que vous faites à la main est visible de l'assistant. Il ne supprime jamais rien
sans accord (une fois, ou d'avance : « je valide »). S'il est fermé quand l'assistant le demande, JellyTimer démarre en
arrière-plan (zone de notification) et y reste, même quand l'assistant se déconnecte ; « Quitter » l'arrête.
**Paramètres → Assistants IA** : décochez la case pour interdire tout pilotage (cochée par défaut). Rien ne quitte l'ordinateur.

## Raccourcis par défaut

Ctrl+Maj+Espace (minuteur), Ctrl+Maj+R (réinitialiser), Ctrl+Maj+S (chrono), Ctrl+Maj+L (tour), Ctrl+Maj+X (arrêter la
sonnerie), Ctrl+Maj+J (ouvrir), Ctrl+Maj+K (compact). Modifiables dans Paramètres ; case « global » pour qu'ils
fonctionnent hors de JellyTimer (refusés si déjà pris).

## Données

Un son importé pèse 20 Mo au plus ; une sauvegarde, 200 Mo au plus (un message l'indique sinon).

Paramètres → sauvegarde ZIP / restauration. Le dossier de données peut être déplacé avec `JELLYTIMER_DATA_DIR`. La
désinstallation conserve vos données sauf demande explicite.

En cas d'erreur inattendue, JellyTimer l'inscrit dans `jellytimer.log` (dossier de données, 1 Mo au plus, deux copies
anciennes) et l'indique une fois par un message ; ce fichier ne quitte pas l'ordinateur.

Limites et comportements temporels : [`temps.md`](temps.md).
