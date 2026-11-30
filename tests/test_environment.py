import tempfile
import unittest
from pathlib import Path

from vitrine.environment import HOST_OLLAMA, stack_env
from vitrine.state import State


class EnvironmentTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = State(Path(tmp.name) / "state.json")
        self.state.data["webhook"] = {"id": "e1", "secret": "whsec_abc"}

    def test_market_gets_secret(self):
        self.assertEqual(
            stack_env("market", self.state, {}, lambda: True), {"VINTEM_WEBHOOK_SECRET": "whsec_abc"}
        )

    def test_pay_gets_nothing(self):
        self.assertEqual(stack_env("pay", self.state, {}, lambda: True), {})

    def test_host_ollama_used_when_up(self):
        self.assertEqual(stack_env("assist", self.state, {}, lambda: True), {"OLLAMA_URL": HOST_OLLAMA})
        self.assertEqual(HOST_OLLAMA, "http://host.docker.internal:11434")

    def test_host_ollama_not_used_when_down(self):
        self.assertEqual(stack_env("assist", self.state, {}, lambda: False), {})

    def test_host_ollama_never_overrides_user_value(self):
        probed: list[bool] = []

        def probe() -> bool:
            probed.append(True)
            return True

        self.assertEqual(stack_env("assist", self.state, {"OLLAMA_URL": "http://gpu-box:11434"}, probe), {})
        self.assertEqual(probed, [])
