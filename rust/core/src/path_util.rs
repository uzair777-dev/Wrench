//! Internal non-strict path resolution helper resembling Python's
//! `Path.resolve()` (`os.path.realpath(..., strict=False)`) used by
//! `backup.py` and `discovery.py`.
//!
//! Not a port of `paths.py` — that file's XDG/platform logic is Step 2.2 and
//! will get its own `paths.rs` module.

use std::collections::VecDeque;
use std::ffi::OsString;
use std::io;
use std::path::{Component, Path, PathBuf};

enum Segment {
    Parent,
    Normal(OsString),
}

fn push_segments(path: &Path, queue: &mut VecDeque<Segment>) {
    for component in path.components() {
        match component {
            Component::Prefix(_) | Component::RootDir | Component::CurDir => {}
            Component::ParentDir => queue.push_back(Segment::Parent),
            Component::Normal(name) => queue.push_back(Segment::Normal(name.to_os_string())),
        }
    }
}

fn root_path() -> PathBuf {
    PathBuf::from(std::path::MAIN_SEPARATOR.to_string())
}

/// Resolve `path` to an absolute path, following symlinks for components that
/// exist and lexically normalizing `..`/`.` for components that do not (the
/// same non-strict behavior as Python 3.15 `Path.resolve()`).
pub(crate) fn resolve_path(path: &Path) -> io::Result<PathBuf> {
    let mut resolved = if path.is_absolute() {
        root_path()
    } else {
        std::env::current_dir()?
    };

    let mut queue = VecDeque::new();
    push_segments(path, &mut queue);

    let mut symlink_hops = 0usize;
    while let Some(segment) = queue.pop_front() {
        match segment {
            Segment::Parent => {
                resolved.pop();
            }
            Segment::Normal(name) => {
                let candidate = resolved.join(&name);
                match std::fs::symlink_metadata(&candidate) {
                    Ok(meta) if meta.file_type().is_symlink() => {
                        symlink_hops += 1;
                        if symlink_hops > 40 {
                            return Err(io::Error::new(
                                io::ErrorKind::Other,
                                "Too many levels of symbolic links",
                            ));
                        }
                        let target = std::fs::read_link(&candidate)?;
                        if target.is_absolute() {
                            resolved = root_path();
                        }
                        let mut target_queue = VecDeque::new();
                        push_segments(&target, &mut target_queue);
                        while let Some(target_segment) = target_queue.pop_back() {
                            queue.push_front(target_segment);
                        }
                    }
                    _ => {
                        resolved = candidate;
                    }
                }
            }
        }
    }

    Ok(resolved)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::test_support::TempDir;

    #[test]
    fn resolves_existing_path_to_canonical_form() {
        let tmp = TempDir::new("path-util-existing");
        let nested = tmp.path().join("a").join("b");
        std::fs::create_dir_all(&nested).unwrap();

        let resolved = resolve_path(&nested.join("..").join("b")).unwrap();
        assert_eq!(resolved, std::fs::canonicalize(&nested).unwrap());
    }

    #[test]
    fn normalizes_nonexistent_tail_lexically() {
        let tmp = TempDir::new("path-util-missing");
        let root = std::fs::canonicalize(tmp.path()).unwrap();

        let resolved = resolve_path(&root.join("missing").join("..").join("out.bundle")).unwrap();
        assert_eq!(resolved, root.join("out.bundle"));
    }

    #[cfg(unix)]
    #[test]
    fn follows_symlinks_in_existing_prefix() {
        let tmp = TempDir::new("path-util-symlink");
        let real = tmp.path().join("real");
        let link = tmp.path().join("link");
        std::fs::create_dir_all(&real).unwrap();
        std::os::unix::fs::symlink(&real, &link).unwrap();

        let resolved = resolve_path(&link.join("new-file")).unwrap();
        assert_eq!(
            resolved,
            std::fs::canonicalize(&real).unwrap().join("new-file")
        );
    }
}
