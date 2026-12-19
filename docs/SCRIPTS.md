# Écrire et lancer des scripts ArtemisView

Les fichiers Python placés dans `scripts/indicators` et `scripts/strategies` sont proposés dans le terminal après leur chargement par le registre. Les fichiers dont le nom commence par `_` servent de modèles ou d’aides et ne sont pas enregistrés comme scripts. Chaque script déclare un `ID` stable et unique.

## Indicateur

Un indicateur expose `calculate(ctx)`. Il lit un tableau de bougies et ajoute ses tracés au contexte :

```python
from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "mon_rsi"
NAME = "Mon RSI"
DESCRIPTION = "RSI configurable."
OVERLAY = False
INPUTS = [Input("length", "Période", "int", 14, min=2, max=200)]

def calculate(ctx: ScriptContext) -> None:
    value = ta.rsi(ctx.close, int(ctx.inputs["length"]))
    ctx.hline(70, "Surachat")
    ctx.hline(30, "Survente")
    ctx.plot(value, "RSI")
```

`ctx.df` contient les colonnes `time`, `open`, `high`, `low`, `close` et `volume`. Les raccourcis `ctx.time`, `ctx.open`, `ctx.high`, `ctx.low`, `ctx.close` et `ctx.volume` sont des séries pandas alignées sur les lignes du tableau. `ctx.plot`, `ctx.hline`, `ctx.fill`, `ctx.marker` et `ctx.status_tag` ajoutent des éléments au rendu. `OVERLAY = True` place normalement le tracé au-dessus du prix ; `False` crée un sous-panneau.

## Stratégie

Une stratégie expose `generate_signals(ctx)` et retourne une série booléenne par bougie. Les quatre clés reconnues sont `long_entry`, `short_entry`, `long_exit` et `short_exit` ; une clé absente équivaut à aucun signal.

```python
import pandas as pd
from app import pine_ta as ta
from app.script_sdk import Input, ScriptContext

ID = "ema_crossover_demo"
NAME = "Croisement EMA"
DESCRIPTION = "Exemple long et short."
INPUTS = [Input("fast", "EMA rapide", "int", 9, min=2, max=100)]

def generate_signals(ctx: ScriptContext) -> dict[str, pd.Series]:
    fast = ta.ema(ctx.close, int(ctx.inputs["fast"]))
    slow = ta.ema(ctx.close, 21)
    empty = pd.Series(False, index=ctx.df.index)
    return {
        "long_entry": ta.crossover(fast, slow),
        "short_entry": ta.crossunder(fast, slow),
        "long_exit": ta.crossunder(fast, slow),
        "short_exit": ta.crossover(fast, slow),
    }
```

Les séries doivent correspondre à `ctx.df.index` et contenir une valeur par bougie. Le backtester refuse une longueur incorrecte. Les valeurs manquantes de signaux sont traitées comme `False`.

## Unités de temps secondaires

`ctx.security(timeframe, function)` aligne une série secondaire sur les bougies du contexte avec une règle sans lookahead : une bougie supérieure n’est disponible qu’après sa clôture. Exemple :

```python
hourly_rsi = ctx.security("4h", lambda frame: ta.rsi(frame["close"], 14))
```

Le serveur récupère les historiques secondaires avant d’envoyer le contexte à AppContainer pour les unités détectées dans le script ou une entrée simple. L’exécuteur isolé n’a aucune capacité réseau. Si un script construit son unité de temps par une expression indirecte ou arbitraire, le parent peut ne pas la résoudre : les données secondaires seront alors indisponibles dans l’exécuteur et le SDK appliquera son comportement de repli. Utiliser une chaîne littérale ou une entrée `Input` pour les unités de temps utilisées par `ctx.security`.

## Métadonnées et paramètres

Les déclarations `ID`, `NAME`, `DESCRIPTION`, `OVERLAY`, `PROFILE`, `BACKTEST_DEFAULTS`, `BACKTEST_MODE` et `INPUTS` devraient être des littéraux Python. Le registre analyse ces déclarations sans exécuter le module. Si des métadonnées sont calculées dynamiquement, le script doit démarrer dans AppContainer pour les obtenir et peut donc être plus lent.

`Input(key, label, type, default, min, max, step, options, group)` décrit un réglage. Types utilisés : `int`, `float`, `bool`, `select` et `color`. Les bornes `min` et `max` sont appliquées aux entrées numériques.

## Exécution et limites

Sur Windows, le code d’un script s’exécute dans un processus AppContainer neuf. L’environnement ne contient pas les secrets du serveur, l’accès réseau est coupé, les fichiers de l’hôte et le runtime sont en lecture seule, et l’échange JSON est limité à 128 Mio. Le Job Object impose un processus, 1 Gio de mémoire, un délai de 30 secondes par défaut et un plafond d’écriture temporaire de 256 Mio. Le processus est arrêté si le délai ou le quota est dépassé.

Le premier appel après un démarrage prépare une copie temporaire de Python, des paquets et des scripts. Cette préparation peut prendre plusieurs dizaines de secondes ; les appels suivants réutilisent le runtime pendant la vie du serveur. L’arrêt normal supprime son profil et ses fichiers. Une fermeture brutale peut laisser un dossier `artemis-appcontainer-runtime-*` dans le dossier temporaire Windows.

Les scripts importent leurs bibliothèques depuis l’environnement Python du projet. Les modules installés doivent être ajoutés à `backend/requirements.txt`, puis installés dans `backend/.venv`. Garder les scripts compatibles avec les versions installées et éviter les accès directs à des ressources réseau : fournir les données au travers du contexte de calcul.

Pour lancer la vérification AppContainer sur Windows :

```powershell
cd backend
.\.venv\Scripts\python.exe sandbox_integration.py
.\.venv\Scripts\python.exe sandbox_probe.py
```

Voir aussi [sécurité](../SECURITY.md), [dépannage](TROUBLESHOOTING.md) et les modèles sous `scripts/indicators/_template_indicator.py`.
