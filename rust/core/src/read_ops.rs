//! Port of `src/wrench/core/read_ops.py` (Phase 3 Step 3.3).
//!
//! Git read operations (status, diff, log helpers, blame, ref metadata) backed
//! by `git2`/libgit2 with the same CLI fallbacks as the Python implementation.
//!
//! Wiring notes:
//! - `read_cli_fallbacks.py` and `read_diff_parse.py` are ported at
//!   [`crate::read_cli_fallbacks`] / [`crate::read_diff_parse`]; every moved
//!   name is re-exported here to mirror the Python module's re-export surface.
//! - `blake2` is the crate-private `blake2b(digest_size=16)` helper.
//! - `read_log.py` is a separate port (still pending); its re-exports are not
//!   wired here yet. `_commit_from_pygit2` is reproduced inline for
//!   [`get_commit`] so this module does not depend on `read_log`.
//!
//! Known Rust-vs-pygit2 adaptation: `RepoHandle` no longer carries an open
//! pygit2 repository object, so `_borrow_or_open_repo` always opens a fresh
//! libgit2 handle (the same fallback path `read_ops.py` uses across threads).

use std::collections::HashMap;
use std::ffi::OsStr;
use std::fs::Metadata;
use std::io::ErrorKind;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::sync::{Mutex, OnceLock};

use git2::{
    Blob, BranchType, Commit as Git2Commit, Diff as Git2Diff, DiffFlags, Index, ObjectType, Oid,
    Patch, ReferenceType, Repository, RepositoryState, Status, Tree,
};

use crate::blake2::{blake2b_16, hex_encode};
use crate::engine_signing::RepoInput;
use crate::errors::{CoreError, WrenchGitError, WrenchRepoNotFoundError};
use crate::models::{
    BlameLine, BranchInfo, BranchSyncStatus, Commit, Diff, FileChange, FileStat, RefCacheStats,
    RefLabel, RefSidebarTree, RepoStatus, StashEntry, TagInfo, UndoCommitInspection,
};
use crate::paths::{resolve_common_git_dir, resolve_git_dir};
use crate::RepoHandle;

pub use crate::read_cli_fallbacks::{
    git_commit_file_stats_fallback, git_read_env, git_status_sparse, run_git_diff_fallback,
    GIT_NAME_STATUS_MAP, PORCELAIN_CONFLICT_CODES, PORCELAIN_STAGED_MAP, PORCELAIN_UNSTAGED_MAP,
};
pub use crate::read_diff_parse::{hunk_hdr_regex, parse_git_unified_diff, patch_to_diff};

// Python `pygit2` filemode constants.
const GIT_FILEMODE_BLOB: i32 = 0o100644;
const GIT_FILEMODE_BLOB_EXECUTABLE: i32 = 0o100755;
const GIT_FILEMODE_COMMIT: i32 = 0o160000;

const MAX_IN_MEMORY_BLOB_BYTES: u64 = 16 * 1024 * 1024;
const REF_CACHE_MAX_ENTRIES: usize = 64;

// ---------------------------------------------------------------------------
// libgit2 cache limits (OPT-11)
// ---------------------------------------------------------------------------

const LIBGIT2_MWINDOW_MAPPED_LIMIT: usize = 48 * 1024 * 1024;
static LIBGIT2_CACHE_MAX_BYTES: AtomicUsize = AtomicUsize::new(32 * 1024 * 1024);
static LIBGIT2_LIMITS_APPLIED: AtomicBool = AtomicBool::new(false);
static LIBGIT2_LIMITS_LOCK: Mutex<()> = Mutex::new(());

/// Configure a warm 32 MB LRU object cache and 48 MB mmap window limit in
/// libgit2 (port of `configure_libgit2_cache_limits`).
pub fn configure_libgit2_cache_limits(force: bool) {
    let _guard = LIBGIT2_LIMITS_LOCK
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner());
    if LIBGIT2_LIMITS_APPLIED.load(Ordering::SeqCst) && !force {
        return;
    }
    let cache_max_bytes = LIBGIT2_CACHE_MAX_BYTES.load(Ordering::SeqCst);
    unsafe {
        if let Err(exc) = git2::opts::set_cache_max_size(cache_max_bytes as isize) {
            log::debug!("libgit2 cache_max_size unavailable: {}", exc);
        }
        if let Err(exc) =
            git2::opts::set_mwindow_mapped_limit(LIBGIT2_MWINDOW_MAPPED_LIMIT)
        {
            log::debug!("libgit2 mwindow_mapped_limit unavailable: {}", exc);
        }
    }
    LIBGIT2_LIMITS_APPLIED.store(true, Ordering::SeqCst);
}

/// Enforce OPT-11 libgit2 32MB cache cap and mwindow limit (port of
/// `configure_libgit2_memory_limits`). Rust has no default args; the Python
/// default is `max_cache_mb = 32`.
pub fn configure_libgit2_memory_limits(max_cache_mb: i64) {
    let bytes = (max_cache_mb * 1024 * 1024).max(0) as usize;
    LIBGIT2_CACHE_MAX_BYTES.store(bytes, Ordering::SeqCst);
    configure_libgit2_cache_limits(true);
}

// ---------------------------------------------------------------------------
// Internal repository helpers
// ---------------------------------------------------------------------------

fn open_repo(path: &Path) -> Result<Repository, CoreError> {
    Repository::open(path).map_err(|err| {
        CoreError::RepoNotFound(WrenchRepoNotFoundError::new(err.message().to_string()))
    })
}

fn core_git_error(err: git2::Error) -> CoreError {
    CoreError::WrenchGit(WrenchGitError::new(err.message().to_string()))
}

pub(crate) fn is_head_unborn(repo: &Repository) -> bool {
    match repo.head() {
        Ok(_) => false,
        Err(err) => matches!(
            err.code(),
            git2::ErrorCode::UnbornBranch | git2::ErrorCode::NotFound
        ),
    }
}

fn find_commit_obj<'r>(repo: &'r Repository, sha: &str) -> Option<Git2Commit<'r>> {
    if let Ok(oid) = Oid::from_str(sha) {
        if let Ok(commit) = repo.find_commit(oid) {
            return Some(commit);
        }
    }
    // pygit2's Repository.get() also resolves unambiguous hex prefixes.
    repo.find_commit_by_prefix(sha).ok()
}

fn empty_diff(path: &str) -> Diff {
    Diff {
        path: path.to_string(),
        is_binary: false,
        hunks: Vec::new(),
        is_truncated: false,
        total_lines: 0,
        truncated_reason: None,
    }
}

fn empty_diff_with_binary(path: &str, is_binary: bool) -> Diff {
    Diff {
        path: path.to_string(),
        is_binary,
        hunks: Vec::new(),
        is_truncated: false,
        total_lines: 0,
        truncated_reason: None,
    }
}

fn is_regular_blob_mode(mode: i32) -> bool {
    mode == GIT_FILEMODE_BLOB || mode == GIT_FILEMODE_BLOB_EXECUTABLE
}

fn is_sparse_checkout_active(repo_path: &Path) -> bool {
    let git_dir = match resolve_git_dir(repo_path) {
        Ok(path) => path,
        Err(exc) => {
            log::debug!(
                "Unable to resolve git dir for sparse status check: {}",
                exc
            );
            return false;
        }
    };
    if !git_dir.join("info").join("sparse-checkout").is_file() {
        return false;
    }
    // Reopen libgit2 cleanly so cached config never hides a toggle the user
    // just flipped.
    match Repository::open(repo_path) {
        Ok(fresh_repo) => fresh_repo
            .config()
            .ok()
            .and_then(|cfg| cfg.get_bool("core.sparsecheckout").ok())
            .unwrap_or(false),
        Err(exc) => {
            log::debug!("Sparse checkout config check fell back to False: {}", exc);
            false
        }
    }
}

fn repo_uses_diff_filters(repo: &Repository, repo_path: &Path) -> bool {
    if repo_path.join(".gitattributes").is_file() {
        return true;
    }
    match resolve_git_dir(repo_path) {
        Ok(git_dir) => {
            if git_dir.join("info").join("attributes").is_file() {
                return true;
            }
        }
        Err(exc) => log::debug!(
            "Skipping gitattributes check for '{}': {}",
            repo_path.display(),
            exc
        ),
    }
    let autocrlf = repo.config().ok().and_then(|cfg| {
        if let Ok(value) = cfg.get_string("core.autocrlf") {
            Some(value)
        } else if let Ok(value) = cfg.get_bool("core.autocrlf") {
            Some(if value { "true" } else { "false" }.to_string())
        } else {
            None
        }
    });
    match autocrlf {
        Some(value) => {
            let lower = value.trim().to_lowercase();
            lower == "true" || lower == "input"
        }
        None => false,
    }
}

fn is_filemode_enabled(repo: &Repository) -> bool {
    repo.config()
        .ok()
        .and_then(|cfg| cfg.get_bool("core.filemode").ok())
        .unwrap_or(true)
}

// ---------------------------------------------------------------------------
// Path validation + resolution
// ---------------------------------------------------------------------------

/// Resolve a path like Python's `Path.resolve()` with `strict=False`: resolve
/// symlinks for the longest existing prefix and append the rest lexically.
fn resolve_non_strict(path: &Path) -> std::io::Result<PathBuf> {
    let mut base = if path.as_os_str().is_empty() {
        PathBuf::from(".")
    } else {
        path.to_path_buf()
    };
    let mut suffix: Vec<std::ffi::OsString> = Vec::new();
    loop {
        match std::fs::canonicalize(&base) {
            Ok(mut resolved) => {
                for part in suffix.iter().rev() {
                    resolved.push(part);
                }
                return Ok(resolved);
            }
            Err(err) => {
                let Some(name) = base.file_name().map(|n| n.to_os_string()) else {
                    return Err(err);
                };
                suffix.push(name);
                if !base.pop() {
                    return Err(err);
                }
                if base.as_os_str().is_empty() {
                    base = PathBuf::from(".");
                }
            }
        }
    }
}

fn validate_repo_rel_path(repo_path: &Path, rel_path: &str) -> Option<PathBuf> {
    if rel_path.is_empty() {
        return None;
    }
    if rel_path
        .chars()
        .any(|ch| ch == '\0' || (ch as u32) < 32 || (ch as u32) == 127)
    {
        return None;
    }
    let norm = rel_path.replace('\\', "/");
    if norm.starts_with('/') || Path::new(rel_path).is_absolute() {
        return None;
    }
    let parts: Vec<&str> = norm.split('/').collect();
    if parts
        .iter()
        .any(|seg| seg.is_empty() || *seg == "." || *seg == "..")
    {
        return None;
    }
    let repo_root = resolve_non_strict(repo_path).ok()?;
    let mut candidate = repo_root.clone();
    for part in parts {
        candidate.push(part);
    }
    let parent = candidate.parent()?;
    let resolved_parent = resolve_non_strict(parent).ok()?;
    if !resolved_parent.starts_with(&repo_root) {
        return None;
    }
    Some(candidate)
}

// ---------------------------------------------------------------------------
// Status
// ---------------------------------------------------------------------------

/// Get the full working-tree and index status of a repo (port of `get_status`).
pub fn get_status(repo: &RepoHandle) -> Result<RepoStatus, CoreError> {
    let r = open_repo(&repo.path)?;
    if r.is_bare() {
        let path_str = repo.path.to_string_lossy().into_owned();
        let is_hub = match wrench_storage::settings_registry::peek_settings_registry() {
            Some(reg) => reg.is_enabled("worktrees.bare_hub.enabled", Some(path_str.as_str())),
            None => true,
        };
        return Ok(RepoStatus {
            staged: Vec::new(),
            unstaged: Vec::new(),
            untracked: Vec::new(),
            current_branch: None,
            is_detached: false,
            ahead: 0,
            behind: 0,
            has_conflicts: false,
            is_bare: true,
            is_bare_hub: is_hub,
            detached_head_sha: None,
            head_sha: None,
            merge_in_progress: false,
            rebase_in_progress: false,
            partially_staged: Vec::new(),
        });
    }

    if let Ok(mut index) = r.index() {
        if let Err(exc) = index.read(false) {
            log::debug!("Failed reading index in get_status: {}", exc);
        }
    }

    let head_is_unborn = is_head_unborn(&r);
    let mut is_detached = r.head_detached().unwrap_or(false);
    let current_branch: Option<String>;
    let mut detached_head_sha: Option<String> = None;

    if head_is_unborn {
        is_detached = false;
        current_branch = Some(match r.find_reference("HEAD") {
            Ok(head_ref) => {
                if let Ok(Some(sym)) = head_ref.symbolic_target() {
                    if let Some(rest) = sym.strip_prefix("refs/heads/") {
                        rest.to_string()
                    } else {
                        sym.to_string()
                    }
                } else if let Some(target) = head_ref.target() {
                    target.to_string()
                } else {
                    String::new()
                }
            }
            Err(exc) => {
                log::debug!("Could not resolve HEAD target, assuming 'main': {}", exc);
                "main".to_string()
            }
        });
    } else if is_detached {
        current_branch = None;
        detached_head_sha = r
            .head()
            .ok()
            .and_then(|head| head.target())
            .map(|oid| oid.to_string());
    } else {
        current_branch = r
            .head()
            .ok()
            .and_then(|head| head.shorthand().ok().map(|s| s.to_string()));
    }

    let mut ahead: i64 = 0;
    let mut behind: i64 = 0;
    if !head_is_unborn && !is_detached {
        if let Some(branch_name) = current_branch.as_deref() {
            if let Ok(branch) = r.find_branch(branch_name, BranchType::Local) {
                if let Ok(upstream) = branch.upstream() {
                    if let (Some(local_oid), Some(upstream_oid)) =
                        (branch.get().target(), upstream.get().target())
                    {
                        if let Ok((a, b)) = r.graph_ahead_behind(local_oid, upstream_oid) {
                            ahead = a as i64;
                            behind = b as i64;
                        }
                    }
                }
            }
        }
    }

    let mut has_conflicts = false;
    match r.index() {
        Ok(index) => {
            if index.has_conflicts() {
                has_conflicts = true;
            }
        }
        Err(exc) => log::debug!("Failed checking index conflicts: {}", exc),
    }

    let repo_state = r.state();
    let merge_in_progress = matches!(repo_state, RepositoryState::Merge);
    let rebase_in_progress = matches!(
        repo_state,
        RepositoryState::Rebase
            | RepositoryState::RebaseInteractive
            | RepositoryState::RebaseMerge
            | RepositoryState::ApplyMailboxOrRebase
    );

    let mut staged: Vec<FileChange> = Vec::new();
    let mut unstaged: Vec<FileChange> = Vec::new();
    let mut untracked: Vec<String> = Vec::new();
    let mut partially_staged: Vec<FileChange> = Vec::new();

    let sparse_parsed = if is_sparse_checkout_active(&repo.path) {
        git_status_sparse(&repo.path)
    } else {
        None
    };
    if let Some((sparse_conflicts, sparse_staged, sparse_unstaged, sparse_untracked, sparse_partial)) =
        sparse_parsed
    {
        has_conflicts = has_conflicts || sparse_conflicts;
        staged = sparse_staged;
        unstaged = sparse_unstaged;
        untracked = sparse_untracked;
        partially_staged = sparse_partial;
    } else {
        match r.statuses(None) {
            Ok(statuses) => {
                for entry in statuses.iter() {
                    let filepath = String::from_utf8_lossy(entry.path_bytes()).into_owned();
                    let flags = entry.status();
                    if flags.contains(Status::WT_NEW) {
                        untracked.push(filepath);
                        continue;
                    }

                    let staged_type = if flags.contains(Status::INDEX_NEW) {
                        Some("added")
                    } else if flags.contains(Status::INDEX_MODIFIED) {
                        Some("modified")
                    } else if flags.contains(Status::INDEX_DELETED) {
                        Some("deleted")
                    } else if flags.contains(Status::INDEX_RENAMED) {
                        Some("renamed")
                    } else {
                        None
                    };

                    let unstaged_type = if flags.contains(Status::WT_MODIFIED) {
                        Some("modified")
                    } else if flags.contains(Status::WT_DELETED) {
                        Some("deleted")
                    } else if flags.contains(Status::WT_RENAMED) {
                        Some("renamed")
                    } else {
                        None
                    };

                    let is_partial = staged_type.is_some() && unstaged_type.is_some();

                    if let Some(change_type) = staged_type {
                        let fc = FileChange {
                            path: filepath.clone(),
                            change_type: change_type.to_string(),
                            old_path: None,
                            is_partially_staged: is_partial,
                        };
                        staged.push(fc.clone());
                        if is_partial {
                            partially_staged.push(fc);
                        }
                    }
                    if let Some(change_type) = unstaged_type {
                        unstaged.push(FileChange {
                            path: filepath,
                            change_type: change_type.to_string(),
                            old_path: None,
                            is_partially_staged: is_partial,
                        });
                    }
                }
            }
            Err(exc) => log::debug!("Failed listing statuses: {}", exc),
        }
    }

    let head_sha = if !head_is_unborn {
        r.head().ok().and_then(|head| head.target()).map(|oid| oid.to_string())
    } else {
        None
    };

    Ok(RepoStatus {
        staged,
        unstaged,
        untracked,
        current_branch,
        is_detached,
        ahead,
        behind,
        has_conflicts,
        detached_head_sha,
        head_sha,
        merge_in_progress,
        rebase_in_progress,
        partially_staged,
        is_bare: false,
        is_bare_hub: false,
    })
}

