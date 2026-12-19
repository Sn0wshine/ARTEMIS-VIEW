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

- [x] Vérifier les entrées, sorties et inversions avec des exemples de référence, en incluant frais, glissement, gaps, stops, positions courtes et fin d'historique.
- [x] Vérifier le traitement des bougies non clôturées, des données manquantes, des fuseaux et des calendriers de marché. Les recherches excluent la dernière bougie avant sa clôture ; les trous sont conservés sans remplissage, les temps sont UTC et les calendriers de séance ne sont pas implémentés.
- [x] Tester le Monte-Carlo, le Sharpe et le Walk-Forward sur des cas dont les résultats sont calculables indépendamment.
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
- [x] Enregistrer Python, la plateforme, toutes les versions de paquets installées et les empreintes des scripts dans chaque expérience, puis vérifier la restauration et le rejeu depuis une sauvegarde dans un dossier séparé. Les ressources système et externes ne sont pas incluses et restent une limite documentée.
- [x] Documenter sauvegarde et restauration de SQLite, des données, des scripts et des instantanés.

**Critère de passage** : une sauvegarde restaurée conserve les archives et permet de vérifier les expériences pour lesquelles toutes les dépendances sont disponibles.

### 4. Terminer le terminal et la simulation

- [x] Tester les changements d'actif et de période, la reconnexion, les profils, les indicateurs multiples et le mode clôtures. Parcours navigateur sur un flux contrôlé et graphique testé avec 24 courbes.
- [x] Vérifier le replay et la synchronisation des graphiques, notamment au changement de plage et d'actif. Avance pas à pas, glissement depuis chaque graphique, puis changement de marché et d'unité.
- [x] Tester les alertes, le portefeuille fictif, les frais, le suivi prospectif, les redémarrages et les erreurs de données.
- [x] Mesurer chargement, réactivité et mémoire avec de longs historiques et de nombreux indicateurs. Corriger la reconstruction des tracés du graphique principal et documenter le coût restant des sous-panneaux.

La validation navigateur sur flux déterministe a couvert l'alerte, la reconnexion, le replay et l'affichage d'une erreur d'historique. Un achat puis une vente fictifs de 100 USDT ont ramené le compte de 10 000 à 9 999,80 USDT après frais. Le journal a survécu au rechargement et au redémarrage du serveur, et le compte BTC est resté distinct.

Sur une copie isolée de `204c4f7` et une base neuve, le suivi a utilisé le véritable historique et le WebSocket Binance sur BTC/USDT en 1 min. Un backtest de contrôle enregistré a servi de référence. L'Atelier a affiché l'attente de clôture puis une position fictive. Le calcul a commencé sur la première bougie admissible et les résultats ont été retrouvés après rechargement. Après modification du script de test, l'API a répondu HTTP 409, l'Atelier a affiché le motif et l'arrêt du suivi a persisté après rechargement.

Un second essai a utilisé une référence dont les signaux ouvrent puis ferment une position sur deux bougies successives. La bougie en cours à l'activation a été ignorée. À la deuxième clôture admissible, l'API et le journal ont montré une transaction clôturée après une bougie de détention, 19,97 USDT de frais simulés et une position ramenée à zéro. Le contrôle en navigateur a constaté la sortie sans recharger la page.

Le benchmark navigateur charge 12 indicateurs et 24 courbes. Les durées de mise à jour sont les médianes de cinq remplacements des données d'une courbe dans chaque emplacement.

| Bougies | Sous-panneaux | Ajout des tracés | Jusqu'à deux images | Courbe principale | Courbe en sous-panneau |
|---:|---:|---:|---:|---:|---:|
| 6 000 | 4 | 191 ms | 337 ms | 18 ms | 22 ms |
| 6 000 | 8 | 192 ms | 334 ms | 15 ms | 28 ms |
| 20 000 | 4 | 512 ms | 917 ms | 39 ms | 72 ms |
| 20 000 | 8 | 618 ms | 982 ms | 40 ms | 72 ms |

