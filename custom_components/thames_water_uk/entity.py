from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN


class WaterEntity(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, entry, key, name, device_class):
        super().__init__(entry.runtime_data)
        self.key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_name = name
        self._attr_device_class = device_class
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": "Thames Water UK",
            "manufacturer": "Thames Water",
        }

    @property
    def extra_state_attributes(self):
        if self.key in ("overnight", "possible_leak"):
            return {
                "night": self.coordinator.data["night_date"],
                "window": "01:00–05:00 Europe/London",
            }
        if self.key == "hour":
            return {"hour_start": self.coordinator.data["latest"]}
        return None