// ---------------------------------------------------------------------------
// Diff
// ---------------------------------------------------------------------------

#[derive(Debug)]
#[allow(dead_code)]
enum DiffError {
    Fallback,
    Git(git2::Error),
    Io(std::io::Error),
}

impl From<git2::Error> for DiffError {
    fn from(err: git2::Error) -> Self {
        DiffError::Git(err)
    }
}

impl From<std::io::Error> for DiffError {
    fn from(err: std::io::Error) -> Self {
        DiffError::Io(err)
    }
}

#[derive(Debug, Clone, Copy)]
struct TreeEntryInfo {
    id: Oid,
    filemode: i32,
}

#[derive(Debug, Clone, Copy)]
struct IndexEntryInfo {
    id: Oid,
    mode: i32,
}

fn lookup_tree_entry<'r>(
    repo: &'r Repository,
    root_tree: &Tree<'r>,
    rel_path: &str,
) -> Result<Option<TreeEntryInfo>, DiffError> {
    let parts: Vec<&str> = rel_path.split('/').collect();
    let mut cur: Tree<'r> = root_tree.clone();
    for (idx, seg) in parts.iter().enumerate() {
        let (kind, id, filemode) = {
            let Some(entry) = cur.get_name(seg) else {
                return Ok(None);
            };
            (entry.kind(), entry.id(), entry.filemode())
        };
        if idx < parts.len() - 1 {
            if kind != Some(ObjectType::Tree) {
                return Ok(None);
            }
            let odb = repo.odb().map_err(DiffError::Git)?;
            if !odb.exists(id) {
                return Err(DiffError::Fallback);
            }
            cur = match repo.find_object(id, None) {
                Ok(obj) => match obj.into_tree() {
                    Ok(tree) => tree,
                    Err(_) => return Ok(None),
                },
                Err(_) => return Err(DiffError::Fallback),
            };
        } else {
            return Ok(Some(TreeEntryInfo { id, filemode }));
        }
    }
    Ok(None)
}

fn index_has_conflict(index: &Index, rel_path: &str) -> bool {
    let Ok(conflicts) = index.conflicts() else {
        return false;
    };
    let target = rel_path.as_bytes();
    for item in conflicts {
        let Ok(conflict) = item else {
            break;
        };
        let mut entries = Vec::new();
        if let Some(entry) = conflict.ancestor {
            entries.push(entry);
        }
        if let Some(entry) = conflict.our {
            entries.push(entry);
        }
        if let Some(entry) = conflict.their {
            entries.push(entry);
        }
        if entries
            .iter()
            .any(|entry| entry.path.as_slice() == target)
        {
            return true;
        }
    }
    false
}

fn lookup_index_entry(
    index: &Index,
    rel_path: &str,
) -> Result<Option<IndexEntryInfo>, DiffError> {
    if index_has_conflict(index, rel_path) {
        return Err(DiffError::Fallback);
    }
    if rel_path.contains('\0') {
        return Err(DiffError::Fallback);
    }
    match index.get_path(Path::new(rel_path), 0) {
        Some(entry) => Ok(Some(IndexEntryInfo {
            id: entry.id,
            mode: entry.mode as i32,
        })),
        None => Ok(None),
    }
}

fn load_blob_for_diff<'r>(repo: &'r Repository, oid: Oid) -> Result<Blob<'r>, DiffError> {
    {
        let odb = repo.odb().map_err(DiffError::Git)?;
        if !odb.exists(oid) {
            return Err(DiffError::Fallback);
        }
    }
    let blob = match repo.find_blob(oid) {
        Ok(blob) => blob,
        Err(_) => return Err(DiffError::Fallback),
    };
    if blob.size() as u64 > MAX_IN_MEMORY_BLOB_BYTES {
        return Err(DiffError::Fallback);
    }
    Ok(blob)
}

fn diff_from_blob_options<'a>(
    old: Option<&Blob<'a>>,
    new: Option<&Blob<'a>>,
    path: &str,
    max_lines: Option<usize>,
    max_bytes: Option<usize>,
) -> Result<Diff, git2::Error> {
    let target = Path::new(path);
    let patch = match (old, new) {
        (Some(old_blob), Some(new_blob)) => {
            Patch::from_blobs(old_blob, Some(target), new_blob, Some(target), None)?
        }
        (Some(old_blob), None) => {
            Patch::from_buffers(old_blob.content(), Some(target), &[], Some(target), None)?
        }
        (None, Some(new_blob)) => {
            Patch::from_buffers(&[], Some(target), new_blob.content(), Some(target), None)?
        }
        (None, None) => return Ok(empty_diff(path)),
    };
    Ok(patch_to_diff(&patch, path, max_lines, max_bytes))
}

fn diff_bytes_to_bytes(
    old_buffer: &[u8],
    new_buffer: &[u8],
    path: &str,
    max_lines: Option<usize>,
    max_bytes: Option<usize>,
) -> Result<Diff, git2::Error> {
    let target = Path::new(path);
    let patch = Patch::from_buffers(
        old_buffer,
        Some(target),
        new_buffer,
        Some(target),
        None,
    )?;
    Ok(patch_to_diff(&patch, path, max_lines, max_bytes))
}

fn is_executable(meta: &Metadata) -> bool {
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        meta.permissions().mode() & 0o111 != 0
    }
    #[cfg(not(unix))]
    {
        let _ = meta;
        false
    }
}

/// Python's `os.readlink(...).encode("utf-8", errors="replace")`: valid UTF-8
/// bytes are preserved, each undecodable byte becomes `?`.
fn os_str_to_replaced_utf8_bytes(value: &OsStr) -> Vec<u8> {
    #[cfg(unix)]
    {
        use std::os::unix::ffi::OsStrExt;
        let bytes = value.as_bytes();
        let mut out = Vec::with_capacity(bytes.len());
        let mut index = 0usize;
        while index < bytes.len() {
            match std::str::from_utf8(&bytes[index..]) {
                Ok(valid) => {
                    out.extend_from_slice(valid.as_bytes());
                    break;
                }
                Err(err) => {
                    let valid_up_to = err.valid_up_to();
                    out.extend_from_slice(&bytes[index..index + valid_up_to]);
                    index += valid_up_to;
                    let invalid_len = err
                        .error_len()
                        .unwrap_or_else(|| bytes.len() - index);
                    for _ in 0..invalid_len {
                        out.push(b'?');
                    }
                    index += invalid_len;
                }
            }
        }
        out
    }
    #[cfg(not(unix))]
    {
        value.to_string_lossy().into_owned().into_bytes()
    }
}

/// Get the diff for a single file in working tree / index in O(1) without
/// repo-wide scan (port of `get_diff`).
pub fn get_diff(
    repo: &RepoHandle,
    path: &str,
    staged: bool,
    max_lines: Option<usize>,
    max_bytes: Option<usize>,
) -> Result<Diff, CoreError> {
    let Some(target_file) = validate_repo_rel_path(&repo.path, path) else {
        return Ok(empty_diff(path));
    };

    let r = open_repo(&repo.path)?;
    if let Ok(mut index) = r.index() {
        if let Err(exc) = index.read(false) {
            log::debug!("Failed reading index in get_diff: {}", exc);
        }
    }

    let inner = (|| -> Result<Diff, DiffError> {
        if repo_uses_diff_filters(&r, &repo.path) {
            return Err(DiffError::Fallback);
        }
        let index = r.index().map_err(DiffError::Git)?;

        if staged {
            let head_entry = if is_head_unborn(&r) {
                None
            } else {
                let head = r.head()?;
                let head_tree = head.peel_to_tree()?;
                lookup_tree_entry(&r, &head_tree, path)?
            };
            let index_entry = lookup_index_entry(&index, path)?;

            if head_entry.is_none() && index_entry.is_none() {
                return Ok(empty_diff(path));
            }
            if let (Some(head), Some(index_entry)) = (&head_entry, &index_entry) {
                if head.id == index_entry.id && head.filemode == index_entry.mode {
                    return Ok(empty_diff(path));
                }
            }
            if let Some(head) = &head_entry {
                if !is_regular_blob_mode(head.filemode) {
                    return Err(DiffError::Fallback);
                }
            }
            if let Some(index_entry) = &index_entry {
                if !is_regular_blob_mode(index_entry.mode) {
                    return Err(DiffError::Fallback);
                }
            }
            if let (Some(head), Some(index_entry)) = (&head_entry, &index_entry) {
                if head.filemode != index_entry.mode {
                    return Err(DiffError::Fallback);
                }
            }

            let old_blob = match &head_entry {
                Some(entry) => Some(load_blob_for_diff(&r, entry.id)?),
                None => None,
            };
            let new_blob = match &index_entry {
                Some(entry) => Some(load_blob_for_diff(&r, entry.id)?),
                None => None,
            };
            return diff_from_blob_options(
                old_blob.as_ref(),
                new_blob.as_ref(),
                path,
                max_lines,
                max_bytes,
            )
            .map_err(DiffError::Git);
        }

        // Unstaged diff (index vs workdir) for a single validated path.
        if is_sparse_checkout_active(&repo.path) {
            return Err(DiffError::Fallback);
        }

        let index_entry = lookup_index_entry(&index, path)?;
        let st = match std::fs::symlink_metadata(&target_file) {
            Ok(meta) => Some(meta),
            Err(err) if err.kind() == ErrorKind::NotFound => None,
            Err(err) => return Err(DiffError::Io(err)),
        };

        if index_entry.is_none() && st.is_none() {
            return Ok(empty_diff(path));
        }

        if let Some(meta) = &st {
            let ft = meta.file_type();
            if ft.is_symlink() {
                if index_entry.is_some() {
                    return Err(DiffError::Fallback);
                }
                let link_target = std::fs::read_link(&target_file).map_err(DiffError::Io)?;
                let link_bytes = os_str_to_replaced_utf8_bytes(link_target.as_os_str());
                if link_bytes.len() as u64 > MAX_IN_MEMORY_BLOB_BYTES {
                    return Err(DiffError::Fallback);
                }
                return diff_bytes_to_bytes(&[], &link_bytes, path, max_lines, max_bytes)
                    .map_err(DiffError::Git);
            }

            if ft.is_dir() {
                if let Some(entry) = &index_entry {
                    if entry.mode == GIT_FILEMODE_COMMIT {
                        return Err(DiffError::Fallback);
                    }
                }
                return Ok(empty_diff(path));
            }

            if !ft.is_file() {
                return Err(DiffError::Fallback);
            }

            let repo_root =
                resolve_non_strict(&repo.path).map_err(|_| DiffError::Fallback)?;
            let resolved_target =
                resolve_non_strict(&target_file).map_err(|_| DiffError::Fallback)?;
            if !resolved_target.starts_with(&repo_root) {
                return Ok(empty_diff(path));
            }

            let file_size = meta.len();
            if index_entry.is_none() {
                if file_size > MAX_IN_MEMORY_BLOB_BYTES {
                    let args = ["diff", "--no-color", "--no-index", "--", "/dev/null", path];
                    return Ok(run_git_diff_fallback(
                        &repo.path,
                        &args,
                        path,
                        max_lines,
                        max_bytes,
                        true,
                    ));
                }
                let work_bytes = std::fs::read(&target_file).map_err(DiffError::Io)?;
                return diff_bytes_to_bytes(&[], &work_bytes, path, max_lines, max_bytes)
                    .map_err(DiffError::Git);
            }

            let index_entry = index_entry.expect("checked above");
            if !is_regular_blob_mode(index_entry.mode) {
                return Err(DiffError::Fallback);
            }
            if is_filemode_enabled(&r) {
                let index_executable = index_entry.mode == GIT_FILEMODE_BLOB_EXECUTABLE;
                if index_executable != is_executable(meta) {
                    return Err(DiffError::Fallback);
                }
            }
            {
                let odb = r.odb().map_err(DiffError::Git)?;
                if file_size > MAX_IN_MEMORY_BLOB_BYTES || !odb.exists(index_entry.id) {
                    return Err(DiffError::Fallback);
                }
            }
            let old_blob = load_blob_for_diff(&r, index_entry.id)?;
            let work_bytes = std::fs::read(&target_file).map_err(DiffError::Io)?;
            if old_blob.content() == work_bytes.as_slice() {
                return Ok(empty_diff(path));
            }
            return diff_bytes_to_bytes(
                old_blob.content(),
                &work_bytes,
                path,
                max_lines,
                max_bytes,
            )
            .map_err(DiffError::Git);
        }

        // Tracked file deleted in working tree (index_entry is Some here).
        let index_entry = index_entry.expect("both None handled above");
        if !is_regular_blob_mode(index_entry.mode) {
            return Err(DiffError::Fallback);
        }
        {
            let odb = r.odb().map_err(DiffError::Git)?;
            if !odb.exists(index_entry.id) {
                return Err(DiffError::Fallback);
            }
        }
        let old_blob = load_blob_for_diff(&r, index_entry.id)?;
        diff_from_blob_options(Some(&old_blob), None, path, max_lines, max_bytes)
            .map_err(DiffError::Git)
    })();

    match inner {
        Ok(diff) => Ok(diff),
        Err(exc) => {
            log::debug!("Single-file get_diff CLI fallback for '{}': {:?}", path, exc);
            let args: Vec<&str> = if staged {
                vec!["diff", "--no-color", "--cached", "--", path]
            } else {
                vec!["diff", "--no-color", "--", path]
            };
            Ok(run_git_diff_fallback(
                &repo.path,
                &args,
                path,
                max_lines,
                max_bytes,
                false,
            ))
        }
    }
}

