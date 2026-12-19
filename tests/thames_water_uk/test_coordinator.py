"""Simulate HA boundaries without contacting the portal or a running instance."""

import importlib
from pathlib import Path
import sys
from types import SimpleNamespace, ModuleType
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "custom_components"))


class RetryError(RuntimeError):
    def __init__(self, message, retry_after=None):
        super().__init__(message)
        self.retry_after = retry_after


class Base:
    def __init__(self, hass, logger, **kwargs):
        self.hass = hass
        self.config_entry = kwargs["config_entry"]


class Tests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.write = Mock()
        self.store = SimpleNamespace(
            async_save=AsyncMock(), async_load=AsyncMock(return_value={})
        )
        stubs = {}

        def stub(path, **attrs):
            name = "homeassistant"
            stubs.setdefault(name, ModuleType(name))
            for part in path.split("."):
                name += "." + part
                stubs.setdefault(name, ModuleType(name))
            vars(stubs[name]).update(attrs)

        stub(
            "helpers.update_coordinator",
            DataUpdateCoordinator=Base,
            UpdateFailed=RetryError,
        )
        stub("helpers.storage", Store=Mock(return_value=self.store))
        stub("components.recorder.models", StatisticMeanType=SimpleNamespace(NONE=0))
        stub("components.recorder.statistics", async_add_external_statistics=self.write)
        stub("exceptions", ConfigEntryAuthFailed=PermissionError)
        self.enterContext(patch.dict(sys.modules, stubs))
        self.module = importlib.import_module("thames_water_uk")

        async def execute(fn, *args):
            return fn(*args)

        hass = SimpleNamespace(async_add_executor_job=execute)
        entry = SimpleNamespace(
            entry_id="demo", data={"interval": 6, "history": 31, "price": 0.003}
        )
        self.co = self.module.WaterCoordinator(hass, entry)
        self.addCleanup(self.co.client.close)

    async def test_history_and_corrections(self):
        await self.co._async_setup()
        rows = [{"Label": "00:00", "Usage": 2}]
        self.co.client.fetch = Mock(return_value=rows)
        await self.co._async_update_data()
        self.assertEqual(
            self.write.call_args.args[1]["statistic_id"], "thames_water_uk:consumption"
        )
        self.assertEqual(len(self.co.readings), len(self.write.call_args.args[2]))
        self.co.cursor = 0
        await self.co._async_update_data()
        self.write.assert_called_once()
        self.co.cursor = 0
        rows[0]["Usage"] = 3
        await self.co._async_update_data()
        self.assertEqual(
            self.write.call_args.args[2][-1]["sum"], 3 * len(self.co.readings)
        )
        self.assertNotIn("password", str(self.store.async_save.call_args))

    async def test_auth_errors(self):
        self.co.client.fetch = Mock(side_effect=self.module.LoginError("invalid_auth"))
        with self.assertRaises(PermissionError):
            await self.co._async_update_data()
        self.co.client.fetch = Mock(
            side_effect=self.module.PortalError("session_expired")
        )
        with self.assertRaises(RuntimeError):
            await self.co._async_update_data()
        self.assertEqual(2, self.co.client.fetch.call_count)
        self.write.assert_not_called()
        self.store.async_save.assert_not_called()

    async def test_skip_one_delayed_date(self):
        self.co.client.fetch = Mock(
            side_effect=[self.module.PortalError("meter_error")]
            + [[{"Label": "01:00", "Usage": 2}]] * 6
        )
        data = await self.co._async_update_data()
        self.assertEqual(data["hour"], 2)
        self.assertEqual(self.co.problem, "partial_meter_response")
        self.write.assert_called_once()

    async def test_one_renewal_per_poll(self):
        expired = self.module.PortalError("session_expired")
        self.co.client.fetch = Mock(side_effect=[expired, [], expired])
        with self.assertRaises(RuntimeError):
            await self.co._async_update_data()
        self.assertEqual(self.co.client.fetch.call_count, 3)

    async def test_backoff(self):
        self.co.config_entry.data["interval"] = 12
        limited = self.module.RateLimited
        self.co.client.fetch = Mock(side_effect=limited("120"))
        for expected in (24, 48, 72, 72):
            self.co.retry_until = 0
            with self.assertRaises(RetryError) as caught:
                await self.co._async_update_data()
            self.assertEqual(caught.exception.retry_after, expected * 3600)
            saved = self.store.async_save.call_args.args[0]
            self.store.async_load.return_value = saved
            self.co.retry_until = 0
            await self.co._async_setup()
            self.co.client.fetch.reset_mock()
            with self.assertRaises(RetryError):
                await self.co._async_update_data()
            self.co.client.fetch.assert_not_called()
        self.co.retry_until = 0
        self.co.client.fetch = Mock(return_value=[])
        await self.co._async_update_data()
        self.assertEqual(self.co.strikes, 0)
        self.co.client.fetch = Mock(side_effect=limited("345600"))
        with self.assertRaises(RetryError) as caught:
            await self.co._async_update_data()
        self.assertEqual(caught.exception.retry_after, 345600)
        self.assertGreater(limited("Tue, 01 Jan 2097 10:00:00 GMT").seconds, 86400)
        self.assertEqual(limited("unknown").seconds, 0)

    async def test_migration(self):
        for interval in [6, 8, 24]:
            entry = SimpleNamespace(
                version=1, minor_version=1, data={"interval": interval, "price": 0.004}
            )
            update = Mock()
            hass = SimpleNamespace(
                config_entries=SimpleNamespace(async_update_entry=update)
            )
            self.assertTrue(await self.module.async_migrate_entry(hass, entry))
            update.assert_called_once_with(
                entry,
                data={"interval": 12 if interval == 6 else interval, "price": 0.004},
                minor_version=2,
            )
