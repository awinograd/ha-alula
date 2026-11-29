"""Verify the status subscriptions and refresh notifications for Alula panels."""

from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from pyalula.client import AlulaClient


class AlarmStatusTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = AlulaClient()
        self.client._panel_id = "panel"
        self.client._maybe_refresh_token = AsyncMock()
        self.client.on_arm_state_change = Mock()

    async def test_partition_panel_requests_primary_partition_instead_of_keypad(self):
        self.client._partition_panel_ids.add("panel")
        await self.connect_client()
        frames = [call.args[0] for call in self.socket.send_json.await_args_list]
        self.assertEqual(
            [frame["channel"] for frame in frames if "subscribe" in frame],
            ["device.status", "device.helix"],
        )
        self.assertEqual(frames[2]["send"]["cmdrsp"], "requestMfd")
        self.assertEqual(frames[2]["send"]["payload"], [
            {"name": "partitionStatus", "indexFirst": 0, "indexLast": 0},
        ])
        self.assertEqual(frames[3]["send"]["payload"], [{"name": "highestUsedIndexes"}])
        self.assertFalse(any(
            frame.get("send", {}).get("cmdrsp") == "virtualKeypadInput" for frame in frames
        ))

    async def test_legacy_panel_keeps_the_keypad_subscription(self):
        await self.connect_client()
        frames = [call.args[0] for call in self.socket.send_json.await_args_list]
        self.assertEqual(frames[2]["channel"], "device.keypad")
        self.assertEqual(frames[3]["send"]["cmdrsp"], "virtualKeypadInput")
        self.assertEqual(frames[3]["send"]["payload"], {"enable": True})

    async def test_partition_push_notifies_only_on_primary_partition_changes(self):
        await self.feed_status("sendMfdEnhanced", "disarm")
        await self.feed_status("sendMfd", "disarm")
        await self.feed_status("sendMfdEnhanced", "stay", index=1)
        await self.feed_status("sendMfdEnhanced", "stay", device_id="other")
        await self.feed_status("sendMfdEnhanced", "unknown")
        self.client.on_arm_state_change.assert_called_once()

        await self.feed_status("sendMfdEnhanced", "stay")
        self.assertEqual(self.client.on_arm_state_change.call_count, 2)
        await self.feed_status("sendMfd", "stay", alarm_type="fire")
        self.assertEqual(self.client.on_arm_state_change.call_count, 3)

    async def test_legacy_keypad_push_still_notifies_on_state_change(self):
        for armed in (False, False, True):
            await self.client._handle_ws_message({"event": {"data": {
                "cmdrsp": "virtualKeypadOutput", "payload": {"armed": armed},
            }}})
        self.client.on_arm_state_change.assert_called_once()

    async def connect_client(self):
        self.socket = SimpleNamespace(closed=False, send_json=AsyncMock())

        async def ready():
            self.client._ws_ready.set()

        self.client._ws_receive_loop = ready
        self.client._get_session = Mock(return_value=SimpleNamespace(
            ws_connect=AsyncMock(return_value=self.socket),
        ))
        with patch("pyalula.client.WS_RESPONSE_TIMEOUT", 0):
            await self.client.connect_ws()

    async def feed_status(self, command, level, *, index=0, device_id="panel", alarm_type=None):
        await self.client._handle_ws_message({"event": {
            "deviceId": device_id,
            "data": {"cmdrsp": command, "payload": [{"name": "partitionStatus", "items": [{
                "index": index, "value": {"armingLevelEnum": level, "alarmType": alarm_type},
            }]}]},
        }})
