#!/usr/bin/env python3
"""Application console Afficheur MQTT pour le suivi climatique.

S'abonne au préfixe de topic configuré dans le fichier .env, décode les
messages JSON reçus depuis le broker Mosquitto et affiche chaque mesure
dans un format lisible dans le terminal.
"""

from __future__ import annotations

import json
import os
import signal
import socket
import sys
import unicodedata
from datetime import datetime
from typing import Any

try:
    from dotenv import load_dotenv
    import paho.mqtt.client as mqtt
except ImportError as exc:
    print(
        f"[ERREUR] Dépendance manquante ({exc.name}). "
        "Installez les dépendances avec : pip install -r requirements.txt",
        file=sys.stderr,
    )
    sys.exit(1)


# Correspondance entre identifiants techniques (normalisés) et affichage humain
MESURES_CONNUES: dict[str, tuple[str, str]] = {
    "temperature": ("Température", "°C"),
    "temp": ("Température", "°C"),
    "humidite": ("Humidité", "%"),
    "humidity": ("Humidité", "%"),
    "hum": ("Humidité", "%"),
    "pression": ("Pression", "hPa"),
    "pressure": ("Pression", "hPa"),
    "pres": ("Pression", "hPa"),
}

HAS_PAHO_V2 = hasattr(mqtt, "CallbackAPIVersion")


def heure_locale() -> str:
    """Retourne l'heure locale courante au format HH:MM:SS."""
    return datetime.now().strftime("%H:%M:%S")


def normaliser_cle(texte: str) -> str:
    """Supprime les accents et met en minuscules pour faciliter la correspondance."""
    sans_accents = unicodedata.normalize("NFKD", texte)
    sans_accents = "".join(c for c in sans_accents if not unicodedata.combining(c))
    return sans_accents.strip().lower()


def charger_configuration() -> dict[str, Any]:
    """Charge et valide la configuration depuis le fichier .env."""
    load_dotenv()

    broker_host = os.getenv("BROKER_HOST", "192.168.1.50").strip()
    if not broker_host:
        print(
            "[ERREUR] La variable BROKER_HOST est vide dans le fichier .env.",
            file=sys.stderr,
        )
        sys.exit(1)

    port_brut = os.getenv("BROKER_PORT", "1883").strip()
    try:
        broker_port = int(port_brut)
        if not (1 <= broker_port <= 65535):
            raise ValueError("port hors plage")
    except ValueError:
        print(
            f"[ERREUR] BROKER_PORT invalide ('{port_brut}'). "
            "Veuillez indiquer un numéro de port entier entre 1 et 65535.",
            file=sys.stderr,
        )
        sys.exit(1)

    topic_prefix = os.getenv("TOPIC_PREFIX", "salle/binome1/climat").strip().rstrip("/")
    if not topic_prefix:
        print(
            "[ERREUR] La variable TOPIC_PREFIX est vide dans le fichier .env.",
            file=sys.stderr,
        )
        sys.exit(1)

    client_id = os.getenv("CLIENT_ID", "afficheur-binome1").strip()
    if not client_id:
        print(
            "[ERREUR] La variable CLIENT_ID est vide dans le fichier .env.",
            file=sys.stderr,
        )
        sys.exit(1)

    return {
        "broker_host": broker_host,
        "broker_port": broker_port,
        "topic_prefix": topic_prefix,
        "topic_filter": f"{topic_prefix}/#",
        "client_id": client_id,
    }


def formater_valeur(valeur: Any) -> str:
    """Formate une valeur numérique ou textuelle proprement."""
    if isinstance(valeur, float):
        return f"{valeur:.2f}".rstrip("0").rstrip(".")
    return str(valeur)


