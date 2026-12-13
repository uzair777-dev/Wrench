"""Regression tests for audit F-07: executables must be disclosed before they are run."""

from pathlib import Path

from wrench.core.recovery.actions import (
    AutoFormatAndRetryAction,
    CommitNoVerifyAction,
    RunPreCommitFixAction,
)


def _make_exe(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\nexit 0\n")
    path.chmod(0o755)


def test_autoformat_prompt_lists_repo_local_binaries(tmp_path: Path) -> None:
    black = tmp_path / ".venv" / "bin" / "black"
    ruff = tmp_path / ".venv" / "bin" / "ruff"
    _make_exe(black)
    _make_exe(ruff)

    prompt = AutoFormatAndRetryAction().confirmation_prompt(tmp_path)

    assert prompt is not None
    assert str(black) in prompt
    assert str(ruff) in prompt


def test_precommit_prompt_lists_binary(tmp_path: Path) -> None:
    hook = tmp_path / ".venv" / "bin" / "pre-commit"
    _make_exe(hook)

    prompt = RunPreCommitFixAction().confirmation_prompt(tmp_path)

    assert prompt is not None
    assert str(hook) in prompt


def test_no_prompt_when_nothing_resolves(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)
    monkeypatch.setenv("PATH", "")
    assert AutoFormatAndRetryAction().confirmation_prompt(tmp_path) is None


def test_git_only_actions_need_no_prompt(tmp_path: Path) -> None:
    assert CommitNoVerifyAction().confirmation_prompt(tmp_path) is None
