//! Port of `src/wrench/core/read_diff_parse.py` (Phase 3 Step 3.3).
//!
//! Unified-diff parsing helpers for read operations. `patch_to_diff` and
//! `parse_git_unified_diff` mirror `_patch_to_diff` and
//! `_parse_git_unified_diff` exactly, including binary markers, line/byte
//! display caps, `\ No newline at end of file` handling, and the
//! comma-grouped truncation message.

use std::sync::OnceLock;

use git2::{DiffDelta, DiffFlags, Patch};
use regex::Regex;

use crate::models::{Diff, DiffLine, Hunk};

/// Python's `_HUNK_HDR_RE`:
/// `^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@`.
pub fn hunk_hdr_regex() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| {
        Regex::new(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
            .expect("valid hunk header regex")
    })
}

/// Format a non-negative integer with the same comma grouping as Python's
/// `f"{value:,}"` (used in `truncated_reason`).
fn format_with_commas(value: i64) -> String {
    let digits = value.to_string();
    let (sign, digits) = match digits.strip_prefix('-') {
        Some(rest) => ("-", rest),
        None => ("", digits.as_str()),
    };
    let mut out = String::with_capacity(digits.len() + digits.len() / 3 + sign.len());
    out.push_str(sign);
    for (idx, ch) in digits.chars().enumerate() {
        if idx > 0 && (digits.len() - idx) % 3 == 0 {
            out.push(',');
        }
        out.push(ch);
    }
    out
}

fn empty_diff(path: &str, is_binary: bool) -> Diff {
    Diff {
        path: path.to_string(),
        is_binary,
        hunks: Vec::new(),
        is_truncated: false,
        total_lines: 0,
        truncated_reason: None,
    }
}

/// Matches pygit2's `patch.delta.is_binary or bool(delta.flags & _BINARY_DIFF_FLAG)`.
fn delta_is_binary(delta: &DiffDelta<'_>) -> bool {
    delta.flags().contains(DiffFlags::BINARY)
        || delta.new_file().is_binary()
        || delta.old_file().is_binary()
}

/// Convert a libgit2 Patch into [`Diff`], enforcing optional line/byte caps
/// early (port of `_patch_to_diff`).
pub fn patch_to_diff(
    patch: &Patch<'_>,
    target_path: &str,
    max_lines: Option<usize>,
    max_bytes: Option<usize>,
) -> Diff {
    let delta = patch.delta();
    if delta_is_binary(&delta) {
        return empty_diff(target_path, true);
    }

    let max_lines = max_lines.map(|v| v as i64);
    let max_bytes = max_bytes.map(|v| v as i64);

    let mut hunks: Vec<Hunk> = Vec::new();
    let mut collected_lines: i64 = 0;
    let mut collected_bytes: i64 = 0;
    let mut total_lines: i64 = 0;
    let mut truncated = false;

    for i in 0..patch.num_hunks() {
        let Ok((hunk, hunk_line_count)) = patch.hunk(i) else {
            continue;
        };
        total_lines += hunk_line_count as i64;
        if truncated {
            continue;
        }

        let mut lines: Vec<DiffLine> = Vec::new();
        for j in 0..hunk_line_count {
            if (max_lines.is_some_and(|limit| collected_lines >= limit))
                || (max_bytes.is_some_and(|limit| collected_bytes >= limit))
            {
                truncated = true;
                break;
            }
            let Ok(line) = patch.line_in_hunk(i, j) else {
                continue;
            };
            // pygit2 leaves trailing '\n' on line.content — strip ONLY '\n'
            // so '\r' survives.
            let raw_content = String::from_utf8_lossy(line.content());
            let content = raw_content.trim_end_matches('\n').to_string();
            lines.push(DiffLine {
                content,
                origin: line.origin().to_string(),
                old_lineno: line.old_lineno().map(|n| n as i64),
                new_lineno: line.new_lineno().map(|n| n as i64),
            });
            collected_lines += 1;
            collected_bytes += lines.last().unwrap().content.as_bytes().len() as i64;
        }

        if !lines.is_empty() {
            hunks.push(Hunk {
                id: format!("hunk-{i}"),
                old_start: hunk.old_start() as i64,
                old_count: hunk.old_lines() as i64,
                new_start: hunk.new_start() as i64,
                new_count: hunk.new_lines() as i64,
                lines,
            });
        }
    }

    if truncated {
        return Diff {
            path: target_path.to_string(),
            is_binary: false,
            hunks,
            is_truncated: true,
            total_lines,
            truncated_reason: Some(format!(
                "Showing first {} of {} lines (diff exceeded display cap)",
                format_with_commas(collected_lines),
                format_with_commas(total_lines)
            )),
        };
    }

    Diff {
        path: target_path.to_string(),
        is_binary: false,
        hunks,
        is_truncated: false,
        total_lines,
        truncated_reason: None,
    }
}

