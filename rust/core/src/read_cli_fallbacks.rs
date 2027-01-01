//! Port of `src/wrench/core/read_cli_fallbacks.py` (Phase 3 Step 3.3).
//!
//! Read-only git CLI fallbacks (sparse status, partial-clone diffs,
//! treeless-clone stats). `read_ops` re-exports every public name moved
//! here, mirroring the Python module's re-export surface.
//!
//! Subprocess environment mirrors `_git_read_env`: copy of the current
//! environment with `GIT_TERMINAL_PROMPT=0`, `GIT_ASKPASS=""`, `LC_ALL=C`,
//! and `ssh_agent.configure_ssh_env` applied (SEC-1). Timeouts (30s) and
//! error handling match the Python `subprocess.run` calls.

use std::collections::HashMap;
use std::io::Read;
use std::path::Path;
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

use crate::models::{Diff, FileChange, FileStat};
use crate::read_diff_parse::parse_git_unified_diff;

const GIT_READ_TIMEOUT_SECS: u64 = 30;

pub const PORCELAIN_CONFLICT_CODES: &[&str] =
    &["DD", "AU", "UD", "UA", "DU", "AA", "UU"];

pub const PORCELAIN_STAGED_MAP: &[(&str, &str)] = &[
    ("A", "added"),
    ("M", "modified"),
    ("D", "deleted"),
    ("R", "renamed"),
    ("C", "added"),
    ("T", "modified"),
];

pub const PORCELAIN_UNSTAGED_MAP: &[(&str, &str)] = &[
    ("M", "modified"),
    ("D", "deleted"),
    ("R", "renamed"),
    ("T", "modified"),
];

pub const GIT_NAME_STATUS_MAP: &[(&str, &str)] = &[
    ("A", "added"),
    ("M", "modified"),
    ("D", "deleted"),
    ("R", "renamed"),
    ("C", "added"),
    ("T", "modified"),
];

fn map_lookup(table: &[(&str, &str)], key: &str) -> Option<String> {
    table
        .iter()
        .find(|(k, _)| *k == key)
        .map(|(_, v)| (*v).to_string())
}

/// Build non-interactive subprocess environment for read fallbacks (SEC-1).
pub fn git_read_env() -> HashMap<String, String> {
    let mut env: HashMap<String, String> = std::env::vars_os()
        .filter_map(|(key, value)| {
            Some((
                key.to_str()?.to_string(),
                value.to_string_lossy().into_owned(),
            ))
        })
        .collect();
    env.insert("GIT_TERMINAL_PROMPT".to_string(), "0".to_string());
    env.insert("GIT_ASKPASS".to_string(), String::new());
    env.insert("LC_ALL".to_string(), "C".to_string());
    crate::ssh_agent::configure_ssh_env(&mut env);
    env
}

fn decode_ascii_replace(bytes: &[u8]) -> String {
    // Python's `bytes.decode("ascii", errors="replace")` maps each non-ASCII
    // byte to '?' (not U+FFFD).
    bytes
        .iter()
        .map(|&b| if b < 0x80 { b as char } else { '?' })
        .collect()
}

fn decode_utf8_replace(bytes: &[u8]) -> String {
    String::from_utf8_lossy(bytes).into_owned()
}

fn read_all<R: Read>(mut reader: R) -> Vec<u8> {
    let mut buf = Vec::new();
    let _ = reader.read_to_end(&mut buf);
    buf
}

fn exit_code(status: std::process::ExitStatus) -> i32 {
    if let Some(code) = status.code() {
        return code;
    }
    #[cfg(unix)]
    {
        use std::os::unix::process::ExitStatusExt;
        if let Some(signal) = status.signal() {
            return -signal;
        }
    }
    -1
}

struct GitReadOutput {
    returncode: i32,
    stdout: Vec<u8>,
}

