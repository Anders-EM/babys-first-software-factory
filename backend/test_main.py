import unittest

from fastapi.testclient import TestClient

from backend.main import app


class HealthEndpointTests(unittest.TestCase):
    def test_health_route_returns_ok(self) -> None:
        response = TestClient(app).get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})


if __name__ == "__main__":
    unittest.main()
