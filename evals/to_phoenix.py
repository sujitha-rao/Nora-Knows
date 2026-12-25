"""Show the results of evals/run.py in Phoenix. Run: python evals/to_phoenix.py [results.json]

run.py stays the source of truth and works without this. Each suite becomes a dataset, each run an
experiment, and each case carries whether it passed and why. Phoenix must be on this computer,
because the results hold the made-up questions and Nora's answers.
"""

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import httpx
from nora.config import get_settings

HERE = Path(__file__).parent


def _question(row: dict) -> str:
    """The case in words. A few suites describe it with several fields."""
    case = row["case"]
    return case if isinstance(case, str) else json.dumps(case, ensure_ascii=False)


def verdicts(row: dict) -> list[dict]:
    """The code's check, and the AI judge's ruling when it had to look."""
    wrong = "; ".join(row["wrong"])
    found = [
        {
            "name": "code check",
            "annotator_kind": "CODE",
            "result": {
                "label": "fail" if wrong else "pass",
                "score": 0 if wrong else 1,
                "explanation": wrong or "Every check passed",
            },
        }
    ]
    if verdict := row.get("verdict"):
        ruling = verdict["ruling"]
        found.append(
            {
                "name": "AI judge",
                "annotator_kind": "LLM",
                "result": {
                    "label": ruling,
                    "score": 0 if ruling == "mistake" else 1,
                    "explanation": verdict["reason"],
                },
            }
        )
    return found


def send(phoenix: httpx.Client, suite: str, rows: list[dict], ran_at: datetime) -> str:
    """Add one suite as a dataset with an experiment. Returns the dataset's id."""

    def post(path: str, body: dict, **query) -> dict:
        """Send one thing to Phoenix, and stop at the first that it refuses."""
        reply = phoenix.post(f"/v1/{path}", json=body, params=query)
        reply.raise_for_status()
        return reply.json().get("data") or {}

    rows = sorted(rows, key=lambda row: not row["wrong"])  # failures first, so none is overlooked
    # Uploading the same questions again updates the dataset, so runs can be compared.
    dataset = post(
        "datasets/upload",
        {
            "action": "update",
            "name": f"nora {suite}",
            "description": f"The {suite} suite of evals/run.py. Every question is made up.",
            "inputs": [{"question": _question(row)} for row in rows],
            "outputs": [{} for _ in rows],
            "metadata": [{"case": n} for n in range(len(rows))],
        },
        sync=True,
    )["dataset_id"]
    examples = phoenix.get(f"/v1/datasets/{dataset}/examples").raise_for_status().json()
    ids = {e["metadata"]["case"]: e["id"] for e in examples["data"]["examples"]}
    passed = sum(not row["wrong"] for row in rows)
    experiment = post(
        f"datasets/{dataset}/experiments",
        {
            "name": f"{ran_at:%Y-%m-%d %H:%M}",
            "description": f"{passed} of {len(rows)} passed the code's checks",
        },
    )["id"]
    for n, row in enumerate(rows):
        times = {
            "start_time": ran_at.isoformat(),
            "end_time": (ran_at + timedelta(seconds=row.get("seconds") or 0)).isoformat(),
        }
        run = post(
            f"experiments/{experiment}/runs",
            {"dataset_example_id": ids[n], "output": row.get("answer"), "repetition_number": 1}
            | times,
        )["id"]
        for verdict in verdicts(row):
            post("experiment_evaluations", {"experiment_run_id": run} | verdict | times)
    return dataset


def main() -> int:
    """Send the newest results, or the file that was named."""
    named = sys.argv[1:]
    path = Path(named[0]) if named else max((HERE / "results").glob("2*.json"), default=None)
    if path is None:
        print("No results yet. Run evals/run.py first.")
        return 1
    url = httpx.URL(get_settings().trace_url)
    if url.host not in ("127.0.0.1", "localhost", "::1"):
        print("Results are only sent to Phoenix on this computer.")
        return 1
    ran_at = datetime.strptime(path.stem, "%Y%m%d-%H%M%S").astimezone()
    with httpx.Client(base_url=url.copy_with(path="/"), timeout=60) as phoenix:
        for suite, rows in json.loads(path.read_text()).items():
            if suite.startswith("_"):  # facts about the run, not cases
                continue
            print(
                f"{suite}: {url.copy_with(path=f'/datasets/{send(phoenix, suite, rows, ran_at)}')}"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
