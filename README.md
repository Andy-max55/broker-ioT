# TP IoT — Station Climatique MQTT (Mosquitto, Émetteur & Afficheur)

Projet réalisé dans le cadre du TP IoT sur le protocole **MQTT**. Il met en œuvre une architecture **Publish / Subscribe** complète entre deux postes sur un réseau local :

- **Poste serveur (Linux / Kali)** : héberge le broker **Mosquitto** et exécute l'application **Émetteur** (`emetteur/emetteur.py`), qui simule trois capteurs climatiques (température, humidité, pression) et publie leurs mesures toutes les 3 secondes.
- **Poste client (Windows)** : exécute l'application console **Afficheur** (`afficheur/afficheur.py`), qui s'abonne aux mesures et les affiche en temps réel dans le terminal.

---

## 1. Architecture et arborescence du projet

```mermaid
flowchart LR
    E["Émetteur (Python)\nclient_id: emetteur-binome1"] -- "Publish JSON (retain=True)\nsalle/binome1/climat/{temperature,humidite,pression}" --> B["Broker Mosquitto\n0.0.0.0:1883"]
    B -- "Subscribe\nsalle/binome1/climat/#" --> A["Afficheur (Python)\nclient_id: afficheur-binome1"]
```

```text
.
├── .gitignore
├── README.md
├── broker/
│   └── tp_iot.conf
├── emetteur/
│   ├── .env.example
│   ├── emetteur.py
│   └── requirements.txt
└── afficheur/
    ├── .env.example
    ├── afficheur.py
    └── requirements.txt
```

