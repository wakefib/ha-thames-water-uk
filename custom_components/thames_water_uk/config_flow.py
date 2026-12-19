from datetime import datetime, timedelta
from math import isfinite

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .client import Client, LoginError, PortalError
from .const import DEFAULT_INTERVAL, DOMAIN
from .usage import UK, parse_day


def validate(settings):
    client = Client(settings)
    try:
        now = datetime.now(UK)
        for age in (3, 4, 5, 6, 7, 2, 1):
            day = now.date() - timedelta(days=age)
            try:
                rows = client.fetch(day)
            except PortalError as err:
                if str(err) == "meter_error" and age != 1:
                    continue
                raise
            if parse_day(day, rows, now):
                return
        raise PortalError("no_readings")
    finally:
        client.close()


class ThamesFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1
    MINOR_VERSION = 2

    async def async_step_user(self, user_input=None):
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        return await self._form("user", user_input)

    async def async_step_reconfigure(self, user_input=None):
        return await self._form("reconfigure", user_input)

    async def async_step_reauth(self, entry_data):
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        return await self._form("reauth_confirm", user_input)

    async def _form(self, step, user_input):
        entry = None
        if step == "reconfigure":
            entry = self._get_reconfigure_entry()
        elif step == "reauth_confirm":
            entry = self._get_reauth_entry()
        defaults = dict(entry.data) if entry else {}
        errors = {}
        if user_input is not None:
            values = defaults | user_input
            for key in ("username", "account_number", "meter_id"):
                values[key] = values[key].strip()
            if not values.get("password") and entry:
                values["password"] = entry.data["password"]
            try:
                if not all(
                    values.get(k)
                    for k in ("username", "password", "account_number", "meter_id")
                ):
                    raise PortalError("required")
                if not isfinite(values["price"]):
                    raise PortalError("invalid_price")
                # A schedule or rate change needs no extra login.
                if step != "reconfigure" or any(
                    values[k] != entry.data[k] for k in ("username", "password")
                ):
                    await self.hass.async_add_executor_job(validate, values)
            except (ValueError, TypeError, OverflowError):
                errors["base"] = "meter_format"
            except (LoginError, PortalError) as err:
                code = str(err)
                if code.endswith("_http_403"):
                    code = "forbidden"
                errors["base"] = (
                    code
                    if code
                    in {
                        "invalid_auth",
                        "no_readings",
                        "required",
                        "forbidden",
                        "meter_error",
                        "invalid_price",
                        "rate_limited",
                        "account_form_changed",
                        "sign_in_refused",
                        "session_expired",
                    }
                    else "cannot_connect"
                )
            else:
                if entry:
                    return self.async_update_reload_and_abort(
                        entry, data_updates=values
                    )
                await self.async_set_unique_id(DOMAIN)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="Thames Water UK", data=values)
            defaults.update(user_input)

        password = vol.Optional if entry else vol.Required
        fields = {
            vol.Required("username", default=defaults.get("username", "")): str,
            password("password"): TextSelector(
                TextSelectorConfig(type=TextSelectorType.PASSWORD)
            ),
            vol.Required("price", default=defaults.get("price", 0.0)): vol.All(
                vol.Coerce(float), vol.Range(min=0, max=1)
            ),
            vol.Required(
                "interval", default=defaults.get("interval", DEFAULT_INTERVAL)
            ): vol.All(vol.Coerce(int), vol.Range(min=2, max=24)),
            vol.Required("history", default=defaults.get("history", 31)): vol.All(
                vol.Coerce(int), vol.Range(min=7, max=365)
            ),
        }
        if not entry:
            for key in ("account_number", "meter_id"):
                fields[vol.Required(key, default=defaults.get(key, ""))] = str
        return self.async_show_form(
            step_id=step, data_schema=vol.Schema(fields), errors=errors
        )
