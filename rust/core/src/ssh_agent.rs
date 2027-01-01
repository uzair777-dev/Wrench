//! Port of `src/wrench/core/ssh_agent.py` (FR-11.3): isolates
//! `$SSH_AUTH_SOCK` access and propagates the agent socket to child
//! processes.
//!
//! Platform behavior:
//! - Linux/BSD/other Unix: faithful, literal port of the Python original —
//!   reads `$SSH_AUTH_SOCK` directly (including preserving an empty value as
//!   `Some("")`, exactly like `os.environ.get`). This is the only path
//!   exercised and tested on the Linux host.
//! - macOS (`#[cfg(target_os = "macos")]`): NEW functionality beyond the
//!   Python original. Uses a non-empty `$SSH_AUTH_SOCK` when present and
//!   otherwise asks launchd for its managed socket via
//!   `launchctl getenv SSH_AUTH_SOCK` (verifying the returned socket path
//!   exists).
//! - Windows (`#[cfg(target_os = "windows")]`): NEW functionality beyond the
//!   Python original. Uses a non-empty `$SSH_AUTH_SOCK` when present and
//!   otherwise probes the standard Win32-OpenSSH agent named pipe
//!   `\\.\pipe\openssh-ssh-agent`.
//!
//! IMPORTANT: the macOS and Windows branches are best-effort implementations
//! written against the known platform conventions. They have NOT been built,
//! run, or validated on this Linux host (no rustup target standard libraries
//! are available, the same constraint as Phase 2's keyring-based Windows/macOS
//! credential backends). They have syntax/API-level confidence only — do not
//! treat Windows or macOS support as confirmed working until exercised on
//! those hosts.

use std::collections::HashMap;

/// Linux/BSD/other-Unix behavior: faithful, literal `$SSH_AUTH_SOCK` read.
#[cfg(not(any(target_os = "windows", target_os = "macos")))]
pub fn get_ssh_auth_socket() -> Option<String> {
    std::env::var_os("SSH_AUTH_SOCK").map(|value| value.to_string_lossy().into_owned())
}

/// macOS: `$SSH_AUTH_SOCK` if non-empty, otherwise launchd's managed socket.
///
/// NEW functionality beyond the Python original; unexercised/unvalidated on
/// this host (see module docs).
#[cfg(target_os = "macos")]
pub fn get_ssh_auth_socket() -> Option<String> {
    non_empty_env_socket().or_else(discover_launchd_ssh_auth_socket)
}

/// Discover the SSH agent socket managed by macOS launchd.
///
/// NEW functionality beyond the Python original; unexercised/unvalidated on
/// this host (see module docs).
#[cfg(target_os = "macos")]
pub fn discover_launchd_ssh_auth_socket() -> Option<String> {
    let output = std::process::Command::new("launchctl")
        .args(["getenv", "SSH_AUTH_SOCK"])
        .output()
        .ok()?;
    if !output.status.success() {
        return None;
    }
    launchctl_socket_from_output(&output.stdout, |path| {
        std::path::Path::new(path).exists()
    })
}

/// Windows: `$SSH_AUTH_SOCK` if non-empty, otherwise the Win32-OpenSSH agent
/// named pipe.
///
/// NEW functionality beyond the Python original; unexercised/unvalidated on
/// this host (see module docs).
#[cfg(target_os = "windows")]
pub fn get_ssh_auth_socket() -> Option<String> {
    non_empty_env_socket().or(discover_windows_ssh_agent_pipe)
}

/// Standard Win32-OpenSSH SSH agent named pipe (`\\.\pipe\openssh-ssh-agent`),
/// also exposed by some Pageant-compatible agents.
#[cfg(any(test, target_os = "windows"))]
pub const WINDOWS_DEFAULT_SSH_AGENT_PIPE: &str = r"\\.\pipe\openssh-ssh-agent";

