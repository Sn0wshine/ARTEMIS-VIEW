# Backtests et laboratoire

Le backtest est une simulation bar par bar sur les bougies enregistrées. Il exécute les signaux d’une stratégie, applique les frais et le glissement configurés et produit une courbe de capital, des transactions et des métriques. Les résultats dépendent de la qualité et de la période des données fournies.

## Paramètres

| Paramètre | Valeur par défaut | Effet |
| --- | ---: | --- |
| Capital initial | 10 000 | Capital fictif utilisé pour la simulation. |
| Taille de position | 100 % des liquidités disponibles | Peut aussi être une taille fixe en devise de cotation. |
| Frais | 0,1 % | Appliqués à chaque côté de la transaction. |
| Glissement | 0,05 % | Ajustement défavorable du prix d’exécution, à l’entrée comme à la sortie. |
| Exécution | Clôture de la bougie | Peut être réglée sur l’ouverture de la bougie suivante. |
| Positions courtes | Autorisées | Désactivables dans la configuration. |

Le moteur prend en charge les stops fixes, le stop suiveur, les seuils fondés sur ATR et la taille calculée selon le risque par transaction. Les paramètres laissés vides désactivent la règle correspondante. Vérifier les valeurs du rapport sauvegardé : une stratégie peut aussi fournir des réglages par défaut.

## Hypothèses d’exécution

- Les bougies sont strictement ordonnées, sans doublons, avec des valeurs OHLC finies et cohérentes. Le backtester refuse les données invalides et les paramètres de risque non positifs ou non finis.
- À l’exécution sur ouverture suivante, le signal utilise la bougie précédente disponible. La quantité et les seuils ATR n’utilisent pas le futur de la bougie d’entrée.
- Une sortie à l’ouverture franchissant un take profit est exécutée à l’ouverture. Si le stop et l’objectif sont tous deux touchés ensuite dans une même bougie OHLC, le stop est prioritaire : leur ordre réel est inconnu sans données intrabougie.
- Un nouvel extrême resserre le stop suiveur pour les bougies suivantes. Une position encore ouverte en fin d’historique est liquidée dans les backtests normaux.
- Les temps des bougies et les clôtures mensuelles sont traités en UTC. Les calendriers de séance des marchés ne sont pas appliqués.
- Les parcours de recherche et de backtest retirent la dernière bougie dont l’heure de clôture UTC n’est pas encore atteinte. Le graphique et le calcul d’indicateur en direct peuvent, eux, afficher la bougie courante.
- Les intervalles manquants restent manquants : aucune bougie OHLC n’est inventée ni interpolée. Les indicateurs comptent les lignes reçues, tandis que le Sharpe annualisé tient compte du temps écoulé ; examiner les trous de données et les séances propres à l’actif avant de comparer des résultats.
- Les timestamps sont des secondes Unix UTC. Les horaires et jours fériés propres à une place de marché ne sont pas inférés ; cette limite compte surtout pour les actifs non négociés en continu et les unités hebdomadaires.

## Wizard et validation hors échantillon

Le Wizard sépare la sélection des candidats d’une partie finale de l’historique réservée au test. Le réglage de la portion finale est distinct de la portion entraînement. Les filtres multi-unités de temps et multi-actifs doivent être cohérents avec les bornes retenues ; une stratégie qui consulte des données hors période invalide l’indépendance du test. Le statut signale une période finale déjà utilisée ou un historique antérieur incomplet, mais ne peut pas prouver qu’une personne n’a jamais vu ces données par un autre outil.

La recherche automatique est coûteuse et peut produire un candidat adapté au bruit. Comparer les résultats hors échantillon, les périodes, les actifs et les profils de risque. Walk-Forward et Monte-Carlo apportent des diagnostics complémentaires, pas une garantie de performance future.

## Expériences sauvegardées et reprise

Un nouveau backtest enregistré conserve sa requête, les métriques et les instantanés nécessaires à sa vérification. La bibliothèque peut recalculer les résultats depuis ces snapshots si les empreintes des scripts et du moteur correspondent. Les anciens formats restent consultables, mais leurs paramètres ou leurs données peuvent manquer. Une reprise d’archive utilise les valeurs actuelles pour les champs absents ; le bilan doit être vérifié avant de comparer au résultat historique.

Les instantanés ne capturent pas toutes les dépendances Python, les versions de système et les ressources externes appelées par un script. Une vérification refusée après une modification de code ou d’environnement n’implique pas que la stratégie ait changé de comportement ; elle indique que l’identité exacte de l’expérience ne peut pas être garantie.

Pour isoler l’exécution des scripts, connaître les limites du runtime ou vérifier une stratégie reproductible, consulter le [guide des scripts](SCRIPTS.md) et le [guide de sécurité](../SECURITY.md).
