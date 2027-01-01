//! Port of `src/wrench/core/write_errors.py` (Phase 3 Step 3.2).
//!
//! Git progress parsing and error classification for write operations. This
//! module mirrors the Python implementation's regexes and ordering exactly.
//! `parse_progress` / `parse_git_progress_event` / `classify_git_error`
//! correspond to `_parse_progress` / `parse_git_progress_event` /
//! `_classify_git_error`.
//! `security_sanitizer.redact_secrets` and `git_credential_helper._host_of`
//! (which delegates to `remote_urls.host_of_instance_url`) are not ported yet
//! (Step 5.1); minimal private equivalents live at the bottom of this file,
//! matching the existing minimal-seam pattern in `git.rs`.

use std::sync::OnceLock;

use regex::Regex;

use crate::errors::CoreError;
use crate::exceptions::{
    AuthFailedError, AuthRequiredError, FileTooLargeRejectedError, GitCommandError,
    GitNetworkTransferError, MergeRequiredError, ProtectedBranchRejectedError, PushRejectedError,
    RepoPermissionDeniedError, SecretScanningRejectedError, SignedCommitsRequiredError,
    WorkflowScopeRequiredError,
};
use crate::models::ProgressEvent;

macro_rules! cached_regex {
    ($name:ident, $pattern:expr) => {
        fn $name() -> &'static Regex {
            static RE: OnceLock<Regex> = OnceLock::new();
            RE.get_or_init(|| Regex::new($pattern).expect("valid regex"))
        }
    };
}

cached_regex!(
    progress_re,
    r"^([\w ]+?):\s+(\d+)%(?:\s*\(\d+/\d+\))?"
);
cached_regex!(rebase_re, r"^Rebasing\s+\((\d+)/(\d+)\)");
cached_regex!(
    lfs_re,
    r"^Git LFS:\s+\((\d+)\s+of\s+(\d+)\s+files?\)"
);
cached_regex!(
    full_git_progress_re,
    r"^(?:remote:\s*)?(?P<stage>[\w /,-]+?):\s+(?P<pct>\d+)%(?:\s*\((?P<cur>\d+)/(?P<tot>\d+)\))?(?:,\s*(?P<bytes>[\d.]+\s*[KMGTP]?i?B)\s*\|\s*(?P<rate>[\d.]+\s*[KMGTP]?i?B/s))?"
);

cached_regex!(secret_type_re, r"Secret type:\s*([^\r\n]+)");
cached_regex!(file_location_re, r"File:\s*([^\r\n]+)");
cached_regex!(
    unblock_url_re,
    r"(https://github\.com/[^\s]+/secret-scanning/unblock-secret/[^\s\)]+)"
);
cached_regex!(
    protected_branch_re,
    r"! \[remote rejected\]\s+([^\s]+)\s*->\s*([^\s\(\)]+)"
);
cached_regex!(
    protected_reason_pull_review_re,
    r"(?i)(?:remote:\s*)([^\r\n]*(?:pull request|review)[^\r\n]*)"
);
cached_regex!(
    protected_reason_protected_re,
    r"(?i)(?:remote:\s*)([^\r\n]*(?:protected branch)[^\r\n]*)"
);
cached_regex!(
    large_file_re,
    r"File\s+([^\s]+)\s+is\s+(\d+(?:\.\d+)?)\s*MB;\s*this exceeds GitHub's file size limit of\s+(\d+(?:\.\d+)?)\s*MB"
);
cached_regex!(
    payload_size_re,
    r"Writing objects:.*,\s*([\d\.]+)\s*(KiB|MiB|GiB|B)"
);
cached_regex!(http_status_re, r"HTTP\s+(\d{3})");
cached_regex!(curl_code_re, r"curl\s+(\d+)");
cached_regex!(https_host_re, r"https?://([^/:\s']+)");
cached_regex!(git_at_host_re, r"git@([^/:\s']+)");

cached_regex!(
    url_user_pass_re,
    r"([A-Za-z][A-Za-z0-9+.-]*://)([^:/\s@]+):([^@\s]+)@"
);
cached_regex!(
    url_token_user_re,
    r"([A-Za-z][A-Za-z0-9+.-]*://)(?:x-access-token|oauth2|[A-Za-z0-9_-]{20,})@"
);
cached_regex!(bearer_re, r"(?i)\bBearer\s+[A-Za-z0-9._\-+/=]{4,}");

fn token_patterns() -> &'static [Regex] {
    static PATTERNS: OnceLock<Vec<Regex>> = OnceLock::new();
    PATTERNS.get_or_init(|| {
        [
            r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9_]{6,}\b",
            r"\bgithub_pat_[A-Za-z0-9_]{6,}\b",
            r"\bglpat-[A-Za-z0-9_-]{6,}\b",
        ]
        .into_iter()
        .map(|pattern| Regex::new(pattern).expect("valid regex"))
        .collect()
    })
}

