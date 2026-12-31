# SILLAGE — Trading Desk

**EUR/USD · H1 · Exness Standard Cent · capital 20 $**

Dépôt GitHub : **https://github.com/adamsrolanda7-cpu/sillage** (licence MIT)

SILLAGE est un poste de trading local et pédagogique : tu colles ou déposes une capture TradingView, l’application lit le graphique, applique une stratégie **déterministe** (aucun machine learning), affiche un plan complet — entrée, stop loss, take profit, lot, risque en dollars —, le passe au risk gate, puis permet de le **backtester** et de l’**exécuter en simulation papier** ou, si tu le décides, via un **pont local MetaTrader 5** vers ton compte Exness.

Tout reste sur ta machine : l’interface écoute uniquement sur `127.0.0.1`, l’état et les captures sont stockés localement, et aucune clé API Exness n’est nécessaire.

---

## Ce que fait SILLAGE

| Étape | Ce qui se passe |
|---|---|
| **Lire** | Upload ou collage d’une capture TradingView (PNG, JPEG, WebP, 8 Mo max). OCR optionnel de l’axe des prix (Tesseract), extraction des bougies, calcul EMA 50/200, RSI 14, ATR 14. Sans Tesseract, une échelle estimée reste possible en saisissant le prix courant et l’amplitude. |
| **Décider** | Un seul moteur de stratégie partagé par l’analyse, le backtest et le risk gate : tendance H1 + régime D1 + repli RSI puis retournement, SL 1,5 × ATR borné 8–38 pips, TP 2R. |
| **Encadrer** | Plan chiffré + **13 contrôles de risk gate** (géométrie, R:R, taille de lot, risque ≤ 1 %, marge, spread, session, position unique, limites journalières, qualité du setup) et 7 contrôles de confluence. |
| **Backtester** | Backtest déterministe sur l’historique H1/D1 embarqué (2024–2026), sensibilité au spread et Monte Carlo (2 000 tirages). |
| **Exécuter** | Simulation papier par défaut ; mode réel uniquement via le pont local MT5 avec confirmation forte (`EXECUTER`) et contrôles supplémentaires. |
| **Journaliser** | Analyses, positions ouvertes, trades clôturés, courbe d’équité, événements ; réinitialisation du papier sans effacer le journal réel. |

---

## Choisir EUR/USD plutôt que XAU/USD (capital 20 $)

Le choix a été fait pour un compte **Exness Standard Cent** (1 lot = 1 000 unités, pas de 0,01, pip ≈ 0,10 $/lot, levier 1:500) :

- **EUR/USD (`EURUSDm`)** : avec 1 % de risque sur 20 $ (0,20 $), un stop de 17 pips donne **0,11 lot** pour environ **0,19 $** de risque et **0,24 $** de marge. Le lot minimal reste exploitable et le spread (~1,2 pip) pèse peu face à un stop de 15–30 pips.
- **XAU/USD écarté** : la volatilité de l’or et le spread élargi imposent des stops de plusieurs dollars ; même à 0,01 lot, le risque dépasse largement 1 % de 20 $, et la marge/spread deviennent disproportionnés. Sur ce capital, le premier pas est de survivre, pas de chercher le levier.

---

## Démarrage rapide

Prérequis : **Python 3.10+** (testé avec Python 3.14) et une connexion Internet **au tout premier lancement** pour installer les dépendances. **Tesseract est optionnel** : sans lui, la lecture de l’axe des prix est estimée (les bougies restent analysées) et un avertissement s’affiche.

### Icône sur le bureau (Garuda / KDE, Linux) — installation en un clic

Pour installer SILLAGE comme une application : une icône **SILLAGE** apparaît sur le bureau (et dans le menu applications), et un clic l’ouvre dans FireDragon.

```bash
git clone https://github.com/adamsrolanda7-cpu/sillage.git
cd sillage
chmod +x install-desktop.sh
./install-desktop.sh
```

