"""Run the packaged integration in a disposable HA Core with a simulated meter."""

import asyncio
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile
from unittest.mock import patch

from homeassistant import config_entries, loader
from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    area_registry,
    category_registry,
    device_registry,
    entity_registry,
    floor_registry,
    issue_registry,
    label_registry,
    restore_state,
    entity,
    frame,
    template,
    translation,
)
from homeassistant.helpers.storage import get_internal_store_manager
from homeassistant.setup import async_setup_component

DOMAIN = "thames_water_uk"


async def run(folder):
    with ZipFile(
        Path(__file__).resolve().parents[2] / "dist/thames-water-uk-0.1.5.zip"
    ) as z:
        z.extractall(folder)
    sys.path.insert(0, folder)
    hass = HomeAssistant(folder)
    hass.config.skip_pip = True
    hass.config_entries = config_entries.ConfigEntries(hass, {})
    for helper in (loader, entity, frame, template, translation):
        helper.async_setup(hass)
    await get_internal_store_manager(hass).async_initialize()
    for reg in (
        area_registry,
        category_registry,
        device_registry,
        entity_registry,
        floor_registry,
        issue_registry,
        label_registry,
        restore_state,
    ):
        await reg.async_load(hass)
    await hass.config_entries.async_initialize()
    from homeassistant.helpers import recorder

    recorder.async_initialize_recorder(hass)
    from custom_components.thames_water_uk.client import Client, PortalError

    fixtures = [{"Label": f"{i:02}:00", "Usage": 1} for i in range(24)]
    try:
        with patch.object(Client, "fetch", return_value=fixtures):
            assert await async_setup_component(hass, "recorder", {"recorder": {}})
            flow = hass.config_entries.flow
            first = await flow.async_init(DOMAIN, context={"source": "user"})
            assert first["type"] == "form", first.get("reason")
            print("Form", list(first["data_schema"].schema))
            user = {
                "username": "test@example.invalid",
                "password": "fixture",
                "meter_id": "0002",
                "account_number": "0003",
            }
            for failure, expected in [
                (PortalError("account_form_http_403"), "forbidden"),
                (None, "no_readings"),
            ]:
                with patch.object(
                    Client, "fetch", side_effect=failure, return_value=[]
                ):
                    refused = await flow.async_configure(first["flow_id"], user.copy())
                    assert refused["type"] == "form" and refused["errors"] == {
                        "base": expected
                    }
                    assert not hass.config_entries.async_entries(DOMAIN)
            print("Refused and missing-data setup prevented")
            result = await flow.async_configure(first["flow_id"], user.copy())
            assert result["type"] == "create_entry", result.get("errors")
            entry = result["result"]
            assert entry.data["interval"] == 12 and entry.minor_version == 2
            await hass.async_block_till_done()
            states = [
                s for s in hass.states.async_all() if "thames_water_uk" in s.entity_id
            ]
            print("Entry", entry.state, "entities", len(states))
            assert len(states) == 13
            assert (
                hass.states.get("sensor.thames_water_uk_yesterday_usage").state
                == "24.0"
            )
            from homeassistant.components.recorder import get_instance
            from homeassistant.const import EVENT_HOMEASSISTANT_STARTED

            hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
            await hass.async_block_till_done()
            await get_instance(hass).async_block_till_done()
            import sqlite3

            with sqlite3.connect(Path(folder) / "home-assistant_v2.db") as db:
                rows = db.execute(
                    "select state,sum from statistics s join statistics_meta m on m.id=s.metadata_id where m.statistic_id=? order by start_ts",
                    ("thames_water_uk:consumption",),
                ).fetchall()
                assert len(rows) >= 144 and rows[-1] == (1.0, len(rows)), len(rows)
                print("Stored hours", len(rows), "sum", rows[-1][1])
            db.close()
            change = await flow.async_init(
                DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id}
            )
            assert change["type"] == "form"
            updated = await flow.async_configure(
                change["flow_id"], {"username": "test@example.invalid", "price": 0.004}
            )
            assert updated["type"] == "abort", updated.get("errors")
            await hass.async_block_till_done()
            assert entry.data["price"] == 0.004 and entry.data["password"] == "fixture"
            from custom_components.thames_water_uk.client import RateLimited
            from homeassistant.helpers.update_coordinator import UpdateFailed
            from time import time

            co = entry.runtime_data
            assert co.update_interval.total_seconds() == 43200
            with patch.object(
                Client, "fetch", side_effect=RateLimited("60")
            ) as attempts:
                try:
                    await co._async_update_data()
                except UpdateFailed as err:
                    assert err.retry_after == 86400
                else:
                    raise AssertionError("429 was not handled")
                assert co.retry_until > time() + 86390
                try:
                    await co._async_update_data()
                except UpdateFailed as err:
                    assert err.retry_after > 86390
                attempts.assert_called_once()
            print("Verified 12h polling, 24h backoff and no extra requests")
            assert await hass.config_entries.async_unload(entry.entry_id)
            print("Reconfigured and unloaded")
    finally:
        await hass.async_stop(force=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        asyncio.run(run(temp))
