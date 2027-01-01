# Phase 2 — Credentials (`credentials/`) → Rust, with new Windows/macOS backends

**Status:** not started. **Gated on:** Phase 1 (Storage) passing.

**Scope (verified against live repo, 2026-12-30):** `src/wrench/credentials/`, 524 lines across 5 files:

| File | Lines | Role (confirmed) |
|---|---:|---|
| `backend.py` | 21 | `CredentialBackend(ABC)` + `CredentialBackendUnavailableError` |
| `__init__.py` | 32 | package init |
| `secret_service.py` | 70 | `SecretServiceBackend` (+ Flatpak/AppImage subclasses, §1.4) |
| `signing_askpass.py` | 134 | Unix-domain socket askpass bridge for GUI passphrase fallback (VP-18, SEC-4) — read in full before porting; ported in step 7 |
| `account_router.py` | 267 | per-directory multi-account routing — **shipped, working code, not open backlog** (see below) |
| **Total** | **524 / 5 files** | |

Matches §1.1/§10.1 exactly.

**Plan gap documented (2027-01-01):** `signing_askpass.py` was listed in the file-scope table and step 1.1 said to read it, but none of steps 2–6 ported it and it was absent from the exit criteria. This was a plan oversight, not a deliberate exclusion. Step 7 and a matching exit criterion were added below; the port lives in `rust/credentials/src/signing_askpass.rs` (Unix-gated, still emitting a `python3` askpass shim during the Python/PySide6 interim — see that module's doc comment for the rationale).

## Important correction before starting this phase

1. This is **Phase 2** per §4's own numbered list, not Phase 1 (Storage is Phase 1) — §8.1's "§4 Phase 1" reference is a stale cross-reference inside the plan itself.
2. **`account_router.py` is NOT open backlog work.** `TODO.md` lists it (plus `ui/dialogs/account_rules_dialog.py`, the `account_routing_rules` table, two settings keys, and `GIT_SSH_COMMAND` env injection) as "Verified missing" for `VP-8` Steps 1–2, dated 2026-12-29/30. Re-checked directly against the live repo: **all five exist and are wired together end-to-end** — `account_router.py` is a complete 267-line implementation (`AccountRoute` dataclass, full CRUD, `resolve_account_for_repo`, `route_env_for_repo`), the dialog is imported from `main_window.py` and `settings_pages.py`, the table is in `schema.sql` (line 50), both settings keys are in `settings_defaults.py`, and `route_env_for_repo()`'s `GIT_SSH_COMMAND` value is merged into the environment from `core/write_ops.py:85`. **Port `account_router.py` as existing, working functionality to preserve exactly — not as a backlog item to design from scratch.**
3. The actual still-open backlog item relevant to this subsystem is **`VP-15`** (`portal_secret.py` — XDG Secret Portal + ephemeral memory-only mode) — confirmed still genuinely missing in this pass. This is the real opportunity to fold new backlog work into this phase (§9.3/§8.1 — `oo7` already covers the Secret Portal case, so `VP-15`'s scope is largely subsumed by doing the Rust port correctly).

## Why this phase matters for cross-platform (§5/§8.1/§9.3)

No Windows or macOS credential backend exists today (§1.7) — this is the phase where "maintain cross-platform compatibility" turns into real new capability rather than a rewrite of something that already worked.

## Rust design (from §8.1 and §9.3)

- **Linux**: `oo7` crate. Auto-detects Flatpak (XDG Secret Portal, `org.freedesktop.portal.Secret`) vs. unsandboxed (`org.freedesktop.secrets` over D-Bus). Backed by GNOME Keyring (GNOME/Cinnamon/XFCE/COSMIC) or KWallet (KDE Plasma — implements both Secret Service and Secret Portal).
  - **Must handle gracefully**: Hyprland/Sway/Niri and other minimal tiling setups often don't auto-start a keyring daemon. Catch the `Err` from `oo7::Keyring::new().await` and fall back to session-only/in-memory storage or a friendly notice — never panic.
  - No extra Flatpak `finish-args` needed for the Secret portal.
- **Windows/macOS**: `keyring` crate (`keyring-rs`) with `windows-native` and `apple-native` features, giving one `Entry` API over Windows Credential Manager and macOS Keychain respectively.
- **Resulting pattern (§9.3)**: `#[cfg(target_os = "linux")]` → `oo7`, else → `keyring`, behind one `trait CredentialBackend` — the direct Rust successor to today's `CredentialBackend(ABC)`.

## Step-by-step

### 1. Read before porting
1.1. Read `signing_askpass.py` (134 lines) in full — not detailed in the migration plan; confirm whether it's a GPG/SSH askpass helper invoked as a subprocess callback before designing its Rust equivalent.
1.2. Read `account_router.py` in full (confirm `is_multi_account_routing_enabled` and the settings-registry integration) — it's being ported as working code, not redesigned.
1.3. Confirm `CredentialBackendUnavailableError`'s current call sites (`grep -rn "CredentialBackendUnavailableError"`) so the Rust error type preserves the same handling.

### 2. Port the trait and Linux backend first
2.1. Port `backend.py`'s `CredentialBackend(ABC)` to `trait CredentialBackend`, and `CredentialBackendUnavailableError` to a matching Rust error type.
2.2. Port `secret_service.py`'s `SecretServiceBackend` (+ Flatpak/AppImage subclasses) to the `oo7`-backed implementation. This is the one platform Wrench ships on today — get it exactly right before adding new platforms.
2.3. Implement and test the "no keyring daemon running" fallback path explicitly — check first whether today's `secretstorage`-based code has any existing handling for this to preserve, or whether this is genuinely new robustness being added.

### 3. Add the new platforms
3.1. Windows backend via `keyring`'s `windows-native` feature.
3.2. macOS backend via `keyring`'s `apple-native` feature.
3.3. Wire both behind the `#[cfg(target_os = ...)]` dispatch from §9.3, behind the same trait.

### 4. Port `account_router.py` (as existing functionality, not new design)
4.1. Port `AccountRoute` (frozen dataclass) to an equivalent Rust struct.
4.2. Port the CRUD functions against the already-ported `account_routing_rules` table (confirm Phase 1 ported this table before starting here).
4.3. Port `resolve_account_for_repo`'s longest-prefix-match logic **exactly**, including the existing boundary-check fix (`target == prefix or target.startswith(prefix + os.sep)`) — the code's own comment explains this fixed a real bug (`/tmp/work` incorrectly matching a rule for `/tmp/workshop`). Do not regress this in translation.
4.4. Port `route_env_for_repo`'s env-var construction (`GIT_SSH_COMMAND`, `GIT_AUTHOR_NAME`/`EMAIL`, `GIT_COMMITTER_NAME`/`EMAIL`), including the `.pub`-suffix-stripping logic for SSH key paths (also an existing, deliberate fix — OpenSSH rejects a `.pub` file as an identity file).
4.5. Flag the cross-phase dependency explicitly: `core/write_ops.py:85` (`env.update(account_router.route_env_for_repo(...))`) must be preserved with equivalent behavior once `core/` is ported in Phase 3.

### 5. Fold in VP-15 while here
5.1. Since `oo7` already transparently handles the Secret Portal case, confirm whether `VP-15` can be marked done once this phase ships, rather than building a separate, now-redundant module first.

### 6. Expose and test
6.1. Expose via PyO3 as an interim step, same pattern as Phase 1.
6.2. Test matrix: Linux unsandboxed (D-Bus Secret Service), Linux Flatpak (Secret Portal), Linux minimal/no-keyring-daemon (fallback path), Windows (Credential Manager), macOS (Keychain) — five distinct environments.

### 7. Port `signing_askpass.py` (gap closure, 2027-01-01)
7.1. Port `signing_askpass.py` to `rust/credentials/src/signing_askpass.rs` (Unix-gated in `lib.rs`, since the bridge is Unix-domain-socket based): preserve the ephemeral 0o700 temp dir / 0o600 socket and 0o700 helper permissions, the listener thread's bounded-shutdown lifecycle, the returned env bindings (`GIT_ASKPASS`, `SSH_ASKPASS`, `SSH_ASKPASS_REQUIRE=force`), and the caller-supplied prompt callback (as a `Fn(String) -> String + Send + Sync + 'static` closure).
7.2. Keep the generated askpass helper as a Python shim during the Python/PySide6 interim (system `python3` is guaranteed on the host and in the Flatpak runtime; a companion Rust helper binary would need packaging/install entries and a changed env/argument contract — see the module doc comment). Test lifecycle, permissions, cleanup, and an end-to-end helper round-trip.

## Exit criteria
- [ ] `CredentialBackend` trait + Linux (`oo7`) implementation passes parity testing, including the no-daemon fallback.
- [x] Windows and macOS backends exist (compile-gated correctly per-target via `cargo tree`, confirmed no cross-contamination with the Linux `oo7` path). **Actual exercise on real hardware DEFERRED to v2.0 (user decision, 2027-01-01):** no CI runner for either exists yet (§1.7), and no clean way to approximate one was found — Windows via Wine would only test against Wine's Credential Manager emulation, not real Windows Credential Manager (weak signal); macOS has no viable container/VM path at all (Apple's license terms restrict running macOS outside genuine Apple hardware). Revisit once a real Windows/macOS CI runner or physical hardware is available.
- [ ] `account_router.py`'s full behavior (routing resolution, env-var construction, both documented bug-fix behaviors) is preserved exactly.
- [ ] `signing_askpass.py`'s full behavior (permissions, env bindings, prompt-callback passphrase round-trip, clean stop/cleanup) is preserved in `rust/credentials/src/signing_askpass.rs` and tested end-to-end.
- [ ] `TODO.md`'s `VP-8` entry is confirmed resolved/removable, and `VP-15` is confirmed covered or explicitly re-scoped.

---
Previous: `phase-1-storage.md` · Next: `phase-3-core-git-engine.md`
