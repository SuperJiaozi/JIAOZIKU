"""P0 tests: init command, setup shell presence, settle->confirm->inject closure.

The memory loop must actually turn: settle proposes -> human confirms (confirm)
writes into medium -> a later task's retrieve injects that conclusion back.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib" / "python"))

from zhixu import commands, timeline, workspace
from zhixu_memory import memory, memory_policy
from zhixu_memory.memory import read_memory
from zhixu_memory.workspace import initialize_workspace


def _mkroot() -> Path:
    d = Path(tempfile.mkdtemp())
    initialize_workspace(d)
    return d


class InitCommandTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "proj"
        self.root.mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def test_init_creates_workspace_and_injects(self):
        r = commands.init(project_root=self.root)
        self.assertTrue(r["ok"])
        self.assertTrue((self.root / ".zhixu/workspace").exists())
        self.assertTrue((self.root / ".opencode/skills/zhixu-orchestrate/SKILL.md").exists())

    def test_init_missing_dir_fails(self):
        r = commands.init(project_root=self.root / "nope")
        self.assertFalse(r["ok"])


class ConfirmWriteTests(unittest.TestCase):
    def setUp(self):
        self.root = _mkroot()

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_confirm_project_scope_writes(self):
        r = commands.confirm("项目统一用 FastAPI", scope="project",
                             project="demo", evidence="seen in all modules",
                             root=self.root)
        self.assertTrue(r["ok"])
        got = read_memory(self.root, "memory://project/demo/medium")
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["source"].get("project"), "demo")
        self.assertEqual(got[0]["evidence"], ["seen in all modules"])
        self.assertEqual(got[0]["status"], "verified")

    def test_confirm_requires_scope_fields(self):
        r = commands.confirm("x", scope="project", root=self.root)
        self.assertFalse(r["ok"])

    def test_memory_loop_turns(self):
        # settle proposes -> confirm writes -> next task retrieve injects it
        t = commands.task("first task on topic demo-x", project="proj-demo", root=self.root)
        settled = commands.settle(t["task_id"], status="success", output="done",
                                  candidates=[{"text": "demo-x 结论：用 FastAPI",
                                               "scope": "project"}],
                                  root=self.root)
        candidate_id = settled["suggestions"][0]["candidate_id"]
        approval = dict(scope="project", task_id=t["task_id"],
                        candidate_id=candidate_id, root=self.root)
        self.assertFalse(commands.confirm(None, **approval)["ok"])
        self.assertFalse(commands.confirm("changed", evidence="test:api", **approval)["ok"])
        first = commands.confirm(None, evidence="test:api", **approval)
        second = commands.confirm(None, evidence="test:api", **approval)
        self.assertTrue(first["ok"], first)
        self.assertEqual(first["item"]["id"], second["item"]["id"])
        self.assertEqual(len(read_memory(self.root, first["uri"])), 1)
        # a later task on same project retrieves it
        r2 = commands.task("继续 demo-x", project="proj-demo", root=self.root)
        summaries = " ".join(s["summary"] for s in r2["memory"]["summary"])
        self.assertIn("FastAPI", summaries)


class MemoryConsistencyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_sop_topic_round_trip_and_stored_project(self):
        commands.init(project_root=self.root, project_name="default")
        topic = "001-demo"
        topic_uri = f"memory://task/{topic}/medium"
        memory_policy.write_entry(self.root, topic_uri, "SOP task goal", task_id=topic)
        task = commands.task("Run the project checks", project="explicit",
                             topic=topic, root=self.root)
        self.assertEqual(task["task_id"], topic)
        self.assertEqual(task["memory"]["summary"][0]["summary"], "SOP task goal")
        self.assertFalse(commands.task("redo", topic=topic, root=self.root)["ok"])
        short = "memory://session/stage/short"
        memory_policy.write_entry(self.root, short, "checks ran", task_id=topic)
        memory_policy.request_promote(
            self.root, short, "medium", confirmed=True,
            evidence=["test:checks"], distilled="All project checks passed")
        resumed = commands.task("resume", resume=topic, session="second", root=self.root)
        self.assertIn("memory://project/explicit/medium", resumed["memory"]["uris"])
        self.assertNotIn("memory://project/default/medium", resumed["memory"]["uris"])
        self.assertIn("All project checks passed",
                      [entry["summary"] for entry in resumed["context"]["memory_summary"]])

    def test_random_task_reads_legacy_alias_and_promotes_to_canonical_uri(self):
        opened = commands.task("original", root=self.root)
        task_id = opened["task_id"]
        alias = f"memory://task/{task_id}/medium"
        memory_policy.write_entry(self.root, alias, "legacy topic memory", task_id=task_id)
        short = "memory://session/stage/short"
        memory_policy.write_entry(self.root, short, "raw note", task_id=task_id)
        promoted = memory_policy.request_promote(
            self.root, short, "medium", confirmed=True,
            evidence=["test:task"], distilled="new topic memory")
        self.assertEqual(promoted["uri"], f"memory://task/{task_id[5:]}/medium")
        resumed = commands.task("resume", resume=task_id, root=self.root)
        self.assertEqual({item["summary"] for item in resumed["memory"]["summary"]},
                         {"legacy topic memory", "new topic memory"})

    def test_legacy_generated_plan_restores_its_project(self):
        commands.init(project_root=self.root, project_name="current-default")
        task_id = "task-12345678"
        workspace.write_plan(self.root, task_id, {"title": "legacy-project", "goal": "continue"})
        resumed = commands.task("resume", resume=task_id, root=self.root)
        self.assertTrue(resumed["ok"], resumed)
        self.assertIn("memory://project/legacy-project/medium", resumed["memory"]["uris"])

    def test_unicode_project_can_confirm_and_retrieve(self):
        project = self.root / "中文 项目"
        project.mkdir()
        self.assertTrue(commands.init(project_root=project)["ok"])
        confirmed = commands.confirm("project result", scope="project",
                                     evidence="test:unicode", root=project)
        self.assertTrue(confirmed["ok"], confirmed)
        task = commands.task("continue", root=project)
        self.assertTrue(task["ok"], task)
        self.assertEqual(task["memory"]["summary"][0]["uri"], confirmed["uri"])

    def test_short_cannot_skip_medium_and_promotion_can_retry(self):
        uri = "memory://session/stage/short"
        memory_policy.write_entry(self.root, uri, "unrelated", task_id="task-scope")
        entry = memory_policy.write_entry(
            self.root, uri, "raw", source={"project": "P"}, task_id="task-scope")
        memory_policy.request_verify(self.root, uri, evidence=["test:raw"])
        with self.assertRaisesRegex(memory_policy.MemoryPolicyError, "WRONG_SOURCE_TIER"):
            memory_policy.request_promote(self.root, uri, "long", confirmed=True)

        save = memory._save_entries

        def fail_source_cleanup(path, entries):
            if path == memory.memory_path(self.root, uri):
                raise OSError("simulated source cleanup failure")
            save(path, entries)

        args = dict(confirmed=True, distilled="verified conclusion")
        with patch.object(memory, "_save_entries", side_effect=fail_source_cleanup):
            with self.assertRaisesRegex(OSError, "simulated source cleanup failure"):
                memory_policy.request_promote(self.root, uri, "medium", **args)
        medium_uri = "memory://task/scope/medium"
        self.assertEqual(read_memory(self.root, medium_uri)[0]["content"], "verified conclusion")
        promoted = memory_policy.request_promote(self.root, uri, "medium", **args)
        self.assertEqual(promoted["id"], entry["id"])
        self.assertEqual(promoted["evidence"], ["test:raw"])
        self.assertEqual(len(read_memory(self.root, medium_uri)), 1)
        self.assertEqual([item["content"] for item in read_memory(self.root, uri)], ["unrelated"])

    def test_concurrent_cli_writers_keep_every_entry(self):
        uri = "memory://session/parallel/short"
        env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
        env["PYTHONPATH"] = os.pathsep.join(
            [str(ROOT / "lib" / "python"), env.get("PYTHONPATH", "")])

        def append(index):
            return subprocess.run(
                [sys.executable, "-m", "zhixu_memory", "memory", "add",
                 uri, "--task", "parallel", "--conclusion", str(index)],
                cwd=self.root, env=env, capture_output=True, text=True,
                encoding="utf-8", timeout=25, check=False)

        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(append, range(8)))
        for result in results:
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual({entry["content"] for entry in read_memory(self.root, uri)},
                         {str(index) for index in range(8)})

    def test_same_timestamp_checkpoints_are_distinct(self):
        task = commands.task("save a checkpoint", root=self.root)
        from zhixu_memory import timeline as memory_timeline

        timestamp = datetime(2026, 11, 26, tzinfo=timezone.utc)
        with patch.object(timeline, "datetime") as task_clock, \
                patch.object(memory_timeline, "datetime") as memory_clock:
            task_clock.now.return_value = timestamp
            memory_clock.now.return_value = timestamp
            first = timeline.checkpoint(self.root, task["task_id"], label="第一阶段")
            second = timeline.checkpoint(self.root, task["task_id"], label="第二阶段")
        self.assertNotEqual(first["id"], second["id"])
        self.assertTrue(first["memory_node"])
        self.assertTrue(second["memory_node"])
        self.assertNotEqual(first["memory_node"], second["memory_node"])


if __name__ == "__main__":
    unittest.main()
