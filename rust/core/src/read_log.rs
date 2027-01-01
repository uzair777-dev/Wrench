//! Port of `src/wrench/core/read_log.py` (Phase 3 Step 3.3).
//!
//! Commit log walking, filtering and the paginated walker cache for read
//! operations. `read_ops.py` re-exports every name moved into `read_log.py`
//! (audit F-15); the Rust port lives here as its own module so the read_ops
//! follow-up can re-export it without pulling in the rest of read_ops.
//!
//! Wiring notes:
//! - Models come from [`crate::models`] (`Commit`, `LogFilter`, `LogPage`);
//!   repository-open and libgit2 errors are mapped through [`crate::errors`].
//! - `RepoHandle` no longer carries an open pygit2 repository, so each entry
//!   point opens a fresh `git2::Repository` from `repo.path` (the same
//!   adaptation `read_ops.rs` documents for `_borrow_or_open_repo`).
//! - The Python walker cache stores a live `pygit2` revwalk plus the peeked
//!   commit. A `git2::Revwalk<'repo>` borrows its `Repository`, so it cannot be
//!   stored in a `'static` cache alongside a freshly opened repository.
//!   Instead the cache stores the buffered peek commit, cursor SHA and refs
//!   digest; on a cache hit the walker is recreated and seeked past the
//!   buffered commit before scanning. Observable results, `has_more`,
//!   `next_cursor_sha`, `scanned_count` and LRU eviction match the Python
//!   implementation.
//! - `_repo_refs_digest` uses the crate-private BLAKE2b helper (16-byte
//!   digest, hex encoded), byte-for-byte matching Python's
//!   `hashlib.blake2b(digest_size=16).hexdigest()`.
//! - `iter_commits` returns an eager `Vec<Commit>` rather than borrowing a
//!   repository-backed iterator across the function boundary; the yielded
//!   commits and ordering are identical to the Python generator.

use std::collections::HashSet;
use std::path::Path;
use std::sync::{Mutex, OnceLock};

use git2::{BranchType, Commit as Git2Commit, Oid, Repository, Revwalk, Sort};

use crate::blake2::{blake2b_16, hex_encode};
use crate::errors::{CoreError, WrenchGitError, WrenchRepoNotFoundError};
use crate::models::{Commit, LogFilter, LogPage};
use crate::RepoHandle;

/// Maximum number of cached walker continuation entries (Python
/// `_WALKER_CACHE_MAXSIZE`).
const WALKER_CACHE_MAXSIZE: usize = 8;

/// Remote tracking branch tips are sorted newest-first and capped at this many
/// tips per walk (Python OPT-11).
const MAX_REMOTE_BRANCH_TIPS: usize = 150;

// ---------------------------------------------------------------------------
// Internal helpers
// ---------------------------------------------------------------------------

fn open_repo(path: &Path) -> Result<Repository, CoreError> {
    Repository::open(path).map_err(|err| {
        CoreError::RepoNotFound(WrenchRepoNotFoundError::new(err.message().to_string()))
    })
}

fn core_git_error(err: git2::Error) -> CoreError {
    CoreError::WrenchGit(WrenchGitError::new(err.message().to_string()))
}

fn is_head_unborn(repo: &Repository) -> bool {
    match repo.head() {
        Ok(_) => false,
        Err(err) => matches!(
            err.code(),
            git2::ErrorCode::UnbornBranch | git2::ErrorCode::NotFound
        ),
    }
}

fn head_target_oid(repo: &Repository) -> Option<Oid> {
    let head = repo.head().ok()?;
    if let Some(oid) = head.target() {
        return Some(oid);
    }
    head.peel_to_commit().ok().map(|commit| commit.id())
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

pub(crate) fn unix_isoformat_utc(timestamp: i64) -> String {
    // Python `datetime.fromtimestamp(timestamp, tz=UTC).isoformat()`.
    const SECS_PER_DAY: i64 = 86_400;
    let days = timestamp.div_euclid(SECS_PER_DAY);
    let secs_of_day = timestamp.rem_euclid(SECS_PER_DAY);
    let z = days + 719_468;
    let era = if z >= 0 { z } else { z - 146_096 } / 146_097;
    let doe = z - era * 146_097;
    let yoe = (doe - doe / 1_460 + doe / 36_524 - doe / 146_096) / 365;
    let mut year = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let day = doy - (153 * mp + 2) / 5 + 1;
    let month = if mp < 10 { mp + 3 } else { mp - 9 };
    if month <= 2 {
        year += 1;
    }
    let hour = secs_of_day / 3_600;
    let minute = (secs_of_day % 3_600) / 60;
    let second = secs_of_day % 60;
    format!(
        "{:04}-{:02}-{:02}T{:02}:{:02}:{:02}+00:00",
        year, month, day, hour, minute, second
    )
}

/// Convert a libgit2 commit into the shared [`Commit`] model (port of
/// `_commit_from_pygit2`).
pub fn commit_from_git2(commit: &Git2Commit<'_>) -> Commit {
    let author = commit.author();
    let author_date = unix_isoformat_utc(author.when().seconds());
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

// ---------------------------------------------------------------------------
// Walker cache
// ---------------------------------------------------------------------------

type FilterKey = (
    Option<String>,
    Option<String>,
    Option<String>,
    Option<String>,
    Option<String>,
);

/// Python cache key:
/// `(repo_path, repo_obj_id, repo_generation, head_sha, all_refs, filter_key)`.
///
/// `RepoHandle` only exposes `path` (no live repository object or
/// `_generation`), so the object identity slot is a constant placeholder and
/// generation is 0. Entry validity still checks the refs digest, so branch
/// movement invalidates stale cursors.
#[derive(Debug, Clone, PartialEq, Eq)]
struct WalkerCacheKey {
    repo_path: String,
    repo_obj_id: usize,
    repo_generation: i64,
    head_sha: String,
    all_refs: bool,
    filter_key: FilterKey,
}

#[derive(Debug, Clone)]
struct WalkerCacheEntry {
    buffered_commit: Commit,
    cursor_sha: String,
    refs_digest: String,
}

#[derive(Default)]
struct WalkerCache {
    entries: Vec<(WalkerCacheKey, WalkerCacheEntry)>,
}

impl WalkerCache {
    fn new() -> Self {
        Self {
            entries: Vec::new(),
        }
    }

    fn take(
        &mut self,
        key: &WalkerCacheKey,
        cursor_sha: &str,
        refs_digest: &str,
    ) -> Option<WalkerCacheEntry> {
        let pos = self.entries.iter().position(|(k, _)| k == key)?;
        let (_, entry) = self.entries.remove(pos);
        if entry.cursor_sha == cursor_sha && entry.refs_digest == refs_digest {
            Some(entry)
        } else {
            None
        }
    }

    fn put(&mut self, key: WalkerCacheKey, entry: WalkerCacheEntry) {
        if let Some(pos) = self.entries.iter().position(|(k, _)| k == &key) {
            self.entries.remove(pos);
        }
        self.entries.push((key, entry));
        while self.entries.len() > WALKER_CACHE_MAXSIZE {
            self.entries.remove(0);
        }
    }
}

fn walker_cache() -> &'static Mutex<WalkerCache> {
    static CELL: OnceLock<Mutex<WalkerCache>> = OnceLock::new();
    CELL.get_or_init(|| Mutex::new(WalkerCache::new()))
}

fn take_cached_entry(
    key: &WalkerCacheKey,
    cursor_sha: &str,
    refs_digest: &str,
) -> Option<WalkerCacheEntry> {
    let mut cache = walker_cache()
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner());
    cache.take(key, cursor_sha, refs_digest)
}