- L’installeur copie l’application dans `~/.local/share/sillage-app`, crée le raccourci **`~/Desktop/SILLAGE.desktop`**, les entrées de menu **SILLAGE — Trading Desk** et **SILLAGE — Arrêter**, puis prépare l’environnement `.venv` (connexion Internet au premier passage).
- **Double-clique sur l’icône SILLAGE du bureau** : le serveur démarre en arrière-plan si besoin et la page s’ouvre dans le navigateur par défaut (FireDragon). Si KDE demande si tu fais confiance au raccourci, clique sur **Continuer** / **Autoriser**.
- Si SILLAGE tourne déjà (par exemple lancé avec `./run.sh`), un clic sur l’icône rouvre simplement l’interface dans le navigateur.
- Pour arrêter SILLAGE : menu applications → **SILLAGE — Arrêter**.
- Désinstaller : `bash ~/.local/share/sillage-app/install-desktop.sh --uninstall` (le journal et les réglages dans `~/.local/share/sillage` sont conservés).
- Depuis un ZIP : décompresse l’archive, ouvre un terminal dans `sillage-main` puis lance `bash install-desktop.sh`.
- Options : `--no-deps` (ne pas installer les dépendances tout de suite, le premier clic s’en charge) et `--help`.

### Garuda Linux (Dragonized) + FireDragon

```bash
git clone https://github.com/adamsrolanda7-cpu/sillage.git
cd sillage
chmod +x run.sh
./run.sh
```

Sans `git`, télécharge l’archive depuis https://github.com/adamsrolanda7-cpu/sillage/archive/refs/heads/main.zip, décompresse-la puis lance `bash run.sh` dans le dossier `sillage-main`.

`run.sh` crée automatiquement un environnement isolé `.venv`, installe les dépendances la première fois, puis lance SILLAGE et ouvre **http://127.0.0.1:8080** dans ton navigateur par défaut (FireDragon s’il est configuré comme navigateur par défaut). Rien n’est installé dans le système : tout reste dans le dossier du projet et dans `~/.local/share/sillage`.

- Si le script n’est pas exécutable après extraction d’un ZIP : `bash run.sh`.
- Si le navigateur ne s’ouvre pas tout seul, ouvre l’adresse affichée dans le terminal (`http://127.0.0.1:8080`) dans FireDragon.
- Si Python manque : `sudo pacman -S python` (Garuda/Arch).
- FireDragon est un Firefox durci : SILLAGE ne charge **aucune ressource externe** (polices, scripts, images et styles sont servis par l’application), donc aucune exception de pistage n’est nécessaire. Si FireDragon demande l’autorisation d’accéder au réseau local, accepte.
- Port déjà occupé ou différent : `./run.sh --port 8081`. Sans ouvrir de navigateur : `./run.sh --no-browser`.
- Sous Garuda/Linux, le **mode papier** et le **pont MT5 simulé** (`--simulate`) fonctionnent ; le pont MT5 réel (paquet `MetaTrader5`) nécessite Windows.

### Installation manuelle (tous systèmes)

```bash
# Linux / macOS
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 -m sillage            # ouvre http://127.0.0.1:8080
```

```powershell
# Windows PowerShell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m sillage
```

Options utiles :

```bash
./run.sh --no-browser                  # charge aussi un fichier .env s'il existe
./run.sh --lan                         # accès téléphone sur le même Wi-Fi (voir ci-dessous)
./run.sh --port 8081                   # autre port
SILLAGE_OFFLINE=1 ./run.sh --no-browser   # aucun appel réseau (données embarquées)
python3 -m sillage --no-browser --port 8080   # sans run.sh (dépendances déjà installées)
```

### Utiliser SILLAGE depuis ton téléphone (même Wi-Fi)

```bash
./run.sh --lan
```

SILLAGE affiche alors une adresse du type **`http://192.168.1.25:8080`**. Ouvre cette adresse dans le navigateur du téléphone connecté au même Wi-Fi/box que le PC. Le PC doit rester allumé et SILLAGE lancé.

