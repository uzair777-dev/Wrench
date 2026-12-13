"""Commit signature verification and signing-key listing for GitEngine.

Split out of GitEngine (audit F-15). Module-level names are resolved through the
``wrench.core.engine`` module at call time, so ``patch("wrench.core.engine.<name>")`` and
``monkeypatch.setattr(engine, ...)`` in tests behave exactly as they did before the split.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from wrench.core.engine import RepoHandle, SignatureStatus, SigningKey


class _SigningMixin:
    """Commit signature verification and signing-key listing for GitEngine."""

    def verify_commit_signatures(
        self,
        commit_oids: list[str],
        repo: RepoHandle | Path | str | None = None,
    ) -> dict[str, SignatureStatus]:
        """Batch verify commit/tag signatures (VP-18, FR-2.9, FR-2.10)."""
        target = repo or self.repo
        if not target:
            return {}
        repo_path = target.path if isinstance(target, _engine.RepoHandle) else Path(target)
        return _engine.signing_ops.verify_commit_signatures_batch(repo_path, commit_oids)

    def list_signing_keys(self) -> list[SigningKey]:
        """List local GPG, SSH, or X.509 keys for commit signing (FR-2.9)."""
        return _engine.signing_ops.list_available_signing_keys()


from wrench.core import engine as _engine  # noqa: E402
