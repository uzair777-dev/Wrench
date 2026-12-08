"""First push of a branch with no upstream must set it (--set-upstream)."""

import subprocess

from wrench.core import write_ops


def _git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def _make_repo(tmp_path):
    remote = tmp_path / "remote.git"
    remote.mkdir()
    _git(remote, "init", "--bare", "-b", "main")
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-b", "main")
    _git(work, "config", "user.email", "t@example.com")
    _git(work, "config", "user.name", "t")
    _git(work, "config", "commit.gpgsign", "false")
    _git(work, "commit", "--allow-empty", "-m", "init")
    _git(work, "remote", "add", "origin", str(remote))
    return work


def _config(work, key):
    res = subprocess.run(["git", "config", "--get", key], cwd=work, capture_output=True, text=True)
    return res.stdout.strip() if res.returncode == 0 else None


def test_first_push_sets_upstream(tmp_path):
    work = _make_repo(tmp_path)
    assert not write_ops._branch_has_upstream(work, "main")
    write_ops.push(work, "origin", "main")
    assert _config(work, "branch.main.remote") == "origin"
    assert write_ops._branch_has_upstream(work, "main")


def test_branch_name_with_bangs_sets_upstream(tmp_path):
    work = _make_repo(tmp_path)
    _git(work, "checkout", "-b", "feat!!!!")
    write_ops.push(work, "origin", "feat!!!!")
    assert _config(work, "branch.feat!!!!.remote") == "origin"


def test_existing_upstream_is_left_alone(tmp_path):
    work = _make_repo(tmp_path)
    write_ops.push(work, "origin", "main")
    _git(work, "commit", "--allow-empty", "-m", "second")
    write_ops.push(work, "origin", "main")
    assert _config(work, "branch.main.remote") == "origin"


def test_refspec_push_does_not_set_upstream(tmp_path):
    work = _make_repo(tmp_path)
    write_ops.push(work, "origin", "main:other")
    assert _config(work, "branch.main.remote") is None