- Si le port est bloqué par le pare-feu du PC : `sudo ufw allow 8080/tcp` (ufw) ou `sudo firewall-cmd --add-port=8080/tcp` (firewalld ; ajoute `--permanent` pour conserver la règle).
- **Aucune authentification** : `--lan` expose SILLAGE à tous les appareils du réseau. Reste sur un Wi-Fi privé de confiance, utilise le mode papier/démo depuis le téléphone, et arrête SILLAGE (`Ctrl+C`) après usage.
- Si la page ne s’ouvre pas : vérifie que le téléphone n’est pas en 4G ou sur un Wi-Fi invité, que le routeur n’isole pas les appareils (AP isolation), et que le port 8080 est autorisé.
- L’accès à distance hors de chez toi (4G, autre réseau) n’est pas prévu : SILLAGE est une application locale.

### Tesseract (optionnel, pour lire les prix de l’axe)

- **Garuda / Arch** : `sudo pacman -S tesseract tesseract-data-eng`
- **Debian / Ubuntu** : `sudo apt install tesseract-ocr`
- **macOS** : `brew install tesseract`
- **Windows** : installeur Tesseract (UB Mannheim) puis vérifie que `tesseract` est dans le `PATH`.

---

## Les cinq espaces

| Onglet | Rôle |
|---|---|
| **Analyser** | Démo intégrée (capture + plan de référence) ou capture personnelle (upload / collage). Affiche le plan, les niveaux tracés sur la capture, la confluence, le risk gate dépliable, le rationale et le ticket à copier. |
| **Backtest** | Lance le backtest de référence, ajuste le spread, affiche statistiques, courbe d’équité, trades, sensibilité et Monte Carlo. |
| **Exécution** | Compte papier (solde, équité, positions, limites du jour), configuration du pont MT5 (URL locale, jeton, symbole `EURUSDm`), test du pont, mode papier ou réel, exécution et clôture. |
| **Journal** | Historique des trades (filtres), positions ouvertes, analyses, courbe d’équité et événements. |
| **Réglages** | Paramètres actifs de la stratégie, FAQ (« le programme apprend-il ? », « plateforme ou stratégie d’abord ? »), limites et cadre de sécurité. |

---

## Backtest de référence

Données H1/D1 embarquées (EUR/USD, Yahoo Finance), spread 1,2 pip + slippage 0,2 pip par trade, arrondi au pas de lot Standard Cent :

| Indicateur | Valeur |
|---|---|
| Période | 2024-03-05 → 2026-12-21 |
| Capital | 20,00 $ → **21,76 $** (+8,78 %) |
| Trades | 74 (0,51 / semaine), 0 signal ignoré |
| Taux de réussite | 41,9 % |
| Profit factor | 1,22 |
| R moyen | 0,115 R · espérance 0,0237 $ / trade |
| Drawdown max | 13,88 % (3,00 $) · 8 pertes consécutives |
| Sans arrondi de lot (à 3 300 $) | 3 569,62 $ (+8,17 %), PF 1,19, DD 14,76 % |
| Monte Carlo (2 000 tirages) | P(profit) 74,7 % · médiane +8,0 % · p5 −11,0 % · p95 +30,3 % · DD médian 8,8 % · ruine 0 % |
| Sensibilité spread (0,8 / 1,2 / 1,8 pip) | +10,6 % (PF 1,27) / +8,78 % (PF 1,22) / +5,55 % (PF 1,13) |

Détails, définitions et variantes testées : [`docs/RESEARCH.md`](docs/RESEARCH.md) et [`docs/STRATEGY.md`](docs/STRATEGY.md).

---

## Exécution : simulation papier et pont MT5

**Mode papier (par défaut, recommandé à 17 ans).** Le risk gate complet s’applique (hors session = avertissement, pas un blocage), la position est ouverte au prix du plan, et le cours courant est vérifié immédiatement : si le SL ou le TP est déjà dépassé, la position est résolue tout de suite.

**Mode réel.** Exness ne propose pas de clé API retail simple pour MT5 : SILLAGE passe par un **pont local** (`bridge/mt5_bridge.py`) qui s’exécute sur la machine Windows où le terminal Exness MT5 est ouvert.

```bash
# Tester tout le parcours « réel » sans MT5 (Linux, macOS ou Windows)
python3 bridge/mt5_bridge.py --simulate --token dev-token --port 8787
```