fn lookup_commit_diff_single_path<'r>(
    r: &'r Repository,
    repo_path: &Path,
    parent_tree: Option<&Tree<'r>>,
    commit_tree: &Tree<'r>,
    path: &str,
    max_lines: Option<usize>,
    max_bytes: Option<usize>,
) -> Result<Option<Diff>, DiffError> {
    let norm = path.replace('\\', "/");
    if norm.starts_with('/')
        || norm
            .split('/')
            .any(|seg| seg.is_empty() || seg == "." || seg == "..")
    {
        return Ok(Some(empty_diff(path)));
    }
    if repo_uses_diff_filters(r, repo_path) {
        return Ok(None);
    }

    let old_entry = match parent_tree {
        Some(tree) => lookup_tree_entry(r, tree, &norm)?,
        None => None,
    };
    let new_entry = lookup_tree_entry(r, commit_tree, &norm)?;
    if old_entry.is_none() && new_entry.is_none() {
        return Ok(None);
    }
    if let (Some(old), Some(new)) = (&old_entry, &new_entry) {
        if old.id == new.id && old.filemode == new.filemode {
            return Ok(Some(empty_diff(path)));
        }
    }
    if let Some(old) = &old_entry {
        if !is_regular_blob_mode(old.filemode) {
            return Ok(None);
        }
    }
    if let Some(new) = &new_entry {
        if !is_regular_blob_mode(new.filemode) {
            return Ok(None);
        }
    }
    if let (Some(old), Some(new)) = (&old_entry, &new_entry) {
        if old.filemode != new.filemode {
            return Ok(None);
        }
    }

    let old_blob = match &old_entry {
        Some(entry) => Some(load_blob_for_diff(r, entry.id)?),
        None => None,
    };
    let new_blob = match &new_entry {
        Some(entry) => Some(load_blob_for_diff(r, entry.id)?),
        None => None,
    };
    let diff = diff_from_blob_options(
        old_blob.as_ref(),
        new_blob.as_ref(),
        path,
        max_lines,
        max_bytes,
    )
    .map_err(DiffError::Git)?;
    Ok(Some(diff))
}

/// Get diff of a historical commit against its first parent (or empty tree for
/// root) (port of `get_commit_diff`).
pub fn get_commit_diff(
    repo: &RepoHandle,
    sha: &str,
    path: Option<&str>,
    max_lines: Option<usize>,
    max_bytes: Option<usize>,
) -> Result<Diff, CoreError> {
    let r = open_repo(&repo.path)?;

    let inner = (|| -> Result<Diff, DiffError> {
        let Some(commit) = find_commit_obj(&r, sha) else {
            return Ok(empty_diff(path.unwrap_or("")));
        };
        let commit_tree = commit.tree()?;
        let parent_tree = if commit.parent_count() > 0 {
            Some(commit.parent(0)?.tree()?)
        } else {
            None
        };

        if let Some(single_path) = path {
            if let Some(o1_diff) = lookup_commit_diff_single_path(
                &r,
                &repo.path,
                parent_tree.as_ref(),
                &commit_tree,
                single_path,
                max_lines,
                max_bytes,
            )? {
                return Ok(o1_diff);
            }
        }

        let diff = r.diff_tree_to_tree(parent_tree.as_ref(), Some(&commit_tree), None)?;
        for (idx, delta) in diff.deltas().enumerate() {
            let target_path = delta
                .new_file()
                .path()
                .or_else(|| delta.old_file().path())
                .map(|p| p.to_string_lossy().into_owned())
                .unwrap_or_default();
            if let Some(target) = path {
                if target_path != target {
                    continue;
                }
            }
            match Patch::from_diff(&diff, idx) {
                Ok(Some(patch)) => {
                    return Ok(patch_to_diff(
                        &patch,
                        &target_path,
                        max_lines,
                        max_bytes,
                    ));
                }
                Ok(None) => {
                    let is_binary = delta.flags().contains(DiffFlags::BINARY)
                        || delta.new_file().is_binary()
                        || delta.old_file().is_binary();
                    return Ok(empty_diff_with_binary(&target_path, is_binary));
                }
                Err(err) => return Err(DiffError::Git(err)),
            }
        }
        Ok(empty_diff(path.unwrap_or("")))
    })();

    match inner {
        Ok(diff) => Ok(diff),
        Err(_) => {
            let mut git_args: Vec<&str> =
                vec!["diff-tree", "-p", "--no-commit-id", "--root", sha];
            if let Some(target) = path {
                if !target.is_empty() {
                    git_args.push("--");
                    git_args.push(target);
                }
            }
            Ok(run_git_diff_fallback(
                &repo.path,
                &git_args,
                path.unwrap_or(""),
                max_lines,
                max_bytes,
                false,
            ))
        }
    }
}

fn delta_status_change_type(status: git2::Delta) -> &'static str {
    match status {
        git2::Delta::Added => "added",
        git2::Delta::Deleted => "deleted",
        git2::Delta::Modified => "modified",
        git2::Delta::Renamed => "renamed",
        git2::Delta::Copied => "added",
        _ => "modified",
    }
}

/// Get list of changed files with +additions / -deletions for a commit (port
/// of `get_commit_file_stats`).
pub fn get_commit_file_stats(
    repo: &RepoHandle,
    sha: &str,
) -> Result<Vec<FileStat>, CoreError> {
    let r = open_repo(&repo.path)?;
    let Some(commit) = find_commit_obj(&r, sha) else {
        return Ok(Vec::new());
    };

    let build_fallback = |repo_path: &Path, sha: &str| git_commit_file_stats_fallback(repo_path, sha);

    let commit_tree = match commit.tree() {
        Ok(tree) => tree,
        Err(_) => return Ok(build_fallback(&repo.path, sha)),
    };
    let parent_tree = if commit.parent_count() > 0 {
        match commit.parent(0).and_then(|parent| parent.tree()) {
            Ok(tree) => Some(tree),
            Err(_) => return Ok(build_fallback(&repo.path, sha)),
        }
    } else {
        None
    };
    let diff = match r.diff_tree_to_tree(parent_tree.as_ref(), Some(&commit_tree), None) {
        Ok(diff) => diff,
        Err(_) => return Ok(build_fallback(&repo.path, sha)),
    };

    let mut stats: Vec<FileStat> = Vec::new();
    let mut failed = false;
    for (idx, delta) in diff.deltas().enumerate() {
        let file_path = delta
            .new_file()
            .path()
            .or_else(|| delta.old_file().path())
            .map(|p| p.to_string_lossy().into_owned())
            .unwrap_or_default();
        let change_type = delta_status_change_type(delta.status()).to_string();
        let (additions, deletions) = match Patch::from_diff(&diff, idx) {
            Ok(Some(patch)) => match patch.line_stats() {
                Ok((_, adds, dels)) => (adds as i64, dels as i64),
                Err(_) => {
                    failed = true;
                    break;
                }
            },
            Ok(None) => (0, 0),
            Err(_) => {
                failed = true;
                break;
            }
        };
        stats.push(FileStat {
            path: file_path,
            change_type,
            additions,
            deletions,
        });
    }

    if failed {
        return Ok(delta_only_stats(&diff));
    }
    Ok(stats)
}

fn delta_only_stats(diff: &Git2Diff<'_>) -> Vec<FileStat> {
    diff.deltas()
        .map(|delta| {
            let file_path = delta
                .new_file()
                .path()
                .or_else(|| delta.old_file().path())
                .map(|p| p.to_string_lossy().into_owned())
                .unwrap_or_default();
            FileStat {
                path: file_path,
                change_type: delta_status_change_type(delta.status()).to_string(),
                additions: 0,
                deletions: 0,
            }
        })
        .collect()
}

// ---------------------------------------------------------------------------
// Ref labels
// ---------------------------------------------------------------------------

fn add_ref_label(labels: &mut HashMap<String, Vec<RefLabel>>, commit_sha: String, label: RefLabel) {
    labels.entry(commit_sha).or_default().push(label);
}

/// Map commit SHA to list of RefLabel badges (branches, tags, HEAD) (port of
/// `get_ref_labels`).
pub fn get_ref_labels(repo: &RepoHandle) -> Result<HashMap<String, Vec<RefLabel>>, CoreError> {
    let r = open_repo(&repo.path)?;
    let mut labels: HashMap<String, Vec<RefLabel>> = HashMap::new();

    // 1. Local branches
    if let Ok(branches) = r.branches(Some(BranchType::Local)) {
        for item in branches {
            let Ok((branch, _)) = item else {
                continue;
            };
            let Ok(branch_name) = branch.name() else {
                continue;
            };
            let branch_name = branch_name.to_string();
            match branch.get().peel_to_commit() {
                Ok(commit) => add_ref_label(
                    &mut labels,
                    commit.id().to_string(),
                    RefLabel {
                        name: format!("local:{}", branch_name),
                        kind: "branch".to_string(),
                    },
                ),
                Err(exc) => log::debug!("Failed resolving branch commit for label: {}", exc),
            }
        }
    }

    // 2. Remote tracking branches (omit /HEAD symrefs per FR-3.16)
    if let Ok(branches) = r.branches(Some(BranchType::Remote)) {
        for item in branches {
            let Ok((branch, _)) = item else {
                continue;
            };
            let Ok(branch_name) = branch.name() else {
                continue;
            };
            let branch_name = branch_name.to_string();
            if branch_name.ends_with("/HEAD") {
                continue;
            }
            match branch.get().peel_to_commit() {
                Ok(commit) => add_ref_label(
                    &mut labels,
                    commit.id().to_string(),
                    RefLabel {
                        name: format!("remote:{}", branch_name),
                        kind: "remote_branch".to_string(),
                    },
                ),
                Err(exc) => {
                    log::debug!("Failed resolving remote branch commit for label: {}", exc)
                }
            }
        }
    }

    // 3. Tags
    let mut ref_names: Vec<String> = Vec::new();
    if let Ok(references) = r.references() {
        for reference in references {
            if let Ok(reference) = reference {
                if let Ok(name) = reference.name() {
                    ref_names.push(name.to_string());
                }
            }
        }
    }
    for ref_name in ref_names {
        let Some(tag_name) = ref_name.strip_prefix("refs/tags/") else {
            continue;
        };
        let Ok(reference) = r.find_reference(&ref_name) else {
            continue;
        };
        let resolved = (|| -> Result<Option<Oid>, git2::Error> {
            let mut current_oid = if let Some(oid) = reference.target() {
                Some(oid)
            } else if let Ok(Some(sym)) = reference.symbolic_target() {
                reference
                    .resolve()
                    .ok()
                    .and_then(|resolved| resolved.target())
                    .or_else(|| {
                        let _ = sym;
                        None
                    })
            } else {
                None
            };
            let mut depth = 0usize;
            while let Some(oid) = current_oid {
                let obj = r.find_object(oid, None)?;
                match obj.kind() {
                    Some(ObjectType::Commit) => return Ok(Some(oid)),
                    Some(ObjectType::Tag) if depth < 16 => {
                        let tag = r.find_tag(oid)?;
                        current_oid = Some(tag.target_id());
                        depth += 1;
                    }
                    _ => return Ok(None),
                }
            }
            Ok(None)
        })();
        match resolved {
            Ok(Some(commit_oid)) => add_ref_label(
                &mut labels,
                commit_oid.to_string(),
                RefLabel {
                    name: format!("tag:{}", tag_name),
                    kind: "tag".to_string(),
                },
            ),
            Ok(None) => {}
            Err(exc) => log::debug!(
                "Failed resolving tag commit for label '{}': {}",
                tag_name,
                exc
            ),
        }
    }

    // 4. HEAD
    if !is_head_unborn(&r) {
        if let Ok(head) = r.head() {
            if let Some(target) = head.target() {
                add_ref_label(
                    &mut labels,
                    target.to_string(),
                    RefLabel {
                        name: "HEAD".to_string(),
                        kind: "head".to_string(),
                    },
                );
            }
        }
    }

    Ok(labels)
}

// ---------------------------------------------------------------------------
// Ref metadata cache
// ---------------------------------------------------------------------------

#[derive(Debug, Clone)]
enum CacheValue {
    Sync(BranchSyncStatus),
    Sidebar(RefSidebarTree),
}

struct RefMetadataCache {
    entries: Vec<((String, String), (Vec<u8>, CacheValue))>,
    hits: i64,
    misses: i64,
    evictions: i64,
}

impl RefMetadataCache {
    fn new() -> Self {
        Self {
            entries: Vec::new(),
            hits: 0,
            misses: 0,
            evictions: 0,
        }
    }
}

fn ref_metadata_cache() -> &'static Mutex<RefMetadataCache> {
    static CELL: OnceLock<Mutex<RefMetadataCache>> = OnceLock::new();
    CELL.get_or_init(|| Mutex::new(RefMetadataCache::new()))
}

fn cache_key_path(repo_path: &Path) -> String {
    match resolve_non_strict(repo_path) {
        Ok(resolved) => resolved.to_string_lossy().into_owned(),
        Err(_) => repo_path.to_string_lossy().into_owned(),
    }
}

