import unittest

from backend.main import app, health


class HealthEndpointTests(unittest.TestCase):
    def test_health_route_returns_ok(self) -> None:
        self.assertEqual(health(), {"status": "ok"})
        self.assertTrue(any(route.path == "/api/health" for route in app.routes))


if __name__ == "__main__":
    unittest.main()
