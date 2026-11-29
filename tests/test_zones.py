"""Tests for zone discovery on partitioned and legacy panels."""

from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from pyalula.client import AlulaClient
from pyalula.models import ZoneType


class ZoneDiscoveryTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = AlulaClient()
        self.client._panel_id = "panel"
        self.client._ensure_ws = AsyncMock()
        self.client._ws_send = AsyncMock()

    async def test_zone_queries_use_the_panel_family_and_reported_range(self):
        self.client._partition_panel_ids.add("panel")
        await self.feed("highestUsedIndexes", value={"zoneIndex": 4})
        for partition_panel, configuration in (
            (True, "partitionZoneConfiguration"), (False, "zoneConfiguration"),
        ):
            with self.subTest(partition_panel=partition_panel):
                if not partition_panel:
                    self.client._partition_panel_ids.clear()
                self.client._ws_send.reset_mock()
                with patch("pyalula.client.WS_RESPONSE_TIMEOUT", 0):
                    await self.client.fetch_zone_statuses()
                payloads = [c.args[0]["send"]["payload"] for c in self.client._ws_send.await_args_list]
                self.assertEqual(payloads, [
                    [{"name": configuration, "indexFirst": 0, "indexLast": 2},
                     {"name": "zoneStatus", "indexFirst": 0, "indexLast": 2}],
                    [{"name": configuration, "indexFirst": 3, "indexLast": 4},
                     {"name": "zoneStatus", "indexFirst": 3, "indexLast": 4}],
                ])

    async def test_partition_zones_combine_status_and_config_in_either_order(self):
        self.client._partition_panel_ids.add("panel")
        await self.feed("zoneStatus", items=[
            {"index": 0, "value": {"open": True, "bypassed": True}},
            {"index": 1, "value": {"open": False}},
        ])
        self.assertEqual(self.client._zones, {})
        await self.feed("partitionZoneConfiguration", command="sendMfd", items=[
            {"index": 0, "value": {"id": 123, "zoneName": "Entry", "deviceType": "DWS"}},
            {"index": 1, "value": {"id": 0}},
            {"index": 2, "value": {"id": 456, "name": "Hall", "uiType": "motion"}},
        ])
        zone = self.client._zones["0"]
        self.assertEqual((zone.name, zone.zone_type), ("Entry", ZoneType.DOOR))
        self.assertTrue(zone.is_open and zone.is_bypassed)
        self.assertNotIn("1", self.client._zones)
        self.assertNotIn("2", self.client._zones)

        await self.feed("zoneStatus", device_id="other", items=[{"index": 2, "value": {"open": True}}])
        self.assertNotIn("2", self.client._zones)
        await self.feed("zoneStatus", items=[{"index": 2, "value": {"open": False}}])
        zone = self.client._zones["2"]
        self.assertEqual((zone.name, zone.zone_type, zone.is_open), ("Hall", ZoneType.MOTION, False))

        await self.feed("partitionZoneConfiguration", items=[{"index": 0, "value": {"id": 0}}])
        self.assertNotIn("0", self.client._zones)

    async def feed(self, name, *, command="sendMfdEnhanced", device_id="panel", **body):
        await self.client._handle_ws_message({"event": {
            "deviceId": device_id,
            "data": {"cmdrsp": command, "payload": [{"name": name, **body}]},
        }})
