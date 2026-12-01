"""MAGMA Indonesia (PVMBG / Badan Geologi ESDM) volcanic activity scraper."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from src.config import Settings
from src.utils.storage import persist_dataset_json

LEVEL_PATTERNS = [
    (re.compile(r"level\s*iv|awas", re.IGNORECASE), "Level IV (Awas)"),
    (re.compile(r"level\s*iii|siaga", re.IGNORECASE), "Level III (Siaga)"),
    (re.compile(r"level\s*ii|waspada", re.IGNORECASE), "Level II (Waspada)"),
    (re.compile(r"level\s*i\b|normal", re.IGNORECASE), "Level I (Normal)"),
]

PROVINCE_ALIASES = (
    (re.compile(r"\bdaerah\s+istimewa\s+aceh\b", re.IGNORECASE), "Aceh"),
    (re.compile(r"\bdaerah\s+istimewa\s+yogyakarta\b", re.IGNORECASE), "DI Yogyakarta"),
)

VOLCANO_SPLIT_RE = re.compile(r"\s+[-\u2013\u2014]\s+")
REPORT_LINK_TEXT_RE = re.compile(r"^lihat\s+laporan(?:\s+aktivitas)?$", re.IGNORECASE)
LEVEL_PREFIX_RE = re.compile(r"^level\s+(?:iv|iii|ii|i)\b", re.IGNORECASE)
NON_VOLCANO_SLUGS = frozenset(
    {
        "tingkat-aktivitas",
        "laporan",
        "laporan-harian",
        "informasi-letusan",
        "peta-kawasan-rawan-bencana",
        "cctv",
        "gallery",
        "live-seismogram",
    }
)


def _parse_float(value: str) -> float | None:
    try:
        return float(value.replace(",", ".").strip())
    except ValueError:
        return None


def parse_magma_coordinates_html(html: str) -> dict[str, tuple[float, float]]:
    """Extract {volcano_name_lower: (latitude, longitude)} from MAGMA base data table."""
    soup = BeautifulSoup(html, "lxml")
    coords: dict[str, tuple[float, float]] = {}

    for tr in soup.select("table tbody tr"):
        tds = tr.find_all("td")
        if len(tds) < 3:
            continue
        name = " ".join(tds[0].get_text(" ", strip=True).split())
        lat = _parse_float(tds[1].get_text(" ", strip=True))
        lon = _parse_float(tds[2].get_text(" ", strip=True))
        if name and lat is not None and lon is not None:
            coords[name.lower()] = (lat, lon)

    return coords


def _derive_coordinates_url(magma_url: str) -> str:
    stripped = magma_url.rstrip("/")
    if stripped.endswith("/tingkat-aktivitas"):
        return stripped.removesuffix("/tingkat-aktivitas")
    return urljoin(magma_url, "/v1/gunung-api")


def _normalize_level(text: str) -> str:
    for pattern, canonical in LEVEL_PATTERNS:
        if pattern.search(text):
            return canonical
    return "Unknown"


def _normalize_province(raw_province: str) -> str:
    cleaned = " ".join(raw_province.split())
    for pattern, replacement in PROVINCE_ALIASES:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned.strip()


def _extract_volcano_from_cell(td: Any, base_url: str) -> tuple[str, str, str] | None:
    """Parse a MAGMA volcano cell like 'Merapi - DI Yogyakarta Lihat laporan'."""
    link_tag = td.find("a", href=True)
    href = str(link_tag["href"]).strip() if link_tag else ""
    detail_url = urljoin(base_url, href) if href else base_url

    parts = [
        chunk
        for chunk in td.stripped_strings
        if not REPORT_LINK_TEXT_RE.match(chunk.strip())
    ]
    clean_text = " ".join(" ".join(parts).split())
    if not clean_text:
        return None
    if clean_text.lower().startswith("tidak ada gunung api"):
        return None
    if LEVEL_PREFIX_RE.match(clean_text):
        return None

    split_parts = VOLCANO_SPLIT_RE.split(clean_text, maxsplit=1)
    volcano_name = split_parts[0].strip()
    province = _normalize_province(split_parts[1]) if len(split_parts) > 1 else ""
    if not volcano_name:
        return None
    return volcano_name, province, detail_url


def _add_record(
    records: list[dict[str, Any]],
    seen: set[str],
    volcano_name: str,
    province: str,
    level: str,
    detail_url: str,
    scraped_at: str,
    coordinates: dict[str, tuple[float, float]] | None = None,
) -> None:
    key = volcano_name.strip().lower()
    if not key or key in seen or level == "Unknown":
        return
    seen.add(key)
    lat, lon = (coordinates or {}).get(key, (None, None))
    records.append(
        {
            "volcano_name": volcano_name.strip(),
            "province": province,
            "latitude": lat,
            "longitude": lon,
            "activity_level": level,
            "detail_url": detail_url,
            "scraped_at_utc": scraped_at,
        }
    )


def parse_magma_html(
    html: str,
    base_url: str,
    coordinates: dict[str, tuple[float, float]] | None = None,
) -> list[dict[str, Any]]:
    """Extract volcano alert records from MAGMA Indonesia tingkat-aktivitas HTML."""
    soup = BeautifulSoup(html, "lxml")
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    scraped_at = datetime.now(UTC).isoformat()

    current_level = "Unknown"
    for element in soup.find_all(["h1", "h2", "h3", "h4", "h5", "tr", "a"]):
        text = " ".join(element.get_text(" ", strip=True).split())
        if not text:
            continue

        if element.name in {"h1", "h2", "h3", "h4", "h5"}:
            detected = _normalize_level(text)
            if detected != "Unknown":
                current_level = detected
            continue

        if element.name == "tr":
            tds = element.find_all("td", recursive=False) or element.find_all("td")
            if not tds:
                continue
            cells = [" ".join(td.get_text(" ", strip=True).split()) for td in tds]

            # Format 1 (Live MAGMA table): rowspan group header row [Level, Count, optional volcano]
            header_level = _normalize_level(cells[0])
            if len(tds) >= 2 and header_level != "Unknown" and cells[1].isdigit():
                current_level = header_level
                if len(tds) >= 3:
                    parsed = _extract_volcano_from_cell(tds[2], base_url)
                    if parsed is not None:
                        volcano_name, province, detail_url = parsed
                        _add_record(
                            records,
                            seen,
                            volcano_name,
                            province,
                            current_level,
                            detail_url,
                            scraped_at,
                            coordinates,
                        )
                continue

            # Format 1b (Live MAGMA table): single-td continuation rows under rowspan
            if len(tds) == 1:
                parsed = _extract_volcano_from_cell(tds[0], base_url)
                if parsed is not None:
                    volcano_name, province, detail_url = parsed
                    _add_record(
                        records,
                        seen,
                        volcano_name,
                        province,
                        current_level,
                        detail_url,
                        scraped_at,
                        coordinates,
                    )
                continue

            # Format 2: Multi-column table row [Volcano, Province, optional Level]
            if len(cells) >= 2 and not LEVEL_PREFIX_RE.match(cells[0]):
                volcano_name = cells[0]
                province = _normalize_province(cells[1])
                level = _normalize_level(" ".join(cells[2:])) if len(cells) >= 3 else "Unknown"
                if level == "Unknown":
                    level = _normalize_level(" ".join(cells))
                if level == "Unknown":
                    level = current_level
                link_tag = element.find("a", href=True)
                href = str(link_tag["href"]).strip() if link_tag else ""
                detail_url = urljoin(base_url, href) if href else base_url
                _add_record(
                    records,
                    seen,
                    volcano_name,
                    province,
                    level,
                    detail_url,
                    scraped_at,
                    coordinates,
                )
            continue

        if (
            element.name == "a"
            and element.get("href")
            and element.find_parent(["tr", "nav", "header", "footer"]) is None
        ):
            href = str(element["href"]).strip()
            slug = href.split("?", 1)[0].rstrip("/").rsplit("/", 1)[-1].lower()
            if (
                href
                and "gunung-api" in href
                and slug not in NON_VOLCANO_SLUGS
                and not REPORT_LINK_TEXT_RE.match(text)
                and not LEVEL_PREFIX_RE.match(text)
                and len(text) <= 80
            ):
                level = _normalize_level(text)
                if level == "Unknown":
                    level = current_level
                _add_record(
                    records,
                    seen,
                    text,
                    "",
                    level,
                    urljoin(base_url, href),
                    scraped_at,
                    coordinates,
                )

    return records


def fetch_magma_activity(
    session: requests.Session,
    settings: Settings,
    compact_timestamp: str,
) -> dict[str, Any]:
    """Fetch volcanic activity status and coordinates from MAGMA Indonesia portal."""
    response = session.get(settings.magma_url, timeout=settings.request_timeout_seconds)
    response.raise_for_status()

    coordinates: dict[str, tuple[float, float]] = {}
    coords_url = _derive_coordinates_url(settings.magma_url)
    try:
        coords_resp = session.get(coords_url, timeout=settings.request_timeout_seconds)
        coords_resp.raise_for_status()
        coordinates = parse_magma_coordinates_html(coords_resp.text)
    except requests.RequestException:
        coordinates = {}

    records = parse_magma_html(
        response.text,
        base_url=settings.magma_url,
        coordinates=coordinates,
    )

    payload = {
        "source": "MAGMA Indonesia (PVMBG / Badan Geologi ESDM)",
        "url": settings.magma_url,
        "scraped_at_utc": datetime.now(UTC).isoformat(),
        "total_volcanoes": len(records),
        "records": records,
    }
    latest_path, history_path = persist_dataset_json(
        payload=payload,
        source_dir=settings.data_dir / "magma",
        latest_filename="latest.json",
        history_prefix="magma",
        compact_timestamp=compact_timestamp,
    )
    return {
        "records": len(records),
        "output": latest_path.as_posix(),
        "history_output": history_path.as_posix(),
    }
