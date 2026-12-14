from __future__ import annotations

import os
import pathlib
import shutil
import subprocess

from framegate import known_red
from framegate.config import ConfigError, load_config
from framegate.replay import tool_env
from framegate.replay.sandbox import Layout, ReplayError, read_json, sh, write_json
from framegate.scaffold import SETUP_COMMIT

KEY = "setup_reused"
AUTHOR = ("-c", "user.name=framegate replay", "-c", "user.email=replay@localhost")


def _git(repo: pathlib.Path, *args: str) -> str | None:
    cmd = ["git", "-C", str(repo), "-c", "core.quotepath=off", *args]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return None if r.returncode else r.stdout.strip()


def setup_commit(old: pathlib.Path, parent: str) -> str | None:
    revs = (_git(old, "rev-list", "--reverse", "--first-parent", f"{parent}..HEAD") or "").split()
    if not revs or _git(old, "rev-parse", f"{revs[0]}^") != parent:
        return None
    last = None
    for sha in revs:
        if _git(old, "log", "-1", "--format=%s", sha) != SETUP_COMMIT:
            break
        last = sha
    return last


def learned(path: str) -> bool:
    parts = pathlib.PurePosixPath(path).parts
    spec = parts[0] == "specs" and len(parts) > 1 and not parts[1].startswith("_template")
    name = parts[-1].lower()
    return (
        spec or parts[0] == "out" or "metrics" in parts or name == "deferred.md" or "retro" in name
    )


def _names(text: str, folder: pathlib.Path) -> bool:
    flat = text.replace("\\\\", "/").replace("\\", "/").lower()
    return folder.as_posix().lower() in flat


def ready(lay: Layout) -> None:
    py = pathlib.Path(read_json(lay.run / "run.json")["python"])
    exe = tool_env.folder(py) / ("framegate.exe" if os.name == "nt" else "framegate")
    env = dict(os.environ, FRAMEGATE_UPDATE_CHECK="0")
    env["PATH"] = tool_env.path(py, env.get("PATH", ""))
    for command in ("install-tools", "doctor"):
        try:
            sh([str(exe), command], lay.sandbox, env=env)
        except ReplayError as e:
            tail = (str(e).strip().splitlines() or [""])[-1]
            raise ReplayError(
                f"the reused setup does not work here (framegate {command}): {tail}"
            ) from None


def carry_known_red(old: pathlib.Path, new: pathlib.Path) -> None:
    """The earlier run's record of the listed tests that fail on this machine."""
    try:
        src = load_config(old).out_dir / known_red.FILE
        dst = load_config(new).out_dir / known_red.FILE
    except ConfigError:
        return
    if src.is_file():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)


def apply(lay: Layout, earlier: pathlib.Path) -> str:
    old_run = earlier / "runs" / lay.name
    old = old_run / "sandbox"
    if not (old / ".git").exists():
        return f"no run of it in {earlier}"
    try:
        said = (old_run / "driver" / "setup.txt").read_text(encoding="utf-8")
        same = said == (lay.driver / "setup.txt").read_text(encoding="utf-8")
    except OSError:
        same = False
    if not same:
        return "the setup text differs from that run's"
    parent = _git(lay.sandbox, "rev-parse", "HEAD") or ""
    last = setup_commit(old, parent) if parent else None
    if last is None:
        return "that run has no setup commit on the same parent"
    if _git(old, "for-each-ref", "--format=%(refname)", "refs/heads/framegate/"):
        return "that setup keeps its files on a state branch"
    status = _git(old, "diff", "--name-status", "--no-renames", parent, last) or ""
    changes = [line.split("\t", 1) for line in status.splitlines() if "\t" in line]
    files: dict[str, bytes | None] = {}
    for kind, path in changes:
        if learned(path):
            return f"its setup commit holds {path}, which a task writes"
        if kind == "D":
            files[path] = None
            continue
        shown = subprocess.run(
            ["git", "-C", str(old), "show", f"{last}:{path}"], capture_output=True
        )
        if shown.returncode:
            return f"{path} of its setup commit cannot be read"
        if _names(shown.stdout.decode("utf-8", errors="replace"), old_run):
            return f"{path} of its setup names that run's folder"
        files[path] = shown.stdout
    if not files:
        return "its setup commit is empty"
    for path, data in files.items():
        target = lay.sandbox / path
        if data is None:
            target.unlink(missing_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
    sh(["git", "-C", lay.sandbox, "add", "-A", "--", *files])
    sh(["git", "-C", lay.sandbox, *AUTHOR, "commit", "-q", "-m", SETUP_COMMIT])
    carry_known_red(old, lay.sandbox)
    run_json = lay.run / "run.json"
    write_json(run_json, {**read_json(run_json), KEY: str(earlier)})
    return ""
