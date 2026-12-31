import json
import subprocess
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/review-evaluation/evaluate.py"


class ReviewEvaluationTest(unittest.TestCase):
    def test_blind_scoring_and_partial_metrics(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo = root / "repo"
            repo.mkdir()

            def git(*args):
                return subprocess.check_output(
                    ["git", "-C", str(repo), *args], text=True
                ).strip()

            git("init", "-q")
            git("config", "user.email", "test@example.com")
            git("config", "user.name", "Test")
            (repo / "file").write_text("before\n")
            git("add", "file")
            git("commit", "-qm", "base")
            base = git("rev-parse", "HEAD")
            (repo / "file").write_text("after\n")
            git("commit", "-qam", "head")
            head = git("rev-parse", "HEAD")
            case = root / "case.json"
            case.write_text(
                json.dumps(
                    {"id": "case", "base": base, "head": head, "paths": ["file"]}
                )
            )
            output = root / "plan"
            subprocess.run(
                [
                    "python3",
                    str(SCRIPT),
                    "prepare",
                    "--case",
                    str(case),
                    "--repo",
                    str(repo),
                    "--output",
                    str(output),
                    "--model",
                    "model",
                    "--budget",
                    "budget",
                    "--rounds",
                    "6",
                    "--seed",
                    "1",
                ],
                check=True,
            )
            plan = json.loads((output / "private-plan.json").read_text())
            self.assertEqual(len(plan["trials"]), 18)
            for condition in "ABD":
                self.assertEqual(
                    sorted(
                        t["position"]
                        for t in plan["trials"]
                        if t["condition"] == condition
                    ),
                    [1, 1, 2, 2, 3, 3],
                )
            answers = root / "answers"
            answers.mkdir()
            expected = {
                "A": {"improvement": False, "bug": True},
                "B": {"improvement": True, "bug": False},
                "D": {"improvement": True, "bug": True},
            }
            for trial in plan["trials"]:
                answer = {"id": trial["id"], **expected[trial["condition"]]}
                (answers / (trial["id"] + ".txt")).write_text(json.dumps(answer))
            blind = root / "blind"
            subprocess.run(
                [
                    "python3",
                    str(SCRIPT),
                    "blind",
                    "--plan",
                    str(output / "private-plan.json"),
                    "--answers",
                    str(answers),
                    "--output",
                    str(blind),
                ],
                check=True,
            )
            scores = json.loads((blind / "score-template.json").read_text())
            for score in scores:
                answer = json.loads((blind / (score["id"] + ".txt")).read_text())
                self.assertEqual(answer["id"], score["id"])
                score.update(improvement=answer["improvement"], bug=answer["bug"])
            (blind / "score-template.json").write_text(json.dumps(scores))
            metrics_path = output / "private-metrics.json"
            metrics = json.loads(metrics_path.read_text())
            for item in metrics:
                for reviewer in item["reviewers"]:
                    reviewer["seconds"] = 2
            metrics_path.write_text(json.dumps(metrics))
            report = subprocess.check_output(
                [
                    "python3",
                    str(SCRIPT),
                    "summarize",
                    "--input",
                    str(output / "private-plan.json"),
                    str(blind / "score-template.json"),
                    str(metrics_path),
                ],
                text=True,
            )
            results = json.loads(report)["totals"]
            result = results[0]
            self.assertEqual(result["improvement_with_bug_missed"], 0)
            self.assertEqual(result["bug"]["detected"], 6)
            self.assertEqual(result["tokens"], {"total": None, "measured": 0})
            self.assertEqual(result["seconds"], {"total": 12, "measured": 6})
            self.assertEqual(result["cases"], 1)
            self.assertEqual(results[1]["improvement_with_bug_missed"], 6)
            split = results[2]
            self.assertEqual(split["both_detected"], 6)
            self.assertEqual(split["seconds"], {"total": 24, "measured": 6})


if __name__ == "__main__":
    unittest.main()