fn flush_hunk(
    hunks: &mut Vec<Hunk>,
    cur_lines: &mut Option<Vec<DiffLine>>,
    cur_hunk_idx: usize,
    cur_old_start: i64,
    cur_old_count: i64,
    cur_new_start: i64,
    cur_new_count: i64,
) {
    if let Some(lines) = cur_lines.take() {
        if !lines.is_empty() {
            hunks.push(Hunk {
                id: format!("hunk-{cur_hunk_idx}"),
                old_start: cur_old_start,
                old_count: cur_old_count,
                new_start: cur_new_start,
                new_count: cur_new_count,
                lines,
            });
        }
    }
}

/// Parse `git diff` unified output into [`Diff`], honoring caps and binary
/// markers (port of `_parse_git_unified_diff`).
pub fn parse_git_unified_diff(
    raw_text: &str,
    target_path: &str,
    max_lines: Option<usize>,
    max_bytes: Option<usize>,
) -> Diff {
    let max_lines = max_lines.map(|v| v as i64);
    let max_bytes = max_bytes.map(|v| v as i64);

    let mut hunks: Vec<Hunk> = Vec::new();
    let mut collected_lines: i64 = 0;
    let mut collected_bytes: i64 = 0;
    let mut total_lines: i64 = 0;
    let mut truncated = false;

    let mut cur_hunk_idx: usize = 0;
    let mut cur_old_start: i64 = 0;
    let mut cur_old_count: i64 = 0;
    let mut cur_new_start: i64 = 0;
    let mut cur_new_count: i64 = 0;
    let mut cur_old_no: i64 = 0;
    let mut cur_new_no: i64 = 0;
    let mut old_rem: i64 = 0;
    let mut new_rem: i64 = 0;
    let mut cur_lines: Option<Vec<DiffLine>> = None;

    let mut lines: Vec<&str> = raw_text.split('\n').collect();
    if lines.last() == Some(&"") {
        lines.pop();
    }

    for line in lines {
        let in_hunk = old_rem > 0 || new_rem > 0;
        if !in_hunk {
            if (line.starts_with("Binary files ") && line.ends_with(" differ"))
                || line == "GIT binary patch"
            {
                return empty_diff(target_path, true);
            }

            if let Some(caps) = hunk_hdr_regex().captures(line) {
                flush_hunk(
                    &mut hunks,
                    &mut cur_lines,
                    cur_hunk_idx,
                    cur_old_start,
                    cur_old_count,
                    cur_new_start,
                    cur_new_count,
                );
                // Unified diff omits ",1" on 1-line hunks (`@@ -5 +5,2 @@`).
                cur_old_start = caps
                    .get(1)
                    .and_then(|m| m.as_str().parse::<i64>().ok())
                    .unwrap_or(0);
                cur_old_count = caps
                    .get(2)
                    .and_then(|m| m.as_str().parse::<i64>().ok())
                    .unwrap_or(1);
                cur_new_start = caps
                    .get(3)
                    .and_then(|m| m.as_str().parse::<i64>().ok())
                    .unwrap_or(0);
                cur_new_count = caps
                    .get(4)
                    .and_then(|m| m.as_str().parse::<i64>().ok())
                    .unwrap_or(1);
                cur_old_no = cur_old_start;
                cur_new_no = cur_new_start;
                old_rem = cur_old_count;
                new_rem = cur_new_count;
                cur_lines = if truncated { None } else { Some(Vec::new()) };
                cur_hunk_idx = hunks.len();
            }
            continue;
        }

        // Git's no-newline marker is metadata only; DO NOT burn hunk line budget.
        if line == r"\ No newline at end of file" {
            continue;
        }

        let mut chars = line.chars();
        let origin_char = chars.next();
        let origin = origin_char.map(|c| c.to_string()).unwrap_or_default();
        let content = chars.as_str().to_string();

        let (old_no, new_no): (Option<i64>, Option<i64>) = match origin_char {
            Some(' ') if old_rem > 0 && new_rem > 0 => {
                let old_no = cur_old_no;
                let new_no = cur_new_no;
                cur_old_no += 1;
                cur_new_no += 1;
                old_rem -= 1;
                new_rem -= 1;
                (Some(old_no), Some(new_no))
            }
            Some('+') if new_rem > 0 => {
                let new_no = cur_new_no;
                cur_new_no += 1;
                new_rem -= 1;
                (None, Some(new_no))
            }
            Some('-') if old_rem > 0 => {
                let old_no = cur_old_no;
                cur_old_no += 1;
                old_rem -= 1;
                (Some(old_no), None)
            }
            _ => continue,
        };

        total_lines += 1;
        if truncated || cur_lines.is_none() {
            continue;
        }

        if (max_lines.is_some_and(|limit| collected_lines >= limit))
            || (max_bytes.is_some_and(|limit| collected_bytes >= limit))
        {
            truncated = true;
            flush_hunk(
                &mut hunks,
                &mut cur_lines,
                cur_hunk_idx,
                cur_old_start,
                cur_old_count,
                cur_new_start,
                cur_new_count,
            );
            continue;
        }

        let content_len = content.as_bytes().len() as i64;
        cur_lines.as_mut().unwrap().push(DiffLine {
            content,
            origin,
            old_lineno: old_no,
            new_lineno: new_no,
        });
        collected_lines += 1;
        collected_bytes += content_len;
    }

    flush_hunk(
        &mut hunks,
        &mut cur_lines,
        cur_hunk_idx,
        cur_old_start,
        cur_old_count,
        cur_new_start,
        cur_new_count,
    );

    if truncated {
        return Diff {
            path: target_path.to_string(),
            is_binary: false,
            hunks,
            is_truncated: true,
            total_lines,
            truncated_reason: Some(format!(
                "Showing first {} of {} lines (diff exceeded display cap)",
                format_with_commas(collected_lines),
                format_with_commas(total_lines)
            )),
        };
    }

    Diff {
        path: target_path.to_string(),
        is_binary: false,
        hunks,
        is_truncated: false,
        total_lines,
        truncated_reason: None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parse_unified_diff_handles_hunks_and_line_numbers() {
        let raw = "diff --git a/f b/f\n--- a/f\n+++ b/f\n@@ -1,2 +1,3 @@\n line1\n-line2\n+line2new\n+line3\n";
        let diff = parse_git_unified_diff(raw, "f", None, None);
        assert!(!diff.is_binary);
        assert!(!diff.is_truncated);
        assert_eq!(diff.path, "f");
        assert_eq!(diff.total_lines, 4);
        assert_eq!(diff.hunks.len(), 1);
        let hunk = &diff.hunks[0];
        assert_eq!(hunk.id, "hunk-0");
        assert_eq!(hunk.old_start, 1);
        assert_eq!(hunk.old_count, 2);
        assert_eq!(hunk.new_start, 1);
        assert_eq!(hunk.new_count, 3);
        assert_eq!(hunk.lines.len(), 4);
        assert_eq!(hunk.lines[0].origin, " ");
        assert_eq!(hunk.lines[0].old_lineno, Some(1));
        assert_eq!(hunk.lines[0].new_lineno, Some(1));
        assert_eq!(hunk.lines[1].origin, "-");
        assert_eq!(hunk.lines[1].old_lineno, Some(2));
        assert_eq!(hunk.lines[1].new_lineno, None);
        assert_eq!(hunk.lines[2].origin, "+");
        assert_eq!(hunk.lines[2].old_lineno, None);
        assert_eq!(hunk.lines[2].new_lineno, Some(2));
        assert_eq!(hunk.lines[3].content, "line3");
    }

    #[test]
    fn parse_unified_diff_omitted_counts_default_to_one() {
        let raw = "@@ -5 +5,2 @@\n-old\n+new\n+extra\n";
        let diff = parse_git_unified_diff(raw, "f", None, None);
        let hunk = &diff.hunks[0];
        assert_eq!(hunk.old_start, 5);
        assert_eq!(hunk.old_count, 1);
        assert_eq!(hunk.new_start, 5);
        assert_eq!(hunk.new_count, 2);
        assert_eq!(hunk.lines.len(), 3);
        assert_eq!(diff.total_lines, 3);
    }

    #[test]
    fn parse_unified_diff_multiple_hunks_and_fake_headers_inside_hunk() {
        // Header counts must exactly match the hunk's actual content lines: the
        // real implementation (faithfully ported from Python's
        // `_parse_git_unified_diff`, same `old_rem/new_rem`-gated detection,
        // same rationale: a content line that merely starts with "@@ " must
        // not hijack the parser) only looks for a new "@@ " header once the
        // previous hunk's declared old/new counts are fully consumed. An
        // under-declared count here would make the real
        // "@@ -10,1 +10,1 @@" header below get swallowed as more hunk-0
        // content instead of starting hunk 1 - so the counts below are exact.
        let raw = "@@ -1,2 +1,2 @@\n @@ not a header\n-a\n+b\n@@ -10,1 +10,1 @@\n-c\n+d\n";
        let diff = parse_git_unified_diff(raw, "f", None, None);
        assert_eq!(diff.hunks.len(), 2);
        assert_eq!(diff.hunks[0].id, "hunk-0");
        assert_eq!(diff.hunks[1].id, "hunk-1");
        assert_eq!(diff.hunks[0].lines[0].content, "@@ not a header");
        assert_eq!(diff.hunks[1].old_start, 10);
        assert_eq!(diff.hunks[1].lines[0].content, "c");
        assert_eq!(diff.total_lines, 5);
    }

    #[test]
    fn parse_unified_diff_no_newline_marker_is_not_counted() {
        let raw = "@@ -1 +1 @@\n-old\n\\ No newline at end of file\n+new\n\\ No newline at end of file\n";
        let diff = parse_git_unified_diff(raw, "f", None, None);
        assert_eq!(diff.hunks[0].lines.len(), 2);
        assert_eq!(diff.total_lines, 2);
    }

    #[test]
    fn parse_unified_diff_detects_binary_markers() {
        let raw_1 = "diff --git a/a.png b/a.png\nBinary files a/a.png and b/a.png differ\n";
        let d1 = parse_git_unified_diff(raw_1, "a.png", None, None);
        assert!(d1.is_binary);
        assert!(d1.hunks.is_empty());
        let raw_2 = "diff --git a/a.bin b/a.bin\nGIT binary patch\nliteral 1\n";
        let d2 = parse_git_unified_diff(raw_2, "a.bin", None, None);
        assert!(d2.is_binary);
        assert!(d2.hunks.is_empty());
    }

    #[test]
    fn parse_unified_diff_truncates_at_max_lines_and_max_bytes() {
        let raw = "@@ -1,3 +1,3 @@\n-a\n-b\n-c\n+1\n+2\n+3\n";
        let capped = parse_git_unified_diff(raw, "f", Some(2), None);
        assert!(capped.is_truncated);
        assert_eq!(capped.hunks.len(), 1);
        assert_eq!(capped.hunks[0].lines.len(), 2);
        assert_eq!(capped.total_lines, 6);
        assert_eq!(
            capped.truncated_reason.as_deref(),
            Some("Showing first 2 of 6 lines (diff exceeded display cap)")
        );

        let by_bytes = parse_git_unified_diff(raw, "f", None, Some(0));
        assert!(by_bytes.is_truncated);
        assert_eq!(by_bytes.hunks.len(), 0);
        assert_eq!(
            by_bytes.truncated_reason.as_deref(),
            Some("Showing first 0 of 6 lines (diff exceeded display cap)")
        );
    }

    #[test]
    fn parse_unified_diff_truncation_reason_uses_comma_grouping() {
        let mut raw = String::from("@@ -1,600 +1,600 @@\n");
        for i in 0..600 {
            raw.push_str(&format!("-old{i}\n"));
            raw.push_str(&format!("+new{i}\n"));
        }
        let capped = parse_git_unified_diff(&raw, "f", Some(100), None);
        assert!(capped.is_truncated);
        assert_eq!(capped.total_lines, 1200);
        assert_eq!(
            capped.truncated_reason.as_deref(),
            Some("Showing first 100 of 1,200 lines (diff exceeded display cap)")
        );
    }

    #[test]
    fn patch_to_diff_reads_libgit2_patch_content() {
        let patch = Patch::from_buffers(
            b"one\ntwo\nthree\n",
            Some(std::path::Path::new("f")),
            b"one\ntwo changed\nthree\n",
            Some(std::path::Path::new("f")),
            None,
        )
        .unwrap();
        let diff = patch_to_diff(&patch, "f", None, None);
        assert!(!diff.is_binary);
        assert_eq!(diff.path, "f");
        assert_eq!(diff.hunks.len(), 1);
        assert!(diff
            .hunks[0]
            .lines
            .iter()
            .any(|l| l.origin == "+" && l.content == "two changed"));
        // Content should not include trailing newlines.
        assert!(diff
            .hunks
            .iter()
            .flat_map(|h| h.lines.iter())
            .all(|l| !l.content.ends_with('\n')));

        let binary_patch = Patch::from_buffers(
            &[],
            Some(std::path::Path::new("bin")),
            &[0u8, 1, 2, 3, 0, 4],
            Some(std::path::Path::new("bin")),
            None,
        )
        .unwrap();
        let bdiff = patch_to_diff(&binary_patch, "bin", None, None);
        assert!(bdiff.is_binary);
        assert!(bdiff.hunks.is_empty());
    }

    #[test]
    fn format_with_commas_matches_python_grouping() {
        assert_eq!(format_with_commas(0), "0");
        assert_eq!(format_with_commas(999), "999");
        assert_eq!(format_with_commas(1000), "1,000");
        assert_eq!(format_with_commas(1200), "1,200");
        assert_eq!(format_with_commas(1234567), "1,234,567");
    }
}