/// Invalidate cached ref metadata for one repository or all repositories.
pub fn invalidate_ref_metadata_cache(repo_path: Option<RepoInput<'_>>) {
    let mut cache = ref_metadata_cache()
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner());
    match repo_path {
        None => {
            cache.entries.clear();
        }
        Some(input) => {
            let target = cache_key_path(input.as_path());
            cache.entries.retain(|((key_path, _), _)| key_path != &target);
        }
    }
}

/// Return diagnostic hit/miss/eviction counters for the ref metadata cache.
pub fn get_ref_metadata_cache_stats() -> RefCacheStats {
    let cache = ref_metadata_cache()
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner());
    RefCacheStats {
        hits: cache.hits,
        misses: cache.misses,
        evictions: cache.evictions,
        entry_count: cache.entries.len() as i64,
    }
}

fn cache_get(repo_path: &Path, kind: &str, fp: &[u8]) -> Option<CacheValue> {
    let key = (cache_key_path(repo_path), kind.to_string());
    let mut cache = ref_metadata_cache()
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner());
    if let Some(pos) = cache.entries.iter().position(|(k, _)| k == &key) {
        if cache.entries[pos].1 .0.as_slice() == fp {
            let entry = cache.entries.remove(pos);
            let value = entry.1 .1.clone();
            cache.entries.push(entry);
            cache.hits += 1;
            return Some(value);
        }
    }
    None
}

fn cache_put(repo_path: &Path, kind: &str, fp: Vec<u8>, value: CacheValue) {
    let key = (cache_key_path(repo_path), kind.to_string());
    let mut cache = ref_metadata_cache()
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner());
    cache.misses += 1;
    if let Some(pos) = cache.entries.iter().position(|(k, _)| k == &key) {
        cache.entries.remove(pos);
    }
    cache.entries.push((key, (fp, value)));
    while cache.entries.len() > REF_CACHE_MAX_ENTRIES {
        cache.entries.remove(0);
        cache.evictions += 1;
    }
}

// ---------------------------------------------------------------------------
// Ref fingerprint
// ---------------------------------------------------------------------------

fn trim_ascii_bytes(bytes: &[u8]) -> &[u8] {
    let is_space = |b: &u8| matches!(*b, b' ' | b'\t' | b'\n' | b'\r' | 0x0b | 0x0c);
    let start = bytes
        .iter()
        .position(|b| !is_space(b))
        .unwrap_or(bytes.len());
    let end = bytes
        .iter()
        .rposition(|b| !is_space(b))
        .map(|i| i + 1)
        .unwrap_or(start);
    &bytes[start..end]
}

fn stat_triplet(meta: &Metadata) -> (u64, i128, u64) {
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        let mtime_ns = (meta.mtime() as i128) * 1_000_000_000 + (meta.mtime_nsec() as i128);
        (meta.ino(), mtime_ns, meta.len())
    }
    #[cfg(not(unix))]
    {
        use std::time::UNIX_EPOCH;
        let mtime_ns = meta
            .modified()
            .ok()
            .and_then(|t| t.duration_since(UNIX_EPOCH).ok())
            .map(|d| d.as_nanos() as i128)
            .unwrap_or(0);
        (0, mtime_ns, meta.len())
    }
}

/// Compute a fast, collision-resistant fingerprint of HEAD, config, and refs
/// (port of `_compute_refs_fingerprint`).
fn compute_refs_fingerprint(repo_path: &Path) -> Option<Vec<u8>> {
    let git_dir = match resolve_git_dir(repo_path) {
        Ok(path) => path,
        Err(exc) => {
            log::debug!(
                "Skipping ref fingerprint for '{}': {}",
                repo_path.display(),
                exc
            );
            return None;
        }
    };
    let common_dir = match resolve_common_git_dir(repo_path) {
        Ok(path) => path,
        Err(exc) => {
            log::debug!(
                "Skipping ref fingerprint for '{}': {}",
                repo_path.display(),
                exc
            );
            return None;
        }
    };

    let mut data: Vec<u8> = Vec::new();

    let head_path = git_dir.join("HEAD");
    let mut head_bytes: Vec<u8> = Vec::new();
    match std::fs::read(&head_path) {
        Ok(bytes) => {
            head_bytes = bytes;
            data.extend_from_slice(b"HEAD:");
            data.extend_from_slice(&head_bytes);
        }
        Err(_) => {
            data.extend_from_slice(b"HEAD:<missing>");
        }
    }

    if head_bytes.starts_with(b"ref:") {
        let trimmed = trim_ascii_bytes(&head_bytes[4..]);
        let ref_rel = String::from_utf8_lossy(trimmed).into_owned();
        if !ref_rel.is_empty() {
            let target_ref_path = common_dir.join(&ref_rel);
            match std::fs::read(&target_ref_path) {
                Ok(bytes) => {
                    data.extend_from_slice(b"|HEAD_REF:");
                    data.extend_from_slice(&bytes);
                }
                Err(_) => data.extend_from_slice(b"|HEAD_REF:<packed-or-unborn>"),
            }
        }
    }

    let tracked_paths: [(&[u8], PathBuf); 3] = [
        (b"|CFG:", common_dir.join("config")),
        (b"|PKD:", common_dir.join("packed-refs")),
        (b"|STASH:", common_dir.join("refs").join("stash")),
    ];
    for (label, path) in tracked_paths {
        data.extend_from_slice(label);
        match std::fs::metadata(&path) {
            Ok(meta) => {
                let (ino, mtime_ns, size) = stat_triplet(&meta);
                data.extend_from_slice(format!("{ino}:{mtime_ns}:{size}").as_bytes());
                if label == b"|STASH:" {
                    match std::fs::read(&path) {
                        Ok(bytes) => data.extend_from_slice(&bytes),
                        Err(_) => data.extend_from_slice(b"<missing>"),
                    }
                }
            }
            Err(_) => data.extend_from_slice(b"<missing>"),
        }
    }

    let refs_root = common_dir.join("refs");
    if refs_root.is_dir() {
        let mut stack: Vec<(PathBuf, String)> = vec![(refs_root, String::new())];
        while let Some((cur_dir, prefix)) = stack.pop() {
            let Ok(read_dir) = std::fs::read_dir(&cur_dir) else {
                continue;
            };
            let mut entries: Vec<std::fs::DirEntry> =
                read_dir.filter_map(|entry| entry.ok()).collect();
            entries.sort_by_key(|entry| entry.file_name());
            for entry in entries {
                let name = entry.file_name().to_string_lossy().into_owned();
                let rel = if prefix.is_empty() {
                    name
                } else {
                    format!("{}/{}", prefix, name)
                };
                let Ok(meta) = std::fs::symlink_metadata(entry.path()) else {
                    continue;
                };
                let (ino, mtime_ns, size) = stat_triplet(&meta);
                if meta.file_type().is_dir() {
                    data.extend_from_slice(format!("|D:{}:{}", rel, mtime_ns).as_bytes());
                    stack.push((entry.path(), rel));
                } else {
                    data.extend_from_slice(
                        format!("|F:{}:{}:{}:{}", rel, ino, mtime_ns, size).as_bytes(),
                    );
                }
            }
        }
    }

    Some(blake2b_16(&data).to_vec())
}

// ---------------------------------------------------------------------------
// Commit / blame
// ---------------------------------------------------------------------------

fn unix_isoformat_utc(timestamp: i64) -> String {
    // Python `datetime.fromtimestamp(timestamp, tz=UTC).isoformat()`.
    const SECS_PER_DAY: i64 = 86_400;
    let days = timestamp.div_euclid(SECS_PER_DAY);
    let secs_of_day = timestamp.rem_euclid(SECS_PER_DAY);
    let z = days + 719_468;
    let era = if z >= 0 { z } else { z - 146_096 } / 146_097;
    let doe = z - era * 146_097;
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let mut year = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let day = doy - (153 * mp + 2) / 5 + 1;
    let month = if mp < 10 { mp + 3 } else { mp - 9 };
    if month <= 2 {
        year += 1;
    }
    let hour = secs_of_day / 3600;
    let minute = (secs_of_day % 3600) / 60;
    let second = secs_of_day % 60;
    format!(
        "{:04}-{:02}-{:02}T{:02}:{:02}:{:02}+00:00",
        year, month, day, hour, minute, second
    )
}

fn commit_from_git2(commit: &Git2Commit<'_>) -> Commit {
    let author = commit.author();
    let author_date = unix_isoformat_utc(author.when().seconds() as i64);
    Commit {
        sha: commit.id().to_string(),
        message: commit.message().unwrap_or("").trim().to_string(),
        author_name: author.name().unwrap_or("").to_string(),
        author_email: author.email().unwrap_or("").to_string(),
        author_date,
        parent_shas: commit.parent_ids().map(|oid| oid.to_string()).collect(),
        refs: Vec::new(),
    }
}

/// Retrieve Commit details for a specific sha (port of `get_commit`).
pub fn get_commit(repo: RepoInput<'_>, sha: &str) -> Option<Commit> {
    let r = Repository::open(repo.as_path()).ok()?;
    let commit = find_commit_obj(&r, sha)?;
    Some(commit_from_git2(&commit))
}

/// Alias for [`get_commit`].
pub fn get_commit_details(repo: RepoInput<'_>, sha: &str) -> Option<Commit> {
    get_commit(repo, sha)
}

/// Get per-line blame for a file (port of `blame_file`).
pub fn blame_file(repo: &RepoHandle, path: &str) -> Result<Vec<BlameLine>, CoreError> {
    let r = open_repo(&repo.path)?;
    let blame = r
        .blame_file(Path::new(path), None)
        .map_err(core_git_error)?;

    let file_lines: Vec<String> = (|| -> Option<Vec<String>> {
        let head = r.head().ok()?;
        let head_commit = head.peel_to_commit().ok()?;
        let tree = head_commit.tree().ok()?;
        let entry = tree.get_path(Path::new(path)).ok()?;
        let blob = r.find_blob(entry.id()).ok()?;
        let content = String::from_utf8_lossy(blob.content()).into_owned();
        Some(content.lines().map(|line| line.to_string()).collect())
    })()
    .unwrap_or_default();

    let mut lines: Vec<BlameLine> = Vec::new();
    for hunk in blame.iter() {
        let start_line = hunk.final_start_line() as i64;
        let lines_in_hunk = hunk.lines_in_hunk();
        let commit_sha = hunk.final_commit_id().to_string();
        let author = hunk
            .final_committer()
            .and_then(|sig| sig.name().ok().map(|name| name.to_string()))
            .unwrap_or_default();
        for offset in 0..lines_in_hunk {
            let line_no = start_line + offset as i64;
            let line_content = if line_no > 0 && line_no as usize <= file_lines.len() {
                file_lines[(line_no - 1) as usize].clone()
            } else {
                String::new()
            };
            lines.push(BlameLine {
                line_no,
                commit_sha: commit_sha.clone(),
                author: author.clone(),
                line_content,
            });
        }
    }
    Ok(lines)
}

// ---------------------------------------------------------------------------
// Refs signature, sync status, sidebar
// ---------------------------------------------------------------------------

/// Return a deterministic signature of HEAD + all repository refs via a fresh
/// libgit2 read (port of `get_repo_refs_signature`).
///
/// Returns `(repo_path, head_is_unborn, head_is_detached, head_name,
/// head_target, refs_digest)` or `None` if the repository state cannot be
/// inspected cleanly.
pub fn get_repo_refs_signature(
    repo: &RepoHandle,
) -> Option<(String, bool, bool, String, String, String)> {
    let r = Repository::open(&repo.path).ok()?;

    let unborn = is_head_unborn(&r);
    let detached = if unborn {
        false
    } else {
        match r.head_detached() {
            Ok(value) => value,
            Err(_) => return None,
        }
    };

    let (head_name, head_target) = if unborn {
        (String::new(), String::new())
    } else {
        let head_ref = r.head().ok()?;
        let head_name = head_ref.name().unwrap_or("").to_string();
        let head_target = head_ref
            .target()
            .map(|oid| oid.to_string())
            .unwrap_or_default();
        (head_name, head_target)
    };

    let mut data: Vec<u8> = Vec::new();
    let mut ref_names: Vec<String> = Vec::new();
    if let Ok(references) = r.references() {
        for reference in references {
            if let Ok(reference) = reference {
                if let Ok(name) = reference.name() {
                    ref_names.push(name.to_string());
                }
            }
        }
    }
    ref_names.sort();
    for ref_name in ref_names {
        match r.find_reference(&ref_name) {
            Ok(reference) => {
                let raw_target = match reference.symbolic_target() {
                    Ok(Some(target)) => target.to_string(),
                    _ => reference
                        .target()
                        .map(|oid| oid.to_string())
                        .unwrap_or_default(),
                };
                let mut resolved_target = raw_target.clone();
                if matches!(reference.kind(), Some(ReferenceType::Symbolic)) {
                    match reference.resolve() {
                        Ok(resolved) => {
                            resolved_target = resolved
                                .target()
                                .map(|oid| oid.to_string())
                                .unwrap_or_default();
                        }
                        Err(_) => resolved_target = String::new(),
                    }
                }
                data.extend_from_slice(
                    format!("{ref_name}={raw_target}->{resolved_target};").as_bytes(),
                );
            }
            Err(_) => {
                data.extend_from_slice(format!("{ref_name}=<unreadable>;").as_bytes());
            }
        }
    }

    let digest = hex_encode(&blake2b_16(&data));
    let repo_path = repo.path.to_string_lossy().into_owned();
    Some((
        repo_path,
        unborn,
        detached,
        head_name,
        head_target,
        digest,
    ))
}

