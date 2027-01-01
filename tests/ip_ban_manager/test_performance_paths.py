"""Regression coverage for bounded, lightweight panel and sensor paths."""

import asyncio
import json
from time import perf_counter
from unittest.mock import AsyncMock

import pytest

from custom_components.ip_ban_manager import nginx_proxy_manager as npm
from custom_components.ip_ban_manager import panel, status
from custom_components.ip_ban_manager.activity import KEY_ACTIVITY_NPM_CACHE
from custom_components.ip_ban_manager.const import DOMAIN

from .test_setup import setup_ip_ban_manager


@pytest.mark.asyncio
async def test_helper_reload_cycles_and_setup_timing(hass):
    """Exercise runtime hook replacement and listener cleanup across reloads."""
    started = perf_counter()
    await setup_ip_ban_manager(hass)
    setup_ms = (perf_counter() - started) * 1000
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    durations = []
    key = "ip_ban_manager_companion_name_observer"
    for _ in range(3):
        previous = hass.data[key]
        started = perf_counter()
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        durations.append(round((perf_counter() - started) * 1000, 2))
        assert hass.data[key] is not previous
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert key not in hass.data
    assert "ip_ban_manager_npm_activity_task" not in hass.data
    print(json.dumps({"setup_ms": round(setup_ms, 2), "reload_ms": durations}))


@pytest.mark.asyncio
async def test_npm_activity_handles_cleared_cache_marker(hass, monkeypatch):
    """Clearing activity history must not break the next panel request."""
    await setup_ip_ban_manager(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    hass.data[KEY_ACTIVITY_NPM_CACHE] = None
    monkeypatch.setattr(npm, "_async_collect_npm_activity", AsyncMock(return_value=[]))
    assert await npm.async_npm_activity(hass, entry) == []


@pytest.mark.asyncio
async def test_slow_collector_is_single_flight_and_drained(hass, monkeypatch):
    """Slow NPM must not hold requests open or survive integration teardown."""
    await setup_ip_ban_manager(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    gate = asyncio.Event()
    started = asyncio.Event()

    async def slow(*args):
        started.set()
        await gate.wait()
        return []

    collector = AsyncMock(side_effect=slow)
    monkeypatch.setattr(npm, "_async_collect_npm_activity", collector)
    assert await npm.async_npm_activity(hass, entry) == []
    await started.wait()
    task = hass.data["ip_ban_manager_npm_activity_task"]
    for _ in range(30):
        assert await npm.async_npm_activity(hass, entry) == []
        assert hass.data["ip_ban_manager_npm_activity_task"] is task
    collector.assert_awaited_once()
    await npm.unload_npm_sync(hass)
    assert task.done()
    assert "ip_ban_manager_npm_activity_task" not in hass.data


@pytest.mark.asyncio
async def test_counts_do_not_build_detailed_status(hass, monkeypatch):
    """Count sensors must not perform file, GeoIP, or status formatting work."""
    await setup_ip_ban_manager(hass)

    def forbidden(*args, **kwargs):
        raise AssertionError("Detailed status used for count-only sensors")

    monkeypatch.setattr(status, "current_status", forbidden)
    monkeypatch.setattr(status, "geoip_location_for_ip", forbidden)
    result = await status.async_diagnostic_counts(hass)
    assert result == {
        "banned_ips": 0,
        "networks": 2,
        "blocked_networks": 0,
        "blocked_asns": 0,
        "failed_login_attempts": 0,
    }


@pytest.mark.asyncio
async def test_activity_poll_skips_static_enrichment(hass, monkeypatch):
    """A polling response must not re-read settings or optional remote data."""
    await setup_ip_ban_manager(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    for name in (
        "async_load_panel_translations",
        "async_normalize_language",
        "async_local_geoip_region",
        "async_detect_npm_addon",
        "async_current_status",
        "async_integration_version",
    ):
        monkeypatch.setattr(panel, name, AsyncMock(side_effect=AssertionError(name)))

    def forbidden(*args):
        raise AssertionError("Static disk read during activity polling")

    monkeypatch.setattr(panel, "_backup_status", forbidden)
    monkeypatch.setattr(panel, "geoip_status", forbidden)
    monkeypatch.setattr(panel, "npm_device_inventory", forbidden)
    monkeypatch.setattr(panel, "async_npm_activity", AsyncMock(return_value=[]))
    result = await panel.async_panel_payload(hass, entry, activity_only=True)
    assert set(result) == {
        "ok",
        "activity",
        "activity_history",
        "activity_history_error",
    }


@pytest.mark.asyncio
async def test_report_payload_cost(hass, monkeypatch):
    """Report timings without imposing hardware-dependent pass thresholds."""
    await setup_ip_ban_manager(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    monkeypatch.setattr(panel, "async_npm_activity", AsyncMock(return_value=[]))
    monkeypatch.setattr(panel, "async_local_geoip_region", AsyncMock(return_value=None))
    monkeypatch.setattr(panel, "async_detect_npm_addon", AsyncMock(return_value={}))
    samples = {}
    for name, operation in (
        ("full_panel", lambda: panel.async_panel_payload(hass, entry)),
        (
            "activity_poll",
            lambda: panel.async_panel_payload(hass, entry, activity_only=True),
        ),
        ("sensor_counts", lambda: status.async_diagnostic_counts(hass)),
    ):
        started = perf_counter()
        for _ in range(20):
            result = await operation()
        samples[name] = {
            "mean_ms": round((perf_counter() - started) * 1000 / 20, 3),
            "bytes": len(json.dumps(result, default=str).encode()),
        }
    print(json.dumps(samples, sort_keys=True))
