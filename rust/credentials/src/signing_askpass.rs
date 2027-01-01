//! Unix-domain socket askpass bridge for GUI passphrase fallback (VP-18, SEC-4).
//!
//! Rust port of `src/wrench/credentials/signing_askpass.py`. `git` and `ssh`
//! cannot invoke a GUI directly when a signing key needs a passphrase, so this
//! module creates an ephemeral, private Unix-domain socket and a small stdio
//! helper that `GIT_ASKPASS`/`SSH_ASKPASS` point at. Each askpass invocation
//! connects to the socket, sends the prompt, and receives the passphrase from
//! the caller-supplied `prompt_callback`.
//!
//! # Helper implementation decision
//!
//! The generated helper is still a small Python script (`#!/usr/bin/env
//! python3`), matching the behavior of the Python implementation. This is a
//! deliberate transitional choice, not a line-by-line accident:
//!
//! * Wrench's runtime is still Python/PySide6 until Phase 6, so `python3` is
//!   guaranteed to be present both on the host and in the Flatpak runtime
//!   (`org.kde.Sdk` ships `/usr/bin/python3`), while the app still depends on
//!   Python anyway. Using `/usr/bin/env` also avoids baking a build-time
//!   interpreter path into the script.
//! * The alternatives are worse during this interim PyO3-exposure era. A
//!   shell/`socat` one-liner adds a non-guaranteed external dependency
//!   (`socat` is not part of the Flatpak runtime). A companion compiled Rust
//!   helper binary is the cleanest long-term replacement, but it requires a
//!   second workspace binary target, packaging/install entries in the Flatpak
//!   manifest and Python distribution, and either a per-bridge socket-path
//!   argument contract or an extra socket-path environment variable — the
//!   latter would change the returned env map beyond the
//!   `GIT_ASKPASS`/`SSH_ASKPASS`/`SSH_ASKPASS_REQUIRE` contract callers
//!   expect. That should be done when the UI ports to Rust and the helper
//!   binary can be installed alongside the app; until then the Python shim
//!   keeps the on-disk contract and behavior identical to the Python code.
//!
//! # Listener threading decision
//!
//! The listener runs on a plain OS thread using a synchronous, non-blocking
//! `UnixListener` polled every 25 ms while a stop flag is unset. Python's
//! `socket.settimeout(1.0)` gives `accept()` a 1 s wakeup so `stop()` can
//! cleanly end the daemon thread; Rust's std `UnixListener` has no
//! `accept()` timeout, and pulling in a tokio runtime (or `libc::poll`) just
//! for this short-lived helper would add a dependency/runtime mismatch to a
//! crate whose async surface is limited to the credential backend. Polling
//! gives the same bounded-shutdown semantics (actually faster than the 1 s
//! timeout) while keeping the port on std only. `stop()` clears the flag,
//! joins the thread, then removes the temp directory.
//!
//! The bridge is Unix-only (`#[cfg(unix)]` in `lib.rs`): the protocol and the
//! askpass integration are built around Unix-domain sockets.

use std::collections::HashMap;
use std::fs::{self, DirBuilder, Permissions};
use std::io::{self, ErrorKind, Read, Write};
use std::os::unix::ffi::OsStrExt;
use std::os::unix::fs::{DirBuilderExt, PermissionsExt};
use std::os::unix::net::{UnixListener, UnixStream};
use std::panic::AssertUnwindSafe;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::Arc;
use std::thread::{self, JoinHandle};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

const TEMP_DIR_PREFIX: &str = "wrench-askpass-";
const SOCKET_FILE_NAME: &str = "askpass.sock";
const HELPER_FILE_NAME: &str = "askpass_client.py";
const ACCEPT_POLL_INTERVAL: Duration = Duration::from_millis(25);

type PromptCallback = dyn Fn(String) -> String + Send + Sync + 'static;