Puis dans SILLAGE → **Exécution** : URL `http://127.0.0.1:8787`, jeton `dev-token`, symbole `EURUSDm` (la casse compte), **Tester le pont**, mode **réel**. En réel, l’ordre n’est envoyé qu’avec la case cochée **et** le mot `EXECUTER`, hors horaires interdits, avec 13/13 contrôles au vert, un pont joignable et MT5 connecté, une valeur de pip cohérente avec le Standard Cent (≈ 0,10 $/pip/lot) et un prix proche du plan (écart ≤ 50 % de la distance de stop).

Guide complet (Windows, MetaTrader5, sécurité, dépannage) : [`docs/EXNESS_EXECUTION.md`](docs/EXNESS_EXECUTION.md) et [`bridge/README.md`](bridge/README.md).

---

## Ce que SILLAGE ne fait pas

- **Aucun machine learning, aucun apprentissage automatique.** La stratégie est un ensemble de règles fixes et lisibles. Le backtest **vérifie** ces règles, il ne les entraîne pas ; l’application ne modifie aucune règle après un trade.
- **Pas un conseil en investissement.** Aucun gain n’est garanti ; le trading à effet de levier peut effacer un capital.
- **Pas de contournement d’âge ni de KYC.** À 17 ans : compte papier et compte **démo** Exness. Un compte réel ne s’ouvre qu’à la majorité et après vérification KYC Exness.
- **Pas de multi-actifs.** La stratégie est calibrée pour EUR/USD H1 ; une autre paire ou unité de temps déclenche un avertissement.
- **Pas de gestion automatique du break-even ni du trailing en réel.** Le backtest les applique ; en réel, l’ordre MT5 porte le SL et le TP initiaux, à toi de les ajuster dans MT5 si tu suis la gestion complète.
- **Pas d’écoute réseau par défaut.** SILLAGE et le pont écoutent sur `127.0.0.1` ; `--lan` (ou `--allow-remote`) ouvre explicitement l’accès au réseau local, sans authentification — à réserver à un Wi-Fi privé et au mode papier/démo.

---

## Sécurité et données locales

- Interface et API liées à `127.0.0.1` par défaut ; `--lan` est le seul moyen simple d’ouvrir l’accès au téléphone (réseau local uniquement, sans mot de passe). En-têtes CSP stricte (`script-src 'self'`, aucune ressource externe), `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: no-referrer`.
- État local dans `SILLAGE_DATA_DIR` (défaut `~/.local/share/sillage`), fichiers `state.json` en permissions `0600`, captures limitées aux 50 dernières, noms aléatoires et protection contre la traversée de répertoire.
- Le jeton du pont n’est **jamais** renvoyé par l’API de configuration (seulement `token_set: true/false`) ; il est stocké localement dans `state.json` et transmis au pont via l’en-tête `X-Sillage-Token`.
- Le pont refuse les requêtes sans jeton et les corps trop volumineux ; il n’écoute que sur `127.0.0.1` sauf `--allow-remote`, et SILLAGE refuse toute URL de pont non locale.
- Aucune donnée n’est envoyée à un service tiers, hors requêtes publiques Yahoo Finance pour les cours H1/D1 quand elles sont disponibles (repli automatique sur l’historique embarqué).

---

## Structure du dépôt

```text
sillage/
├── sillage/                 # Application Python (FastAPI + moteur)
│   ├── __main__.py          # Lancement local : python3 -m sillage
│   ├── app.py               # API JSON, statiques, sécurité (CSP, en-têtes)
│   ├── strategy.py          # Moteur déterministe unique + risk gate
│   ├── backtest.py          # Backtest, sensibilité, Monte Carlo
│   ├── chart_vision.py      # OCR axe des prix + extraction des bougies
│   ├── analysis.py          # Orchestration capture → plan
│   ├── execution.py         # Papier, pont MT5, journal, réglages
│   ├── market_data.py       # Yahoo Finance + repli embarqué
│   ├── storage.py           # État local, captures, permissions
│   ├── data/                # Historique H1/D1 embarqué (EUR/USD)
│   └── static/              # Interface (HTML, CSS, JS, polices, images)
├── bridge/
│   ├── mt5_bridge.py        # Pont HTTP local MT5 + broker simulé
│   └── README.md            # API du pont, installation, tests
├── tools/make_demo_chart.py # Régénère la capture de démo
├── tests/                   # Suite pytest (108 tests)
├── docs/
│   ├── STRATEGY.md          # Règles exactes de la stratégie
│   ├── RESEARCH.md          # Backtest, robustesse, variantes, limites
│   └── EXNESS_EXECUTION.md  # Compte Exness, pont MT5, sécurité, dépannage
├── CAHIER_DES_CHARGES.md    # Spécification complète et direction artistique
├── requirements.txt         # Dépendances d’exécution épinglées
├── requirements-dev.txt     # + pytest
├── run.sh                   # Lancement : prépare .venv puis démarre SILLAGE
├── setup-env.sh             # Crée .venv et installe les dépendances (une fois par version)
├── install-desktop.sh       # Installe l’icône sur le bureau + le menu applications
├── desktop/
│   ├── sillage-launch.sh    # Lance SILLAGE en arrière-plan et ouvre le navigateur
│   └── sillage-stop.sh      # Arrête SILLAGE (entrée de menu)
├── .env.example             # Variables d’environnement documentées
└── LICENSE                  # MIT
```

