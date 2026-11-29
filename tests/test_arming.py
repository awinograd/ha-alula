"""Unit tests for legacy and partition arming commands."""

from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

from pyalula.client import AlulaApiError, AlulaClient


class ArmingTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = AlulaClient()
        self.client._user_id = "account-id"
        self.client._maybe_refresh_token = AsyncMock()
        self.socket = SimpleNamespace(closed=False, send_json=AsyncMock())
        self.client._ws = self.socket
        self.client._get = AsyncMock(return_value={
            "data": [
                {"id": "partition-panel", "attributes": {"programId": "36"}},
                {"id": "legacy-panel", "attributes": {"programId": 29}},
            ],
        })
        await self.client.get_panel_status("partition-panel")
        self.client._get.reset_mock()
        self.client._get.return_value = {"data": [{"attributes": {"panelUserIndex": 7}}]}

    def check_partition_frame(self, level, *, partition=0, silent=False, delay=False, **auth):
        frame = self.socket.send_json.await_args.args[0]
        self.assertEqual(frame["channel"], "device.helix")
        send = frame["send"]
        self.assertEqual(send["deviceId"], "partition-panel")
        self.assertEqual(send["cmdrsp"], "partitionArmingLevelChange")
        self.assertEqual(UUID(frame["id"]).version, 4)
        self.assertEqual(UUID(send["requestId"]).version, 4)
        self.assertNotEqual(frame["id"], send["requestId"])
        self.assertEqual(send["payload"], {
            "armingLevel": level,
            "partitions": [index == partition for index in range(8)],
            "armSilent": silent,
            "noEntryDelay": delay,
            "forceArm": False,
            **auth,
        })

    async def test_partition_quick_arm_modes_use_linked_user(self):
        for mode, level in (("stay", "stay"), ("home", "stay"), ("away", "away"), ("night", "night")):
            with self.subTest(mode=mode):
                await self.client.arm(mode)
                self.check_partition_frame(level, authType="user", userNumber=7)
                lookup = urlsplit(self.client._get.await_args.args[0])
                self.assertEqual(lookup.path, "/rest/v1/devices/users")
                self.assertEqual(parse_qs(lookup.query), {
                    "filter[deviceId]": ["partition-panel"],
                    "filter[userId]": ["account-id"],
                })

    async def test_partition_arm_with_pin_and_options(self):
        await self.client.arm("night", silent=True, no_entry_delay=True, partition_index=7, pin="0123")
        self.check_partition_frame(
            "night", partition=7, silent=True, delay=True, authType="pin", pin=list("0123"),
        )
        self.client._get.assert_not_awaited()

    async def test_partition_disarm_sends_pin_without_logging_it(self):
        with self.assertLogs("pyalula.client", level="DEBUG") as logs:
            await self.client.disarm("0123")
        self.check_partition_frame("disarm", authType="pin", pin=list("0123"))
        self.assertIn("[redacted]", "\n".join(logs.output))
        self.assertNotIn(repr(list("0123")), "\n".join(logs.output))
        self.client._get.assert_not_awaited()

    async def test_missing_link_and_invalid_requests_are_not_sent(self):
        self.client._get.return_value = {"data": []}
        with self.assertRaises(AlulaApiError):
            await self.client.arm("stay")
        with self.assertRaises(ValueError):
            await self.client.arm("disarm")
        with self.assertRaises(ValueError):
            await self.client.disarm("")
        with self.assertRaises(ValueError):
            await self.client.disarm("0123", partition_index=8)
        self.socket.send_json.assert_not_awaited()

    async def test_legacy_device_keeps_legacy_commands(self):
        await self.client.arm("home", device_id="legacy-panel")
        arm = self.socket.send_json.await_args.args[0]["send"]
        self.assertEqual(arm["cmdrsp"], "writeMfd")
        self.assertEqual(arm["deviceId"], "legacy-panel")
        self.assertEqual(arm["payload"], [{"name": "armingLevel", "value": {
            "armingLevelValue": 2, "userNumber": 0, "armSilent": False, "noEntryDelay": False,
        }}])
        await self.client.disarm(list("0123"), device_id="legacy-panel")
        disarm = self.socket.send_json.await_args.args[0]["send"]
        self.assertEqual(disarm["cmdrsp"], "changeArmingLevelUsingCode")
        self.assertEqual(disarm["deviceId"], "legacy-panel")
        self.assertEqual(disarm["payload"], {
            "armingLevelValue": 1, "armSilent": False, "noEntryDelay": False, "pin": list("0123"),
        })
        self.client._get.assert_not_awaited()
