"""Minimal opt-in selector for the Rust storage backend.

Phase 1 step 6.3 pulls forward just the on/off primitive from step 7.1 so
the parity smoke pass can run behind a rollback flag. No `core/`, `ui/`,
or `forge/` call site consults this yet; the actual call-site swap remains
step 7.1's work.

`WRENCH_STORAGE_BACKEND=rust` selects Rust. Unset or any other value keeps
the Python backend (the default).
"""

from __future__ import annotations

import os

STORAGE_BACKEND_ENV_VAR = "WRENCH_STORAGE_BACKEND"
PYTHON_BACKEND = "python"
RUST_BACKEND = "rust"


def use_rust_backend() -> bool:
    """Return True only when WRENCH_STORAGE_BACKEND selects the Rust backend."""
    return os.environ.get(STORAGE_BACKEND_ENV_VAR, PYTHON_BACKEND).strip().lower() == RUST_BACKEND
