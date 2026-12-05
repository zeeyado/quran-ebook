#!/usr/bin/env python3
"""Start a run of the book workflow on GitHub, follow it, and say in plain
words how it ended.

    python scripts/ci.py practice            try the publishing itself: three
                                             books to scratch pages that are
                                             removed again (about 5 minutes)
    python scripts/ci.py test                publish the books to the test
                                             channel (about 12 minutes)
    python scripts/ci.py test --epubcheck    the same, with epubcheck on every
                                             book (about 20 minutes)
    python scripts/ci.py build               build only; nothing is published. The books are
                                             compared with the test channel as a test publish
                                             would compare them
    python scripts/ci.py status              the last runs, and the test
                                             channel as a reader sees it
    python scripts/ci.py watch [RUN]         follow a run that is going (the
                                             newest one when no number is given)
    python scripts/ci.py again [RUN]         a run failed in its publish job:
                                             repeat only that job, with the
                                             same files

What it looks at before it starts a run:
- A run builds what is ON GITHUB, not what is on this machine. When this
  branch has commits that are not pushed, it stops and says so.
- It names the branch and the commit the run will use.

It publishes nothing by itself: the workflow does, and only to the test
channel or to scratch pages. A release is made by a version tag, never by
this script.

Stdlib and the gh command only.
"""

from __future__ import annotations

import argparse
import calendar
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = "release.yml"


def sh(args: list[str], check: bool = True) -> str:
    proc = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
    if check and proc.returncode != 0:
        sys.exit(f"{' '.join(args[:4])} ... failed:\n{proc.stderr.strip()}")
    return proc.stdout.strip()


def gh_json(args: list[str]):
    out = sh(["gh", *args])
    return json.loads(out) if out else None


def minutes(seconds: float) -> str:
    seconds = int(seconds)
    return f"{seconds // 60} min {seconds % 60:02d} s" if seconds >= 60 else f"{seconds} s"


def stamp(text: str) -> float:
    return calendar.timegm(time.strptime(text, "%Y-%m-%dT%H:%M:%SZ"))


# ---------------------------------------------------------------------
# before a run: what is on GitHub?
# ---------------------------------------------------------------------

def branch_state(branch: str | None) -> tuple[str, str]:
    """(branch, the commit on GitHub). Stops when this machine is ahead."""
    branch = branch or sh(["git", "rev-parse", "--abbrev-ref", "HEAD"])
    if branch == "HEAD":
        sys.exit("This checkout is on no branch. Name one: --branch dev")
    sh(["git", "fetch", "--quiet", "origin", branch])
    remote = sh(["git", "rev-parse", f"origin/{branch}"])
    here = sh(["git", "rev-parse", branch], check=False)
    ahead = sh(["git", "rev-list", "--count", f"origin/{branch}..{branch}"], check=False) or "0"
    behind = sh(["git", "rev-list", "--count", f"{branch}..origin/{branch}"], check=False) or "0"
    if here and int(ahead) > 0:
        print(f"STOP. The branch {branch} has {ahead} commit(s) on this machine "
              f"that are not on GitHub:")
        print(sh(["git", "log", "--oneline", f"origin/{branch}..{branch}"]))
        print(f"\nA run builds what is on GitHub. Push first, then run this again:")
        print(f"\n    git push origin {branch}\n")
        sys.exit(1)
    if int(behind) > 0:
        print(f"Note: GitHub's {branch} is {behind} commit(s) ahead of this machine. "
              f"The run uses GitHub's.")
    dirty = sh(["git", "status", "--porcelain", "--untracked-files=no"], check=False)
    if dirty:
        print("Note: there are changes here that are not committed. The run does "
              "not include them.")
    return branch, remote


# ---------------------------------------------------------------------
# a run: start, follow, sum up
# ---------------------------------------------------------------------

def start(branch: str, fields: dict[str, str]) -> int:
    before = {r["databaseId"] for r in gh_json(
        ["run", "list", "--workflow", WORKFLOW, "--limit", "20", "--json", "databaseId"]) or []}
    args = ["gh", "workflow", "run", WORKFLOW, "--ref", branch]
    for key, value in fields.items():
        args += ["-f", f"{key}={value}"]
    sh(args)
    for _ in range(30):
        time.sleep(3)
        for run in gh_json(["run", "list", "--workflow", WORKFLOW, "--branch", branch,
                            "--limit", "5", "--json", "databaseId,event"]) or []:
            if run["databaseId"] not in before and run["event"] == "workflow_dispatch":
                return run["databaseId"]
    sys.exit("The run was asked for, but GitHub does not list it yet. Look with: "
             "python scripts/ci.py status")


