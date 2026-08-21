"""Home location + region-aware permissions — the "works in any country" layer.

All offline: home.json is written directly into the isolated test workspace (the conftest
fixture pins HIMMY_APP_DATA_DIR per test), so no geocoding call ever fires.
"""

from __future__ import annotations

import json

from himmy_app import home, permissions
from himmy_app.config import load_config


def _write_home(cfg, **over):
    base = {
        "city": "Berlin", "country": "Germany", "country_code": "DE",
        "lat": 52.52, "lon": 13.40, "timezone": "Europe/Berlin", "currency": "EUR",
    }
    base.update(over)
    (cfg.data_dir / "home.json").parent.mkdir(parents=True, exist_ok=True)
    (cfg.data_dir / "home.json").write_text(json.dumps(base))
    return base


def test_home_defaults_to_kathmandu():
    cfg = load_config()
    h = home.get(cfg)
    assert h.city == "Kathmandu" and h.country_code == "NP" and h.is_nepal
    assert not home.is_set(cfg)


def test_home_reads_saved_location():
    cfg = load_config()
    _write_home(cfg)
    h = home.get(cfg)
    assert (h.city, h.country_code, h.currency) == ("Berlin", "DE", "EUR")
    assert not h.is_nepal and home.is_set(cfg)


def test_corrupt_home_falls_back_to_default():
    cfg = load_config()
    (cfg.data_dir / "home.json").write_text("{not json")
    assert home.get(cfg).country_code == "NP"


def test_concierge_master_off_cascades_to_children():
    cfg = load_config()
    permissions.save({"concierge": "off"}, cfg)
    assert permissions.level_of("food", cfg) == "off"
    assert permissions.level_of("shopping", cfg) == "off"
    # The child's own saved choice survives for when the master returns.
    assert permissions.current(cfg)["food"] == "on"
    permissions.save({"concierge": "on"}, cfg)
    assert permissions.level_of("food", cfg) == "on"


def test_nepal_pack_region_locks_abroad_but_worldwide_tools_stay():
    cfg = load_config()
    _write_home(cfg)  # Berlin
    # Nepal-only errand services are force-off …
    for key in ("food", "shopping", "flights", "buses"):
        assert permissions.level_of(key, cfg) == "off", key
    # … while worldwide + informational tools stay on.
    for key in ("world_flights", "markets", "fx", "nepse", "forex", "web"):
        assert permissions.level_of(key, cfg) == "on", key
    allowed = permissions.allowed_tools(cfg)
    assert "foodmandu_search" not in allowed and "daraz_search" not in allowed
    assert {"flight_search", "stock_quote", "fx_rates", "nepse_price"} <= allowed


def test_region_note_mentions_unavailable_services():
    cfg = load_config()
    _write_home(cfg)
    note = permissions.disabled_note(cfg)
    assert "only operate in Nepal" in note and "Foodmandu" in note


def test_catalog_flags_region_locked_surfaces():
    cfg = load_config()
    _write_home(cfg)
    cat = {s["key"]: s for s in permissions.catalog(cfg)["surfaces"]}
    assert cat["food"]["region_locked"] and cat["food"]["effective"] == "off"
    assert not cat["world_flights"]["region_locked"]
    assert cat["food"]["parent"] == "concierge"


def test_news_categories_follow_home():
    from himmy_app import news

    cfg = load_config()
    assert news.effective_categories() == news.CATEGORIES  # Nepal default
    _write_home(cfg)
    cats = news.effective_categories()
    assert "Local" in cats and "Nepal" not in cats and cats[0] == "For You"


def test_festivals_feed_url_follows_home():
    from himmy_app import festivals

    cfg = load_config()
    assert "en.np%23holiday" in festivals._feed_url()
    _write_home(cfg)
    assert "en.german%23holiday" in festivals._feed_url()
    _write_home(cfg, country_code="GB")
    assert "en.uk%23holiday" in festivals._feed_url()
    # Snapshot cache is keyed per country, so moving home can't serve stale foreign holidays.
    assert festivals._snapshot_path().name == "holidays_gb.json"