/// Run `git <args>` in `repo_path` with the read fallback environment and
/// the Python 30s timeout. `args` does NOT include the leading `"git"`.
fn run_git_read(repo_path: &Path, args: &[&str]) -> std::io::Result<GitReadOutput> {
    let env = git_read_env();
    let mut command = Command::new("git");
    command.args(args);
    command.current_dir(repo_path);
    command.stdout(Stdio::piped());
    command.stderr(Stdio::piped());
    command.env_clear();
    command.envs(env);

    let mut child = command.spawn()?;
    let stdout_pipe = child.stdout.take().expect("piped stdout");
    let stderr_pipe = child.stderr.take().expect("piped stderr");
    let stdout_handle = std::thread::spawn(move || read_all(stdout_pipe));
    let stderr_handle = std::thread::spawn(move || read_all(stderr_pipe));

    let started = Instant::now();
    let status = loop {
        match child.try_wait()? {
            Some(status) => break status,
            None => {
                if started.elapsed() >= Duration::from_secs(GIT_READ_TIMEOUT_SECS) {
                    let _ = child.kill();
                    let _ = child.wait();
                    let _ = stdout_handle.join();
                    let _ = stderr_handle.join();
                    return Err(std::io::Error::new(
                        std::io::ErrorKind::TimedOut,
                        format!("Command timed out after {GIT_READ_TIMEOUT_SECS}s"),
                    ));
                }
                std::thread::sleep(Duration::from_millis(10));
            }
        }
    };

    let stdout = stdout_handle.join().unwrap_or_default();
    let _stderr = stderr_handle.join().unwrap_or_default();
    Ok(GitReadOutput {
        returncode: exit_code(status),
        stdout,
    })
}

/// Query git status honoring sparse-checkout skip-worktree bits via
/// NUL-delimited CLI (port of `_git_status_sparse`). Returns `None` when git
/// fails so the caller can fall back to libgit2 status.
pub fn git_status_sparse(
    repo_path: &Path,
) -> Option<(bool, Vec<FileChange>, Vec<FileChange>, Vec<String>, Vec<FileChange>)> {
    let res = match run_git_read(
        repo_path,
        &[
            "--no-optional-locks",
            "status",
            "--porcelain=v1",
            "-z",
            "-unormal",
        ],
    ) {
        Ok(res) => res,
        Err(exc) => {
            log::warn!("Sparse git status fallback failed: {}", exc);
            return None;
        }
    };

    if res.returncode != 0 {
        log::debug!("Sparse git status returned {}", res.returncode);
        return None;
    }

    let mut has_conflicts = false;
    let mut staged: Vec<FileChange> = Vec::new();
    let mut unstaged: Vec<FileChange> = Vec::new();
    let mut untracked: Vec<String> = Vec::new();
    let mut partially_staged: Vec<FileChange> = Vec::new();

    let tokens: Vec<&[u8]> = res.stdout.split(|&b| b == 0).collect();
    let mut i = 0usize;
    while i < tokens.len() {
        let rec = tokens[i];
        i += 1;
        if rec.is_empty() || rec.len() < 4 {
            continue;
        }
        let xy = decode_ascii_replace(&rec[..2]);
        let filepath = decode_utf8_replace(&rec[3..]);
        let mut orig_path: Option<String> = None;
        // git status -z puts NEW path first and ORIG path second on
        // renames/copies, opposite of diff-tree -z.
        let first_is_rename = xy.starts_with('R') || xy.starts_with('C');
        let second_is_rename = xy.chars().nth(1).is_some_and(|c| c == 'R' || c == 'C');
        if first_is_rename || second_is_rename {
            if i < tokens.len() {
                orig_path = Some(decode_utf8_replace(tokens[i]));
                i += 1;
            }
        }

        if xy == "??" {
            untracked.push(filepath);
            continue;
        }
        if xy == "!!" {
            continue;
        }
        if PORCELAIN_CONFLICT_CODES.contains(&xy.as_str()) {
            has_conflicts = true;
        }

        let staged_key = xy.chars().next().map(|c| c.to_string()).unwrap_or_default();
        let unstaged_key = xy
            .chars()
            .nth(1)
            .map(|c| c.to_string())
            .unwrap_or_default();
        let staged_type = map_lookup(PORCELAIN_STAGED_MAP, &staged_key);
        let unstaged_type = map_lookup(PORCELAIN_UNSTAGED_MAP, &unstaged_key);
        let is_partial = staged_type.is_some() && unstaged_type.is_some();

        if let Some(st) = staged_type {
            let fc_staged = FileChange {
                path: filepath.clone(),
                change_type: st.clone(),
                old_path: if st == "renamed" {
                    orig_path.clone()
                } else {
                    None
                },
                is_partially_staged: is_partial,
            };
            staged.push(fc_staged.clone());
            if is_partial {
                partially_staged.push(fc_staged);
            }
        }

        if let Some(ut) = unstaged_type {
            unstaged.push(FileChange {
                path: filepath,
                change_type: ut.clone(),
                old_path: if ut == "renamed" { orig_path } else { None },
                is_partially_staged: is_partial,
            });
        }
    }

    Some((
        has_conflicts,
        staged,
        unstaged,
        untracked,
        partially_staged,
    ))
}

