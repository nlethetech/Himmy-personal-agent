"""Worldwide stock / index / ETF / crypto quotes — keyless, via Yahoo Finance's open endpoints.

Two public JSON endpoints, no key or login:

- ``query1.finance.yahoo.com/v1/finance/search?q=…``   name → ticker resolution
- ``query1.finance.yahoo.com/v8/finance/chart/{sym}``  live-ish quote + day range + 52w range

This is the GLOBAL companion to the Nepal-only ``nepse_price`` tool (NEPSE symbols aren't on
Yahoo). Read-only market data — never trading. Quotes can be delayed by the exchange's usual
15-20 minutes; the tool says so rather than pretending to be a terminal.
"""

from __future__ import annotations

from typing import Any

from himmy.services.tools.registry import ToolRegistry

from himmy_app.connectors._net import NetError, safe_get_json
from himmy_app.connectors._register import safe_register_local_tool

_SEARCH_URL = "https://query1.finance.yahoo.com/v1/finance/search"
_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
_ALLOW_HOSTS = ("query1.finance.yahoo.com", "query2.finance.yahoo.com")
# NOTE: Yahoo 429s full browser UA strings on these endpoints but accepts a minimal one —
# keep this deliberately bare (verified 2026-08-21: Chrome-UA → 429, "Mozilla/5.0" → 200).
_HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json, text/plain, */*",
}

#: A few names people say that aren't literal tickers.
_ALIASES = {
    "s&p": "^GSPC", "s&p 500": "^GSPC", "sp500": "^GSPC", "spx": "^GSPC",
    "nasdaq": "^IXIC", "dow": "^DJI", "dow jones": "^DJI", "ftse": "^FTSE",
    "nikkei": "^N225", "sensex": "^BSESN", "nifty": "^NSEI", "dax": "^GDAXI",
    "bitcoin": "BTC-USD", "btc": "BTC-USD", "ethereum": "ETH-USD", "eth": "ETH-USD",
    "gold": "GC=F", "silver": "SI=F", "oil": "CL=F", "brent": "BZ=F",
}


import re as _re

_TICKERISH = _re.compile(r"^[A-Z0-9^=.\-]{1,10}$")  # as-TYPED uppercase → treat as a ticker


async def _search_symbol(q: str) -> tuple[str, str] | None:
    """Yahoo name search → (symbol, name), or None."""
    try:
        data = await safe_get_json(
            _SEARCH_URL, params={"q": q, "quotesCount": 5, "newsCount": 0},
            headers=_HEADERS, allow_hosts=_ALLOW_HOSTS, timeout=15.0,
        )
        for hit in (data or {}).get("quotes") or []:
            sym = str(hit.get("symbol") or "")
            if sym:
                return sym, str(hit.get("shortname") or hit.get("longname") or q)
    except NetError:
        pass
    return None


async def _resolve(query: str) -> tuple[str, str]:
    """(symbol, name): alias table → typed-uppercase ticker → Yahoo name search → as-typed.

    "Apple" is a company NAME, not the ticker APPLE — so anything not typed as an
    uppercase ticker goes through search first."""
    q = query.strip()
    low = q.lower()
    if low in _ALIASES:
        return _ALIASES[low], q
    if _TICKERISH.match(q):
        return q, q
    found = await _search_symbol(q)
    if found:
        return found
    return q.upper(), q


async def _chart_meta(sym: str) -> dict[str, Any] | None:
    """The chart meta block for a symbol, or None when the symbol is unknown/unreachable."""
    try:
        data = await safe_get_json(
            _CHART_URL.format(sym=sym), params={"range": "5d", "interval": "1d"},
            headers=_HEADERS, allow_hosts=_ALLOW_HOSTS, timeout=15.0,
        )
        return data["chart"]["result"][0]["meta"]
    except (NetError, KeyError, IndexError, TypeError):
        return None


async def stock_quote(args: dict[str, Any]) -> dict[str, Any]:
    query = str(args.get("symbol") or args.get("query") or "").strip()
    if not query:
        return {"ok": False, "message": "Which stock, index, or crypto should I look up?"}
    sym, name = await _resolve(query)
    meta = await _chart_meta(sym)
    if meta is None and _TICKERISH.match(query.strip()):
        # A typed "ticker" that isn't one (e.g. GOOGLE) — one search retry fixes it.
        found = await _search_symbol(query)
        if found and found[0] != sym:
            sym, name = found
            meta = await _chart_meta(sym)
    if meta is None:
        return {"ok": False,
                "message": f"No quote found for '{query}'. Try the exact ticker or full company "
                           "name. For NEPSE-listed shares use the nepse_price tool."}
    price = meta.get("regularMarketPrice")
    prev = meta.get("chartPreviousClose") or meta.get("previousClose")
    change = change_pct = None
    if isinstance(price, (int, float)) and isinstance(prev, (int, float)) and prev:
        change = round(price - prev, 4)
        change_pct = round((price - prev) / prev * 100, 2)
    return {
        "ok": True,
        "symbol": str(meta.get("symbol") or sym),
        "name": str(meta.get("shortName") or meta.get("longName") or name),
        "exchange": str(meta.get("fullExchangeName") or meta.get("exchangeName") or ""),
        "currency": str(meta.get("currency") or ""),
        "price": price, "previous_close": prev,
        "change": change, "change_pct": change_pct,
        "day_high": meta.get("regularMarketDayHigh"), "day_low": meta.get("regularMarketDayLow"),
        "week52_high": meta.get("fiftyTwoWeekHigh"), "week52_low": meta.get("fiftyTwoWeekLow"),
        "market_state": str(meta.get("marketState") or ""),
        "note": "Exchange-delayed reference quote (typically 15-20 min) — not a trading feed.",
    }


class StocksConnector:
    """Worldwide stock/index/crypto quotes (keyless) as a Himmy agent tool."""

    def register_tools(self, registry: ToolRegistry) -> list[str]:
        safe_register_local_tool(
            registry, name="stock_quote", read_only=True, handler=stock_quote,
            description=(
                "Get a WORLDWIDE market quote — stocks (AAPL, 'Tesla'), indices ('S&P 500', "
                "Nifty, FTSE), ETFs, crypto ('bitcoin'), and commodities ('gold'). Pass `symbol` "
                "as a ticker OR a plain company/index name — it resolves names for you. Returns "
                "price, currency, day change and %, day and 52-week ranges, and market state. "
                "Quotes are exchange-delayed references, not a trading feed. NEPSE-listed Nepali "
                "shares are NOT here — use `nepse_price` for those."
            ),
            args_json_schema={"type": "object", "properties": {
                "symbol": {"type": "string"}}, "required": ["symbol"]},
        )
        return ["stock_quote"]


__all__ = ["StocksConnector", "stock_quote"]
