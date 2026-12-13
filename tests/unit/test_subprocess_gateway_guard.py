"""Guard (audit F-10): process-spawning call sites must stay in a known allowlist.

Git commands belong behind write_ops.run_git (hardened env, secret redaction). Anything
that spawns a process elsewhere must be listed here with a reason, so a new bypass
fails CI instead of shipping silently.
"""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "wrench"

_SPAWNERS = {"run", "Popen", "check_output", "check_call", "call", "getoutput"}

# relative path -> (max call sites, reason)
ALLOWED: dict[str, tuple[int, str]] = {
    "core/write_ops.py": (2, "the run_git / run_git_streaming gateway itself"),
    "core/read_cli_fallbacks.py": (
        3,
        "read-only git CLI fallbacks (sparse status, partial clones)",
    ),
    "core/engine.py": (1, "terminal-style raw git command runner"),
    "core/rebase_sequencer.py": (1, "interactive rebase needing custom editor env"),
    "core/signing_ops.py": (1, "gpg key listing (not git)"),
    "core/recovery/actions.py": (5, "project formatters: black / ruff / pre-commit (not git)"),
}


def _spawn_calls(tree: ast.AST) -> int:
    count = 0
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        base = node.func.value
        if isinstance(base, ast.Name) and base.id == "subprocess" and node.func.attr in _SPAWNERS:
            count += 1
        elif (
            isinstance(base, ast.Name)
            and base.id == "os"
            and node.func.attr
            in (
                "system",
                "popen",
            )
        ):
            count += 1
    return count


def test_process_spawning_stays_inside_allowlist() -> None:
    violations: list[str] = []
    for py_file in sorted(SRC.rglob("*.py")):
        rel = py_file.relative_to(SRC).as_posix()
        found = _spawn_calls(ast.parse(py_file.read_text(encoding="utf-8"), filename=rel))
        if not found:
            continue
        allowed = ALLOWED.get(rel, (0, ""))[0]
        if found > allowed:
            violations.append(f"{rel}: {found} spawn call(s), allowlist permits {allowed}")
    assert not violations, (
        "Process spawning outside the allowlist. Route git through write_ops.run_git, or "
        "add a justified entry to ALLOWED:\n" + "\n".join(violations)
    )


def test_allowlist_has_no_stale_entries() -> None:
    for rel in ALLOWED:
        assert (SRC / rel).is_file(), f"allowlist entry {rel} no longer exists"