/// Manages an ephemeral Unix-domain socket bridge to prompt the GUI for key
/// passphrases.
///
/// Mirrors `SigningAskpassBridge` in `signing_askpass.py`. The prompt callback
/// is stored behind an `Arc` with `Fn(String) -> String + Send + Sync`
/// bounds, so both the PyO3 wrapper and a future Rust UI can supply their own
/// prompt-handling logic (e.g. main-thread marshalling inside the closure).
pub struct SigningAskpassBridge {
    prompt_callback: Arc<PromptCallback>,
    temp_dir: Option<PathBuf>,
    socket_path: Option<PathBuf>,
    running: Arc<AtomicBool>,
    thread: Option<JoinHandle<()>>,
}

impl SigningAskpassBridge {
    /// Create a bridge that will invoke `prompt_callback` with each askpass
    /// prompt and return the passphrase to send back to the helper.
    pub fn new<F>(prompt_callback: F) -> Self
    where
        F: Fn(String) -> String + Send + Sync + 'static,
    {
        Self {
            prompt_callback: Arc::new(prompt_callback),
            temp_dir: None,
            socket_path: None,
            running: Arc::new(AtomicBool::new(false)),
            thread: None,
        }
    }

    /// Path to the currently active Unix-domain socket, if the bridge is
    /// started. Mirrors reading `_socket_path` in the Python tests.
    pub fn socket_path(&self) -> Option<&Path> {
        self.socket_path.as_deref()
    }

    /// Start the askpass socket listener and return the environment variable
    /// bindings to apply to `git`/`ssh` subprocesses.
    ///
    /// Returns `ErrorKind::AlreadyExists` if the bridge is already running.
    pub fn start(&mut self) -> io::Result<HashMap<String, String>> {
        if self.thread.is_some() || self.running.load(Ordering::Acquire) {
            return Err(io::Error::new(
                ErrorKind::AlreadyExists,
                "SigningAskpassBridge is already running",
            ));
        }

        // SEC-4: Temporary directory with mode 0o700. Restrict the parent
        // directory before binding the socket so sibling local users cannot
        // race the path or touch the signing passphrase.
        let temp_dir = create_private_temp_dir()?;
        match self.start_in(&temp_dir) {
            Ok(env) => {
                self.temp_dir = Some(temp_dir);
                Ok(env)
            }
            Err(err) => {
                self.running.store(false, Ordering::Release);
                let _ = fs::remove_dir_all(&temp_dir);
                Err(err)
            }
        }
    }

    fn start_in(&mut self, temp_dir: &Path) -> io::Result<HashMap<String, String>> {
        let socket_path = temp_dir.join(SOCKET_FILE_NAME);
        let listener = UnixListener::bind(&socket_path)?;
        // SEC-4: Socket file permissions mode 0o600.
        set_mode(&socket_path, 0o600)?;
        listener.set_nonblocking(true)?;

        // GIT_ASKPASS/SSH_ASKPASS won't accept a socket, so emit a stdio shim.
        // The socket path is embedded as a Python bytes literal, so spaces,
        // quotes, and non-UTF-8 path bytes cannot break the prompt.
        let helper_path = temp_dir.join(HELPER_FILE_NAME);
        fs::write(&helper_path, helper_script(&socket_path))?;
        set_mode(&helper_path, 0o700)?;

        self.running.store(true, Ordering::Release);
        let callback = Arc::clone(&self.prompt_callback);
        let running = Arc::clone(&self.running);
        let spawn_result = thread::Builder::new()
            .name("wrench-askpass-listener".to_owned())
            .spawn(move || listen_loop(listener, callback, running));

        match spawn_result {
            Ok(handle) => {
                self.thread = Some(handle);
                self.socket_path = Some(socket_path);
            }
            Err(err) => {
                self.running.store(false, Ordering::Release);
                return Err(err);
            }
        }

        let helper = helper_path.to_string_lossy().into_owned();
        let mut env = HashMap::new();
        env.insert("GIT_ASKPASS".to_owned(), helper.clone());
        env.insert("SSH_ASKPASS".to_owned(), helper);
        // OpenSSH ignores SSH_ASKPASS unless DISPLAY and no-TTY align; force
        // it unconditionally so ssh signing actually hits our GUI bridge.
        env.insert("SSH_ASKPASS_REQUIRE".to_owned(), "force".to_owned());
        Ok(env)
    }

