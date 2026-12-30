from homeassistant import config_entries


class BridgeConfigFlow(config_entries.ConfigFlow, domain="bridge_admin"):
    VERSION = 1

    async def async_step_mqtt(self, discovery_info):
        return await self.async_step_user()

    async def async_step_user(self, user_input=None):
        await self.async_set_unique_id("bridge_admin")
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title="Bridge", data={})
