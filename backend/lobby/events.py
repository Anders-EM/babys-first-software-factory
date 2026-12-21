"""Socket.IO handlers for the shared lobby: random names, chat history, and new messages."""

import asyncio
import logging
import os
import random
import time
from collections import deque
from typing import Any, Callable

import socketio

from backend.lobby import messages

logger = logging.getLogger(__name__)

ROOM = "lobby"
MAX_BODY_CHARS = 500
RATE_LIMIT_MESSAGES = 5
RATE_LIMIT_SECONDS = 5.0

JIRA_BOARD_URL = os.environ.get(
    "JIRA_BOARD_URL",
    "https://emrichkurt.atlassian.net/?continue=https%3A%2F%2Femrichkurt.atlassian.net"
    "%2Fwelcome%2Fsoftware%3FprojectId%3D10001&atlOrigin=eyJpIjoiNTgxNWU2ZGFlNWRiNGNjYjg3N"
    "zU0OThiNTU4NzE3NmQiLCJwIjoiamlyYS1zb2Z0d2FyZSJ9",
)
WELCOME_TEXT = "Welcome! To add a feature, use the Jira board here:"

_ADJECTIVES = (
    "Brave", "Calm", "Clever", "Eager", "Gentle", "Happy", "Jolly", "Kind",
    "Lucky", "Mellow", "Nimble", "Quick", "Quiet", "Sunny", "Swift", "Witty",
)
_ANIMALS = (
    "Badger", "Falcon", "Fox", "Heron", "Koala", "Lynx", "Otter", "Owl",
    "Panda", "Penguin", "Rabbit", "Raven", "Seal", "Tiger", "Turtle", "Wolf",
)


def random_name() -> str:
    return f"{random.choice(_ADJECTIVES)} {random.choice(_ANIMALS)} {random.randint(10, 99)}"


def validate_body(data: Any) -> str:
    """Return the trimmed message body, or raise ValueError with a user-facing reason."""
    body = data.get("body") if isinstance(data, dict) else None
    if not isinstance(body, str):
        raise ValueError("Message must be text.")
    body = body.strip()
    if not body:
        raise ValueError("Message is empty.")
    if len(body) > MAX_BODY_CHARS:
        raise ValueError(f"Message is longer than {MAX_BODY_CHARS} characters.")
    return body


def register(sio: socketio.AsyncServer, clock: Callable[[], float] = time.monotonic) -> None:
    # Per-connection state lives here, so it disappears when the server restarts.
    names: dict[str, str] = {}
    recent_sends: dict[str, deque[float]] = {}

    def rate_limited(sid: str) -> bool:
        now = clock()
        sends = recent_sends.setdefault(sid, deque())
        while sends and now - sends[0] >= RATE_LIMIT_SECONDS:
            sends.popleft()
        if len(sends) >= RATE_LIMIT_MESSAGES:
            return True
        sends.append(now)
        return False

    @sio.event
    async def connect(sid: str, _environ: dict, _auth: Any = None) -> None:
        names[sid] = random_name()
        await sio.enter_room(sid, ROOM)
        history = await asyncio.to_thread(messages.recent_messages)
        # Sent only to the new connection and never saved, so it isn't repeated in history.
        welcome = {"text": WELCOME_TEXT, "url": JIRA_BOARD_URL}
        await sio.emit(
            "lobby:welcome",
            {"name": names[sid], "history": history, "notice": welcome},
            to=sid,
        )

    @sio.event
    async def disconnect(sid: str, *_args: Any) -> None:
        names.pop(sid, None)
        recent_sends.pop(sid, None)

    @sio.on("chat:send")
    async def chat_send(sid: str, data: Any = None) -> dict[str, Any]:
        author = names.get(sid)
        if author is None:
            return {"ok": False, "error": "Not connected to the lobby."}
        try:
            body = validate_body(data)
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        if rate_limited(sid):
            return {"ok": False, "error": "You're sending messages too quickly."}
        try:
            message = await asyncio.to_thread(messages.add_message, author, body)
        except Exception:
            logger.exception("Failed to save a lobby message")
            return {"ok": False, "error": "The message couldn't be saved. Try again."}
        await sio.emit("chat:message", message, room=ROOM)
        return {"ok": True, "message": message}

    @sio.on("chat:delete")
    async def chat_delete(sid: str, data: Any = None) -> dict[str, Any]:
        author = names.get(sid)
        if author is None:
            return {"ok": False, "error": "Not connected to the lobby."}
        message_id = None
        if isinstance(data, dict):
            message_id = data.get("id")
        if not isinstance(message_id, int):
            return {"ok": False, "error": "Invalid message ID."}
        try:
            # Verify the message belongs to the author before deleting
            messages_list = await asyncio.to_thread(messages.recent_messages, limit=100)
            message = next((m for m in messages_list if m["id"] == message_id), None)
            if message is None:
                return {"ok": False, "error": "Message not found."}
            if message["author"] != author:
                return {"ok": False, "error": "You can only delete your own messages."}
            await asyncio.to_thread(messages.delete_message, message_id)
        except Exception:
            logger.exception("Failed to delete a lobby message")
            return {"ok": False, "error": "The message couldn't be deleted. Try again."}
        await sio.emit("chat:delete", {"id": message_id}, room=ROOM)
        return {"ok": True}