/// Discover the standard Windows SSH agent named pipe if it exists.
///
/// NEW functionality beyond the Python original; unexercised/unvalidated on
/// this host (see module docs).
#[cfg(target_os = "windows")]
pub fn discover_windows_ssh_agent_pipe() -> Option<String> {
    windows_socket_from_pipe(WINDOWS_DEFAULT_SSH_AGENT_PIPE, |pipe| {
        std::fs::metadata(pipe).is_ok()
    })
}

/// Propagate SSH agent socket to child process environment if configured.
pub fn configure_ssh_env(env: &mut HashMap<String, String>) {
    match get_ssh_auth_socket() {
        Some(sock) if !sock.is_empty() => {
            env.insert("SSH_AUTH_SOCK".to_string(), sock);
        }
        _ => {
            env.remove("SSH_AUTH_SOCK");
        }
    }
}

#[cfg(any(test, target_os = "macos", target_os = "windows"))]
fn non_empty_socket(value: Option<String>) -> Option<String> {
    value.filter(|sock| !sock.is_empty())
}

#[cfg(any(target_os = "macos", target_os = "windows"))]
fn non_empty_env_socket() -> Option<String> {
    let value =
        std::env::var_os("SSH_AUTH_SOCK").map(|value| value.to_string_lossy().into_owned());
    non_empty_socket(value)
}

/// Parse `launchctl getenv SSH_AUTH_SOCK` output, accepting only a non-empty
/// trimmed path that `path_exists` confirms.
#[cfg(any(test, target_os = "macos"))]
fn launchctl_socket_from_output<F>(stdout: &[u8], path_exists: F) -> Option<String>
where
    F: Fn(&str) -> bool,
{
    let text = String::from_utf8_lossy(stdout);
    let sock = text.trim();
    if sock.is_empty() || !path_exists(sock) {
        return None;
    }
    Some(sock.to_string())
}