fn empty_diff(target_path: &str) -> Diff {
    Diff {
        path: target_path.to_string(),
        is_binary: false,
        hunks: Vec::new(),
        is_truncated: false,
        total_lines: 0,
        truncated_reason: None,
    }
}

/// Fallback diff via git CLI (shell=False) when partial-clone objects are
/// missing locally (port of `_run_git_diff_fallback`). `args` includes the
/// `"diff"`/`"diff-tree"` subcommand and does NOT include `"git"`.
pub fn run_git_diff_fallback(
    repo_path: &Path,
    args: &[&str],
    target_path: &str,
    max_lines: Option<usize>,
    max_bytes: Option<usize>,
    allow_diff_exit: bool,
) -> Diff {
    let mut full_args: Vec<&str> = Vec::with_capacity(args.len() + 1);
    full_args.push("--no-optional-locks");
    full_args.extend_from_slice(args);

    let res = match run_git_read(repo_path, &full_args) {
        Ok(res) => res,
        Err(exc) => {
            log::debug!("git diff fallback failed for '{}': {}", target_path, exc);
            return empty_diff(target_path);
        }
    };

    // `git diff --no-index` exits 1 whenever files differ — don't treat 1
    // as fatal when allow_diff_exit is set.
    let ok = if allow_diff_exit {
        res.returncode == 0 || res.returncode == 1
    } else {
        res.returncode == 0
    };
    if !ok || res.stdout.is_empty() {
        return empty_diff(target_path);
    }

    let stdout = decode_utf8_replace(&res.stdout);
    parse_git_unified_diff(&stdout, target_path, max_lines, max_bytes)
}

fn short_sha_prefix(sha: &str) -> String {
    sha.chars().take(8).collect()
}

