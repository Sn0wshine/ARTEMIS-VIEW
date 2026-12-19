# ArtemisView 2.0.0 · En préparation

La version 2.0 n'est pas encore publiée. Les éléments ci-dessous décrivent le travail présent sur la branche de développement et restent soumis aux vérifications de la [roadmap](ROADMAP.md).

Cette version modifie le calcul des performances et le classement des stratégies. Les résultats historiques restent consultables. Comparer les simulations à configuration et période équivalentes.

## Sécurité des scripts

- Sous Windows, les indicateurs, stratégies, calculs du laboratoire et scripts produits par le Wizard s’exécutent dans un processus AppContainer sans réseau, avec des droits de fichiers, une mémoire, un délai et un espace temporaire limités. La validation sur la machine de développement et les limites sont décrites dans [SECURITY.md](SECURITY.md).

## Moteur de simulation

- Refus des données OHLC non finies ou incohérentes, des horodatages dupliqués ou désordonnés, des signaux de longueur incorrecte et des frais ou tailles invalides.
- Clôture des unités mensuelles selon le calendrier UTC, y compris pour les données multi-unités de temps et le test final. Le calendrier propre aux marchés et leurs horaires de séance restent à étudier.
- À l’ouverture suivante, calcul de la taille et des seuils ATR avec la dernière bougie connue. Le plus haut et le plus bas futurs de la bougie d’entrée ne modifient plus la quantité initiale.
- Correction du double prélèvement de la commission d’entrée dans le solde de sortie. Prise en compte de la liquidation finale dans le drawdown.
- Les nouveaux extrêmes resserrent le stop suiveur à partir de la bougie suivante. Un franchissement du take profit à l'ouverture est exécuté à cette ouverture. Si les deux seuils sont touchés ensuite dans la même bougie, le stop est prioritaire. La trajectoire exacte reste inconnue avec des données OHLC.
- Annualisation du Sharpe selon la fréquence observée sur la durée écoulée. Les périodes courtes et irrégulières restent sensibles à cette approximation.
- Monte-Carlo par tirage avec remise des rendements du compte, avec repli sur le rendement des trades anciens. La fréquence positive simulée décrit cet échantillon et ne constitue pas une prévision.
- Walk-Forward avec fenêtres glissantes et sélection locale sur l’entraînement de chaque fenêtre. Exploration du premier paramètre numérique autour de la valeur initiale, paramètres fixes en son absence.
- Les parcours de recherche et de backtest écartent la bougie dont la clôture UTC n’est pas encore atteinte. Les indicateurs en direct peuvent toujours lire la bougie courante ; les intervalles historiques manquants ne sont pas synthétisés.

## Wizard et validation

- Les filtres secondaires, les modes long et short et les filtres multi-unités de temps sont repris dans le code des stratégies exportées. Les calculs de sélection et les exports utilisent les mêmes masques. Les paramètres ATR et de stop suiveur du champion sont enregistrés avec sa stratégie, restaurés à sa sélection et transmis lors de son optimisation ou de son affichage sur le graphique.
- Un profil de risque explicitement imposé reste obligatoire pour les candidats sélectionnés. Les entrées, filtres, sorties et profils de risque inconnus sont signalés au lieu d'être remplacés silencieusement par une recherche automatique.
- Vérification de la limite temporelle même pour les séries multi-unités de temps déjà présentes en cache. Les composants de stratégie inconnus produisent une erreur explicite.
- Découpage configurable dans l’interface, par défaut 60 % entraînement, 20 % validation et 20 % test. Les bornes dépendent du nombre de bougies et des minimums du moteur.
- Réservation de la fin de l’historique avant la découverte. Coupure commune des séries multi-actifs et multi-unités de temps et limitation des lectures secondaires du SDK.
- Calcul du Monte-Carlo par candidat, reprise des paramètres ATR dans les comparaisons et association du rapport au premier du classement définitif.
- Évaluation automatique du champion après sélection. Enregistrement du rapport dans SQLite. En cas de recoupement connu, avertissement « Simulation exploratoire » sans interrompre la recherche. Si l’historique antérieur est incomplet, l’indépendance reste invérifiable.
- La journalisation suit les évaluations finales du Wizard par symbole. Elle ne peut pas établir à elle seule qu’une période n’a jamais été consultée par d’autres outils.

## Expériences

