//! Port of `src/wrench/core/models.py`: data models and dataclasses for
//! Wrench core.
//!
//! Type mappings follow the conventions already established by the existing
//! Rust ports: Python `int` -> `i64`, `str` -> `String`, `list[T]` /
//! `tuple[T, ...]` -> `Vec<T>`, `Path` -> `PathBuf`, and `Any` (inside
//! [`WorkspaceSession::tabs`]) -> `serde_json::Value`. Python's `int | str`
//! union on `target_number` is represented by [`TargetNumber`].
//!
//! Python `@dataclass(frozen=True)` types derive [`Hash`] where all of their
//! fields are hashable in Python; non-frozen dataclasses do not implement
//! `Hash`, matching Python's unhashable mutable dataclasses. [`RefName`]
//! intentionally reproduces Python's prefix-insensitive equality and
//! exact-string hashing (see its documentation).
//!
//! `models.py` does not import `core/exceptions.py`; this port therefore has
//! no exception dependency.
//!
//! Several earlier Step 2 modules carry local stand-ins for types defined
//! here (`engine_signing::{SignatureStatus, SigningKey}`,
//! `engine_submodules::{Submodule, SubmoduleStatus}`,
//! `engine_sparse::{SparseCheckoutState, TreeDirectoryEntry}`, and
//! `wrench_storage::session_storage::WorkspaceSession`); this module is the
//! canonical `models.py` port those TODOs should reconcile with.

use std::collections::HashSet;
use std::fmt;
use std::hash::{Hash, Hasher};
use std::ops::Deref;
use std::path::PathBuf;

use serde_json::Value;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FileChange {
    pub path: String,
    pub change_type: String, // 'added' | 'modified' | 'deleted' | 'renamed'
    pub old_path: Option<String>,
    pub is_partially_staged: bool,
}

impl FileChange {
    pub fn status_code(&self) -> &'static str {
        match self.change_type.as_str() {
            "added" => "A",
            "modified" => "M",
            "deleted" => "D",
            "renamed" => "R",
            _ => "M",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct FileStatusInfo {
    pub path: String,
    pub staged_code: String,   // e.g., "M", "A", "D", "R", " "
    pub unstaged_code: String, // e.g., "M", "D", "?", " "
    pub is_partially_staged: bool, // True if both staged_code.strip() and unstaged_code.strip()
    pub is_untracked: bool,
    pub staged_hunks_count: i64,
    pub unstaged_hunks_count: i64,
}

impl FileStatusInfo {
    /// Returns visual status symbol (e.g., 'MM', 'AM', 'M', 'M', '??').
    pub fn composite_badge(&self) -> String {
        let staged = self.staged_code.trim();
        let s = if staged.is_empty() { " " } else { staged };
        let unstaged = self.unstaged_code.trim();
        let u = if unstaged.is_empty() { " " } else { unstaged };
        if self.is_partially_staged {
            format!("{s}{u}").trim().to_string()
        } else if s != " " {
            s.to_string()
        } else {
            u.to_string()
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RepoStatus {
    pub staged: Vec<FileChange>,
    pub unstaged: Vec<FileChange>,
    pub untracked: Vec<String>,
    pub current_branch: Option<String>,
    pub is_detached: bool,
    pub ahead: i64,
    pub behind: i64,
    pub has_conflicts: bool,
    pub detached_head_sha: Option<String>,
    pub head_sha: Option<String>,
    pub merge_in_progress: bool,
    pub rebase_in_progress: bool,
    pub partially_staged: Vec<FileChange>,
    pub is_bare: bool,
    pub is_bare_hub: bool,
}

impl RepoStatus {
    pub fn partially_staged_paths(&self) -> HashSet<String> {
        self.partially_staged
            .iter()
            .map(|f| f.path.clone())
            .collect()
    }

    pub fn branch_name(&self) -> Option<&str> {
        self.current_branch.as_deref()
    }

    pub fn is_detached_head(&self) -> bool {
        self.is_detached
    }
}

/// Per-file change stats for a commit (+N/-M).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FileStat {
    pub path: String,
    pub change_type: String, // 'added' | 'modified' | 'deleted' | 'renamed'
    pub additions: i64,
    pub deletions: i64,
}

const REF_PREFIXES: [&str; 4] = ["local:", "remote:", "tag:", "head:"];

/// String wrapper supporting both prefixed ('local:main', 'tag:v1.0') and
/// unprefixed equality.
///
/// Note: prefixed/unprefixed names compare equal but hash differently
/// (e.g. `'local:main' == 'main'`), mirroring Python's `__hash__ = str.__hash__`
/// override. Set/dict lookups only match on the exact string; normalise names
/// before using them as keys. Equality is not transitive across different
/// prefixes (e.g. `'local:main' == 'main'` and `'main' == 'tag:main'`, but
/// `'local:main' != 'tag:main'`), matching Python. `Eq` is implemented as a
/// marker so hash containers can be used like Python's hashable `str`
/// subclass; callers must not rely on equality being an equivalence relation.
#[derive(Debug, Clone, Default)]
pub struct RefName(pub String);

impl RefName {
    pub fn new(name: impl Into<String>) -> Self {
        Self(name.into())
    }

    pub fn as_str(&self) -> &str {
        &self.0
    }
}

fn ref_name_eq(a: &str, b: &str) -> bool {
    if a == b {
        return true;
    }
    for prefix in REF_PREFIXES {
        if a.strip_prefix(prefix) == Some(b) {
            return true;
        }
        if b.strip_prefix(prefix) == Some(a) {
            return true;
        }
    }
    false
}

impl PartialEq for RefName {
    fn eq(&self, other: &Self) -> bool {
        ref_name_eq(&self.0, &other.0)
    }
}

// Marker only: Python's `str` subclass is hashable, so RefName must be usable
// as a HashMap/HashSet key. Equality is non-transitive across prefixes (see
// the type docs), which technically violates Eq's contract but matches the
// Python semantics being ported.
impl Eq for RefName {}

impl PartialEq<str> for RefName {
    fn eq(&self, other: &str) -> bool {
        ref_name_eq(&self.0, other)
    }
}

impl PartialEq<&str> for RefName {
    fn eq(&self, other: &&str) -> bool {
        ref_name_eq(&self.0, other)
    }
}

impl PartialEq<String> for RefName {
    fn eq(&self, other: &String) -> bool {
        ref_name_eq(&self.0, other)
    }
}

impl PartialEq<RefName> for str {
    fn eq(&self, other: &RefName) -> bool {
        ref_name_eq(self, &other.0)
    }
}

impl PartialEq<RefName> for &str {
    fn eq(&self, other: &RefName) -> bool {
        ref_name_eq(self, &other.0)
    }
}

impl PartialEq<RefName> for String {
    fn eq(&self, other: &RefName) -> bool {
        ref_name_eq(self, &other.0)
    }
}

impl Hash for RefName {
    fn hash<H: Hasher>(&self, state: &mut H) {
        // Mirrors Python's `__hash__ = str.__hash__`: hashes the exact
        // underlying string even though prefixed/unprefixed names compare
        // equal. Normalise names before using them as keys.
        self.as_str().hash(state);
    }
}

impl fmt::Display for RefName {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.0)
    }
}

impl AsRef<str> for RefName {
    fn as_ref(&self) -> &str {
        &self.0
    }
}

impl Deref for RefName {
    type Target = str;

    fn deref(&self) -> &str {
        &self.0
    }
}

impl From<String> for RefName {
    fn from(value: String) -> Self {
        Self(value)
    }
}

impl From<&str> for RefName {
    fn from(value: &str) -> Self {
        Self(value.to_string())
    }
}

/// A badge rendered on the commit graph (branch, tag, or head).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RefLabel {
    pub name: String, // 'main', 'feature/x', 'v1.0.0', 'HEAD'
    pub kind: String, // 'branch' | 'tag' | 'head'
}

#[derive(Debug, Clone, PartialEq)]
pub struct Commit {
    pub sha: String,
    pub message: String,
    pub author_name: String,
    pub author_email: String,
    pub author_date: String, // ISO 8601
    pub parent_shas: Vec<String>,
    pub refs: Vec<RefName>,
}

impl Commit {
    pub fn author(&self) -> &str {
        &self.author_name
    }

