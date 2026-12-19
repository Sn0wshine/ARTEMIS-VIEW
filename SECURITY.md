# Scripts et sécurité dans ArtemisView 2.0

## Situation actuelle

Les scripts des dossiers `scripts/indicators` et `scripts/strategies` sont des programmes Python. Leur code au niveau du module est exécuté lors du chargement du registre, notamment au démarrage, au rechargement et après une modification enregistrée dans l'éditeur. L'ouverture de la liste des scripts peut aussi provoquer un chargement si le registre est vide. Un script peut donc agir avant que son indicateur ou sa stratégie soit lancé.

Le serveur et ses processus de calcul utilisent les droits du compte Windows qui démarre l'application. Un script peut accéder aux fichiers et ressources réseau accessibles à ce compte, importer des modules, lancer des processus et utiliser les secrets disponibles dans son environnement. Les empreintes des expériences servent à vérifier les versions, elles ne confèrent pas de confiance au code.

Les requêtes interactives d'indicateurs et de backtests utilisent deux processus de calcul. Leur séparation vise la réactivité et ne limite pas leurs droits. Le chargement initial, le rechargement et certaines opérations du laboratoire restent dans le serveur principal. Le délai d'attente d'une requête ne garantit pas l'arrêt du calcul en cours dans un processus.

## Utilisation

Installer uniquement des scripts dont le code et les dépendances ont été examinés et sont dignes de confiance. Examiner le code au niveau du module aussi bien que les fonctions de calcul. Un simple contrôle de syntaxe ne vérifie pas le comportement d'un script.

Conserver l'API sur l'interface locale et ne pas la rendre accessible au réseau. L'éditeur peut écrire et recharger du code Python. Une sauvegarde de la base et des scripts permet la restauration des données, mais elle ne rend pas les scripts restaurés sûrs. Les commandes de sauvegarde figurent dans le [guide principal](README.md#archives-et-sauvegarde).

## Isolation à réaliser

Une isolation doit couvrir le chargement, l'analyse des métadonnées, l'exécution, le rechargement, les stratégies générées et toutes les lectures secondaires utilisées par le laboratoire. Elle doit limiter les accès aux fichiers, au réseau, aux processus et aux secrets, appliquer des limites de ressources et arrêter réellement un calcul après expiration. La communication avec le serveur doit valider les entrées et les résultats.

La solution Windows reste à choisir et à vérifier sur la configuration cible. Les tests devront notamment tenter des lectures et écritures hors des répertoires autorisés, des connexions réseau, le lancement de processus et une boucle sans fin. Ils devront vérifier la reprise après arrêt et préserver les fonctions d'indicateurs, de backtest et de laboratoire. Tant que ces contrôles ne sont pas satisfaits, utiliser exclusivement des scripts de confiance.