fn put_cached_entry(key: WalkerCacheKey, entry: WalkerCacheEntry) {
    let mut cache = walker_cache()
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner());
    cache.put(key, entry);
}

// ---------------------------------------------------------------------------
// Refs digest and walker creation
// ---------------------------------------------------------------------------

/// BLAKE2b digest of HEAD plus (when `all_refs`) all local/remote branch tips
/// (port of `_repo_refs_digest`).
pub fn repo_refs_digest(repo: &Repository, all_refs: bool) -> String {
    let mut data: Vec<u8> = Vec::new();
    let head_str = head_target_oid(repo)
        .map(|oid| oid.to_string())
        .unwrap_or_default();
    data.extend_from_slice(head_str.as_bytes());

    if all_refs {
        let mut local_tips: Vec<(String, String)> = Vec::new();
        if let Ok(branches) = repo.branches(Some(BranchType::Local)) {
            for item in branches {
                let Ok((branch, _)) = item else {
                    continue;
                };
                let Ok(branch_name) = branch.name() else {
                    continue;
                };
                match branch.get().peel_to_commit() {
                    Ok(commit) => {
                        local_tips.push((branch_name.to_string(), commit.id().to_string()));
                    }
                    Err(exc) => {
                        log::debug!(
                            "Skipping branch '{}' in refs digest: {}",
                            branch_name,
                            exc
                        );
                    }
                }
            }
        }
        local_tips.sort_by(|a, b| a.0.cmp(&b.0));
        for (branch_name, tip) in local_tips {
            data.extend_from_slice(format!("local:{branch_name}:{tip};").as_bytes());
        }

        let mut remote_tips: Vec<(String, String)> = Vec::new();
        if let Ok(branches) = repo.branches(Some(BranchType::Remote)) {
            for item in branches {
                let Ok((branch, _)) = item else {
                    continue;
                };
                let Ok(branch_name) = branch.name() else {
                    continue;
                };
                if branch_name.ends_with("/HEAD") {
                    continue;
                }
                match branch.get().peel_to_commit() {
                    Ok(commit) => {
                        remote_tips.push((branch_name.to_string(), commit.id().to_string()));
                    }
                    Err(exc) => {
                        log::debug!(
                            "Skipping remote branch '{}' in refs digest: {}",
                            branch_name,
                            exc
                        );
                    }
                }
            }
        }
        remote_tips.sort_by(|a, b| a.0.cmp(&b.0));
        for (branch_name, tip) in remote_tips {
            data.extend_from_slice(format!("remote:{branch_name}:{tip};").as_bytes());
        }
    }

    hex_encode(&blake2b_16(&data))
}

/// Create a commit walker seeded from HEAD (and, when `all_refs`, local
/// branches, newest 150 remote branch tips, and peeled commit tags), sorted
/// topologically + by time (port of `_create_walker`).
pub fn create_walker<'r>(
    repo: &'r Repository,
    all_refs: bool,
) -> Result<Revwalk<'r>, git2::Error> {
    let head_target = repo.head()?.peel_to_commit()?.id();
    let mut walker = repo.revwalk()?;
    walker.set_sorting(Sort::TOPOLOGICAL | Sort::TIME)?;
    walker.push(head_target)?;

    if all_refs {
        let mut pushed_oids: HashSet<Oid> = HashSet::new();
        pushed_oids.insert(head_target);

        // 1. Local branches
        if let Ok(branches) = repo.branches(Some(BranchType::Local)) {
            for item in branches {
                let Ok((branch, _)) = item else {
                    continue;
                };
                match branch.get().peel_to_commit() {
                    Ok(commit) => {
                        let target = commit.id();
                        if !pushed_oids.contains(&target) {
                            match walker.push(target) {
                                Ok(()) => {
                                    pushed_oids.insert(target);
                                }
                                Err(exc) => log::debug!(
                                    "Failed pushing local branch commit in walker: {}",
                                    exc
                                ),
                            }
                        }
                    }
                    Err(exc) => {
                        log::debug!("Failed peeling branch commit in walker: {}", exc);
                    }
                }
            }
        }

        // 2. Remote tracking branches (sorted newest-first, capped at 150 tips)
        let mut remote_tips: Vec<(i64, Oid)> = Vec::new();
        if let Ok(branches) = repo.branches(Some(BranchType::Remote)) {
            for item in branches {
                let Ok((branch, _)) = item else {
                    continue;
                };
                let Ok(branch_name) = branch.name() else {
                    continue;
                };
                if branch_name.ends_with("/HEAD") {
                    continue;
                }
                match branch.get().peel_to_commit() {
                    Ok(commit) => {
                        remote_tips.push((commit.time().seconds(), commit.id()));
                    }
                    Err(exc) => {
                        log::debug!("Failed peeling remote branch in walker: {}", exc);
                    }
                }
            }
        }
        remote_tips.sort_by(|a, b| b.0.cmp(&a.0));
        for (_, tip_oid) in remote_tips.into_iter().take(MAX_REMOTE_BRANCH_TIPS) {
            if !pushed_oids.contains(&tip_oid) {
                match walker.push(tip_oid) {
                    Ok(()) => {
                        pushed_oids.insert(tip_oid);
                    }
                    Err(exc) => {
                        log::debug!("Failed pushing remote branch in walker: {}", exc);
                    }
                }
            }
        }

        // 3. Peeled tags (non-commit tags are ignored, like Python's ValueError)
        if let Ok(references) = repo.references() {
            for item in references {
                let Ok(reference) = item else {
                    continue;
                };
                let Ok(ref_name) = reference.name() else {
                    continue;
                };
                if !ref_name.starts_with("refs/tags/") {
                    continue;
                }
                if let Ok(commit) = reference.peel_to_commit() {
                    let oid = commit.id();
                    if !pushed_oids.contains(&oid) {
                        match walker.push(oid) {
                            Ok(()) => {
                                pushed_oids.insert(oid);
                            }
                            Err(exc) => {
                                log::debug!("Failed pushing tag commit in walker: {}", exc);
                            }
                        }
                    }
                }
            }
        }
    }

    Ok(walker)
}

