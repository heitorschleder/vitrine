import os
import stat
import tempfile
import unittest
from pathlib import Path

from tests.fake_vintem import FakeVintem
from vitrine.http import Unreachable, call, wait_healthy
from vitrine.state import State
from vitrine.wiring import WEBHOOK_URL, ensure_webhook


class WiringTest(unittest.TestCase):
    def setUp(self):
        self.vintem = FakeVintem()
        self.addCleanup(self.vintem.close)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = State(Path(tmp.name) / ".vitrine" / "state.json")

    def posts(self) -> int:
        return sum(1 for method, _ in self.vintem.requests if method == "POST")

    def test_creates_endpoint_and_stores_secret(self):
        secret = ensure_webhook(self.vintem.url, self.state)
        self.assertTrue(secret.startswith("whsec_"))
        self.assertEqual([e["url"] for e in self.vintem.endpoints], [WEBHOOK_URL])
        reloaded = State(self.state.path)
        reloaded.load()
        self.assertEqual(reloaded.data["webhook"], {"id": self.vintem.endpoints[0]["id"], "secret": secret})

    def test_reuses_endpoint_from_state(self):
        first = ensure_webhook(self.vintem.url, self.state)
        second = ensure_webhook(self.vintem.url, self.state)
        self.assertEqual(first, second)
        self.assertEqual(self.posts(), 1)
        self.assertEqual(len(self.vintem.endpoints), 1)

    def test_lost_endpoint_means_vintem_lost_its_sample_activity(self):
        ensure_webhook(self.vintem.url, self.state)
        self.state.data["seeded"] = ["pay", "market"]
        self.vintem.endpoints = []  # Vintém reset outside ./demo
        ensure_webhook(self.vintem.url, self.state)
        self.assertEqual(self.state.data["seeded"], ["market"])

    def test_recreates_when_state_endpoint_missing(self):
        old = ensure_webhook(self.vintem.url, self.state)
        # Vintém's volume was reset: our endpoint is gone, and an earlier run left one we have no secret for.
        self.vintem.endpoints = [
            {"id": "stale", "url": WEBHOOK_URL, "secret": "whsec_lost"},
            {"id": "other", "url": "http://host.docker.internal:9000/hooks", "secret": "x"},
        ]
        new = ensure_webhook(self.vintem.url, self.state)
        self.assertNotEqual(old, new)
        self.assertEqual(
            sorted(e["url"] for e in self.vintem.endpoints),
            sorted(["http://host.docker.internal:9000/hooks", WEBHOOK_URL]),
        )
        self.assertIn(("DELETE", "/webhook-endpoints/stale"), self.vintem.requests)
        self.assertNotIn(("DELETE", "/webhook-endpoints/other"), self.vintem.requests)


class StateTest(unittest.TestCase):
    def test_state_round_trip_and_mode_0600(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested" / "state.json"
            state = State(path)
            state.load()
            self.assertEqual(state.data, {})
            state.data["seeded"] = ["pay"]
            state.save()
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
            again = State(path)
            again.load()
            self.assertEqual(again.data, {"seeded": ["pay"]})


class HttpTest(unittest.TestCase):
    def test_unreachable_raises(self):
        with self.assertRaises(Unreachable):
            call("GET", "http://127.0.0.1:9/nothing", timeout=1)

    def test_error_status_is_returned(self):
        vintem = FakeVintem()
        self.addCleanup(vintem.close)
        status, body = call("GET", vintem.url + "/webhook-endpoints")
        self.assertEqual((status, body), (401, {"type": "unauthenticated"}))

    def test_wait_healthy_reports_down_urls(self):
        vintem = FakeVintem()
        self.addCleanup(vintem.close)
        sleeps: list[float] = []
        now = [0.0]

        def sleep(seconds: float) -> None:
            sleeps.append(seconds)
            now[0] += seconds

        down = wait_healthy(
            [vintem.url + "/actuator/health", vintem.url + "/webhook-endpoints", "http://127.0.0.1:9/health"],
            timeout_s=3,
            sleep=sleep,
            clock=lambda: now[0],
        )
        # Only a 2xx counts as up: the 401 and the closed port are reported, after 3 one-second waits.
        self.assertEqual(down, [vintem.url + "/webhook-endpoints", "http://127.0.0.1:9/health"])
        self.assertEqual(sleeps, [1.0, 1.0, 1.0])
