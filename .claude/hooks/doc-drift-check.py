#!/usr/bin/env python3
"""Claude Code Stop hook: flag components whose code changed but whose doc/ did not.

A component is any directory containing doc/architecture.md. Looks at the uncommitted
working tree (staged, unstaged, untracked). Blocks the stop once per distinct change set,
so the agent either updates the docs or states that none are needed; it never loops.
"""

import hashlib
import json
import subprocess
import sys
from pathlib import Path


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    ).stdout


def changed_paths(repo: Path) -> list[str]:
    out = git(repo, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    entries = out.split("\0")
    paths, i = [], 0
    while i < len(entries):
        entry = entries[i]
        i += 1
        if len(entry) < 4:
            continue
        paths.append(entry[3:])
        if entry[0] in "RC":  # rename/copy: the original path follows as its own entry
            i += 1
    return paths


def is_doc(path: str) -> bool:
    parts = Path(path).parts
    return path.endswith(".md") or "doc" in parts or "docs" in parts or ".claude" in parts


def component_of(repo: Path, path: str) -> Path | None:
    for parent in (repo / path).parents:
        if (parent / "doc" / "architecture.md").is_file():
            return parent
        if parent == repo:
            return None
    return None


def main() -> int:
    payload = json.load(sys.stdin)
    if payload.get("stop_hook_active"):
        return 0
    try:
        repo = Path(git(Path(payload.get("cwd", ".")), "rev-parse", "--show-toplevel").strip())
        git_dir = Path(git(repo, "rev-parse", "--absolute-git-dir").strip())
        paths = changed_paths(repo)
    except (subprocess.CalledProcessError, FileNotFoundError):
        return 0  # not a git repo, or git unavailable: nothing to check

    code_changed: dict[Path, list[str]] = {}
    doc_touched: set[Path] = set()
    for path in paths:
        component = component_of(repo, path)
        if component is None:
            continue
        if is_doc(path):
            doc_touched.add(component)
        else:
            code_changed.setdefault(component, []).append(path)

    stale = {c: files for c, files in code_changed.items() if c not in doc_touched}
    if not stale:
        return 0

    stale_files = sorted(f for files in stale.values() for f in files)
    try:
        diff = git(repo, "diff", "HEAD", "--", *stale_files)
    except subprocess.CalledProcessError:  # no commits yet
        diff = ""
    fingerprint = hashlib.sha256((diff + "\0".join(stale_files)).encode()).hexdigest()
    ack = git_dir / "kb-drift-ack"
    if ack.is_file() and ack.read_text().strip() == fingerprint:
        return 0
    ack.write_text(fingerprint)

    lines = [
        f"- {c.relative_to(repo)}/: " + ", ".join(sorted(files)[:5]) + (" …" if len(files) > 5 else "")
        for c, files in sorted(stale.items())
    ]
    reason = (
        "Doc drift check (project-knowledge-base): code changed in these components "
        "but nothing under their doc/ or CLAUDE.md did:\n" + "\n".join(lines) + "\n"
        "Update the affected docs per the skill's Workflow B step 4 table "
        "(workflow-diagram / architecture / update-history / backlog / test-suite, "
        "contracts.md if an interface moved). If no doc change is genuinely needed "
        "(pure refactor, formatting), say so explicitly in your reply. "
        "This check will not fire again for the same change set."
    )
    print(json.dumps({"decision": "block", "reason": reason}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
