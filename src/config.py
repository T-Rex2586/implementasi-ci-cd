"""Runtime configuration for the environmental data ingestion pipeline."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# Indonesia bounding box: [west, south, east, north]
INDONESIA_BBOX: tuple[float, float, float, float] = (95.0, -11.0, 141.0, 6.0)


@dataclass(frozen=True)
class MonitoredProvince:
    """Representative monitoring point for an Indonesian province."""

    province: str
    latitude: float
    longitude: float


MONITORED_PROVINCES: tuple[MonitoredProvince, ...] = (
    # Sumatera (10)
    MonitoredProvince("Aceh", 5.5483, 95.3238),
    MonitoredProvince("Sumatera Utara", 3.5952, 98.6722),
    MonitoredProvince("Sumatera Barat", -0.9471, 100.4172),
    MonitoredProvince("Riau", 0.5071, 101.4478),
    MonitoredProvince("Kepulauan Riau", 0.9186, 104.4467),
    MonitoredProvince("Jambi", -1.6101, 103.6131),
    MonitoredProvince("Sumatera Selatan", -2.9761, 104.7754),
    MonitoredProvince("Kepulauan Bangka Belitung", -2.1316, 106.1169),
    MonitoredProvince("Bengkulu", -3.7928, 102.2608),
    MonitoredProvince("Lampung", -5.4294, 105.2620),
    # Jawa (6)
    MonitoredProvince("DKI Jakarta", -6.2088, 106.8456),
    MonitoredProvince("Banten", -6.1200, 106.1503),
    MonitoredProvince("Jawa Barat", -6.9175, 107.6191),
    MonitoredProvince("Jawa Tengah", -6.9667, 110.4167),
    MonitoredProvince("DI Yogyakarta", -7.7956, 110.3695),
    MonitoredProvince("Jawa Timur", -7.2575, 112.7521),
    # Bali & Nusa Tenggara (3)
    MonitoredProvince("Bali", -8.6705, 115.2126),
    MonitoredProvince("Nusa Tenggara Barat", -8.5833, 116.1167),
    MonitoredProvince("Nusa Tenggara Timur", -10.1772, 123.6070),
    # Kalimantan (5)
    MonitoredProvince("Kalimantan Barat", -0.0263, 109.3425),
    MonitoredProvince("Kalimantan Tengah", -2.2083, 113.9167),
    MonitoredProvince("Kalimantan Selatan", -3.3186, 114.5944),
    MonitoredProvince("Kalimantan Timur", -0.5022, 117.1536),
    MonitoredProvince("Kalimantan Utara", 2.8375, 117.3653),
    # Sulawesi (6)
    MonitoredProvince("Sulawesi Utara", 1.4748, 124.8421),
    MonitoredProvince("Gorontalo", 0.5435, 123.0568),
    MonitoredProvince("Sulawesi Tengah", -0.8917, 119.8707),
    MonitoredProvince("Sulawesi Barat", -2.6747, 118.8885),
    MonitoredProvince("Sulawesi Selatan", -5.1477, 119.4327),
    MonitoredProvince("Sulawesi Tenggara", -3.9985, 122.5130),
    # Maluku (2)
    MonitoredProvince("Maluku", -3.6954, 128.1814),
    MonitoredProvince("Maluku Utara", 0.7373, 127.5588),
    # Papua (6)
    MonitoredProvince("Papua Barat", -0.8615, 134.0620),
    MonitoredProvince("Papua Barat Daya", -0.8762, 131.2558),
    MonitoredProvince("Papua", -2.5337, 140.7181),
    MonitoredProvince("Papua Tengah", -3.3638, 135.5020),
    MonitoredProvince("Papua Pegunungan", -4.0858, 138.9444),
    MonitoredProvince("Papua Selatan", -8.4932, 140.4018),
)


@dataclass(frozen=True)
class Settings:
    """Environment-driven settings for all scrapers and orchestrator."""

    data_dir: Path
    firms_api_key: str | None
    firms_days: int
    firms_sensors: tuple[str, ...]
    magma_url: str
    open_meteo_air_quality_url: str
    open_meteo_weather_url: str
    mcd_stac_search_url: str
    mcd_collection: str
    mcd_lookback_days: int
    mcd_max_items: int
    request_timeout_seconds: int
    http_max_retries: int
    user_agent: str


def get_settings() -> Settings:
    """Load settings from environment variables with sensible defaults."""
    firms_key = os.getenv("FIRMS_API_KEY", "").strip() or None
    return Settings(
        data_dir=Path(os.getenv("DATA_DIR", "data")),
        firms_api_key=firms_key,
        firms_days=int(os.getenv("FIRMS_DAYS", "1")),
        firms_sensors=("VIIRS_SNPP_NRT", "MODIS_NRT"),
        magma_url=os.getenv(
            "MAGMA_URL",
            "https://magma.esdm.go.id/v1/gunung-api/tingkat-aktivitas",
        ),
        open_meteo_air_quality_url=os.getenv(
            "OPEN_METEO_AIR_QUALITY_URL",
            "https://air-quality-api.open-meteo.com/v1/air-quality",
        ),
        open_meteo_weather_url=os.getenv(
            "OPEN_METEO_WEATHER_URL",
            "https://api.open-meteo.com/v1/forecast",
        ),
        mcd_stac_search_url=os.getenv(
            "MCD_STAC_SEARCH_URL",
            "https://planetarycomputer.microsoft.com/api/stac/v1/search",
        ),
        mcd_collection=os.getenv("MCD_COLLECTION", "modis-64A1-061"),
        mcd_lookback_days=int(os.getenv("MCD_LOOKBACK_DAYS", "90")),
        mcd_max_items=int(os.getenv("MCD_MAX_ITEMS", "50")),
        request_timeout_seconds=int(os.getenv("REQUEST_TIMEOUT_SECONDS", "30")),
        http_max_retries=int(os.getenv("HTTP_MAX_RETRIES", "3")),
        user_agent=os.getenv(
            "HTTP_USER_AGENT",
            "tcba-cicd-ingestion-pipeline/1.0 (+https://github.com)",
        ),
    )


def compute_run_slot(now: datetime | None = None) -> tuple[str, str]:
    """Compute the 6-hour UTC run slot path and compact timestamp.

    Returns:
        Tuple of (run_slot, compact_timestamp), e.g.
        ("2026/11/23/1200", "20261123T120000Z").
    """
    current = (now or datetime.now(UTC)).astimezone(UTC)
    slot_hour = (current.hour // 6) * 6
    slot_dt = current.replace(hour=slot_hour, minute=0, second=0, microsecond=0)
    run_slot = slot_dt.strftime("%Y/%m/%d/%H00")
    compact = current.strftime("%Y%m%dT%H%M%SZ")
    return run_slot, compact