fn countable_patterns() -> &'static [(&'static str, Regex)] {
    static PATTERNS: OnceLock<Vec<(&'static str, Regex)>> = OnceLock::new();
    PATTERNS.get_or_init(|| {
        [
            ("Rebasing", r"^Rebasing\s*\((\d+)/(\d+)\)"),
            (
                "Git LFS",
                r"^Git LFS:\s*\((\d+)\s+of\s+(\d+)\s+files?\)",
            ),
            ("Cherry-picking", r"^Cherry-picking\s*\((\d+)/(\d+)\)"),
            ("Reverting", r"^Reverting\s*\((\d+)/(\d+)\)"),
            ("Submodule", r"^Submodule\s*\((\d+)/(\d+)\)"),
            (
                "Incremental push batch",
                r"^(?:Pushing batch|Incremental push batch)\s*\((\d+)/(\d+)\)",
            ),
        ]
        .into_iter()
        .map(|(name, pattern)| (name, Regex::new(pattern).expect("valid regex")))
        .collect()
    })
}

const DOWNLOAD_PHASES: &[(&str, i64, i64)] = &[
    ("Enumerating objects", 0, 10),
    ("Counting objects", 0, 10),
    ("Compressing objects", 10, 20),
    ("Receiving objects", 20, 75),
    ("Resolving deltas", 75, 92),
    ("Updating files", 92, 100),
    ("Checking out files", 92, 100),
];

const UPLOAD_PHASES: &[(&str, i64, i64)] = &[
    ("Enumerating objects", 0, 15),
    ("Counting objects", 0, 15),
    ("Delta compression", 15, 35),
    ("Compressing objects", 15, 35),
    ("Writing objects", 35, 88),
    ("Resolving deltas", 88, 100),
    ("Unpacking objects", 88, 100),
];

/// Parse git sideband progress lines into `(percent, stage)`.
///
/// Captures e.g. `(12, "Counting objects")`. Returns `None` if the line does
/// not match. Percent is a real fraction — never estimated, never faked.
pub fn parse_progress(line: &str) -> Option<(i64, String)> {
    let mut s = line.trim();
    // Sideband progress arrives wrapped in "remote: " — strip it before parsing percentages.
    if let Some(rest) = s.strip_prefix("remote:") {
        s = rest.trim();
    }

    // 1. Rebase fraction: Rebasing (3/10) -> (30, "Rebasing")
    if let Some(m) = rebase_re().captures(s) {
        let current: i64 = m.get(1)?.as_str().parse().ok()?;
        let total: i64 = m.get(2)?.as_str().parse().ok()?;
        let pct = if total > 0 { (current * 100) / total } else { 0 };
        return Some((pct, "Rebasing".to_string()));
    }

    // 2. LFS fraction: Git LFS: (5 of 20 files) -> (25, "Git LFS")
    if let Some(m) = lfs_re().captures(s) {
        let current: i64 = m.get(1)?.as_str().parse().ok()?;
        let total: i64 = m.get(2)?.as_str().parse().ok()?;
        let pct = if total > 0 { (current * 100) / total } else { 0 };
        return Some((pct, "Git LFS".to_string()));
    }

    // 3. Standard stage: NN% pattern (existing — clone/push/pull/fetch)
    let m = progress_re().captures(s)?;
    let stage = m.get(1)?.as_str().trim().to_string();
    let pct: i64 = m.get(2)?.as_str().parse().ok()?;
    Some((pct, stage))
}

fn phase_weighted_percent(stage: &str, phase_pct: i64, op_kind: &str) -> i64 {
    let phases = if op_kind == "upload" {
        UPLOAD_PHASES
    } else {
        DOWNLOAD_PHASES
    };
    let (lo, hi) = phases
        .iter()
        .find(|(name, _, _)| *name == stage)
        .map(|(_, lo, hi)| (*lo, *hi))
        .unwrap_or((0, 100));
    lo + (phase_pct.clamp(0, 100) * (hi - lo)) / 100
}

fn parse_countable(clean: &str) -> Option<(&'static str, i64, i64)> {
    for (name, rx) in countable_patterns() {
        if let Some(m) = rx.captures(clean) {
            let cur: i64 = m.get(1)?.as_str().parse().ok()?;
            let tot: i64 = m.get(2)?.as_str().parse().ok()?;
            return Some((*name, cur, tot));
        }
    }
    None
}

/// Parse a full Git sideband line into a phase-weighted [`ProgressEvent`].
///
/// `op_kind` corresponds to the Python keyword argument: pass `"transfer"`
/// for the Python default, `"upload"` for upload phase weights, and any
/// other value behaves like the Python download/transfer branch.
pub fn parse_git_progress_event(line: &str, op_kind: &str) -> Option<ProgressEvent> {
    let s = line.trim();
    if s.is_empty() {
        return None;
    }
    let clean = s.strip_prefix("remote:").map(str::trim).unwrap_or(s);
    if let Some((name, cur, tot)) = parse_countable(clean) {
        let pct = if tot > 0 { (cur * 100) / tot } else { 0 };
        return Some(ProgressEvent {
            overall_percent: pct,
            phase_percent: pct,
            phase_name: name.to_string(),
            current_count: Some(cur),
            total_count: Some(tot),
            transfer_bytes: String::new(),
            transfer_rate: String::new(),
            raw_line: redact_secrets(s),
            is_determinate: true,
        });
    }
    let m = full_git_progress_re()
        .captures(s)
        .or_else(|| full_git_progress_re().captures(clean));
    if let Some(m) = m {
        let stage = m
            .name("stage")
            .map(|g| g.as_str().trim().to_string())
            .unwrap_or_default();
        let pct: i64 = m
            .name("pct")
            .and_then(|g| g.as_str().parse().ok())
            .unwrap_or(0);
        let cur = m.name("cur").and_then(|g| g.as_str().parse::<i64>().ok());
        let tot = m.name("tot").and_then(|g| g.as_str().parse::<i64>().ok());
        let overall = phase_weighted_percent(&stage, pct, op_kind);
        let transfer_bytes = m
            .name("bytes")
            .map(|g| g.as_str().trim().to_string())
            .unwrap_or_default();
        let transfer_rate = m
            .name("rate")
            .map(|g| g.as_str().trim().to_string())
            .unwrap_or_default();
        return Some(ProgressEvent {
            overall_percent: overall,
            phase_percent: pct,
            phase_name: stage,
            current_count: cur,
            total_count: tot,
            transfer_bytes,
            transfer_rate,
            raw_line: redact_secrets(s),
            is_determinate: true,
        });
    }
    Some(ProgressEvent {
        overall_percent: -1,
        phase_percent: -1,
        phase_name: String::new(),
        current_count: None,
        total_count: None,
        transfer_bytes: String::new(),
        transfer_rate: String::new(),
        raw_line: redact_secrets(s),
        is_determinate: false,
    })
}

/// Classify a non-zero git CLI exit into a specific domain exception.
///
/// Returns the crate-wide [`CoreError`]; use `CoreError::as_git_command_error`
/// / `as_push_rejected_error` / variant matching to mirror Python's
/// `isinstance`/`except` hierarchy checks.
pub fn classify_git_error<S: AsRef<str>>(
    args: &[S],
    returncode: i32,
    stderr: &str,
    remote_url: Option<&str>,
) -> CoreError {
    let is_push = args.iter().any(|arg| arg.as_ref() == "push");
    let is_pull = args.iter().any(|arg| arg.as_ref() == "pull");
    let stderr_lower = stderr.to_lowercase();
    let args_list = || {
        args.iter()
            .map(|arg| arg.as_ref().to_string())
            .collect::<Vec<String>>()
    };

    // --- Push-specific classification (order matters: specific before generic) ---
    // Specific GH00x rejection checks MUST run before the generic "rejected"
    // catch-all at step 8.

    // 1. GitHub Actions Workflow scope required
    if is_push
        && (stderr.contains("without `workflow` scope")
            || stderr.contains("without 'workflow' scope")
            || (stderr_lower.contains("workflow")
                && stderr_lower.contains("scope")
                && stderr_lower.contains("refusing")))
    {
        return WorkflowScopeRequiredError::from_args(args_list(), returncode, stderr).into();
    }

    // 2. Secret Scanning Push Protection (GH007)
    if is_push && (stderr.contains("GH007") || stderr_lower.contains("reveal a private secret")) {
        let mut err = SecretScanningRejectedError::from_args(args_list(), returncode, stderr);
        if let Some(m) = secret_type_re().captures(stderr) {
            if let Some(g) = m.get(1) {
                err = err.with_secret_type(g.as_str().trim());
            }
        }
        if let Some(m) = file_location_re().captures(stderr) {
            if let Some(g) = m.get(1) {
                err = err.with_file_location(g.as_str().trim());
            }
        }
        if let Some(m) = unblock_url_re().captures(stderr) {
            if let Some(g) = m.get(1) {
                err = err.with_unblock_url(g.as_str().trim());
            }
        }
        return err.into();
    }

    // 3. Protected Branch / Rulesets (GH006)
    if is_push
        && (stderr.contains("GH006")
            || stderr_lower.contains("protected branch")
            || stderr_lower.contains("changes must be made through a pull request"))
    {
        let branch_match = protected_branch_re().captures(stderr);
        let reason_match = protected_reason_pull_review_re()
            .captures(stderr)
            .or_else(|| protected_reason_protected_re().captures(stderr));
        let target_branch = branch_match
            .and_then(|m| m.get(2))
            .map(|g| g.as_str().to_string());
        let reason_text = reason_match
            .and_then(|m| m.get(1))
            .map(|g| g.as_str().trim().to_string())
            .unwrap_or_else(|| "Protected branch update failed".to_string());
        let mut err = ProtectedBranchRejectedError::from_args(args_list(), returncode, stderr)
            .with_reason(reason_text);
        if let Some(branch_name) = target_branch {
            err = err.with_branch_name(branch_name);
        }
        return err.into();
    }

    // 4. Large Files Quota (GH001)
    if is_push && (stderr.contains("GH001") || stderr_lower.contains("large files detected")) {
        let mut err = FileTooLargeRejectedError::from_args(args_list(), returncode, stderr);
        if let Some(m) = large_file_re().captures(stderr) {
            if let Some(g) = m.get(1) {
                err = err.with_filename(g.as_str());
            }
            if let Some(flimit) = m.get(3).and_then(|g| g.as_str().parse::<f64>().ok()) {
                err = err.with_limit_mb(flimit);
            }
            if let Some(fsize) = m.get(2).and_then(|g| g.as_str().parse::<f64>().ok()) {
                err = err.with_filesize_mb(fsize);
            }
        }
        return err.into();
    }

    // 5. Signed Commits Required (GH008)
    if is_push
        && (stderr.contains("GH008")
            || stderr_lower.contains("requires signed commits")
            || stderr_lower.contains("no valid signature"))
    {
        return SignedCommitsRequiredError::from_args(args_list(), returncode, stderr).into();
    }

    // 6. Repository Permission Denied (push-specific 403)
    if is_push
        && ((stderr_lower.contains("permission to") && stderr_lower.contains("denied to"))
            || stderr_lower.contains("write access to repository not granted"))
    {
        return RepoPermissionDeniedError::from_args(args_list(), returncode, stderr).into();
    }

    // 7. Network / RPC / Timeout / Protocol failures during push
    if is_push
        && (stderr.contains("RPC failed")
            || stderr.contains("HTTP 408")
            || stderr.contains("HTTP 413")
            || stderr.contains("HTTP 502")
            || stderr.contains("HTTP 503")
            || stderr.contains("HTTP 504")
            || stderr.contains("HTTP 524")
            || stderr.contains("curl 22")
            || stderr.contains("curl 28")
            || stderr.contains("curl 35")
            || stderr.contains("curl 92")
            || stderr.contains("curl 56")
            || stderr.contains("curl 18")
            || stderr.contains("curl 55")
            || stderr.contains("Operation timed out")
            || stderr.contains("Connection timed out")
            || (stderr.contains("send-pack: unexpected disconnect")
                && stderr.contains("hung up unexpectedly")))
    {
        let payload_mb = payload_size_re().captures(stderr).and_then(|m| {
            let val = m.get(1)?.as_str().parse::<f64>().ok()?;
            match m.get(2)?.as_str() {
                "B" => Some(val / (1024.0 * 1024.0)),
                "KiB" => Some(val / 1024.0),
                "MiB" => Some(val),
                "GiB" => Some(val * 1024.0),
                _ => None,
            }
        });

        let status_code = http_status_re()
            .captures(stderr)
            .and_then(|m| m.get(1)?.as_str().parse::<i32>().ok());
        let curl_code = curl_code_re()
            .captures(stderr)
            .and_then(|m| m.get(1)?.as_str().parse::<i32>().ok());

        // curl 22 just means "HTTP >= 400", NOT a timeout — only treat it as
        // one when 408/504/524 actually shows up in stderr.
        let is_timeout_err = matches!(status_code, Some(408 | 504 | 524))
            || curl_code == Some(28)
            || (curl_code == Some(22)
                && (stderr.contains("408")
                    || stderr.contains("504")
                    || stderr.contains("524")))
            || stderr_lower.contains("timed out");
        let kind = if is_timeout_err {
            "timeout_408"
        } else if status_code == Some(413) || stderr.contains("Request Entity Too Large") {
            "payload_too_large_413"
        } else if matches!(status_code, Some(502 | 503))
            || stderr.contains("Bad Gateway")
            || stderr.contains("Service Unavailable")
        {
            "gateway_error"
        } else if curl_code == Some(92) || stderr.contains("HTTP/2 stream") {
            "http2_stream_92"
        } else if matches!(curl_code, Some(55 | 56))
            || stderr.contains("SSL_read")
            || stderr.contains("Connection reset by peer")
        {
            "connection_reset_56"
        } else if curl_code == Some(18) || stderr.contains("outstanding read data") {
            "partial_transfer_18"
        } else if stderr.contains("send-pack: unexpected disconnect") {
            "sideband_disconnect"
        } else if status_code == Some(408) {
            "timeout_408"
        } else {
            "connection_reset_56"
        };

        let mut err = GitNetworkTransferError::from_args(args_list(), returncode, stderr)
            .with_kind(kind);
        if let Some(status_code) = status_code {
            err = err.with_status_code(status_code);
        }
        if let Some(curl_code) = curl_code {
            err = err.with_curl_code(curl_code);
        }
        if let Some(payload_mb) = payload_mb {
            err = err.with_payload_mb(payload_mb);
        }
        return err.into();
    }

    // 8. Generic push rejected (non-fast-forward, etc.) — MUST BE LAST push check
    if is_push && stderr.contains("rejected") {
        return PushRejectedError::from_args(args_list(), returncode, stderr).into();
    }

    // --- Pull-specific classification ---
    if is_pull && stderr.contains("Not possible to fast-forward") {
        return MergeRequiredError::from_args(args_list(), returncode, stderr).into();
    }

    // --- General auth/network classification (applies to all git commands) ---
    // Catch 401/403 before prompt-disabled errors so permission denials don't
    // blame missing local credentials when the server actually shut the door.
    let mut parsed_host = remote_url
        .filter(|url| !url.is_empty())
        .map(host_of_instance_url);
    if !parsed_host
        .as_deref()
        .is_some_and(|host| !host.is_empty())
        && !stderr.is_empty()
    {
        if let Some(m) = https_host_re().captures(stderr) {
            if let Some(g) = m.get(1) {
                parsed_host = Some(g.as_str().to_lowercase());
            }
        } else if let Some(m) = git_at_host_re().captures(stderr) {
            if let Some(g) = m.get(1) {
                parsed_host = Some(g.as_str().to_lowercase());
            }
        }
    }

    if ["Authentication failed", "403", "401", "Permission denied (publickey)"]
        .iter()
        .any(|pattern| stderr.contains(pattern))
    {
        let mut err = AuthFailedError::new();
        if let Some(host) = parsed_host {
            err = err.with_host(host);
        }
        err = err.with_stderr(stderr);
        return err.into();
    }

    if [
        "could not read Username",
        "could not read Password",
        "terminal prompts disabled",
    ]
    .iter()
    .any(|pattern| stderr.contains(pattern))
    {
        let mut err = AuthRequiredError::new();
        if let Some(host) = parsed_host {
            err = err.with_host(host);
        }
        err = err.with_stderr(stderr);
        return err.into();
    }

    GitCommandError::from_stderr(args_list(), returncode, stderr).into()
}

/// Minimal private port of `security_sanitizer.redact_secrets` needed by
/// progress `raw_line` redaction. TODO(step 5.1): reconcile with the full
/// `security_sanitizer.py` port.
pub(crate) fn redact_secrets(text: &str) -> String {
    if text.is_empty() {
        return String::new();
    }
    let mut redacted = url_user_pass_re()
        .replace_all(text, "${1}***:***@")
        .into_owned();
    redacted = url_token_user_re()
        .replace_all(&redacted, "${1}***@")
        .into_owned();
    redacted = bearer_re()
        .replace_all(&redacted, "Bearer ***")
        .into_owned();
    for pattern in token_patterns() {
        redacted = pattern.replace_all(&redacted, "***").into_owned();
    }
    redacted
}

/// Minimal private port of `git_credential_helper._host_of` /
/// `remote_urls.host_of_instance_url` needed by error classification.
/// TODO(step 5.1): reconcile with the full `remote_urls.py` port.
fn host_of_instance_url(instance_url: &str) -> String {
    if let Some(host) = urlsplit_hostname(instance_url) {
        if !host.is_empty() {
            return host.to_lowercase();
        }
    }
    // Fallback for plain host:port or scp-style user@host:path.
    let raw = instance_url
        .replace("https://", "")
        .replace("http://", "")
        .replace("ssh://", "");
    let authority = raw.split('/').next().unwrap_or("");
    let host_port = authority.split(':').next().unwrap_or("");
    let mut host_part = host_port.to_lowercase();
    if let Some(index) = host_part.rfind('@') {
        host_part = host_part[index + 1..].to_string();
    }
    host_part
}

fn urlsplit_hostname(url: &str) -> Option<String> {
    // Approximate urllib.parse.urlsplit's hostname extraction for the URL
    // shapes used by git remotes and forge instance URLs.
    let trimmed = url.trim_matches(|c: char| c <= ' ');
    let cleaned: String = trimmed
        .chars()
        .filter(|c| !matches!(c, '\t' | '\r' | '\n'))
        .collect();
    let s = cleaned.as_str();
    let rest = if let Some(after_scheme) = strip_scheme(s) {
        after_scheme
    } else if s.starts_with("//") {
        s
    } else {
        return None;
    };
    let after_slashes = rest.strip_prefix("//")?;
    let authority = after_slashes
        .split(['/', '?', '#'])
        .next()
        .unwrap_or("");
    if authority.is_empty() {
        return None;
    }
    let host_port = match authority.rfind('@') {
        Some(index) => &authority[index + 1..],
        None => authority,
    };
    if host_port.is_empty() {
        return None;
    }
    let host = if host_port.starts_with('[') {
        let end = host_port.find(']')?;
        &host_port[1..end]
    } else {
        host_port.split(':').next().unwrap_or("")
    };
    if host.is_empty() {
        None
    } else {
        Some(host.to_string())
    }
}

fn strip_scheme(url: &str) -> Option<&str> {
    let bytes = url.as_bytes();
    if bytes.is_empty() || !bytes[0].is_ascii_alphabetic() {
        return None;
    }
    let mut index = 1;
    while index < bytes.len() {
        let byte = bytes[index];
        if byte == b':' {
            return Some(&url[index + 1..]);
        }
        if !(byte.is_ascii_alphanumeric() || matches!(byte, b'+' | b'-' | b'.')) {
            return None;
        }
        index += 1;
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::errors::CoreError;

    fn fake_github_token() -> String {
        format!("ghp_{}", "faketoken0123456789")
    }

    #[test]
    fn parse_download_phase_weights_and_log_only() {
        let ev = parse_git_progress_event(
            "Receiving objects:  67% (1420/2119), 18.40 MiB | 12.15 MiB/s",
            "transfer",
        )
        .expect("event");
        assert_eq!(ev.phase_name, "Receiving objects");
        assert_eq!(ev.phase_percent, 67);
        assert_eq!(ev.overall_percent, 20 + (67 * 55) / 100);
        assert_eq!((ev.current_count, ev.total_count), (Some(1420), Some(2119)));
        assert_eq!(ev.transfer_bytes, "18.40 MiB");
        assert_eq!(ev.transfer_rate, "12.15 MiB/s");
        assert!(ev.is_determinate);

        let counting =
            parse_git_progress_event("remote: Counting objects: 50% (5/10)", "transfer")
                .expect("counting");
        assert_eq!(counting.phase_name, "Counting objects");
        assert_eq!(counting.overall_percent, 5);
        let compressing =
            parse_git_progress_event("Compressing objects: 50% (5/10)", "transfer")
                .expect("compressing");
        assert_eq!(compressing.overall_percent, 15);

        assert!(parse_git_progress_event("   ", "transfer").is_none());
        let log_only = parse_git_progress_event("From https://example.invalid/repo", "transfer")
            .expect("log only");
        assert_eq!(log_only.overall_percent, -1);
        assert_eq!(log_only.phase_percent, -1);
        assert!(!log_only.is_determinate);
        assert_eq!(log_only.phase_name, "");
        assert_eq!(log_only.raw_line, "From https://example.invalid/repo");
        assert_eq!(log_only.current_count, None);
        assert_eq!(log_only.total_count, None);

        let secret_line = format!("remote: token {}", fake_github_token());
        let secret =
            parse_git_progress_event(&secret_line, "transfer").expect("secret line");
        assert!(!secret.raw_line.contains("ghp_"));
        assert!(secret.raw_line.contains("***"));
    }

    #[test]
    fn parse_upload_countables_and_legacy_parser() {
        let upload =
            parse_git_progress_event("Writing objects: 50% (10/20)", "upload").expect("upload");
        assert_eq!(upload.phase_name, "Writing objects");
        assert_eq!(upload.overall_percent, 35 + (50 * 53) / 100);
        assert_eq!(upload.phase_percent, 50);
        assert_eq!((upload.current_count, upload.total_count), (Some(10), Some(20)));

        let rebase = parse_git_progress_event("Rebasing (3/10)", "transfer").expect("rebase");
        assert_eq!(rebase.overall_percent, 30);
        assert_eq!(rebase.phase_percent, 30);
        assert_eq!(rebase.phase_name, "Rebasing");
        assert_eq!((rebase.current_count, rebase.total_count), (Some(3), Some(10)));

        let lfs = parse_git_progress_event("Git LFS: (5 of 20 files)", "transfer").expect("lfs");
        assert_eq!(lfs.overall_percent, 25);
        assert_eq!(lfs.phase_name, "Git LFS");

        let cherry = parse_git_progress_event("Cherry-picking (2/4)", "transfer").expect("cherry");
        assert_eq!(cherry.phase_name, "Cherry-picking");
        assert_eq!(cherry.overall_percent, 50);
        let revert = parse_git_progress_event("Reverting (1/4)", "transfer").expect("revert");
        assert_eq!(revert.phase_name, "Reverting");
        let submodule =
            parse_git_progress_event("Submodule (1/2)", "transfer").expect("submodule");
        assert_eq!(submodule.phase_name, "Submodule");
        let batch =
            parse_git_progress_event("Incremental push batch (3/4)", "transfer").expect("batch");
        assert_eq!(batch.phase_name, "Incremental push batch");
        assert_eq!(batch.overall_percent, 75);

        // Legacy parser contract unchanged.
        assert_eq!(
            parse_progress("Receiving objects:  42% (100/238)"),
            Some((42, "Receiving objects".to_string()))
        );
        assert_eq!(
            parse_progress("remote: Counting objects: 50% (5/10)"),
            Some((50, "Counting objects".to_string()))
        );
        assert_eq!(
            parse_progress("Rebasing (3/10)"),
            Some((30, "Rebasing".to_string()))
        );
        assert_eq!(
            parse_progress("Git LFS: (5 of 20 files)"),
            Some((25, "Git LFS".to_string()))
        );
        assert_eq!(parse_progress("not progress"), None);
        assert_eq!(parse_progress("Rebasing (3/0)"), Some((0, "Rebasing".to_string())));
    }

    #[test]
    fn progress_phase_weighted_percent_clamps_and_defaults() {
        assert_eq!(phase_weighted_percent("Receiving objects", 67, "transfer"), 56);
        assert_eq!(phase_weighted_percent("Receiving objects", -5, "transfer"), 20);
        assert_eq!(phase_weighted_percent("Receiving objects", 500, "transfer"), 75);
        assert_eq!(phase_weighted_percent("Unknown phase", 50, "transfer"), 50);
        assert_eq!(phase_weighted_percent("Writing objects", 50, "upload"), 61);
    }

    #[test]
    fn redaction_and_host_extraction_match_python() {
        assert_eq!(redact_secrets("plain text"), "plain text");
        assert_eq!(redact_secrets(""), "");
        assert_eq!(
            redact_secrets("https://user:pw@github.com/org/repo.git"),
            "https://***:***@github.com/org/repo.git"
        );
        assert_eq!(
            redact_secrets("https://x-access-token@github.com/org/repo.git"),
            "https://***@github.com/org/repo.git"
        );
        assert_eq!(redact_secrets("Bearer abcdef1234"), "Bearer ***");
        let token = "ghp_".to_string() + "faketoken0123456789";
        assert_eq!(redact_secrets(&format!("token {token}")), "token ***");
        let pat = "github_pat_".to_string() + "faketoken0123456789";
        assert_eq!(redact_secrets(&format!("token {pat}")), "token ***");
        let gl = "glpat-".to_string() + "faketoken0123456789";
        assert_eq!(redact_secrets(&format!("token {gl}")), "token ***");

        let cases = [
            ("https://github.com", "github.com"),
            ("https://GITHUB.COM", "github.com"),
            ("https://gitlab.example.com:8443", "gitlab.example.com"),
            ("https://forge.example.com/", "forge.example.com"),
            ("http://git.internal.corp", "git.internal.corp"),
            ("github.com", "github.com"),
            ("git@github.com:org/repo.git", "github.com"),
            ("ssh://git@forge.io:2222/org/repo.git", "forge.io"),
            ("host:8443/org/repo", "host"),
        ];
        for (url, expected) in cases {
            assert_eq!(host_of_instance_url(url), expected, "url={url}");
        }
    }

    #[test]
    fn classify_workflow_scope_and_specific_push_ordering() {
        let err = classify_git_error(
            &["push", "origin", "main"],
            1,
            "remote: error: refusing to allow a workflow without 'workflow' scope",
            None,
        );
        match err {
            CoreError::WorkflowScopeRequired(e) => {
                assert_eq!(e.args_list, vec!["push", "origin", "main"]);
                assert_eq!(e.returncode, 1);
                assert_eq!(e.stderr, "remote: error: refusing to allow a workflow without 'workflow' scope");
            }
            other => panic!("expected WorkflowScopeRequired, got {other:?}"),
        }

        let err = classify_git_error(
            &["push", "origin", "main"],
            2,
            "error: refusing workflow without scope; rejected",
            None,
        );
        match err {
            CoreError::WorkflowScopeRequired(e) => assert_eq!(e.returncode, 2),
            other => panic!("expected WorkflowScopeRequired, got {other:?}"),
        }

        let backtick = classify_git_error(
            &["push"],
            1,
            "error: without `workflow` scope",
            None,
        );
        assert!(matches!(backtick, CoreError::WorkflowScopeRequired(_)));

        let lowercase_refusing = classify_git_error(
            &["push"],
            1,
            "error: Workflow: refusing to push Scope-limited ref",
            None,
        );
        assert!(matches!(lowercase_refusing, CoreError::WorkflowScopeRequired(_)));

        // Non-push command must not take push-specific branches.
        let non_push = classify_git_error(
            &["fetch"],
            1,
            "without `workflow` scope",
            None,
        );
        assert!(matches!(non_push, CoreError::GitCommand(_)));
    }

    #[test]
    fn classify_secret_scanning_and_protected_branch() {
        let stderr = "remote: error: GH007: Your push would publish a private secret.\nremote: Secret type: GitHub Personal Access Token\nremote: File: config.py:12\nremote: https://github.com/org/repo/security/secret-scanning/unblock-secret/abc123\n";
        let err = classify_git_error(&["push", "origin", "main"], 1, stderr, None);
        match err {
            CoreError::SecretScanningRejected(e) => {
                assert_eq!(e.args_list, vec!["push", "origin", "main"]);
                assert_eq!(e.secret_type.as_deref(), Some("GitHub Personal Access Token"));
                assert_eq!(e.file_location.as_deref(), Some("config.py:12"));
                assert_eq!(
                    e.unblock_url.as_deref(),
                    Some("https://github.com/org/repo/security/secret-scanning/unblock-secret/abc123")
                );
                assert_eq!(e.returncode, 1);
                assert!(e.to_string().starts_with("git command failed (exit 1): push origin main"));
            }
            other => panic!("expected SecretScanningRejected, got {other:?}"),
        }

        let no_details = classify_git_error(
            &["push", "origin", "main"],
            1,
            "remote: error: GH007",
            None,
        );
        match no_details {
            CoreError::SecretScanningRejected(e) => {
                assert_eq!(e.secret_type, None);
                assert_eq!(e.file_location, None);
                assert_eq!(e.unblock_url, None);
            }
            other => panic!("expected SecretScanningRejected, got {other:?}"),
        }

        let protected_stderr = "To https://github.com/org/repo.git\n ! [remote rejected] feature -> main (protected branch hook declined)\nerror: failed to push some refs\nremote: error: GH006: Protected branch update failed for refs/heads/main.\nremote: Changes must be made through a pull request.";
        let protected = classify_git_error(&["push", "origin", "main"], 1, protected_stderr, None);
        match protected {
            CoreError::ProtectedBranchRejected(e) => {
                assert_eq!(e.branch_name.as_deref(), Some("main"));
                assert_eq!(
                    e.reason.as_deref(),
                    Some("Changes must be made through a pull request.")
                );
                assert_eq!(e.args_list, vec!["push", "origin", "main"]);
            }
            other => panic!("expected ProtectedBranchRejected, got {other:?}"),
        }

        let protected_default_reason = classify_git_error(
            &["push"],
            1,
            "remote: error: GH006",
            None,
        );
        match protected_default_reason {
            CoreError::ProtectedBranchRejected(e) => {
                assert_eq!(e.branch_name, None);
                assert_eq!(e.reason.as_deref(), Some("Protected branch update failed"));
            }
            other => panic!("expected ProtectedBranchRejected, got {other:?}"),
        }
    }

    #[test]
    fn classify_large_file_signed_commits_and_permission_denied() {
        let stderr = "remote: error: GH001: Large files detected.\nremote: File large_dataset.bin is 124.5 MB; this exceeds GitHub's file size limit of 100.0 MB";
        let err = classify_git_error(&["push", "origin", "main"], 1, stderr, None);
        match err {
            CoreError::FileTooLargeRejected(e) => {
                assert_eq!(e.filename.as_deref(), Some("large_dataset.bin"));
                assert_eq!(e.filesize_mb, Some(124.5));
                assert_eq!(e.limit_mb, 100.0);
            }
            other => panic!("expected FileTooLargeRejected, got {other:?}"),
        }

        let large_no_match = classify_git_error(
            &["push"],
            1,
            "error: GH001: Large files detected.",
            None,
        );
        match large_no_match {
            CoreError::FileTooLargeRejected(e) => {
                assert_eq!(e.filename, None);
                assert_eq!(e.filesize_mb, None);
                assert_eq!(e.limit_mb, 100.0);
            }
            other => panic!("expected FileTooLargeRejected, got {other:?}"),
        }

        let signed = classify_git_error(
            &["push"],
            1,
            "remote: error: GH008: commits must have a valid signature",
            None,
        );
        assert!(matches!(signed, CoreError::SignedCommitsRequired(_)));

        let signed_lower = classify_git_error(
            &["push"],
            1,
            "error: no valid signature found",
            None,
        );
        assert!(matches!(signed_lower, CoreError::SignedCommitsRequired(_)));

        let denied = classify_git_error(
            &["push"],
            1,
            "remote: error: You do not have permission to push; denied to user",
            None,
        );
        assert!(matches!(denied, CoreError::RepoPermissionDenied(_)));

        let denied2 = classify_git_error(
            &["push"],
            1,
            "remote: error: Write access to repository not granted",
            None,
        );
        assert!(matches!(denied2, CoreError::RepoPermissionDenied(_)));
    }

    #[test]
    fn classify_network_http_408_exact_log() {
        let stderr = "Enumerating objects: 266, done.\nCounting objects: 100% (266/266), done.\nDelta compression using up to 8 threads\nCompressing objects: 100% (262/262), done.\nerror: RPC failed; HTTP 408 curl 22 The requested URL returned error: 408\nsend-pack: unexpected disconnect while reading sideband packet\nWriting objects: 100% (265/265), 105.75 MiB | 1.08 MiB/s, done.\nTotal 265 (delta 55), reused 0 (delta 0), pack-reused 0 (from 0)\nfatal: the remote end hung up unexpectedly\nEverything up-to-date\n";
        let err = classify_git_error(&["push", "origin", "main"], 1, stderr, None);
        match err {
            CoreError::GitNetworkTransfer(e) => {
                assert_eq!(e.kind, "timeout_408");
                assert_eq!(e.status_code, Some(408));
                assert_eq!(e.curl_code, Some(22));
                assert!((e.payload_mb.expect("payload") - 105.75).abs() < 0.01);
                assert!(e.is_timeout());
                assert!(e.args_list == vec!["push", "origin", "main"]);
                assert_eq!(e.returncode, 1);
            }
            other => panic!("expected GitNetworkTransfer, got {other:?}"),
        }
    }

    #[test]
    fn classify_network_variants() {
        let curl92 = classify_git_error(
            &["push", "origin", "main"],
            1,
            "error: RPC failed; curl 92 HTTP/2 stream 0 was not closed cleanly: PROTOCOL_ERROR (err 1)\nfatal: the remote end hung up unexpectedly\n",
            None,
        );
        match curl92 {
            CoreError::GitNetworkTransfer(e) => {
                assert_eq!(e.kind, "http2_stream_92");
                assert_eq!(e.curl_code, Some(92));
                assert!(e.is_http2_error());
                assert!(!e.is_timeout());
            }
            other => panic!("expected GitNetworkTransfer, got {other:?}"),
        }

        let curl56 = classify_git_error(
            &["push", "origin", "main"],
            1,
            "error: RPC failed; curl 56 OpenSSL SSL_read: Connection reset by peer, errno 10054\nfatal: the remote end hung up unexpectedly\n",
            None,
        );
        match curl56 {
            CoreError::GitNetworkTransfer(e) => {
                assert_eq!(e.kind, "connection_reset_56");
                assert_eq!(e.curl_code, Some(56));
            }
            other => panic!("expected GitNetworkTransfer, got {other:?}"),
        }

        let http413 = classify_git_error(
            &["push", "origin", "main"],
            1,
            "error: RPC failed; HTTP 413 curl 22 The requested URL returned error: 413\nfatal: the remote end hung up unexpectedly\n",
            None,
        );
        match http413 {
            CoreError::GitNetworkTransfer(e) => {
                assert_eq!(e.kind, "payload_too_large_413");
                assert_eq!(e.status_code, Some(413));
                assert_eq!(e.curl_code, Some(22));
                assert!(e.is_payload_too_large());
            }
            other => panic!("expected GitNetworkTransfer, got {other:?}"),
        }

        let sideband = classify_git_error(
            &["push", "origin", "main"],
            1,
            "Writing objects: 100% (50/50), 30.50 MiB, done.\nsend-pack: unexpected disconnect while reading sideband packet\nfatal: the remote end hung up unexpectedly\n",
            None,
        );
        match sideband {
            CoreError::GitNetworkTransfer(e) => {
                assert_eq!(e.kind, "sideband_disconnect");
                assert!((e.payload_mb.expect("payload") - 30.5).abs() < 0.01);
            }
            other => panic!("expected GitNetworkTransfer, got {other:?}"),
        }

        let cloudflare = classify_git_error(
            &["push", "origin", "main"],
            1,
            "error: RPC failed; HTTP 524 curl 22 The requested URL returned error: 524\nfatal: the remote end hung up unexpectedly\n",
            None,
        );
        match cloudflare {
            CoreError::GitNetworkTransfer(e) => {
                assert_eq!(e.kind, "timeout_408");
                assert_eq!(e.status_code, Some(524));
                assert!(e.is_timeout());
            }
            other => panic!("expected GitNetworkTransfer, got {other:?}"),
        }

        let curl28 = classify_git_error(
            &["push", "origin", "main"],
            1,
            "error: RPC failed; curl 28 Operation timed out after 300000 milliseconds\nfatal: the remote end hung up unexpectedly\n",
            None,
        );
        match curl28 {
            CoreError::GitNetworkTransfer(e) => {
                assert_eq!(e.kind, "timeout_408");
                assert_eq!(e.curl_code, Some(28));
                assert!(e.is_timeout());
            }
            other => panic!("expected GitNetworkTransfer, got {other:?}"),
        }

        let gateway = classify_git_error(
            &["push"],
            1,
            "error: RPC failed; HTTP 502 Bad Gateway",
            None,
        );
        match gateway {
            CoreError::GitNetworkTransfer(e) => {
                assert_eq!(e.kind, "gateway_error");
                assert_eq!(e.status_code, Some(502));
                assert!(e.is_timeout());
            }
            other => panic!("expected GitNetworkTransfer, got {other:?}"),
        }

        let partial = classify_git_error(
            &["push"],
            1,
            "error: RPC failed; curl 18 outstanding read data",
            None,
        );
        match partial {
            CoreError::GitNetworkTransfer(e) => assert_eq!(e.kind, "partial_transfer_18"),
            other => panic!("expected GitNetworkTransfer, got {other:?}"),
        }

        let fallback = classify_git_error(
            &["push"],
            1,
            "error: RPC failed; some unknown failure",
            None,
        );
        match fallback {
            CoreError::GitNetworkTransfer(e) => assert_eq!(e.kind, "connection_reset_56"),
            other => panic!("expected GitNetworkTransfer, got {other:?}"),
        }
    }

    #[test]
    fn classify_generic_push_pull_and_auth() {
        let generic_push = classify_git_error(
            &["push", "origin", "main"],
            1,
            "error: failed to push some refs (rejected)",
            None,
        );
        match generic_push {
            CoreError::PushRejected(e) => {
                assert_eq!(e.args_list, vec!["push", "origin", "main"]);
                assert_eq!(e.returncode, 1);
            }
            other => panic!("expected PushRejected, got {other:?}"),
        }

        let pull = classify_git_error(
            &["pull", "--ff-only"],
            1,
            "fatal: Not possible to fast-forward, aborting.",
            None,
        );
        match pull {
            CoreError::MergeRequired(e) => {
                assert_eq!(e.args_list, vec!["pull", "--ff-only"]);
                assert_eq!(e.stderr, "fatal: Not possible to fast-forward, aborting.");
                assert_eq!(e.returncode, 1);
            }
            other => panic!("expected MergeRequired, got {other:?}"),
        }

        let auth_failed = classify_git_error(
            &["push"],
            1,
            "fatal: Authentication failed for 'https://github.com/org/repo.git/'",
            Some("https://github.com/org/repo.git"),
        );
        match auth_failed {
            CoreError::AuthFailed(e) => {
                assert_eq!(e.host.as_deref(), Some("github.com"));
                assert_eq!(
                    e.to_string(),
                    "Authentication failed for host 'github.com'. Check account token or SSH keys."
                );
                assert!(e
                    .stderr
                    .as_deref()
                    .is_some_and(|s| s.contains("Authentication failed")));
            }
            other => panic!("expected AuthFailed, got {other:?}"),
        }

        let auth_failed_stderr_host = classify_git_error(
            &["push"],
            1,
            "fatal: unable to access 'https://GitHub.COM/org/repo.git/': The requested URL returned error: 403",
            None,
        );
        match auth_failed_stderr_host {
            CoreError::AuthFailed(e) => assert_eq!(e.host.as_deref(), Some("github.com")),
            other => panic!("expected AuthFailed, got {other:?}"),
        }

        let auth_failed_git_at = classify_git_error(
            &["fetch"],
            1,
            "Permission denied (publickey) for git@GitLab.com:org/repo.git",
            None,
        );
        match auth_failed_git_at {
            CoreError::AuthFailed(e) => assert_eq!(e.host.as_deref(), Some("gitlab.com")),
            other => panic!("expected AuthFailed, got {other:?}"),
        }

        let auth_required = classify_git_error(
            &["push"],
            1,
            "fatal: could not read Username for 'https://gitlab.com': terminal prompts disabled",
            Some("https://gitlab.com/org/repo.git"),
        );
        match auth_required {
            CoreError::AuthRequired(e) => {
                assert_eq!(e.host.as_deref(), Some("gitlab.com"));
                assert_eq!(
                    e.to_string(),
                    "Authentication credentials required for host 'gitlab.com'."
                );
                assert_eq!(
                    e.stderr.as_deref(),
                    Some("fatal: could not read Username for 'https://gitlab.com': terminal prompts disabled")
                );
            }
            other => panic!("expected AuthRequired, got {other:?}"),
        }

        let generic = classify_git_error(
            &["status"],
            7,
            "fatal: not a git repository",
            None,
        );
        match generic {
            CoreError::GitCommand(e) => {
                assert_eq!(e.args_list, vec!["status"]);
                assert_eq!(e.returncode, 7);
                assert_eq!(e.stdout, "");
                assert_eq!(e.stderr, "fatal: not a git repository");
                assert_eq!(
                    e.to_string(),
                    "git command failed (exit 7): status\n\nError output:\nfatal: not a git repository"
                );
            }
            other => panic!("expected GitCommand, got {other:?}"),
        }
    }
}
