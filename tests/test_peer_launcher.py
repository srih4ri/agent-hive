import json
import os
import subprocess
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/hive-spawn/scripts"


def test_relaunch_resumes_one_assignment(tmp_path):
    env = dict(os.environ, HOME=str(tmp_path), PATH=f"{tmp_path}:{os.environ['PATH']}")
    claude = tmp_path / "claude"
    claude.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$HOME/args"\n')
    claude.chmod(0o755)
    launcher = SCRIPTS / "hive-peer"
    brief = tmp_path / "my brief.md"
    brief.touch()
    record = subprocess.check_output(
        [launcher, "prepare", "--peer", "review", "--parent", "team",
         "--cwd", tmp_path, "--brief", brief], env=env, text=True,
    ).strip()
    session = json.loads(Path(record).read_text())["session"]
    subprocess.run([launcher, "run", record], env=env, check=True)
    args = (tmp_path / "args").read_text().splitlines()
    assert args[:4] == ["--session-id", session, "--name", "review"]
    assert str(brief) in args[4]
    subprocess.run([launcher, "run", record], env=env, check=True)
    assert (tmp_path / "args").read_text().splitlines() == ["--resume", session]