// ---------------------------------------------------------------------------
// Filtering helpers
// ---------------------------------------------------------------------------

/// Check if a commit modified the given path against its first parent (root
/// commits diff against the empty tree) (port of `_commit_touches_path`).
pub fn commit_touches_path(repo: &Repository, commit_sha: &str, path: &str) -> bool {
    let result = (|| -> Result<bool, git2::Error> {
        let Some(commit) = find_commit_obj(repo, commit_sha) else {
            return Ok(false);
        };
        let commit_tree = commit.tree()?;
        let parent_tree = if commit.parent_count() > 0 {
            Some(commit.parent(0)?.tree()?)
        } else {
            None
        };
        let diff = repo.diff_tree_to_tree(parent_tree.as_ref(), Some(&commit_tree), None)?;
        let prefix = format!("{}/", path.trim_end_matches('/'));
        for delta in diff.deltas() {
            for file in [delta.old_file(), delta.new_file()] {
                if let Some(delta_path) = file.path() {
                    let delta_path = delta_path.to_string_lossy();
                    if delta_path == path || delta_path.starts_with(&prefix) {
                        return Ok(true);
                    }
                }
            }
        }
        Ok(false)
    })();

    match result {
        Ok(matched) => matched,
        Err(exc) => {
            log::debug!("Failed checking commit path touch: {}", exc);
            false
        }
    }
}

/// Apply a [`LogFilter`] to a commit (port of `_matches_log_filter`).
pub fn matches_log_filter(
    repo: &Repository,
    commit: &Commit,
    log_filter: Option<&LogFilter>,
) -> bool {
    let Some(log_filter) = log_filter else {
        return true;
    };
    if let Some(author) = log_filter.author.as_deref() {
        if !author.is_empty() {
            let author_lower = author.to_lowercase();
            if !commit.author_name.to_lowercase().contains(&author_lower)
                && !commit.author_email.to_lowercase().contains(&author_lower)
            {
                return false;
            }
        }
    }
    if let Some(message_substring) = log_filter.message_substring.as_deref() {
        if !message_substring.is_empty()
            && !commit
                .message
                .to_lowercase()
                .contains(&message_substring.to_lowercase())
        {
            return false;
        }
    }
    if let Some(date_from) = log_filter.date_from.as_deref() {
        if !date_from.is_empty() && commit.author_date.as_str() < date_from {
            return false;
        }
    }
    if let Some(date_to) = log_filter.date_to.as_deref() {
        if !date_to.is_empty() && commit.author_date.as_str() > date_to {
            return false;
        }
    }
    if let Some(path) = log_filter.path.as_deref() {
        if !path.is_empty() && !commit_touches_path(repo, &commit.sha, path) {
            return false;
        }
    }
    true
}

// ---------------------------------------------------------------------------
// Public read APIs
// ---------------------------------------------------------------------------

fn empty_log_page(scanned_count: i64) -> LogPage {
    LogPage {
        commits: Vec::new(),
        next_cursor_sha: None,
        has_more: false,
        scanned_count,
    }
}

fn iter_commits_in_repo(
    repo: &Repository,
    all_refs: bool,
) -> Result<Vec<Commit>, git2::Error> {
    if is_head_unborn(repo) {
        return Ok(Vec::new());
    }
    let walker = create_walker(repo, all_refs)?;
    let mut commits: Vec<Commit> = Vec::new();
    for oid_result in walker {
        let oid = oid_result?;
        let commit = repo.find_commit(oid)?;
        commits.push(commit_from_git2(&commit));
    }
    Ok(commits)
}

/// Yield commits in topological/time order (port of `iter_commits`).
///
/// When `all_refs` is true, seeds from local branches, remote branches, tags,
/// and HEAD.
pub fn iter_commits(repo: &RepoHandle, all_refs: bool) -> Result<Vec<Commit>, CoreError> {
    let r = open_repo(&repo.path)?;
    iter_commits_in_repo(&r, all_refs).map_err(core_git_error)
}

/// Position `walker` just past `target_sha`, optionally counting every raw
/// commit scanned. Returns `false` if the target was not present.
fn seek_walker_past(
    walker: &mut Revwalk<'_>,
    target_sha: &str,
    count_scanned: bool,
    scanned_count: &mut i64,
) -> bool {
    for raw_commit in walker.by_ref() {
        let Ok(oid) = raw_commit else {
            continue;
        };
        if count_scanned {
            *scanned_count += 1;
        }
        if oid.to_string() == target_sha {
            return true;
        }
    }
    false
}

