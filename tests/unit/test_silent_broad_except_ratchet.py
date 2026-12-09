"""Guard (audit F-09): broad `except Exception` handlers must not swallow errors silently.

The older guard only catches a literal `except Exception: pass`. This one also catches
`except Exception: return <fallback>` and similar, i.e. any broad handler that neither logs,
re-raises, nor uses the bound exception. Existing offenders are baselined per file; the
count may only go down. Fix a site (log it with logger.debug at minimum), then lower the
number here.
"""

import ast
from collections import Counter
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "wrench"

_LOG_METHODS = {"debug", "info", "warning", "error", "exception", "critical"}

# relative path -> number of tolerated silent broad handlers
BASELINE: dict[str, int] = {}


def _is_broad(handler: ast.ExceptHandler) -> bool:
    t = handler.type
    return t is None or (isinstance(t, ast.Name) and t.id in ("Exception", "BaseException"))


def _is_silent(handler: ast.ExceptHandler) -> bool:
    nodes = [x for stmt in handler.body for x in ast.walk(stmt)]
    logs = any(isinstance(x, ast.Attribute) and x.attr in _LOG_METHODS for x in nodes)
    raises = any(isinstance(x, ast.Raise) for x in nodes)
    uses_exc = bool(handler.name) and any(
        isinstance(x, ast.Name) and x.id == handler.name for x in nodes
    )
    return not (logs or raises or uses_exc)


def _count_silent() -> Counter[str]:
    counts: Counter[str] = Counter()
    for py_file in sorted(SRC.rglob("*.py")):
        rel = py_file.relative_to(SRC).as_posix()
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler) and _is_broad(node) and _is_silent(node):
                counts[rel] += 1
    return counts


def test_no_new_silent_broad_except_handlers() -> None:
    counts = _count_silent()
    grew = [
        f"{rel}: {n} silent handler(s), baseline {BASELINE.get(rel, 0)}"
        for rel, n in sorted(counts.items())
        if n > BASELINE.get(rel, 0)
    ]
    assert not grew, (
        "New silent `except Exception` handlers. Log the error (logger.debug at minimum), "
        "re-raise, or use the exception:\n" + "\n".join(grew)
    )


def test_baseline_is_ratcheted_down() -> None:
    counts = _count_silent()
    stale = [
        f"{rel}: baseline {allowed}, actual {counts.get(rel, 0)} -- lower the baseline"
        for rel, allowed in sorted(BASELINE.items())
        if counts.get(rel, 0) < allowed
    ]
    assert not stale, "Baseline is stale:\n" + "\n".join(stale)
