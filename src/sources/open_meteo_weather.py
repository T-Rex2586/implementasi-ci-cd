"""Open-Meteo Weather API ingestion across all 38 Indonesian provinces."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pandas as pd
import requests

from src.config import MONITORED_PROVINCES, MonitoredProvince, Settings
from src.utils.storage import persist_dataset_csv

HOURLY_VARS = (
    "temperature_2m",
    "relative_humidity_2m",
    "precipitation",
    "wind_speed_10m",
    "wind_direction_10m",
    "surface_pressure",
)


def parse_weather_response(
    payload: dict[str, Any] | list[dict[str, Any]],
    provinces: tuple[MonitoredProvince, ...],
    ingested_at_utc: str,
) -> pd.DataFrame:
    """Normalize Open-Meteo Weather JSON into a flat province-level DataFrame."""
    entries = payload if isinstance(payload, list) else [payload]
    rows: list[dict[str, Any]] = []

    for prov, entry in zip(provinces, entries, strict=False):
        hourly = entry.get("hourly") or {}
        times = hourly.get("time") or []
        for idx, ts in enumerate(times):
            row: dict[str, Any] = {
                "province": prov.province,
                "latitude": entry.get("latitude", prov.latitude),
                "longitude": entry.get("longitude", prov.longitude),
                "timestamp_utc": ts,
            }
            for var in HOURLY_VARS:
                values = hourly.get(var) or []
                row[var] = values[idx] if idx < len(values) else None
            row["ingested_at_utc"] = ingested_at_utc
            rows.append(row)

    columns = [
        "province",
        "latitude",
        "longitude",
        "timestamp_utc",
        *HOURLY_VARS,
        "ingested_at_utc",
    ]
    if not rows:
        return pd.DataFrame(columns=columns)

    df = pd.DataFrame(rows)[columns]
    return df.drop_duplicates(subset=["province", "timestamp_utc"]).reset_index(drop=True)


def fetch_weather(
    session: requests.Session,
    settings: Settings,
    compact_timestamp: str,
) -> dict[str, Any]:
    """Fetch hourly meteorological data from Open-Meteo for all 38 Indonesian provinces."""
    params = {
        "latitude": ",".join(str(prov.latitude) for prov in MONITORED_PROVINCES),
        "longitude": ",".join(str(prov.longitude) for prov in MONITORED_PROVINCES),
        "hourly": ",".join(HOURLY_VARS),
        "forecast_days": 1,
        "timezone": "UTC",
    }
    response = session.get(
        settings.open_meteo_weather_url,
        params=params,
        timeout=settings.request_timeout_seconds,
    )
    response.raise_for_status()
    ingested_at_utc = datetime.now(UTC).isoformat()
    df = parse_weather_response(
        response.json(),
        provinces=MONITORED_PROVINCES,
        ingested_at_utc=ingested_at_utc,
    )

    latest_path, history_path = persist_dataset_csv(
        df=df,
        source_dir=settings.data_dir / "weather",
        latest_filename="latest_weather.csv",
        history_prefix="weather",
        compact_timestamp=compact_timestamp,
    )
    return {
        "records": int(len(df)),
        "output": latest_path.as_posix(),
        "history_output": history_path.as_posix(),
    }
