#!/usr/bin/env python3
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class GridTests(unittest.TestCase):
    def test_three_launches_produce_24_unique_fake_episodes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            actor = root / "fake_actor.py"
            actor.write_text(
                "import argparse,json\n"
                "from pathlib import Path\n"
                "p=argparse.ArgumentParser();p.add_argument('--run-root',required=True);p.add_argument('--task-id',required=True);p.add_argument('--launch-id',required=True);a,_=p.parse_known_args()\n"
                "d=Path(a.run_root)/'FakeModel'/a.task_id;d.mkdir(parents=True,exist_ok=True)\n"
                "(d/'actor_result.json').write_text(json.dumps({'task_id':a.task_id,'launch_id':a.launch_id}))\n"
            )
            spec = root / "spec.json"
            spec.write_text(json.dumps({"tasks": [
                {"task_id": f"family_{family}_seed{seed}"} for family in range(4) for seed in [11, 42]
            ]}))
            grid = Path(__file__).with_name("run_remote_actor_grid.py")
            for launch_index in range(1, 4):
                launch_id = f"launch_{launch_index:03d}"
                command = [
                    sys.executable, str(grid), "--actor", str(actor), "--spec", str(spec),
                    "--run-root", str(root / launch_id), "--model-id", "Fake/Model",
                    "--model-revision", "a" * 40, "--base-url", "http://fake/v1",
                    "--image-digest", "sha256:" + "b" * 64, "--launch-id", launch_id,
                    "--pod-id", "fake-pod",
                ]
                completed = subprocess.run(command, capture_output=True, text=True, check=False)
                self.assertEqual(completed.returncode, 0, completed.stderr)
                summary = json.loads((root / launch_id / "grid_summary.json").read_text())
                self.assertEqual(summary["actor_results"], 8)
                self.assertTrue(summary["complete_result_grid"])
                self.assertLessEqual(summary["started_at"], summary["ended_at"])
            results = list(root.glob("launch_*/*/*/actor_result.json"))
            self.assertEqual(len(results), 24)
            keys = {(json.loads(path.read_text())["launch_id"], json.loads(path.read_text())["task_id"]) for path in results}
            self.assertEqual(len(keys), 24)


if __name__ == "__main__":
    unittest.main()
