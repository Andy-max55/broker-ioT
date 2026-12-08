#!/usr/bin/env python3
"""Émetteur MQTT simulant des capteurs climatiques (température, humidité, pression)."""

from __future__ import annotations

import json
import os
import random
import socket
import sys
import threading
import time
from datetime import datetime

import paho.mqtt.client as mqtt
from dotenv import load_dotenv

INTERVALLE_SECONDES = 3
DELAI_CONNEXION_SECONDES = 5

CAPTEURS = {
    "temperature": {
        "unite": "°C",
        "base": 21.5,
        "variation": 0.3,
        "min": 18.0,
        "max": 26.0,
        "decimales": 1,
    },
    "humidite": {
        "unite": "%",
        "base": 48.0,
        "variation": 1.2,
        "min": 30.0,
        "max": 75.0,
        "decimales": 1,
    },
    "pression": {
        "unite": "hPa",
        "base": 1013.2,
        "variation": 0.4,
        "min": 990.0,
        "max": 1035.0,
        "decimales": 1,
    },
}


def charger_configuration() -> tuple[str, int, str, str]:
    """Charge la configuration depuis le fichier .env."""
    load_dotenv()

    broker_host = os.getenv("BROKER_HOST", "127.0.0.1").strip() or "127.0.0.1"
    broker_port_brut = os.getenv("BROKER_PORT", "1883").strip() or "1883"
    topic_prefix = os.getenv("TOPIC_PREFIX", "salle/binome1/climat").strip().rstrip("/")
    client_id = os.getenv("CLIENT_ID", "emetteur-binome1").strip() or "emetteur-binome1"

    try:
        broker_port = int(broker_port_brut)
    except ValueError:
        print(
            f"[ERREUR] Port MQTT invalide dans .env (BROKER_PORT={broker_port_brut!r}).",
            file=sys.stderr,
        )
        sys.exit(1)

    return broker_host, broker_port, topic_prefix, client_id


def generer_valeur(valeur_actuelle: float, cfg: dict) -> float:
    """Fait varier légèrement une mesure autour de sa valeur de base."""
    retour_base = (cfg["base"] - valeur_actuelle) * 0.15
    delta = random.uniform(-cfg["variation"], cfg["variation"]) + retour_base
    nouvelle_valeur = max(cfg["min"], min(cfg["max"], valeur_actuelle + delta))
    return round(nouvelle_valeur, cfg["decimales"])


def main() -> None:
    broker_host, broker_port, topic_prefix, client_id = charger_configuration()

    connexion_event = threading.Event()
    statut_connexion: dict[str, object] = {"ok": False, "detail": ""}

    def on_connect(client, userdata, flags, reason_code, properties) -> None:
        if reason_code == 0 or getattr(reason_code, "is_failure", False) is False:
            statut_connexion["ok"] = True
            statut_connexion["detail"] = str(reason_code)
        else:
            statut_connexion["ok"] = False
            statut_connexion["detail"] = str(reason_code)
        connexion_event.set()

    def on_disconnect(client, userdata, disconnect_flags, reason_code, properties) -> None:
        if reason_code != 0 and getattr(reason_code, "is_failure", False):
            print(
                f"[AVERTISSEMENT] Déconnexion inattendue du broker MQTT ({reason_code}).",
                file=sys.stderr,
            )

    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=client_id,
    )
    client.on_connect = on_connect
    client.on_disconnect = on_disconnect

    print(
        f"Connexion au broker MQTT {broker_host}:{broker_port} "
        f"(client_id={client_id}, préfixe={topic_prefix})..."
    )

    try:
        client.connect(broker_host, broker_port, keepalive=60)
    except ConnectionRefusedError:
        print(
            f"[ERREUR] Connexion refusée par le broker MQTT {broker_host}:{broker_port}. "
            "Vérifiez que Mosquitto est démarré et écoute sur ce port.",
            file=sys.stderr,
        )
        sys.exit(1)
    except socket.gaierror:
        print(
            f"[ERREUR] Impossible de résoudre l'adresse du broker MQTT ({broker_host}). "
            "Vérifiez BROKER_HOST dans le fichier .env.",
            file=sys.stderr,
        )
        sys.exit(1)
    except TimeoutError:
        print(
            f"[ERREUR] Délai de connexion dépassé vers le broker MQTT {broker_host}:{broker_port}. "
            "Vérifiez le réseau et le pare-feu (port 1883/tcp).",
            file=sys.stderr,
        )
        sys.exit(1)
    except OSError as exc:
        print(
            f"[ERREUR] Broker MQTT injoignable ({broker_host}:{broker_port}) : {exc.strerror or exc}.",
            file=sys.stderr,
        )
        sys.exit(1)

    client.loop_start()

    if not connexion_event.wait(timeout=DELAI_CONNEXION_SECONDES):
        client.loop_stop()
        client.disconnect()
        print(
            f"[ERREUR] Aucune réponse du broker MQTT {broker_host}:{broker_port} "
            f"après {DELAI_CONNEXION_SECONDES} secondes.",
            file=sys.stderr,
        )
        sys.exit(1)

    if not statut_connexion["ok"]:
        client.loop_stop()
        client.disconnect()
        print(
            f"[ERREUR] Le broker MQTT {broker_host}:{broker_port} a refusé la connexion "
            f"(raison : {statut_connexion['detail']}).",
            file=sys.stderr,
        )
        sys.exit(1)

    print(
        f"Connecté au broker MQTT {broker_host}:{broker_port}. "
        f"Publication toutes les {INTERVALLE_SECONDES} s (Ctrl+C pour arrêter).\n"
    )

    valeurs_courantes = {nom: cfg["base"] for nom, cfg in CAPTEURS.items()}

    try:
        while True:
            maintenant = datetime.now().astimezone()
            heure_affichage = maintenant.strftime("%H:%M:%S")
            timestamp_iso = maintenant.isoformat(timespec="seconds")

            for nom, cfg in CAPTEURS.items():
                valeur = generer_valeur(valeurs_courantes[nom], cfg)
                valeurs_courantes[nom] = valeur

                topic = f"{topic_prefix}/{nom}"
                payload = json.dumps(
                    {
                        "valeur": valeur,
                        "unite": cfg["unite"],
                        "timestamp": timestamp_iso,
                    },
                    ensure_ascii=False,
                )

                resultat = client.publish(topic, payload, qos=0, retain=True)
                if resultat.rc == mqtt.MQTT_ERR_SUCCESS:
                    print(
                        f"[{heure_affichage}] {topic} -> {valeur} {cfg['unite']}",
                        flush=True,
                    )
                else:
                    print(
                        f"[{heure_affichage}] [ERREUR] Échec de publication sur {topic} "
                        f"(code {resultat.rc}).",
                        file=sys.stderr,
                        flush=True,
                    )

            print("-" * 60, flush=True)
            time.sleep(INTERVALLE_SECONDES)
    except KeyboardInterrupt:
        print("\nArrêt demandé (Ctrl+C). Déconnexion propre du client MQTT...")
    finally:
        try:
            client.disconnect()
        except OSError:
            pass
        client.loop_stop()
        print("Client MQTT déconnecté. Au revoir.")


if __name__ == "__main__":
    main()
