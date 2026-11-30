import tempfile
import unittest
from pathlib import Path

from tests.fakes import RecordingRunner
from vitrine.compose import Compose, ComposeError


class ComposeTest(unittest.TestCase):
    def setUp(self):
        self.runner = RecordingRunner()
        self.compose = Compose(self.runner)
        self.checkout = Path("/work/vintem")

    def test_up_argv(self):
        self.compose.up(self.checkout, {"A": "1"})
        argv, env = self.runner.calls[0]
        self.assertEqual(
            argv,
            [
                "docker",
                "compose",
                "--project-directory",
                "/work/vintem",
                "-f",
                "/work/vintem/compose.yaml",
                "up",
                "-d",
                "--build",
                "--wait",
            ],
        )
        self.assertEqual(env, {"A": "1"})

    def test_up_with_services_appends_names(self):
        self.compose.up(self.checkout, {}, services=["orders"])
        self.assertEqual(self.runner.calls[0][0][-1], "orders")

    def test_down_with_volumes(self):
        self.compose.down(self.checkout, volumes=True)
        self.assertEqual(self.runner.calls[0][0][-2:], ["down", "-v"])
        self.compose.down(self.checkout, volumes=False)
        self.assertEqual(self.runner.calls[1][0][-1], "down")

    def test_nonzero_exit_raises_compose_error(self):
        compose = Compose(RecordingRunner(fail_on="vintem", code=17))
        with self.assertRaisesRegex(ComposeError, r"docker compose up failed in vintem \(exit 17\)"):
            compose.up(self.checkout, {})


class CheckoutsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def make(self, repo: str) -> None:
        (self.root / repo).mkdir()
        (self.root / repo / "compose.yaml").write_text("services: {}\n")

    def test_finds_checkouts(self):
        from vitrine.checkouts import find_checkouts
        from vitrine.stacks import resolve

        self.make("vintem")
        self.make("balaio")
        found = find_checkouts(self.root, resolve(["market"]))
        self.assertEqual(found, {"pay": self.root / "vintem", "market": self.root / "balaio"})

    def test_missing_checkout_is_reported(self):
        from vitrine.checkouts import MissingCheckout, find_checkouts
        from vitrine.stacks import resolve

        self.make("vintem")
        (self.root / "balaio").mkdir()  # a folder without compose.yaml is not a checkout
        with self.assertRaises(MissingCheckout) as caught:
            find_checkouts(self.root, resolve(["market"]))
        self.assertIn("balaio not found in", str(caught.exception))
        self.assertIn("./demo clone", str(caught.exception))

    def test_clone_only_missing(self):
        from vitrine.checkouts import clone_missing
        from vitrine.stacks import resolve

        self.make("vintem")
        runner = RecordingRunner()
        cloned = clone_missing(self.root, resolve(["market"]), runner)
        self.assertEqual(cloned, ["balaio"])
        self.assertEqual(
            runner.calls[0][0],
            ["git", "clone", "https://github.com/heitorschleder/balaio.git", str(self.root / "balaio")],
        )