def extraire_mesures(topic: str, donnees: dict[str, Any]) -> list[tuple[str, str, str]]:
    """Extrait une ou plusieurs mesures (nom_clair, valeur, unité) depuis le JSON."""
    sous_topic = topic.split("/")[-1] if topic else ""
    cle_topic = normaliser_cle(sous_topic)

    # 1. Recherche d'une unité explicite dans le payload
    unite_json = None
    for cle_unite in ("unite", "unité", "unit"):
        if cle_unite in donnees and donnees[cle_unite] is not None:
            unite_json = str(donnees[cle_unite]).strip()
            break

    # 2. Recherche d'une valeur générique (ex: {"valeur": 21.5, "unite": "°C"})
    valeur_trouvee = None
    for cle_val in ("valeur", "value", "val"):
        if cle_val in donnees and donnees[cle_val] is not None:
            valeur_trouvee = donnees[cle_val]
            break

    if valeur_trouvee is not None:
        # Détermination du nom clair (via le sous-topic ou un champ descriptif)
        cle_mesure = cle_topic
        if cle_mesure not in MESURES_CONNUES:
            for cle_type in ("mesure", "type", "nom", "name", "capteur", "sensor"):
                if cle_type in donnees and isinstance(donnees[cle_type], str):
                    cle_mesure = normaliser_cle(donnees[cle_type])
                    break

        if cle_mesure in MESURES_CONNUES:
            nom_clair, unite_defaut = MESURES_CONNUES[cle_mesure]
        else:
            nom_clair = sous_topic.capitalize() if sous_topic else "Mesure"
            unite_defaut = ""

        unite = unite_json if unite_json is not None else unite_defaut
        return [(nom_clair, formater_valeur(valeur_trouvee), unite)]

    # 3. Cas alternatif : clé nommée directement (ex: {"temperature": 21.5, "unite": "°C"})
    resultats: list[tuple[str, str, str]] = []
    for cle, val in donnees.items():
        if isinstance(val, (int, float, str)):
            cle_norm = normaliser_cle(cle)
            if cle_norm in MESURES_CONNUES:
                nom_clair, unite_defaut = MESURES_CONNUES[cle_norm]
                unite = unite_json if unite_json is not None else unite_defaut
                resultats.append((nom_clair, formater_valeur(val), unite))

    return resultats


def creer_client_mqtt(config: dict[str, Any], etat: dict[str, bool]) -> mqtt.Client:
    """Crée et configure le client Paho MQTT (compatible v2 et v1)."""
    topic_filter = config["topic_filter"]

    def gerer_connexion(client: mqtt.Client, rc: Any) -> None:
        echec = getattr(rc, "is_failure", rc != 0)
        if not echec:
            etat["connecte"] = True
            print(
                f"[{heure_locale()}] Connecté au broker "
                f"{config['broker_host']}:{config['broker_port']} "
                f"(client_id={config['client_id']})."
            )
            client.subscribe(topic_filter)
            print(
                f"[{heure_locale()}] Abonné à '{topic_filter}'. "
                "En attente des mesures... (Ctrl+C pour quitter)\n"
            )
        else:
            print(
                f"[{heure_locale()}] [ERREUR] Connexion refusée par le broker "
                f"(code : {rc}). Vérifiez la configuration Mosquitto (allow_anonymous).",
                file=sys.stderr,
            )

    def gerer_deconnexion(rc: Any) -> None:
        etat["connecte"] = False
        if etat["arret_demande"]:
            return
        echec = getattr(rc, "is_failure", rc != 0)
        if echec:
            print(
                f"[{heure_locale()}] [ALERTE] Connexion perdue avec le broker "
                f"(code : {rc}). Tentative de reconnexion automatique...",
                file=sys.stderr,
            )
        else:
            print(f"[{heure_locale()}] Déconnecté du broker.")

    def on_message(_client: mqtt.Client, _userdata: Any, msg: mqtt.MQTTMessage) -> None:
        horodatage = heure_locale()
        try:
            texte = msg.payload.decode("utf-8")
            donnees = json.loads(texte)
        except UnicodeDecodeError:
            print(
                f"[{horodatage}] [AVERTISSEMENT] Message binaire non UTF-8 reçu "
                f"sur '{msg.topic}' (ignoré).",
                file=sys.stderr,
            )
            return
        except json.JSONDecodeError:
            print(
                f"[{horodatage}] [AVERTISSEMENT] Payload JSON invalide reçu "
                f"sur '{msg.topic}' : {msg.payload!r}",
                file=sys.stderr,
            )
            return

        if not isinstance(donnees, dict):
            print(
                f"[{horodatage}] [AVERTISSEMENT] Objet JSON attendu sur "
                f"'{msg.topic}', reçu : {donnees!r}",
                file=sys.stderr,
            )
            return

        mesures = extraire_mesures(msg.topic, donnees)
        if not mesures:
            print(
                f"[{horodatage}] [AVERTISSEMENT] Impossible d'extraire une mesure "
                f"du message sur '{msg.topic}' : {donnees}",
                file=sys.stderr,
            )
            return

        mention_retain = " [retain]" if msg.retain else ""
        for nom_clair, valeur, unite in mesures:
            suffixe_unite = f" {unite}" if unite else ""
            print(f"[{horodatage}] {nom_clair:<11} : {valeur}{suffixe_unite}{mention_retain}")

    if HAS_PAHO_V2:
        client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=config["client_id"],
        )

        def on_connect_v2(
            cl: mqtt.Client,
            _userdata: Any,
            _flags: Any,
            reason_code: Any,
            _properties: Any = None,
        ) -> None:
            gerer_connexion(cl, reason_code)

        def on_disconnect_v2(
            _cl: mqtt.Client,
            _userdata: Any,
            _disconnect_flags: Any,
            reason_code: Any,
            _properties: Any = None,
        ) -> None:
            gerer_deconnexion(reason_code)

        client.on_connect = on_connect_v2
        client.on_disconnect = on_disconnect_v2
    else:
        client = mqtt.Client(client_id=config["client_id"])

        def on_connect_v1(
            cl: mqtt.Client, _userdata: Any, _flags: Any, rc: int
        ) -> None:
            gerer_connexion(cl, rc)

        def on_disconnect_v1(_cl: mqtt.Client, _userdata: Any, rc: int) -> None:
            gerer_deconnexion(rc)

        client.on_connect = on_connect_v1
        client.on_disconnect = on_disconnect_v1

    client.on_message = on_message
    client.reconnect_delay_set(min_delay=1, max_delay=15)
    return client


