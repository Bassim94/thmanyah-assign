#!/usr/bin/env python3
"""Check that progress.json agrees with the task folders and their checklists.

Usage:
    python3 scripts/validate-progress.py

Read-only. Exit codes: 0 = consistent, 1 = problems found.
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATUSES = {"todo", "in_progress", "testing", "done"}
PRIORITIES = {"high", "medium", "low"}
CHECKBOX = re.compile(r"^- \[([ xX])\] (.+?)\s*$", re.MULTILINE)


def check_task(task):
    name, subtasks = task["id"], task["subtasks"]
    for item in (task, *subtasks):
        if item["status"] not in STATUSES:
            yield f"{item['id']}: unknown status {item['status']!r}"
    if task["priority"] not in PRIORITIES:
        yield f"{name}: unknown priority {task['priority']!r}"

    all_done = all(item["status"] == "done" for item in subtasks)
    if (task["status"] == "done") != all_done:
        yield f"{name}: task status is {task['status']!r} but does not match its subtasks"
    if task["status"] == "todo" and any(item["status"] != "todo" for item in subtasks):
        yield f"{name}: task is 'todo' but work has started on its subtasks"

    readme = ROOT / task["folder"] / "README.md"
    if not readme.is_file():
        yield f"{name}: {task['folder']}/README.md not found"
        return
    text = readme.read_text(encoding="utf-8")
    checklist = {title: mark != " " for mark, title in CHECKBOX.findall(text)}
    expected = {item["title"]: item["status"] == "done" for item in subtasks}
    for title in expected.keys() - checklist.keys():
        yield f"{name}: missing from checklist: {title}"
    for title in checklist.keys() - expected.keys():
        yield f"{name}: missing from progress.json: {title}"
    for title in expected.keys() & checklist.keys():
        if expected[title] != checklist[title]:
            yield f"{name}: checkbox does not match progress.json: {title}"


def main():
    try:
        tasks = json.loads((ROOT / "progress.json").read_text(encoding="utf-8"))["tasks"]
        problems = [problem for task in tasks for problem in check_task(task)]
        ids = [item["id"] for task in tasks for item in (task, *task["subtasks"])]
    except KeyError as error:
        problems = [f"progress.json is missing field {error}"]
    except (OSError, ValueError) as error:
        problems = [str(error)]
    else:
        problems += [f"duplicate id: {i}" for i in sorted({i for i in ids if ids.count(i) > 1})]

    if problems:
        print("\n".join(sorted(problems)), file=sys.stderr)
        return 1
    print(f"OK: {len(tasks)} tasks are consistent.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