def job_line(job: dict) -> str:
    state = job["conclusion"] or job["status"]
    words = {"success": "passed", "failure": "FAILED", "skipped": "not needed",
             "cancelled": "cancelled", "in_progress": "running", "queued": "waiting",
             "pending": "waiting", "waiting": "waiting"}.get(state, state)
    took = ""
    if job.get("conclusion") in ("success", "failure") and job.get("startedAt") and job.get("completedAt"):
        took = f" ({minutes(stamp(job['completedAt']) - stamp(job['startedAt']))})"
    return f"{words}{took}"


def follow(run_id: int) -> int:
    seen: dict[str, str] = {}
    first = True
    while True:
        run = gh_json(["run", "view", str(run_id), "--json",
                       "status,conclusion,displayTitle,url,jobs,createdAt,startedAt,updatedAt"])
        if first:
            print(f"Run {run_id}: {run['displayTitle']}")
            print(f"  {run['url']}\n")
            first = False
        # the eight epubcheck machines as one line
        groups: dict[str, list[dict]] = {}
        for job in run["jobs"]:
            groups.setdefault(job["name"].split(" (")[0], []).append(job)
        for name, jobs in groups.items():
            if len(jobs) == 1:
                line = job_line(jobs[0])
            else:
                done = [j for j in jobs if j["conclusion"]]
                failed = [j for j in jobs if j["conclusion"] == "failure"]
                if len(done) < len(jobs):
                    line = f"{len(jobs)} machines, {len(done)} done"
                else:
                    line = "FAILED on %d of %d machines" % (len(failed), len(jobs)) if failed \
                        else f"passed on all {len(jobs)} machines"
            if seen.get(name) != line:
                seen[name] = line
                print(f"  {time.strftime('%H:%M:%S')}  {name:<10} {line}", flush=True)
        if run["status"] == "completed":
            break
        time.sleep(15)

    # startedAt: when this attempt began (a repeated job is a new attempt).
    took = minutes(stamp(run["updatedAt"]) - stamp(run.get("startedAt") or run["createdAt"]))
    print()
    if run["conclusion"] == "success":
        print(f"RESULT: passed, in {took}.")
        said = what_the_run_said(run_id, run["jobs"])
        if said:
            print("\nWhat it did, in its own words:")
            print(said)
        return 0
    print(f"RESULT: {run['conclusion'].upper()} after {took}.")
    for job in run["jobs"]:
        if job["conclusion"] == "failure":
            step = next((s["name"] for s in job.get("steps", []) if s["conclusion"] == "failure"), "?")
            print(f"  The job '{job['name']}' failed in its step: {step}")
    said = what_the_run_said(run_id, run["jobs"])
    if said:
        print("\nWhat it did before that, in its own words:")
        print(said)
    log = subprocess.run(["gh", "run", "view", str(run_id), "--log-failed"],
                         cwd=ROOT, capture_output=True, text=True).stdout.splitlines()
    if log:
        print("\nThe last lines of the step that failed:")
        for line in log[-25:]:
            print("  " + line.split("\t", 2)[-1][29:] if "\t" in line else "  " + line)
    names = [j["name"] for j in run["jobs"] if j["conclusion"] == "failure"]
    if names == ["publish"]:
        print(f"\nOnly the publish job failed. The built books are kept. To repeat "
              f"only that job, with the same files:\n\n    python scripts/ci.py again {run_id}\n")
    return 1


# The build job's step whose plain lines are shown too: which books kept
# their published file (and so their version), and which changed.
KEEP_STEP = "Keep the published file of a book that did not change"


