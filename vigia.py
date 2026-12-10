"""STORM ALERT PY - Vigía meteorológico (prototipo experimental).

Revisa el pronóstico de Open-Meteo para varias localidades y envía un aviso
por ntfy solo cuando las condiciones sugieren tormenta fuerte o severa en las
próximas horas. NO es un sistema oficial: seguir siempre los avisos de la DMH.
"""
import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

TEMA = os.environ.get("NTFY_TOPIC", "").strip()
PRUEBA = os.environ.get("MODO_PRUEBA", "").strip().lower() in ("1", "true", "si")
HORAS = 7            # cuántas horas hacia adelante se revisan
ENFRIAMIENTO_H = 6   # no repetir aviso de la misma localidad antes de estas horas
ARCHIVO_ESTADO = "estado.json"

LOCALIDADES = {
    "Asunción": (-25.2637, -57.5759),
    "Capiatá": (-25.3558, -57.4456),
    "Itauguá": (-25.3881, -57.3578),
    "Luque": (-25.2675, -57.4872),
    "San Lorenzo": (-25.3392, -57.5086),
}

# Umbrales EXPERIMENTALES: hay que calibrarlos con tormentas pasadas de Paraguay.
CAPE_ELEVADO, RACHA_ELEVADA, LLUVIA_ELEVADA = 2000, 55, 8     # J/kg, km/h, mm/h
CAPE_SEVERO, RACHA_SEVERA, LLUVIA_SEVERA = 2500, 70, 15


def obtener(lat, lon):
    params = {
        "latitude": lat, "longitude": lon,
        "hourly": "cape,wind_gusts_10m,precipitation",
        "wind_speed_unit": "kmh", "timezone": "America/Asuncion",
        "forecast_hours": HORAS,
    }
    url = "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.load(r)["hourly"]


def evaluar(h):
    """Devuelve (nivel, horas_hasta_pico, cape_max, racha_max, lluvia_max)."""
    cape = [v or 0 for v in h["cape"]]
    racha = [v or 0 for v in h["wind_gusts_10m"]]
    lluvia = [v or 0 for v in h["precipitation"]]
    nivel, pico = 0, 0
    for i in range(len(cape)):
        n = 0
        if cape[i] >= CAPE_SEVERO and (racha[i] >= RACHA_SEVERA or lluvia[i] >= LLUVIA_SEVERA):
            n = 2
        elif cape[i] >= CAPE_ELEVADO and (racha[i] >= RACHA_ELEVADA or lluvia[i] >= LLUVIA_ELEVADA):
            n = 1
        if n > nivel:
            nivel, pico = n, i
    return nivel, pico, max(cape), max(racha), max(lluvia)


def enviar(titulo, mensaje, prioridad="high", etiquetas="warning"):
    if not TEMA:
        raise SystemExit("Falta el secreto NTFY_TOPIC.")
    req = urllib.request.Request(
        "https://ntfy.sh/" + TEMA, data=mensaje.encode("utf-8"), method="POST",
        headers={"Title": titulo, "Priority": prioridad, "Tags": etiquetas},
    )
    urllib.request.urlopen(req, timeout=30).read()


def cargar_estado():
    try:
        with open(ARCHIVO_ESTADO, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def main():
    ahora = datetime.now(timezone.utc)
    if PRUEBA:
        enviar("STORM ALERT PY", "Prueba del vigía: el sistema automático funciona. Esto no es una alerta real.",
               "default", "white_check_mark")
        print("Aviso de prueba enviado.")
        return

    estado = cargar_estado()
    for nombre, (lat, lon) in LOCALIDADES.items():
        try:
            nivel, pico, cape, racha, lluvia = evaluar(obtener(lat, lon))
        except Exception as e:  # datos caídos: no avisar con datos dudosos
            print(f"{nombre}: error al consultar ({e})")
            continue
        print(f"{nombre}: nivel={nivel} CAPE={cape:.0f} rachas={racha:.0f} lluvia={lluvia:.1f}")
        if nivel == 0:
            continue
        previo = estado.get(nombre, {})
        reciente = False
        if previo:
            t = datetime.fromisoformat(previo["hora"])
            reciente = ahora - t < timedelta(hours=ENFRIAMIENTO_H)
        if reciente and nivel <= previo.get("nivel", 0):
            continue  # ya avisamos de esto hace poco
        etiqueta = "RIESGO SEVERO" if nivel == 2 else "RIESGO ELEVADO"
        cuando = "en la próxima hora" if pico <= 1 else f"en unas {pico} horas"
        enviar(
            f"{etiqueta} de tormenta - {nombre}",
            f"Condiciones favorables para tormentas fuertes {cuando}.\n"
            f"CAPE máx {cape:.0f} J/kg, rachas hasta {racha:.0f} km/h, lluvia hasta {lluvia:.1f} mm/h.\n"
            "Es un aviso de riesgo según pronóstico, no una certeza. Seguí los avisos oficiales de Meteorología.",
            "urgent" if nivel == 2 else "high",
            "rotating_light" if nivel == 2 else "warning",
        )
        estado[nombre] = {"nivel": nivel, "hora": ahora.isoformat()}

    with open(ARCHIVO_ESTADO, "w", encoding="utf-8") as f:
        json.dump(estado, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
