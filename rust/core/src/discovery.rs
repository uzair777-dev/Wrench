//! Port of `src/wrench/core/discovery.py` (FR-1.12): multi-repository
//! directory discovery.
//!
//! Walks a picked folder to identify local Git repositories (both standard
//! directories and `.git`-file worktrees).
//!
//! Safety & non-goals:
//! - Bare repositories are a documented non-goal (no `.git` marker).
//! - Symlinks are NEVER followed to guarantee termination on circular links.
//! - Pruning occurs immediately at repository boundaries, preventing
//!   submodule walks.

use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};

use crate::path_util::resolve_path;

/// Scans `root` up to `max_depth` levels deep for Git repositories.
///
/// `max_depth` corresponds to Python's `max_depth` (default 3); callers pass
/// the value explicitly in Rust. `cancel_event` mirrors the optional
/// `threading.Event` (checked via [`AtomicBool::load`]), and `on_progress`
/// receives the running count of found repositories.
///
/// Returns a sorted list of resolved paths for every discovered repository.
pub fn discover_repos(
    root: &Path,
    max_depth: usize,
    cancel_event: Option<&AtomicBool>,
    mut on_progress: Option<&mut dyn FnMut(usize)>,
) -> Vec<PathBuf> {
    let root_path = match resolve_path(root) {
        Ok(path) => path,
        Err(_) => return Vec::new(),
    };
    if !root_path.exists() || !root_path.is_dir() {
        return Vec::new();
    }

    let mut found = std::collections::HashSet::new();
    walk(
        &root_path,
        0,
        max_depth,
        cancel_event,
        &mut found,
        &mut on_progress,
    );

    let mut results: Vec<PathBuf> = found.into_iter().collect();
    // Rust PathBuf ordering compares path components, matching Python Path
    // ordering (`sorted(found)` in the original).
    results.sort();
    results
}

