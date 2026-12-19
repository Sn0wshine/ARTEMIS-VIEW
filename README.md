# ArtemisView 2.0

Terminal local de recherche et de simulation. La version 2.0 est en développement sur `feature/artemis-v2`. Consulter la [roadmap](ROADMAP.md) et les [notes de version en préparation](CHANGELOG.md).

## Démarrage Windows

Prévoir Python, Node.js et npm. Depuis la racine dans PowerShell, créer l’environnement et installer les dépendances lors de la première utilisation.

```powershell
python -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt
npm.cmd --prefix frontend ci
.\start.ps1
```

Le terminal écoute sur localhost:5173. L’API utilise 127.0.0.1:8000. Fermer les anciennes instances avant la mise à jour. La barre du terminal doit afficher « API OK ». Conserver les services sur la machine locale. Les indicateurs et stratégies Python s’exécutent sous AppContainer sur Windows ; le premier calcul peut prendre plusieurs dizaines de secondes pendant la préparation du runtime isolé. Lire le [guide des scripts](docs/SCRIPTS.md) et le [guide de sécurité](SECURITY.md) avant d’ajouter du code personnalisé.

Guides : [scripts et isolation](docs/SCRIPTS.md), [backtests et laboratoire](docs/BACKTEST.md), [dépannage](docs/TROUBLESHOOTING.md), [roadmap V2](ROADMAP.md).

## Utilisation

- **Ctrl+K** ouvre l’Atelier. Enregistrer un profil pour retrouver le marché, la période, les indicateurs et leur visibilité. Restaurer un profil recharge la page.
- **Temps réel / Clôtures** bascule le calcul des indicateurs. En mode clôtures, la dernière bougie est prise en compte si elle est terminée ; sinon le calcul s'arrête à la précédente. Les clôtures sont évaluées en UTC, sans calendrier de séance spécifique aux places boursières. Les intervalles longs peuvent aussi correspondre aux fermetures de marché. Les clôtures reçues par le flux Binance sont enregistrées localement.
- **Graphique et replay** ouvre un curseur historique. Avancer avec +1. Le calcul des indicateurs et leurs lectures multi-unités de temps sont bornés par la clôture du curseur. Les ordres fictifs manuels sont désactivés pendant le replay. La plage du graphique de comparaison suit celle du graphique principal, et inversement.
- **Laboratoire** lance le Wizard. Les seuils de sélection portent sur les données antérieures au test final. Le rapport affiche le statut de la période réservée.
- **Bibliothèque** permet de consulter les paramètres et de lancer le suivi prospectif d’une expérience v2 au format d'instantané actuel. Le suivi réévalue les bougies clôturées depuis son activation, à la minute, dans la limite des données disponibles en cache. Il s'arrête en cas de différence de configuration, de code, d'environnement Python ou de scripts, même si le changement est sans effet sur la stratégie : relancer un backtest de référence avec les versions courantes pour le reprendre. Les profils, le portefeuille manuel et le suivi actif sont locaux au navigateur.

Le portefeuille manuel est fictif : chaque devise de cotation possède son propre capital initial, réglable avant la première transaction dans cette devise, et ses transactions comportent 0,1 % de frais. La devise est déduite des paires avec `/` ; pour les autres symboles, la renseigner manuellement. Aucun taux de change n'est appliqué. Les anciennes transactions sans devise restent visibles séparément et ne sont pas ajoutées aux nouveaux comptes. Le journal et les capitaux sont conservés dans le stockage local du navigateur ; la sauvegarde serveur ci-dessous ne les inclut pas.

Les historiques proviennent du cache SQLite local et des fournisseurs configurés par l’application (notamment Binance et Yahoo Finance). La disponibilité dépend du symbole, de l’unité et des limites du fournisseur. Les bougies sont horodatées en UTC ; les unités supérieures peuvent être resynchronisées depuis l’historique. Aucun calendrier de séances propre aux places boursières n’est appliqué.

## Archives et sauvegarde

Arrêter l'application avant de créer une sauvegarde cohérente des fichiers et de la base. Choisir un nouveau nom d'archive hors des dossiers `data` et `scripts`.

