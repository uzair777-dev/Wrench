"""Git progress parsing and error classification for write operations.

Split out of write_ops.py (audit F-15); write_ops re-exports every name moved here.
"""

from __future__ import annotations

import re

from .exceptions import (
    AuthFailedError,
    AuthRequiredError,
    FileTooLargeRejectedError,
    GitCommandError,
    GitNetworkTransferError,
    MergeRequiredError,
    ProtectedBranchRejectedError,
    PushRejectedError,
    RepoPermissionDeniedError,
    SecretScanningRejectedError,
    SignedCommitsRequiredError,
    WorkflowScopeRequiredError,
)
from .git_credential_helper import _host_of
from .models import ProgressEvent
from .security_sanitizer import redact_secrets

# ── Progress-type matrix (Phase 4.6) ────────────────────────────────────
# Surface                  | Type          | Source
# ─────────────────────────┼───────────────┼─────────────────────────────
# Clone/Push/Pull/Fetch    | determinate   | existing "stage: NN%" parse
# Rebase (n/m)             | determinate   | NEW: Rebasing (n/m)
# LFS pull/push            | determinate   | NEW: Git LFS: (N of M files)
# Submodule init/update    | countable     | NEW: per-submodule callback (Phase 5 wires)
# Discovery scan           | countable     | existing "Found N..." — unchanged
# Backup/open/switch/snap  | indeterminate | spinner + rotating line; no bar
#
_PROGRESS_RE = re.compile(r"^([\w ]+?):\s+(\d+)%(?:\s*\(\d+/\d+\))?")


_REBASE_RE = re.compile(r"^Rebasing\s+\((\d+)/(\d+)\)")


_LFS_RE = re.compile(r"^Git LFS:\s+\((\d+)\s+of\s+(\d+)\s+files?\)")


def _parse_progress(line: str) -> tuple[int, str] | None:
    """Parse git sideband progress lines.

    Captures (percent, stage) e.g. (12, "Counting objects").
    Returns None if line does not match.
    Percent is a real fraction — never estimated, never faked.
    """
    s = line.strip()
    # Sideband progress arrives wrapped in "remote: " — strip it before parsing percentages.
    if s.startswith("remote:"):
        s = s[len("remote:") :].strip()

    # 1. Rebase fraction: Rebasing (3/10) -> (30, "Rebasing")
    m = _REBASE_RE.match(s)
    if m:
        current, total = int(m.group(1)), int(m.group(2))
        pct = (current * 100) // total if total > 0 else 0
        return (pct, "Rebasing")

    # 2. LFS fraction: Git LFS: (5 of 20 files) -> (25, "Git LFS")
    m = _LFS_RE.match(s)
    if m:
        current, total = int(m.group(1)), int(m.group(2))
        pct = (current * 100) // total if total > 0 else 0
        return (pct, "Git LFS")

    # 3. Standard stage: NN% pattern (existing — clone/push/pull/fetch)
    m = _PROGRESS_RE.match(s)
    if not m:
        return None
    stage = m.group(1).strip()
    pct = int(m.group(2))
    return (pct, stage)


