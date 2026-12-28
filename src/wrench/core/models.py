# ruff: noqa: E501
"""Data models and dataclasses for Wrench core."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class FileChange:
    path: str
    change_type: str  # 'added' | 'modified' | 'deleted' | 'renamed'
    old_path: str | None = None
    is_partially_staged: bool = False

    @property
    def status_code(self) -> str:
        codes = {"added": "A", "modified": "M", "deleted": "D", "renamed": "R"}
        return codes.get(self.change_type, "M")


@dataclass(frozen=True)
class FileStatusInfo:
    """Rich status descriptor for a repository path."""

    path: str
    staged_code: str  # e.g., "M", "A", "D", "R", " "
    unstaged_code: str  # e.g., "M", "D", "?", " "
    is_partially_staged: bool  # True if both staged_code.strip() and unstaged_code.strip()
    is_untracked: bool = False
    staged_hunks_count: int = 0
    unstaged_hunks_count: int = 0

    @property
    def composite_badge(self) -> str:
        """Returns visual status symbol (e.g., 'MM', 'AM', 'M', 'M', '??')."""
        s = self.staged_code.strip() or " "
        u = self.unstaged_code.strip() or " "
        return f"{s}{u}".strip() if self.is_partially_staged else (s if s != " " else u)


@dataclass
class RepoStatus:
    staged: list[FileChange]
    unstaged: list[FileChange]
    untracked: list[str]
    current_branch: str | None
    is_detached: bool
    ahead: int
    behind: int
    has_conflicts: bool
    detached_head_sha: str | None = None
    head_sha: str | None = None
    merge_in_progress: bool = False
    rebase_in_progress: bool = False
    partially_staged: list[FileChange] = field(default_factory=list)
    is_bare: bool = False
    is_bare_hub: bool = False

    @property
    def partially_staged_paths(self) -> set[str]:
        return {f.path for f in self.partially_staged}

    @property
    def branch_name(self) -> str | None:
        return self.current_branch

    @property
    def is_detached_head(self) -> bool:
        return self.is_detached


@dataclass
class FileStat:
    """Per-file change stats for a commit (+N/-M)."""

    path: str
    change_type: str  # 'added' | 'modified' | 'deleted' | 'renamed'
    additions: int
    deletions: int


class RefName(str):
    """String wrapper supporting both prefixed ('local:main', 'tag:v1.0') and unprefixed equality."""

    def __eq__(self, other: object) -> bool:
        if super().__eq__(other):
            return True
        if isinstance(other, str):
            for prefix in ("local:", "remote:", "tag:", "head:"):
                if self.startswith(prefix) and self.removeprefix(prefix) == other:
                    return True
                if other.startswith(prefix) and other.removeprefix(prefix) == self:
                    return True
        return False

    # Defining __eq__ sets __hash__ to None, which makes RefName unhashable.
    # NOTE: prefixed/unprefixed names compare equal but hash differently
    # (e.g. 'local:main' == 'main'), so set/dict lookups only match on the
    # exact string. Normalise names before using them as keys.
    __hash__ = str.__hash__


@dataclass
class RefLabel:
    """A badge rendered on the commit graph (branch, tag, or head)."""

    name: str  # 'main', 'feature/x', 'v1.0.0', 'HEAD'
    kind: str  # 'branch' | 'tag' | 'head'


@dataclass
class Commit:
    sha: str
    message: str
    author_name: str
    author_email: str
    author_date: str  # ISO 8601
    parent_shas: list[str]
    refs: list[RefName] = field(default_factory=list)

    @property
    def author(self) -> str:
        return self.author_name

    @property
    def hex(self) -> str:
        return self.sha


@dataclass
class BlameLine:
    line_no: int
    commit_sha: str
    author: str
    line_content: str


@dataclass
class DiffLine:
    content: str
    origin: str  # '+' | '-' | ' '
    old_lineno: int | None
    new_lineno: int | None


@dataclass
class Hunk:
    id: str
    old_start: int
    old_count: int
    new_start: int
    new_count: int
    lines: list[DiffLine]


@dataclass
class Diff:
    path: str
    is_binary: bool
    hunks: list[Hunk]
    is_truncated: bool = False
    total_lines: int = 0
    truncated_reason: str | None = None


@dataclass
class MergeResult:
    status: str  # 'up_to_date' | 'merged' | 'conflict'
    commit_sha: str | None = None
    conflicted_files: list[str] = field(default_factory=list)


@dataclass
class RebaseResult:
    status: str  # 'complete' | 'conflict' | 'aborted'
    conflicted_files: list[str] = field(default_factory=list)


@dataclass
class Remote:
    name: str
    url: str


@dataclass
class ReflogEntry:
    sha: str
    message: str
    timestamp: str  # ISO 8601


@dataclass
class Submodule:
    path: str
    url: str
    initialized: bool


@dataclass
class SubmoduleStatus:
    path: str
    current_commit: str
    is_dirty: bool


@dataclass
class LogFilter:
    author: str | None = None
    message_substring: str | None = None
    date_from: str | None = None
    date_to: str | None = None
    path: str | None = None


@dataclass
class CloneResult:
    """Returned by clone_repo on success."""

    path: Path


@dataclass
class RemoteInfo:
    """Represents a configured git remote."""

    name: str
    url: str
    last_fetch_at: str | None = None
    is_reachable: bool | None = None

    @property
    def fetch_url(self) -> str:
        return self.url


@dataclass
class LfsFileStatus:
    """Git LFS tracked file status."""

    path: str
    is_pointer: bool
    oid: str | None = None
    size: int | None = None
    is_locked: bool = False
    locked_by: str | None = None


@dataclass(frozen=True)
class LFSLock:
    """Git LFS file lock."""

    lock_id: str
    path: str
    owner: str


@dataclass
class BundleInfo:
    """Git bundle metadata."""

    path: Path
    is_valid: bool
    prerequisites: list[str] = field(default_factory=list)
    references: list[str] = field(default_factory=list)


@dataclass(slots=True, frozen=True)
class SparseCheckoutState:
    """Current sparse-checkout configuration for a repository or linked worktree."""

    enabled: bool
    cone_mode: bool
    directories: tuple[str, ...]
    partial_filter: str | None = None


@dataclass(slots=True, frozen=True)
class TreeDirectoryEntry:
    """Single directory node returned for lazy tree expansion at HEAD."""

    name: str
    rel_path: str
    has_children: bool
    is_selected: bool = False


@dataclass(slots=True, frozen=True)
class LogPage:
    """Windowed commit page returned by bounded pygit2 walker queries."""

    commits: tuple[Commit, ...]
    next_cursor_sha: str | None
    has_more: bool
    scanned_count: int = 0


@dataclass(slots=True, frozen=True)
class CommitGraphStats:
    """Outcome metadata returned by background git commit-graph maintenance."""

    written: bool
    duration_ms: int
    skipped_reason: str | None = None  # None | 'disabled' | 'empty_repo' | 'locked' | 'error'
    graph_file_size_bytes: int = 0


@dataclass(slots=True, frozen=True)
class WatcherStatusInfo:
    """Active monitoring strategy reported by RepoWatcher."""

    mode: str  # 'full_inotify' | 'git_dir_inotify' | 'polling' | 'disabled'
    is_fallback: bool
    watched_paths: tuple[str, ...]
    reason: str | None = None


@dataclass(slots=True, frozen=True)
class RebaseTodoEntry:
    """Single instruction row for an interactive rebase plan (VP-2, FR-3.5)."""

    action: str  # 'pick' | 'reword' | 'edit' | 'squash' | 'fixup' | 'drop'
    oid: str
    short_oid: str
    summary: str
    author: str
    new_message: str | None = None


# ---------------------------------------------------------------------------
# VP-2.5: Multi-Branch & Remote DAG Walk, Ref Sidebar & Sync Models (FR-3.16)
# ---------------------------------------------------------------------------


@dataclass(slots=True, frozen=True)
class BranchInfo:
    """Metadata for a local or remote branch in the sidebar tree."""

    name: str
    is_head: bool
    upstream_name: str | None = None
    ahead: int = 0
    behind: int = 0
    target_oid: str = ""


@dataclass(slots=True, frozen=True)
class TagInfo:
    """Metadata for an annotated or lightweight tag."""

    name: str
    target_oid: str
    message: str | None = None
    tagger_date: str | None = None


@dataclass(slots=True, frozen=True)
class StashEntry:
    """Metadata for a git stash item."""

    index: int
    message: str
    oid: str
    timestamp: str | None = None


@dataclass(slots=True, frozen=True)
class BranchSyncStatus:
    """Ahead/behind counts and tracking upstream for the active branch."""

    branch_name: str
    upstream_name: str | None
    ahead: int = 0
    behind: int = 0
    is_detached: bool = False


@dataclass(slots=True, frozen=True)
class RefSidebarTree:
    """Structured ref inventory for the History view left sidebar."""

    local_branches: tuple[BranchInfo, ...] = ()
    remote_branches: tuple[BranchInfo, ...] = ()
    tags: tuple[TagInfo, ...] = ()
    stashes: tuple[StashEntry, ...] = ()


# ---------------------------------------------------------------------------
# VP-3 / VP-18: Git Worktrees, Workspace Sessions & Cryptographic Signing
# ---------------------------------------------------------------------------


@dataclass(slots=True, frozen=True)
class WorktreeInfo:
    """Metadata for a git worktree entry (VP-3, FR-1.13, FR-1.17)."""

    path: str
    head_oid: str
    branch_name: str | None
    is_bare: bool
    is_locked: bool
    lock_reason: str | None = None
    is_prunable: bool = False
    is_main: bool = False
    is_detached: bool = False


@dataclass(slots=True, frozen=True)
class WorkspaceSession:
    """Named multi-tab workspace session saved in SQLite (VP-3, FR-1.15)."""

    session_name: str
    repo_paths: tuple[str, ...]
    active_index: int
    tabs: tuple[dict[str, Any], ...] = ()


@dataclass(slots=True, frozen=True)
class SignatureStatus:
    """Cryptographic signature verification status for a commit or tag (FR-2.9, FR-2.10)."""

    oid: str
    state: str  # 'verified' | 'unverified_key' | 'bad' | 'unsigned' | 'expired' | 'revoked'
    signer: str | None = None
    key_fingerprint: str | None = None
    key_type: str | None = None  # 'openpgp' | 'ssh' | 'x509'
    validity_details: str | None = None


@dataclass(slots=True, frozen=True)
class SigningKey:
    """Discovered local GPG, SSH, or X.509 signing key for user configuration."""

    key_id: str
    key_type: str  # 'openpgp' | 'ssh' | 'x509'
    display_name: str
    fingerprint: str
    email: str | None = None


@dataclass(slots=True, frozen=True)
class RefCacheStats:
    """Diagnostic counters for the in-memory repository ref metadata cache."""

    hits: int
    misses: int
    evictions: int
    entry_count: int


@dataclass(slots=True, frozen=True)
class DiffLoadPayload:
    """Immutable background-worker payload for async diff loading (OPT-6, FLASH-6)."""

    request_id: int
    path: str
    staged: bool
    diff: Diff | None
    error_message: str | None = None
    commit_sha: str | None = None
    title: str = ""
    read_only: bool = False


@dataclass(slots=True, frozen=True)
class SyncStatusPayload:
    """Immutable background-worker payload for ContextHeaderBar ahead/behind updates."""

    request_id: int
    repo_path: str
    status: BranchSyncStatus


@dataclass(slots=True, frozen=True)
class UndoCommitInspection:
    head_oid: str
    short_oid: str
    subject: str
    description: str
    author_name: str
    author_email: str
    timestamp: int
    parent_oids: tuple[str, ...]
    is_root_commit: bool
    is_merge_commit: bool
    is_pushed_to_upstream: bool
    upstream_name: str | None
    was_amended: bool
    pre_amend_oid: str | None
    has_staged_changes: bool
    has_unstaged_changes: bool
    is_detached_head: bool = False


@dataclass(slots=True, frozen=True)
class UndoCommitResult:
    status: str  # "undone_soft" | "undone_root" | "undone_amend_restored" | "reverted" | "backup_branch_created"
    previous_head_oid: str
    new_head_oid: str | None
    restored_subject: str
    restored_description: str
    snapshot_id: str | None = None
    backup_branch_name: str | None = None


@dataclass(slots=True, frozen=True)
class OpLogEntry:
    op_id: int
    repo_path: str
    op_type: str
    description: str
    timestamp: str
    before_head_oid: str | None
    after_head_oid: str | None
    branch_ref: str | None
    ref_deltas_json: str = "{}"
    snapshot_oid: str | None = None
    is_undone: bool = False


@dataclass(slots=True, frozen=True)
class ConflictPredictionResult:
    base_ref: str
    target_ref: str
    clean_merge: bool
    tree_oid: str | None
    conflicting_files: tuple[str, ...] = ()


CANONICAL_REACTION_EMOJIS: dict[str, str] = {
    "+1": "👍",
    "-1": "👎",
    "laugh": "😄",
    "hooray": "🎉",
    "confused": "😕",
    "heart": "❤️",
    "rocket": "🚀",
    "eyes": "👀",
}


@dataclass(slots=True, frozen=True)
class ReactionSummary:
    reaction_code: str
    emoji: str
    count: int
    users: tuple[str, ...] = ()
    viewer_has_reacted: bool = False
    viewer_reaction_id: str | None = None


@dataclass(slots=True, frozen=True)
class ForgeComment:
    id: str
    target_type: str  # "issue" | "pr" | "commit"
    target_number: int | str
    author: str
    author_avatar_url: str = ""
    author_role: str = ""
    body: str = ""
    created_at: str = ""
    updated_at: str = ""
    in_reply_to_id: str | None = None
    thread_id: str | None = None
    is_resolved: bool = False
    is_outdated: bool = False
    file_path: str | None = None
    diff_line: int | None = None
    diff_side: str = "RIGHT"
    diff_hunk: str = ""
    review_state: str | None = None
    reactions: tuple[ReactionSummary, ...] = ()
    viewer_can_edit: bool = False
    html_url: str = ""
    commit_sha: str | None = None


@dataclass(slots=True, frozen=True)
class ForgeTimelineEvent:
    id: str
    event_type: str
    actor: str
    created_at: str
    summary_text: str
    linked_sha: str | None = None
    linked_number: int | None = None
    label_name: str | None = None
    label_color: str | None = None


@dataclass(slots=True, frozen=True)
class ConversationThread:
    repo_slug: str
    target_type: str
    target_number: int | str
    op_comment: ForgeComment
    comments: tuple[ForgeComment, ...] = ()
    timeline_events: tuple[ForgeTimelineEvent, ...] = ()
    participants: tuple[str, ...] = ()
    fetched_at: str = ""


@dataclass(slots=True, frozen=True)
class MentionCandidate:
    kind: str  # "issue" | "pr" | "user" | "emoji" | "commit"
    key: str
    title: str
    subtitle: str = ""
    state: str = ""


@dataclass(slots=True, frozen=True)
class PRReviewComment:
    comment_id: str
    thread_id: str
    path: str
    line: int
    author: str
    body: str
    created_at: str
    is_resolved: bool = False


@dataclass(slots=True, frozen=True)
class ProgressEvent:
    overall_percent: int
    phase_percent: int
    phase_name: str
    current_count: int | None = None
    total_count: int | None = None
    transfer_bytes: str = ""
    transfer_rate: str = ""
    raw_line: str = ""
    is_determinate: bool = True


@dataclass(frozen=True)
class DisasterCategorySpec:
    category_id: str
    icon_name: str
    title: str
    subtitle: str


@dataclass(frozen=True)
class DisasterFinding:
    disaster_id: str
    category_id: str
    priority_tier: int
    severity: str
    title: str
    mommy_scolding_quote: str
    what_happened: str
    why_standard_git_is_stuck: str
    how_wrench_fixes_it: str
    affected_items: tuple[str, ...] = ()
    is_auto_detected: bool = False
    recommended_fix_id: str = ""
    supports_surgical_fix: bool = True
    recommends_out_of_standard_reclone: bool = False


@dataclass(frozen=True)
class CompoundRescuePlan:
    active_findings: tuple[DisasterFinding, ...]
    ordered_fix_ids: tuple[str, ...]
    disappointment_level: int
    mommy_headline: str
    mommy_compound_lecture: str
    can_auto_heal_in_place: bool
    recommends_nuclear_out_of_standard: bool
    merged_unpushed_history_rewrite: bool


@dataclass(frozen=True)
class RemoteRescueState:
    repo_path: str
    remote_name: str
    remote_url: str
    target_branch: str
    remote_head_oid: str
    remote_head_subject: str
    remote_head_author: str
    remote_head_date: str
    local_head_oid: str
    unpushed_commit_count: int
    working_files_to_backup_count: int
    working_files_total_bytes: int
    modified_or_untracked_sample: tuple[str, ...]
    has_active_lfs_hooks_or_filters: bool
    remote_reachable: bool
    error_message: str | None = None


@dataclass(frozen=True)
class DisasterRecoveryResult:
    success: bool
    fix_id: str
    summary: str
    details: str = ""
    backup_archive_path: str | None = None
    restored_file_count: int = 0
    remote_head_oid: str = ""


@dataclass(slots=True, frozen=True)
class UnlinkedRepoRemoteCandidate:
    repo_id: int
    repo_path: str
    repo_display_name: str
    remote_name: str
    remote_url: str
    detected_provider: str
    host_domain: str
    owner_slug: str
    repo_slug: str
    is_ssh_remote: bool
    matching_account_ids: tuple[int, ...] = ()


@dataclass(slots=True, frozen=True)
class ForgeProviderSetupGuide:
    provider: str
    display_name: str
    supports_oauth_device_flow: bool
    token_creation_url_template: str
    required_scopes_summary: str
    supports_ssh_key_upload_api: bool
