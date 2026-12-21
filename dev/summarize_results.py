#!/usr/bin/env python3
"""Print/write a sanitized summary of an eval/run.py results.json.

Only task ids, scores, statuses and token totals are emitted -- never
task prompts, deliverable contents, or grader text -- so the summary is
safe to show in a public Actions log and commit to a dev branch.
Schema-tolerant: unknown/missing fields are reported as null.
"""
import argparse
import json
import pathlib
import sys

SCORE_KEYS = ("normalized_score", "score", "reward_normalized", "mean_score")
STATUS_KEYS = ("status", "outcome", "state")


def _first(d, keys):
    for k in keys:
        if isinstance(d, dict) and d.get(k) is not None:
            return d[k]
    return None


def summarize(data):
    tasks = []
    raw = data.get("tasks") or data.get("results") or data.get("per_task") or []
    if isinstance(raw, dict):
        raw = [{"task_id": k, **(v if isinstance(v, dict) else {"score": v})}
               for k, v in raw.items()]
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        tasks.append({
            "task_id": _first(item, ("task_id", "task", "id", "name")),
            "score": _first(item, SCORE_KEYS),
            "status": _first(item, STATUS_KEYS),
        })
    scores = [t["score"] for t in tasks if isinstance(t["score"], (int, float))]
    return {
        "model": _first(data, ("model", "model_api")),
        "dataset_commit": _first(data, ("dataset_commit", "tasks_commit")),
        "mean_score": (sum(scores) / len(scores)) if scores else
                      _first(data, ("mean_score", "mean", "overall_score")),
        "tasks_scored": len(scores),
        "tasks_listed": len(tasks),
        "tasks": tasks,
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("results", help="path to results.json")
    p.add_argument("--out", help="also write the summary JSON here")
    args = p.parse_args(argv)
    data = json.loads(pathlib.Path(args.results).read_text())
    summary = summarize(data if isinstance(data, dict) else {"tasks": data})
    text = json.dumps(summary, indent=2, sort_keys=True)
    print(text)
    if args.out:
        pathlib.Path(args.out).write_text(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