    /// Stop the socket listener and clean up temporary files.
    pub fn stop(&mut self) {
        self.running.store(false, Ordering::Release);
        if let Some(handle) = self.thread.take() {
            let _ = handle.join();
        }
        self.socket_path = None;

        if let Some(temp_dir) = self.temp_dir.take() {
            let _ = fs::remove_dir_all(temp_dir);
        }
    }
}

impl Drop for SigningAskpassBridge {
    fn drop(&mut self) {
        self.stop();
    }
}

fn create_private_temp_dir() -> io::Result<PathBuf> {
    static COUNTER: AtomicU64 = AtomicU64::new(0);
    let base = std::env::temp_dir();
    let pid = std::process::id();

    for _ in 0..100 {
        let counter = COUNTER.fetch_add(1, Ordering::Relaxed);
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|duration| duration.as_nanos())
            .unwrap_or(0);
        let path = base.join(format!(
            "{TEMP_DIR_PREFIX}{pid}-{nanos:x}-{counter:x}"
        ));
        match DirBuilder::new().mode(0o700).create(&path) {
            Ok(()) => {
                // Explicit chmod so a restrictive umask cannot leave the
                // directory narrower (and to match Python's os.chmod).
                set_mode(&path, 0o700)?;
                return Ok(path);
            }
            Err(err) if err.kind() == ErrorKind::AlreadyExists => continue,
            Err(err) => return Err(err),
        }
    }

    Err(io::Error::new(
        ErrorKind::AlreadyExists,
        "could not create a unique temporary directory for the askpass bridge",
    ))
}

fn set_mode(path: &Path, mode: u32) -> io::Result<()> {
    fs::set_permissions(path, Permissions::from_mode(mode))
}

fn helper_script(socket_path: &Path) -> String {
    format!(
        "#!/usr/bin/env python3\n\
         import socket\n\
         import sys\n\
         \n\
         sock_path = {socket_path}\n\
         prompt = sys.argv[1] if len(sys.argv) > 1 else \"\"\n\
         \n\
         try:\n\
         \x20   s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)\n\
         \x20   s.connect(sock_path)\n\
         \x20   s.sendall(prompt.encode(\"utf-8\") + b\"\\n\")\n\
         \x20   response = b\"\"\n\
         \x20   while True:\n\
         \x20       chunk = s.recv(4096)\n\
         \x20       if not chunk:\n\
         \x20           break\n\
         \x20       response += chunk\n\
         \x20   s.close()\n\
         \x20   sys.stdout.write(response.decode(\"utf-8\").strip())\n\
         \x20   sys.stdout.flush()\n\
         except Exception:\n\
         \x20   sys.exit(1)\n",
        socket_path = python_bytes_literal(socket_path),
    )
}

/// Encode an arbitrary Unix path as a Python `bytes` literal.
fn python_bytes_literal(path: &Path) -> String {
    let bytes = path.as_os_str().as_bytes();
    let mut literal = String::from("b\"");
    for &byte in bytes {
        match byte {
            b'\\' => literal.push_str("\\\\"),
            b'"' => literal.push_str("\\\""),
            b'\n' => literal.push_str("\\n"),
            b'\r' => literal.push_str("\\r"),
            b'\t' => literal.push_str("\\t"),
            0x20..=0x7e => literal.push(byte as char),
            _ => literal.push_str(&format!("\\x{byte:02x}")),
        }
    }
    literal.push('"');
    literal
}

fn listen_loop(
    listener: UnixListener,
    callback: Arc<PromptCallback>,
    running: Arc<AtomicBool>,
) {
    while running.load(Ordering::Acquire) {
        match listener.accept() {
            Ok((stream, _)) => {
                if let Err(err) = serve_connection(stream, callback.as_ref()) {
                    log::debug!("Askpass transaction error: {err}");
                }
            }
            Err(err) if err.kind() == ErrorKind::WouldBlock => {
                thread::sleep(ACCEPT_POLL_INTERVAL);
            }
            Err(err) if err.kind() == ErrorKind::Interrupted => continue,
            Err(_) => break,
        }
    }
}