> Les fichiers `.env` réels (contenant les paramètres locaux tels que l'adresse IP du broker) et les environnements virtuels (`.venv/`, `env/`) sont exclus du dépôt via `.gitignore`.

---

## 2. Configuration du broker Mosquitto (Poste serveur)

Par défaut, Mosquitto n'écoute que sur la boucle locale (`127.0.0.1`) et bloque les connexions distantes anonymes. Pour permettre au poste client de joindre le broker sur le réseau local, le fichier de configuration **`/etc/mosquitto/conf.d/tp_iot.conf`** (copié dans [`broker/tp_iot.conf`](broker/tp_iot.conf)) a été ajouté :

```conf
listener 1883 0.0.0.0
allow_anonymous true
```

### Explication des directives
- `listener 1883 0.0.0.0` : ouvre le port TCP **1883** sur toutes les interfaces réseau du serveur (et non uniquement sur `localhost`).
- `allow_anonymous true` : autorise les clients MQTT à se connecter sans identifiants ni mot de passe dans le cadre du TP.

### Redémarrage et preuve d'écoute sur le port 1883

Après avoir créé `/etc/mosquitto/conf.d/tp_iot.conf`, redémarrer le service puis vérifier l'écoute réseau :

```bash
sudo systemctl restart mosquitto
sudo systemctl status mosquitto
sudo ss -tulpn | grep 1883
```

Sortie attendue prouvant que `mosquitto` écoute bien sur toutes les interfaces (`0.0.0.0:1883`) :

```text
tcp   LISTEN 0      100          0.0.0.0:1883       0.0.0.0:*    users:(("mosquitto",pid=...,fd=...))
```

*(Si un pare-feu est actif sur le serveur, autoriser le port TCP 1883 : `sudo ufw allow 1883/tcp`.)*

---

## 3. Prérequis, installation et lancement

### Prérequis
- **Python 3.10+** installé sur le poste serveur et le poste client.
- **Mosquitto** installé et actif sur le poste serveur (port TCP `1883` accessible depuis le poste client).
- Les deux postes sur le même réseau local (ou joignables en IP).

---

### A. Installation et lancement de l'Émetteur (Poste serveur)

1. Se placer dans le dossier `emetteur/` et créer un environnement virtuel :
   ```bash
   cd emetteur
   python3 -m venv .venv
   source .venv/bin/activate
   ```
2. Installer les dépendances Python :
   ```bash
   pip install -r requirements.txt
   ```
3. Créer le fichier `.env` à partir du modèle `.env.example` :
   ```bash
   cp .env.example .env
   ```
   Contenu type de `emetteur/.env` (le broker tournant sur la même machine, `127.0.0.1` convient) :
   ```env
   BROKER_HOST=127.0.0.1
   BROKER_PORT=1883
   TOPIC_PREFIX=salle/binome1/climat
   CLIENT_ID=emetteur-binome1
   ```
4. Lancer l'émetteur :
   ```bash
   python3 emetteur.py
   ```
   L'émetteur publie toutes les 3 secondes une nouvelle valeur simulée pour `temperature`, `humidite` et `pression` avec `retain=True`. Utiliser `Ctrl+C` pour arrêter proprement le script.

---

### B. Installation et lancement de l'Afficheur (Poste client)

1. Se placer dans le dossier `afficheur/` et créer un environnement virtuel :

   **Windows (PowerShell) :**
   ```powershell
   cd afficheur
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

   **Linux / macOS :**
   ```bash
   cd afficheur
   python3 -m venv .venv
   source .venv/bin/activate
   ```
2. Installer les dépendances Python :
   ```bash
   pip install -r requirements.txt
   ```
3. Créer le fichier `.env` à partir du modèle `.env.example` :

   **Windows (PowerShell) :**
   ```powershell
   Copy-Item .env.example .env
   ```

   **Linux / macOS :**
   ```bash
   cp .env.example .env
   ```
   Adapter `BROKER_HOST` avec l'adresse IP réelle du serveur Mosquitto (et conserver un `CLIENT_ID` distinct de celui de l'émetteur) :
   ```env
   BROKER_HOST=192.168.1.50
   BROKER_PORT=1883
   TOPIC_PREFIX=salle/binome1/climat
   CLIENT_ID=afficheur-binome1
   ```
   > **Important** : En MQTT, chaque client connecté au même broker doit avoir un `CLIENT_ID` unique (`emetteur-binome1` vs `afficheur-binome1`), sinon le broker déconnecte le premier client lors de la connexion du second.

4. Lancer l'afficheur :
   ```bash
   python afficheur.py
   ```

### Exemple de sortie console de l'Afficheur

```text
=== Afficheur MQTT - Station Climatique ===
Connexion au broker 192.168.1.50:1883 (client_id=afficheur-binome1)...
[14:32:01] Connecté au broker 192.168.1.50:1883 (client_id=afficheur-binome1).
[14:32:01] Abonné à 'salle/binome1/climat/#'. En attente des mesures... (Ctrl+C pour quitter)

[14:32:01] Température : 21.5 °C [retain]
[14:32:01] Humidité    : 48.0 % [retain]
[14:32:01] Pression    : 1013.2 hPa [retain]
[14:32:04] Température : 21.7 °C
```

Appuyer sur **`Ctrl+C`** pour déconnecter proprement le client MQTT.

---

## 4. Justifications des 4 décisions d'architecture du TP

### 1. Organisation des topics : 1 topic par mesure + joker `#` côté afficheur
Nous avons choisi une arborescence hiérarchique avec **un topic dédié par grandeur physique** (`<TOPIC_PREFIX>/temperature`, `<TOPIC_PREFIX>/humidite`, `<TOPIC_PREFIX>/pression`) plutôt qu'un unique topic agrégé :
- **Abonnement granulaire** : un client spécialisé (par exemple une alerte thermique) peut s'abonner uniquement à `salle/binome1/climat/temperature` sans recevoir ni parser les autres mesures, tandis que l'afficheur global utilise simplement le joker multi-niveaux **`#`** (`salle/binome1/climat/#`) pour recevoir toutes les mesures d'un seul coup.
- **Évolutivité et découplage** : l'ajout d'un futur capteur (ex. `co2` ou `luminosite`) s'effectue sans modifier les topics ni casser les abonnés existants, et chaque capteur peut publier à sa propre fréquence.
- **Compatibilité avec `retain=True`** : MQTT ne mémorise qu'un seul dernier message retenu **par topic** ; séparer les topics garantit la rétention indépendante de la dernière température, de la dernière humidité et de la dernière pression.

### 2. Format du message : JSON (`{"valeur", "unite", "timestamp"}`)
Chaque publication encode ses données en JSON, par exemple :
```json
{"valeur": 21.5, "unite": "°C", "timestamp": "2026-12-08T14:32:01+01:00"}
```
- **Transport structuré des métadonnées** : le payload transporte non seulement la valeur numérique, mais aussi son **unité** (`°C`, `%`, `hPa`) et son **horodatage ISO 8601**, ce qui évite toute ambiguïté d'interprétation côté abonné.
- **Interopérabilité et extensibilité** : JSON est un standard universel, lisible par un humain pour le débogage, nativement typé (flottants vs chaînes) et facilement extensible (ajout futur d'un champ `capteur` ou `statut`) sans rompre la compatibilité avec l'afficheur.

### 3. Dernier message connu : option `retain=True` à la publication
L'émetteur publie chaque mesure avec `retain=True` (`client.publish(topic, payload, qos=0, retain=True)`) :
- **Affichage immédiat dès la connexion** : le broker Mosquitto conserve en mémoire le dernier message publié sur chaque topic. Dès que l'afficheur se connecte et s'abonne à `<TOPIC_PREFIX>/#`, il reçoit instantanément la dernière valeur connue de chaque capteur (signalée par `[retain]`) sans attendre le prochain cycle d'envoi.
- **Résilience** : après un redémarrage de l'afficheur ou une brève coupure réseau, l'état le plus récent est immédiatement restauré à l'écran, même si un capteur publie à faible fréquence.

### 4. Accès au broker : `allow_anonymous true` sur le réseau de la salle
Nous avons retenu `allow_anonymous true` (combiné à `listener 1883 0.0.0.0`) dans `broker/tp_iot.conf` :
- **Adaptation au cadre pédagogique isolé** : sur le réseau local de la salle de TP, ce choix permet de concentrer le travail sur l'architecture MQTT, la connectivité réseau client/serveur et la logique applicative sans alourdir la mise en place avec la gestion de comptes ou de certificats.
- **Risque assumé et limites en production** : nous assumons explicitement le risque que **n'importe quel client connecté au même réseau local puisse s'abonner aux topics (lecture) ou y publier de fausses mesures (injection/usurpation)**, et que les messages circulent en clair. Dans un contexte réel / production, il faudrait impérativement passer `allow_anonymous false`, configurer une authentification (`password_file`), restreindre les droits par topic via des **ACL** (`acl_file`) et chiffrer les communications avec **TLS sur le port 8883**.
