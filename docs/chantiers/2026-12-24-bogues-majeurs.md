# Chantier JellyTimer — quatre bogues majeurs — 2026-12-24

## Fait

- **Sonnerie perdue si l'écriture échoue** : dans `tick()`, l'historique était écrit avant de faire sonner ; une erreur SQLite (disque plein, base verrouillée) interrompait le tick et le minuteur, déjà marqué terminé, ne sonnait jamais (idem pour une alarme dont l'état n'était pas enregistré). Les écritures du tick passent par `JellyTimerService._guard` : l'erreur est signalée une fois (avertissement, sans notification système) et la sonnerie a lieu.
- **Saut d'horloge pris pour une veille** : `tick()` déclarait une veille dès que l'UTC avançait de plus de 5 s que l'horloge monotone, ce qui arrive aussi quand l'utilisateur avance l'heure du système (les minuteurs raccourcissaient ou se terminaient, contrairement à `docs/temps.md`). L'heuristique est supprimée : la reprise est annoncée par Windows (`WM_POWERBROADCAST` → `on_resume`).
- **Base saine mise en quarantaine** : toute `sqlite3.OperationalError` (verrou, lecture seule, dossier inaccessible) renommait la base en `.corrupt-…`, car c'est une sous-classe de `DatabaseError`. Seule la vraie corruption est mise en quarantaine ; le reste lève `StorageError` avec un message, sans toucher au fichier.
- **Restauration non atomique** : les anciens sons étaient supprimés avant la transaction, la mémoire changeait même si la base revenait en arrière, et une erreur d'écriture n'était pas attrapée. Maintenant : sons écrits sous `*.restore`, une seule transaction, anciens fichiers supprimés après le commit, retour complet (listes, réglages, reports, sons) en cas d'échec, erreur convertie en `BackupError`.
- Tests de non-régression (6, tous en échec avant) : horloge avancée d'une heure, échec d'historique, échec d'enregistrement d'une alarme, base verrouillée non mise en quarantaine, restauration échouée sans aucun changement (état vivant et après redémarrage), restauration par-dessus les mêmes sons. Le test de veille appelle `on_resume()`, comme Windows. `docs/temps.md` mis à jour.
- `scripts\check.ps1` : 186 tests réussis ; `scripts\security.ps1` : OK ; `--self-test` : 9 pages.

## Pas fait

- Rien commité ni publié ; `release/` et `dist/` non régénérés.
- **Reprise de veille non vérifiée sur un vrai poste** : elle dépend désormais de l'événement Windows. Si un poste ne l'envoyait pas, le temps de veille ne serait pas compté (sonnerie en retard, jamais en avance). À essayer : lancer un minuteur, mettre le PC en veille, reprendre, vérifier le message « Le PC était en veille ».
- (Archive à CRC faux : traitée ensuite, voir la note des tickets P2.)
- Autres constats restants : voir la note précédente (CSV, images distantes, décodage audio, instance unique) et les tickets P2/P3 non traités.
