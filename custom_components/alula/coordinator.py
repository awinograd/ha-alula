"""DataUpdateCoordinator for the Alula integration."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import replace
from datetime import timedelta

from aiohttp import ClientError
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DEFAULT_SCAN_INTERVAL, DOMAIN

try:
    from pyalula import AlulaClient, AlarmPanel
    from pyalula.client import AlulaAuthError, AlulaApiError
except ImportError:
    pass

_LOGGER = logging.getLogger(__name__)


class AlulaCoordinator(DataUpdateCoordinator["AlarmPanel"]):
    """Polls the Alula REST API and refreshes zone state via WebSocket."""

    def __init__(
        self,
        hass: HomeAssistant,
        client: "AlulaClient",
        panel_id: str | None = None,
        scan_interval: int = DEFAULT_SCAN_INTERVAL,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=scan_interval),
        )
        self._client = client
        self._panel_id = panel_id
        self._alarm_refresh_task: asyncio.Task[None] | None = None
        self._alarm_state_revision = 0
        self._client.on_arm_state_change = self.async_schedule_alarm_refresh

    @callback
    def async_schedule_alarm_refresh(self, *, after_command: bool = False) -> None:
        """Schedule a REST alarm-state read without waiting for zone replies."""
        if self.data is None:
            return
        if self._alarm_refresh_task and not self._alarm_refresh_task.done():
            if not after_command:
                return
            self._alarm_refresh_task.cancel()
        self._alarm_refresh_task = self.hass.async_create_task(
            self._async_refresh_alarm_state(after_command), name="alula alarm state refresh",
        )

    async def _async_refresh_alarm_state(self, after_command: bool) -> None:
        if after_command:
            await asyncio.sleep(1)
        try:
            panel = await self._client.get_panel_status(panel_id=self._panel_id)
        except (AlulaAuthError, AlulaApiError, ClientError, TimeoutError) as err:
            _LOGGER.debug("Unable to refresh Alula alarm state: %s", err)
            return

        if panel.arm_state != self.data.arm_state:
            self._alarm_state_revision += 1
            self.async_set_updated_data(replace(self.data, arm_state=panel.arm_state))

    async def async_shutdown(self) -> None:
        """Cancel the alarm-state read when Home Assistant unloads the entry."""
        self._client.on_arm_state_change = None
        if self._alarm_refresh_task:
            self._alarm_refresh_task.cancel()
            await asyncio.gather(self._alarm_refresh_task, return_exceptions=True)
        await super().async_shutdown()

    async def _async_update_data(self) -> "AlarmPanel":
        """Fetch fresh panel + zone data."""
        alarm_state_revision = self._alarm_state_revision
        try:
            # Poll arm state via REST (also caches panel ID needed for WS)
            panel = await self._client.get_panel_status(panel_id=self._panel_id)

            # Ensure WebSocket is up (zone state + arm/disarm commands)
            if not self._client.ws_connected:
                await self._client.connect_ws()

            # Refresh zone state via WebSocket
            zones = await self._client.fetch_zone_statuses(device_id=panel.id)
            panel.zones = zones
            if alarm_state_revision != self._alarm_state_revision:
                panel.arm_state = self.data.arm_state

            return panel

        except AlulaAuthError as err:
            raise UpdateFailed(f"Alula authentication failed: {err}") from err
        except AlulaApiError as err:
            raise UpdateFailed(f"Alula API error: {err}") from err
        except Exception as err:
            raise UpdateFailed(f"Unexpected error: {err}") from err
