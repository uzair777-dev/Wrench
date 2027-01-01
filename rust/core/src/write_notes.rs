//! Port of `src/wrench/core/write_notes.py` (Phase 3 Step 3.4, part 3).
//!
//! Commit-notes comment threads (read/append/update/delete/react) for write
//! operations. Comments are stored as JSON lines in the local
//! `refs/notes/comments` git notes ref; plain-text note lines remain readable
//! as local comments, matching the Python module exactly.
//!
//! `write_notes.py` imports `write_ops` lazily so tests can patch
//! `wrench.core.write_ops.run_git`; this port reuses [`crate::write_ops`]'s
//! `run_git` / `run_git_default` / `run_git_check_false` and
//! `validate_oid_hex` directly.

use std::collections::BTreeSet;
use std::path::Path;
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{SystemTime, UNIX_EPOCH};

use serde_json::{Map, Value};

use crate::blake2::{blake2b_16, hex_encode};
use crate::errors::CoreError;
use crate::exceptions::WrenchGitError;
use crate::models::{
    canonical_reaction_emoji, ConversationThread, ForgeComment, ReactionSummary, TargetNumber,
};
use crate::read_log::unix_isoformat_utc;
use crate::write_ops::{
    now_iso_utc, run_git, run_git_check_false, run_git_default, validate_oid_hex,
    RUN_GIT_TIMEOUT_SECS,
};

/// Git notes ref used for local offline commit comments.
pub const NOTES_COMMENTS_REF: &str = "refs/notes/comments";

static NOTE_ID_COUNTER: AtomicU64 = AtomicU64::new(0);

fn git_error(err: git2::Error) -> CoreError {
    CoreError::WrenchGit(WrenchGitError::new(err.message().to_string()))
}

/// `uuid.uuid4().hex[:10]`: ten lowercase hex characters.
///
/// The crate has no `uuid`/`rand` dependency, so derive the id from
/// process-local entropy (pid + high-resolution time + counter) through the
/// existing `blake2` helper instead of adding a new crate.
fn new_note_id() -> String {
    let counter = NOTE_ID_COUNTER.fetch_add(1, Ordering::SeqCst);
    let nanos = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_nanos())
        .unwrap_or(0);
    let seed = format!("{}:{nanos}:{counter}", std::process::id());
    let digest = blake2b_16(seed.as_bytes());
    hex_encode(&digest).chars().take(10).collect()
}

/// Python's `json.dumps(value, ensure_ascii=False)` default formatting:
/// `", "` between items and `": "` after object keys, UTF-8 left unescaped.
fn python_json_dumps(value: &Value) -> String {
    match value {
        Value::Null => "null".to_string(),
        Value::Bool(value) => value.to_string(),
        Value::Number(value) => value.to_string(),
        Value::String(value) => {
            serde_json::to_string(value).unwrap_or_else(|_| "\"\"".to_string())
        }
        Value::Array(items) => {
            let rendered: Vec<String> = items.iter().map(python_json_dumps).collect();
            format!("[{}]", rendered.join(", "))
        }
        Value::Object(map) => {
            let rendered: Vec<String> = map
                .iter()
                .map(|(key, value)| {
                    let key = serde_json::to_string(key).unwrap_or_else(|_| "\"\"".to_string());
                    format!("{key}: {}", python_json_dumps(value))
                })
                .collect();
            format!("{{{}}}", rendered.join(", "))
        }
    }
}

/// Python `str(value)` for the JSON scalar values that appear in note records.
fn py_str(value: &Value) -> String {
    match value {
        Value::Null => "None".to_string(),
        Value::Bool(value) => {
            if *value {
                "True".to_string()
            } else {
                "False".to_string()
            }
        }
        Value::Number(number) => {
            if let Some(int) = number.as_i64() {
                int.to_string()
            } else if let Some(uint) = number.as_u64() {
                uint.to_string()
            } else {
                let float = number.as_f64().unwrap_or(0.0);
                if float.fract() == 0.0 {
                    format!("{float:.1}")
                } else {
                    float.to_string()
                }
            }
        }
        Value::String(value) => value.clone(),
        Value::Array(_) | Value::Object(_) => {
            serde_json::to_string(value).unwrap_or_default()
        }
    }
}

