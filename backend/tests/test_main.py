import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from backend import main
from backend.main import app


class HealthEndpointTests(unittest.TestCase):
    def test_health_route_returns_ok(self) -> None:
        response = TestClient(app).get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_version_route_returns_version(self) -> None:
        response = TestClient(app).get("/api/version")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"version": "0.1.0"})


class HomePageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_home_serves_built_frontend(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            frontend_dist = Path(tmp)
            (frontend_dist / "index.html").write_text("<h1>Built frontend</h1>")
            with mock.patch.object(main, "FRONTEND_DIST", frontend_dist):
                response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response.headers["content-type"])
        self.assertIn("Built frontend", response.text)

    def test_home_shows_build_instructions_when_frontend_is_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(main, "FRONTEND_DIST", Path(tmp)):
                response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertIn("npm --prefix frontend run build", response.text)


class SocketIOEndpointTests(unittest.TestCase):
    def test_polling_handshake_is_available(self) -> None:
        response = TestClient(app).get("/socket.io/?EIO=4&transport=polling")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.text.startswith('0{"sid":'))


if __name__ == "__main__":
    unittest.main()