    pub fn hex(&self) -> &str {
        &self.sha
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BlameLine {
    pub line_no: i64,
    pub commit_sha: String,
    pub author: String,
    pub line_content: String,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DiffLine {
    pub content: String,
    pub origin: String, // '+' | '-' | ' '
    pub old_lineno: Option<i64>,
    pub new_lineno: Option<i64>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Hunk {
    pub id: String,
    pub old_start: i64,
    pub old_count: i64,
    pub new_start: i64,
    pub new_count: i64,
    pub lines: Vec<DiffLine>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Diff {
    pub path: String,
    pub is_binary: bool,
    pub hunks: Vec<Hunk>,
    pub is_truncated: bool,
    pub total_lines: i64,
    pub truncated_reason: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct MergeResult {
    pub status: String, // 'up_to_date' | 'merged' | 'conflict'
    pub commit_sha: Option<String>,
    pub conflicted_files: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RebaseResult {
    pub status: String, // 'complete' | 'conflict' | 'aborted'
    pub conflicted_files: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Remote {
    pub name: String,
    pub url: String,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ReflogEntry {
    pub sha: String,
    pub message: String,
    pub timestamp: String, // ISO 8601
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Submodule {
    pub path: String,
    pub url: String,
    pub initialized: bool,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SubmoduleStatus {
    pub path: String,
    pub current_commit: String,
    pub is_dirty: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct LogFilter {
    pub author: Option<String>,
    pub message_substring: Option<String>,
    pub date_from: Option<String>,
    pub date_to: Option<String>,
    pub path: Option<String>,
}

/// Returned by clone_repo on success.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CloneResult {
    pub path: PathBuf,
}

/// Represents a configured git remote.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RemoteInfo {
    pub name: String,
    pub url: String,
    pub last_fetch_at: Option<String>,
    pub is_reachable: Option<bool>,
}

impl RemoteInfo {
    pub fn fetch_url(&self) -> &str {
        &self.url
    }
}

/// Git LFS tracked file status.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct LfsFileStatus {
    pub path: String,
    pub is_pointer: bool,
    pub oid: Option<String>,
    pub size: Option<i64>,
    pub is_locked: bool,
    pub locked_by: Option<String>,
}

/// Git LFS file lock.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct LFSLock {
    pub lock_id: String,
    pub path: String,
    pub owner: String,
}

/// Git bundle metadata.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BundleInfo {
    pub path: PathBuf,
    pub is_valid: bool,
    pub prerequisites: Vec<String>,
    pub references: Vec<String>,
}

/// Current sparse-checkout configuration for a repository or linked worktree.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct SparseCheckoutState {
    pub enabled: bool,
    pub cone_mode: bool,
    pub directories: Vec<String>,
    pub partial_filter: Option<String>,
}

/// Single directory node returned for lazy tree expansion at HEAD.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct TreeDirectoryEntry {
    pub name: String,
    pub rel_path: String,
    pub has_children: bool,
    pub is_selected: bool,
}

/// Windowed commit page returned by bounded pygit2 walker queries.
#[derive(Debug, Clone, PartialEq)]
pub struct LogPage {
    pub commits: Vec<Commit>,
    pub next_cursor_sha: Option<String>,
    pub has_more: bool,
    pub scanned_count: i64,
}

/// Outcome metadata returned by background git commit-graph maintenance.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct CommitGraphStats {
    pub written: bool,
    pub duration_ms: i64,
    pub skipped_reason: Option<String>, // None | 'disabled' | 'empty_repo' | 'locked' | 'error'
    pub graph_file_size_bytes: i64,
}

/// Active monitoring strategy reported by RepoWatcher.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct WatcherStatusInfo {
    pub mode: String, // 'full_inotify' | 'git_dir_inotify' | 'polling' | 'disabled'
    pub is_fallback: bool,
    pub watched_paths: Vec<String>,
    pub reason: Option<String>,
}

/// Single instruction row for an interactive rebase plan (VP-2, FR-3.5).
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct RebaseTodoEntry {
    pub action: String, // 'pick' | 'reword' | 'edit' | 'squash' | 'fixup' | 'drop'
    pub oid: String,
    pub short_oid: String,
    pub summary: String,
    pub author: String,
    pub new_message: Option<String>,
}

// ---------------------------------------------------------------------------
// VP-2.5: Multi-Branch & Remote DAG Walk, Ref Sidebar & Sync Models (FR-3.16)
// ---------------------------------------------------------------------------

/// Metadata for a local or remote branch in the sidebar tree.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct BranchInfo {
    pub name: String,
    pub is_head: bool,
    pub upstream_name: Option<String>,
    pub ahead: i64,
    pub behind: i64,
    pub target_oid: String,
}

/// Metadata for an annotated or lightweight tag.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct TagInfo {
    pub name: String,
    pub target_oid: String,
    pub message: Option<String>,
    pub tagger_date: Option<String>,
}

/// Metadata for a git stash item.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct StashEntry {
    pub index: i64,
    pub message: String,
    pub oid: String,
    pub timestamp: Option<String>,
}

/// Ahead/behind counts and tracking upstream for the active branch.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct BranchSyncStatus {
    pub branch_name: String,
    pub upstream_name: Option<String>,
    pub ahead: i64,
    pub behind: i64,
    pub is_detached: bool,
}