fn get_str_default(rec: &Map<String, Value>, key: &str, default: &str) -> String {
    match rec.get(key) {
        Some(value) => py_str(value),
        None => default.to_string(),
    }
}

fn get_opt_string(rec: &Map<String, Value>, key: &str) -> Option<String> {
    match rec.get(key) {
        None | Some(Value::Null) => None,
        Some(Value::String(value)) => Some(value.clone()),
        Some(value) => Some(py_str(value)),
    }
}

fn record_id(rec: &Map<String, Value>) -> String {
    match rec.get("id") {
        Some(value) => py_str(value),
        None => "None".to_string(),
    }
}

fn get_diff_line(rec: &Map<String, Value>) -> Result<Option<i64>, CoreError> {
    match rec.get("diff_line") {
        None | Some(Value::Null) => Ok(None),
        Some(Value::Number(number)) => {
            if let Some(int) = number.as_i64() {
                Ok(Some(int))
            } else if let Some(uint) = number.as_u64() {
                Ok(Some(uint as i64))
            } else {
                Ok(Some(number.as_f64().unwrap_or(0.0).trunc() as i64))
            }
        }
        Some(Value::Bool(value)) => Ok(Some(if *value { 1 } else { 0 })),
        Some(Value::String(value)) => match value.trim().parse::<i64>() {
            Ok(parsed) => Ok(Some(parsed)),
            Err(_) => Err(CoreError::ValueError(format!(
                "invalid literal for int() with base 10: '{value}'"
            ))),
        },
        Some(other) => Err(CoreError::ValueError(format!(
            "int() argument must be a string or a number, not '{}'",
            py_str(other)
        ))),
    }
}

/// Parse raw `refs/notes/comments` content into record dicts, mirroring
/// `_parse_note_records` in `write_notes.py`.
pub fn parse_note_records(raw_notes: &str, commit_sha: &str) -> Vec<Map<String, Value>> {
    let mut records: Vec<Map<String, Value>> = Vec::new();
    if raw_notes.trim().is_empty() {
        return records;
    }
    let short_sha: String = commit_sha.chars().take(8).collect();
    for (idx, line) in raw_notes.lines().enumerate() {
        let stripped = line.trim();
        if stripped.is_empty() {
            continue;
        }
        match serde_json::from_str::<Value>(stripped) {
            Ok(Value::Object(map)) => {
                records.push(map);
                continue;
            }
            Ok(_) => {}
            Err(_) => {
                log::debug!("Treating plain-text git note line {idx} as local comment");
            }
        }
        let mut rec = Map::new();
        rec.insert("id".to_string(), Value::String(format!("note-{short_sha}-{idx}")));
        rec.insert("author".to_string(), Value::String("local".to_string()));
        rec.insert("body".to_string(), Value::String(stripped.to_string()));
        rec.insert("created_at".to_string(), Value::String(String::new()));
        rec.insert("updated_at".to_string(), Value::String(String::new()));
        rec.insert("reactions".to_string(), Value::Object(Map::new()));
        records.push(rec);
    }
    records
}

/// Serialize records back into the `refs/notes/comments` git note, mirroring
/// `_write_note_records` in `write_notes.py`.
pub fn write_note_records(
    repo_path: &Path,
    commit_sha: &str,
    records: &[Map<String, Value>],
) -> Result<(), CoreError> {
    if records.is_empty() {
        run_git_check_false(
            repo_path,
            &[
                "notes",
                "--ref",
                NOTES_COMMENTS_REF,
                "remove",
                commit_sha,
            ],
        )?;
        return Ok(());
    }
    let lines: Vec<String> = records
        .iter()
        .map(|rec| python_json_dumps(&Value::Object(rec.clone())))
        .collect();
    let payload = format!("{}\n", lines.join("\n"));
    run_git(
        repo_path,
        &[
            "notes",
            "--ref",
            NOTES_COMMENTS_REF,
            "add",
            "-f",
            "-F",
            "-",
            commit_sha,
        ],
        RUN_GIT_TIMEOUT_SECS,
        true,
        Some(payload.as_str()),
    )?;
    Ok(())
}

