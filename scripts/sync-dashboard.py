#!/usr/bin/env python3
"""Update the progress block in README.md from progress.json.

Usage:
    python3 scripts/sync-dashboard.py            Update README.md
    python3 scripts/sync-dashboard.py --check    Report drift without writing

Exit codes: 0 = in sync or updated, 1 = drift found by --check, 2 = invalid input.
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
START = "<!-- PROGRESS:START -->"
END = "<!-- PROGRESS:END -->"
STATUSES = {
    "todo": "⚪ To Do",
    "in_progress": "🔵 In Progress",
    "testing": "🟡 Testing",
    "done": "🟢 Done",
}
BAR_WIDTH = 20


def load_progress(path):
    progress = json.loads(path.read_text(encoding="utf-8"))
    tasks, video_url = progress["tasks"], progress["demo_video_url"]
    if video_url and not re.fullmatch(r"https://[^\s<>()]+", video_url):
        raise ValueError("demo_video_url must be empty or an https:// address")
    if not tasks:
        raise ValueError("progress.json contains no tasks")
    for task in tasks:
        if not task["subtasks"]:
            raise ValueError(f"task {task['id']} has no subtasks")
        for item in (task, *task["subtasks"]):
            if item["status"] not in STATUSES:
                raise ValueError(f"{item['id']}: unknown status {item['status']!r}")
    return tasks, video_url


def count_done(subtasks):
    return sum(item["status"] == "done" for item in subtasks)


def render(tasks, video_url):
    subtasks = [item for task in tasks for item in task["subtasks"]]
    done, total = count_done(subtasks), len(subtasks)
    # Integer division keeps 100% reserved for fully completed work.
    percent = done * 100 // total
    filled = done * BAR_WIDTH // total
    bar = "█" * filled + "░" * (BAR_WIDTH - filled)

    lines = [
        f"**Overall:** `{bar}` **{percent}%** ({done} of {total} requirements done)",
        "",
        f"**Demo video:** {f'[Watch the demo]({video_url})' if video_url else 'TBD'}",
        "",
        "| Task | Status | Priority | Requirements done |",
        "|---|---|---|---|",
    ]
    for task in tasks:
        optional = " (optional)" if task.get("optional") else ""
        lines.append(
            f"| [{task['id']} - {task['title']}]({task['folder']}/){optional} "
            f"| {STATUSES[task['status']]} | {task['priority'].capitalize()} "
            f"| {count_done(task['subtasks'])} / {len(task['subtasks'])} |"
        )
    return "\n".join(lines)


def replace_block(text, block):
    if text.count(START) != 1 or text.count(END) != 1:
        raise ValueError("README.md must contain each progress marker exactly once")
    before, rest = text.split(START)
    if END not in rest:
        raise ValueError("README.md progress markers are in the wrong order")
    after = rest.split(END)[1]
    return f"{before}{START}\n{block}\n{END}{after}"


def main():
    parser = argparse.ArgumentParser(description="Sync README.md with progress.json")
    parser.add_argument("--check", action="store_true", help="report drift without writing")
    args = parser.parse_args()

    readme = ROOT / "README.md"
    try:
        current = readme.read_text(encoding="utf-8")
        updated = replace_block(current, render(*load_progress(ROOT / "progress.json")))
    except KeyError as error:
        print(f"error: progress.json is missing field {error}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    if updated == current:
        print("README.md is already in sync.")
        return 0
    if args.check:
        print("README.md is out of date; run scripts/sync-dashboard.py.", file=sys.stderr)
        return 1
    readme.write_text(updated, encoding="utf-8", newline="\n")
    print("README.md updated.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