/// Fetch a bounded page of commits without loading full repository history
/// (port of `get_log_page`).
pub fn get_log_page(
    repo: &RepoHandle,
    filter: Option<&LogFilter>,
    limit: i64,
    cursor_sha: Option<&str>,
    all_refs: bool,
) -> Result<LogPage, CoreError> {
    if limit <= 0 {
        return Ok(empty_log_page(0));
    }

    let r = open_repo(&repo.path)?;
    if is_head_unborn(&r) {
        return Ok(empty_log_page(0));
    }
    let Some(head_oid) = head_target_oid(&r) else {
        return Ok(empty_log_page(0));
    };

    let head_sha = head_oid.to_string();
    let refs_digest = repo_refs_digest(&r, all_refs);
    let filter_key: FilterKey = (
        filter.and_then(|f| f.author.clone()),
        filter.and_then(|f| f.message_substring.clone()),
        filter.and_then(|f| f.date_from.clone()),
        filter.and_then(|f| f.date_to.clone()),
        filter.and_then(|f| f.path.clone()),
    );
    let cache_key = WalkerCacheKey {
        repo_path: repo.path.to_string_lossy().into_owned(),
        repo_obj_id: 0,
        repo_generation: 0,
        head_sha,
        all_refs,
        filter_key,
    };

    let cached_entry = cursor_sha
        .map(|cursor| take_cached_entry(&cache_key, cursor, &refs_digest))
        .unwrap_or(None);

    let mut walker = create_walker(&r, all_refs).map_err(core_git_error)?;
    let mut buffered_commit: Option<Commit> = None;
    let mut scanned_count: i64 = 0;

    if let Some(cursor) = cursor_sha {
        if let Some(entry) = cached_entry {
            let buffered_sha = entry.buffered_commit.sha.clone();
            if seek_walker_past(&mut walker, &buffered_sha, false, &mut scanned_count) {
                buffered_commit = Some(entry.buffered_commit);
            } else {
                // Stale entry (should not normally happen with matching digest):
                // fall back to the cursor seek path.
                walker = create_walker(&r, all_refs).map_err(core_git_error)?;
                if !seek_walker_past(&mut walker, cursor, true, &mut scanned_count) {
                    return Ok(empty_log_page(scanned_count));
                }
            }
        } else if !seek_walker_past(&mut walker, cursor, true, &mut scanned_count) {
            return Ok(empty_log_page(scanned_count));
        }
    }

    let mut collected: Vec<Commit> = Vec::new();
    if let Some(commit) = buffered_commit {
        if matches_log_filter(&r, &commit, filter) {
            collected.push(commit);
        }
    }

    let mut peek_commit: Option<Commit> = None;
    if (collected.len() as i64) <= limit {
        for raw_commit in walker {
            let Ok(oid) = raw_commit else {
                continue;
            };
            scanned_count += 1;
            let Ok(git_commit) = r.find_commit(oid) else {
                continue;
            };
            let commit = commit_from_git2(&git_commit);
            if !matches_log_filter(&r, &commit, filter) {
                continue;
            }
            if (collected.len() as i64) < limit {
                collected.push(commit);
            } else {
                // Peek one extra matching commit so has_more is real, then
                // stash it for the next page.
                peek_commit = Some(commit);
                break;
            }
        }
    }

    let has_more = peek_commit.is_some();
    let next_cursor_sha = if has_more {
        collected.last().map(|commit| commit.sha.clone())
    } else {
        None
    };

    if has_more {
        if let (Some(cursor), Some(peek)) = (next_cursor_sha.as_deref(), peek_commit) {
            put_cached_entry(
                cache_key,
                WalkerCacheEntry {
                    buffered_commit: peek,
                    cursor_sha: cursor.to_string(),
                    refs_digest: refs_digest.clone(),
                },
            );
        }
    }

    Ok(LogPage {
        commits: collected,
        next_cursor_sha,
        has_more,
        scanned_count,
    })
}

