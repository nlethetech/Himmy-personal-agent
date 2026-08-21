"""Home location — the ONE place the app asks "where does the user live?".

Everything region-aware reads from here instead of hardcoding Nepal: the news Local desk,
weather / air-quality defaults, holiday calendar, routine timezone, and which regional service
packs (Foodmandu, Daraz, Buddha Air, NEPSE, NRB …) are even offered. The stored shape is tiny::

    home.json  →  {"city": "Kathmandu", "country": "Nepal", "country_code": "NP",
                   "lat": 27.7172, "lon": 85.324, "timezone": "Asia/Kathmandu",
                   "currency": "NPR"}

**Default = Kathmandu, Nepal** so existing installs behave exactly as before until the user
sets a home in Settings → Account → You. Setting a home geocodes the city through Open-Meteo's
keyless geocoding API (same provider family as the weather module, guarded by the safe HTTP
helper), so one free call resolves city → coords + country + timezone; the currency comes from
a small ISO-country → currency table (display only — never used for money movement).
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Any

from himmy_app.config import HimmyConfig, load_config
from himmy_app.connectors._net import NetError, safe_get_json

_GEO_URL = "https://geocoding-api.open-meteo.com/v1/search"
_GEO_HOSTS = ("geocoding-api.open-meteo.com",)

#: ISO-3166 alpha-2 → currency code for the countries a solo founder is realistically in.
#: Display/estimation only. Anything unknown falls back to USD, which every price API quotes.
_CURRENCY: dict[str, str] = {
    "NP": "NPR", "IN": "INR", "US": "USD", "GB": "GBP", "AU": "AUD", "CA": "CAD",
    "JP": "JPY", "CN": "CNY", "SG": "SGD", "AE": "AED", "QA": "QAR", "SA": "SAR",
    "KR": "KRW", "TH": "THB", "MY": "MYR", "ID": "IDR", "BD": "BDT", "LK": "LKR",
    "PK": "PKR", "DE": "EUR", "FR": "EUR", "IT": "EUR", "ES": "EUR", "NL": "EUR",
    "PT": "EUR", "IE": "EUR", "AT": "EUR", "BE": "EUR", "FI": "EUR", "GR": "EUR",
    "CH": "CHF", "SE": "SEK", "NO": "NOK", "DK": "DKK", "NZ": "NZD", "BR": "BRL",
    "MX": "MXN", "ZA": "ZAR", "TR": "TRY", "RU": "RUB", "HK": "HKD", "TW": "TWD",
    "VN": "VND", "PH": "PHP", "EG": "EGP", "NG": "NGN", "KE": "KES", "ET": "ETB",
}


@dataclass(frozen=True)
class Home:
    city: str
    country: str
    country_code: str  # ISO-3166 alpha-2, uppercase
    lat: float
    lon: float
    timezone: str
    currency: str

    @property
    def is_nepal(self) -> bool:
        return self.country_code == "NP"


#: The behaviour every install had before home existed.
DEFAULT = Home(city="Kathmandu", country="Nepal", country_code="NP",
               lat=27.7172, lon=85.3240, timezone="Asia/Kathmandu", currency="NPR")


def _path(cfg: HimmyConfig):
    return cfg.data_dir / "home.json"


def get(cfg: HimmyConfig | None = None) -> Home:
    """The user's home, or the Kathmandu default when never set / unreadable."""
    cfg = cfg or load_config()
    try:
        raw = json.loads(_path(cfg).read_text())
        return Home(
            city=str(raw["city"]), country=str(raw["country"]),
            country_code=str(raw["country_code"]).upper(),
            lat=float(raw["lat"]), lon=float(raw["lon"]),
            timezone=str(raw.get("timezone") or "UTC"),
            currency=str(raw.get("currency") or "USD").upper(),
        )
    except Exception:  # noqa: BLE001 - first run / corrupt → the historical default
        return DEFAULT


async def set_city(query: str, cfg: HimmyConfig | None = None) -> Home:
    """Geocode ``query`` (a city, optionally "city, country") and persist it as home.

    Raises ``ValueError`` with a user-facing message when the place can't be found.
    """
    cfg = cfg or load_config()
    q = (query or "").strip()
    if not q:
        raise ValueError("Tell me a city — e.g. 'Kathmandu' or 'Berlin, Germany'.")
    # Open-Meteo matches plain names best; a trailing ", country" narrows client-side.
    name, _, country_hint = q.partition(",")
    try:
        data = await safe_get_json(
            _GEO_URL, params={"name": name.strip(), "count": 8, "language": "en"},
            allow_hosts=_GEO_HOSTS, timeout=15.0,
        )
    except NetError as e:
        raise ValueError(f"Couldn't reach the place lookup service ({e}). Try again.") from e
    results: list[dict[str, Any]] = list((data or {}).get("results") or [])
    hint = country_hint.strip().lower()
    if hint:
        narrowed = [r for r in results
                    if hint in str(r.get("country", "")).lower()
                    or hint == str(r.get("country_code", "")).lower()]
        results = narrowed or results
    if not results:
        raise ValueError(f"I couldn't find a place called “{q}”. Try adding the country.")
    r = results[0]
    cc = str(r.get("country_code") or "").upper() or "US"
    h = Home(
        city=str(r.get("name") or name.strip()),
        country=str(r.get("country") or cc),
        country_code=cc,
        lat=float(r.get("latitude") or 0.0),
        lon=float(r.get("longitude") or 0.0),
        timezone=str(r.get("timezone") or "UTC"),
        currency=_CURRENCY.get(cc, "USD"),
    )
    p = _path(cfg)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(asdict(h), indent=2))
    return h


def is_set(cfg: HimmyConfig | None = None) -> bool:
    """True once the user has explicitly chosen a home (vs the silent default)."""
    cfg = cfg or load_config()
    return _path(cfg).exists()


__all__ = ["Home", "DEFAULT", "get", "set_city", "is_set"]