/// Structured ref inventory for the History view left sidebar.
#[derive(Debug, Clone, PartialEq, Eq, Hash, Default)]
pub struct RefSidebarTree {
    pub local_branches: Vec<BranchInfo>,
    pub remote_branches: Vec<BranchInfo>,
    pub tags: Vec<TagInfo>,
    pub stashes: Vec<StashEntry>,
}

// ---------------------------------------------------------------------------
// VP-3 / VP-18: Git Worktrees, Workspace Sessions & Cryptographic Signing
// ---------------------------------------------------------------------------

/// Metadata for a git worktree entry (VP-3, FR-1.13, FR-1.17).
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct WorktreeInfo {
    pub path: String,
    pub head_oid: String,
    pub branch_name: Option<String>,
    pub is_bare: bool,
    pub is_locked: bool,
    pub lock_reason: Option<String>,
    pub is_prunable: bool,
    pub is_main: bool,
    pub is_detached: bool,
}

/// Named multi-tab workspace session saved in SQLite (VP-3, FR-1.15).
#[derive(Debug, Clone, PartialEq)]
pub struct WorkspaceSession {
    pub session_name: String,
    pub repo_paths: Vec<String>,
    pub active_index: i64,
    pub tabs: Vec<Value>,
}

/// Cryptographic signature verification status for a commit or tag (FR-2.9, FR-2.10).
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct SignatureStatus {
    pub oid: String,
    pub state: String, // 'verified' | 'unverified_key' | 'bad' | 'unsigned' | 'expired' | 'revoked'
    pub signer: Option<String>,
    pub key_fingerprint: Option<String>,
    pub key_type: Option<String>, // 'openpgp' | 'ssh' | 'x509'
    pub validity_details: Option<String>,
}

/// Discovered local GPG, SSH, or X.509 signing key for user configuration.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct SigningKey {
    pub key_id: String,
    pub key_type: String, // 'openpgp' | 'ssh' | 'x509'
    pub display_name: String,
    pub fingerprint: String,
    pub email: Option<String>,
}

/// Diagnostic counters for the in-memory repository ref metadata cache.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct RefCacheStats {
    pub hits: i64,
    pub misses: i64,
    pub evictions: i64,
    pub entry_count: i64,
}

/// Immutable background-worker payload for async diff loading (OPT-6, FLASH-6).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DiffLoadPayload {
    pub request_id: i64,
    pub path: String,
    pub staged: bool,
    pub diff: Option<Diff>,
    pub error_message: Option<String>,
    pub commit_sha: Option<String>,
    pub title: String,
    pub read_only: bool,
}

/// Immutable background-worker payload for ContextHeaderBar ahead/behind updates.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct SyncStatusPayload {
    pub request_id: i64,
    pub repo_path: String,
    pub status: BranchSyncStatus,
}

#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct UndoCommitInspection {
    pub head_oid: String,
    pub short_oid: String,
    pub subject: String,
    pub description: String,
    pub author_name: String,
    pub author_email: String,
    pub timestamp: i64,
    pub parent_oids: Vec<String>,
    pub is_root_commit: bool,
    pub is_merge_commit: bool,
    pub is_pushed_to_upstream: bool,
    pub upstream_name: Option<String>,
    pub was_amended: bool,
    pub pre_amend_oid: Option<String>,
    pub has_staged_changes: bool,
    pub has_unstaged_changes: bool,
    pub is_detached_head: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct UndoCommitResult {
    pub status: String, // "undone_soft" | "undone_root" | "undone_amend_restored" | "reverted" | "backup_branch_created"
    pub previous_head_oid: String,
    pub new_head_oid: Option<String>,
    pub restored_subject: String,
    pub restored_description: String,
    pub snapshot_id: Option<String>,
    pub backup_branch_name: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct OpLogEntry {
    pub op_id: i64,
    pub repo_path: String,
    pub op_type: String,
    pub description: String,
    pub timestamp: String,
    pub before_head_oid: Option<String>,
    pub after_head_oid: Option<String>,
    pub branch_ref: Option<String>,
    pub ref_deltas_json: String,
    pub snapshot_oid: Option<String>,
    pub is_undone: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct ConflictPredictionResult {
    pub base_ref: String,
    pub target_ref: String,
    pub clean_merge: bool,
    pub tree_oid: Option<String>,
    pub conflicting_files: Vec<String>,
}

/// Canonical reaction emojis keyed by reaction code, in Python dict order.
pub const CANONICAL_REACTION_EMOJIS: [(&str, &str); 8] = [
    ("+1", "👍"),
    ("-1", "👎"),
    ("laugh", "😄"),
    ("hooray", "🎉"),
    ("confused", "😕"),
    ("heart", "❤️"),
    ("rocket", "🚀"),
    ("eyes", "👀"),
];

/// Look up a canonical reaction emoji by code, mirroring
/// `CANONICAL_REACTION_EMOJIS.get(code)`.
pub fn canonical_reaction_emoji(code: &str) -> Option<&'static str> {
    CANONICAL_REACTION_EMOJIS
        .iter()
        .find(|(c, _)| *c == code)
        .map(|(_, emoji)| *emoji)
}

#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct ReactionSummary {
    pub reaction_code: String,
    pub emoji: String,
    pub count: i64,
    pub users: Vec<String>,
    pub viewer_has_reacted: bool,
    pub viewer_reaction_id: Option<String>,
}

/// Rust representation of Python's `int | str` used by
/// [`ForgeComment::target_number`] and [`ConversationThread::target_number`].
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub enum TargetNumber {
    Int(i64),
    Str(String),
}

impl fmt::Display for TargetNumber {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            TargetNumber::Int(value) => write!(f, "{value}"),
            TargetNumber::Str(value) => f.write_str(value),
        }
    }
}

impl From<i64> for TargetNumber {
    fn from(value: i64) -> Self {
        Self::Int(value)
    }
}

impl From<String> for TargetNumber {
    fn from(value: String) -> Self {
        Self::Str(value)
    }
}

