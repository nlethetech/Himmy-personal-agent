"""Worldwide exchange rates — any currency to any currency, keyless.

Rates come from the open ER-API endpoint (``GET open.er-api.com/v6/latest/{BASE}``) — ~160
currencies including NPR, no key, refreshed daily, explicitly free for this use. This is the
GLOBAL companion to the Nepal-official ``nrb_forex`` tool (NRB publishes the official Nepali
counter rates; ER-API answers "what's 100 EUR in JPY?" anywhere in the world).

Read-only: quotes + conversion arithmetic; no money ever moves.
"""

from __future__ import annotations

from typing import Any

from himmy.services.tools.registry import ToolRegistry

from himmy_app.connectors._net import NetError, safe_get_json
from himmy_app.connectors._register import safe_register_local_tool

_URL = "https://open.er-api.com/v6/latest/{base}"
_ALLOW_HOSTS = ("open.er-api.com",)


def _code(v: Any, default: str = "") -> str:
    s = str(v or "").strip().upper()
    return s if len(s) == 3 and s.isalpha() else default


async def fx_rates(args: dict[str, Any]) -> dict[str, Any]:
    base = _code(args.get("base") or args.get("from"))
    if not base:
        # Default the base to the user's home currency — "what's the dollar at?" just works.
        try:
            from himmy_app import home

            base = home.get().currency
        except Exception:  # noqa: BLE001
            base = "USD"
    quote = _code(args.get("quote") or args.get("to"))
    try:
        amount = float(args.get("amount") or 1.0)
    except (TypeError, ValueError):
        amount = 1.0
    try:
        data = await safe_get_json(_URL.format(base=base), allow_hosts=_ALLOW_HOSTS, timeout=15.0)
    except NetError as e:
        return {"ok": False, "message": f"Couldn't reach the exchange-rate service ({e})."}
    rates = (data or {}).get("rates") or {}
    if str((data or {}).get("result")) != "success" or not rates:
        return {"ok": False, "message": f"No rates available for {base} right now."}
    updated = str(data.get("time_last_update_utc") or "")
    if quote:
        rate = rates.get(quote)
        if rate is None:
            return {"ok": False, "message": f"I don't have a {base}->{quote} rate."}
        return {
            "ok": True, "base": base, "quote": quote, "rate": rate,
            "amount": amount, "converted": round(amount * float(rate), 4),
            "updated": updated,
            "note": "Mid-market reference rate — banks/cards will differ a little.",
        }
    # No quote → a compact board of the majors (plus NPR: this app grew up in Kathmandu).
    majors = ["USD", "EUR", "GBP", "INR", "NPR", "JPY", "CNY", "AUD", "CAD", "CHF"]
    board = {c: rates[c] for c in majors if c in rates and c != base}
    return {"ok": True, "base": base, "rates": board, "updated": updated,
            "note": "Mid-market reference rates — banks/cards will differ a little."}


class FxConnector:
    """Worldwide FX rates (keyless) as a Himmy agent tool."""

    def register_tools(self, registry: ToolRegistry) -> list[str]:
        safe_register_local_tool(
            registry, name="fx_rates", read_only=True, handler=fx_rates,
            description=(
                "Get WORLDWIDE currency exchange rates and convert amounts — any of ~160 "
                "currencies (USD, EUR, GBP, INR, NPR, JPY, …). Pass `base` (defaults to the "
                "user's home currency) and optionally `quote` plus an `amount` to convert "
                "(e.g. base=USD quote=NPR amount=100). Without `quote` it returns a board of "
                "major rates. Rates are keyless daily mid-market references. For OFFICIAL Nepal "
                "Rastra Bank counter rates specifically, prefer the `nrb_forex` tool."
            ),
            args_json_schema={"type": "object", "properties": {
                "base": {"type": "string"}, "quote": {"type": "string"},
                "amount": {"type": "number"}}},
        )
        return ["fx_rates"]


__all__ = ["FxConnector", "fx_rates"]