```powershell
backend/.venv/Scripts/python.exe backend/backup.py create .\sauvegarde-artemis.zip
backend/.venv/Scripts/python.exe backend/backup.py restore .\sauvegarde-artemis.zip .\restauration-artemis
```

La création utilise l'API de sauvegarde SQLite. L'archive contient la base, les autres fichiers de `data`, les instantanés et les scripts. La restauration vérifie les empreintes et l'intégrité de la base, puis crée un **nouveau dossier** contenant `data` et `scripts`. Elle refuse d'écraser une archive ou un dossier existant. Examiner ce dossier avant de l'utiliser avec l'application. Conserver une copie de l'installation et des données existantes avant tout remplacement manuel. Le code de l'application et l'environnement Python sont à conserver ou installer séparément. Le runtime AppContainer est temporaire et n'est pas archivé : il est recréé au premier calcul isolé.

Dans l’Atelier, « Reprendre » traite les archives qui n'ont pas encore été simulées avec les versions actuelles des composants, des scripts et de l'environnement. L’annulation intervient entre deux simulations. Les anciens résultats restent disponibles. Les simulations reprises utilisent les réglages actuels quand un paramètre manque et enregistrent les substitutions. Les données de marché, rapports et instantanés restent locaux et ne sont pas inclus dans GitHub.

Depuis la bibliothèque, « Vérifier avec les instantanés » recalcule les métriques et le découpage d'une nouvelle expérience à partir des bougies enregistrées. La vérification exige les mêmes fichiers de l'application et des scripts, la même version de Python et les mêmes paquets installés. Un changement même sans effet sur la stratégie peut donc empêcher la vérification. Les expériences antérieures au nouveau format restent consultables, mais leurs métadonnées sont insuffisantes pour cette vérification. Les scripts exécutés dans AppContainer ne peuvent pas accéder au réseau. Les instantanés ne capturent pas toutes les dépendances hors du dossier des scripts ni toutes les ressources préalablement obtenues par l'application.

## Contrôles de développement

```powershell
backend/.venv/Scripts/python.exe -m pytest -q backend/tests -p no:cacheprovider
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build
backend/.venv/Scripts/python.exe backend/sandbox_integration.py
```

Les tests couvrent les calculs, la sélection chronologique, le traitement des erreurs et des scénarios synthétiques. Les données réelles dépendent du fournisseur. Les résultats des simulations restent sensibles à la qualité de l’historique, aux frais et aux hypothèses d’exécution.

Pour mesurer séparément la sérialisation synthétique de nombreux indicateurs : `backend/.venv/Scripts/python.exe backend/bench_terminal.py`. Cette mesure ne représente ni le temps de rendu du navigateur ni la consommation mémoire totale de l'application.

Pour mesurer le graphique, démarrer Vite avec `npm.cmd --prefix frontend run dev` puis ouvrir `/tests/manual/terminal-bench.html?bars=6000&panes=4`. Refaire la mesure avec `bars=20000` et essayer `panes=8`. Sans `panes`, toutes les courbes s'affichent sur le graphique principal. Les 12 indicateurs et 24 courbes sont générés en mémoire. Garder l'onglet au premier plan pour comparer les temps d'affichage. `mountCommitMs` mesure l'ajout des tracés après le montage du graphique. `renderMs` attend aussi deux images. `updateCommitMs` et `paneUpdateCommitMs` mesurent chacun cinq mises à jour successives d'une courbe, sur le graphique principal et dans un sous-panneau. Les valeurs de tas JavaScript sont des instantanés approximatifs qui varient avec le ramasse-miettes.

Pour vérifier le suivi avec Binance, choisir BTC/USDT en 1 min, attendre « Flux connecté », enregistrer un backtest de référence sur ce marché, puis cliquer sur « Suivre cette stratégie » dans la bibliothèque de l'Atelier. Garder ce marché et cette unité ouverts durant l'essai. Le suivi prend en compte les bougies entièrement postérieures à son activation et déjà clôturées. Avec la vérification à la minute, le premier résultat peut prendre plusieurs minutes. Utiliser une stratégie de contrôle dans une installation isolée pour provoquer une entrée et une sortie prévisibles.