/// Convert a stored note record dict into a [`ForgeComment`], mirroring
/// `_note_dict_to_comment` in `write_notes.py`.
pub fn note_dict_to_comment(
    rec: &Map<String, Value>,
    commit_sha: &str,
) -> Result<ForgeComment, CoreError> {
    let mut reactions: Vec<ReactionSummary> = Vec::new();
    if let Some(Value::Object(raw_reactions)) = rec.get("reactions") {
        for (code, users_value) in raw_reactions {
            let users: Vec<String> = match users_value {
                Value::Array(items) if !items.is_empty() => items.iter().map(py_str).collect(),
                Value::String(value) if !value.is_empty() => {
                    value.chars().map(|ch| ch.to_string()).collect()
                }
                Value::Object(map) if !map.is_empty() => map.keys().cloned().collect(),
                _ => continue,
            };
            if users.is_empty() {
                continue;
            }
            let count = users.len() as i64;
            let viewer_has_reacted = users.iter().any(|user| user == "you");
            reactions.push(ReactionSummary {
                reaction_code: code.clone(),
                emoji: canonical_reaction_emoji(code).unwrap_or("👍").to_string(),
                count,
                users,
                viewer_has_reacted,
                viewer_reaction_id: Some(code.clone()),
            });
        }
    }

    Ok(ForgeComment {
        id: get_str_default(rec, "id", ""),
        target_type: "commit".to_string(),
        target_number: TargetNumber::Str(commit_sha.to_string()),
        author: get_str_default(rec, "author", "local"),
        author_avatar_url: String::new(),
        author_role: "LOCAL".to_string(),
        body: get_str_default(rec, "body", ""),
        created_at: get_str_default(rec, "created_at", ""),
        updated_at: get_str_default(rec, "updated_at", ""),
        in_reply_to_id: get_opt_string(rec, "in_reply_to_id"),
        thread_id: None,
        is_resolved: false,
        is_outdated: false,
        file_path: get_opt_string(rec, "file_path"),
        diff_line: get_diff_line(rec)?,
        diff_side: "RIGHT".to_string(),
        diff_hunk: String::new(),
        review_state: None,
        reactions,
        viewer_can_edit: true,
        html_url: String::new(),
        commit_sha: Some(commit_sha.to_string()),
    })
}

/// Read local offline commit comments stored in `refs/notes/comments`
/// (VP-22, Q18=a).
pub fn read_commit_notes_thread(
    repo_path: &Path,
    commit_sha: &str,
    repo_slug: &str,
) -> Result<ConversationThread, CoreError> {
    let sha = validate_oid_hex(commit_sha, "commit_sha")?;
    let p = repo_path;

    let r = git2::Repository::open(p).map_err(git_error)?;
    let commit_obj = r.revparse_single(&sha).map_err(git_error)?;
    let full_sha = commit_obj.id().to_string();
    let (author_name, commit_time, message) = match commit_obj.as_commit() {
        Some(commit) => (
            commit
                .author()
                .name()
                .map(str::to_string)
                .unwrap_or_else(|_| "unknown".to_string()),
            commit.time().seconds() as i64,
            commit.message().unwrap_or("").trim().to_string(),
        ),
        None => ("unknown".to_string(), 0, String::new()),
    };
    let created_iso = if commit_time != 0 {
        unix_isoformat_utc(commit_time)
    } else {
        String::new()
    };
    let short_sha: String = full_sha.chars().take(12).collect();
    let op_comment = ForgeComment {
        id: format!("commit-op-{short_sha}"),
        target_type: "commit".to_string(),
        target_number: TargetNumber::Str(full_sha.clone()),
        author: author_name,
        author_avatar_url: String::new(),
        author_role: "AUTHOR".to_string(),
        body: message,
        created_at: created_iso.clone(),
        updated_at: created_iso,
        in_reply_to_id: None,
        thread_id: None,
        is_resolved: false,
        is_outdated: false,
        file_path: None,
        diff_line: None,
        diff_side: "RIGHT".to_string(),
        diff_hunk: String::new(),
        review_state: None,
        reactions: Vec::new(),
        viewer_can_edit: false,
        html_url: String::new(),
        commit_sha: Some(full_sha.clone()),
    };

    let show_res = run_git_check_false(
        p,
        &[
            "notes",
            "--ref",
            NOTES_COMMENTS_REF,
            "show",
            full_sha.as_str(),
        ],
    )?;
    let raw_notes = if show_res.returncode == 0 {
        show_res.stdout.as_str()
    } else {
        ""
    };
    let records = parse_note_records(raw_notes, &full_sha);
    let mut comments: Vec<ForgeComment> = Vec::with_capacity(records.len());
    for rec in &records {
        comments.push(note_dict_to_comment(rec, &full_sha)?);
    }
    let mut participants: BTreeSet<String> = BTreeSet::new();
    participants.insert(op_comment.author.clone());
    for comment in &comments {
        if !comment.author.is_empty() {
            participants.insert(comment.author.clone());
        }
    }
    let participants: Vec<String> = participants.into_iter().collect();

    let slug = if repo_slug.is_empty() {
        p.file_name()
            .and_then(|name| name.to_str())
            .unwrap_or("")
            .to_string()
    } else {
        repo_slug.to_string()
    };

    Ok(ConversationThread {
        repo_slug: slug,
        target_type: "commit".to_string(),
        target_number: TargetNumber::Str(full_sha),
        op_comment,
        comments,
        timeline_events: Vec::new(),
        participants,
        fetched_at: now_iso_utc(),
    })
}

