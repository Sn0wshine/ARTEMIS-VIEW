# Isolation des scripts Python — ArtemisView 2.0

## État

Les indicateurs et stratégies Python s’exécutent dans un processus Windows AppContainer distinct du serveur. Le registre ne lance plus le code d’un script pour en lire les métadonnées : les affectations littérales et les déclarations `Input(...)` sont extraites de l’AST. Les métadonnées dynamiques, les indicateurs, les stratégies, le code produit par le Wizard, les recalculs et les chemins du laboratoire passent par l’exécuteur isolé.

Les appels existants de `script.module.calculate`, `generate_signals` et `compute_artemis_core` sont conservés par une façade. Elle transmet le script, le contexte de bougies, les entrées et les unités secondaires nécessaires à un processus neuf, puis reconstruit les séries pandas et les tracés dans le serveur. Le serveur vérifie l’empreinte du script avant l’envoi.

La même façade couvre les calculs des indicateurs du terminal, les signaux des stratégies et des backtests, les recalculs d’expériences, le scanner et les voies du laboratoire (découverte, optimisation, variantes, analyses multi-unités de temps et multi-actifs, Walk-Forward et évaluation finale du Wizard). Le code produit par le Wizard est exécuté par `sandbox.execute_source`. La lecture de métadonnées non littérales utilise également l’exécuteur. Les appels à `compile` lors de la sauvegarde d’un script ou de la génération d’une stratégie vérifient seulement la syntaxe ; ils n’exécutent pas le code. Le chargement de l’indicateur Artemis appelé par une stratégie générée se fait depuis le worker déjà isolé.

## Permissions et limites

- Le profil AppContainer est créé sans capacité réseau. Le processus reçoit un environnement réduit, sans les variables d’environnement du serveur ni ses secrets.
- Le runtime Python, les bibliothèques et les scripts sont copiés dans un répertoire temporaire accessible en lecture/exécution à l’AppContainer. Le dossier `data` de cette copie et le dossier d’échange sont accessibles en écriture au conteneur. Ils ne contiennent pas la base de l’application.
- Le Job Object limite le groupe à un processus, impose un plafond mémoire de 1 Gio et tue le processus quand il est fermé. Le délai par défaut est de 30 secondes ; les appels peuvent préciser un délai plus court.
- Une seule requête d’échange est présente à la fois. Les entrées et sorties JSON sont plafonnées à 128 Mio. Le parent supprime les fichiers d’échange après chaque appel et réinitialise leurs ACL avant de supprimer le runtime et le profil à l’arrêt normal.
- L’espace temporaire inscriptible du processus (échange et base de données de sa copie) est plafonné à 256 Mio ; le parent surveille ce quota et arrête le processus s’il le dépasse.
- Les bougies secondaires sont récupérées par le serveur de confiance avant l’exécution lorsque leurs unités sont déclarées littéralement ou par une entrée simple du script. Le conteneur ne se connecte jamais au fournisseur de données.

AppContainer réduit les droits Windows du code de script ; ce mécanisme ne remplace ni les mises à jour Windows ni une séparation matérielle. Un script peut lire les bibliothèques et les scripts présents dans la copie du runtime. Une expression d’unité secondaire qu’on ne peut pas résoudre avant l’exécution ne peut pas lancer une requête réseau depuis le conteneur ; le script peut alors manquer de données secondaires et retomber sur son comportement de repli. La limite mémoire est explicite ; le temps CPU n’a pas de quota distinct et est borné par le délai d’exécution.

Le runtime est copié au premier appel isolé de chaque démarrage du serveur. Cette initialisation à froid a un coût visible ; son optimisation et la mesure de latence par scénario restent à faire. Si le serveur ou Windows s’arrête brutalement, des fichiers temporaires ou un profil peuvent rester. Ils sont préfixés `artemis-appcontainer-runtime-` dans le dossier temporaire de l’utilisateur.

## Vérification Windows

Vérification faite sur Windows 10 build 19045 avec Python 3.14.6. `backend/sandbox_integration.py` contrôle les 25 indicateurs et 20 stratégies du registre, le calcul EMA et ses deux tracés, Buy & Hold et ses séries de signaux, un indicateur multi-unités de temps et une stratégie réelle générée par le Wizard. Les contrôles AppContainer ont refusé la lecture et l’écriture d’un fichier temporaire, la lecture et l’écriture dans le workspace, l’écriture dans le runtime, une connexion à un port local témoin, la création d’un processus enfant et la transmission d’une variable témoin du serveur. Un dépassement de quota d’échange simulé a tué le worker et nettoyé ses fichiers. Une boucle infinie a été arrêtée avec un délai de 1,5 s.

Le probe bas niveau `backend/sandbox_probe.py` démarre NumPy et pandas dans AppContainer et peut servir au diagnostic ciblé. Lors du dernier contrôle complet, les **93 tests backend ont passé avec 4 avertissements et aucun échec** en 473,72 s. Le test d’intégration AppContainer a passé séparément. Sur cette machine, le runner devait être lancé en contexte autorisé pour créer un profil AppContainer. Pour reproduire les contrôles :

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q --basetemp='.pytest-appcontainer'
.\.venv\Scripts\python.exe sandbox_integration.py
.\.venv\Scripts\python.exe sandbox_probe.py
```

Ces contrôles couvrent les frontières AppContainer et les principaux chemins du registre, du terminal et du Wizard. Ils ne constituent pas une certification du noyau Windows ni une mesure exhaustive des performances sous toutes les stratégies.
