# Roadmap ArtemisView 2.0

## Ambition et état

ArtemisView 2.0 vise un terminal personnel sans plafond artificiel sur le nombre d'indicateurs ou de sorties, associé à un laboratoire de stratégies dont les résultats peuvent être examinés et reproduits. La 1.0 possède déjà des graphiques, des indicateurs Python, des backtests, un Wizard et des outils de recherche. La 2.0 renforce ces fonctions et ajoute le suivi des expériences et la simulation prospective.

La version 2.0 est **en développement** sur `feature/artemis-v2`. Aucun tag de sortie 2.0 n'a encore été publié. Une fonctionnalité présente dans le code doit encore être validée avant d'être considérée comme prête.

## Ce qui change par rapport à la 1.0

| Domaine | Version initiale 1.0 | Objectif 2.0 et état sur la branche |
| --- | --- | --- |
| Backtest | Frais, glissement, stops et signaux. Des biais et incohérences ont été identifiés. | Corrections de l'ATR à l'ouverture, des frais, des stops, du Sharpe et du Monte-Carlo introduites. Validation approfondie à terminer. |
| Recherche | Découverte, optimisation, Wizard et analyses multi-actifs existent déjà. Les données de validation participent à la sélection. | Test final réservé, champion figé et avertissement de réutilisation introduits. Vérifier toutes les voies de fuite et la cohérence des variantes. |
| Expériences | Les résultats sont sauvegardés avec une partie des paramètres. Les conditions exactes manquent. | Instantanés et bibliothèque introduits pour les nouveaux backtests. Les dépendances et ressources externes ne sont pas toutes capturées. Reproduction à vérifier. |
| Archives | 57 anciens résultats locaux sans métadonnées suffisantes pour garantir leur reproduction. | Résultats d'origine conservés. 54 nouvelles simulations locales liées aux archives et trois archives sans script correspondant. Les substitutions de paramètres doivent rester visibles. |
| Graphiques | Terminal, watchlist, dessins et indicateurs personnalisés. | Atelier, profils, comparaison, mode clôtures et replay introduits. Validation des interactions et des performances à poursuivre. |
| Simulation | Backtests historiques. | Portefeuille fictif local et suivi prospectif d'une stratégie introduits. Vérifier les calculs, la persistance et les cas limites. Aucun ordre réel. |
| Performance | Un calcul et un transfert par indicateur, sans limite arbitraire repérée sur les sorties. | Cache de certains calculs, mutualisation de requêtes et processus de calcul introduits. Mesurer les scénarios réels et supprimer les goulots restants. |
| IA | Ollama local et génération de stratégies existent déjà. | Fonctionnalités IA conservées en l'état. Les nouveaux développements IA sont hors périmètre. |

## Étapes jusqu'à la sortie

### 1. Fiabiliser le moteur et les données

- [ ] Vérifier les entrées, sorties et inversions avec des exemples de référence, en incluant frais, glissement, gaps, stops, positions courtes et fin d'historique.
- [ ] Vérifier le traitement des bougies non clôturées, des données manquantes, des fuseaux et des calendriers de marché.
- [ ] Tester le Monte-Carlo, le Sharpe et le Walk-Forward sur des cas dont les résultats sont calculables indépendamment.
- [x] Vérifier que le classement automatique sépare les résultats selon les empreintes enregistrées du moteur et du script. Les dépendances externes restent à versionner pour garantir une reproduction complète.

**Critère de passage** : tests de non-régression reproductibles et hypothèses d'exécution documentées pour les cas ambigus.

### 2. Valider le laboratoire de recherche

- [ ] Tester le parcours complet du Wizard en modes long et short, avec filtres, risque, multi-actifs et unités de temps différentes.
- [ ] Prouver par des tests que la modification de la période finale ne change ni la sélection ni les paramètres du champion, y compris lors des lectures secondaires.
- [x] Vérifier les avertissements de réutilisation et signaler les périodes dont l'historique est inconnu sur les scénarios automatisés.
- [ ] Vérifier que les résultats affichés, les paramètres exportés et les simulations ultérieures correspondent à la stratégie réellement sélectionnée.

**Critère de passage** : rapport cohérent sur données synthétiques et jeux d'historique représentatifs, avec limites statistiques explicites.

### 3. Consolider les expériences et la migration

- [x] Tester la reprise après interruption, l'absence de doublons et les erreurs de données ou de scripts manquants sur des cas automatisés et sur les archives locales.
- [x] Contrôler les 54 nouvelles simulations et leurs substitutions, sans les qualifier de reproductions exactes des archives initiales. Les 54 simulations au nouveau format ont retrouvé leurs métriques à partir de leurs instantanés dans l'environnement courant.
- [ ] Définir les dépendances nécessaires pour rejouer une expérience, puis vérifier une restauration depuis les instantanés conservés.
- [x] Documenter sauvegarde et restauration de SQLite, des données, des scripts et des instantanés.

**Critère de passage** : une sauvegarde restaurée conserve les archives et permet de vérifier les expériences pour lesquelles toutes les dépendances sont disponibles.

### 4. Terminer le terminal et la simulation