fn opt_str_value(value: Option<&str>) -> Value {
    match value {
        Some(text) => Value::String(text.to_string()),
        None => Value::Null,
    }
}

fn resolve_full_sha(repo_path: &Path, sha: &str) -> Result<String, CoreError> {
    Ok(run_git_default(repo_path, &["rev-parse", "--verify", sha])?
        .stdout
        .trim()
        .to_string())
}

fn show_note_records(
    repo_path: &Path,
    full_sha: &str,
) -> Result<Vec<Map<String, Value>>, CoreError> {
    let show_res = run_git_check_false(
        repo_path,
        &[
            "notes",
            "--ref",
            NOTES_COMMENTS_REF,
            "show",
            full_sha,
        ],
    )?;
    let raw_notes = if show_res.returncode == 0 {
        show_res.stdout.as_str()
    } else {
        ""
    };
    Ok(parse_note_records(raw_notes, full_sha))
}

/// Append a JSON-line comment to `refs/notes/comments` for offline commit
/// discussions.
pub fn append_commit_note_comment(
    repo_path: &Path,
    commit_sha: &str,
    author: &str,
    body: &str,
    in_reply_to_id: Option<&str>,
    file_path: Option<&str>,
    diff_line: Option<i64>,
) -> Result<ForgeComment, CoreError> {
    let sha = validate_oid_hex(commit_sha, "commit_sha")?;
    let p = repo_path;
    let full_sha = resolve_full_sha(p, &sha)?;
    let mut records = show_note_records(p, &full_sha)?;
    let now = now_iso_utc();
    let mut rec = Map::new();
    rec.insert(
        "id".to_string(),
        Value::String(format!("note-{}", new_note_id())),
    );
    rec.insert(
        "author".to_string(),
        Value::String(if author.is_empty() {
            "local".to_string()
        } else {
            author.to_string()
        }),
    );
    rec.insert("body".to_string(), Value::String(body.to_string()));
    rec.insert("created_at".to_string(), Value::String(now.clone()));
    rec.insert("updated_at".to_string(), Value::String(now));
    rec.insert("in_reply_to_id".to_string(), opt_str_value(in_reply_to_id));
    rec.insert("file_path".to_string(), opt_str_value(file_path));
    rec.insert(
        "diff_line".to_string(),
        match diff_line {
            Some(line) => Value::Number(line.into()),
            None => Value::Null,
        },
    );
    rec.insert("reactions".to_string(), Value::Object(Map::new()));
    records.push(rec);
    write_note_records(p, &full_sha, &records)?;
    let stored = records.last().expect("pushed record");
    note_dict_to_comment(stored, &full_sha)
}

/// Edit an existing local commit note comment by id.
pub fn update_commit_note_comment(
    repo_path: &Path,
    commit_sha: &str,
    comment_id: &str,
    new_body: &str,
) -> Result<ForgeComment, CoreError> {
    let sha = validate_oid_hex(commit_sha, "commit_sha")?;
    let p = repo_path;
    let full_sha = resolve_full_sha(p, &sha)?;
    let mut records = show_note_records(p, &full_sha)?;
    let now = now_iso_utc();
    let mut found: Option<usize> = None;
    for (idx, rec) in records.iter_mut().enumerate() {
        if record_id(rec).as_str() == comment_id {
            rec.insert("body".to_string(), Value::String(new_body.to_string()));
            rec.insert("updated_at".to_string(), Value::String(now.clone()));
            found = Some(idx);
            break;
        }
    }
    let Some(idx) = found else {
        return Err(
            WrenchGitError::new(format!("Local commit note comment not found: {comment_id}"))
                .into(),
        );
    };
    write_note_records(p, &full_sha, &records)?;
    note_dict_to_comment(&records[idx], &full_sha)
}