/// Calculates ahead/behind commits between active branch and its upstream
/// (port of `get_branch_sync_status`, FR-3.16).
pub fn get_branch_sync_status(
    repo_path: RepoInput<'_>,
    use_cache: bool,
) -> BranchSyncStatus {
    let raw_path = repo_path.as_path();
    let mut fp: Option<Vec<u8>> = None;
    if use_cache {
        fp = compute_refs_fingerprint(raw_path);
        if let Some(ref fp_bytes) = fp {
            if let Some(CacheValue::Sync(cached)) = cache_get(raw_path, "sync", fp_bytes) {
                return cached;
            }
        }
    }

    let r = match Repository::open(raw_path) {
        Ok(repo) => repo,
        Err(exc) => {
            log::debug!("Failed opening repository for sync status: {}", exc);
            return BranchSyncStatus {
                branch_name: "unknown".to_string(),
                upstream_name: None,
                ahead: 0,
                behind: 0,
                is_detached: false,
            };
        }
    };

    let compute = (|| -> Result<BranchSyncStatus, git2::Error> {
        if is_head_unborn(&r) {
            return Ok(BranchSyncStatus {
                branch_name: "main".to_string(),
                upstream_name: None,
                ahead: 0,
                behind: 0,
                is_detached: false,
            });
        }
        if r.head_detached()? {
            let head_oid = r
                .head()?
                .target()
                .map(|oid| oid.to_string())
                .unwrap_or_default();
            let short_oid: String = head_oid.chars().take(7).collect();
            return Ok(BranchSyncStatus {
                branch_name: format!("(detached at {})", short_oid),
                upstream_name: None,
                ahead: 0,
                behind: 0,
                is_detached: true,
            });
        }
        let branch_name = r
            .head()
            .ok()
            .and_then(|head| head.shorthand().ok().map(|s| s.to_string()))
            .unwrap_or_default();
        let branch = match r.find_branch(&branch_name, BranchType::Local) {
            Ok(branch) => branch,
            Err(_) => {
                return Ok(BranchSyncStatus {
                    branch_name,
                    upstream_name: None,
                    ahead: 0,
                    behind: 0,
                    is_detached: false,
                });
            }
        };
        let upstream = match branch.upstream() {
            Ok(upstream) => upstream,
            Err(_) => {
                return Ok(BranchSyncStatus {
                    branch_name,
                    upstream_name: None,
                    ahead: 0,
                    behind: 0,
                    is_detached: false,
                });
            }
        };
        let upstream_name = upstream
            .get()
            .shorthand()
            .ok()
            .map(|s| s.to_string());
        let local_oid = branch.get().target();
        let upstream_oid = upstream.get().target();
        let (ahead, behind) = match (local_oid, upstream_oid) {
            (Some(local), Some(upstream)) => {
                let (a, b) = r.graph_ahead_behind(local, upstream)?;
                (a as i64, b as i64)
            }
            _ => (0, 0),
        };
        Ok(BranchSyncStatus {
            branch_name,
            upstream_name,
            ahead,
            behind,
            is_detached: false,
        })
    })();

    let result = match compute {
        Ok(result) => result,
        Err(exc) => {
            log::debug!("Error computing ahead/behind for '{}': {}", raw_path.display(), exc);
            let fallback_branch = if is_head_unborn(&r) {
                "main".to_string()
            } else {
                match r
                    .head()
                    .ok()
                    .and_then(|head| head.shorthand().ok().map(|s| s.to_string()))
                {
                    Some(name) => name,
                    None => "unknown".to_string(),
                }
            };
            BranchSyncStatus {
                branch_name: fallback_branch,
                upstream_name: None,
                ahead: 0,
                behind: 0,
                is_detached: false,
            }
        }
    };

    if use_cache {
        if let Some(fp_bytes) = fp {
            cache_put(raw_path, "sync", fp_bytes, CacheValue::Sync(result.clone()));
        }
    }
    result
}

/// Collect structured branch, tag, and stash inventory for History sidebar
/// (port of `get_ref_sidebar_tree`, FR-3.16).
pub fn get_ref_sidebar_tree(repo_path: RepoInput<'_>, use_cache: bool) -> RefSidebarTree {
    let raw_path = repo_path.as_path();
    let mut fp: Option<Vec<u8>> = None;
    if use_cache {
        fp = compute_refs_fingerprint(raw_path);
        if let Some(ref fp_bytes) = fp {
            if let Some(CacheValue::Sidebar(cached)) = cache_get(raw_path, "sidebar", fp_bytes) {
                return cached;
            }
        }
    }

    let mut r = match Repository::open(raw_path) {
        Ok(repo) => repo,
        Err(exc) => {
            log::debug!("Failed opening repository for sidebar tree: {}", exc);
            return RefSidebarTree::default();
        }
    };

    let result = if is_head_unborn(&r) {
        RefSidebarTree::default()
    } else {
        let head_shorthand = if r.head_detached().unwrap_or(false) {
            None
        } else {
            r.head()
                .ok()
                .and_then(|head| head.shorthand().ok().map(|s| s.to_string()))
        };

        // 1. Local branches
        let mut local_names: Vec<String> = Vec::new();
        if let Ok(branches) = r.branches(Some(BranchType::Local)) {
            for item in branches {
                if let Ok((branch, _)) = item {
                    if let Ok(name) = branch.name() {
                        local_names.push(name.to_string());
                    }
                }
            }
        }
        local_names.sort();
        let mut local_branches: Vec<BranchInfo> = Vec::new();
        for name in local_names {
            let branch = match r.find_branch(&name, BranchType::Local) {
                Ok(branch) => branch,
                Err(_) => continue,
            };
            let upstream = branch.upstream().ok();
            let upstream_name = upstream.as_ref().and_then(|up| {
                up.get().shorthand().ok().map(|s| s.to_string())
            });
            let mut ahead = 0i64;
            let mut behind = 0i64;
            if let Some(up) = &upstream {
                if let (Some(local_oid), Some(upstream_oid)) =
                    (branch.get().target(), up.get().target())
                {
                    match r.graph_ahead_behind(local_oid, upstream_oid) {
                        Ok((a, b)) => {
                            ahead = a as i64;
                            behind = b as i64;
                        }
                        Err(exc) => log::debug!("Failed ahead_behind for '{}': {}", name, exc),
                    }
                }
            }
            let target_oid = branch
                .get()
                .target()
                .map(|oid| oid.to_string())
                .unwrap_or_default();
            local_branches.push(BranchInfo {
                name: name.clone(),
                is_head: head_shorthand.as_deref() == Some(name.as_str()),
                upstream_name,
                ahead,
                behind,
                target_oid,
            });
        }

        // 2. Remote tracking branches (skip /HEAD symrefs)
        let mut remote_names: Vec<String> = Vec::new();
        if let Ok(branches) = r.branches(Some(BranchType::Remote)) {
            for item in branches {
                if let Ok((branch, _)) = item {
                    if let Ok(name) = branch.name() {
                        remote_names.push(name.to_string());
                    }
                }
            }
        }
        remote_names.sort();
        let mut remote_branches: Vec<BranchInfo> = Vec::new();
        for name in remote_names {
            if name.ends_with("/HEAD") {
                continue;
            }
            let branch = match r.find_branch(&name, BranchType::Remote) {
                Ok(branch) => branch,
                Err(_) => continue,
            };
            let target_oid = branch
                .get()
                .target()
                .map(|oid| oid.to_string())
                .unwrap_or_default();
            remote_branches.push(BranchInfo {
                name,
                is_head: false,
                upstream_name: None,
                ahead: 0,
                behind: 0,
                target_oid,
            });
        }

        // 3. Tags
        let mut ref_names: Vec<String> = Vec::new();
        if let Ok(references) = r.references() {
            for reference in references {
                if let Ok(reference) = reference {
                    if let Ok(name) = reference.name() {
                        ref_names.push(name.to_string());
                    }
                }
            }
        }
        ref_names.sort();
        let mut tags: Vec<TagInfo> = Vec::new();
        for ref_name in ref_names {
            let Some(tag_name) = ref_name.strip_prefix("refs/tags/") else {
                continue;
            };
            let reference = match r.find_reference(&ref_name) {
                Ok(reference) => reference,
                Err(_) => {
                    tags.push(TagInfo {
                        name: tag_name.to_string(),
                        target_oid: String::new(),
                        message: None,
                        tagger_date: None,
                    });
                    continue;
                }
            };
            match reference.peel(ObjectType::Any) {
                Ok(obj) => {
                    let oid = obj.id().to_string();
                    let message = if obj.kind() == Some(ObjectType::Commit) {
                        obj.as_commit()
                            .and_then(|commit| commit.message().ok())
                            .map(|message| message.to_string())
                    } else {
                        None
                    };
                    tags.push(TagInfo {
                        name: tag_name.to_string(),
                        target_oid: oid,
                        message,
                        tagger_date: None,
                    });
                }
                Err(exc) => {
                    log::debug!("Failed peeling tag '{}': {}", tag_name, exc);
                    let target_oid = reference
                        .target()
                        .map(|oid| oid.to_string())
                        .or_else(|| {
                            reference
                                .symbolic_target()
                                .ok()
                                .flatten()
                                .map(|s| s.to_string())
                        })
                        .unwrap_or_default();
                    tags.push(TagInfo {
                        name: tag_name.to_string(),
                        target_oid,
                        message: None,
                        tagger_date: None,
                    });
                }
            }
        }

        // 4. Stashes (O(1) short-circuit when no refs/stash exists)
        let mut stashes: Vec<StashEntry> = Vec::new();
        if r.find_reference("refs/stash").is_ok() {
            let mut collected: Vec<StashEntry> = Vec::new();
            let stash_result = r.stash_foreach(|idx, message, oid| {
                collected.push(StashEntry {
                    index: idx as i64,
                    message: message.trim().to_string(),
                    oid: oid.to_string(),
                    timestamp: None,
                });
                true
            });
            if let Err(exc) = stash_result {
                log::debug!("Failed listing stashes: {}", exc);
            }
            stashes = collected;
        }

        RefSidebarTree {
            local_branches,
            remote_branches,
            tags,
            stashes,
        }
    };

    if use_cache {
        if let Some(fp_bytes) = fp {
            cache_put(
                raw_path,
                "sidebar",
                fp_bytes,
                CacheValue::Sidebar(result.clone()),
            );
        }
    }
    result
}

/// Return the worktree-aware path to MERGE_MSG using resolve_git_dir (port of
/// `get_merge_msg_path`).
pub fn get_merge_msg_path(repo: RepoInput<'_>) -> Result<PathBuf, CoreError> {
    resolve_git_dir(repo.as_path()).map(|git_dir| git_dir.join("MERGE_MSG"))
}

// ---------------------------------------------------------------------------
// Undo inspection
// ---------------------------------------------------------------------------