/// Fallback commit file list via `git diff-tree --name-status` for treeless
/// clones (port of `_git_commit_file_stats_fallback`).
pub fn git_commit_file_stats_fallback(repo_path: &Path, sha: &str) -> Vec<FileStat> {
    let res = match run_git_read(
        repo_path,
        &[
            "diff-tree",
            "-z",
            "--no-commit-id",
            "--name-status",
            "-r",
            "--root",
            sha,
        ],
    ) {
        Ok(res) => res,
        Err(exc) => {
            log::debug!(
                "git diff-tree stats fallback failed for {}: {}",
                short_sha_prefix(sha),
                exc
            );
            return Vec::new();
        }
    };

    if res.returncode != 0 || res.stdout.is_empty() {
        return Vec::new();
    }

    let tokens: Vec<&[u8]> = res.stdout.split(|&b| b == 0).collect();
    let mut stats: Vec<FileStat> = Vec::new();
    let mut i = 0usize;
    while i < tokens.len() {
        let code_raw = tokens[i];
        i += 1;
        if code_raw.is_empty() {
            continue;
        }
        let code = decode_ascii_replace(code_raw);
        let letter = code.chars().next().map(|c| c.to_string()).unwrap_or_default();
        let change_type =
            map_lookup(GIT_NAME_STATUS_MAP, &letter).unwrap_or_else(|| "modified".to_string());
        // diff-tree -z puts OLD path first, NEW path second.
        let file_path = if letter == "R" || letter == "C" {
            if i + 1 >= tokens.len() {
                break;
            }
            let new_p = decode_utf8_replace(tokens[i + 1]);
            i += 2;
            new_p
        } else {
            if i >= tokens.len() {
                break;
            }
            let p = decode_utf8_replace(tokens[i]);
            i += 1;
            p
        };
        stats.push(FileStat {
            path: file_path,
            change_type,
            additions: 0,
            deletions: 0,
        });
    }
    stats
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::test_support::{git_ok, isolate_git_and_xdg_env, TempDir};
    use std::fs;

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

    #[test]
    fn git_read_env_sets_non_interactive_vars_and_ssh_env() {
        let env = git_read_env();
        assert_eq!(env.get("GIT_TERMINAL_PROMPT").map(String::as_str), Some("0"));
        assert_eq!(env.get("GIT_ASKPASS").map(String::as_str), Some(""));
        assert_eq!(env.get("LC_ALL").map(String::as_str), Some("C"));
        // configure_ssh_env is applied: presence matches the current agent socket.
        match crate::ssh_agent::get_ssh_auth_socket() {
            Some(sock) if !sock.is_empty() => {
                assert_eq!(env.get("SSH_AUTH_SOCK").map(String::as_str), Some(sock.as_str()))
            }
            _ => assert!(!env.contains_key("SSH_AUTH_SOCK")),
        }
    }

    #[test]
    fn git_status_sparse_parses_untracked_staged_unstaged_and_partial() {
        let tmp = init_repo("cli-status-basic");
        fs::write(tmp.path().join("tracked.txt"), "one\n").unwrap();
        commit_all(&tmp, "init");

        fs::write(tmp.path().join("untracked.txt"), "new\n").unwrap();
        fs::write(tmp.path().join("tracked.txt"), "two\n").unwrap();
        fs::write(tmp.path().join("staged_added.txt"), "staged\n").unwrap();
        git_ok(tmp.path(), &["add", "staged_added.txt"]);
        // Partially staged: stage one version, then modify the worktree again.
        fs::write(tmp.path().join("partial.txt"), "v1\n").unwrap();
        git_ok(tmp.path(), &["add", "partial.txt"]);
        fs::write(tmp.path().join("partial.txt"), "v2\n").unwrap();

        let (has_conflicts, staged, unstaged, untracked, partially) =
            git_status_sparse(tmp.path()).expect("sparse status result");
        assert!(!has_conflicts);
        assert!(untracked.contains(&"untracked.txt".to_string()));
        assert!(staged
            .iter()
            .any(|f| f.path == "staged_added.txt" && f.change_type == "added"));
        assert!(staged
            .iter()
            .any(|f| f.path == "partial.txt" && f.change_type == "added" && f.is_partially_staged));
        assert!(unstaged
            .iter()
            .any(|f| f.path == "tracked.txt" && f.change_type == "modified"));
        assert!(unstaged
            .iter()
            .any(|f| f.path == "partial.txt" && f.change_type == "modified" && f.is_partially_staged));
        assert_eq!(partially.len(), 1);
        assert_eq!(partially[0].path, "partial.txt");
    }

    #[test]
    fn git_status_sparse_parses_renames_with_old_path() {
        let tmp = init_repo("cli-status-rename");
        fs::write(tmp.path().join("old_name.txt"), "hello\n").unwrap();
        commit_all(&tmp, "init");
        git_ok(tmp.path(), &["mv", "old_name.txt", "new_name.txt"]);

        let (_conflicts, staged, _unstaged, _untracked, _partially) =
            git_status_sparse(tmp.path()).expect("sparse status result");
        let renamed = staged
            .iter()
            .find(|f| f.path == "new_name.txt")
            .expect("renamed staged entry");
        assert_eq!(renamed.change_type, "renamed");
        assert_eq!(renamed.old_path.as_deref(), Some("old_name.txt"));
    }

    #[test]
    fn git_status_sparse_detects_conflicts() {
        let tmp = init_repo("cli-status-conflict");
        fs::write(tmp.path().join("conflict.txt"), "base\n").unwrap();
        commit_all(&tmp, "base");
        git_ok(tmp.path(), &["checkout", "-q", "-b", "other"]);
        fs::write(tmp.path().join("conflict.txt"), "other\n").unwrap();
        commit_all(&tmp, "other change");
        git_ok(tmp.path(), &["checkout", "-q", "main"]);
        fs::write(tmp.path().join("conflict.txt"), "main\n").unwrap();
        commit_all(&tmp, "main change");
        let merge = crate::test_support::git(tmp.path(), &["merge", "other"]);
        assert!(!merge.status.success(), "merge should conflict");

        let (has_conflicts, _staged, _unstaged, _untracked, _partially) =
            git_status_sparse(tmp.path()).expect("sparse status result");
        assert!(has_conflicts);
    }

    #[test]
    fn git_status_sparse_returns_none_for_non_repo() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("cli-status-nonrepo");
        assert!(git_status_sparse(tmp.path()).is_none());
    }

    #[test]
    fn run_git_diff_fallback_parses_diff_and_handles_no_index_exit_one() {
        let tmp = init_repo("cli-diff");
        fs::write(tmp.path().join("hello.txt"), "Hello, world!\n").unwrap();
        commit_all(&tmp, "init");
        fs::write(tmp.path().join("hello.txt"), "Hello, world!\nLine 2\n").unwrap();

        let diff = run_git_diff_fallback(
            tmp.path(),
            &["diff", "--no-color", "--", "hello.txt"],
            "hello.txt",
            None,
            None,
            false,
        );
        assert_eq!(diff.hunks.len(), 1);
        assert!(diff
            .hunks[0]
            .lines
            .iter()
            .any(|l| l.origin == "+" && l.content == "Line 2"));

        // Untracked file via --no-index exits 1 when files differ.
        fs::write(tmp.path().join("untracked.txt"), "untracked line 1\n").unwrap();
        let untracked_diff = run_git_diff_fallback(
            tmp.path(),
            &[
                "diff",
                "--no-color",
                "--no-index",
                "--",
                "/dev/null",
                "untracked.txt",
            ],
            "untracked.txt",
            None,
            None,
            true,
        );
        assert_eq!(untracked_diff.hunks.len(), 1);
        assert!(untracked_diff.hunks[0]
            .lines
            .iter()
            .any(|l| l.origin == "+" && l.content == "untracked line 1"));

        // Nonexistent path yields empty diff.
        let empty = run_git_diff_fallback(
            tmp.path(),
            &["diff", "--no-color", "--", "missing.txt"],
            "missing.txt",
            None,
            None,
            false,
        );
        assert!(empty.hunks.is_empty());
    }

    #[test]
    fn git_commit_file_stats_fallback_lists_changed_files() {
        let tmp = init_repo("cli-stats");
        fs::write(tmp.path().join("a.txt"), "a\n").unwrap();
        commit_all(&tmp, "first");
        let first_sha = String::from_utf8(
            crate::test_support::git(tmp.path(), &["rev-parse", "HEAD"]).stdout,
        )
        .unwrap()
        .trim()
        .to_string();

        let stats = git_commit_file_stats_fallback(tmp.path(), &first_sha);
        assert_eq!(stats.len(), 1);
        assert_eq!(stats[0].path, "a.txt");
        assert_eq!(stats[0].change_type, "added");
        assert_eq!(stats[0].additions, 0);
        assert_eq!(stats[0].deletions, 0);

        // Rename commit: `git diff-tree --name-status` with the exact args
        // `git_commit_file_stats_fallback` (and the Python original it's
        // ported from) actually uses does NOT pass `-M`/`--find-renames`, so
        // rename detection is off by default - confirmed empirically (git
        // 2.98.0) to report a plain delete+add pair, not a single "R" status
        // line. The R/C-letter branch in the implementation exists for
        // `-z`-formatted output from some *other* caller that does enable
        // rename detection - not this one.
        git_ok(tmp.path(), &["mv", "a.txt", "b.txt"]);
        git_ok(tmp.path(), &["commit", "-q", "-m", "rename"]);
        let rename_sha = String::from_utf8(
            crate::test_support::git(tmp.path(), &["rev-parse", "HEAD"]).stdout,
        )
        .unwrap()
        .trim()
        .to_string();
        let rename_stats = git_commit_file_stats_fallback(tmp.path(), &rename_sha);
        assert_eq!(rename_stats.len(), 2);
        assert_eq!(rename_stats[0].path, "a.txt");
        assert_eq!(rename_stats[0].change_type, "deleted");
        assert_eq!(rename_stats[1].path, "b.txt");
        assert_eq!(rename_stats[1].change_type, "added");

        assert!(git_commit_file_stats_fallback(tmp.path(), "deadbeef").is_empty());
    }
}
