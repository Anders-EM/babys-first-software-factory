import asyncio
import unittest
from unittest import mock

import socketio
import uvicorn

from backend.lobby import events, messages
from backend.tests.helpers import use_temp_db


class ValidateBodyTests(unittest.TestCase):
    def test_trims_valid_body(self) -> None:
        self.assertEqual(events.validate_body({"body": "  hi  "}), "hi")

    def test_rejects_invalid_bodies(self) -> None:
        for data in (None, "hi", {"body": 5}, {"body": "   "}, {"body": "x" * 501}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                events.validate_body(data)


class LobbySocketTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        use_temp_db(self)
        sio = socketio.AsyncServer(async_mode="asgi")
        events.register(sio)
        config = uvicorn.Config(
            socketio.ASGIApp(sio), host="127.0.0.1", port=0, log_level="warning", lifespan="off"
        )
        self.server = uvicorn.Server(config)
        self.server_task = asyncio.create_task(self.server.serve())
        while not self.server.started:
            await asyncio.sleep(0.01)
        port = self.server.servers[0].sockets[0].getsockname()[1]
        self.url = f"http://127.0.0.1:{port}"

    async def asyncTearDown(self) -> None:
        self.server.should_exit = True
        await self.server_task

    async def connect(self) -> tuple[socketio.AsyncClient, dict, asyncio.Queue]:
        client = socketio.AsyncClient()
        welcome: asyncio.Future = asyncio.get_running_loop().create_future()
        received: asyncio.Queue = asyncio.Queue()
        client.on("lobby:welcome", lambda data: welcome.set_result(data))
        client.on("chat:message", received.put_nowait)
        await client.connect(self.url, transports=["websocket"])
        self.addAsyncCleanup(client.disconnect)
        return client, await asyncio.wait_for(welcome, 5), received

    async def test_welcome_includes_name_and_history(self) -> None:
        saved = messages.add_message("Earlier Owl 12", "before you joined")
        _client, welcome, _messages = await self.connect()
        self.assertTrue(welcome["name"])
        self.assertEqual(welcome["history"], [saved])

    async def test_welcome_greets_only_the_new_user_without_saving(self) -> None:
        _first, _welcome, first_received = await self.connect()
        _second, welcome, _received = await self.connect()

        self.assertEqual(
            welcome["notice"], {"text": events.WELCOME_TEXT, "url": events.JIRA_BOARD_URL}
        )
        self.assertEqual(messages.recent_messages(), [])
        self.assertTrue(first_received.empty())

    async def test_message_is_saved_and_broadcast_to_everyone(self) -> None:
        sender, sender_welcome, sender_messages = await self.connect()
        _other, _welcome, other_messages = await self.connect()

        ack = await sender.call("chat:send", {"body": " hello "}, timeout=5)

        self.assertTrue(ack["ok"])
        message = ack["message"]
        self.assertEqual(message["body"], "hello")
        self.assertEqual(message["author"], sender_welcome["name"])
        self.assertEqual(await asyncio.wait_for(other_messages.get(), 5), message)
        self.assertEqual(await asyncio.wait_for(sender_messages.get(), 5), message)
        self.assertEqual(messages.recent_messages(), [message])

    async def test_roll_is_saved_broadcast_and_returned_in_acknowledgement(self) -> None:
        sender, sender_welcome, sender_messages = await self.connect()
        _other, _welcome, other_messages = await self.connect()

        with mock.patch.object(events.random, "randint", return_value=4):
            ack = await sender.call("chat:send", {"body": " /roll "}, timeout=5)

        expected = {
            "id": ack["message"]["id"],
            "author": sender_welcome["name"],
            "body": "rolled a 4 (1-6)",
            "created_at": ack["message"]["created_at"],
        }
        self.assertEqual(ack, {"ok": True, "message": expected})
        self.assertEqual(await asyncio.wait_for(sender_messages.get(), 5), expected)
        self.assertEqual(await asyncio.wait_for(other_messages.get(), 5), expected)
        self.assertEqual(messages.recent_messages(), [expected])

    async def test_roll_text_inside_a_normal_message_is_unchanged(self) -> None:
        sender, _welcome, received = await self.connect()

        with mock.patch.object(events.random, "randint", return_value=4) as randint:
            ack = await sender.call("chat:send", {"body": "hello /roll"}, timeout=5)

        self.assertTrue(ack["ok"])
        self.assertEqual(ack["message"]["body"], "hello /roll")
        self.assertEqual(await asyncio.wait_for(received.get(), 5), ack["message"])
        self.assertEqual(messages.recent_messages(), [ack["message"]])
        randint.assert_not_called()

    async def test_invalid_message_is_rejected_and_not_saved(self) -> None:
        client, _welcome, _messages = await self.connect()
        ack = await client.call("chat:send", {"body": "   "}, timeout=5)
        self.assertEqual(ack, {"ok": False, "error": "Message is empty."})
        self.assertEqual(messages.recent_messages(), [])

    async def test_fast_senders_are_rate_limited(self) -> None:
        client, _welcome, _messages = await self.connect()
        acks = [
            await client.call("chat:send", {"body": f"m{i}"}, timeout=5)
            for i in range(events.RATE_LIMIT_MESSAGES + 1)
        ]
        self.assertTrue(all(ack["ok"] for ack in acks[:-1]))
        self.assertFalse(acks[-1]["ok"])
        self.assertIn("too quickly", acks[-1]["error"])
        self.assertEqual(len(messages.recent_messages()), events.RATE_LIMIT_MESSAGES)


if __name__ == "__main__":
    unittest.main()
