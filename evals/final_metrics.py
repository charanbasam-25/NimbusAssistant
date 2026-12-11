"""Metrics for fixed three-trial capability benchmarks."""

from collections import defaultdict


def trial_metrics(rows):
    tasks = defaultdict(dict)
    for row in rows:
        trials = tasks[row["id"]]
        if row["trial"] in trials:
            raise ValueError(f"Duplicate trial for {row['id']}")
        trials[row["trial"]] = row["passed"]
    if not tasks or any(trials.keys() != {1, 2, 3} for trials in tasks.values()):
        raise ValueError("Every task needs exactly trials 1, 2 and 3")
    counts = [sum(trials[index] for trials in tasks.values()) for index in (1, 2, 3)]
    all_three = sum(all(trials.values()) for trials in tasks.values())
    return {
        "tasks": len(tasks),
        "trials": 3,
        "passes_by_trial": counts,
        "pass_at_1": sum(counts) / (3 * len(tasks)),
        "pass_all_3": all_three / len(tasks),
        "tasks_passing_all_3": all_three,
    }