fn serve_connection(
    mut stream: UnixStream,
    callback: &(dyn Fn(String) -> String + Send + Sync),
) -> io::Result<()> {
    // Accepted streams do not inherit the listener's non-blocking flag on
    // Linux/BSD, but be explicit so the read loop blocks like Python's.
    stream.set_nonblocking(false)?;

    let mut data = Vec::new();
    let mut buf = [0u8; 1024];
    loop {
        match stream.read(&mut buf) {
            Ok(0) => break,
            Ok(n) => {
                data.extend_from_slice(&buf[..n]);
                if data.contains(&b'\n') {
                    break;
                }
            }
            Err(err) if err.kind() == ErrorKind::Interrupted => continue,
            Err(err) => return Err(err),
        }
    }

    let prompt = String::from_utf8_lossy(&data).trim().to_owned();
    let passphrase = match std::panic::catch_unwind(AssertUnwindSafe(|| callback(prompt))) {
        Ok(value) => value,
        Err(_) => {
            log::debug!("Askpass prompt callback panicked");
            return Ok(());
        }
    };

    stream.write_all(passphrase.as_bytes())?;
    stream.write_all(b"\n")?;
    stream.flush()
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::process::Command;
    use std::sync::Mutex;

    fn mode_bits(path: &Path) -> u32 {
        fs::metadata(path).unwrap().permissions().mode() & 0o777
    }

    #[test]
    fn lifecycle_sets_env_permissions_and_cleans_up() {
        let mut bridge = SigningAskpassBridge::new(|_| "secret123".to_owned());
        let env = bridge.start().expect("bridge should start");
        assert_eq!(env.len(), 3);
        assert_eq!(env["GIT_ASKPASS"], env["SSH_ASKPASS"]);
        assert_eq!(env["SSH_ASKPASS_REQUIRE"], "force");

        let helper_path = PathBuf::from(&env["GIT_ASKPASS"]);
        assert!(helper_path.exists());
        let temp_dir = helper_path.parent().unwrap().to_path_buf();
        let socket_path = bridge
            .socket_path()
            .expect("socket path should be exposed")
            .to_path_buf();

        // SEC-4 filesystem permissions: directory 0o700, script 0o700,
        // socket 0o600.
        assert_eq!(mode_bits(&temp_dir), 0o700);
        assert_eq!(mode_bits(&helper_path), 0o700);
        assert_eq!(mode_bits(&socket_path), 0o600);

        bridge.stop();
        assert!(!temp_dir.exists());
        assert!(!helper_path.exists());
        assert!(!socket_path.exists());
        assert!(bridge.socket_path().is_none());

        // The bridge can be restarted after stop().
        assert!(bridge.start().is_ok());
        bridge.stop();
    }

    #[test]
    fn helper_round_trips_prompt_and_passphrase_end_to_end() {
        let prompts = Arc::new(Mutex::new(Vec::<String>::new()));
        let recorded = Arc::clone(&prompts);
        let mut bridge = SigningAskpassBridge::new(move |prompt| {
            recorded.lock().unwrap().push(prompt);
            "p@ss phrase".to_owned()
        });
        let env = bridge.start().expect("bridge should start");

        // Invoke the generated helper exactly as git/ssh would: executable
        // path from GIT_ASKPASS with the prompt as argv[1].
        let output = Command::new(&env["GIT_ASKPASS"])
            .arg("Enter passphrase for key '/tmp/wrench-test-key':")
            .output()
            .expect("generated askpass helper should run");
        assert!(
            output.status.success(),
            "helper exited with {:?}; stderr: {}",
            output.status.code(),
            String::from_utf8_lossy(&output.stderr)
        );
        assert_eq!(String::from_utf8_lossy(&output.stdout), "p@ss phrase");

        let seen = prompts.lock().unwrap();
        assert_eq!(
            seen.as_slice(),
            ["Enter passphrase for key '/tmp/wrench-test-key':"]
        );

        drop(seen);
        bridge.stop();
    }
}
