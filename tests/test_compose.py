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

    BASE = ["docker", "compose", "--project-directory", "/work/vintem", "-f", "/work/vintem/compose.yaml"]

    def test_up_argv(self):
        # No --build by default: with it, compose recreates every built container even when nothing changed.
        self.compose.up(self.checkout, {"A": "1"})
        argv, env = self.runner.calls[0]
        self.assertEqual(argv, [*self.BASE, "up", "-d", "--wait"])
        self.assertEqual(env, {"A": "1"})

    def test_up_with_build(self):
        self.compose.up(self.checkout, {}, build=True)
        self.assertEqual(self.runner.calls[0][0], [*self.BASE, "up", "-d", "--build", "--wait"])

    def test_jobs_run_after_the_services_and_their_exit_code_counts(self):
        listed: list[list[str]] = []

        def lister(argv: list[str], env: dict[str, str] | None) -> str:
            listed.append(argv)
            return "postgres\ningest\nagent\n"

        compose = Compose(self.runner, lister)
        compose.up(self.checkout, {"A": "1"}, jobs=("ingest",))
        self.assertEqual(listed, [[*self.BASE, "config", "--services"]])
        self.assertEqual(self.runner.calls[0][0], [*self.BASE, "up", "-d", "--wait", "postgres", "agent"])
        self.assertEqual(
            self.runner.calls[1][0], [*self.BASE, "up", "--no-deps", "--exit-code-from", "ingest", "ingest"]
        )
        self.assertEqual(self.runner.calls[1][1], {"A": "1"})

    def test_up_skips_listed_services(self):
        compose = Compose(self.runner, lambda argv, env: "postgres\ngrafana\npayments\n")
        compose.up(self.checkout, {}, skip=("grafana",))
        self.assertEqual(self.runner.calls[0][0], [*self.BASE, "up", "-d", "--wait", "postgres", "payments"])

    def test_stop_argv(self):
        self.compose.stop(self.checkout, ("grafana", "tempo"))
        self.assertEqual(self.runner.calls[0][0], [*self.BASE, "stop", "grafana", "tempo"])

    def test_failed_stop_raises(self):
        compose = Compose(RecordingRunner(fail_on="stop", code=4))
        with self.assertRaisesRegex(ComposeError, r"docker compose stop failed in vintem \(exit 4\)"):
            compose.stop(self.checkout, ("grafana",))

    def test_failed_job_raises(self):
        runner = RecordingRunner(fail_on="--exit-code-from", code=3)
        compose = Compose(runner, lambda argv, env: "agent\ningest\n")
        with self.assertRaisesRegex(ComposeError, r"ingest failed in vintem \(exit 3\)"):
            compose.up(self.checkout, {}, jobs=("ingest",))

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