impl From<&str> for TargetNumber {
    fn from(value: &str) -> Self {
        Self::Str(value.to_string())
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct ForgeComment {
    pub id: String,
    pub target_type: String, // "issue" | "pr" | "commit"
    pub target_number: TargetNumber,
    pub author: String,
    pub author_avatar_url: String,
    pub author_role: String,
    pub body: String,
    pub created_at: String,
    pub updated_at: String,
    pub in_reply_to_id: Option<String>,
    pub thread_id: Option<String>,
    pub is_resolved: bool,
    pub is_outdated: bool,
    pub file_path: Option<String>,
    pub diff_line: Option<i64>,
    pub diff_side: String,
    pub diff_hunk: String,
    pub review_state: Option<String>,
    pub reactions: Vec<ReactionSummary>,
    pub viewer_can_edit: bool,
    pub html_url: String,
    pub commit_sha: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct ForgeTimelineEvent {
    pub id: String,
    pub event_type: String,
    pub actor: String,
    pub created_at: String,
    pub summary_text: String,
    pub linked_sha: Option<String>,
    pub linked_number: Option<i64>,
    pub label_name: Option<String>,
    pub label_color: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct ConversationThread {
    pub repo_slug: String,
    pub target_type: String,
    pub target_number: TargetNumber,
    pub op_comment: ForgeComment,
    pub comments: Vec<ForgeComment>,
    pub timeline_events: Vec<ForgeTimelineEvent>,
    pub participants: Vec<String>,
    pub fetched_at: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct MentionCandidate {
    pub kind: String, // "issue" | "pr" | "user" | "emoji" | "commit"
    pub key: String,
    pub title: String,
    pub subtitle: String,
    pub state: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct PRReviewComment {
    pub comment_id: String,
    pub thread_id: String,
    pub path: String,
    pub line: i64,
    pub author: String,
    pub body: String,
    pub created_at: String,
    pub is_resolved: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct ProgressEvent {
    pub overall_percent: i64,
    pub phase_percent: i64,
    pub phase_name: String,
    pub current_count: Option<i64>,
    pub total_count: Option<i64>,
    pub transfer_bytes: String,
    pub transfer_rate: String,
    pub raw_line: String,
    pub is_determinate: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct DisasterCategorySpec {
    pub category_id: String,
    pub icon_name: String,
    pub title: String,
    pub subtitle: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct DisasterFinding {
    pub disaster_id: String,
    pub category_id: String,
    pub priority_tier: i64,
    pub severity: String,
    pub title: String,
    pub mommy_scolding_quote: String,
    pub what_happened: String,
    pub why_standard_git_is_stuck: String,
    pub how_wrench_fixes_it: String,
    pub affected_items: Vec<String>,
    pub is_auto_detected: bool,
    pub recommended_fix_id: String,
    pub supports_surgical_fix: bool,
    pub recommends_out_of_standard_reclone: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct CompoundRescuePlan {
    pub active_findings: Vec<DisasterFinding>,
    pub ordered_fix_ids: Vec<String>,
    pub disappointment_level: i64,
    pub mommy_headline: String,
    pub mommy_compound_lecture: String,
    pub can_auto_heal_in_place: bool,
    pub recommends_nuclear_out_of_standard: bool,
    pub merged_unpushed_history_rewrite: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct RemoteRescueState {
    pub repo_path: String,
    pub remote_name: String,
    pub remote_url: String,
    pub target_branch: String,
    pub remote_head_oid: String,
    pub remote_head_subject: String,
    pub remote_head_author: String,
    pub remote_head_date: String,
    pub local_head_oid: String,
    pub unpushed_commit_count: i64,
    pub working_files_to_backup_count: i64,
    pub working_files_total_bytes: i64,
    pub modified_or_untracked_sample: Vec<String>,
    pub has_active_lfs_hooks_or_filters: bool,
    pub remote_reachable: bool,
    pub error_message: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct DisasterRecoveryResult {
    pub success: bool,
    pub fix_id: String,
    pub summary: String,
    pub details: String,
    pub backup_archive_path: Option<String>,
    pub restored_file_count: i64,
    pub remote_head_oid: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct UnlinkedRepoRemoteCandidate {
    pub repo_id: i64,
    pub repo_path: String,
    pub repo_display_name: String,
    pub remote_name: String,
    pub remote_url: String,
    pub detected_provider: String,
    pub host_domain: String,
    pub owner_slug: String,
    pub repo_slug: String,
    pub is_ssh_remote: bool,
    pub matching_account_ids: Vec<i64>,
}

#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct ForgeProviderSetupGuide {
    pub provider: String,
    pub display_name: String,
    pub supports_oauth_device_flow: bool,
    pub token_creation_url_template: String,
    pub required_scopes_summary: String,
    pub supports_ssh_key_upload_api: bool,
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::hash_map::DefaultHasher;
    use std::collections::HashMap;
    use std::path::PathBuf;

    fn hash_of<T: Hash>(value: &T) -> u64 {
        let mut hasher = DefaultHasher::new();
        value.hash(&mut hasher);
        hasher.finish()
    }

    fn file_change(path: &str, change_type: &str) -> FileChange {
        FileChange {
            path: path.to_string(),
            change_type: change_type.to_string(),
            old_path: None,
            is_partially_staged: false,
        }
    }

    #[test]
    fn file_change_status_code_maps_known_types_and_falls_back_to_modified() {
        assert_eq!(file_change("a", "added").status_code(), "A");
        assert_eq!(file_change("a", "modified").status_code(), "M");
        assert_eq!(file_change("a", "deleted").status_code(), "D");
        assert_eq!(file_change("a", "renamed").status_code(), "R");
        assert_eq!(file_change("a", "unknown").status_code(), "M");
        assert_eq!(file_change("a", "").status_code(), "M");
    }

    #[test]
    fn file_change_equality_includes_optional_and_flag_fields() {
        let base = file_change("a.txt", "modified");
        assert_eq!(base, file_change("a.txt", "modified"));
        assert_ne!(
            base,
            FileChange {
                old_path: Some("old.txt".to_string()),
                is_partially_staged: true,
                ..base.clone()
            }
        );
    }

    #[test]
    fn file_status_info_composite_badge_edge_cases() {
        let status = |staged: &str, unstaged: &str, partial: bool| FileStatusInfo {
            path: "file.txt".to_string(),
            staged_code: staged.to_string(),
            unstaged_code: unstaged.to_string(),
            is_partially_staged: partial,
            is_untracked: false,
            staged_hunks_count: 0,
            unstaged_hunks_count: 0,
        };

        assert_eq!(status("M", "M", true).composite_badge(), "MM");
        assert_eq!(status("A", "M", true).composite_badge(), "AM");
        assert_eq!(status("M", " ", false).composite_badge(), "M");
        assert_eq!(status(" ", "D", false).composite_badge(), "D");
        assert_eq!(status(" ", "?", false).composite_badge(), "?");
        assert_eq!(status(" ", " ", false).composite_badge(), " ");
        assert_eq!(status("", "", false).composite_badge(), " ");
        assert_eq!(status(" M ", " D ", false).composite_badge(), "M");
        assert_eq!(status("M", " ", true).composite_badge(), "M");
        assert_eq!(status(" ", "M", true).composite_badge(), "M");
        assert_eq!(status(" ", " ", true).composite_badge(), "");
        assert_eq!(status("??", "", false).composite_badge(), "??");
    }

    #[test]
    fn file_status_info_defaults_and_hashability() {
        let info = FileStatusInfo {
            path: "x".to_string(),
            staged_code: " ".to_string(),
            unstaged_code: "?".to_string(),
            is_partially_staged: false,
            is_untracked: true,
            staged_hunks_count: 0,
            unstaged_hunks_count: 0,
        };
        let same = info.clone();
        assert_eq!(info, same);
        assert_eq!(hash_of(&info), hash_of(&same));
        let mut set = HashSet::new();
        set.insert(info);
        assert_eq!(set.len(), 1);
    }

    #[test]
    fn repo_status_properties_and_partially_staged_paths() {
        let mut status = RepoStatus {
            staged: vec![file_change("staged.txt", "modified")],
            unstaged: vec![],
            untracked: vec!["new.txt".to_string()],
            current_branch: Some("main".to_string()),
            is_detached: false,
            ahead: 2,
            behind: 1,
            has_conflicts: false,
            detached_head_sha: None,
            head_sha: Some("abc123".to_string()),
            merge_in_progress: false,
            rebase_in_progress: false,
            partially_staged: vec![
                file_change("a.txt", "modified"),
                file_change("a.txt", "modified"),
                file_change("b.txt", "modified"),
            ],
            is_bare: false,
            is_bare_hub: false,
        };

        assert_eq!(status.branch_name(), Some("main"));
        assert!(!status.is_detached_head());
        let paths = status.partially_staged_paths();
        assert_eq!(paths.len(), 2);
        assert!(paths.contains("a.txt"));
        assert!(paths.contains("b.txt"));

        status.current_branch = None;
        status.is_detached = true;
        assert_eq!(status.branch_name(), None);
        assert!(status.is_detached_head());
    }

    #[test]
    fn ref_name_matches_python_prefixed_equality() {
        for prefix in ["local:", "remote:", "tag:", "head:"] {
            let prefixed = RefName::new(format!("{prefix}main"));
            assert_eq!(prefixed, "main");
            assert_eq!("main", prefixed);
            assert_eq!(prefixed, String::from("main"));
            assert_eq!(String::from("main"), prefixed);
            assert_eq!(prefixed, RefName::new("main"));
            assert_eq!(RefName::new("main"), prefixed);
            assert!(prefixed == "main");
            assert!("main" == prefixed);
        }

        let refname = RefName::new("local:main");
        assert_eq!(refname, "local:main");
        assert_ne!(refname, "dev");
        assert_ne!(refname, "local:dev");
        // Only one prefix is stripped: nested prefixes stay intact.
        assert_eq!(RefName::new("local:tag:v1"), "tag:v1");
        assert_ne!(RefName::new("local:tag:v1"), "v1");
        // Unknown prefixes are not stripped.
        assert_ne!(RefName::new("origin:main"), "main");
        // Equality is symmetric for direct comparisons but not transitive
        // across different prefixes, exactly like Python's implementation.
        assert_eq!(RefName::new("local:main"), "main");
        assert_eq!(RefName::new("tag:main"), "main");
        assert_ne!(RefName::new("local:main"), RefName::new("tag:main"));
    }

    #[test]
    fn ref_name_hashes_exact_string_like_python_str_hash() {
        let prefixed = RefName::new("local:main");
        let bare = RefName::new("main");
        assert_eq!(hash_of(&prefixed), hash_of(&"local:main"));
        assert_eq!(hash_of(&bare), hash_of(&"main"));
        assert_ne!(hash_of(&prefixed), hash_of(&bare));

        // HashMap lookups only match the exact string because hashes differ.
        let mut map: HashMap<RefName, i32> = HashMap::new();
        map.insert(prefixed.clone(), 7);
        assert_eq!(map.get(&prefixed), Some(&7));
        assert_eq!(map.get(&bare), None);
    }

    #[test]
    fn ref_name_string_like_behavior() {
        let name = RefName::new("tag:v1.0");
        assert_eq!(name.as_str(), "tag:v1.0");
        assert_eq!(name.to_string(), "tag:v1.0");
        assert_eq!(name.len(), 8);
        assert!(name.starts_with("tag:"));
        assert_eq!(RefName::from("local:dev"), RefName("local:dev".to_string()));
        assert_eq!(RefName::from(String::from("head:abc")), "abc");
        assert_eq!(RefName::default().as_str(), "");
    }

    #[test]
    fn commit_alias_properties_and_ref_equality() {
        let commit = Commit {
            sha: "deadbeef".to_string(),
            message: "Initial commit".to_string(),
            author_name: "Ada".to_string(),
            author_email: "ada@example.com".to_string(),
            author_date: "2026-01-01T00:00:00Z".to_string(),
            parent_shas: vec![],
            refs: vec![RefName::new("local:main"), RefName::new("tag:v1")],
        };
        assert_eq!(commit.author(), "Ada");
        assert_eq!(commit.hex(), "deadbeef");
        assert_eq!(commit.refs[0], "main");
        assert_eq!(commit.refs[1], "v1");

        let same = commit.clone();
        assert_eq!(commit, same);
        let mut different = commit.clone();
        different.parent_shas.push("parent".to_string());
        assert_ne!(commit, different);
    }

    #[test]
    fn diff_models_construct_and_compare_nested_values() {
        let line = DiffLine {
            content: "hello".to_string(),
            origin: "+".to_string(),
            old_lineno: None,
            new_lineno: Some(1),
        };
        let hunk = Hunk {
            id: "h1".to_string(),
            old_start: 0,
            old_count: 0,
            new_start: 1,
            new_count: 1,
            lines: vec![line.clone()],
        };
        let diff = Diff {
            path: "a.txt".to_string(),
            is_binary: false,
            hunks: vec![hunk.clone()],
            is_truncated: false,
            total_lines: 1,
            truncated_reason: None,
        };
        assert_eq!(diff.hunks[0], hunk);
        assert_eq!(diff.hunks[0].lines[0], line);

        let payload = DiffLoadPayload {
            request_id: 42,
            path: "a.txt".to_string(),
            staged: true,
            diff: Some(diff.clone()),
            error_message: None,
            commit_sha: None,
            title: String::new(),
            read_only: false,
        };
        assert_eq!(payload.diff.as_ref(), Some(&diff));
        let mut payload2 = payload.clone();
        payload2.read_only = true;
        assert_ne!(payload, payload2);
    }

    #[test]
    fn log_page_compares_commits_with_ref_names() {
        let commit = Commit {
            sha: "c1".to_string(),
            message: "msg".to_string(),
            author_name: "A".to_string(),
            author_email: "a@b.c".to_string(),
            author_date: "2026-01-01".to_string(),
            parent_shas: vec![],
            refs: vec![RefName::new("local:main")],
        };
        let page = LogPage {
            commits: vec![commit],
            next_cursor_sha: None,
            has_more: false,
            scanned_count: 0,
        };
        let same = LogPage {
            commits: vec![Commit {
                refs: vec![RefName::new("main")],
                ..page.commits[0].clone()
            }],
            next_cursor_sha: None,
            has_more: false,
            scanned_count: 0,
        };
        assert_eq!(page, same);
    }

    #[test]
    fn path_based_models_use_path_buf() {
        let clone = CloneResult {
            path: PathBuf::from("/tmp/repo"),
        };
        assert_eq!(clone.path, PathBuf::from("/tmp/repo"));
        assert_ne!(
            clone,
            CloneResult {
                path: PathBuf::from("/tmp/other")
            }
        );

        let bundle = BundleInfo {
            path: PathBuf::from("/tmp/backup.bundle"),
            is_valid: true,
            prerequisites: vec!["abc".to_string()],
            references: vec!["refs/heads/main".to_string()],
        };
        assert_eq!(bundle.references, vec!["refs/heads/main".to_string()]);
    }

    #[test]
    fn log_filter_and_sidebar_tree_defaults() {
        let filter = LogFilter::default();
        assert_eq!(filter.author, None);
        assert_eq!(filter.message_substring, None);
        assert_eq!(filter.date_from, None);
        assert_eq!(filter.date_to, None);
        assert_eq!(filter.path, None);

        let tree = RefSidebarTree::default();
        assert!(tree.local_branches.is_empty());
        assert!(tree.remote_branches.is_empty());
        assert!(tree.tags.is_empty());
        assert!(tree.stashes.is_empty());
        assert_eq!(tree, RefSidebarTree::default());
    }

    #[test]
    fn remote_info_fetch_url_alias_and_optional_fields() {
        let remote = RemoteInfo {
            name: "origin".to_string(),
            url: "https://example.com/repo.git".to_string(),
            last_fetch_at: None,
            is_reachable: None,
        };
        assert_eq!(remote.fetch_url(), "https://example.com/repo.git");
        let fetched = RemoteInfo {
            last_fetch_at: Some("2026-01-01T00:00:00Z".to_string()),
            is_reachable: Some(false),
            ..remote.clone()
        };
        assert_ne!(remote, fetched);
        assert_eq!(fetched.is_reachable, Some(false));
    }

    #[test]
    fn frozen_leaf_models_are_hashable() {
        let lock = LFSLock {
            lock_id: "id1".to_string(),
            path: "big.bin".to_string(),
            owner: "ada".to_string(),
        };
        assert_eq!(hash_of(&lock), hash_of(&lock.clone()));

        let stats = CommitGraphStats {
            written: true,
            duration_ms: 12,
            skipped_reason: None,
            graph_file_size_bytes: 4096,
        };
        assert_eq!(hash_of(&stats), hash_of(&stats.clone()));

        let watcher = WatcherStatusInfo {
            mode: "polling".to_string(),
            is_fallback: true,
            watched_paths: vec!["/repo".to_string()],
            reason: Some("inotify unavailable".to_string()),
        };
        assert_eq!(hash_of(&watcher), hash_of(&watcher.clone()));

        let key = SigningKey {
            key_id: "k".to_string(),
            key_type: "ssh".to_string(),
            display_name: "Ada".to_string(),
            fingerprint: "SHA256:abc".to_string(),
            email: None,
        };
        assert_eq!(hash_of(&key), hash_of(&key.clone()));

        let mut cache = HashSet::new();
        cache.insert(key.clone());
        assert!(cache.contains(&key));
    }

    #[test]
    fn sparse_and_workspace_models_use_vecs_and_json_values() {
        let sparse = SparseCheckoutState {
            enabled: true,
            cone_mode: true,
            directories: vec!["src".to_string(), "tests".to_string()],
            partial_filter: None,
        };
        assert_eq!(sparse.directories.len(), 2);
        assert_eq!(hash_of(&sparse), hash_of(&sparse.clone()));

        let entry = TreeDirectoryEntry {
            name: "src".to_string(),
            rel_path: "src".to_string(),
            has_children: true,
            is_selected: false,
        };
        assert_eq!(entry.rel_path, "src");

        let session = WorkspaceSession {
            session_name: "work".to_string(),
            repo_paths: vec!["/repo".to_string()],
            active_index: 1,
            tabs: vec![serde_json::json!({"kind": "history", "id": 3})],
        };
        let same = WorkspaceSession {
            tabs: vec![serde_json::json!({"kind": "history", "id": 3})],
            ..session.clone()
        };
        assert_eq!(session, same);
        let mut other = session.clone();
        other.tabs.push(serde_json::json!({"kind": "diff"}));
        assert_ne!(session, other);
    }

    #[test]
    fn branch_tag_stash_and_sync_models() {
        let branch = BranchInfo {
            name: "main".to_string(),
            is_head: true,
            upstream_name: Some("origin/main".to_string()),
            ahead: 1,
            behind: 2,
            target_oid: "abc".to_string(),
        };
        let tag = TagInfo {
            name: "v1.0".to_string(),
            target_oid: "def".to_string(),
            message: Some("release".to_string()),
            tagger_date: Some("2026-01-01".to_string()),
        };
        let stash = StashEntry {
            index: 0,
            message: "WIP".to_string(),
            oid: "ghi".to_string(),
            timestamp: None,
        };
        let tree = RefSidebarTree {
            local_branches: vec![branch.clone()],
            remote_branches: vec![],
            tags: vec![tag.clone()],
            stashes: vec![stash.clone()],
        };
        assert_eq!(tree.local_branches[0], branch);
        assert_eq!(tree.tags[0], tag);
        assert_eq!(tree.stashes[0], stash);

        let sync = BranchSyncStatus {
            branch_name: "main".to_string(),
            upstream_name: None,
            ahead: 0,
            behind: 0,
            is_detached: false,
        };
        let payload = SyncStatusPayload {
            request_id: 9,
            repo_path: "/repo".to_string(),
            status: sync.clone(),
        };
        assert_eq!(payload.status, sync);
        assert_eq!(hash_of(&payload), hash_of(&payload.clone()));
    }

    #[test]
    fn undo_and_oplog_models_defaults_are_explicit_values() {
        let inspection = UndoCommitInspection {
            head_oid: "head".to_string(),
            short_oid: "hea".to_string(),
            subject: "subject".to_string(),
            description: "description".to_string(),
            author_name: "Ada".to_string(),
            author_email: "ada@example.com".to_string(),
            timestamp: 1700000000,
            parent_oids: vec!["p1".to_string(), "p2".to_string()],
            is_root_commit: false,
            is_merge_commit: true,
            is_pushed_to_upstream: false,
            upstream_name: None,
            was_amended: false,
            pre_amend_oid: None,
            has_staged_changes: false,
            has_unstaged_changes: false,
            is_detached_head: false,
        };
        assert_eq!(inspection.parent_oids.len(), 2);
        assert_eq!(inspection.timestamp, 1700000000);

        let result = UndoCommitResult {
            status: "undone_soft".to_string(),
            previous_head_oid: "head".to_string(),
            new_head_oid: None,
            restored_subject: "subject".to_string(),
            restored_description: "description".to_string(),
            snapshot_id: None,
            backup_branch_name: None,
        };
        assert_eq!(result.new_head_oid, None);

        let entry = OpLogEntry {
            op_id: 1,
            repo_path: "/repo".to_string(),
            op_type: "commit".to_string(),
            description: "commit".to_string(),
            timestamp: "2026-01-01T00:00:00Z".to_string(),
            before_head_oid: None,
            after_head_oid: Some("head".to_string()),
            branch_ref: Some("refs/heads/main".to_string()),
            ref_deltas_json: "{}".to_string(),
            snapshot_oid: None,
            is_undone: false,
        };
        assert_eq!(entry.ref_deltas_json, "{}");
        assert!(!entry.is_undone);

        let prediction = ConflictPredictionResult {
            base_ref: "main".to_string(),
            target_ref: "feature".to_string(),
            clean_merge: false,
            tree_oid: None,
            conflicting_files: vec!["a.txt".to_string()],
        };
        assert_eq!(prediction.conflicting_files, vec!["a.txt".to_string()]);
    }

    #[test]
    fn canonical_reaction_emojis_preserve_values_and_order() {
        assert_eq!(CANONICAL_REACTION_EMOJIS.len(), 8);
        assert_eq!(CANONICAL_REACTION_EMOJIS[0], ("+1", "👍"));
        assert_eq!(CANONICAL_REACTION_EMOJIS[1], ("-1", "👎"));
        assert_eq!(CANONICAL_REACTION_EMOJIS[2], ("laugh", "😄"));
        assert_eq!(CANONICAL_REACTION_EMOJIS[3], ("hooray", "🎉"));
        assert_eq!(CANONICAL_REACTION_EMOJIS[4], ("confused", "😕"));
        // "heart" includes U+FE0F (variation selector-16) exactly as Python.
        assert_eq!(CANONICAL_REACTION_EMOJIS[5], ("heart", "❤️"));
        assert_eq!(CANONICAL_REACTION_EMOJIS[6], ("rocket", "🚀"));
        assert_eq!(CANONICAL_REACTION_EMOJIS[7], ("eyes", "👀"));

        assert_eq!(canonical_reaction_emoji("+1"), Some("👍"));
        assert_eq!(canonical_reaction_emoji("heart"), Some("❤️"));
        assert_eq!(canonical_reaction_emoji("unknown"), None);
    }

    #[test]
    fn target_number_distinguishes_ints_and_strings() {
        let int_number = TargetNumber::from(42);
        let str_number = TargetNumber::from("42");
        assert_ne!(int_number, str_number);
        assert_eq!(int_number, TargetNumber::Int(42));
        assert_eq!(str_number, TargetNumber::Str("42".to_string()));
        assert_eq!(int_number.to_string(), "42");
        assert_eq!(str_number.to_string(), "42");
        assert_eq!(TargetNumber::from(String::from("abc")).to_string(), "abc");
        assert_eq!(hash_of(&int_number), hash_of(&TargetNumber::Int(42)));
        assert_ne!(hash_of(&int_number), hash_of(&str_number));
    }

    #[test]
    fn forge_models_construct_with_defaults_and_nested_collections() {
        let reaction = ReactionSummary {
            reaction_code: "+1".to_string(),
            emoji: "👍".to_string(),
            count: 2,
            users: vec!["ada".to_string(), "grace".to_string()],
            viewer_has_reacted: true,
            viewer_reaction_id: Some("r1".to_string()),
        };
        let comment = ForgeComment {
            id: "c1".to_string(),
            target_type: "pr".to_string(),
            target_number: TargetNumber::Int(12),
            author: "ada".to_string(),
            author_avatar_url: String::new(),
            author_role: String::new(),
            body: "looks good".to_string(),
            created_at: "2026-01-01T00:00:00Z".to_string(),
            updated_at: String::new(),
            in_reply_to_id: None,
            thread_id: Some("t1".to_string()),
            is_resolved: false,
            is_outdated: false,
            file_path: Some("src/lib.rs".to_string()),
            diff_line: Some(10),
            diff_side: "RIGHT".to_string(),
            diff_hunk: String::new(),
            review_state: Some("COMMENTED".to_string()),
            reactions: vec![reaction.clone()],
            viewer_can_edit: false,
            html_url: "https://example.com/comment".to_string(),
            commit_sha: None,
        };
        assert_eq!(comment.reactions[0], reaction);
        assert_eq!(comment.diff_side, "RIGHT");

        let event = ForgeTimelineEvent {
            id: "e1".to_string(),
            event_type: "labeled".to_string(),
            actor: "grace".to_string(),
            created_at: "2026-01-01T00:00:00Z".to_string(),
            summary_text: "added bug".to_string(),
            linked_sha: None,
            linked_number: Some(12),
            label_name: Some("bug".to_string()),
            label_color: Some("ff0000".to_string()),
        };
        let thread = ConversationThread {
            repo_slug: "owner/repo".to_string(),
            target_type: "pr".to_string(),
            target_number: TargetNumber::Int(12),
            op_comment: comment.clone(),
            comments: vec![comment.clone()],
            timeline_events: vec![event.clone()],
            participants: vec!["ada".to_string()],
            fetched_at: "2026-01-01T00:00:00Z".to_string(),
        };
        assert_eq!(thread.comments[0], comment);
        assert_eq!(thread.timeline_events[0], event);
        assert_eq!(hash_of(&thread), hash_of(&thread.clone()));

        let candidate = MentionCandidate {
            kind: "issue".to_string(),
            key: "#12".to_string(),
            title: "Bug".to_string(),
            subtitle: String::new(),
            state: "open".to_string(),
        };
        assert_eq!(candidate.subtitle, "");

        let review = PRReviewComment {
            comment_id: "c1".to_string(),
            thread_id: "t1".to_string(),
            path: "src/lib.rs".to_string(),
            line: 10,
            author: "ada".to_string(),
            body: "nit".to_string(),
            created_at: "2026-01-01T00:00:00Z".to_string(),
            is_resolved: false,
        };
        assert!(!review.is_resolved);
    }

    #[test]
    fn progress_event_holds_optional_counts_and_rates() {
        let event = ProgressEvent {
            overall_percent: 50,
            phase_percent: 25,
            phase_name: "Receiving objects".to_string(),
            current_count: None,
            total_count: Some(100),
            transfer_bytes: "1.2 MiB".to_string(),
            transfer_rate: "300 KiB/s".to_string(),
            raw_line: "Receiving objects: 50%".to_string(),
            is_determinate: true,
        };
        assert_eq!(event.current_count, None);
        assert_eq!(event.total_count, Some(100));
        assert!(event.is_determinate);
        assert_eq!(hash_of(&event), hash_of(&event.clone()));
    }

    #[test]
    fn disaster_recovery_models_construct_and_compare() {
        let spec = DisasterCategorySpec {
            category_id: "detached".to_string(),
            icon_name: "warning".to_string(),
            title: "Detached HEAD".to_string(),
            subtitle: "Not on a branch".to_string(),
        };
        let finding = DisasterFinding {
            disaster_id: "d1".to_string(),
            category_id: spec.category_id.clone(),
            priority_tier: 1,
            severity: "high".to_string(),
            title: "Detached HEAD".to_string(),
            mommy_scolding_quote: "quote".to_string(),
            what_happened: "what".to_string(),
            why_standard_git_is_stuck: "why".to_string(),
            how_wrench_fixes_it: "how".to_string(),
            affected_items: vec!["HEAD".to_string()],
            is_auto_detected: true,
            recommended_fix_id: "fix1".to_string(),
            supports_surgical_fix: true,
            recommends_out_of_standard_reclone: false,
        };
        assert_eq!(spec.category_id, finding.category_id);

        let plan = CompoundRescuePlan {
            active_findings: vec![finding.clone()],
            ordered_fix_ids: vec!["fix1".to_string()],
            disappointment_level: 2,
            mommy_headline: "headline".to_string(),
            mommy_compound_lecture: "lecture".to_string(),
            can_auto_heal_in_place: true,
            recommends_nuclear_out_of_standard: false,
            merged_unpushed_history_rewrite: false,
        };
        assert_eq!(plan.active_findings[0], finding);
        assert_eq!(hash_of(&plan), hash_of(&plan.clone()));

        let rescue = RemoteRescueState {
            repo_path: "/repo".to_string(),
            remote_name: "origin".to_string(),
            remote_url: "https://example.com/repo.git".to_string(),
            target_branch: "main".to_string(),
            remote_head_oid: "r".to_string(),
            remote_head_subject: "remote".to_string(),
            remote_head_author: "Ada".to_string(),
            remote_head_date: "2026-01-01".to_string(),
            local_head_oid: "l".to_string(),
            unpushed_commit_count: 1,
            working_files_to_backup_count: 2,
            working_files_total_bytes: 123,
            modified_or_untracked_sample: vec!["a.txt".to_string()],
            has_active_lfs_hooks_or_filters: false,
            remote_reachable: true,
            error_message: None,
        };
        assert_eq!(rescue.working_files_total_bytes, 123);

        let result = DisasterRecoveryResult {
            success: true,
            fix_id: "fix1".to_string(),
            summary: "fixed".to_string(),
            details: String::new(),
            backup_archive_path: None,
            restored_file_count: 0,
            remote_head_oid: String::new(),
        };
        assert!(result.success);

        let candidate = UnlinkedRepoRemoteCandidate {
            repo_id: 7,
            repo_path: "/repo".to_string(),
            repo_display_name: "repo".to_string(),
            remote_name: "origin".to_string(),
            remote_url: "https://example.com/repo.git".to_string(),
            detected_provider: "github".to_string(),
            host_domain: "github.com".to_string(),
            owner_slug: "owner".to_string(),
            repo_slug: "repo".to_string(),
            is_ssh_remote: true,
            matching_account_ids: vec![1, 2],
        };
        assert_eq!(candidate.matching_account_ids, vec![1, 2]);

        let guide = ForgeProviderSetupGuide {
            provider: "github".to_string(),
            display_name: "GitHub".to_string(),
            supports_oauth_device_flow: true,
            token_creation_url_template: "https://github.com/settings/tokens".to_string(),
            required_scopes_summary: "repo".to_string(),
            supports_ssh_key_upload_api: true,
        };
        assert!(guide.supports_oauth_device_flow);
    }

    #[test]
    fn remaining_models_preserve_field_shapes() {
        let stat = FileStat {
            path: "a".to_string(),
            change_type: "modified".to_string(),
            additions: 3,
            deletions: 1,
        };
        assert_eq!(stat.additions - stat.deletions, 2);

        let label = RefLabel {
            name: "main".to_string(),
            kind: "branch".to_string(),
        };
        assert_eq!(label.kind, "branch");

        let blame = BlameLine {
            line_no: 1,
            commit_sha: "abc".to_string(),
            author: "Ada".to_string(),
            line_content: "fn main() {}".to_string(),
        };
        assert_eq!(blame.line_no, 1);

        let merge = MergeResult {
            status: "conflict".to_string(),
            commit_sha: None,
            conflicted_files: vec!["a".to_string()],
        };
        assert_eq!(merge.conflicted_files.len(), 1);

        let rebase = RebaseResult {
            status: "complete".to_string(),
            conflicted_files: vec![],
        };
        assert_eq!(rebase.status, "complete");

        let remote = Remote {
            name: "origin".to_string(),
            url: "u".to_string(),
        };
        assert_eq!(remote.url, "u");

        let reflog = ReflogEntry {
            sha: "abc".to_string(),
            message: "commit".to_string(),
            timestamp: "2026-01-01".to_string(),
        };
        assert_eq!(reflog.timestamp, "2026-01-01");

        let submodule = Submodule {
            path: "sub".to_string(),
            url: "u".to_string(),
            initialized: true,
        };
        let submodule_status = SubmoduleStatus {
            path: "sub".to_string(),
            current_commit: "abc".to_string(),
            is_dirty: false,
        };
        assert!(submodule.initialized);
        assert!(!submodule_status.is_dirty);

        let lfs = LfsFileStatus {
            path: "big.bin".to_string(),
            is_pointer: true,
            oid: Some("oid".to_string()),
            size: Some(1024),
            is_locked: false,
            locked_by: None,
        };
        assert_eq!(lfs.size, Some(1024));

        let todo = RebaseTodoEntry {
            action: "pick".to_string(),
            oid: "abc".to_string(),
            short_oid: "abc".to_string(),
            summary: "s".to_string(),
            author: "Ada".to_string(),
            new_message: None,
        };
        assert_eq!(todo.action, "pick");

        let worktree = WorktreeInfo {
            path: "/repo".to_string(),
            head_oid: "abc".to_string(),
            branch_name: Some("main".to_string()),
            is_bare: false,
            is_locked: false,
            lock_reason: None,
            is_prunable: false,
            is_main: true,
            is_detached: false,
        };
        assert!(worktree.is_main);

        let signature = SignatureStatus {
            oid: "abc".to_string(),
            state: "verified".to_string(),
            signer: Some("Ada".to_string()),
            key_fingerprint: Some("fp".to_string()),
            key_type: Some("ssh".to_string()),
            validity_details: None,
        };
        assert_eq!(signature.state, "verified");

        let stats = RefCacheStats {
            hits: 1,
            misses: 2,
            evictions: 3,
            entry_count: 4,
        };
        assert_eq!(stats.entry_count, 4);
    }
}
