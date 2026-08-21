"""Worldwide flight search — any city pair on Earth, keyless by default.

Two layers, honest about what each can do:

1. **Always (keyless):** resolve both endpoints to IATA city codes via Travelpayouts'
   open autocomplete (``autocomplete.travelpayouts.com/places2`` — no key), then hand back a
   **Google Flights deep-link** for the exact route + date. The user sees live prices there and
   books themselves — the same "find it, hand over the link" model as every concierge tool.
2. **With a free Travelpayouts token** (``HIMMY_TRAVELPAYOUTS_TOKEN`` in the env / .env):
   also return **indicative lowest fares** (airline, flight number, price, duration) from the
   Aviasales cached-prices API (``api.travelpayouts.com/aviasales/v3/prices_for_dates``).
   Cached market prices — good for "roughly what does KTM→DEL cost?", not a live GDS.

Nepal DOMESTIC routes are better served by the live ``buddha_air_flights`` tool (real fares).
No booking, no payment — ever.
"""

from __future__ import annotations

import os
from typing import Any
from urllib.parse import quote_plus

from himmy.services.tools.registry import ToolRegistry

from himmy_app.connectors._net import NetError, safe_get_json
from himmy_app.connectors._register import safe_register_local_tool

_AC_URL = "https://autocomplete.travelpayouts.com/places2"
_FARES_URL = "https://api.travelpayouts.com/aviasales/v3/prices_for_dates"
_ALLOW_HOSTS = ("autocomplete.travelpayouts.com", "api.travelpayouts.com")
_HEADERS = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"}


def _token() -> str:
    return (os.environ.get("HIMMY_TRAVELPAYOUTS_TOKEN") or "").strip()


async def _resolve_place(term: str) -> dict[str, Any] | None:
    """Free text → {'code': IATA, 'name', 'country'} via the keyless autocomplete (cities first)."""
    t = (term or "").strip()
    if not t:
        return None
    if len(t) == 3 and t.isalpha():
        return {"code": t.upper(), "name": t.upper(), "country": ""}
    try:
        hits = await safe_get_json(
            _AC_URL, params={"term": t, "locale": "en", "types[]": ["city", "airport"]},
            headers=_HEADERS, allow_hosts=_ALLOW_HOSTS, timeout=15.0,
        )
    except NetError:
        return None
    for h in hits or []:
        code = str(h.get("code") or "")
        if len(code) == 3:
            return {"code": code.upper(), "name": str(h.get("name") or t),
                    "country": str(h.get("country_name") or "")}
    return None


def _google_flights_link(origin: str, dest: str, date: str) -> str:
    q = f"Flights from {origin} to {dest}" + (f" on {date}" if date else "")
    return f"https://www.google.com/travel/flights?q={quote_plus(q)}"


async def _cached_fares(o: str, d: str, date: str, currency: str) -> list[dict[str, Any]]:
    """Indicative lowest fares from Aviasales cached prices (token-gated; [] on any problem)."""
    token = _token()
    if not token:
        return []
    params: dict[str, Any] = {
        "origin": o, "destination": d, "currency": currency.lower(),
        "sorting": "price", "limit": 8, "one_way": "true", "token": token,
    }
    if date:
        params["departure_at"] = date
    try:
        data = await safe_get_json(_FARES_URL, params=params, headers=_HEADERS,
                                   allow_hosts=_ALLOW_HOSTS, timeout=20.0)
    except NetError:
        return []
    out: list[dict[str, Any]] = []
    for f in (data or {}).get("data") or []:
        out.append({
            "airline": str(f.get("airline") or ""),
            "flight_number": str(f.get("flight_number") or ""),
            "depart_at": str(f.get("departure_at") or ""),
            "price": f.get("price"),
            "currency": currency.upper(),
            "duration_min": f.get("duration"),
            "transfers": f.get("transfers"),
        })
    return out


async def flight_search(args: dict[str, Any]) -> dict[str, Any]:
    frm = str(args.get("from") or args.get("origin") or "").strip()
    to = str(args.get("to") or args.get("destination") or "").strip()
    date = str(args.get("date") or "").strip()
    if not frm or not to:
        return {"ok": False, "message": "Where from and where to? (any city or airport worldwide)"}
    o = await _resolve_place(frm)
    d = await _resolve_place(to)
    if not o or not d:
        which = frm if not o else to
        return {"ok": False, "message": f"I couldn't place “{which}” — try the city name or its "
                                        "airport code (e.g. 'London' or 'LHR')."}
    try:
        from himmy_app import home

        currency = home.get().currency
    except Exception:  # noqa: BLE001
        currency = "USD"
    fares = await _cached_fares(o["code"], d["code"], date, currency)
    book_link = _google_flights_link(o["name"], d["name"], date)
    res: dict[str, Any] = {
        "ok": True,
        "from": {"code": o["code"], "name": o["name"], "country": o["country"]},
        "to": {"code": d["code"], "name": d["name"], "country": d["country"]},
        "date": date or "flexible",
        "book_link": book_link,
    }
    if fares:
        res["fares"] = fares
        res["fares_note"] = ("Indicative lowest cached market fares — confirm the live price "
                             "via the booking link.")
    else:
        res["fares"] = []
        res["fares_note"] = ("Live indicative fares need a free Travelpayouts token "
                             "(HIMMY_TRAVELPAYOUTS_TOKEN); the booking link always shows "
                             "current prices.")
    return res


class WorldFlightsConnector:
    """Worldwide flight route + fare lookup (keyless links; token-gated indicative fares)."""

    def register_tools(self, registry: ToolRegistry) -> list[str]:
        safe_register_local_tool(
            registry, name="flight_search", read_only=True, handler=flight_search,
            description=(
                "Search FLIGHTS WORLDWIDE between any two cities/airports — pass `from` and `to` "
                "(names or IATA codes; they're resolved for you) and optional `date` "
                "(YYYY-MM-DD). Always returns a `book_link` (Google Flights for the exact route "
                "+ date) the user opens to see live prices and book THEMSELVES; when indicative "
                "fares are available it also lists the cheapest options (airline, price, "
                "duration). You never book or pay. For NEPAL DOMESTIC routes (KTM-PKR etc.) "
                "prefer `buddha_air_flights` — it has real live fares."
            ),
            args_json_schema={"type": "object", "properties": {
                "from": {"type": "string"}, "to": {"type": "string"},
                "date": {"type": "string"}}, "required": ["from", "to"]},
        )
        return ["flight_search"]


__all__ = ["WorldFlightsConnector", "flight_search"]
