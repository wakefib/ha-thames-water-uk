"""Thames Water UK, independent of the legacy Thames Water entry."""

import logging
from datetime import UTC, datetime, timedelta

from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import async_add_external_statistics
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import Client, LoginError, PortalError, RateLimited
from .const import DEFAULT_INTERVAL, DOMAIN, PLATFORMS, STAT
from .usage import UK, parse_day, plan, series, summary

_LOGGER = logging.getLogger(__name__)


class WaterCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry):
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            config_entry=entry,
            update_interval=timedelta(hours=entry.data["interval"]),
        )
        self.client = Client(entry.data)
        self.store = Store(hass, 1, DOMAIN + "." + entry.entry_id)
        self.readings = {}
        self.cursor = 0
        self.replay = True
        self.retry_until = 0
        self.strikes = 0
        self.last_requests = 0
        self.problem = None

    async def _async_setup(self):
        saved = await self.store.async_load() or {}
        self.readings = {int(k): v for k, v in saved.get("hours", {}).items()}
        self.cursor = saved.get("cursor", 0)
        self.retry_until = saved.get("retry_until", 0)
        self.strikes = saved.get("strikes", 0)

    async def _save(self, readings, cursor):
        await self.store.async_save(
            {
                "hours": {str(k): v for k, v in readings.items()},
                "cursor": cursor,
                "retry_until": self.retry_until,
                "strikes": self.strikes,
            }
        )

    async def _async_update_data(self):
        now = datetime.now(UTC)
        cfg = self.config_entry.data
        self.last_requests = 0
        if self.retry_until > now.timestamp():
            self.problem = "rate_limited"
            raise UpdateFailed(
                self.problem, retry_after=self.retry_until - now.timestamp()
            )
        days, cursor = plan(
            now.astimezone(UK).date(), cfg["history"], self.cursor, self.readings
        )
        incoming = {}
        failed_days = 0
        renewed = False
        try:
            for day in days:
                try:
                    self.last_requests += 1
                    rows = await self.hass.async_add_executor_job(
                        self.client.fetch, day
                    )
                except PortalError as err:
                    if str(err) == "meter_error":
                        failed_days += 1
                        continue
                    if str(err) != "session_expired" or renewed:
                        raise
                    renewed = True
                    self.last_requests += 1
                    rows = await self.hass.async_add_executor_job(
                        self.client.fetch, day
                    )
                incoming.update(parse_day(day, rows, now))
            if failed_days and not incoming:
                raise PortalError("meter_error")
        except RateLimited as err:
            self.strikes = min(self.strikes + 1, 7)
            delay = max(err.seconds, min(72, cfg["interval"] * 2**self.strikes) * 3600)
            self.retry_until = datetime.now(UTC).timestamp() + delay
            self.problem = "rate_limited"
            await self._save(self.readings, self.cursor)
            raise UpdateFailed(self.problem, retry_after=delay) from None
        except LoginError:
            self.problem = "invalid_auth"
            raise ConfigEntryAuthFailed("Thames Water rejected the login") from None
        except PortalError as err:
            self.problem = str(err)
            raise UpdateFailed(self.problem) from None
        except (ValueError, TypeError, OverflowError):
            self.problem = "meter_format"
            raise UpdateFailed(self.problem) from None

        changed = [k for k, value in incoming.items() if self.readings.get(k) != value]
        combined = self.readings | incoming
        if combined and (changed or self.replay):
            start = min(combined) if self.replay else min(changed)
            metadata = {
                "statistic_id": STAT,
                "source": DOMAIN,
                "name": "Thames Water UK usage",
                "unit_class": "volume",
                "unit_of_measurement": "L",
                "mean_type": StatisticMeanType.NONE,
                "has_sum": True,
            }
            async_add_external_statistics(
                self.hass, metadata, list(series(combined, start))
            )
        self.retry_until = 0
        self.strikes = 0
        await self._save(combined, cursor)
        self.readings, self.cursor, self.replay = combined, cursor, False
        self.problem = "partial_meter_response" if failed_days else None
        result = summary(combined, now, cfg["price"])
        result["checked"] = now
        return result


async def async_migrate_entry(hass, entry):
    """Move the old six-hour default once, retaining other custom frequencies."""
    if entry.version != 1:
        return False
    if entry.minor_version < 2:
        data = dict(entry.data)
        if data.get("interval", 6) == 6:
            data["interval"] = DEFAULT_INTERVAL
        hass.config_entries.async_update_entry(entry, data=data, minor_version=2)
    return True


async def async_setup_entry(hass, entry):
    coordinator = WaterCoordinator(hass, entry)
    try:
        await coordinator.async_config_entry_first_refresh()
    except BaseException:
        await hass.async_add_executor_job(coordinator.client.close)
        raise
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    await hass.async_add_executor_job(entry.runtime_data.client.close)
    return True


async def async_remove_entry(hass, entry):
    await Store(hass, 1, DOMAIN + "." + entry.entry_id).async_remove()
