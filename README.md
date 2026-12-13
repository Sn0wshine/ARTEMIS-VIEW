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

Le terminal écoute sur localhost:5173. L’API utilise 127.0.0.1:8000. Fermer les anciennes instances avant la mise à jour. La barre du terminal doit afficher « API OK ». Conserver les services sur la machine locale. Les scripts Python sont des programmes exécutés avec les droits du compte. Installer uniquement des scripts de confiance.

## Utilisation

- **Ctrl+K** ouvre l’Atelier. Enregistrer un profil pour retrouver le marché, la période, les indicateurs et leur visibilité. Restaurer un profil recharge la page.
- **Temps réel / Clôtures** bascule le calcul des indicateurs. Le mode clôtures exclut la dernière bougie affichée. Les intervalles longs peuvent aussi correspondre aux fermetures de marché.
- **Graphique et replay** ouvre un curseur historique. Avancer avec +1. Les ordres fictifs manuels sont désactivés pendant le replay.
- **Laboratoire** lance le Wizard. Les seuils de sélection portent sur les données antérieures au test final. Le rapport affiche le statut de la période réservée.
- **Bibliothèque** permet de consulter les paramètres et de lancer le suivi prospectif d’une expérience v2. Le suivi réévalue les bougies clôturées depuis son activation, à la minute, dans la limite des données disponibles en cache. Il faut conserver la version du script. Les profils, le portefeuille manuel et le suivi actif sont locaux au navigateur.

## Archives et sauvegarde

Sauvegarder le dossier data et les scripts avant une migration, services arrêtés. Dans l’Atelier, « Reprendre » traite les archives qui n'ont pas encore été simulées avec les versions actuelles du moteur et du script. L’annulation intervient entre deux simulations. Les anciens résultats restent disponibles. Les simulations reprises utilisent les réglages actuels quand un paramètre manque. Les empreintes identifient les fichiers compressés stockés dans data/snapshots. Conserver la base SQLite et ce dossier ensemble. Les données de marché, les rapports locaux et les instantanés sont exclus du dépôt.

## Contrôles de développement

```powershell
backend/.venv/Scripts/python.exe -m pytest -q backend/tests -p no:cacheprovider
npm.cmd --prefix frontend run build
```

Les tests couvrent les calculs, la sélection chronologique, le traitement des erreurs et des scénarios synthétiques. Les données réelles dépendent du fournisseur. Les résultats des simulations restent sensibles à la qualité de l’historique, aux frais et aux hypothèses d’exécution.
