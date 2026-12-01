import tempfile
import unittest
from pathlib import Path

from vitrine.environment import HOST_OLLAMA, PROSA_WIDGET, TALAO, stack_env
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

    def test_market_gets_the_prosa_widget_when_prosa_starts_too(self):
        env = stack_env("market", self.state, {}, lambda: True, starting=("pay", "market", "assist"))
        self.assertEqual(env, {"VINTEM_WEBHOOK_SECRET": "whsec_abc", "PROSA_WIDGET_URL": PROSA_WIDGET})
        self.assertEqual(PROSA_WIDGET, "http://127.0.0.1:8611/widget/widget.js")

    def test_market_alone_has_no_prosa_widget(self):
        env = stack_env("market", self.state, {}, lambda: True, starting=("pay", "market"))
        self.assertNotIn("PROSA_WIDGET_URL", env)

    def test_prosa_widget_never_overrides_user_value(self):
        environ = {"PROSA_WIDGET_URL": "https://support.example.com/widget/widget.js"}
        env = stack_env("market", self.state, environ, lambda: True, starting=("pay", "market", "assist"))
        self.assertNotIn("PROSA_WIDGET_URL", env)

    def test_balaio_gets_talao_url_when_fiscal_starts(self):
        env = stack_env("market", self.state, {}, lambda: True, starting=("pay", "fiscal", "market"))
        self.assertEqual(env, {"VINTEM_WEBHOOK_SECRET": "whsec_abc", "TALAO_URL": TALAO})
        self.assertEqual(TALAO, "http://host.docker.internal:8430")

    def test_market_alone_has_no_talao_url(self):
        env = stack_env("market", self.state, {}, lambda: True, starting=("pay", "market"))
        self.assertNotIn("TALAO_URL", env)

    def test_user_talao_url_wins(self):
        environ = {"TALAO_URL": "http://host.docker.internal:9999"}
        env = stack_env("market", self.state, environ, lambda: True, starting=("pay", "fiscal", "market"))
        self.assertNotIn("TALAO_URL", env)

    def test_fiscal_gets_nothing(self):
        self.assertEqual(stack_env("fiscal", self.state, {}, lambda: True, starting=("fiscal",)), {})
