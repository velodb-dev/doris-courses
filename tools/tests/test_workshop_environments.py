"""Combination-specific checks. No Docker daemon or AWS account required."""
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "workshop/aws/runtime"), str(ROOT / "tools"), str(ROOT / "ui/workshop")]
import course_guard
import environments as env
from doris_workshop_ui import Renderer
import workshop_access
import workshop_preflight
import workshop_runtime
import host


def inventory(*running):
    return {name: [name + "-id"] if name in running else [] for name in env.FAMILIES}


class EnvironmentTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.plan = {"courses": [{"kernel": k, "course_dir": k} for k in env.FAMILIES]}
        self.control = env.Environments(self.plan, self.root, self.root / "state.json")
        self.control.kernels = Mock()
        self.control.kernels.list_kernel_ids.return_value = ["active", "unrelated"]
        self.control.kernels.get_kernel.side_effect = lambda kid: SimpleNamespace(
            kernel_name="doris-rta" if kid == "active" else "other")
        self.control.kernels.shutdown_kernel = AsyncMock()

    async def test_one_reservation_across_tabs_and_stale_clicks(self):
        c = self.control
        with (patch.object(env, "inventory", side_effect=[inventory(), inventory("doris-rta")]),
              patch.object(env, "require_guard"), patch.object(env, "start_sandbox") as start):
            self.assertFalse(c.request("unknown", "start", "initial"))
            self.assertTrue(c.request("doris-rta", "start", "initial"))
            self.assertFalse(c.request("doris-dw", "start", "initial"))
            self.assertFalse(c.request("doris-obs", "start", c.current["revision"]))
            await c.task
            start.assert_awaited_once_with("doris-rta", self.root / "doris-rta")
        self.assertTrue(c.ready("doris-rta"))
        current = c.current["revision"]
        self.assertFalse(c.request("doris-obs", "start", current))
        self.assertFalse(c.request("doris-dw", "stop", current))
        self.assertFalse(c.request("doris-rta", "stop", "initial"))
        with (patch.object(env, "inventory", side_effect=[inventory("doris-rta"), inventory()]),
              patch.object(env, "docker") as docker):
            self.assertTrue(c.request("doris-rta", "stop", current))
            self.assertFalse(c.ready("doris-rta"))
            self.assertFalse(c.request("doris-obs", "start", c.current["revision"]))
            await c.task
            docker.assert_called_once_with("stop", "--timeout", "45", "doris-rta-id", timeout=180)
        c.kernels.shutdown_kernel.assert_awaited_once_with("active", now=True)
        self.assertEqual(c.current["phase"], "stopped")
        self.assertFalse(c.request("doris-rta", "start", "initial"))

    async def test_failure_blocks_another_course_until_cleanup_confirmed(self):
        c = self.control
        with (patch.object(env, "inventory", return_value=inventory()),
              patch.object(env, "require_guard"), patch.object(env, "start_sandbox", side_effect=TimeoutError)):
            self.assertTrue(c.request("doris-dw", "start", "initial"))
            await c.task
        self.assertEqual(c.current["phase"], "failed")
        self.assertFalse(c.request("doris-rta", "start", c.current["revision"]))
        with (patch.object(env, "inventory", return_value=inventory("doris-dw")), patch.object(env, "docker")):
            self.assertTrue(c.request("doris-dw", "stop", c.current["revision"]))
            await c.task
        self.assertEqual(c.current["phase"], "failed")
        self.assertFalse(c.request("doris-obs", "start", c.current["revision"]))

    async def test_restart_reconciles_interrupted_and_unexpected_services(self):
        c = self.control
        c.set_state("doris-dw", "starting")
        recovered = env.Environments(self.plan, self.root, c.state)
        self.assertEqual(recovered.current["phase"], "failed")
        with (patch.object(env, "inventory", return_value=inventory("doris-obs")),
              patch.object(env, "require_guard")):
            await recovered.recover()
        self.assertEqual(recovered.current["kernel"], "doris-obs")
        self.assertFalse(recovered.ready("doris-obs"))

    def test_malformed_state_cannot_open_the_gate(self):
        self.control.state.write_text(json.dumps({"kernel": None, "phase": "running", "revision": "stale"}))
        with self.assertRaises(ValueError):
            env.Environments(self.plan, self.root, self.control.state)

    def test_inventory_includes_compose_sidecars_and_skips_unrelated_containers(self):
        rows = "abc|doris-obs-otel-collector|doris-obs\ndef|worker|doris-warehousing-streaming\nxyz|other|"
        with patch.object(env, "docker", return_value=rows):
            self.assertEqual(env.inventory(), {"doris-rta": [], "doris-dw": ["def"], "doris-obs": ["abc"]})

    def test_guard_resolves_names_compose_labels_and_ids(self):
        c = self.control
        c.set_state("doris-dw", "running")
        for action in ("start", "restart", "unpause"):
            req = {"RequestMethod": "POST", "RequestUri": f"/v1.56/containers/01aa/{action}?t=2"}
            for value, allowed in (("/doris-obs|", False), ("/doris-rta-m09-fe-1-1|", False),
                                   ("/builder|doris-warehousing-bi", True), ("/doris-warehousing-course-doris-1|", True),
                                   ("/doris-obsidian|", True), ("/helper|doris-obs-demo", False)):
                with patch.object(course_guard, "docker", return_value=value):
                    self.assertEqual(course_guard.allowed(req, c.state), allowed)
        c.set_state("doris-dw", "stopping")
        with patch.object(course_guard, "docker", return_value="/worker|doris-warehousing-streaming"):
            self.assertFalse(course_guard.allowed(req, c.state))
        self.assertTrue(course_guard.allowed({"RequestMethod": "GET"}, c.state))
        self.assertTrue(course_guard.allowed({"RequestMethod": "POST", "RequestURI": "/containers/id/stop"}, c.state))

    def test_ui_launch_controls_and_lesson_availability(self):
        ui = Renderer(asset_base="/workshop/static", home="/workshop/")
        courses = [{"kernel": k, "title": k, "modules": [], "available": k == "doris-dw"} for k in env.FAMILIES]
        self.control.set_state("doris-dw", "running")
        state = dict(self.control.current, url="/workshop/environment", xsrf='<input name="_xsrf">')
        html = ui.environment_panel(courses, state)
        self.assertEqual(html.count(" disabled"), 2)
        self.assertEqual(html.count('name="_xsrf"'), 3)
        self.assertEqual(html.count(">Stop</button>"), 1)
        self.assertEqual(html.count(">Start</button>"), 2)
        self.assertIn('data-course="doris-dw" data-phase="running"', html)
        self.assertIn("#environments", ui.lesson("Intro", "", course="/workshop/", notebooks="/lab",
                                                terminal="/workshop/terminal", lab="/lab/tree/notebook", available=False))


