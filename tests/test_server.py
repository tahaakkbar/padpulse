import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from padpulse.server import create_server


class TestPadPulseServer(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.pdir = Path(self.tmp.name)
        self.server = create_server("127.0.0.1", 0, profile_dir=self.pdir)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.tmp.cleanup()

    def test_health_and_static_index(self):
        with urllib.request.urlopen(f"{self.base}/api/health") as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(data["ok"])
            self.assertEqual(data["app"], "padpulse")

        with urllib.request.urlopen(f"{self.base}/") as resp:
            html = resp.read().decode("utf-8")
            self.assertIn("PadPulse", html)

    def test_post_and_get_profile(self):
        payload = json.dumps({
            "schema_version": 1,
            "id": "smoke-profile",
            "name": "Smoke Profile",
            "layout": "auto",
            "sticks": {"left": {"inner_deadzone": 0.05, "outer_deadzone": 0.98, "curve": "linear"}},
            "button_remap": {"south": "east"},
            "tags": ["smoke"],
        }).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base}/api/profiles",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req) as resp:
            self.assertEqual(resp.status, 201)

        with urllib.request.urlopen(f"{self.base}/api/profiles") as resp:
            data = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(len(data["profiles"]), 1)
            self.assertEqual(data["profiles"][0]["id"], "smoke-profile")

    def test_bad_profile_rejected_and_traversal_blocked(self):
        req = urllib.request.Request(
            f"{self.base}/api/profiles",
            data=b'{"id":"bad"}',
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req)
        self.assertEqual(ctx.exception.code, 400)
        ctx.exception.close()

        # Static path traversal check
        with self.assertRaises(urllib.error.HTTPError) as ctx2:
            urllib.request.urlopen(f"{self.base}/../cli.py")
        self.assertIn(ctx2.exception.code, (403, 404))
        ctx2.exception.close()


if __name__ == "__main__":
    unittest.main()
