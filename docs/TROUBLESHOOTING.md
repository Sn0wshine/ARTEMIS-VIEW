# Dépannage

## Le terminal n’affiche pas « API OK »

1. Vérifier que Python et Node.js sont installés et que les dépendances ont été installées depuis la racine du dépôt.
2. Dans deux consoles séparées, démarrer l’API et Vite pour lire directement leurs erreurs :

   ```powershell
   cd backend
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```

   ```powershell
   cd frontend
   npm.cmd run dev
   ```

3. Vérifier qu’aucune autre instance n’utilise les ports `8000` et `5173`, puis redémarrer les deux services ensemble.

## Le premier indicateur est lent ou échoue sous AppContainer

Le premier calcul après le démarrage du serveur copie Python, les paquets et les scripts dans un runtime temporaire. Cette préparation peut prendre plusieurs dizaines de secondes et demande plusieurs centaines de mégaoctets libres. Les appels suivants réutilisent ce runtime. Pour distinguer cette préparation d’une erreur de script, consulter le terminal du backend et lancer :

```powershell
cd backend
.\.venv\Scripts\python.exe sandbox_integration.py
```

AppContainer n’est pris en charge que sous Windows. L’exécuteur doit pouvoir appeler `icacls`, créer un profil AppContainer temporaire et démarrer Python. En cas d’échec de ces opérations, le lancement d’un script échoue explicitement au lieu de l’exécuter avec les droits du serveur. Consulter [SECURITY.md](../SECURITY.md) pour les permissions et limites appliquées.

Après une fermeture brutale, vérifier qu’aucun serveur ArtemisView n’est encore actif avant de supprimer manuellement un ancien dossier `artemis-appcontainer-runtime-*` dans `%TEMP%`. Le démarrage normal réinitialise ses ACL et supprime le runtime ainsi que le profil.

## Le script est absent de la bibliothèque ou échoue

- Vérifier que le fichier `.py` se trouve dans `scripts/indicators` ou `scripts/strategies`, que son nom ne commence pas par `_` et que son `ID` est stable et unique.
- Lire la trace du backend. Corriger les erreurs d’import, de syntaxe ou de fonctions requises, puis enregistrer à nouveau le fichier.
- Vérifier que les paquets requis sont installés dans `backend/.venv` et déclarés dans `backend/requirements.txt`.
- Les scripts n’ont pas d’accès réseau ni aux fichiers de l’hôte. Pour les unités secondaires, employer une chaîne de timeframe littérale ou une entrée simple et vérifier la disponibilité de l’historique sur le serveur.
- Le processus est arrêté après 30 secondes par défaut, au-delà de 1 Gio de mémoire ou après plus de 256 Mio d’écriture temporaire. Réduire les boucles, les tableaux intermédiaires et la taille des sorties.

## Le backtest est vide ou ne correspond pas au graphique

- Confirmer que le symbole, le fournisseur, l’unité de temps et la période disposent d’un historique suffisant dans SQLite.
- Les signaux de stratégie doivent retourner des séries alignées et de même longueur que les bougies. Vérifier les entrées, la clôture ou l’ouverture suivante, les frais, le glissement, les shorts et les stops.
- Une bougie OHLC incohérente, un timestamp doublonné ou désordonné, ou un signal de taille différente est rejeté.
- Les historiques fournisseurs peuvent différer par fuseau, bougies manquantes, limites d’API ou corrections. Rafraîchir les données puis relancer l’expérience si la comparaison est nécessaire.
- En replay, les unités de temps secondaires sont bornées par la clôture visible ; les bougies futures ne sont pas censées influer sur le résultat.

## Une expérience ne se vérifie plus

La vérification exige que les snapshots soient présents et que l’empreinte du script, du moteur et de l’environnement enregistré corresponde. Restaurer les snapshots depuis une archive, vérifier que les mêmes scripts et la même version Python sont installés, puis réessayer. Les ressources externes d’un script ne sont pas nécessairement incluses dans l’expérience.

## Tests et environnement de commande Windows

La suite Python peut devoir écrire ses fichiers temporaires sous le workspace si le runner n’a pas accès au dossier Temp Windows par défaut :

```powershell
cd backend
.\.venv\Scripts\pytest.exe tests/test_engine.py tests/test_v2.py -q --basetemp='.pytest-artemis'
.\.venv\Scripts\python.exe -m compileall -q app sandbox_integration.py
```

Pour vérifier les droits Windows du conteneur, les scripts multi-timeframes et générés ainsi que les délais, utiliser les deux probes documentés dans le [guide des scripts](SCRIPTS.md).