À 20 000 bougies et huit sous-panneaux, le navigateur a indiqué 380 Mo de tas JavaScript après l'ajout des tracés et 463 Mo après les mises à jour sur cet essai. Ces instantanés varient avec le ramasse-miettes et ne donnent ni le pic du navigateur ni un budget garanti. À historique égal, une mise à jour en sous-panneau restait plus coûteuse qu'une mise à jour sur le graphique principal. Le [protocole de mesure](README.md#contrôles-de-développement) permet de refaire les essais. Sur 20 000 bougies, le benchmark Python précédent a mesuré environ 18,5 Mo de JSON, 4,4 Mo compressés et 157 Mo d'allocations Python au pic.

Des lectures secondaires hebdomadaires ont déclenché des rejets de `startTime` chez Binance sur ETH/BTC lors du lot précédent et sur BTC/USDT lors de cet essai. Ces rejets concernent les données hebdomadaires de l'indicateur affiché, tandis que le suivi prospectif vérifié utilisait les clôtures en 1 min.

**Critère de passage** : parcours quotidiens validés avec données disponibles et limites pratiques affichées ou documentées.

### 5. Sécuriser et documenter

- [x] Isoler avec AppContainer la lecture des métadonnées dynamiques, les indicateurs, stratégies, backtests, vérifications d'expériences, scanner, optimisations, variantes et code généré par le Wizard. Les métadonnées littérales sont maintenant lues sans exécuter le script dans le serveur.
- [x] Documenter les permissions, limites Windows, unités secondaires, arrêt des processus et chemins couverts dans [SECURITY.md](SECURITY.md).
- [x] Compléter les guides d'installation et d'utilisation dans README, les guides de scripts, backtests, données et dépannage, puis mettre le changelog à jour selon le résultat vérifié.

Sur Windows 10 build 19045 et Python 3.14.6, le test d'intégration a chargé les métadonnées de 25 indicateurs et 20 stratégies, puis exécuté EMA, Buy & Hold, l'indicateur multi-unités de temps et du code réel généré par le Wizard. Les contrôles AppContainer ont refusé la lecture et l'écriture du workspace et d'un fichier temporaire, l'écriture dans le runtime, l'accès réseau, la création d'un processus enfant et l'héritage d'une variable d'environnement témoin. Le dépassement du quota temporaire a arrêté le script et nettoyé l'échange. Une boucle sans fin a été arrêtée avec le délai demandé. Le test se reproduit par `backend/sandbox_integration.py`; le contrôle bas niveau reste disponible dans `backend/sandbox_probe.py`.

La suite backend complète a passé **93 tests avec 4 avertissements et aucun échec** (473,72 s). Elle comprend les tests des chemins de registre, moteur, API, expériences et laboratoire présents dans l'arbre de travail. La validation d'intégration AppContainer a également réussi séparément. Les avertissements concernent une dépréciation de Starlette TestClient et l'option `float_precision` de pandas. Ce résultat remplace les essais précédents qui avaient échoué avant l'exécution des scripts lorsque la création du profil AppContainer n'était pas disponible.

Le runtime Python et ses dépendances sont matérialisés dans un dossier temporaire à la première exécution isolée. Cette initialisation à froid a un coût visible et reste une optimisation à mener. Les chemins qui lancent le code utilisateur transitent par la façade du registre ou par `sandbox.execute_source`; les validations de syntaxe par `compile` ne lancent pas le code. Les parcours couverts et les commandes de reproduction sont détaillés dans [SECURITY.md](SECURITY.md).

**Critère de passage** : contrôle de l'isolation par des tests adaptés et documentation permettant d'installer, d'utiliser et de restaurer l'application.

### 6. Valider et publier

- [ ] Exécuter tous les tests automatisés, la compilation et les parcours fonctionnels de bout en bout sur la version finale.
- [ ] Vérifier le contenu destiné au dépôt public, l'absence de secrets et l'exclusion des bases et instantanés locaux.
- [ ] Mettre à jour les notes de version avec les résultats réellement livrés et les limites restantes.
- [ ] Pousser les commits sur `feature/artemis-v2`, fusionner dans `main` une fois les critères remplis, puis créer et publier le tag `v2.0.0` et les notes de version GitHub.

## Vérifications déjà réalisées

Sur la branche en cours, les tests automatisés couvrent notamment les inversions, gaps, frais, glissement et données invalides, ainsi que les clôtures mensuelles, l’exclusion des bougies encore ouvertes en recherche, la conservation des intervalles manquants, et les références numériques du Monte-Carlo, du Sharpe et du Walk-Forward. Les calendriers de séance ne sont pas appliqués et cette limite est documentée. Le Wizard est testé sur des données synthétiques en modes long, short et mixte avec un filtre 4 h, et les performances d'un candidat sont comparées à celles de son script exporté. Les onze filtres HTF sont comparés aux masques de découverte et les cinq profils de risque imposés sont contrôlés. Un scénario multi-actifs compare les résultats à une simulation indépendante. Des tests modifient la période finale en 1 h et en 4 h et vérifient que le classement reste inchangé. La compilation du frontend a réussi. Des essais dans le navigateur ont couvert les paramètres de risque du laboratoire, le replay et l'affichage de la bibliothèque.

Ces contrôles ne couvrent pas encore l'ensemble des critères ci-dessus. La sauvegarde et la restauration d'une base et de ses scripts suivies du rejeu d'une expérience synthétique sont testées. Les dépendances système et ressources externes appelées par un script ne sont pas incluses dans les instantanés. Il reste à valider le parcours complet dans l'interface après sauvegarde puis réutilisation d'une stratégie exportée. La validation AppContainer et la suite backend complète ont été répétées avec succès sur Windows ; les commandes sont consignées dans [SECURITY.md](SECURITY.md).

Un essai navigateur complémentaire du Wizard a utilisé le flux Binance BTC/USDT en 1 h et 6 079 bougies, dans une base de test séparée. En mode long, une permutation a produit un champion EMA 9/21, sortie RSI > 70, SL 2×ATR / TP 4×ATR : score 27/100, test final +0,96 %, drawdown 17,19 % et 24 transactions. Les validations donnaient +44,7 % en 1 j (3 transactions), -9,8 % en 4 h (8 transactions) et +1,6 % en 1 h (113 transactions). La simulation Monte-Carlo affichait une médiane de -1,28 %, un 5e percentile de -39,48 % et 48 % de trajectoires positives. Ce résultat faible et divergent ne démontre pas d'avantage robuste ; l'interface l'a marqué comme « Simulation exploratoire — période réutilisée ».

Le bouton « Afficher sur le graphique » a créé le script exporté dans le dossier temporaire, mais la requête de backtest a répondu 404. L'analyse du journal montre que le serveur de test utilisait des chemins de scripts redirigés uniquement dans le processus parent, tandis que le processus Windows du backtest repartait avec les chemins par défaut. L'essai ne valide donc pas la simulation après export et ne permet pas de conclure à un défaut du parcours normal. En mode short-only, le pipeline a terminé sans candidat respectant les seuils choisis. Ce parcours n'a pas permis de vérifier l'export ni la simulation short. Le critère de bout en bout de §2 reste ouvert.

Sur cette même session, le badge du frontend indiquait « API hors ligne » alors que `/api/health` répondait HTTP 200 depuis la machine et via le proxy Vite. La cause de cet écart d'état n'a pas été isolée. Le test browser isolé n'a écrit que dans `backend/.e2e-run`; il ne constitue pas une validation finale de publication.

Sur la machine examinée, des sauvegardes de la base avant reprise ont été créées dans `data/pre-v2.sqlite` et `data/pre-experiences-20261213.sqlite`. Les 54 stratégies exploitables ont été relancées avec le nouveau format et associées à leurs archives. Un second passage ne relance pas ces 54 simulations et signale toujours les trois scripts manquants. Les résultats locaux et les instantanés ne sont pas publiés dans GitHub.
