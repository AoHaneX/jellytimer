# Comportements temporels et limites connues

Ce document décrit ce que fait JellyTimer quand le temps se complique. Les règles principales sont couvertes par des tests
(`tests/test_timers.py`, `test_alarms.py`, `test_programs.py`, `test_service.py`) ; les autres sont dites telles.

## Deux horloges

- **Durées** (minuteurs, chronomètre, phases) : horloge monotone haute résolution (`perf_counter_ns`). Un changement de
  l'heure Windows ne les affecte pas.
- **Alarmes** : heure civile locale (« 7 h 00 chez moi »). Une alarme à 7 h sonne à 7 h, même si le fuseau ou l'heure
  d'été change.
- Un miroir en UTC de chaque échéance est tenu à jour à chaque tick ; il sert uniquement à restaurer un minuteur après
  redémarrage et à rattraper une veille.

## Veille et reprise

La reprise est annoncée par Windows (`WM_POWERBROADCAST`, `PBT_APMRESUMESUSPEND` / `PBT_APMRESUMEAUTOMATIC`) ; JellyTimer
ne la devine pas à partir de l'écart entre l'horloge UTC et l'horloge monotone, car cet écart est identique quand
l'utilisateur avance l'heure du système. Les minuteurs en cours sont recalculés depuis leur échéance UTC : **le temps de
veille compte**. Un minuteur échu pendant la veille sonne une fois à la reprise. Si Windows n'envoyait pas l'événement
sur une machine donnée (non vérifié sur un vrai poste), le temps de veille ne serait pas compté : le minuteur sonnerait
en retard, jamais en avance. Régler l'heure du système n'affecte pas les minuteurs.
Le chronomètre mesure l'horloge monotone : selon la version de Windows, le temps de veille peut ou non y être compté
(non vérifié, à ne pas utiliser pour chronométrer à travers une mise en veille).

## Alarmes

- Chaque occurrence est identifiée par sa date-heure locale et ne sonne **qu'une seule fois** (`last_fired`), y compris
  pendant l'heure répétée du passage à l'heure d'hiver.
- Retard ≤ délai de grâce (15 min par défaut, réglable) : l'alarme sonne quand même, marquée « en retard ».
- Retard supérieur : l'alarme est déclarée **manquée** dans un récapitulatif (plusieurs jours manqués d'une alarme
  quotidienne sont regroupés en un seul message) et ne sonne pas.
- Saut d'horloge locale en avant sans saut UTC (passage à l'heure d'été) : le retard est considéré comme nul, l'alarme
  de 2 h 30 sonne à 3 h 00 locale.
- Horloge reculée par l'utilisateur : les alarmes déjà sonnées « dans le futur » sont réarmées.
- Alarme unique : désactivée après sa sonnerie. Un report (snooze) sonne même si l'alarme unique a été désactivée.
- Une alarme à date passée réactivée est replacée sur sa prochaine occurrence ou refusée si elle n'en a plus.
- JellyTimer **ne peut pas sonner** si l'ordinateur est éteint, en veille prolongée ou si l'application est fermée :
  elle ne planifie rien auprès de Windows. À la réouverture, les alarmes manquées sont résumées (récapitulatif seulement : l'historique ne garde que les sonneries
  réellement déclenchées, une ligne « Alarme » chacune).

## Fermeture et redémarrage

- Les minuteurs et sessions en cours sont restaurés par leur échéance UTC. Un minuteur échu pendant l'absence est
  enregistré « terminé » et signalé au démarrage **sans sonner**. Une session de programme échue est enregistrée
  « interrompue ».
- Le chronomètre est restauré **en pause** avec le temps déjà mesuré (le temps d'absence n'est pas compté).
- Base de données **endommagée** (fichier illisible, vérification d'intégrité en échec) : mise en quarantaine sous
  `jellytimer.db.corrupt-<horodatage>` et recréation. Base verrouillée par un autre programme, en lecture seule ou
  inaccessible : le fichier est sain, il n'est pas touché et l'ouverture est refusée avec un message. Base d'une version
  plus récente : refus d'ouverture plutôt que d'écraser.
- Une écriture qui échoue (disque plein, fichier verrouillé) est signalée une fois par un avertissement, mais ne
  supprime jamais une sonnerie : un minuteur ou une alarme échu sonne même si son historique n'a pas pu être enregistré.
- Restauration d'une sauvegarde : tout ou rien. Les nouveaux sons sont écrits sous un nom provisoire, la base est
  modifiée dans une seule transaction, et les anciens fichiers ne sont supprimés qu'une fois la transaction validée. En
  cas d'échec, les données d'avant sont intactes (base, mémoire et fichiers).

## Sonneries

Une seule voix audio à la fois : la plus ancienne sonnerie non silencieuse joue, les autres attendent. Chaque sonnerie
s'arrête d'elle-même après sa durée maximale. Le volume 0 ou « silencieux » est respecté ; un fichier manquant ou
illisible retombe sur le son par défaut, avec un avertissement.

## Limites connues

- Précision : l'affichage au 1/1000 s est un choix de présentation ; la précision réelle dépend de Windows (minuterie
  de l'interface à 100 ms, délai entre le clic et sa prise en compte). Aucune précision matérielle n'est promise.
- Le mode sieste n'essaie pas de détecter l'endormissement : la marge d'endormissement est un délai fixe.
- Les formats audio lisibles sont ceux que Windows MCI sait ouvrir sur la machine ; WAV et MP3 sont vérifiés à
  l'import, les autres seulement s'ils sont réellement lisibles.
- Les raccourcis globaux échouent si une autre application détient déjà la combinaison : le conflit est signalé dans les
  paramètres.