- Enregistrement des versions de Python, des paquets installés et des empreintes des fichiers locaux de l'application et des scripts. Une modification de ces fichiers ou de l'environnement exclut les anciens scores du classement courant jusqu'à leur nouvelle simulation. Les versions antérieures restent consultables.
- Vérification à la demande des métriques et périodes à partir des instantanés, avec contrôle des empreintes et sans rechargement implicite des unités de temps absentes par le SDK. Les scripts AppContainer n'ont pas d'accès réseau ; les instantanés ne capturent pas l'ensemble des dépendances Python et des ressources préalablement consultées par l'application.
- Sauvegarde SQLite et fichiers de données et de scripts dans une archive contrôlée. Restauration vers un dossier séparé avec vérification d'intégrité et refus d'écrasement.
- Bibliothèque chargée par pages, avec les reprises antérieures masquées par défaut et accessibles à la demande. Les valeurs remplacées, les clés ignorées et les hypothèses de migration sont consultables dans le bilan.
- Protection contre les doublons lors de reprises concurrentes et rechargement des scripts basé sur leur contenu, y compris si leur date de modification reste identique.
- Le meilleur résultat proposé dans la bibliothèque est limité aux expériences dont les empreintes des modules de calcul et du script correspondent aux fichiers actuels. Les résultats d'origine restent consultables. Cette comparaison ne vérifie pas les versions des dépendances externes.
- La reprise des archives est idempotente pour une même version des composants et du script. Elle peut créer une nouvelle simulation liée à l'archive lorsqu'une de ces versions change.
- Instantanés compressés du script, du moteur et des séries utilisées par les backtests manuels enregistrés. Conservation de la configuration et des métriques par période. Signalement des erreurs de sauvegarde.
- Bibliothèque avec références vers les archives d’origine. Les anciennes performances sans version sont exclues de la sélection du meilleur résultat courant.
- Reprise automatique des simulations exploitables, avec bilan des champs ignorés ou remplacés. Les anciennes simulations sans preuve suffisante conservent le statut de nouvelle simulation. Les scripts manquants restent signalés.
- Les instantanés ne capturent pas toutes les dépendances Python et les ressources externes des scripts.

## Terminal et performances

- Atelier accessible par Ctrl+K, recherche de commandes, profils, visibilité collective des indicateurs, replay pas à pas et courbe de comparaison BTC/USDT ou ETH/USDT synchronisée sur la plage du graphique principal.
- Alerte locale sur seuils simultanés de prix et de volume. Diagnostic de connexion, âge de la bougie et intervalles longs. Reconnexion du flux et rafraîchissement périodique pour les autres sources.
- Recalcul en direct ou sur clôtures. Cache borné des préfixes EMA et RMA, recalcul du dernier point, regroupement des requêtes identiques en cours, cache court des historiques et compression HTTP. Les scripts personnalisés peuvent encore recalculer leur historique complet.
- Exécution des requêtes interactives d’indicateurs et de backtests dans deux processus de calcul. Ces processus d’orchestration ne forment pas eux-mêmes la frontière de sécurité ; les appels de scripts sont exécutés dans AppContainer.
- Le mode clôtures utilise la dernière bougie réellement terminée ; en replay, les lectures multi-unités sont bornées par la clôture visible. Les historiques reçus en retard ne remplacent plus les dernières mises à jour du flux.
- Enregistrement local des bougies Binance clôturées, indication de reconnexion et surveillance du flux. Synchronisation de la plage de comparaison dans les deux sens.
- Enregistrement des profils dans l’Atelier. La restauration s’applique après la sauvegarde automatique de l’ancienne page, ce qui évite que celle-ci rétablisse l’actif et la période précédents.
- Réutilisation des séries d’indicateurs du graphique quand un résultat change. Les séries inchangées gardent leurs données, et les tracés masqués ou retirés sont supprimés.
- Messages d’erreur d’historique lisibles et état visible pour le graphique de comparaison. Le graphique principal revient au cours récent quand l’historique initial rejoint les premières bougies du flux.
- Banc de mesure du graphique étendu à quatre et huit sous-panneaux. Il relève séparément le coût d’une mise à jour sur le graphique principal et dans un sous-panneau.

## Simulation prospective

- Portefeuille manuel local avec comptes distincts par devise de cotation, capital initial réglable avant la première transaction, frais de 0,1 %, achats et ventes fictifs et journal. Les anciennes transactions sans devise restent visibles séparément, sans conversion implicite.
- Suivi d’une stratégie v2 à la fois sur les nouvelles clôtures, comparaison des rendements historique et prospectif, position ouverte et transactions. Aucun envoi d’ordre à un courtier.
- Le suivi vérifie la configuration et les empreintes de l'expérience de référence avant et après le calcul ; une modification bloque le suivi jusqu'à un nouveau backtest de référence. Les anciens formats demeurent consultables.
- Parcours prospectif vérifié sur les clôtures Binance de BTC/USDT en une minute : entrée, sortie, journal avec frais, reprise après rechargement et refus explicite après modification du script de référence.
- Fonctionnalités IA inchangées.

## Mise à jour

- Exécution des scripts dans des processus Windows AppContainer sans accès réseau, avec environnement nettoyé, ACL restreintes, Job Object, délai d’arrêt et limites mémoire et d’espace temporaire.
- Lecture des métadonnées littérales sans exécuter les scripts dans le serveur ; exécution isolée des indicateurs, stratégies, backtests, vérifications d'expériences, outils de laboratoire et stratégies générées par le Wizard.
- Ajout de probes d'intégration et de compatibilité Windows couvrant les scripts, les unités secondaires, les stratégies générées et les frontières fichiers, réseau, processus, environnement, quotas et délais.
- Documentation utilisateur ajoutée pour l’isolation des scripts, les stratégies, les hypothèses du backtester et le dépannage. La roadmap conserve les critères non encore validés avant publication de la 2.0.

Redémarrer le backend et le frontend ensemble. Les données et instantanés restent locaux. Voir le [guide de démarrage](README.md) pour les commandes, les limites et la reprise.
