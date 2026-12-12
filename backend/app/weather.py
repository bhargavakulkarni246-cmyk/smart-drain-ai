import time
import httpx

OPEN_METEO_URL = (
    "https://api.open-meteo.com/v1/forecast"
    "?latitude=12.9415&longitude=77.5659"
    "&current=precipitation,rain,temperature_2m"
    "&hourly=precipitation_probability,precipitation"
    "&forecast_hours=3&timezone=Asia/Kolkata"
)

_cache = {
    "fetched_at": 0.0,
    "data": {
        "source": "Open-Meteo Bengaluru (Live)",
        "temperature_c": 23.0,
        "current_rain_mm_hr": 0.0,
        "next_3h_max_rain_prob_pct": 0,
        "next_3h_max_rain_mm_hr": 0.0,
        "status": "READY",
    },
}


def get_bengaluru_weather(force: bool = False) -> dict:
    now = time.time()
    if not force and (now - _cache["fetched_at"]) < 600:
        return _cache["data"]

    try:
        with httpx.Client(timeout=4.0) as client:
            resp = client.get(OPEN_METEO_URL)
            resp.raise_for_status()
            payload = resp.json()
            curr = payload.get("current", {})
            hourly = payload.get("hourly", {})
            probs = hourly.get("precipitation_probability") or [0]
            precs = hourly.get("precipitation") or [0.0]

            _cache["data"] = {
                "source": "Open-Meteo Bengaluru (Live)",
                "temperature_c": float(curr.get("temperature_2m", 23.0)),
                "current_rain_mm_hr": float(curr.get("precipitation", curr.get("rain", 0.0))),
                "next_3h_max_rain_prob_pct": int(max(probs)),
                "next_3h_max_rain_mm_hr": float(max(precs)),
                "observed_at": curr.get("time"),
                "status": "LIVE",
            }
            _cache["fetched_at"] = now
    except Exception as exc:
        _cache["data"]["status"] = f"CACHED_OFFLINE ({type(exc).__name__})"
        _cache["fetched_at"] = now
    return _cache["data"]