/// Delete a local commit note comment by id. Returns `false` if not found.
pub fn delete_commit_note_comment(
    repo_path: &Path,
    commit_sha: &str,
    comment_id: &str,
) -> Result<bool, CoreError> {
    let sha = validate_oid_hex(commit_sha, "commit_sha")?;
    let p = repo_path;
    let full_sha = resolve_full_sha(p, &sha)?;
    let records = show_note_records(p, &full_sha)?;
    let total = records.len();
    let filtered: Vec<Map<String, Value>> = records
        .into_iter()
        .filter(|rec| record_id(rec).as_str() != comment_id)
        .collect();
    if filtered.len() == total {
        return Ok(false);
    }
    write_note_records(p, &full_sha, &filtered)?;
    Ok(true)
}

/// Toggle a reaction on a local commit note comment.
pub fn toggle_commit_note_reaction(
    repo_path: &Path,
    commit_sha: &str,
    comment_id: &str,
    reaction_code: &str,
    user: &str,
) -> Result<Vec<ReactionSummary>, CoreError> {
    let sha = validate_oid_hex(commit_sha, "commit_sha")?;
    let p = repo_path;
    let full_sha = resolve_full_sha(p, &sha)?;
    let mut records = show_note_records(p, &full_sha)?;
    let mut found: Option<usize> = None;
    for (idx, rec) in records.iter_mut().enumerate() {
        if record_id(rec).as_str() != comment_id {
            continue;
        }
        if !rec.contains_key("reactions") {
            rec.insert("reactions".to_string(), Value::Object(Map::new()));
        }
        let reactions = match rec.get_mut("reactions") {
            Some(Value::Object(map)) => map,
            _ => {
                return Err(CoreError::ValueError(format!(
                    "Local commit note reactions must be a JSON object: {comment_id}"
                )))
            }
        };
        let mut users: Vec<Value> = match reactions.get(reaction_code) {
            Some(Value::Array(items)) => items.clone(),
            Some(Value::String(value)) if !value.is_empty() => value
                .chars()
                .map(|ch| Value::String(ch.to_string()))
                .collect(),
            Some(Value::Object(map)) if !map.is_empty() => map
                .keys()
                .map(|key| Value::String(key.clone()))
                .collect(),
            _ => Vec::new(),
        };
        let user_value = Value::String(user.to_string());
        if let Some(pos) = users.iter().position(|candidate| *candidate == user_value) {
            users.remove(pos);
        } else {
            users.push(user_value);
        }
        if users.is_empty() {
            reactions.remove(reaction_code);
        } else {
            reactions.insert(reaction_code.to_string(), Value::Array(users));
        }
        found = Some(idx);
        break;
    }
    let Some(idx) = found else {
        return Err(
            WrenchGitError::new(format!("Local commit note comment not found: {comment_id}"))
                .into(),
        );
    };
    write_note_records(p, &full_sha, &records)?;
    Ok(note_dict_to_comment(&records[idx], &full_sha)?.reactions)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::test_support::{git, git_ok, isolate_git_and_xdg_env, TempDir};
    use std::fs;
    use std::path::{Path, PathBuf};

    fn init_repo(tmp: &TempDir) -> PathBuf {
        let repo = tmp.path().join("repo");
        fs::create_dir_all(&repo).unwrap();
        git_ok(&repo, &["init", "-q", "-b", "main"]);
        git_ok(&repo, &["config", "user.name", "Local Dev"]);
        git_ok(&repo, &["config", "user.email", "local@example.com"]);
        git_ok(&repo, &["config", "commit.gpgsign", "false"]);
        repo
    }

    fn git_stdout(repo: &Path, args: &[&str]) -> String {
        let out = git(repo, args);
        assert!(
            out.status.success(),
            "git {:?} failed: {}",
            args,
            String::from_utf8_lossy(&out.stderr)
        );
        String::from_utf8_lossy(&out.stdout).trim().to_string()
    }

    fn commit_file(repo: &Path, rel: &str, content: &str, msg: &str) -> String {
        fs::write(repo.join(rel), content).unwrap();
        git_ok(repo, &["add", "--", rel]);
        git_ok(repo, &["commit", "-q", "-m", msg]);
        git_stdout(repo, &["rev-parse", "HEAD"])
    }

    fn add_raw_note(repo: &Path, sha: &str, content: &str) {
        let note_file = repo.join("note-input.txt");
        fs::write(&note_file, content).unwrap();
        git_ok(
            repo,
            &[
                "notes",
                "--ref",
                NOTES_COMMENTS_REF,
                "add",
                "-f",
                "-F",
                note_file.to_str().unwrap(),
                sha,
            ],
        );
    }

    #[test]
    fn offline_git_notes_commit_comments_round_trip() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("notes-round-trip");
        let repo = init_repo(&tmp);
        let sha = commit_file(&repo, "main.py", "print('hi')\n", "Local commit");

        let c1 = append_commit_note_comment(
            &repo,
            &sha,
            "Local Dev",
            "Offline review note",
            None,
            Some("main.py"),
            Some(1),
        )
        .unwrap();
        assert!(c1.id.starts_with("note-"));
        assert_eq!(c1.id.len(), 15);
        assert!(c1.id[5..].chars().all(|ch| ch.is_ascii_hexdigit()));
        assert_eq!(c1.target_type, "commit");
        assert_eq!(c1.target_number, TargetNumber::Str(sha.clone()));
        assert_eq!(c1.author, "Local Dev");
        assert_eq!(c1.author_role, "LOCAL");
        assert_eq!(c1.body, "Offline review note");
        assert!(!c1.created_at.is_empty());
        assert_eq!(c1.created_at, c1.updated_at);
        assert_eq!(c1.file_path.as_deref(), Some("main.py"));
        assert_eq!(c1.diff_line, Some(1));
        assert_eq!(c1.in_reply_to_id, None);
        assert!(c1.viewer_can_edit);
        assert_eq!(c1.commit_sha.as_deref(), Some(sha.as_str()));
        assert!(c1.reactions.is_empty());

        let thread = read_commit_notes_thread(&repo, &sha, "").unwrap();
        assert_eq!(thread.repo_slug, "repo");
        assert_eq!(thread.target_type, "commit");
        assert_eq!(thread.target_number, TargetNumber::Str(sha.clone()));
        assert_eq!(thread.comments.len(), 1);
        assert_eq!(thread.comments[0].body, "Offline review note");
        assert_eq!(thread.comments[0].file_path.as_deref(), Some("main.py"));
        assert_eq!(thread.comments[0].diff_line, Some(1));
        assert_eq!(
            thread.op_comment.id,
            format!("commit-op-{}", &sha[..12])
        );
        assert_eq!(thread.op_comment.author, "Local Dev");
        assert_eq!(thread.op_comment.author_role, "AUTHOR");
        assert_eq!(thread.op_comment.body, "Local commit");
        assert_eq!(thread.op_comment.commit_sha.as_deref(), Some(sha.as_str()));
        assert!(!thread.op_comment.viewer_can_edit);
        assert!(!thread.op_comment.created_at.is_empty());
        assert_eq!(thread.participants, vec!["Local Dev".to_string()]);
        assert!(thread.timeline_events.is_empty());
        assert!(!thread.fetched_at.is_empty());

        let edited = update_commit_note_comment(&repo, &sha, &c1.id, "Updated offline note").unwrap();
        assert_eq!(edited.body, "Updated offline note");
        assert_eq!(edited.id, c1.id);
        assert_eq!(
            read_commit_notes_thread(&repo, &sha, "")
                .unwrap()
                .comments[0]
                .body,
            "Updated offline note"
        );

        let rx = toggle_commit_note_reaction(&repo, &sha, &c1.id, "rocket", "you").unwrap();
        assert_eq!(rx.len(), 1);
        assert_eq!(rx[0].reaction_code, "rocket");
        assert_eq!(rx[0].emoji, "🚀");
        assert_eq!(rx[0].count, 1);
        assert_eq!(rx[0].users, vec!["you".to_string()]);
        assert!(rx[0].viewer_has_reacted);
        assert_eq!(rx[0].viewer_reaction_id.as_deref(), Some("rocket"));
        let thread_rx = read_commit_notes_thread(&repo, &sha, "").unwrap();
        assert_eq!(thread_rx.comments[0].reactions.len(), 1);

        // Toggling the same user again removes the reaction.
        let rx_removed = toggle_commit_note_reaction(&repo, &sha, &c1.id, "rocket", "you").unwrap();
        assert!(rx_removed.is_empty());

        assert!(delete_commit_note_comment(&repo, &sha, &c1.id).unwrap());
        let thread_after = read_commit_notes_thread(&repo, &sha, "").unwrap();
        assert!(thread_after.comments.is_empty());
        assert!(!delete_commit_note_comment(&repo, &sha, &c1.id).unwrap());
        // Last record removed -> notes ref no longer has an entry for the commit.
        assert!(!git(
            &repo,
            &["notes", "--ref", NOTES_COMMENTS_REF, "show", &sha]
        )
        .status
        .success());
    }

    #[test]
    fn toggle_reaction_tracks_multiple_users_and_unknown_emoji() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("notes-reactions");
        let repo = init_repo(&tmp);
        let sha = commit_file(&repo, "a.txt", "1\n", "Commit");

        let comment = append_commit_note_comment(&repo, &sha, "Dev", "Body", None, None, None)
            .unwrap();

        let one = toggle_commit_note_reaction(&repo, &sha, &comment.id, "heart", "alice").unwrap();
        assert_eq!(one.len(), 1);
        assert_eq!(one[0].reaction_code, "heart");
        assert_eq!(one[0].emoji, "❤️");
        assert_eq!(one[0].users, vec!["alice".to_string()]);
        assert!(!one[0].viewer_has_reacted);

        let two = toggle_commit_note_reaction(&repo, &sha, &comment.id, "heart", "you").unwrap();
        assert_eq!(two.len(), 1);
        assert_eq!(two[0].count, 2);
        assert_eq!(two[0].users, vec!["alice".to_string(), "you".to_string()]);
        assert!(two[0].viewer_has_reacted);

        let custom = toggle_commit_note_reaction(&repo, &sha, &comment.id, "sparkle", "bob")
            .unwrap();
        assert_eq!(custom.len(), 2);
        let sparkle = custom
            .iter()
            .find(|reaction| reaction.reaction_code == "sparkle")
            .unwrap();
        assert_eq!(sparkle.emoji, "👍");
        assert_eq!(sparkle.viewer_reaction_id.as_deref(), Some("sparkle"));
    }

    #[test]
    fn note_comment_not_found_errors() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("notes-missing");
        let repo = init_repo(&tmp);
        let sha = commit_file(&repo, "a.txt", "1\n", "Commit");

        let err = update_commit_note_comment(&repo, &sha, "missing", "new").unwrap_err();
        assert!(err.is_wrench_git_error());
        assert!(
            err.to_string()
                .contains("Local commit note comment not found: missing"),
            "unexpected: {err}"
        );

        let err = toggle_commit_note_reaction(&repo, &sha, "missing", "rocket", "you").unwrap_err();
        assert!(err.is_wrench_git_error());
        assert!(
            err.to_string()
                .contains("Local commit note comment not found: missing"),
            "unexpected: {err}"
        );
    }

    #[test]
    fn plain_text_and_json_note_lines_parse_like_python() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("notes-parse");
        let repo = init_repo(&tmp);
        let sha = commit_file(&repo, "a.txt", "1\n", "Commit");
        let short_sha = &sha[..8];
        add_raw_note(
            &repo,
            &sha,
            concat!(
                "{\"id\": \"json-1\", \"author\": \"Alice\", \"body\": \"JSON line\", ",
                "\"created_at\": \"2024-01-01T00:00:00+00:00\", ",
                "\"updated_at\": \"2024-01-01T00:00:00+00:00\", ",
                "\"reactions\": {\"rocket\": [\"you\", \"bob\"], \"unknown\": [\"carol\"], \"empty\": []}}\n",
                "\n",
                "plain text line\n",
                "not json at all\n",
                "[1, 2]\n",
                "{\"id\": 123}\n"
            ),
        );

        let thread = read_commit_notes_thread(&repo, &sha, "").unwrap();
        assert_eq!(thread.comments.len(), 5);

        let json_comment = &thread.comments[0];
        assert_eq!(json_comment.id, "json-1");
        assert_eq!(json_comment.author, "Alice");
        assert_eq!(json_comment.body, "JSON line");
        assert_eq!(json_comment.reactions.len(), 2);
        assert_eq!(json_comment.reactions[0].reaction_code, "rocket");
        assert_eq!(json_comment.reactions[0].emoji, "🚀");
        assert_eq!(json_comment.reactions[0].count, 2);
        assert_eq!(
            json_comment.reactions[0].users,
            vec!["you".to_string(), "bob".to_string()]
        );
        assert!(json_comment.reactions[0].viewer_has_reacted);
        assert_eq!(json_comment.reactions[1].reaction_code, "unknown");
        assert_eq!(json_comment.reactions[1].emoji, "👍");
        assert!(!json_comment.reactions[1].viewer_has_reacted);

        let plain = &thread.comments[1];
        assert_eq!(plain.id, format!("note-{short_sha}-2"));
        assert_eq!(plain.author, "local");
        assert_eq!(plain.body, "plain text line");
        assert_eq!(plain.created_at, "");
        assert_eq!(plain.updated_at, "");
        assert!(plain.reactions.is_empty());

        let not_json = &thread.comments[2];
        assert_eq!(not_json.id, format!("note-{short_sha}-3"));
        assert_eq!(not_json.body, "not json at all");

        // Non-dict JSON is treated as a plain-text line too.
        let list_json = &thread.comments[3];
        assert_eq!(list_json.id, format!("note-{short_sha}-4"));
        assert_eq!(list_json.body, "[1, 2]");

        // JSON object missing optional fields gets Python defaults; int id -> "123".
        let defaults = &thread.comments[4];
        assert_eq!(defaults.id, "123");
        assert_eq!(defaults.author, "local");
        assert_eq!(defaults.body, "");
        assert_eq!(defaults.diff_line, None);
        assert_eq!(defaults.file_path, None);
        assert_eq!(defaults.in_reply_to_id, None);
        assert!(defaults.viewer_can_edit);

        let expected_participants = vec![
            "Alice".to_string(),
            "Local Dev".to_string(),
            "local".to_string(),
        ];
        assert_eq!(thread.participants, expected_participants);
    }

    #[test]
    fn invalid_commit_sha_and_repo_slug_handling() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("notes-validation");
        let repo = init_repo(&tmp);
        let sha = commit_file(&repo, "a.txt", "1\n", "Commit");

        let err = read_commit_notes_thread(&repo, "zz", "").unwrap_err();
        match err {
            CoreError::ValueError(message) => {
                assert!(message.contains("Invalid commit_sha"), "unexpected: {message}")
            }
            other => panic!("expected ValueError, got {other:?}"),
        }

        // Explicit repo_slug wins; abbreviated sha resolves to the full sha.
        let thread = read_commit_notes_thread(&repo, &sha[..10], "owner/repo").unwrap();
        assert_eq!(thread.repo_slug, "owner/repo");
        assert_eq!(thread.target_number, TargetNumber::Str(sha.clone()));
        assert_eq!(
            thread.op_comment.commit_sha.as_deref(),
            Some(sha.as_str())
        );
    }

    #[test]
    fn append_uses_local_default_author_and_round_trips_reply_fields() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("notes-defaults");
        let repo = init_repo(&tmp);
        let sha = commit_file(&repo, "a.txt", "1\n", "Commit");

        let parent = append_commit_note_comment(&repo, &sha, "", "first", None, None, None)
            .unwrap();
        assert_eq!(parent.author, "local");
        let reply = append_commit_note_comment(
            &repo,
            &sha,
            "Bob",
            "reply",
            Some(&parent.id),
            Some("a.txt"),
            Some(3),
        )
        .unwrap();
        assert_eq!(reply.in_reply_to_id.as_deref(), Some(parent.id.as_str()));
        assert_eq!(reply.file_path.as_deref(), Some("a.txt"));
        assert_eq!(reply.diff_line, Some(3));

        let thread = read_commit_notes_thread(&repo, &sha, "").unwrap();
        assert_eq!(thread.comments.len(), 2);
        assert_eq!(
            thread.comments[1].in_reply_to_id.as_deref(),
            Some(parent.id.as_str())
        );
        assert_eq!(
            thread.participants,
            vec![
                "Bob".to_string(),
                "Local Dev".to_string(),
                "local".to_string()
            ]
        );
    }
}