fn walk(
    current: &Path,
    depth: usize,
    max_depth: usize,
    cancel_event: Option<&AtomicBool>,
    found: &mut std::collections::HashSet<PathBuf>,
    on_progress: &mut Option<&mut dyn FnMut(usize)>,
) {
    if cancel_event.is_some_and(|evt| evt.load(Ordering::SeqCst)) {
        return;
    }

    // Matches os.walk(..., onerror=...): directories that cannot be scanned
    // are skipped without aborting the whole walk.
    let entries = match std::fs::read_dir(current) {
        Ok(entries) => entries,
        Err(_) => return,
    };

    // Repository marker: `.git` directory or `.git` file (worktrees).
    if current.join(".git").exists() {
        let resolved = resolve_path(current).unwrap_or_else(|_| current.to_path_buf());
        found.insert(resolved);
        // Prune immediately: never descend inside a repository root.
        if let Some(callback) = on_progress.as_mut() {
            callback(found.len());
        }
        return;
    }

    if depth >= max_depth {
        return;
    }

    let mut child_dirs = Vec::new();
    for entry in entries.flatten() {
        let path = entry.path();
        // `path.is_dir()` follows symlinks like Python's Path.is_dir(), then
        // symlink directories are excluded explicitly (os.walk followlinks=False
        // plus the original's explicit `not (current / d).is_symlink()`).
        if !path.is_dir() || path.is_symlink() {
            continue;
        }
        let name = entry.file_name();
        let name = name.to_string_lossy();
        if name.starts_with('.') {
            continue;
        }
        child_dirs.push(path);
    }

    for child in child_dirs {
        walk(
            &child,
            depth + 1,
            max_depth,
            cancel_event,
            found,
            on_progress,
        );
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::test_support::TempDir;
    use std::collections::HashSet;
    use std::path::PathBuf;

    fn make_marker_repo(path: &Path, marker_is_file: bool) {
        std::fs::create_dir_all(path).unwrap();
        let marker = path.join(".git");
        if marker_is_file {
            std::fs::write(&marker, "gitdir: /fake/path/.git/worktrees/wt1\n").unwrap();
        } else {
            std::fs::create_dir_all(&marker).unwrap();
        }
    }

    struct Forest {
        root: PathBuf,
        valid: HashSet<PathBuf>,
        deep: PathBuf,
        hidden: PathBuf,
        submodule: PathBuf,
    }

    fn make_repo_forest(tmp: &TempDir) -> Forest {
        let root = tmp.path().join("forest");
        std::fs::create_dir_all(&root).unwrap();

        // 1. Standard top-level repo (depth 1)
        let r1 = root.join("repo1");
        make_marker_repo(&r1, false);

        // 2. Nested repo inside one-level container (depth 2)
        let nested = root.join("nested");
        std::fs::create_dir_all(&nested).unwrap();
        let r2 = nested.join("repo2");
        make_marker_repo(&r2, false);

        // 3. Worktree repo with a .git FILE (depth 1)
        let wt = root.join("worktree1");
        make_marker_repo(&wt, true);

        // 4. Deep repo beyond default depth cap (depth 4)
        let deep = root.join("d1").join("d2").join("d3").join("repo_deep");
        make_marker_repo(&deep, false);

        // 4b. Repo exactly at depth 3 boundary (should be discovered)
        let boundary = root.join("d1").join("d2").join("repo_at_boundary");
        make_marker_repo(&boundary, false);

        // 5. Hidden directory repo
        let hidden = root.join(".hidden_repo");
        make_marker_repo(&hidden, false);

        // 6. Repo containing a submodule directory (pruned with parent)
        let parent = root.join("parent_with_sub");
        make_marker_repo(&parent, false);
        let submodule = parent.join("submodule_repo");
        make_marker_repo(&submodule, true);

        // 7. Symlink loop: link pointing to root
        #[cfg(unix)]
        {
            let _ = std::os::unix::fs::symlink(&root, root.join("link_to_forest"));
        }

        // 8. Unreadable directory (skipped)
        let unreadable = root.join("unreadable_dir");
        std::fs::create_dir_all(&unreadable).unwrap();
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            let _ = std::fs::set_permissions(&unreadable, std::fs::Permissions::from_mode(0o000));
        }

        let canonical = |p: &Path| std::fs::canonicalize(p).unwrap();
        let valid: HashSet<PathBuf> = [r1, r2, wt, boundary, parent]
            .iter()
            .map(|p| canonical(p))
            .collect();

        Forest {
            root,
            valid,
            deep: canonical(&deep),
            hidden: canonical(&hidden),
            submodule: canonical(&submodule),
        }
    }

    #[test]
    fn discovers_valid_repositories_and_prunes_expected_paths() {
        let tmp = TempDir::new("discovery-forest");
        let forest = make_repo_forest(&tmp);

        let results = discover_repos(&forest.root, 3, None, None);
        let result_paths: HashSet<PathBuf> = results.iter().cloned().collect();

        assert!(
            forest.valid.is_subset(&result_paths),
            "missing expected: {:?}",
            forest.valid.difference(&result_paths)
        );
        assert!(!result_paths.contains(&forest.deep));
        assert!(!result_paths.contains(&forest.hidden));
        assert!(!result_paths.contains(&forest.submodule));
        assert_eq!(results, {
            let mut sorted = results.clone();
            sorted.sort();
            sorted
        });

        // Restore permissions so TempDir cleanup can traverse normally.
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            let _ = std::fs::set_permissions(
                forest.root.join("unreadable_dir"),
                std::fs::Permissions::from_mode(0o755),
            );
        }
    }

    #[test]
    fn cancellation_prevents_discovery() {
        let tmp = TempDir::new("discovery-cancel");
        let forest = make_repo_forest(&tmp);
        let cancel = AtomicBool::new(true);
        let results = discover_repos(&forest.root, 3, Some(&cancel), None);
        assert!(results.is_empty());

        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            let _ = std::fs::set_permissions(
                forest.root.join("unreadable_dir"),
                std::fs::Permissions::from_mode(0o755),
            );
        }
    }

    #[test]
    fn progress_callback_receives_running_found_count() {
        let tmp = TempDir::new("discovery-progress");
        let forest = make_repo_forest(&tmp);

        let mut counts = Vec::new();
        let results = discover_repos(&forest.root, 3, None, Some(&mut |count| counts.push(count)));

        assert_eq!(counts.len(), results.len());
        assert_eq!(counts, (1..=results.len()).collect::<Vec<_>>());

        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            let _ = std::fs::set_permissions(
                forest.root.join("unreadable_dir"),
                std::fs::Permissions::from_mode(0o755),
            );
        }
    }

    #[test]
    fn invalid_or_missing_root_returns_empty() {
        let tmp = TempDir::new("discovery-invalid-root");
        assert!(discover_repos(&tmp.path().join("non_existent"), 3, None, None).is_empty());

        let dummy_file = tmp.path().join("file.txt");
        std::fs::write(&dummy_file, "hello").unwrap();
        assert!(discover_repos(&dummy_file, 3, None, None).is_empty());
    }

    #[test]
    fn single_repo_root_is_discovered() {
        let tmp = TempDir::new("discovery-single");
        let repo_dir = tmp.path().join("single_repo");
        make_marker_repo(&repo_dir, false);

        let results = discover_repos(&repo_dir, 3, None, None);
        assert_eq!(results, vec![std::fs::canonicalize(&repo_dir).unwrap()]);
    }

    #[test]
    fn max_depth_zero_only_checks_root_itself() {
        let tmp = TempDir::new("discovery-depth-zero");
        let root = tmp.path().join("root");
        std::fs::create_dir_all(&root).unwrap();
        let child = root.join("child_repo");
        make_marker_repo(&child, false);

        assert!(discover_repos(&root, 0, None, None).is_empty());
        // Root itself as a repo is still detected before the depth prune.
        make_marker_repo(&root, false);
        let results = discover_repos(&root, 0, None, None);
        assert_eq!(results, vec![std::fs::canonicalize(&root).unwrap()]);
    }
}
