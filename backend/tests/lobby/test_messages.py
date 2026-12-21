import unittest
from datetime import datetime, timedelta, timezone

from backend.lobby import messages
from backend.tests.helpers import use_temp_db

NOW = datetime(2026, 1, 10, 12, 0, tzinfo=timezone.utc)


class MessageStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        use_temp_db(self)

    def test_recent_messages_are_oldest_first_and_capped(self) -> None:
        for i in range(messages.HISTORY_LIMIT + 5):
            messages.add_message("Fox", f"message {i}", now=NOW + timedelta(seconds=i))
        recent = messages.recent_messages(now=NOW + timedelta(minutes=5))
        self.assertEqual(len(recent), messages.HISTORY_LIMIT)
        self.assertEqual(recent[0]["body"], "message 5")
        self.assertEqual(recent[-1]["body"], f"message {messages.HISTORY_LIMIT + 4}")

    def test_expired_messages_are_hidden_and_deleted(self) -> None:
        messages.add_message(
            "Fox", "old", now=NOW - timedelta(days=messages.RETENTION_DAYS, seconds=1)
        )
        messages.add_message("Fox", "new", now=NOW - timedelta(days=1))
        self.assertEqual([m["body"] for m in messages.recent_messages(now=NOW)], ["new"])
        self.assertEqual(messages.delete_expired(now=NOW), 1)
        self.assertEqual(messages.delete_expired(now=NOW), 0)

    def test_messages_survive_a_new_connection(self) -> None:
        saved = messages.add_message("Fox", "hello")
        self.assertEqual(messages.recent_messages(), [saved])


if __name__ == "__main__":
    unittest.main()