/// Walk the commit log, paginated with optional filtering (port of `get_log`).
pub fn get_log(
    repo: &RepoHandle,
    filter: Option<&LogFilter>,
    limit: i64,
    offset: i64,
    all_refs: bool,
) -> Result<Vec<Commit>, CoreError> {
    let r = open_repo(&repo.path)?;
    if is_head_unborn(&r) {
        return Ok(Vec::new());
    }

    let commits_iter = iter_commits_in_repo(&r, all_refs).map_err(core_git_error)?;
    let mut commits: Vec<Commit> = Vec::new();
    let mut skipped: i64 = 0;

    for commit in commits_iter {
        if !matches_log_filter(&r, &commit, filter) {
            continue;
        }
        if skipped < offset {
            skipped += 1;
            continue;
        }
        commits.push(commit);
        if (commits.len() as i64) >= limit {
            break;
        }
    }

    Ok(commits)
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

    /// Commit with deterministic author/committer identity and dates.
    fn commit_with_meta(
        tmp: &TempDir,
        message: &str,
        author_name: &str,
        author_email: &str,
        date: &str,
    ) -> String {
        git_ok(tmp.path(), &["add", "-A"]);
        let out = Command::new("git")
            .args(["commit", "-q", "-m", message])
            .current_dir(tmp.path())
            .env("GIT_AUTHOR_NAME", author_name)
            .env("GIT_AUTHOR_EMAIL", author_email)
            .env("GIT_AUTHOR_DATE", date)
            .env("GIT_COMMITTER_NAME", author_name)
            .env("GIT_COMMITTER_EMAIL", author_email)
            .env("GIT_COMMITTER_DATE", date)
            .output()
            .expect("spawn git commit");
        assert!(
            out.status.success(),
            "git commit failed: {}",
            String::from_utf8_lossy(&out.stderr)
        );
        git_out(tmp.path(), &["rev-parse", "HEAD"])
    }

    fn make_linear_history(tmp: &TempDir, count: usize) -> Vec<String> {
        let mut shas = Vec::with_capacity(count);
        for idx in 0..count {
            fs::write(
                tmp.path().join("file.txt"),
                format!("commit {idx}\n"),
            )
            .unwrap();
            let date = format!("2024-01-01T{:02}:{:02}:00+00:00", idx / 60, idx % 60);
            let sha = commit_with_meta(
                tmp,
                &format!("commit message #{idx:02}"),
                "Dev",
                "dev@example.com",
                &date,
            );
            shas.push(sha);
        }
        shas
    }

    #[test]
    fn get_log_empty_and_basic_ordering_limit_offset() {
        let empty = init_repo("read-log-empty");
        assert!(get_log(&handle(&empty), None, 100, 0, false).unwrap().is_empty());
        assert!(iter_commits(&handle(&empty), false).unwrap().is_empty());
        assert_eq!(
            get_log_page(&handle(&empty), None, 10, None, false).unwrap(),
            LogPage {
                commits: Vec::new(),
                next_cursor_sha: None,
                has_more: false,
                scanned_count: 0,
            }
        );

        let tmp = init_repo("read-log-basic");
        fs::write(tmp.path().join("file.txt"), "one\n").unwrap();
        let first = commit_with_meta(
            &tmp,
            "First commit",
            "Alice",
            "alice@example.com",
            "2024-01-01T00:00:00+00:00",
        );
        fs::write(tmp.path().join("file.txt"), "two\n").unwrap();
        let second = commit_with_meta(
            &tmp,
            "Second commit",
            "Bob",
            "bob@example.com",
            "2024-01-02T00:00:00+00:00",
        );
        fs::write(tmp.path().join("file.txt"), "three\n").unwrap();
        let third = commit_with_meta(
            &tmp,
            "Third commit",
            "Carol",
            "carol@example.com",
            "2024-01-03T00:00:00+00:00",
        );

        let commits = get_log(&handle(&tmp), None, 100, 0, false).unwrap();
        assert_eq!(commits.len(), 3);
        assert_eq!(commits[0].sha, third);
        assert_eq!(commits[0].message, "Third commit");
        assert_eq!(commits[1].message, "Second commit");
        assert_eq!(commits[2].message, "First commit");
        assert_eq!(commits[0].author_name, "Carol");
        assert_eq!(commits[0].author_email, "carol@example.com");
        assert_eq!(commits[0].author_date, "2024-01-03T00:00:00+00:00");
        assert!(commits[0].refs.is_empty());
        assert_eq!(commits[0].parent_shas, vec![second.clone()]);
        assert_eq!(commits[1].parent_shas, vec![first.clone()]);
        assert!(commits[2].parent_shas.is_empty());

        let limited = get_log(&handle(&tmp), None, 2, 0, false).unwrap();
        assert_eq!(
            limited.iter().map(|c| c.message.as_str()).collect::<Vec<_>>(),
            vec!["Third commit", "Second commit"]
        );
        let offset = get_log(&handle(&tmp), None, 10, 1, false).unwrap();
        assert_eq!(
            offset.iter().map(|c| c.message.as_str()).collect::<Vec<_>>(),
            vec!["Second commit", "First commit"]
        );

        let iterated = iter_commits(&handle(&tmp), false).unwrap();
        assert_eq!(
            iterated.iter().map(|c| c.sha.clone()).collect::<Vec<_>>(),
            vec![third, second, first]
        );
    }

    #[test]
    fn filters_match_python_truthiness_and_path_semantics() {
        let tmp = init_repo("read-log-filters");
        fs::create_dir_all(tmp.path().join("docs")).unwrap();
        fs::create_dir_all(tmp.path().join("src")).unwrap();
        fs::write(tmp.path().join("docs/a.txt"), "a1\n").unwrap();
        fs::write(tmp.path().join("src/main.rs"), "fn main() {}\n").unwrap();
        let c1 = commit_with_meta(
            &tmp,
            "Initial import",
            "Alice Smith",
            "alice@example.com",
            "2024-01-01T10:00:00+00:00",
        );
        fs::write(tmp.path().join("docs/a.txt"), "a2\n").unwrap();
        fs::write(tmp.path().join("src/lib.rs"), "pub fn x() {}\n").unwrap();
        let c2 = commit_with_meta(
            &tmp,
            "Fix parser BUG",
            "Bob Jones",
            "bob@example.com",
            "2024-01-02T10:00:00+00:00",
        );
        fs::write(tmp.path().join("src/lib.rs"), "pub fn x() -> u8 { 1 }\n").unwrap();
        let c3 = commit_with_meta(
            &tmp,
            "Add feature",
            "Alice Smith",
            "alice@example.com",
            "2024-01-03T10:00:00+00:00",
        );
        fs::write(tmp.path().join("docs/b.txt"), "b\n").unwrap();
        let c4 = commit_with_meta(
            &tmp,
            "Docs update",
            "Carol",
            "carol@example.com",
            "2024-01-04T10:00:00+00:00",
        );
        let h = handle(&tmp);

        let filter_author = LogFilter {
            author: Some("ALICE".to_string()),
            ..Default::default()
        };
        let shas = get_log(&h, Some(&filter_author), 100, 0, false)
            .unwrap()
            .into_iter()
            .map(|c| c.sha)
            .collect::<Vec<_>>();
        assert_eq!(shas, vec![c3.clone(), c1.clone()]);

        let filter_email = LogFilter {
            author: Some("BOB@EXAMPLE".to_string()),
            ..Default::default()
        };
        let shas = get_log(&h, Some(&filter_email), 100, 0, false)
            .unwrap()
            .into_iter()
            .map(|c| c.sha)
            .collect::<Vec<_>>();
        assert_eq!(shas, vec![c2.clone()]);

        let filter_msg = LogFilter {
            message_substring: Some("bug".to_string()),
            ..Default::default()
        };
        let shas = get_log(&h, Some(&filter_msg), 100, 0, false)
            .unwrap()
            .into_iter()
            .map(|c| c.sha)
            .collect::<Vec<_>>();
        assert_eq!(shas, vec![c2.clone()]);

        let filter_from = LogFilter {
            date_from: Some("2024-01-03T00:00:00+00:00".to_string()),
            ..Default::default()
        };
        let shas = get_log(&h, Some(&filter_from), 100, 0, false)
            .unwrap()
            .into_iter()
            .map(|c| c.sha)
            .collect::<Vec<_>>();
        assert_eq!(shas, vec![c4.clone(), c3.clone()]);

        let filter_to = LogFilter {
            date_to: Some("2024-01-02T23:59:59+00:00".to_string()),
            ..Default::default()
        };
        let shas = get_log(&h, Some(&filter_to), 100, 0, false)
            .unwrap()
            .into_iter()
            .map(|c| c.sha)
            .collect::<Vec<_>>();
        assert_eq!(shas, vec![c2.clone(), c1.clone()]);

        let filter_path = LogFilter {
            path: Some("src/lib.rs".to_string()),
            ..Default::default()
        };
        let shas = get_log(&h, Some(&filter_path), 100, 0, false)
            .unwrap()
            .into_iter()
            .map(|c| c.sha)
            .collect::<Vec<_>>();
        assert_eq!(shas, vec![c3.clone(), c2.clone()]);

        // Directory-prefix matching includes the root commit that added
        // src/main.rs.
        let filter_dir = LogFilter {
            path: Some("src".to_string()),
            ..Default::default()
        };
        let shas = get_log(&h, Some(&filter_dir), 100, 0, false)
            .unwrap()
            .into_iter()
            .map(|c| c.sha)
            .collect::<Vec<_>>();
        assert_eq!(shas, vec![c3.clone(), c2.clone(), c1.clone()]);

        let filter_missing = LogFilter {
            path: Some("nonexistent.txt".to_string()),
            ..Default::default()
        };
        assert!(get_log(&h, Some(&filter_missing), 100, 0, false)
            .unwrap()
            .is_empty());

        // Python truthiness: empty-string filter fields are ignored.
        let filter_empty = LogFilter {
            author: Some(String::new()),
            message_substring: Some(String::new()),
            date_from: Some(String::new()),
            date_to: Some(String::new()),
            path: Some(String::new()),
        };
        assert_eq!(
            get_log(&h, Some(&filter_empty), 100, 0, false)
                .unwrap()
                .len(),
            4
        );

        // Direct helper checks: root commit vs empty tree, missing sha.
        let r = Repository::open(tmp.path()).unwrap();
        assert!(commit_touches_path(&r, &c1, "src/main.rs"));
        assert!(commit_touches_path(&r, &c2, "src"));
        assert!(!commit_touches_path(&r, "deadbeef", "src/main.rs"));
        let commit_obj = r.find_commit(Oid::from_str(&c1).unwrap()).unwrap();
        assert!(matches_log_filter(&r, &commit_from_git2(&commit_obj), None));
    }

    #[test]
    fn all_refs_includes_branches_peeled_tags_and_remote_tips() {
        let tmp = init_repo("read-log-all-refs");
        fs::write(tmp.path().join("file.txt"), "base\n").unwrap();
        let base = commit_with_meta(
            &tmp,
            "base",
            "Dev",
            "dev@example.com",
            "2024-01-01T00:00:00+00:00",
        );

        // Commit reachable only through an annotated tag (branch deleted).
        git_ok(tmp.path(), &["checkout", "-q", "-b", "tagged"]);
        fs::write(tmp.path().join("file.txt"), "tagged\n").unwrap();
        let tagged = commit_with_meta(
            &tmp,
            "tagged commit",
            "Dev",
            "dev@example.com",
            "2024-01-02T00:00:00+00:00",
        );
        git_ok(tmp.path(), &["tag", "-a", "v-tagged", "-m", "tagged release"]);

        // Commit reachable only through a remote tracking ref (branch deleted).
        git_ok(tmp.path(), &["checkout", "-q", "-b", "remote-only"]);
        fs::write(tmp.path().join("file.txt"), "remote\n").unwrap();
        let remote_only = commit_with_meta(
            &tmp,
            "remote-only commit",
            "Dev",
            "dev@example.com",
            "2024-01-03T00:00:00+00:00",
        );
        git_ok(
            tmp.path(),
            &["update-ref", "refs/remotes/origin/topic", &remote_only],
        );
        git_ok(
            tmp.path(),
            &[
                "symbolic-ref",
                "refs/remotes/origin/HEAD",
                "refs/remotes/origin/topic",
            ],
        );
        git_ok(tmp.path(), &["checkout", "-q", "main"]);
        git_ok(tmp.path(), &["branch", "-D", "tagged", "remote-only"]);

        // A tag pointing at a non-commit object must be ignored without errors.
        let tree_sha = git_out(tmp.path(), &["rev-parse", "HEAD^{tree}"]);
        git_ok(tmp.path(), &["tag", "v-tree-only", &tree_sha]);

        let h = handle(&tmp);
        let default_refs = get_log(&h, None, 100, 0, false).unwrap();
        assert_eq!(
            default_refs
                .iter()
                .map(|c| c.sha.clone())
                .collect::<Vec<_>>(),
            vec![base.clone()]
        );

        let mut all_shas = get_log(&h, None, 100, 0, true)
            .unwrap()
            .into_iter()
            .map(|c| c.sha)
            .collect::<Vec<_>>();
        all_shas.sort();
        let mut expected = vec![base.clone(), tagged.clone(), remote_only.clone()];
        expected.sort();
        assert_eq!(all_shas, expected);

        let iter_shas = iter_commits(&h, true)
            .unwrap()
            .into_iter()
            .map(|c| c.sha)
            .collect::<Vec<_>>();
        assert_eq!(iter_shas.len(), 3);
        assert!(iter_shas.contains(&base));
        assert!(iter_shas.contains(&tagged));
        assert!(iter_shas.contains(&remote_only));
    }

    #[test]
    fn get_log_page_paginates_uses_cache_and_handles_detached_and_filters() {
        let empty = init_repo("read-log-page-empty");
        assert_eq!(
            get_log_page(&handle(&empty), None, 10, None, false).unwrap(),
            LogPage {
                commits: Vec::new(),
                next_cursor_sha: None,
                has_more: false,
                scanned_count: 0,
            }
        );
        assert_eq!(
            get_log_page(&handle(&empty), None, 0, None, false).unwrap(),
            LogPage {
                commits: Vec::new(),
                next_cursor_sha: None,
                has_more: false,
                scanned_count: 0,
            }
        );

        let tmp = init_repo("read-log-page-history");
        let shas = make_linear_history(&tmp, 12);
        let expected_desc: Vec<String> = shas.iter().rev().cloned().collect();
        let h = handle(&tmp);

        // Multi-page walk reusing the same repo path (cached path).
        let mut all_seen: Vec<String> = Vec::new();
        let mut cursor: Option<String> = None;
        let mut pages = 0;
        let mut scanned_counts = Vec::new();
        loop {
            let page = get_log_page(&h, None, 5, cursor.as_deref(), true).unwrap();
            pages += 1;
            scanned_counts.push(page.scanned_count);
            all_seen.extend(page.commits.iter().map(|c| c.sha.clone()));
            if !page.has_more {
                assert_eq!(page.next_cursor_sha, None);
                break;
            }
            assert_eq!(
                page.next_cursor_sha.as_deref(),
                page.commits.last().map(|c| c.sha.as_str())
            );
            cursor = page.next_cursor_sha.clone();
        }
        assert_eq!(pages, 3);
        assert_eq!(all_seen, expected_desc);
        // Page 1 scans 5 returned + 1 peeked; page 2 resumes from the buffered
        // peek and scans 5; page 3 starts with the buffered commit and scans
        // the one remaining raw commit (#00).
        assert_eq!(scanned_counts, vec![6, 5, 1]);

        // Detached HEAD pagination with explicit cursors (fresh cache miss
        // seek path for the first request).
        git_ok(tmp.path(), &["checkout", "-q", "--detach", &expected_desc[0]]);
        let h2 = handle(&tmp);
        let p1 = get_log_page(&h2, None, 4, None, false).unwrap();
        assert_eq!(
            p1.commits.iter().map(|c| c.sha.clone()).collect::<Vec<_>>(),
            expected_desc[..4]
        );
        assert!(p1.has_more);

        // A cursor-only request with no cache entry exercises the seek path.
        let seek_page = get_log_page(
            &h2,
            None,
            4,
            Some(&expected_desc[2]),
            false,
        )
        .unwrap();
        assert_eq!(
            seek_page
                .commits
                .iter()
                .map(|c| c.sha.clone())
                .collect::<Vec<_>>(),
            expected_desc[3..7]
        );
        // 3 commits scanned to reach cursor + 4 collected + 1 peek = 8.
        assert_eq!(seek_page.scanned_count, 8);

        let p2 = get_log_page(&h2, None, 4, p1.next_cursor_sha.as_deref(), false).unwrap();
        assert_eq!(
            p1.commits
                .iter()
                .chain(p2.commits.iter())
                .map(|c| c.sha.clone())
                .collect::<Vec<_>>(),
            expected_desc[..8]
        );

        let filtered = get_log_page(
            &h2,
            Some(&LogFilter {
                message_substring: Some("#05".to_string()),
                ..Default::default()
            }),
            10,
            None,
            false,
        )
        .unwrap();
        assert_eq!(filtered.commits.len(), 1);
        assert!(filtered.commits[0].message.contains("#05"));

        // Filtered pagination carries the peeked matching commit through cache.
        let filter = LogFilter {
            message_substring: Some("#0".to_string()),
            ..Default::default()
        };
        let f1 = get_log_page(&h2, Some(&filter), 4, None, false).unwrap();
        assert_eq!(
            f1.commits
                .iter()
                .map(|c| c.message.as_str())
                .collect::<Vec<_>>(),
            vec![
                "commit message #09",
                "commit message #08",
                "commit message #07",
                "commit message #06"
            ]
        );
        assert!(f1.has_more);
        let f2 = get_log_page(
            &h2,
            Some(&filter),
            4,
            f1.next_cursor_sha.as_deref(),
            false,
        )
        .unwrap();
        assert_eq!(
            f2.commits
                .iter()
                .map(|c| c.message.as_str())
                .collect::<Vec<_>>(),
            vec![
                "commit message #05",
                "commit message #04",
                "commit message #03",
                "commit message #02"
            ]
        );
        assert!(f2.has_more);
        let f3 = get_log_page(
            &h2,
            Some(&filter),
            10,
            f2.next_cursor_sha.as_deref(),
            false,
        )
        .unwrap();
        assert_eq!(
            f3.commits
                .iter()
                .map(|c| c.message.as_str())
                .collect::<Vec<_>>(),
            vec!["commit message #01", "commit message #00"]
        );
        assert!(!f3.has_more);
        assert_eq!(f3.next_cursor_sha, None);

        // Unknown cursor scans the whole walk and returns an empty page.
        let missing = get_log_page(&h2, None, 5, Some("deadbeef"), false).unwrap();
        assert!(missing.commits.is_empty());
        assert!(!missing.has_more);
        assert_eq!(missing.next_cursor_sha, None);
        assert_eq!(missing.scanned_count, 12);
    }

    #[test]
    fn cache_invalidates_when_refs_digest_changes_and_evicts_lru() {
        let tmp = init_repo("read-log-cache-invalidation");
        let shas = make_linear_history(&tmp, 6);
        let h = handle(&tmp);
        let expected_desc: Vec<String> = shas.iter().rev().cloned().collect();

        let p1 = get_log_page(&h, None, 2, None, true).unwrap();
        assert_eq!(
            p1.commits.iter().map(|c| c.sha.clone()).collect::<Vec<_>>(),
            expected_desc[..2]
        );
        assert!(p1.has_more);

        // Create a new local branch at HEAD without moving HEAD/ref digest for
        // all_refs=false: the all_refs=true digest changes, so the cached entry
        // must be discarded and the cursor seek path used.
        git_ok(tmp.path(), &["branch", "alt", "HEAD"]);
        let p2 = get_log_page(
            &h,
            None,
            2,
            p1.next_cursor_sha.as_deref(),
            true,
        )
        .unwrap();
        assert_eq!(
            p2.commits.iter().map(|c| c.sha.clone()).collect::<Vec<_>>(),
            expected_desc[2..4]
        );
        assert!(p2.has_more);
        // Seek past cursor (2) + collected 2 + peek 1 = 5.
        assert_eq!(p2.scanned_count, 5);

        // Local cache LRU behavior mirrors Python OrderedDict: re-putting an
        // existing key moves it to the newest end, and capacity is 8.
        let mut cache = WalkerCache::new();
        let make_key = |name: &str| WalkerCacheKey {
            repo_path: name.to_string(),
            repo_obj_id: 0,
            repo_generation: 0,
            head_sha: "head".to_string(),
            all_refs: false,
            filter_key: (None, None, None, None, None),
        };
        let make_entry = |name: &str| WalkerCacheEntry {
            buffered_commit: Commit {
                sha: name.to_string(),
                message: String::new(),
                author_name: String::new(),
                author_email: String::new(),
                author_date: String::new(),
                parent_shas: Vec::new(),
                refs: Vec::new(),
            },
            cursor_sha: name.to_string(),
            refs_digest: "digest".to_string(),
        };
        for idx in 0..8 {
            let name = format!("k{idx}");
            cache.put(make_key(&name), make_entry(&name));
        }
        assert_eq!(cache.entries.len(), 8);
        // Re-put k0 so it becomes most-recently-used.
        cache.put(make_key("k0"), make_entry("k0"));
        assert_eq!(cache.entries.len(), 8);
        cache.put(make_key("k8"), make_entry("k8"));
        assert_eq!(cache.entries.len(), 8);
        assert!(!cache.entries.iter().any(|(k, _)| k.repo_path == "k1"));
        assert!(cache.entries.iter().any(|(k, _)| k.repo_path == "k0"));
        assert!(cache.entries.iter().any(|(k, _)| k.repo_path == "k8"));

        // A wrong cursor/digest pops the entry and reports a miss.
        let key = make_key("check");
        cache.put(key.clone(), make_entry("check"));
        assert!(cache.take(&key, "other", "digest").is_none());
        assert!(!cache.entries.iter().any(|(k, _)| k == &key));
        cache.put(key.clone(), make_entry("check"));
        assert!(cache.take(&key, "check", "other-digest").is_none());
        cache.put(key.clone(), make_entry("check"));
        let hit = cache.take(&key, "check", "digest").expect("cache hit");
        assert_eq!(hit.cursor_sha, "check");
    }

    #[test]
    fn repo_refs_digest_matches_python_format_and_changes_with_refs() {
        let tmp = init_repo("read-log-digest");
        fs::write(tmp.path().join("file.txt"), "a\n").unwrap();
        let a = commit_with_meta(
            &tmp,
            "a",
            "Dev",
            "dev@example.com",
            "2024-01-01T00:00:00+00:00",
        );
        git_ok(tmp.path(), &["checkout", "-q", "-b", "feature"]);
        fs::write(tmp.path().join("file.txt"), "b\n").unwrap();
        let b = commit_with_meta(
            &tmp,
            "b",
            "Dev",
            "dev@example.com",
            "2024-01-02T00:00:00+00:00",
        );
        git_ok(tmp.path(), &["checkout", "-q", "main"]);
        git_ok(
            tmp.path(),
            &["update-ref", "refs/remotes/origin/topic", &b],
        );
        git_ok(
            tmp.path(),
            &[
                "symbolic-ref",
                "refs/remotes/origin/HEAD",
                "refs/remotes/origin/topic",
            ],
        );

        let r = Repository::open(tmp.path()).unwrap();
        let expected_head_only = hex_encode(&blake2b_16(a.as_bytes()));
        assert_eq!(repo_refs_digest(&r, false), expected_head_only);

        let expected_all = hex_encode(&blake2b_16(
            format!(
                "{a}local:feature:{b};local:main:{a};remote:origin/topic:{b};"
            )
            .as_bytes(),
        ));
        assert_eq!(repo_refs_digest(&r, true), expected_all);

        // Moving HEAD changes the digest (false and true).
        git_ok(tmp.path(), &["checkout", "-q", "feature"]);
        let r2 = Repository::open(tmp.path()).unwrap();
        assert_eq!(repo_refs_digest(&r2, false), hex_encode(&blake2b_16(b.as_bytes())));
        assert_ne!(repo_refs_digest(&r2, true), expected_all);
        assert_ne!(repo_refs_digest(&r2, false), expected_head_only);
    }

    #[test]
    fn create_walker_handles_unborn_and_all_refs() {
        let empty = init_repo("read-log-walker-empty");
        let r = Repository::open(empty.path()).unwrap();
        assert!(create_walker(&r, false).is_err());

        let tmp = init_repo("read-log-walker");
        fs::write(tmp.path().join("file.txt"), "a\n").unwrap();
        let a = commit_with_meta(
            &tmp,
            "a",
            "Dev",
            "dev@example.com",
            "2024-01-01T00:00:00+00:00",
        );
        git_ok(tmp.path(), &["checkout", "-q", "-b", "other"]);
        fs::write(tmp.path().join("file.txt"), "b\n").unwrap();
        let b = commit_with_meta(
            &tmp,
            "b",
            "Dev",
            "dev@example.com",
            "2024-01-02T00:00:00+00:00",
        );
        git_ok(tmp.path(), &["checkout", "-q", "main"]);

        let r = Repository::open(tmp.path()).unwrap();
        let head_only: Vec<String> = create_walker(&r, false)
            .unwrap()
            .map(|oid| oid.unwrap().to_string())
            .collect();
        assert_eq!(head_only, vec![a.clone()]);

        let all: Vec<String> = create_walker(&r, true)
            .unwrap()
            .map(|oid| oid.unwrap().to_string())
            .collect();
        assert!(all.contains(&a));
        assert!(all.contains(&b));
    }
}