/// Inspect HEAD prior to Undo Last Commit (port of `inspect_head_for_undo`,
/// VP-1 Step 3, FR-2.13). Returns `None` if HEAD is unborn (0 commits).
pub fn inspect_head_for_undo(
    repo: &RepoHandle,
) -> Result<Option<UndoCommitInspection>, CoreError> {
    let r = open_repo(&repo.path)?;
    if is_head_unborn(&r) {
        return Ok(None);
    }

    let head_oid_obj = r
        .head()
        .map_err(core_git_error)?
        .target()
        .ok_or_else(|| CoreError::WrenchGit(WrenchGitError::new("HEAD has no target")))?;
    let head_commit = r.find_commit(head_oid_obj).map_err(core_git_error)?;
    let head_oid = head_commit.id().to_string();
    let short_oid: String = head_oid.chars().take(8).collect();

    let raw_message_owned = head_commit.message().unwrap_or("").to_string();
    let raw_message = raw_message_owned.trim_end_matches(|ch| ch == '\r' || ch == '\n');
    let (subject, description) = match raw_message.split_once('\n') {
        Some((first, rest)) => (
            first.trim().to_string(),
            rest.trim_start_matches(|ch| ch == '\r' || ch == '\n').to_string(),
        ),
        None => (raw_message.trim().to_string(), String::new()),
    };

    let parent_oids: Vec<String> = head_commit
        .parent_ids()
        .map(|oid| oid.to_string())
        .collect();
    let is_root_commit = parent_oids.is_empty();
    let is_merge_commit = parent_oids.len() >= 2;
    let is_detached_head = r.head_detached().unwrap_or(false);

    let sync = get_branch_sync_status(RepoInput::Path(&repo.path), false);
    let is_pushed_to_upstream = sync
        .upstream_name
        .as_deref()
        .is_some_and(|name| !name.is_empty())
        && sync.ahead == 0;

    let mut was_amended = false;
    let mut pre_amend_oid: Option<String> = None;
    if r.find_reference("HEAD").is_ok() {
        if let Ok(reflog) = r.reflog("HEAD") {
            if let Some(latest) = reflog.iter().next() {
                let msg = latest
                    .message()
                    .ok()
                    .flatten()
                    .unwrap_or("")
                    .trim()
                    .to_string();
                let old_hex = latest.id_old().to_string();
                if msg.starts_with("commit (amend") && old_hex != "0".repeat(40) {
                    was_amended = true;
                    pre_amend_oid = Some(old_hex);
                }
            }
        }
    }

    let status = get_status(repo)?;
    let has_staged_changes = !status.staged.is_empty();
    let has_unstaged_changes = !status.unstaged.is_empty() || !status.untracked.is_empty();

    let author = head_commit.author();
    let timestamp = head_commit.time().seconds() as i64;
    Ok(Some(UndoCommitInspection {
        head_oid,
        short_oid,
        subject,
        description,
        author_name: author.name().unwrap_or("").to_string(),
        author_email: author.email().unwrap_or("").to_string(),
        timestamp,
        parent_oids,
        is_root_commit,
        is_merge_commit,
        is_pushed_to_upstream,
        upstream_name: sync.upstream_name,
        was_amended,
        pre_amend_oid,
        has_staged_changes,
        has_unstaged_changes,
        is_detached_head,
    }))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::test_support::{git, git_ok, isolate_git_and_xdg_env, TempDir};
    use std::fs;
    use std::process::Command;

    fn init_repo(label: &str) -> TempDir {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new(label);
        git_ok(tmp.path(), &["init", "-q", "-b", "main"]);
        git_ok(tmp.path(), &["config", "user.name", "Test"]);
        git_ok(tmp.path(), &["config", "user.email", "test@example.com"]);
        tmp
    }

    fn commit_all(tmp: &TempDir, message: &str) {
        git_ok(tmp.path(), &["add", "-A"]);
        git_ok(tmp.path(), &["commit", "-q", "-m", message]);
    }

    fn git_out(cwd: &Path, args: &[&str]) -> String {
        let out = git(cwd, args);
        assert!(
            out.status.success(),
            "git {:?} failed: {}",
            args,
            String::from_utf8_lossy(&out.stderr)
        );
        String::from_utf8_lossy(&out.stdout).trim().to_string()
    }

    fn handle(tmp: &TempDir) -> RepoHandle {
        RepoHandle::new(tmp.path())
    }

    fn diff_lines(diff: &Diff) -> Vec<(String, String)> {
        diff.hunks
            .iter()
            .flat_map(|hunk| hunk.lines.iter())
            .map(|line| (line.origin.clone(), line.content.clone()))
            .collect()
    }

    #[test]
    fn status_reports_branch_staged_unstaged_partial_and_untracked() {
        let tmp = init_repo("read-ops-status-basic");
        fs::write(tmp.path().join("a.txt"), "one\ntwo\n").unwrap();
        commit_all(&tmp, "init");
        let head = git_out(tmp.path(), &["rev-parse", "HEAD"]);

        fs::write(tmp.path().join("a.txt"), "one\ntwo-modified\n").unwrap();
        fs::write(tmp.path().join("untracked.txt"), "u\n").unwrap();
        fs::write(tmp.path().join("staged.txt"), "s\n").unwrap();
        git_ok(tmp.path(), &["add", "staged.txt"]);
        fs::write(tmp.path().join("partial.txt"), "p1\n").unwrap();
        git_ok(tmp.path(), &["add", "partial.txt"]);
        fs::write(tmp.path().join("partial.txt"), "p2\n").unwrap();

        let status = get_status(&handle(&tmp)).unwrap();
        assert_eq!(status.current_branch.as_deref(), Some("main"));
        assert!(!status.is_detached);
        assert!(!status.is_bare);
        assert!(!status.is_bare_hub);
        assert_eq!(status.head_sha.as_deref(), Some(head.as_str()));
        assert_eq!(status.detached_head_sha, None);
        assert_eq!(status.ahead, 0);
        assert_eq!(status.behind, 0);
        assert!(!status.has_conflicts);
        assert!(!status.merge_in_progress);
        assert!(!status.rebase_in_progress);
        assert!(status.untracked.contains(&"untracked.txt".to_string()));
        assert!(status.staged.iter().any(|f| f.path == "staged.txt"
            && f.change_type == "added"
            && !f.is_partially_staged));
        assert!(status
            .unstaged
            .iter()
            .any(|f| f.path == "a.txt" && f.change_type == "modified"));
        assert!(status
            .partially_staged
            .iter()
            .any(|f| f.path == "partial.txt" && f.change_type == "added"));
        assert!(status.unstaged.iter().any(|f| f.path == "partial.txt"
            && f.change_type == "modified"
            && f.is_partially_staged));
    }

    #[test]
    fn status_handles_unborn_detached_bare_and_conflicts() {
        // Unborn HEAD reports the symbolic target branch.
        let empty = init_repo("read-ops-status-unborn");
        let unborn = get_status(&handle(&empty)).unwrap();
        assert_eq!(unborn.current_branch.as_deref(), Some("main"));
        assert!(!unborn.is_detached);
        assert_eq!(unborn.head_sha, None);
        assert!(unborn.staged.is_empty() && unborn.unstaged.is_empty() && unborn.untracked.is_empty());

        // Detached HEAD.
        let detached = init_repo("read-ops-status-detached");
        fs::write(detached.path().join("a.txt"), "a\n").unwrap();
        commit_all(&detached, "init");
        let head = git_out(detached.path(), &["rev-parse", "HEAD"]);
        git_ok(detached.path(), &["checkout", "-q", "--detach", "HEAD"]);
        let detached_status = get_status(&handle(&detached)).unwrap();
        assert!(detached_status.is_detached);
        assert_eq!(detached_status.current_branch, None);
        assert_eq!(detached_status.detached_head_sha.as_deref(), Some(head.as_str()));
        assert_eq!(detached_status.head_sha.as_deref(), Some(head.as_str()));

        // Bare repository short-circuits with no status entries.
        let _env_guard = isolate_git_and_xdg_env();
        let bare = TempDir::new("read-ops-status-bare");
        git_ok(bare.path(), &["init", "-q", "--bare", "-b", "main"]);
        let bare_status = get_status(&handle(&bare)).unwrap();
        assert!(bare_status.is_bare);
        assert_eq!(bare_status.current_branch, None);
        assert_eq!(bare_status.head_sha, None);
        assert!(bare_status.staged.is_empty() && bare_status.unstaged.is_empty());

        // Merge conflict sets has_conflicts and merge_in_progress.
        let conflicted = init_repo("read-ops-status-conflict");
        let file = conflicted.path().join("c.txt");
        fs::write(&file, "base\n").unwrap();
        commit_all(&conflicted, "base");
        git_ok(conflicted.path(), &["checkout", "-q", "-b", "side"]);
        fs::write(&file, "side\n").unwrap();
        commit_all(&conflicted, "side");
        git_ok(conflicted.path(), &["checkout", "-q", "main"]);
        fs::write(&file, "main\n").unwrap();
        commit_all(&conflicted, "main");
        let merge = git(conflicted.path(), &["merge", "--no-edit", "side"]);
        assert!(!merge.status.success(), "merge should conflict");
        let conflict_status = get_status(&handle(&conflicted)).unwrap();
        assert!(conflict_status.has_conflicts);
        assert!(conflict_status.merge_in_progress);
        // pygit2/libgit2 report unmerged paths via the conflict iterator, not
        // the staged/unstaged flag maps (empirically verified against
        // pygit2 1.21.1 on the same merge-conflict fixture).
    }

    #[test]
    fn get_diff_covers_unstaged_staged_deleted_untracked_unborn_and_binary() {
        let tmp = init_repo("read-ops-diff-basic");
        fs::write(tmp.path().join("hello.txt"), "Hello, world!\nLine 2\n").unwrap();
        commit_all(&tmp, "init");
        let repo = handle(&tmp);

        // Unstaged modification.
        fs::write(
            tmp.path().join("hello.txt"),
            "Hello, world!\nLine 2\nLine 3\n",
        )
        .unwrap();
        let unstaged = get_diff(&repo, "hello.txt", false, None, None).unwrap();
        assert!(!unstaged.is_binary);
        assert_eq!(unstaged.hunks.len(), 1);
        let lines = diff_lines(&unstaged);
        assert!(lines.iter().any(|(origin, content)| origin == "+" && content == "Line 3"));
        assert_eq!(unstaged.hunks[0].old_start, 1);
        assert_eq!(unstaged.hunks[0].new_start, 1);

        // No staged change yet.
        let staged_empty = get_diff(&repo, "hello.txt", true, None, None).unwrap();
        assert!(staged_empty.hunks.is_empty());
        assert!(!staged_empty.is_binary);

        // Stage the change: staged diff shows it, worktree diff is clean.
        git_ok(tmp.path(), &["add", "hello.txt"]);
        let staged = get_diff(&repo, "hello.txt", true, None, None).unwrap();
        assert_eq!(staged.hunks.len(), 1);
        assert!(diff_lines(&staged)
            .iter()
            .any(|(origin, content)| origin == "+" && content == "Line 3"));
        let clean_unstaged = get_diff(&repo, "hello.txt", false, None, None).unwrap();
        assert!(clean_unstaged.hunks.is_empty());

        // Deleted tracked file (unstaged).
        fs::remove_file(tmp.path().join("hello.txt")).unwrap();
        let deleted = get_diff(&repo, "hello.txt", false, None, None).unwrap();
        assert_eq!(deleted.hunks.len(), 1);
        let del_lines = diff_lines(&deleted);
        assert!(del_lines
            .iter()
            .any(|(origin, content)| origin == "-" && content == "Hello, world!"));
        assert!(del_lines
            .iter()
            .any(|(origin, content)| origin == "-" && content == "Hello, world!"));

        // Untracked regular file.
        fs::write(tmp.path().join("untracked.txt"), "untracked line 1\n").unwrap();
        let untracked = get_diff(&repo, "untracked.txt", false, None, None).unwrap();
        assert_eq!(untracked.hunks.len(), 1);
        assert_eq!(untracked.hunks[0].old_start, 0);
        assert_eq!(untracked.hunks[0].new_start, 1);
        assert_eq!(
            diff_lines(&untracked),
            vec![("+".to_string(), "untracked line 1".to_string())]
        );

        // Untracked binary file is flagged binary with no hunks.
        fs::write(tmp.path().join("bin.dat"), b"\x00\x01\x02abc\n").unwrap();
        let binary = get_diff(&repo, "bin.dat", false, None, None).unwrap();
        assert!(binary.is_binary);
        assert!(binary.hunks.is_empty());

        // Tracked binary modification goes through blob buffers and stays binary.
        fs::write(tmp.path().join("tracked.bin"), b"abc\x00def\n").unwrap();
        commit_all(&tmp, "add binary");
        fs::write(tmp.path().join("tracked.bin"), b"abc\x00xyz\n").unwrap();
        let tracked_binary = get_diff(&repo, "tracked.bin", false, None, None).unwrap();
        assert!(tracked_binary.is_binary);
        assert!(tracked_binary.hunks.is_empty());

        // Staged file on an unborn HEAD (no commit yet).
        let empty = init_repo("read-ops-diff-unborn");
        fs::write(empty.path().join("first.txt"), "hello unborn\n").unwrap();
        git_ok(empty.path(), &["add", "first.txt"]);
        let staged_unborn = get_diff(&handle(&empty), "first.txt", true, None, None).unwrap();
        assert_eq!(staged_unborn.hunks.len(), 1);
        assert_eq!(staged_unborn.hunks[0].old_start, 0);
        assert_eq!(
            diff_lines(&staged_unborn),
            vec![("+".to_string(), "hello unborn".to_string())]
        );

        // Empty untracked file produces an empty non-binary diff.
        fs::write(tmp.path().join("empty.txt"), "").unwrap();
        let empty_untracked = get_diff(&repo, "empty.txt", false, None, None).unwrap();
        assert!(!empty_untracked.is_binary);
        assert!(empty_untracked.hunks.is_empty());

        // Executable-bit change is handled by the CLI fallback path (no hunks).
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            fs::write(tmp.path().join("script.sh"), "echo hi
").unwrap();
            commit_all(&tmp, "script");
            let path = tmp.path().join("script.sh");
            let mut perms = fs::metadata(&path).unwrap().permissions();
            perms.set_mode(0o755);
            fs::set_permissions(&path, perms).unwrap();
            let mode_diff = get_diff(&repo, "script.sh", false, None, None).unwrap();
            assert!(!mode_diff.is_binary);
            assert!(mode_diff.hunks.is_empty());
        }

        // Missing path returns an empty diff.
        let missing = get_diff(&repo, "nope.txt", false, None, None).unwrap();
        assert!(missing.hunks.is_empty());
        assert!(!missing.is_binary);
    }

    #[test]
    fn get_diff_truncates_hunks_when_caps_are_exceeded() {
        let tmp = init_repo("read-ops-diff-trunc");
        let old_text: String = (0..20).map(|i| format!("l{}\n", i)).collect();
        let new_text: String = (0..20).map(|i| format!("m{}\n", i)).collect();
        fs::write(tmp.path().join("f.txt"), &old_text).unwrap();
        commit_all(&tmp, "init");
        fs::write(tmp.path().join("f.txt"), &new_text).unwrap();

        let capped = get_diff(&handle(&tmp), "f.txt", false, Some(5), None).unwrap();
        assert!(capped.is_truncated);
        assert_eq!(capped.total_lines, 40);
        assert_eq!(
            capped.hunks.iter().map(|h| h.lines.len()).sum::<usize>(),
            5
        );
        assert_eq!(
            capped.truncated_reason.as_deref(),
            Some("Showing first 5 of 40 lines (diff exceeded display cap)")
        );

        let byte_capped = get_diff(&handle(&tmp), "f.txt", false, None, Some(3)).unwrap();
        assert!(byte_capped.is_truncated);
        assert!(byte_capped
            .truncated_reason
            .as_deref()
            .unwrap()
            .starts_with("Showing first "));
    }

    #[test]
    fn get_diff_enforces_path_boundary_and_symlink_isolation() {
        let tmp = init_repo("read-ops-diff-safety");
        fs::write(tmp.path().join("hello.txt"), "hello\n").unwrap();
        commit_all(&tmp, "init");
        let repo = handle(&tmp);

        let outside = TempDir::new("read-ops-diff-outside");
        let secret = outside.path().join("host_secret.txt");
        fs::write(&secret, "TOP_SECRET_OUTSIDE_REPO\n").unwrap();

        // Explicit traversal / absolute / malformed paths all return empty Diff.
        for bad in [
            "../host_secret.txt",
            "sub/../host_secret.txt",
            "/etc/passwd",
            "a//b",
            "./a",
            "a/.",
            "a\nb",
            "",
        ] {
            assert!(validate_repo_rel_path(tmp.path(), bad).is_none(), "path {bad:?}");
            let unstaged = get_diff(&repo, bad, false, None, None).unwrap();
            assert!(unstaged.hunks.is_empty());
            let staged = get_diff(&repo, bad, true, None, None).unwrap();
            assert!(staged.hunks.is_empty());
        }
        assert!(validate_repo_rel_path(tmp.path(), "subdir/file.txt").is_some());

        // A symlinked parent directory must not escape the repo root.
        let outside_dir = outside.path().join("dir");
        fs::create_dir_all(&outside_dir).unwrap();
        #[cfg(unix)]
        {
            std::os::unix::fs::symlink(&outside_dir, tmp.path().join("linkdir")).unwrap();
            assert!(validate_repo_rel_path(tmp.path(), "linkdir/secret.txt").is_none());
        }

        // Untracked symlink pointing outside shows the link target, never file contents.
        let sym = tmp.path().join("escape_link");
        #[cfg(unix)]
        {
            std::os::unix::fs::symlink(&secret, &sym).unwrap();
            let sym_diff = get_diff(&repo, "escape_link", false, None, None).unwrap();
            let joined: String = diff_lines(&sym_diff)
                .into_iter()
                .map(|(_, content)| content)
                .collect::<Vec<_>>()
                .join("\n");
            assert!(!joined.contains("TOP_SECRET_OUTSIDE_REPO"));
            assert!(joined.contains(&secret.to_string_lossy().into_owned()));

            // Tracked symlink modified to another outside target still only diffs the link.
            git_ok(tmp.path(), &["add", "escape_link"]);
            git_ok(tmp.path(), &["commit", "-q", "-m", "add symlink"]);
            let secret2 = outside.path().join("host_secret_2.txt");
            fs::write(&secret2, "SECOND_SECRET_CONTENT\n").unwrap();
            let sym = tmp.path().join("escape_link");
            fs::remove_file(&sym).unwrap();
            std::os::unix::fs::symlink(&secret2, &sym).unwrap();
            let tracked_diff = get_diff(&repo, "escape_link", false, None, None).unwrap();
            let joined2: String = diff_lines(&tracked_diff)
                .into_iter()
                .map(|(_, content)| content)
                .collect::<Vec<_>>()
                .join("\n");
            assert!(!joined2.contains("SECOND_SECRET_CONTENT"));
            assert!(joined2.contains(&secret2.to_string_lossy().into_owned()));
        }
    }

    #[test]
    fn get_diff_oversized_untracked_uses_no_index_fallback() {
        let tmp = init_repo("read-ops-diff-oversized");
        fs::write(tmp.path().join("a.txt"), "a\n").unwrap();
        commit_all(&tmp, "init");
        let big = tmp.path().join("large_untracked.bin");
        // Sparse file just over the 16 MB in-memory cap (all-zero => binary diff).
        let file = fs::File::create(&big).unwrap();
        file.set_len(MAX_IN_MEMORY_BLOB_BYTES + 1).unwrap();
        drop(file);
        let diff = get_diff(&handle(&tmp), "large_untracked.bin", false, None, None).unwrap();
        assert!(diff.is_binary);
        assert!(diff.hunks.is_empty());
    }

    #[test]
    fn commit_diff_and_file_stats_match_commit_history() {
        let tmp = init_repo("read-ops-commit-diff");
        fs::write(tmp.path().join("file.txt"), "line1\nline2\nline3\n").unwrap();
        commit_all(&tmp, "initial");
        let repo = handle(&tmp);
        let c1 = git_out(tmp.path(), &["rev-parse", "HEAD"]);

        // Root commit stats/diff.
        let root_stats = get_commit_file_stats(&repo, &c1).unwrap();
        assert_eq!(root_stats.len(), 1);
        assert_eq!(root_stats[0].path, "file.txt");
        assert_eq!(root_stats[0].change_type, "added");
        assert_eq!(root_stats[0].additions, 3);
        assert_eq!(root_stats[0].deletions, 0);
        let root_diff = get_commit_diff(&repo, &c1, Some("file.txt"), None, None).unwrap();
        assert_eq!(root_diff.path, "file.txt");
        assert_eq!(root_diff.hunks.len(), 1);
        assert!(diff_lines(&root_diff)
            .iter()
            .any(|(origin, content)| origin == "+" && content == "line3"));

        // Second commit modifies the middle line.
        fs::write(tmp.path().join("file.txt"), "line1\nline2-changed\nline3\n").unwrap();
        commit_all(&tmp, "second");
        let c2 = git_out(tmp.path(), &["rev-parse", "HEAD"]);
        let stats = get_commit_file_stats(&repo, &c2).unwrap();
        assert_eq!(stats.len(), 1);
        assert_eq!(stats[0].path, "file.txt");
        assert_eq!(stats[0].change_type, "modified");
        assert_eq!(stats[0].additions, 1);
        assert_eq!(stats[0].deletions, 1);
        let diff = get_commit_diff(&repo, &c2, Some("file.txt"), None, None).unwrap();
        assert_eq!(diff.path, "file.txt");
        assert!(diff_lines(&diff)
            .iter()
            .any(|(origin, content)| origin == "+" && content == "line2-changed"));
        let diff_no_path = get_commit_diff(&repo, &c2, None, None, None).unwrap();
        assert_eq!(diff_no_path.path, "file.txt");
        assert_eq!(diff_no_path.hunks.len(), 1);
        let diff_missing = get_commit_diff(&repo, &c2, Some("missing.txt"), None, None).unwrap();
        assert!(diff_missing.hunks.is_empty());
        assert_eq!(diff_missing.path, "missing.txt");
        assert!(get_commit_diff(&repo, "deadbeef", None, None, None)
            .unwrap()
            .hunks
            .is_empty());
        assert!(get_commit_file_stats(&repo, "deadbeef").unwrap().is_empty());

        // Rename commit: empirically libgit2 default diff (no rename detection,
        // matching Python `r.diff(parent, commit)`) reports delete+add.
        git_ok(tmp.path(), &["mv", "file.txt", "renamed.txt"]);
        commit_all(&tmp, "rename");
        let c3 = git_out(tmp.path(), &["rev-parse", "HEAD"]);
        let rename_stats = get_commit_file_stats(&repo, &c3).unwrap();
        assert_eq!(rename_stats.len(), 2);
        assert_eq!(rename_stats[0].path, "file.txt");
        assert_eq!(rename_stats[0].change_type, "deleted");
        assert_eq!(rename_stats[0].deletions, 3);
        assert_eq!(rename_stats[1].path, "renamed.txt");
        assert_eq!(rename_stats[1].change_type, "added");
        assert_eq!(rename_stats[1].additions, 3);
    }

    #[test]
    fn commit_diff_handles_binary_and_mode_change_fallback() {
        let tmp = init_repo("read-ops-commit-diff-special");
        fs::write(tmp.path().join("b.bin"), b"a\x00b\n").unwrap();
        commit_all(&tmp, "bin");
        let repo = handle(&tmp);
        let c1 = git_out(tmp.path(), &["rev-parse", "HEAD"]);
        let bin_diff = get_commit_diff(&repo, &c1, Some("b.bin"), None, None).unwrap();
        assert!(bin_diff.is_binary);
        assert!(bin_diff.hunks.is_empty());

        // Executable-bit change forces the full-tree diff path (filemode differs).
        fs::write(tmp.path().join("script.sh"), "#!/bin/sh\necho hi\n").unwrap();
        commit_all(&tmp, "script");
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            let path = tmp.path().join("script.sh");
            let mut perms = fs::metadata(&path).unwrap().permissions();
            perms.set_mode(0o755);
            fs::set_permissions(&path, perms).unwrap();
            git_ok(tmp.path(), &["add", "script.sh"]);
            git_ok(tmp.path(), &["commit", "-q", "-m", "chmod"]);
            let c2 = git_out(tmp.path(), &["rev-parse", "HEAD"]);
            let mode_diff = get_commit_diff(&repo, &c2, Some("script.sh"), None, None).unwrap();
            assert_eq!(mode_diff.path, "script.sh");
            // Pure mode change has no textual hunks.
            assert!(mode_diff.hunks.is_empty());
        }
    }

    #[test]
    fn ref_labels_branch_sync_and_sidebar_tree_track_real_refs() {
        let tmp = init_repo("read-ops-refs");
        fs::write(tmp.path().join("file.txt"), "a\n").unwrap();
        commit_all(&tmp, "initial");
        let c1 = git_out(tmp.path(), &["rev-parse", "HEAD"]);
        git_ok(tmp.path(), &["branch", "feature"]);
        git_ok(
            tmp.path(),
            &[
                "tag",
                "-a",
                "v1.0",
                "-m",
                "Release v1.0",
                "HEAD",
            ],
        );
        git_ok(
            tmp.path(),
            &["remote", "add", "origin", "/nonexistent-remote"],
        );
        git_ok(tmp.path(), &["update-ref", "refs/remotes/origin/main", &c1]);
        git_ok(
            tmp.path(),
            &[
                "symbolic-ref",
                "refs/remotes/origin/HEAD",
                "refs/remotes/origin/main",
            ],
        );
        git_ok(tmp.path(), &["config", "branch.main.remote", "origin"]);
        git_ok(
            tmp.path(),
            &["config", "branch.main.merge", "refs/heads/main"],
        );
        // Advance local main one commit ahead of origin/main.
        fs::write(tmp.path().join("file.txt"), "a\nb\n").unwrap();
        commit_all(&tmp, "local ahead");
        let c2 = git_out(tmp.path(), &["rev-parse", "HEAD"]);

        let sync = get_branch_sync_status(RepoInput::Path(tmp.path()), false);
        assert_eq!(sync.branch_name, "main");
        assert_eq!(sync.upstream_name.as_deref(), Some("origin/main"));
        assert_eq!(sync.ahead, 1);
        assert_eq!(sync.behind, 0);
        assert!(!sync.is_detached);

        let sidebar = get_ref_sidebar_tree(RepoInput::Path(tmp.path()), false);
        assert!(sidebar.local_branches.iter().any(|b| b.name == "main"
            && b.is_head
            && b.upstream_name.as_deref() == Some("origin/main")
            && b.ahead == 1
            && b.behind == 0
            && b.target_oid == c2));
        assert!(sidebar
            .local_branches
            .iter()
            .any(|b| b.name == "feature" && !b.is_head && b.target_oid == c1));
        assert!(sidebar
            .remote_branches
            .iter()
            .any(|b| b.name == "origin/main" && b.target_oid == c1));
        assert!(!sidebar.remote_branches.iter().any(|b| b.name.ends_with("/HEAD")));
        let tag = sidebar.tags.iter().find(|t| t.name == "v1.0").unwrap();
        assert_eq!(tag.target_oid, c1);
        // Python `ref.peel()` returns the first non-tag object (the commit), so
        // message comes from the commit and tagger_date is None.
        // git CLI stores the commit message with a trailing newline; pygit2's
        // Commit.message (and libgit2's git_commit_message) preserves it.
        assert_eq!(tag.message.as_deref(), Some("initial\n"));
        assert_eq!(tag.tagger_date, None);
        assert!(sidebar.stashes.is_empty());

        // Stash inventory: message matches libgit2's stash callback and is trimmed.
        fs::write(tmp.path().join("file.txt"), "dirty\n").unwrap();
        git_ok(tmp.path(), &["stash", "push", "-m", "my stash"]);
        let sidebar_with_stash = get_ref_sidebar_tree(RepoInput::Path(tmp.path()), false);
        assert_eq!(sidebar_with_stash.stashes.len(), 1);
        let stash = &sidebar_with_stash.stashes[0];
        assert_eq!(stash.index, 0);
        assert_eq!(stash.message, "On main: my stash");
        assert_eq!(stash.oid, git_out(tmp.path(), &["rev-parse", "refs/stash"]));
        assert_eq!(stash.timestamp, None);

        let labels = get_ref_labels(&handle(&tmp)).unwrap();
        let c1_labels = labels.get(&c1).expect("c1 labels");
        assert!(c1_labels
            .iter()
            .any(|l| l.name == "local:feature" && l.kind == "branch"));
        assert!(c1_labels
            .iter()
            .any(|l| l.name == "remote:origin/main" && l.kind == "remote_branch"));
        assert!(c1_labels
            .iter()
            .any(|l| l.name == "tag:v1.0" && l.kind == "tag"));
        assert!(!c1_labels.iter().any(|l| l.name == "remote:origin/HEAD"));
        let c2_labels = labels.get(&c2).expect("c2 labels");
        assert!(c2_labels
            .iter()
            .any(|l| l.name == "local:main" && l.kind == "branch"));
        assert!(c2_labels
            .iter()
            .any(|l| l.name == "HEAD" && l.kind == "head"));

        // Unborn repository sync/sidebar fallbacks.
        let empty = init_repo("read-ops-refs-unborn");
        let unborn_sync = get_branch_sync_status(RepoInput::Path(empty.path()), false);
        assert_eq!(unborn_sync.branch_name, "main");
        assert_eq!(unborn_sync.upstream_name, None);
        assert!(!unborn_sync.is_detached);
        let unborn_tree = get_ref_sidebar_tree(RepoInput::Path(empty.path()), false);
        assert!(unborn_tree.local_branches.is_empty());

        // Unknown repository path returns fallback values.
        let missing_sync = get_branch_sync_status(
            RepoInput::Path(&tmp.path().join("does-not-exist")),
            false,
        );
        assert_eq!(missing_sync.branch_name, "unknown");
        assert!(get_ref_sidebar_tree(
            RepoInput::Path(&tmp.path().join("does-not-exist")),
            false
        )
        .local_branches
        .is_empty());
    }

    #[test]
    fn branch_sync_and_sidebar_handle_detached_head() {
        let tmp = init_repo("read-ops-refs-detached");
        fs::write(tmp.path().join("f.txt"), "a\n").unwrap();
        commit_all(&tmp, "init");
        let head = git_out(tmp.path(), &["rev-parse", "HEAD"]);
        git_ok(tmp.path(), &["checkout", "-q", "--detach", "HEAD"]);

        let sync = get_branch_sync_status(RepoInput::Path(tmp.path()), false);
        assert!(sync.is_detached);
        assert_eq!(sync.branch_name, format!("(detached at {})", &head[..7]));
        assert_eq!(sync.upstream_name, None);

        let sidebar = get_ref_sidebar_tree(RepoInput::Path(tmp.path()), false);
        assert!(sidebar.local_branches.iter().any(|b| b.name == "main" && !b.is_head));
    }

    #[test]
    fn ref_metadata_cache_hits_invalidates_and_evicts() {
        // This is the only test that exercises the shared ref cache, so its
        // counter assertions are deterministic even under parallel tests.
        invalidate_ref_metadata_cache(None);
        let base_stats = get_ref_metadata_cache_stats();
        assert_eq!(base_stats.entry_count, 0);

        let tmp = init_repo("read-ops-cache");
        fs::write(tmp.path().join("f.txt"), "a\n").unwrap();
        commit_all(&tmp, "init");
        let c1 = git_out(tmp.path(), &["rev-parse", "HEAD"]);
        git_ok(
            tmp.path(),
            &["remote", "add", "origin", "/nonexistent-remote"],
        );
        git_ok(tmp.path(), &["update-ref", "refs/remotes/origin/main", &c1]);
        git_ok(tmp.path(), &["config", "branch.main.remote", "origin"]);
        git_ok(
            tmp.path(),
            &["config", "branch.main.merge", "refs/heads/main"],
        );

        let first = get_branch_sync_status(RepoInput::Path(tmp.path()), true);
        let after_first = get_ref_metadata_cache_stats();
        assert_eq!(after_first.misses, base_stats.misses + 1);
        assert_eq!(after_first.hits, base_stats.hits);
        assert_eq!(after_first.entry_count, 1);

        let second = get_branch_sync_status(RepoInput::Path(tmp.path()), true);
        assert_eq!(first, second);
        let after_second = get_ref_metadata_cache_stats();
        assert_eq!(after_second.hits, base_stats.hits + 1);
        assert_eq!(after_second.misses, after_first.misses);

        // Adding a commit changes the ref fingerprint => cache miss and fresh data.
        fs::write(tmp.path().join("f.txt"), "a\nb\n").unwrap();
        commit_all(&tmp, "second");
        let third = get_branch_sync_status(RepoInput::Path(tmp.path()), true);
        assert_eq!(third.ahead, 1);
        let after_third = get_ref_metadata_cache_stats();
        assert_eq!(after_third.misses, after_second.misses + 1);

        // Sidebar entries share the LRU with sync entries.
        let sidebar = get_ref_sidebar_tree(RepoInput::Path(tmp.path()), true);
        assert_eq!(sidebar.local_branches.len(), 1);
        let after_sidebar = get_ref_metadata_cache_stats();
        assert_eq!(after_sidebar.entry_count, 2);
        let sidebar_cached = get_ref_sidebar_tree(RepoInput::Path(tmp.path()), true);
        assert_eq!(sidebar, sidebar_cached);
        assert_eq!(get_ref_metadata_cache_stats().hits, after_sidebar.hits + 1);

        // Targeted invalidation removes only that repo's entries.
        invalidate_ref_metadata_cache(Some(RepoInput::Path(tmp.path())));
        let after_inval = get_ref_metadata_cache_stats();
        assert_eq!(after_inval.entry_count, 0);
        assert_eq!(after_inval.hits, after_sidebar.hits + 1);

        // Other repo entries survive targeted invalidation of a different repo.
        let tmp2 = init_repo("read-ops-cache-other");
        fs::write(tmp2.path().join("x.txt"), "x\n").unwrap();
        commit_all(&tmp2, "init");
        let _ = get_branch_sync_status(RepoInput::Path(tmp2.path()), true);
        assert_eq!(get_ref_metadata_cache_stats().entry_count, 1);
        invalidate_ref_metadata_cache(Some(RepoInput::Path(tmp.path())));
        assert_eq!(get_ref_metadata_cache_stats().entry_count, 1);
        invalidate_ref_metadata_cache(None);
        assert_eq!(get_ref_metadata_cache_stats().entry_count, 0);
    }

    #[test]
    fn repo_refs_signature_reflects_head_and_ref_changes() {
        let tmp = init_repo("read-ops-refs-signature");
        fs::write(tmp.path().join("a.txt"), "a\n").unwrap();
        commit_all(&tmp, "init");
        let head = git_out(tmp.path(), &["rev-parse", "HEAD"]);

        let (path, unborn, detached, head_name, head_target, digest) =
            get_repo_refs_signature(&handle(&tmp)).unwrap();
        assert_eq!(path, tmp.path().to_string_lossy());
        assert!(!unborn);
        assert!(!detached);
        assert_eq!(head_name, "refs/heads/main");
        assert_eq!(head_target, head);
        assert_eq!(digest.len(), 32);
        assert!(digest.chars().all(|ch| ch.is_ascii_hexdigit()));

        // Creating a ref changes the digest.
        git_ok(tmp.path(), &["branch", "extra"]);
        let (_, _, _, _, _, digest_after_branch) =
            get_repo_refs_signature(&handle(&tmp)).unwrap();
        assert_ne!(digest, digest_after_branch);

        // A new commit changes head target and digest.
        fs::write(tmp.path().join("a.txt"), "b\n").unwrap();
        commit_all(&tmp, "second");
        let new_head = git_out(tmp.path(), &["rev-parse", "HEAD"]);
        let (_, _, _, _, head_target2, digest_after_commit) =
            get_repo_refs_signature(&handle(&tmp)).unwrap();
        assert_eq!(head_target2, new_head);
        assert_ne!(digest_after_branch, digest_after_commit);

        // Detached HEAD.
        git_ok(tmp.path(), &["checkout", "-q", "--detach", "HEAD"]);
        let (_, _, detached2, head_name2, head_target3, _) =
            get_repo_refs_signature(&handle(&tmp)).unwrap();
        assert!(detached2);
        assert_eq!(head_name2, "HEAD");
        assert_eq!(head_target3, new_head);

        // Unborn repository.
        let empty = init_repo("read-ops-refs-signature-unborn");
        let (_, unborn2, detached3, head_name3, head_target4, digest_unborn) =
            get_repo_refs_signature(&handle(&empty)).unwrap();
        assert!(unborn2);
        assert!(!detached3);
        assert_eq!(head_name3, "");
        assert_eq!(head_target4, "");
        assert_eq!(digest_unborn.len(), 32);

        // Missing repository returns None.
        let missing = RepoHandle::new(empty.path().join("missing-repo"));
        assert!(get_repo_refs_signature(&missing).is_none());
    }

    #[test]
    fn get_commit_and_blame_report_history_and_line_attribution() {
        let tmp = init_repo("read-ops-commit-blame");
        fs::write(tmp.path().join("file.txt"), "line1\nline2\nline3\n").unwrap();
        commit_all(&tmp, "first");
        let repo = handle(&tmp);
        let c1 = git_out(tmp.path(), &["rev-parse", "HEAD"]);

        fs::write(tmp.path().join("file.txt"), "line1\nline2-changed\nline3\n").unwrap();
        commit_all(&tmp, "second");
        let c2 = git_out(tmp.path(), &["rev-parse", "HEAD"]);

        fs::write(
            tmp.path().join("file.txt"),
            "line1\nline2-changed\nline3-changed\n",
        )
        .unwrap();
        commit_all(&tmp, "third");
        let c3 = git_out(tmp.path(), &["rev-parse", "HEAD"]);

        let commit1 = get_commit(RepoInput::Path(tmp.path()), &c1).unwrap();
        assert_eq!(commit1.sha, c1);
        assert_eq!(commit1.message, "first");
        assert_eq!(commit1.author_name, "Test");
        assert_eq!(commit1.author_email, "test@example.com");
        assert_eq!(commit1.author_date.len(), 25);
        assert!(commit1.author_date.ends_with("+00:00"));
        assert!(commit1.parent_shas.is_empty());
        assert!(commit1.refs.is_empty());

        let commit2 = get_commit(RepoInput::Handle(&repo), &c2).unwrap();
        assert_eq!(commit2.parent_shas, vec![c1.clone()]);
        assert_eq!(commit2.message, "second");
        // Short prefixes resolve like pygit2's Repository.get().
        let path_str = tmp.path().to_string_lossy().into_owned();
        let short = get_commit(RepoInput::Str(&path_str), &c1[..8]);
        assert_eq!(short.as_ref().map(|c| c.sha.as_str()), Some(c1.as_str()));
        assert_eq!(
            get_commit_details(RepoInput::Path(tmp.path()), &c2)
                .unwrap()
                .sha,
            c2
        );
        assert!(get_commit(RepoInput::Path(tmp.path()), "deadbeef").is_none());

        let lines = blame_file(&repo, "file.txt").unwrap();
        assert_eq!(lines.len(), 3);
        assert_eq!(lines[0].line_no, 1);
        assert_eq!(lines[0].line_content, "line1");
        assert_eq!(lines[0].commit_sha, c1);
        assert_eq!(lines[0].author, "Test");
        assert_eq!(lines[1].line_content, "line2-changed");
        assert_eq!(lines[1].commit_sha, c2);
        assert_eq!(lines[2].line_content, "line3-changed");
        assert_eq!(lines[2].commit_sha, c3);
    }

    #[test]
    fn get_commit_formats_author_date_in_utc_isoformat() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("read-ops-commit-date");
        git_ok(tmp.path(), &["init", "-q", "-b", "main"]);
        git_ok(tmp.path(), &["config", "user.name", "Test"]);
        git_ok(tmp.path(), &["config", "user.email", "test@example.com"]);
        fs::write(tmp.path().join("f.txt"), "x\n").unwrap();
        git_ok(tmp.path(), &["add", "-A"]);
        let out = Command::new("git")
            .args(["commit", "-q", "-m", "dated"])
            .current_dir(tmp.path())
            .env("GIT_AUTHOR_DATE", "2023-11-14T22:13:20+00:00")
            .env("GIT_COMMITTER_DATE", "2023-11-14T22:13:20+00:00")
            .output()
            .expect("spawn git commit");
        assert!(out.status.success(), "{}", String::from_utf8_lossy(&out.stderr));
        let sha = git_out(tmp.path(), &["rev-parse", "HEAD"]);
        let commit = get_commit(RepoInput::Path(tmp.path()), &sha).unwrap();
        // Python datetime.fromtimestamp(1700000000, tz=UTC).isoformat()
        assert_eq!(commit.author_date, "2023-11-14T22:13:20+00:00");
    }

    #[test]
    fn inspect_head_for_undo_reports_subject_amend_sync_and_status() {
        let tmp = init_repo("read-ops-undo");
        fs::write(tmp.path().join("f.txt"), "a\n").unwrap();
        git_ok(tmp.path(), &["add", "-A"]);
        git_ok(
            tmp.path(),
            &[
                "commit",
                "-q",
                "-m",
                "Subject line\n\nBody line 1\nBody line 2",
            ],
        );
        let repo = handle(&tmp);
        let first_head = git_out(tmp.path(), &["rev-parse", "HEAD"]);
        let timestamp = git_out(tmp.path(), &["show", "-s", "--format=%ct", "HEAD"])
            .parse::<i64>()
            .unwrap();

        let inspection = inspect_head_for_undo(&repo).unwrap().unwrap();
        assert_eq!(inspection.head_oid, first_head);
        assert_eq!(inspection.short_oid, first_head[..8]);
        assert_eq!(inspection.subject, "Subject line");
        assert_eq!(inspection.description, "Body line 1\nBody line 2");
        assert_eq!(inspection.author_name, "Test");
        assert_eq!(inspection.author_email, "test@example.com");
        assert_eq!(inspection.timestamp, timestamp);
        assert!(inspection.parent_oids.is_empty());
        assert!(inspection.is_root_commit);
        assert!(!inspection.is_merge_commit);
        assert!(!inspection.is_detached_head);
        assert_eq!(inspection.upstream_name, None);
        assert!(!inspection.is_pushed_to_upstream);
        assert!(!inspection.was_amended);
        assert_eq!(inspection.pre_amend_oid, None);
        assert!(!inspection.has_staged_changes);
        assert!(!inspection.has_unstaged_changes);

        // Untracked/staged flags.
        fs::write(tmp.path().join("new.txt"), "new\n").unwrap();
        let dirty = inspect_head_for_undo(&repo).unwrap().unwrap();
        assert!(dirty.has_unstaged_changes);
        assert!(!dirty.has_staged_changes);
        git_ok(tmp.path(), &["add", "new.txt"]);
        let staged_only = inspect_head_for_undo(&repo).unwrap().unwrap();
        assert!(staged_only.has_staged_changes);

        // Amend detection via HEAD reflog (newest entry is the amend).
        git_ok(tmp.path(), &["commit", "-q", "--amend", "-m", "Amended subject"]);
        let amended_head = git_out(tmp.path(), &["rev-parse", "HEAD"]);
        let amended = inspect_head_for_undo(&repo).unwrap().unwrap();
        assert_eq!(amended.head_oid, amended_head);
        assert_ne!(amended.head_oid, first_head);
        assert_eq!(amended.subject, "Amended subject");
        assert!(amended.was_amended);
        assert_eq!(amended.pre_amend_oid.as_deref(), Some(first_head.as_str()));

        // Upstream sync: tracking branch at the same commit counts as pushed.
        git_ok(
            tmp.path(),
            &["remote", "add", "origin", "/nonexistent-remote"],
        );
        git_ok(tmp.path(), &["update-ref", "refs/remotes/origin/main", "HEAD"]);
        git_ok(tmp.path(), &["config", "branch.main.remote", "origin"]);
        git_ok(tmp.path(), &["config", "branch.main.merge", "refs/heads/main"]);
        let pushed = inspect_head_for_undo(&repo).unwrap().unwrap();
        assert_eq!(pushed.upstream_name.as_deref(), Some("origin/main"));
        assert!(pushed.is_pushed_to_upstream);

        // Merge commit has two parents and is_merge_commit.
        git_ok(tmp.path(), &["checkout", "-q", "-b", "side"]);
        fs::write(tmp.path().join("side.txt"), "side\n").unwrap();
        commit_all(&tmp, "side commit");
        git_ok(tmp.path(), &["checkout", "-q", "main"]);
        git_ok(tmp.path(), &["merge", "-q", "--no-edit", "--no-ff", "side"]);
        let merge = inspect_head_for_undo(&repo).unwrap().unwrap();
        assert_eq!(merge.parent_oids.len(), 2);
        assert!(merge.is_merge_commit);
        assert!(!merge.is_root_commit);

        // Unborn HEAD returns None.
        let empty = init_repo("read-ops-undo-unborn");
        assert!(inspect_head_for_undo(&handle(&empty)).unwrap().is_none());
    }

    #[test]
    fn inspect_head_for_undo_detects_detached_head() {
        let tmp = init_repo("read-ops-undo-detached");
        fs::write(tmp.path().join("f.txt"), "a\n").unwrap();
        commit_all(&tmp, "init");
        git_ok(tmp.path(), &["checkout", "-q", "--detach", "HEAD"]);
        let inspection = inspect_head_for_undo(&handle(&tmp)).unwrap().unwrap();
        assert!(inspection.is_detached_head);
    }

    #[test]
    fn sparse_checkout_status_and_diff_avoid_phantom_deletions() {
        let tmp = init_repo("read-ops-sparse");
        fs::create_dir_all(tmp.path().join("apps").join("api")).unwrap();
        fs::create_dir_all(tmp.path().join("libs").join("core")).unwrap();
        fs::write(tmp.path().join("apps/api/app.py"), "v = 1\n").unwrap();
        fs::write(tmp.path().join("libs/core/mod.py"), "m = 1\n").unwrap();
        commit_all(&tmp, "init");
        git_ok(tmp.path(), &["sparse-checkout", "init", "--cone"]);
        git_ok(tmp.path(), &["sparse-checkout", "set", "apps/api"]);
        // Empirically (git 2.98.0) the excluded file is removed from the worktree
        // while remaining in the index with skip-worktree set.
        assert!(!tmp.path().join("libs/core/mod.py").exists());

        fs::write(tmp.path().join("apps/api/app.py"), "v = 2\n").unwrap();
        let diff = get_diff(&handle(&tmp), "apps/api/app.py", false, None, None).unwrap();
        assert!(diff_lines(&diff)
            .iter()
            .any(|(origin, content)| origin == "+" && content == "v = 2"));
        let excluded = get_diff(&handle(&tmp), "libs/core/mod.py", false, None, None).unwrap();
        assert!(excluded.hunks.is_empty());

        let status = get_status(&handle(&tmp)).unwrap();
        assert!(status
            .unstaged
            .iter()
            .any(|f| f.path == "apps/api/app.py" && f.change_type == "modified"));
        assert!(!status
            .staged
            .iter()
            .chain(status.unstaged.iter())
            .any(|f| f.path == "libs/core/mod.py"));
        assert!(!status.untracked.iter().any(|p| p == "libs/core/mod.py"));
    }

    #[test]
    fn merge_msg_path_resolves_through_git_dir() {
        let tmp = init_repo("read-ops-merge-msg");
        let handle = RepoHandle::new(tmp.path());
        let expected = tmp.path().join(".git").join("MERGE_MSG");
        assert_eq!(get_merge_msg_path(RepoInput::Handle(&handle)).unwrap(), expected);
        assert_eq!(get_merge_msg_path(RepoInput::Path(tmp.path())).unwrap(), expected);
        let path_str = tmp.path().to_string_lossy().into_owned();
        assert_eq!(
            get_merge_msg_path(RepoInput::Str(&path_str)).unwrap(),
            expected
        );
    }

    #[test]
    fn libgit2_memory_limits_configuration_is_idempotent() {
        // Mirrors test_vp25_read_ops.py::test_libgit2_memory_limits.
        configure_libgit2_memory_limits(32);
        configure_libgit2_memory_limits(32);
        configure_libgit2_cache_limits(false);
        configure_libgit2_cache_limits(true);
    }
}