def main() -> None:
    """Point d'entrée principal de l'application console Afficheur."""
    # Force l'encodage UTF-8 sur la console Windows pour afficher les accents et '°C'
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
            sys.stderr.reconfigure(encoding="utf-8")
        except Exception:
            pass

    config = charger_configuration()
    etat = {"arret_demande": False, "connecte": False}
    client = creer_client_mqtt(config, etat)

    def demander_arret(_signum: int, _frame: Any) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGINT, demander_arret)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, demander_arret)

    print("=== Afficheur MQTT - Station Climatique ===")
    print(
        f"Connexion au broker {config['broker_host']}:{config['broker_port']} "
        f"(client_id={config['client_id']})..."
    )

    try:
        client.connect(config["broker_host"], config["broker_port"], keepalive=60)
    except KeyboardInterrupt:
        print(f"\n[{heure_locale()}] Connexion interrompue par l'utilisateur (Ctrl+C).")
        sys.exit(0)
    except ConnectionRefusedError:
        print(
            f"[ERREUR] Connexion refusée par {config['broker_host']}:{config['broker_port']}.\n"
            "Vérifiez que le service Mosquitto est démarré sur le serveur et qu'il écoute "
            "sur 0.0.0.0:1883 (directive 'listener 1883 0.0.0.0').",
            file=sys.stderr,
        )
        sys.exit(1)
    except (TimeoutError, socket.timeout):
        print(
            f"[ERREUR] Délai d'attente dépassé lors de la connexion à "
            f"{config['broker_host']}:{config['broker_port']}.\n"
            "Vérifiez l'adresse IP du serveur, la connectivité réseau et le pare-feu (port 1883).",
            file=sys.stderr,
        )
        sys.exit(1)
    except socket.gaierror:
        print(
            f"[ERREUR] Impossible de résoudre l'hôte '{config['broker_host']}'.\n"
            "Vérifiez la valeur de BROKER_HOST dans le fichier .env.",
            file=sys.stderr,
        )
        sys.exit(1)
    except OSError as exc:
        print(
            f"[ERREUR] Impossible de joindre le broker "
            f"{config['broker_host']}:{config['broker_port']} ({exc}).\n"
            "Vérifiez que le serveur est accessible sur le réseau local.",
            file=sys.stderr,
        )
        sys.exit(1)

    try:
        client.loop_forever(retry_first_connection=False)
    except KeyboardInterrupt:
        etat["arret_demande"] = True
        print(f"\n[{heure_locale()}] Arrêt demandé (Ctrl+C). Déconnexion propre...")
        try:
            client.disconnect()
        except Exception:
            pass
        print("Afficheur arrêté proprement.")
        sys.exit(0)
    except OSError as exc:
        print(
            f"\n[{heure_locale()}] [ERREUR] Erreur réseau fatale : {exc}",
            file=sys.stderr,
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