/// Return the named pipe path only when `pipe_exists` reports that the pipe is
/// present.
#[cfg(any(test, target_os = "windows"))]
fn windows_socket_from_pipe<F>(pipe: &str, pipe_exists: F) -> Option<String>
where
    F: Fn(&str) -> bool,
{
    if pipe_exists(pipe) {
        Some(pipe.to_string())
    } else {
        None
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::ffi::OsString;
    use std::sync::Mutex;

    static ENV_LOCK: Mutex<()> = Mutex::new(());

    struct EnvVarGuard {
        key: &'static str,
        previous: Option<OsString>,
    }

    impl EnvVarGuard {
        fn set(key: &'static str, value: Option<&str>) -> Self {
            let previous = std::env::var_os(key);
            match value {
                Some(value) => std::env::set_var(key, value),
                None => std::env::remove_var(key),
            }
            Self { key, previous }
        }
    }

    impl Drop for EnvVarGuard {
        fn drop(&mut self) {
            match &self.previous {
                Some(value) => std::env::set_var(self.key, value),
                None => std::env::remove_var(self.key),
            }
        }
    }

    fn lock_env() -> std::sync::MutexGuard<'static, ()> {
        ENV_LOCK
            .lock()
            .unwrap_or_else(|poisoned| poisoned.into_inner())
    }

    #[cfg(not(any(target_os = "windows", target_os = "macos")))]
    #[test]
    fn get_ssh_auth_socket_reads_env_var() {
        let _guard = lock_env();
        let _env = EnvVarGuard::set("SSH_AUTH_SOCK", Some("/tmp/ssh-agent.sock"));
        assert_eq!(
            get_ssh_auth_socket(),
            Some("/tmp/ssh-agent.sock".to_string())
        );
    }

    #[cfg(not(any(target_os = "windows", target_os = "macos")))]
    #[test]
    fn get_ssh_auth_socket_returns_none_when_unset() {
        let _guard = lock_env();
        let _env = EnvVarGuard::set("SSH_AUTH_SOCK", None);
        assert_eq!(get_ssh_auth_socket(), None);
    }

    #[cfg(not(any(target_os = "windows", target_os = "macos")))]
    #[test]
    fn get_ssh_auth_socket_preserves_empty_value_like_python() {
        let _guard = lock_env();
        let _env = EnvVarGuard::set("SSH_AUTH_SOCK", Some(""));
        assert_eq!(get_ssh_auth_socket(), Some(String::new()));
    }

    #[test]
    fn configure_ssh_env_sets_and_overrides_socket() {
        let _guard = lock_env();
        let _env = EnvVarGuard::set("SSH_AUTH_SOCK", Some("/run/user/1000/ssh"));
        let mut env = HashMap::from([
            ("SSH_AUTH_SOCK".to_string(), "/old/socket".to_string()),
            ("OTHER".to_string(), "keep".to_string()),
        ]);
        configure_ssh_env(&mut env);
        assert_eq!(
            env.get("SSH_AUTH_SOCK").map(String::as_str),
            Some("/run/user/1000/ssh")
        );
        assert_eq!(env.get("OTHER").map(String::as_str), Some("keep"));
    }

    #[cfg(not(any(target_os = "windows", target_os = "macos")))]
    #[test]
    fn configure_ssh_env_removes_socket_when_env_unset() {
        let _guard = lock_env();
        let _env = EnvVarGuard::set("SSH_AUTH_SOCK", None);
        let mut env = HashMap::from([
            ("SSH_AUTH_SOCK".to_string(), "/stale/socket".to_string()),
            ("OTHER".to_string(), "keep".to_string()),
        ]);
        configure_ssh_env(&mut env);
        assert!(!env.contains_key("SSH_AUTH_SOCK"));
        assert_eq!(env.get("OTHER").map(String::as_str), Some("keep"));
    }

    #[cfg(not(any(target_os = "windows", target_os = "macos")))]
    #[test]
    fn configure_ssh_env_treats_empty_socket_as_unset() {
        let _guard = lock_env();
        let _env = EnvVarGuard::set("SSH_AUTH_SOCK", Some(""));
        let mut env = HashMap::from([(
            "SSH_AUTH_SOCK".to_string(),
            "/stale/socket".to_string(),
        )]);
        configure_ssh_env(&mut env);
        assert!(!env.contains_key("SSH_AUTH_SOCK"));
    }

    #[test]
    fn non_empty_socket_filters_empty_values() {
        assert_eq!(non_empty_socket(None), None);
        assert_eq!(non_empty_socket(Some(String::new())), None);
        assert_eq!(
            non_empty_socket(Some("/tmp/sock".to_string())),
            Some("/tmp/sock".to_string())
        );
    }

    #[test]
    fn launchctl_socket_parser_trims_and_requires_existing_path() {
        let stdout = b"/private/tmp/com.apple.launchd.abc/Listeners\n";
        assert_eq!(
            launchctl_socket_from_output(stdout, |path| path
                == "/private/tmp/com.apple.launchd.abc/Listeners"),
            Some("/private/tmp/com.apple.launchd.abc/Listeners".to_string())
        );
        assert_eq!(launchctl_socket_from_output(stdout, |_| false), None);
        assert_eq!(launchctl_socket_from_output(b"  \n", |_| true), None);
        assert_eq!(launchctl_socket_from_output(b"", |_| true), None);
    }

    #[test]
    fn windows_pipe_selection_requires_existing_pipe() {
        assert_eq!(
            WINDOWS_DEFAULT_SSH_AGENT_PIPE,
            r"\\.\pipe\openssh-ssh-agent"
        );
        assert_eq!(
            windows_socket_from_pipe(WINDOWS_DEFAULT_SSH_AGENT_PIPE, |_| true),
            Some(r"\\.\pipe\openssh-ssh-agent".to_string())
        );
        assert_eq!(
            windows_socket_from_pipe(WINDOWS_DEFAULT_SSH_AGENT_PIPE, |_| false),
            None
        );
    }
}