- [x] Tester les changements d'actif et de période, la reconnexion, les profils, les indicateurs multiples et le mode clôtures. Parcours navigateur sur un flux contrôlé et graphique testé avec 24 courbes.
- [x] Vérifier le replay et la synchronisation des graphiques, notamment au changement de plage et d'actif. Avance pas à pas, glissement depuis chaque graphique, puis changement de marché et d'unité.
- [ ] Tester les alertes, le portefeuille fictif, les frais, le suivi prospectif, les redémarrages et les erreurs de données.
- [ ] Mesurer chargement, réactivité et mémoire avec de longs historiques et de nombreux indicateurs. Définir et corriger les limites observées.

La validation navigateur a utilisé une copie de `d9c4365` avec les correctifs du lot, une base neuve et un flux déterministe. Une alerte a été déclenchée et la reconnexion observée. Un achat puis une vente fictifs de 100 USDT ont ramené le compte de 10 000 à 9 999,80 USDT après frais. Le journal a survécu au rechargement puis au redémarrage du serveur, et le compte BTC est resté distinct. Le replay désactive les transactions et une panne d'historique affiche un message lisible. Le test du suivi prospectif couvre la référence modifiée côté API. Le parcours de suivi complet avec rechargement et un flux fournisseur réel reste à vérifier. Des lectures secondaires hebdomadaires d'un indicateur sur ETH/BTC ont également déclenché des rejets de `startTime` dans les journaux Binance.

Avec 12 indicateurs et 24 courbes dans le navigateur, la médiane de cinq mises à jour d'une courbe est passée de 171 à 21 ms sur 6 000 bougies et de 635 à environ 40–45 ms sur 20 000. Sur 20 000 bougies, l'ajout initial des tracés prenait encore environ 470–490 ms. Les mesures de tas JavaScript variaient avec le ramasse-miettes et ne permettent pas d'attribuer un gain mémoire. Le [protocole de mesure](README.md#contrôles-de-développement) permet de refaire le test. La mesure Python à 20 000 bougies donnait environ 18,5 Mo de JSON, 4,4 Mo compressés et 157 Mo d'allocations Python au pic. La mesure de bout en bout avec fournisseurs réels et plusieurs sous-panneaux reste ouverte.

**Critère de passage** : parcours quotidiens validés avec données disponibles et limites pratiques affichées ou documentées.

### 5. Sécuriser et documenter

- [ ] Isoler réellement l'exécution des scripts Python avec des restrictions adaptées à Windows. Les processus actuels utilisent les droits de l'utilisateur et ne sont pas un bac à sable.
- [ ] Documenter les droits et limites de l'isolation, les scripts de confiance et les fonctions qui restent dans le processus principal.
- [ ] Compléter les guides d'installation, d'utilisation, de scripts, de données, de backtest et de dépannage. Mettre à jour le changelog selon le résultat des vérifications.

**Critère de passage** : contrôle de l'isolation par des tests adaptés et documentation permettant d'installer, d'utiliser et de restaurer l'application.

### 6. Valider et publier

- [ ] Exécuter tous les tests automatisés, la compilation et les parcours fonctionnels de bout en bout sur la version finale.
- [ ] Vérifier le contenu destiné au dépôt public, l'absence de secrets et l'exclusion des bases et instantanés locaux.
- [ ] Mettre à jour les notes de version avec les résultats réellement livrés et les limites restantes.
- [ ] Pousser les commits sur `feature/artemis-v2`, fusionner dans `main` une fois les critères remplis, puis créer et publier le tag `v2.0.0` et les notes de version GitHub.

## Vérifications déjà réalisées

Sur la branche en cours, les tests automatisés couvrent notamment les inversions, gaps, frais, glissement et données invalides, ainsi que les clôtures mensuelles et les limites temporelles appliquées au cache. Le Wizard est testé sur des données synthétiques en modes long, short et mixte avec un filtre 4 h, et les performances d'un candidat sont comparées à celles de son script exporté. Les onze filtres HTF sont comparés aux masques de découverte et les cinq profils de risque imposés sont contrôlés. Un scénario multi-actifs compare les résultats à une simulation indépendante. Des tests modifient la période finale en 1 h et en 4 h et vérifient que le classement reste inchangé. La compilation du frontend a réussi. Des essais dans le navigateur ont couvert les paramètres de risque du laboratoire, le replay et l'affichage de la bibliothèque.

Ces contrôles ne couvrent pas encore l'ensemble des critères ci-dessus. Un test sauvegarde et restaure une base et ses scripts, puis rejoue une expérience synthétique. Il reste notamment à vérifier les dépendances externes des stratégies, davantage de filtres et de profils de risque du Wizard, les calendriers de marché, les combinaisons multi-actifs et le parcours complet dans l'interface après sauvegarde puis réutilisation d'une stratégie exportée.

Sur la machine examinée, des sauvegardes de la base avant reprise ont été créées dans `data/pre-v2.sqlite` et `data/pre-experiences-20261213.sqlite`. Les 54 stratégies exploitables ont été relancées avec le nouveau format et associées à leurs archives. Un second passage ne relance pas ces 54 simulations et signale toujours les trois scripts manquants. Les résultats locaux et les instantanés ne sont pas publiés dans GitHub.