def what_the_run_said(run_id: int, jobs: list[dict]) -> str:
    """The plain lines that the scripts of a run print (### and - lines):
    the build job's step that keeps unchanged books, then the publish job."""
    out = []
    for job in jobs:
        if job["name"] not in ("build", "publish") or not job.get("databaseId"):
            continue
        log = subprocess.run(["gh", "run", "view", str(run_id), "--job", str(job["databaseId"]), "--log"],
                             cwd=ROOT, capture_output=True, text=True).stdout
        for line in log.splitlines():
            parts = line.split("\t", 2)
            if len(parts) == 3 and parts[1] == "Take the built files":
                continue   # that step's own list of files also starts with "- "
            if job["name"] == "build" and not (len(parts) == 3 and parts[1] == KEEP_STEP):
                continue   # of the build job only that one step
            text = parts[-1]
            text = text[29:] if len(text) > 29 and text[4] == "-" and text[27] == "Z" else text
            if text.startswith(("### ", "- ", "  - ")):
                out.append("  " + text.replace("**", ""))
    return "\n".join(out)


def newest_run() -> int:
    runs = gh_json(["run", "list", "--workflow", WORKFLOW, "--limit", "1", "--json", "databaseId"])
    if not runs:
        sys.exit("GitHub lists no run of the workflow.")
    return runs[0]["databaseId"]


# ---------------------------------------------------------------------
# commands
# ---------------------------------------------------------------------

def cmd_start(args, fields: dict[str, str], what: str) -> int:
    branch, commit = branch_state(args.branch)
    print(f"{what}\n  from the branch {branch} as it is on GitHub (commit {commit[:7]})\n")
    run_id = start(branch, fields)
    return follow(run_id)


def cmd_status(args) -> int:
    print("The last runs:")
    for run in gh_json(["run", "list", "--workflow", WORKFLOW, "--limit", "8", "--json",
                        "databaseId,displayTitle,status,conclusion,createdAt,headBranch"]) or []:
        state = {"success": "passed", "failure": "FAILED"}.get(run["conclusion"] or "", run["conclusion"] or run["status"])
        when = time.strftime("%d %b %H:%M", time.localtime(stamp(run["createdAt"])))
        print(f"  {when}  {state:<9} {run['displayTitle']}  ({run['databaseId']})")
    print("\nThe test channel, asked from the outside (about a minute):", flush=True)
    check = [sys.executable, str(ROOT / "scripts" / "check_channel.py"), "--channel", "test",
             "--plugin-files-if-any", "--wait", "20"]
    if not args.full:
        check += ["--no-feeds", "--sample", "1"]
    return subprocess.run(check, cwd=ROOT).returncode


def cmd_again(args) -> int:
    run_id = args.run or newest_run()
    sh(["gh", "run", "rerun", str(run_id), "--failed"])
    print(f"Run {run_id}: only what failed is repeated, with the same built files.\n")
    time.sleep(8)
    return follow(run_id)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0],
                                 epilog="The whole text: the top of this file.")
    sub = ap.add_subparsers(dest="command", required=True)
    for name in ("practice", "test", "build"):
        p = sub.add_parser(name)
        p.add_argument("--branch", help="the branch on GitHub to build (default: the one checked out here)")
        if name == "test":
            p.add_argument("--epubcheck", action="store_true", help="also run epubcheck on every book")
    p = sub.add_parser("status")
    p.add_argument("--full", action="store_true", help="also read every feed (a minute more)")
    p = sub.add_parser("watch")
    p.add_argument("run", nargs="?", type=int)
    p = sub.add_parser("again")
    p.add_argument("run", nargs="?", type=int)
    args = ap.parse_args()

    if args.command == "practice":
        code = cmd_start(args, {"publish": "practice"},
                         "A practice run: three books to scratch pages, every publishing step, removed again.")
    elif args.command == "test":
        fields = {"publish": "test"}
        if args.epubcheck:
            fields["epubcheck"] = "true"
        code = cmd_start(args, fields,
                         "A test publish: the books of the release set to the test channel"
                         + (", with epubcheck on every book." if args.epubcheck else "."))
    elif args.command == "build":
        code = cmd_start(args, {}, "A build only: nothing is published. The books are compared with the "
                         "test channel as a test publish would compare them, and kept on the "
                         "run's page (also when the comparison stops the run).")
    elif args.command == "status":
        code = cmd_status(args)
    elif args.command == "watch":
        code = follow(args.run or newest_run())
    else:
        code = cmd_again(args)
    sys.exit(code)


if __name__ == "__main__":
    main()