_FULL_GIT_PROGRESS_RE = re.compile(
    r"^(?:remote:\s*)?(?P<stage>[\w /,-]+?):\s+(?P<pct>\d+)%"
    r"(?:\s*\((?P<cur>\d+)/(?P<tot>\d+)\))?"
    r"(?:,\s*(?P<bytes>[\d.]+\s*[KMGTP]?i?B)\s*\|\s*(?P<rate>[\d.]+\s*[KMGTP]?i?B/s))?"
)
_COUNTABLE_RES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Rebasing", re.compile(r"^Rebasing\s*\((\d+)/(\d+)\)")),
    ("Git LFS", re.compile(r"^Git LFS:\s*\((\d+)\s+of\s+(\d+)\s+files?\)")),
    ("Cherry-picking", re.compile(r"^Cherry-picking\s*\((\d+)/(\d+)\)")),
    ("Reverting", re.compile(r"^Reverting\s*\((\d+)/(\d+)\)")),
    ("Submodule", re.compile(r"^Submodule\s*\((\d+)/(\d+)\)")),
    (
        "Incremental push batch",
        re.compile(r"^(?:Pushing batch|Incremental push batch)\s*\((\d+)/(\d+)\)"),
    ),
)
_DOWNLOAD_PHASES: dict[str, tuple[int, int]] = {
    # Git reports every transfer phase on its own 0..100% scale. Without these lo/hi weights his
    # bar snaps from 100% back to 0% four damn times per clone and looks broken while it's flying.
    "Enumerating objects": (0, 10),
    "Counting objects": (0, 10),
    "Compressing objects": (10, 20),
    "Receiving objects": (20, 75),
    "Resolving deltas": (75, 92),
    "Updating files": (92, 100),
    "Checking out files": (92, 100),
}
_UPLOAD_PHASES: dict[str, tuple[int, int]] = {
    "Enumerating objects": (0, 15),
    "Counting objects": (0, 15),
    "Delta compression": (15, 35),
    "Compressing objects": (15, 35),
    "Writing objects": (35, 88),
    "Resolving deltas": (88, 100),
    "Unpacking objects": (88, 100),
}


def _phase_weighted_percent(stage: str, phase_pct: int, op_kind: str) -> int:
    phases = _UPLOAD_PHASES if op_kind == "upload" else _DOWNLOAD_PHASES
    lo, hi = phases.get(stage, (0, 100))
    return lo + (max(0, min(100, phase_pct)) * (hi - lo)) // 100


def parse_git_progress_event(line: str, *, op_kind: str = "transfer") -> ProgressEvent | None:
    """Parse a full Git sideband line into a phase-weighted ProgressEvent."""
    s = line.strip()
    if not s:
        return None
    clean = s[len("remote:") :].strip() if s.startswith("remote:") else s
    for name, rx in _COUNTABLE_RES:
        m = rx.match(clean)
        if m:
            cur, tot = int(m.group(1)), int(m.group(2))
            pct = (cur * 100) // tot if tot > 0 else 0
            return ProgressEvent(
                overall_percent=pct,
                phase_percent=pct,
                phase_name=name,
                current_count=cur,
                total_count=tot,
                raw_line=redact_secrets(s),
                is_determinate=True,
            )
    m = _FULL_GIT_PROGRESS_RE.match(s) or _FULL_GIT_PROGRESS_RE.match(clean)
    if m:
        stage = m.group("stage").strip()
        pct = int(m.group("pct"))
        cur = int(m.group("cur")) if m.group("cur") else None
        tot = int(m.group("tot")) if m.group("tot") else None
        overall = _phase_weighted_percent(stage, pct, op_kind)
        return ProgressEvent(
            overall_percent=overall,
            phase_percent=pct,
            phase_name=stage,
            current_count=cur,
            total_count=tot,
            transfer_bytes=(m.group("bytes") or "").strip(),
            transfer_rate=(m.group("rate") or "").strip(),
            raw_line=redact_secrets(s),
            is_determinate=True,
        )
    return ProgressEvent(
        overall_percent=-1,
        phase_percent=-1,
        phase_name="",
        raw_line=redact_secrets(s),
        is_determinate=False,
    )


