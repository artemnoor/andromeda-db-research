"""Run from backend with the Product viewer available."""

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

sys.path.insert(0, str(Path.cwd() / "platform/directus"))
from db2_viewer import page


class ViewerTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, ANDROMEDA_DATA_MODE="db2")
        env.start()
        self.addCleanup(env.stop)
        self.calls = []
        self.headers = {
            "x-db-mode": "db2",
            "x-source-id": "1" * 64,
            "x-release-id": "release",
            "cache-control": "no-store",
        }
        self.status = 200
        self.studio = httpx.Client(
            base_url="http://127.0.0.1:8055",
            transport=httpx.MockTransport(self.bookmark),
        )
        self.api = httpx.Client(
            base_url="http://127.0.0.1:8000",
            transport=httpx.MockTransport(self.gateway),
        )
        self.addCleanup(self.studio.close)
        self.addCleanup(self.api.close)

    def bookmark(self, req):
        self.calls.append(req.url.path)
        self.assertIn("authorization", req.headers)
        return httpx.Response(
            self.status,
            headers={"location": "http://127.0.0.1:8000/"},
            json={"data": [{"route": "programs"}]},
        )

    def gateway(self, req):
        self.calls.append(req.url.path)
        self.assertNotIn("authorization", req.headers)
        return httpx.Response(
            200,
            headers=self.headers,
            json={"page": {"release_key": "release"}, "items": []},
        )

    def test_change_requires_explicit_mode_and_known_route(self):
        for mode, route in (
            ("db1", "programs"),
            ("db2", "../history"),
            ("db2", "https://example.invalid"),
        ):
            os.environ["ANDROMEDA_DATA_MODE"] = mode
            with self.assertRaises(ValueError):
                page(self.studio, self.api, "fixture", route)
        self.assertFalse(self.calls)

    def test_denial_and_redirection_stop_before_api(self):
        for self.status in (302, 403, 503):
            with self.assertRaises(httpx.HTTPStatusError):
                page(self.studio, self.api, "fixture", "programs")
        self.assertEqual(self.calls, ["/items/db2_catalog"] * 3)

    def test_each_call_reauthorizes_and_checks_provenance(self):
        for name, value in (
            ("x-db-mode", "db1"),
            ("x-source-id", "bad"),
            ("x-release-id", "stale"),
            ("cache-control", "public"),
        ):
            with patch.dict(self.headers, {name: value}), self.assertRaises(ValueError):
                page(self.studio, self.api, "fixture", "programs")
        self.assertEqual(self.calls, ["/items/db2_catalog", "/api/v1/programs"] * 4)


if __name__ == "__main__":
    unittest.main()
