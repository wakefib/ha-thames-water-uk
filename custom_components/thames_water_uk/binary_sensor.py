from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory

from .entity import WaterEntity


class Status(WaterEntity, BinarySensorEntity):
    @property
    def available(self):
        return self.key == "connected" or super().available

    @property
    def is_on(self):
        if self.key == "connected":
            return self.coordinator.last_update_success
        return self.coordinator.data[self.key]

    @property
    def extra_state_attributes(self):
        if self.key == "connected":
            return {
                "problem": self.coordinator.problem,
                "poll_interval_hours": self.coordinator.config_entry.data["interval"],
                "last_fetch_attempts": self.coordinator.last_requests,
                "rate_limit_until": self.coordinator.retry_until or None,
            }
        return super().extra_state_attributes


async def async_setup_entry(hass, entry, async_add_entities):
    link = Status(
        entry, "connected", "Portal connection", BinarySensorDeviceClass.CONNECTIVITY
    )
    link._attr_entity_category = EntityCategory.DIAGNOSTIC
    async_add_entities(
        [
            link,
            Status(
                entry, "missing", "Meter data stale", BinarySensorDeviceClass.PROBLEM
            ),
            Status(
                entry,
                "possible_leak",
                "Possible overnight leak",
                BinarySensorDeviceClass.PROBLEM,
            ),
        ]
    )