class BundleTests(unittest.TestCase):
    def test_example_one_host_three_kernels_and_all_routes(self):
        examples = ROOT / "workshop/aws/examples"
        path = examples / "combined.example.yaml"
        wc = workshop_runtime.config_tool
        with tempfile.TemporaryDirectory() as directory:
            bundle = Path(directory) / "bundle"
            workshop_runtime.create_bundle(path, bundle)
            plan, _ = host.verify_bundle(bundle)
            self.assertTrue(plan["exclusive_environments"])
            self.assertEqual({c["kernel"] for c in plan["courses"]}, set(env.FAMILIES))
            pilot = wc.load_document(examples / "pilot.example.yaml")
            pilot["runtime_bundle_dir"] = str(bundle)
            config, _ = workshop_preflight.validate_inputs(wc.load_document(path), pilot)
            routing = workshop_access.routes(config, {
                "account_id": config["aws_account_id"], "region": config["region"],
                "domain": config["domain"], "alb_arn": "fixture"}, {"s001": "i-00000000000000001"})
            self.assertEqual(len(routing["terraform"]["learners"]), 1)
            self.assertEqual(len(routing["browser_routes"]["s001"]), 13)
            plan.pop("exclusive_environments")
            (bundle / "runtime.json").write_text(json.dumps(plan))
            with self.assertRaises(host.RuntimeErrorDetail):
                host.verify_bundle(bundle)
            with self.assertRaises(workshop_preflight.PreflightError):
                workshop_preflight.validate_inputs(wc.load_document(path), pilot)