---

## Tests

```bash
# depuis le dépôt cloné
git clone https://github.com/adamsrolanda7-cpu/sillage.git
cd sillage
pip install -r requirements-dev.txt
python3 -m pytest -q
```

La suite comporte **108 tests** (environ 1 min 30, Tesseract peut allonger le premier passage) : CLI et accès réseau local, stratégie, risk gate, backtest et variantes de référence, lecture de capture, API/statiques/sécurité, exécution papier et réelle simulée, pont MT5 simulé (authentification, validation, ordres, clôture) et installation du raccourci bureau (génération des `.desktop`, lanceur, arrêt, désinstallation). Les tests forcent `SILLAGE_OFFLINE=1` et un dossier de données temporaire isolé.

---

## Variables d’environnement

| Variable | Effet | Défaut |
|---|---|---|
| `SILLAGE_DATA_DIR` | Dossier de l’état local, des captures et du cache de marché | `~/.local/share/sillage` |
| `SILLAGE_OFFLINE` | `1`, `true` ou `yes` : utilise seulement les données embarquées, aucun appel réseau | désactivé |
| `SILLAGE_BRIDGE_TOKEN` | Jeton par défaut du pont MT5 (sinon `--token`, sinon généré au démarrage) | — |

Voir [`.env.example`](.env.example). Les variables ne sont pas chargées automatiquement par Python : exporte-les dans ton shell ou utilise `./run.sh` (qui charge `.env`).

---

## Documentation

- [`CAHIER_DES_CHARGES.md`](CAHIER_DES_CHARGES.md) — objectifs, périmètre, choix, architecture, direction artistique, sécurité, critères d’acceptation.
- [`docs/STRATEGY.md`](docs/STRATEGY.md) — règles exactes et contrôles.
- [`docs/RESEARCH.md`](docs/RESEARCH.md) — méthodologie du backtest, résultats, variantes, limites.
- [`docs/EXNESS_EXECUTION.md`](docs/EXNESS_EXECUTION.md) — exécution réelle via Exness MT5.
- [`bridge/README.md`](bridge/README.md) — référence technique du pont local.

---

## Direction artistique

**SILLAGE — Trading Desk**, thème « Nocturne éditorial » : encre profonde (`#06090F`, `#0B1119`), ivoire (`#F5F0E6`), or (`#E5B36B`) pour l’accent, turquoise haussier (`#3DD9B0`) et corail baissier (`#F07A6A`) utilisés avec parcimonie. Titres en **Fraunces**, interface en **Manrope**, prix en **JetBrains Mono**. L’objectif : un poste de trading lisible, calme et inspirant, loin des interfaces saturées de rouge.

---

## Avertissement

SILLAGE est un outil éducatif. Il ne fournit pas de conseil financier et ne garantit aucun résultat. Le trading à effet de levier comporte un risque élevé de perte en capital ; sur un compte de 20 $, la priorité est d’apprendre en simulation. Mineur : reste sur le compte papier et la démo Exness ; n’ouvre un compte réel qu’une fois majeur et après le KYC Exness.

Code sous licence [MIT](LICENSE).