def _classify_git_error(
    args: list[str],
    returncode: int,
    stderr: str,
    remote_url: str | None = None,
) -> Exception:
    """Classify non-zero git CLI exit into specific domain exceptions."""
    is_push = "push" in args
    is_pull = "pull" in args

    # --- Push-specific classification (order matters: specific before generic) ---
    # i hate you github — every GH00x rejection ALSO prints "[remote rejected]", so specific
    # server/RPC checks MUST run before the generic "rejected" catch-all at step 8.

    # 1. GitHub Actions Workflow scope required
    if is_push and (
        "without `workflow` scope" in stderr
        or "without 'workflow' scope" in stderr
        or (
            "workflow" in stderr.lower()
            and "scope" in stderr.lower()
            and "refusing" in stderr.lower()
        )
    ):
        return WorkflowScopeRequiredError(args, returncode, stderr)

    # 2. Secret Scanning Push Protection (GH007)
    if is_push and ("GH007" in stderr or "reveal a private secret" in stderr.lower()):
        sec_type_match = re.search(r"Secret type:\s*([^\r\n]+)", stderr)
        file_loc_match = re.search(r"File:\s*([^\r\n]+)", stderr)
        unblock_match = re.search(
            r"(https://github\.com/[^\s]+/secret-scanning/unblock-secret/[^\s\)]+)",
            stderr,
        )
        return SecretScanningRejectedError(
            args,
            returncode,
            stderr,
            secret_type=sec_type_match.group(1).strip() if sec_type_match else None,
            file_location=file_loc_match.group(1).strip() if file_loc_match else None,
            unblock_url=unblock_match.group(1).strip() if unblock_match else None,
        )

    # 3. Protected Branch / Rulesets (GH006)
    if is_push and (
        "GH006" in stderr
        or "protected branch" in stderr.lower()
        or "changes must be made through a pull request" in stderr.lower()
    ):
        branch_match = re.search(r"! \[remote rejected\]\s+([^\s]+)\s*->\s*([^\s\(\)]+)", stderr)
        reason_match = re.search(
            r"(?:remote:\s*)([^\r\n]*(?:pull request|review)[^\r\n]*)",
            stderr,
            re.IGNORECASE,
        ) or re.search(
            r"(?:remote:\s*)([^\r\n]*(?:protected branch)[^\r\n]*)",
            stderr,
            re.IGNORECASE,
        )
        target_branch = branch_match.group(2) if branch_match else None
        reason_text = (
            reason_match.group(1).strip() if reason_match else "Protected branch update failed"
        )
        return ProtectedBranchRejectedError(
            args,
            returncode,
            stderr,
            branch_name=target_branch,
            reason=reason_text,
        )

    # 4. Large Files Quota (GH001)
    if is_push and ("GH001" in stderr or "large files detected" in stderr.lower()):
        file_match = re.search(
            r"File\s+([^\s]+)\s+is\s+(\d+(?:\.\d+)?)\s*MB;"
            r"\s*this exceeds GitHub's file size limit of\s+(\d+(?:\.\d+)?)\s*MB",
            stderr,
        )
        fname = file_match.group(1) if file_match else None
        fsize = float(file_match.group(2)) if file_match else None
        flimit = float(file_match.group(3)) if file_match else 100.0
        return FileTooLargeRejectedError(
            args,
            returncode,
            stderr,
            filename=fname,
            filesize_mb=fsize,
            limit_mb=flimit,
        )

    # 5. Signed Commits Required (GH008)
    if is_push and (
        "GH008" in stderr
        or "requires signed commits" in stderr.lower()
        or "no valid signature" in stderr.lower()
    ):
        return SignedCommitsRequiredError(args, returncode, stderr)

    # 6. Repository Permission Denied (push-specific 403)
    if is_push and (
        ("permission to" in stderr.lower() and "denied to" in stderr.lower())
        or "write access to repository not granted" in stderr.lower()
    ):
        return RepoPermissionDeniedError(args, returncode, stderr)

    # 7. Network / RPC / Timeout / Protocol failures during push
    if is_push and (
        "RPC failed" in stderr
        or "HTTP 408" in stderr
        or "HTTP 413" in stderr
        or "HTTP 502" in stderr
        or "HTTP 503" in stderr
        or "HTTP 504" in stderr
        or "HTTP 524" in stderr
        or "curl 22" in stderr
        or "curl 28" in stderr
        or "curl 35" in stderr
        or "curl 92" in stderr
        or "curl 56" in stderr
        or "curl 18" in stderr
        or "curl 55" in stderr
        or "Operation timed out" in stderr
        or "Connection timed out" in stderr
        or ("send-pack: unexpected disconnect" in stderr and "hung up unexpectedly" in stderr)
    ):
        payload_mb: float | None = None
        size_match = re.search(r"Writing objects:.*,\s*([\d\.]+)\s*(KiB|MiB|GiB|B)", stderr)
        if size_match:
            val = float(size_match.group(1))
            unit = size_match.group(2)
            if unit == "B":
                payload_mb = val / (1024.0 * 1024.0)
            elif unit == "KiB":
                payload_mb = val / 1024.0
            elif unit == "MiB":
                payload_mb = val
            elif unit == "GiB":
                payload_mb = val * 1024.0

        status_code: int | None = None
        status_match = re.search(r"HTTP\s+(\d{3})", stderr)
        if status_match:
            status_code = int(status_match.group(1))

        curl_code: int | None = None
        curl_match = re.search(r"curl\s+(\d+)", stderr)
        if curl_match:
            curl_code = int(curl_match.group(1))

        # curl 22 just means "HTTP >= 400", NOT a timeout — only treat it as one when
        # 408/504/524 actually shows up in stderr instead of blaming slow networks for 403s.
        is_timeout_err = (
            status_code in (408, 504, 524)
            or (curl_code == 28)
            or (curl_code == 22 and any(c in stderr for c in ("408", "504", "524")))
            or "timed out" in stderr.lower()
        )
        if is_timeout_err:
            kind = "timeout_408"
        elif status_code == 413 or "Request Entity Too Large" in stderr:
            kind = "payload_too_large_413"
        elif (
            status_code in (502, 503) or "Bad Gateway" in stderr or "Service Unavailable" in stderr
        ):
            kind = "gateway_error"
        elif curl_code == 92 or "HTTP/2 stream" in stderr:
            kind = "http2_stream_92"
        elif curl_code in (55, 56) or "SSL_read" in stderr or "Connection reset by peer" in stderr:
            kind = "connection_reset_56"
        elif curl_code == 18 or "outstanding read data" in stderr:
            kind = "partial_transfer_18"
        elif "send-pack: unexpected disconnect" in stderr:
            kind = "sideband_disconnect"
        else:
            kind = "timeout_408" if status_code == 408 else "connection_reset_56"

        return GitNetworkTransferError(
            args,
            returncode,
            stderr,
            kind=kind,
            status_code=status_code,
            curl_code=curl_code,
            payload_mb=payload_mb,
        )

    # 8. Generic push rejected (non-fast-forward, etc.) — MUST BE LAST push check
    if is_push and "rejected" in stderr:
        return PushRejectedError(args, returncode, stderr)

    # --- Pull-specific classification ---
    if is_pull and "Not possible to fast-forward" in stderr:
        return MergeRequiredError(args, returncode, stderr)

    # --- General auth/network classification (applies to all git commands) ---
    # Catch 401/403 before prompt-disabled errors so permission denials don't lie to him and
    # blame missing local credentials when the server actually shut the door.
    parsed_host = _host_of(remote_url) if remote_url else None
    if not parsed_host and stderr:
        m = re.search(r"https?://([^/:\s']+)", stderr)
        if m:
            parsed_host = m.group(1).lower()
        else:
            m = re.search(r"git@([^/:\s']+)", stderr)
            if m:
                parsed_host = m.group(1).lower()

    if any(
        pattern in stderr
        for pattern in (
            "Authentication failed",
            "403",
            "401",
            "Permission denied (publickey)",
        )
    ):
        return AuthFailedError(host=parsed_host, stderr=stderr)

    if any(
        pattern in stderr
        for pattern in (
            "could not read Username",
            "could not read Password",
            "terminal prompts disabled",
        )
    ):
        return AuthRequiredError(host=parsed_host, stderr=stderr)

    return GitCommandError(args, returncode, stderr)
