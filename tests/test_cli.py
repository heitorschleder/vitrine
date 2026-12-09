import tempfile
import unittest
from pathlib import Path

from tests.fakes import RecordingRunner
from vitrine.cli import main
from vitrine.compose import Compose
from vitrine.state import State


class CliTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for repo in ("vintem", "talao", "balaio", "prosa"):
            (self.root / repo).mkdir()
            (self.root / repo / "compose.yaml").write_text("services: {}\n")
        self.state_path = self.root / "state" / "state.json"
        self.runner = RecordingRunner()
        self.seeded: list[str] = []
        self.ensured = 0
        self.output: list[str] = []

    def ensure(self, payments_url, state):
        self.ensured += 1
        state.data["webhook"] = {"id": "e1", "secret": "whsec_test"}
        state.save()
        return "whsec_test"

    def seeder(self, key):
        def seed(state):
            self.seeded.append(key)
            if key == "market":
                state.data["sample_order"] = "order-1"
            return [f"seeded {key}"]

        return seed

    def run_cli(self, *argv, runner=None):
        return main(
            list(argv),
            compose=Compose(runner or self.runner, lambda argv, env: "postgres\ningest\nagent\n"),
            root=self.root,
            state_path=self.state_path,
            ensure=self.ensure,
            seeders={"pay": self.seeder("pay"), "market": self.seeder("market")},
            wait=lambda urls, timeout_s: [],
            environ={},
            ollama_up=lambda: False,
            out=self.output.append,
            runner=runner or self.runner,
        )

    def compose_repos(self, runner=None):
        return [Path(argv[3]).name for argv, _ in (runner or self.runner).calls]

    def test_up_market_runs_pay_then_market_with_secret(self):
        self.assertEqual(self.run_cli("up", "market"), 0)
        self.assertEqual(self.compose_repos(), ["vintem", "balaio"])
        # No Talão in this run, so Balaio gets no TALAO_URL.
        self.assertEqual(self.runner.calls[1][1], {"VINTEM_WEBHOOK_SECRET": "whsec_test"})
        self.assertEqual(self.seeded, ["pay", "market"])
        self.assertTrue(any("http://localhost:8423" in line for line in self.output))

    def test_up_all_gives_balaio_the_prosa_widget(self):
        self.assertEqual(self.run_cli("up"), 0)
        balaio_env = next(env for argv, env in self.runner.calls if Path(argv[3]).name == "balaio")
        self.assertEqual(balaio_env["PROSA_WIDGET_URL"], "http://127.0.0.1:8611/widget/widget.js")

    def test_up_all_starts_talao_before_balaio_and_gives_balaio_its_url(self):
        self.assertEqual(self.run_cli("up"), 0)
        repos = self.compose_repos()
        self.assertLess(repos.index("talao"), repos.index("balaio"))
        balaio_env = next(env for argv, env in self.runner.calls if Path(argv[3]).name == "balaio")
        self.assertEqual(balaio_env["TALAO_URL"], "http://host.docker.internal:8430")
        self.assertTrue(any("http://127.0.0.1:8430" in line for line in self.output))

    def test_up_lite_skips_and_stops_vintem_observability(self):
        runner = RecordingRunner()
        listed = "postgres\ntempo\nprometheus\ngrafana\npayments\n"
        code = main(
            ["up", "pay", "--lite"],
            compose=Compose(runner, lambda argv, env: listed),
            root=self.root,
            state_path=self.state_path,
            ensure=self.ensure,
            seeders={"pay": self.seeder("pay")},
            wait=lambda urls, timeout_s: [],
            environ={},
            ollama_up=lambda: False,
            out=self.output.append,
            runner=runner,
        )
        self.assertEqual(code, 0)
        up_argv, stop_argv = (argv for argv, _ in runner.calls)
        self.assertEqual(up_argv[-5:], ["up", "-d", "--wait", "postgres", "payments"])
        # A previous full run may have started them; lite leaves them stopped.
        self.assertEqual(stop_argv[-4:], ["stop", "tempo", "prometheus", "grafana"])
        self.assertFalse(any("Grafana" in line for line in self.output))
        self.assertTrue(any("http://localhost:8412" in line for line in self.output))
        # The dashboard signs in with e-mail and password since vintem#24;
        # the API key is for the payments API only.
        self.assertTrue(
            any("Dashboard sign-in: owner@padaria.example / sandbox-owner-1" in line for line in self.output)
        )
        self.assertTrue(any("viewer@padaria.example / sandbox-viewer-1" in line for line in self.output))
        self.assertFalse(any("Dashboard sign-in key" in line for line in self.output))
        self.assertTrue(
            any("Payments API key: vk_test_SamplePadariaCentralSandbox00001" in line for line in self.output)
        )

    def test_up_without_lite_starts_everything(self):
        self.assertEqual(self.run_cli("up", "pay"), 0)
        self.assertEqual(len(self.runner.calls), 1)
        self.assertEqual(self.runner.calls[0][0][-3:], ["up", "-d", "--wait"])
        self.assertTrue(any("Grafana" in line for line in self.output))

    def test_up_lite_leaves_stacks_without_optional_services_alone(self):
        self.assertEqual(self.run_cli("up", "fiscal", "--lite"), 0)
        self.assertEqual([argv[-3:] for argv, _ in self.runner.calls], [["up", "-d", "--wait"]])

    def test_up_fiscal_alone_starts_only_talao(self):
        self.assertEqual(self.run_cli("up", "fiscal"), 0)
        self.assertEqual(self.compose_repos(), ["talao"])
        self.assertEqual(self.seeded, [])
        self.assertEqual(self.ensured, 0)
        self.assertFalse(any("already created" in line for line in self.output))

    def test_up_twice_seeds_once(self):
        self.run_cli("up")
        self.run_cli("up")
        self.assertEqual(self.seeded, ["pay", "market"])
        # Prosa twice per run: its services, then its ingest job.
        self.assertEqual(self.compose_repos(), ["vintem", "talao", "balaio", "prosa", "prosa"] * 2)
        state = State(self.state_path)
        state.load()
        self.assertEqual(state.data["seeded"], ["pay", "market"])
        self.assertTrue(any("order-1" in line for line in self.output))

    def test_up_build_flag_passes_through(self):
        self.assertEqual(self.run_cli("up", "pay", "--build"), 0)
        self.assertIn("--build", self.runner.calls[0][0])
        self.run_cli("up", "pay")
        self.assertNotIn("--build", self.runner.calls[1][0])

    def test_compose_failure_stops_before_seed(self):
        runner = RecordingRunner(fail_on="balaio")
        self.assertEqual(self.run_cli("up", "all", runner=runner), 1)
        self.assertEqual(self.compose_repos(runner), ["vintem", "talao", "balaio"])
        self.assertEqual(self.seeded, [])
        self.assertTrue(any("balaio" in line for line in self.output))

    def test_unhealthy_after_up_exits_1_without_seed(self):
        code = main(
            ["up", "pay"],
            compose=Compose(self.runner),
            root=self.root,
            state_path=self.state_path,
            ensure=self.ensure,
            seeders={"pay": self.seeder("pay")},
            wait=lambda urls, timeout_s: urls[:1],
            environ={},
            ollama_up=lambda: False,
            out=self.output.append,
        )
        self.assertEqual(code, 1)
        self.assertEqual(self.seeded, [])

    def test_down_runs_in_reverse_with_volumes_and_forgets_state(self):
        self.run_cli("up")
        self.runner.calls.clear()
        self.assertEqual(self.run_cli("down", "--volumes"), 0)
        self.assertEqual(self.compose_repos(), ["prosa", "balaio", "talao", "vintem"])
        self.assertTrue(all(argv[-1] == "-v" for argv, _ in self.runner.calls))
        state = State(self.state_path)
        state.load()
        self.assertEqual(state.data, {})

    def test_down_volumes_saves_what_was_wiped_before_a_failure(self):
        self.run_cli("up")
        runner = RecordingRunner(fail_on="vintem")
        self.assertEqual(self.run_cli("down", "--volumes", runner=runner), 1)
        state = State(self.state_path)
        state.load()
        # Prosa, Balaio and Talão were wiped, Vintém was not.
        self.assertEqual(state.data["seeded"], ["pay"])
        self.assertNotIn("sample_order", state.data)
        self.assertIn("webhook", state.data)

    def test_corrupt_state_file_is_reported(self):
        self.state_path.parent.mkdir(parents=True)
        self.state_path.write_text("{not json")
        self.assertEqual(self.run_cli("status"), 1)
        self.assertTrue(any("state.json" in line and "delete it" in line.lower() for line in self.output))

    def test_clone_failure_is_reported(self):
        (self.root / "prosa" / "compose.yaml").unlink()
        runner = RecordingRunner(fail_on="git", code=128)
        self.assertEqual(self.run_cli("clone", runner=runner), 1)
        self.assertTrue(any("git clone of prosa failed" in line for line in self.output))

    def test_seed_all_skips_showcases_without_sample_activity(self):
        self.assertEqual(self.run_cli("seed"), 0)
        self.assertEqual(self.seeded, ["pay", "market"])
        self.assertFalse(any("no sample activity" in line for line in self.output))

    def test_clone_covers_talao(self):
        (self.root / "talao" / "compose.yaml").unlink()
        self.assertEqual(self.run_cli("clone"), 0)
        self.assertEqual(
            self.runner.calls[0][0],
            ["git", "clone", "https://github.com/heitorschleder/talao.git", str(self.root / "talao")],
        )

    def test_down_named_only_stops_that_one(self):
        self.assertEqual(self.run_cli("down", "market"), 0)
        self.assertEqual(self.compose_repos(), ["balaio"])

    def test_seed_forces_a_new_run(self):
        self.run_cli("up", "pay")
        self.assertEqual(self.run_cli("seed", "pay"), 0)
        self.assertEqual(self.seeded, ["pay", "pay"])

    def test_unknown_showcase_exit_2(self):
        self.assertEqual(self.run_cli("up", "shop"), 2)
        self.assertEqual(self.runner.calls, [])

    def test_missing_checkout_exit_2(self):
        (self.root / "prosa" / "compose.yaml").unlink()
        self.assertEqual(self.run_cli("up"), 2)
        self.assertEqual(self.runner.calls, [])
        self.assertTrue(any("./demo clone" in line for line in self.output))

    def test_journey_command_returns_the_journey_code(self):
        def journey(out):
            out("journey ran")
            return 1

        code = main(
            ["journey"], state_path=self.state_path, root=self.root, journey=journey, out=self.output.append
        )
        self.assertEqual(code, 1)
        self.assertEqual(self.output, ["journey ran"])
        self.assertEqual(self.runner.calls, [])
