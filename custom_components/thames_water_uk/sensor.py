from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory

from .entity import WaterEntity


class Reading(WaterEntity, SensorEntity):
    def __init__(self, entry, key, name, unit):
        kind = {
            "L": SensorDeviceClass.WATER,
            "GBP": SensorDeviceClass.MONETARY,
            None: SensorDeviceClass.TIMESTAMP,
        }[unit]
        super().__init__(entry, key, name, kind)
        self._attr_native_unit_of_measurement = unit
        if not unit:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self):
        return self.coordinator.data[self.key]


async def async_setup_entry(hass, entry, async_add_entities):
    sensors = [
        Reading(entry, "latest", "Latest meter hour", None),
        Reading(entry, "checked", "Last successful check", None),
        Reading(entry, "hour", "Latest hourly usage", "L"),
        Reading(entry, "overnight", "Overnight usage", "L"),
    ]
    for key, label in (
        ("day", "Yesterday"),
        ("week", "Last 7 days"),
        ("month", "Last 30 days"),
    ):
        sensors.append(Reading(entry, key, label + " usage", "L"))
        sensors.append(Reading(entry, key + "_cost", label + " estimated cost", "GBP"))
    async_add_entities(sensors)
