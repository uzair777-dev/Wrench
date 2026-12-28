# Wrench v2 Implementation Plan (v0.9 — Competitive Powerhouse Edition: 11-Forge Ecosystem \[Codeberg, Azure Repos, Radicle, Gerrit, SourceHut, Tangled\], Phased Pipeline, Diff Virtualization & Zero-Shortcut Security Edition)

**Scope source:** [srs.md](https://github.com/uzair777-dev/Wrench/blob/master/dev/planning/srs.md) v0.9 §3 rows marked **D (v2)** (`FR-1.13`–`1.18`, `FR-2.4`–`2.10`, `FR-3.4`–`3.9`, `FR-4.5`, `FR-5.10`–`5.13`, `FR-6.3`–`6.4`, `FR-7.4`, `FR-8.3`–`8.12`, `FR-9.1`–`9.5`, `FR-10.5`–`10.6`, `FR-11.3`, `FR-12.1`, `FR-12.4`, and `NFR-5`) and [ui-planning.md](https://github.com/uzair777-dev/Wrench/blob/master/dev/planning/ui-planning.md) v0.9 (§1–§8).

**Purpose of this edition:** This document is engineered so that **any developer or automated coding model (including smaller / lower-tier models)** can execute every phase from `VP-0` through `VP-26` mechanically, step-by-step, without making architectural guesses, missing [ui-planning.md](https://github.com/uzair777-dev/Wrench/blob/master/dev/planning/ui-planning.md) widget specifications, forgetting user configurability, or skipping component-specific performance/memory optimizations.

## 0\. Mandatory Execution Protocol for Coding Models (Read Before Writing Any Code)

Every executor (human or AI model) MUST obey the following 11 numbered rules verbatim, PLUS section 0.F (Repo Reality Addendum) and `dev/REPO_MAP_CORE.md`, which override every other section wherever they disagree. **Do not improvise, do not skip steps, and do not invent your own architecture:**

1. **Strict Phase Sequence (`VP-0` \-\> `VP-1` \-\> ... \-\> `VP-23`):** Never start Phase `VP-N` until Phase `VP-(N-1)`'s completion gates and acceptance checks pass 100%. `VP-0` MUST be completed first because every phase `VP-1`..`VP-26` registers its settings keys into `VP-0`'s `SettingsRegistry` and reuses `VP-0`'s UI infrastructure (`UndoToastWidget`, `LazyTabContainer`, `SettingsDialog`).  
2. **Mandatory `ui-planning.md` Cross-Check Before Writing Any UI Code:**  
   - Every phase below includes a **`Mandatory UI Spec & Optimization Reference`** block pointing to exact sections and step numbers in [ui-planning.md](https://github.com/uzair777-dev/Wrench/blob/master/dev/planning/ui-planning.md) (e.g. `ui-planning.md §6.11, §8 Step 26`).  
   - In `Step 0` of every phase, you MUST open and read the cited `ui-planning.md` sections and implement the exact widget layouts, keyboard shortcuts, `⚙` jump-to-setting header buttons, and `CliCommandPreviewBar` footers specified there.  
3. **Mandatory Component-Specific Optimizations (`ui-planning.md §5.5 OPT-1..OPT-6`):**  
   - Every phase below contains a **`Mandatory Optimizations Reminder for Lower-Tier Models`** block. You MUST implement every optimization listed in that block:  
     - **`OPT-1` (Lazy Page & Tab Instantiation):** Never instantiate unselected `SettingsDialog` category pages or hidden workspace tabs (`HistoryTab`, `PRListTab`, `IssueListTab`) at startup; construct them via factory callables only on first selection.  
     - **`OPT-2` (`150ms` Debounced Auto-Save):** Preferences auto-save without a Save button. Continuous inputs (`QSpinBox`, `QLineEdit`) MUST debounce writes through a `150ms` single-shot `QTimer` so rapid typing/spinning writes to SQLite only once.  
     - **`OPT-3` (Delta-Only Settings Snapshot & Undo/Redo Stack):** Whenever `SettingsRegistry.set(key, new_val, repo_path)` changes a setting, insert **only that single changed key's delta** `(repo_path, key, old_value_json, new_value_json)` into the 100-row ring buffer table `settings_undo_log` so `Ctrl+Z` / `Ctrl+Y` and the Settings History popover can revert mistakes with zero table-copy overhead.  
     - **`OPT-4` (SQLite `WAL` Mode & Batched Transactions):** Enable `PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;` on `wrench.db` and batch multi-row writes with `executemany()`.  
     - **`OPT-5` (Bounded `5000`\-Line Ring-Buffer & `50ms` Batch Flush for Log Drawers):** Streaming output drawers (`HookOutputDrawer`, `CILogDrawer`, `ActivityLog`) MUST set `setMaximumBlockCount(5000)` and buffer incoming stdout lines into `50ms` `QTimer` flush ticks so verbose scripts never freeze the GUI thread.  
     - **`OPT-6` (Monotonic Worker Generation Tokens):** Every async UI query (`DiffWidget`, `CommitGraphWidget`, `BlameViewerDialog`, `PRReviewOverlay`) MUST attach an incrementing `request_id: int` and discard worker results if `request_id != self._latest_request_id`.
     - **`OPT-9` (Zero-Latency Modal Single-Key Chord Dispatch — `FR-2.11`):** `MainWindow` installs a lightweight `ChordDispatcher` (`src/wrench/ui/widgets/chord_dispatcher.py`) routing single-key Vim/Lazygit chords (`j`, `k`, `[`, `]`, `s`, `u`, `Space`, `d`, `c`, `a`, `/`, `x`) in `< 1 ms` whenever no text-input widget has focus and `shortcuts.vim_mode_enabled` is `True`.
     - **`OPT-10` (In-Memory `git merge-tree --write-tree` Conflict Prediction & Atomic Op-Log Undo — `FR-3.11`, `FR-8.15`):** Pre-merge/rebase conflict checks use `git merge-tree --write-tree <base> <target>` (`< 15 ms`, zero disk/index mutation, 128-entry OID-pair LRU cache), and mutating Git operations record atomic rows in `op_log_entries` for 1-click `Ctrl+Alt+Z` undo.  
4. **Zero-Impact Feature Toggle Rule ("We Do Not Forget the User"):**  
   - Every single feature in Wrench (both existing v1 features retrofitted in `VP-0` and new v2 features in `VP-1`..`VP-26`) MUST have its exact `SettingSpec` entries registered in `src/wrench/storage/settings_registry.py`.  
   - Every backend method for an optional feature MUST check `if not self.settings.get_bool("<key>", repo_path=repo_path): return <safe_empty_default>` on its very first line so that a disabled feature consumes **zero CPU, disk I/O, subprocesses, or network calls**.  
   - Every UI widget, tab, toolbar button, sidebar section, badge, or context-menu item for a toggleable feature MUST connect to `self.settings.setting_changed.connect(self._on_setting_changed)` and call `widget.setVisible(self.settings.get_bool("<key>", repo_path=self.repo_path))` so toggling a setting off in Preferences (`Ctrl+,`) hides the UI immediately without requiring an app restart.  
5. **Strict 3-Tier Layering (`ARCHITECTURE.md` §1.2):**  
   - `src/wrench/ui/**` MUST NEVER import `pygit2`, `subprocess`, `sqlite3`, or `httpx`. UI widgets may only call `src/wrench/core/engine.py`, `src/wrench/forge/registry.py`, and `src/wrench/storage/settings_registry.py`.  
6. **Pre-Operation Safety Snapshot & Global Undo Toast Rule (`ARCHITECTURE.md` §1.4, `ui-planning.md §1.4`):**  
   - Every destructive or history-rewriting method in `core/engine.py` (`reset`, `rebase`, `cherry_pick`, `revert`, `stash_drop`, `bisect_reset`, `am`, `restack`) MUST call `self.snapshots.maybe_create_safety_snapshot(repo_path, operation_name)` before invoking `write_ops`, and trigger `UndoToastWidget` (`src/wrench/ui/widgets/undo_toast.py`, `ui-planning.md §1.4`) offering a 1-click `[Undo (Ctrl+Z)]` button.  
7. **Exact File Paths & Signatures Only (`ui-planning.md §7`):** Use the exact repository file paths (`src/wrench/ui/commit_graph/graph_widget.py`, `src/wrench/ui/diff_view/diff_widget.py`, `src/wrench/ui/merge_tool/merge_dialog.py`, `src/wrench/ui/tabs/issue_list_tab.py`, `src/wrench/ui/dialogs/reflog_dialog.py`, `src/wrench/ui/snapshots_panel/__init__.py`, etc.).  
8. **No New Third-Party Pip Dependencies:** Do NOT add any new packages to `pyproject.toml`.  
9. **No Stubs, `pass`, `TODO`, or `NotImplementedError`:** Every function and UI handler must be complete.  
10. **Run Verification Gates After Every Step:** Run each step's exact `pytest` command and never weaken tests.  
11. **No Drive-By Refactoring:** Modify only the files scoped to the current step.

## 0.A Master 6-Stage Phased Delivery Pipeline & Dependency Architecture (Modeled on `implementation-plan.md`)

To ensure lower-tier coding models never lose track of dependencies across the 27 v2 phases (`VP-0` through `VP-26`), execution is organized into **6 sequential Macro Release Stages (`Stage 1`–`Stage 6`)**. No phase in `Stage K+1` may begin until the **Stage-Gate Regression Command** for `Stage K` passes 100%:

```
[STAGE 1: Foundation, Configurability & Zero-Shortcut Guardrails]
   └── VP-0 (SettingsRegistry, SQLite WAL, Delta-Only Settings Undo OPT-3, LazyTabContainer OPT-1, UndoToastWidget, test_no_shortcuts_guard.py)
         │
         ▼
[STAGE 2: Core Local History Rewriting, Worktrees, Submodules & Commit Ergonomics]
   ├── VP-1 (Multi-Commit Cherry-Pick, Revert, Sequencer Banner & Visual Reset Mode Picker + CliCommandPreviewBar)
   ├── VP-2 (Visual Interactive Rebase & GIT_SEQUENCE_EDITOR Helper)
   ├── VP-3 (Git Worktrees UI, Path Templates, Cross-Worktree Cherry-Pick, Bare-Repo Worktree Hub & Named Sessions)
   ├── VP-4 (Git Submodules Lifecycle, Dirty Badges & Fast .gitmodules Short-Circuit)
   └── VP-5 (Commit Message Templates & Cached Co-Author Pill Completer)
         │
         ▼
[STAGE 3: Multi-Forge Collaboration, 5-Stage Mirror Resolution, Combined Mirror History & Virtualized Diff Engine]
   ├── VP-6 (PR Inline Code Review Overlay, ETag Caching, 1-Click PR Checkout & 5,000-Line Ring-Buffer CILogDrawer OPT-5)
   ├── VP-7 (Lazy-Loaded IssueListTab OPT-1 & Zero-Latency SQLite # IssueCompleter OPT-4)
   ├── VP-8 (Multi-Account Directory Prefix Router & Per-Repo GIT_SSH_COMMAND Binding)
   ├── VP-9 (Custom Self-Hosted Forge Domain Mapper & SourceForge Allura Adapter)
   ├── VP-26 (Extended 6-Forge Suite: Codeberg, Azure Repos, Radicle P2P, Gerrit refs/for/, SourceHut GraphQL & Tangled ATProto)
   ├── VP-25 (5-Stage Mirror Resolution Engine OPT-7, Root-Commit Fingerprinting & Combined Multi-Hosting Mirror DAG in CommitGraphWidget)
   ├── VP-10 (Zero-Copy Virtualized DiffLineModel OPT-8, 512-Line LRU Highlighter, Split Diff Ctrl+D, Minimap, Sticky Header & External Tools)
   ├── VP-11 (Debounced Pickaxe -S/-G Search OPT-6 & Visual Reflog Time-Travel Inspector)
   └── VP-12 (Git LFS Lock Manager & .gitattributes Pattern Editor with Fast LFS Detection)
         │
         ▼
[STAGE 4: Linux Desktop Integration, Scheduled Safety Snapshots & Distro Packaging]
   ├── VP-13 (Lazy QSystemTrayIcon Manager & XDG Global Shortcuts)
   ├── VP-14 (Mtime-Deduplicated Scheduled Safety Stash Scheduler & Snapshot Restore Browser)
   └── VP-15 (XDG Secret Portal Fallback, Ephemeral Memory Mode & Arch AUR / Debian / Fedora RPM Packaging)
         │
         ▼
[STAGE 5: Monorepo Scale, Hydrated Git Hooks, GPG/SSH Signing, Visual Bisect & Stacked Branches]
   ├── VP-16 (Partial Clone --filter=blob:none, Lazy SparseCheckoutDialog, Adaptive Inotify Fallback & 100k+ Commit Graph Virtualization)
   ├── VP-17 (Startup-Cached Login-Shell PATH Hook Runner, core.hooksPath Discovery, Ring-Buffer HookOutputDrawer & --no-verify Controls)
   ├── VP-18 (GPG & SSH Commit/Tag Signing, Unix-Socket Askpass Bridge, Viewport-Batched Signature Badges & Hover X-Ray Cards)
   ├── VP-19 (Interactive git bisect Visual Wizard, O(1) Frozenset Graph Dimming & Async bisect run Script Controller)
   └── VP-20 (Stacked Branches via Native git rebase --update-refs, Squash-Merge --onto Recovery, Hunk-to-Commit Routing & Stacked PR Sync)
         │
         ▼
[STAGE 6: Code Archaeology, Granular Stash/Skip-Worktree, Power Tools & 2-Tier Progressive Help]
   ├── VP-21 (Interactive Blame Heatmap Gutter, .git-blame-ignore-revs & Context-Menu git log -L Line History Drawer)
   ├── VP-22 (Granular Stash Modes --staged/--keep-index, Explicit refs/stash@{n} Disambiguation & --skip-worktree Panel)
   ├── VP-23 (Conflict Resolution Memory git rerere Banner, format-patch/am Mailboxes & Pre-Indexed Ctrl+K Command Palette + Custom Actions)
   └── VP-24 (2-Tier Progressive Disclosure Help System: Singleton RichHelpTooltipManager, 25 Offline Topics & Searchable HelpCenterDialog F1)
```

&nbsp;

## 0.B Mandatory 8-Gate Per-Phase Execution Pipeline (No Skipping Allowed)

Every single phase (`VP-0` through `VP-26`) MUST be executed by following this exact 8-gate pipeline in order. A lower-tier model MUST NOT jump straight to writing UI code or skip security/optimization gates:

| Pipeline Gate | Gate Name | Exact Action Required Before Proceeding to Next Gate |
| :---- | :---- | :---- |
| **Gate G1** | **Repo & UI Spec Reconciliation (`Step 0`)** | Run the phase's `Step 0` inspection commands and open the cited `ui-planning.md §x.y` section and `srs.md FR-x.y` rows. Verify all existing imports and method signatures. |
| **Gate G2** | **SQLite DDL & `SettingSpec` Registration** | Add any new SQLite tables to `wrench.db` (using `CREATE TABLE IF NOT EXISTS` and parameterized queries `SEC-5`) and register all phase `SettingSpec` entries (with `parent_toggle_key` and `help_topic_id`) in `src/wrench/storage/settings_registry.py`. |
| **Gate G3** | **Core Plumbing & Security Hardening (`SEC-1`–`SEC-7`)** | Implement read operations in `src/wrench/core/read_ops.py` (or dedicated core module) and write operations in `src/wrench/core/write_ops.py` with `shell=False`, mandatory `--` path/ref delimiters (`SEC-1`), URL scheme validation (`SEC-2`), secret redaction (`SEC-3`), and pre-op safety snapshots (`maybe_create_safety_snapshot`). |
| **Gate G4** | **Zero-Impact Feature-Disable Short-Circuit** | Add `if not self.settings.get_bool("<key>", repo_path): return <empty_default>` as the **very first line** of every optional backend method, worker, and timer so disabled features consume zero CPU, I/O, or RAM (`NFR-5`). |
| **Gate G5** | **Mandatory Component Optimizations (`OPT-1`–`OPT-8`)** | Implement every optimization listed in the phase's `Mandatory Optimizations Reminder` block (lazy instantiation `OPT-1`, `150ms` debounce `OPT-2`, delta undo `OPT-3`, SQLite `WAL` `OPT-4`, `5000`\-line ring buffer `OPT-5`, `request_id` generation tokens `OPT-6`, `blake2b` mirror cache `OPT-7`, or virtualized diff array `OPT-8`). |
| **Gate G6** | **PySide6 UI Widget, `⚙` Jump & `?` Help Wiring** | Build the UI widget/dialog in `src/wrench/ui/` (never importing `pygit2`, `subprocess`, `sqlite3`, or `httpx`), connect `settings.setting_changed` for instant runtime show/hide, add the header `⚙` Settings jump button, and call `attach_help_topic(widget, "<topic_id>")`. |
| **Gate G7** | **Phase Unit & UI Pytest Gate** | Run the phase's `pytest` completion gates (`tests/core/...` and `tests/ui/...`). Fix any failures in implementation code without weakening tests. |
| **Gate G8** | **Automated Anti-Shortcut Security & Optimization Audit** | Run `pytest tests/unit/test_no_shortcuts_guard.py` (defined in `§0.C` below) to statically verify zero security shortcuts, zero layer violations, and zero stubbed functions. |

&nbsp;

## 0.C Non-Negotiable Security & Anti-Shortcut Enforcement Protocol (`SEC-1`–`SEC-7`)

**CRITICAL WARNING FOR LOWER-TIER MODELS:** You are strictly forbidden from taking shortcuts on security or performance optimizations to finish a step faster. Specifically:

1. **`SEC-1` (Git Argument Injection & Subprocess Safety):** Every `subprocess.run` / `Popen` call in `core/` MUST use `shell=False` and pass an explicit `list[str]`. Whenever passing user-controlled or remote-controlled branch names, tag names, commit refs, URLs, or file paths to `git`, you MUST validate that ref/option arguments do not start with `"-"` (unless they are hardcoded flags) and place `"--"` before file paths (`["git", "-C", repo_path, "checkout", "--", file_path]`) to prevent CVE-style `--upload-pack=` or `--output=` argument injection.  
2. **`SEC-2` (Remote/Mirror URL Scheme, `rad://` RID Validation & SSRF Guard):** `src/wrench/core/security_sanitizer.py:validate_remote_url(url, allow_local_http=False)` MUST allow only `https://`, `ssh://`, `git@<host>:<path>` SCP-style URLs, and validated `rad://z[1-9A-HJ-NP-Za-km-z]{20,60}` Radicle RIDs (`VP-26`). It MUST reject `ext::` (which executes arbitrary shell commands in Git\!), `fd::`, `file://` (unless explicitly opening a local repo), and private/loopback HTTP hosts (`127.0.0.0/8`, `169.254.169.254`, `localhost`) unless `allow_local_http=True` is explicitly enabled by the user in Settings.  
3. **`SEC-3` (Automatic Secret & Token Redaction):** Every string displayed in `HookOutputDrawer`, `CILogDrawer`, `ActivityLog`, `CliCommandPreviewBar`, or exception popups MUST pass through `redact_secrets(text: str) -> str`, which scrubs `ghp_*`, `github_pat_*`, `glpat-*`, `Bearer <token>`, and `https://user:token@host` credentials.  
4. **`SEC-4` (`0o600` Temporary File & Socket Permissions):** Every temporary file or Unix socket created by `rebase_sequencer.py` (`VP-2`) or `signing_askpass.py` (`VP-18`) MUST be created inside a directory with mode `0o700` and file mode `0o600` (`os.chmod(path, 0o600)`) so other local users on a shared Linux machine cannot read passphrases or hijack rebase todo lists.  
5. **`SEC-5` (100% Parameterized SQLite Queries):** Every SQL query in `src/wrench/storage/` MUST use `?` parameter binding (`cursor.execute("SELECT ... WHERE key = ?", (key,))`). String formatting (`f"SELECT ... {key}"`) in SQL is strictly banned.  
6. **`SEC-6` (Allowlist-Validated `wrench://` Help URIs):** `HelpCenterDialog` (`VP-24`) MUST validate `wrench://open-setting/<key>` and `wrench://highlight-ui/<widget_id>` against `SettingsRegistry.has_key(key)` and registered widget IDs; never pass URL paths to `subprocess` or `os.system`.  
7. **`SEC-7` (Zero Stubs, Zero `time.sleep` Hacks, Zero Skipped Optimizations):** Never use `pass`, `TODO`, `FIXME`, `NotImplementedError`, or `time.sleep()` in production code.

### Mandatory Automated Guard Test (`tests/unit/test_no_shortcuts_guard.py` — Create in `VP-0 Step 1`)

In `VP-0 Step 1`, create `src/wrench/core/security_sanitizer.py` and `tests/unit/test_no_shortcuts_guard.py` with the following exact verification logic, and run `pytest tests/unit/test_no_shortcuts_guard.py` at the end of **every phase**:

```py
# tests/unit/test_no_shortcuts_guard.py
import ast
import pathlib
import re

SRC_ROOT = pathlib.Path("src/wrench")
UI_ROOT = SRC_ROOT / "ui"
FORBIDDEN_UI_IMPORTS = {"pygit2", "subprocess", "sqlite3", "httpx"}
FORBIDDEN_UI_INTERNAL_MODULES = {
    "wrench.core.read_ops",
    "wrench.core.write_ops",
    "wrench.storage.db",
}


def test_ui_layer_never_imports_backends_directly() -> None:
    """Enforces ARCHITECTURE.md §1.2 and Rule 5: UI never imports pygit2/subprocess/sqlite3/httpx."""
    for py_file in UI_ROOT.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root_mod = alias.name.split(".")[0]
                    assert root_mod not in FORBIDDEN_UI_IMPORTS, (
                        f"{py_file}: forbidden import {alias.name}"
                    )
            elif isinstance(node, ast.ImportFrom) and node.module:
                root_mod = node.module.split(".")[0]
                assert root_mod not in FORBIDDEN_UI_IMPORTS, (
                    f"{py_file}: forbidden from-import {node.module}"
                )


def test_no_shell_true_or_not_implemented_stubs() -> None:
    """Enforces SEC-1 and SEC-7: No shell=True in core/forge and no NotImplementedError stubs."""
    for py_file in SRC_ROOT.rglob("*.py"):
        source = py_file.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call):
                if getattr(node.exc.func, "id", "") == "NotImplementedError":
                    raise AssertionError(
                        f"{py_file}:{node.lineno} contains NotImplementedError stub"
                    )
            if isinstance(node, ast.Call) and py_file.name != "custom_actions.py":
                for kw in node.keywords:
                    if (
                        kw.arg == "shell"
                        and isinstance(kw.value, ast.Constant)
                        and kw.value.value is True
                    ):
                        raise AssertionError(f"{py_file}:{node.lineno} uses forbidden shell=True")


def test_no_fstring_sql_queries_in_storage() -> None:
    """Enforces SEC-5: SQLite execute() calls must never use JoinedStr (f-strings)."""
    for py_file in (SRC_ROOT / "storage").rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "attr", "") in (
                "execute",
                "executemany",
            ):
                if node.args and isinstance(node.args[0], ast.JoinedStr):
                    raise AssertionError(
                        f"{py_file}:{node.lineno} uses forbidden f-string in SQL execute()"
                    )


FORBIDDEN_FLASH_PATTERNS = (
    ("from PyQt5", "PyQt5 hallucination — use PySide6"),
    ("from PyQt6", "PyQt6 hallucination — use PySide6"),
    ("import PyQt5", "PyQt5 hallucination — use PySide6"),
    ("import PyQt6", "PyQt6 hallucination — use PySide6"),
    ("pyqtSignal", "PyQt signal hallucination — use PySide6.QtCore.Signal"),
    ("pyqtSlot", "PyQt slot hallucination — use PySide6.QtCore.Slot"),
    (".exec_()", "Deprecated Qt5 .exec_() — use .exec() in Qt6"),
    (".iter_commits(", "GitPython hallucination — use pygit2 repo.walk()"),
    (".active_branch", "GitPython hallucination — use pygit2 repo.head.shorthand"),
    ("# ... existing", "Truncated file rewrite comment — keep all existing code intact"),
    ("# ... rest of", "Truncated file rewrite comment — keep all existing code intact"),
    ("# existing code", "Truncated file rewrite comment — keep all existing code intact"),
)


def test_no_flash_api_hallucinations_or_truncation_markers():
    """FLASH-1..FLASH-3: Reject PyQt5/PyQt6/GitPython hallucinations and truncated-file comments."""
    violations = []
    for py_file in _iter_py_files(SRC_ROOT):
        content = py_file.read_text(encoding="utf-8")
        for lineno, line in enumerate(content.splitlines(), start=1):
            for bad_token, reason in FORBIDDEN_FLASH_PATTERNS:
                if bad_token in line:
                    violations.append(f"{py_file}:{lineno} [{reason}]: {line.strip()}")
                        if py_file.name == "history_view.py" and (".setCellWidget(" in line or ".setIndexWidget(" in line):
                violations.append(
                    f"{py_file}:{lineno} [OPT-11 Violation: Never use setCellWidget/setIndexWidget in history_view.py; paint via QStyledItemDelegate]"
                )
            if "from PySide6.QtWidgets import" in line and "QAction" in line:
                violations.append(
                    f"{py_file}:{lineno} [In Qt6/PySide6, QAction lives in PySide6.QtGui, not QtWidgets]"
                )
    assert not violations, "Flash model hallucination / truncation detected:\n" + "\n".join(
        violations
    )


def test_no_silent_exception_pass_in_src():
    """FLASH-5: Forbid silent `except Exception: pass` blocks that hide broken logic."""
    violations = []
    for py_file in _iter_py_files(SRC_ROOT):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler):
                if len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
                    exc_name = getattr(node.type, "id", None) if node.type else "BaseException"
                    if exc_name in ("Exception", "BaseException", None):
                        violations.append(
                            f"{py_file}:{node.lineno} has silent `except {exc_name}: pass` (log or handle explicitly)"
                        )
    assert not violations, "Silent exception swallowing detected:\n" + "\n".join(violations)
```

&nbsp;

## 0.D Complete Cross-Document Traceability Matrix (`srs.md` ↔ `ui-planning.md` ↔ `v2-implementation-plan.md`)

| Phase & Stage | `srs.md` & `ui-planning.md` Refs | Target Source Files (`src/wrench/...`) | Optimizations & Security Guards | Verification Gate Command |
| :---- | :---- | :---- | :---- | :---- |
| **VP-0** (Stage 1\) | `FR-13.1`–`13.4`, `NFR-5`, `NFR-6`, `DEC-5`, `DEC-6` · `§1.3`, `§1.4`, `§2.2`, `§5.5`, `§6.11`, `Steps 26–27` | `storage/settings_registry.py`, `core/security_sanitizer.py`, `ui/dialogs/settings_dialog.py`, `ui/widgets/undo_toast.py` | `OPT-1` (Lazy Pages/Tabs), `OPT-2` (`150ms` Auto-Save), `OPT-3` (Delta Undo Stack), `OPT-4` (`WAL`), `SEC-1`–`SEC-7` | `pytest tests/unit/test_settings_registry.py tests/ui/test_settings_dialog.py tests/unit/test_no_shortcuts_guard.py` |
| **VP-1** (Stage 2\) | `FR-2.4`, `FR-3.4` · `§1.4`, `§5.3`, `§6.15`, `Step 28` | `core/read_ops.py`, `core/write_ops.py`, `ui/widgets/cli_preview_bar.py`, `ui/dialogs/reset_dialog.py` | Cached worktree `gitdir`, `SEC-1` `--` delimiters, `SEC-3` CLI preview redaction | `pytest tests/core/test_cherry_pick_revert.py tests/ui/test_reset_and_sequencer_ui.py tests/unit/test_no_shortcuts_guard.py` |
| **VP-2** (Stage 2\) | `FR-3.5`, `FR-10.1` · `§6.16`, `Step 29` | `core/rebase_sequencer.py`, `core/rebase_editor_helper.py`, `ui/dialogs/interactive_rebase_dialog.py` | Bounded `1000`\-commit walk, `SEC-4` `0o600` temp sequence files | `pytest tests/core/test_interactive_rebase.py tests/ui/test_interactive_rebase_dialog.py tests/unit/test_no_shortcuts_guard.py` |
| **VP-2.5** (Stage 2\) | `FR-3.16`, `FR-3.17`, `FR-11.7`–`11.11` · `§6.29` | `ui/icons.py`, `ui/theme.py`, `ui/widgets/context_header_bar.py`, `ui/changes_view.py`, `ui/history_view.py` | `OPT-11` (`QStyledItemDelegate` graph painting, 128-entry avatar LRU, 32 MB `libgit2` cache cap) | `pytest tests/unit/test_vp25_graph_and_sync.py tests/ui/test_vp25_visual_identity.py tests/unit/test_no_shortcuts_guard.py` |
| **VP-2.6** (Stage 2\) | `FR-1.19`, `FR-1.20`, `FR-11.12`–`11.15` · `§6.30`, `Step 30b` | `ui/widgets/repo_switcher_popover.py`, `ui/tabs/repo_launchpad_tab.py`, `ui/tabs/tab_bar.py`, `ui/tabs/changes_tab.py`, `ui/widgets/context_header_bar.py`, `ui/widgets/activity_log.py`, `ui/recovery/busy_dialog.py`, `ui/workers.py`, `core/write_ops.py`, `core/detailed_telemetry.py`, `core/recovery/disaster_recovery.py`, `ui/recovery/disaster_recovery_dialog.py`, `app.py`, `ui/main_window.py` | Proactive missing-repo filesystem sync, drag-resizable console `QSplitter`, clean-state `select_all_cb` hide guard, multi-repo `RepoWorkspaceSession` & `(repo-name)` tab badges, real phase-weighted progress bar + collapsible log drawer, zero-overhead `--detailed` telemetry flight recorder, `"Help, I Messed Up Bad..."` 6-Category Report-Style 30-Disaster Recovery Wizard & Out-of-Standard Clean-Slate Re-Clone & File Transplant | `pytest tests/ui/test_repo_switcher_and_console_ui.py tests/ui/test_multi_repo_workspace_ui.py tests/unit/test_progress_and_detailed_debug.py tests/unit/test_disaster_recovery.py tests/ui/test_disaster_recovery_dialog.py tests/unit/test_no_shortcuts_guard.py` |
| **VP-3** (Stage 2\) | `FR-1.13`, `FR-1.15`, `FR-1.17` · `§2.1`, `§6.17`, `Step 30` | `core/worktrees.py`, `ui/widgets/worktree_panel.py` | `OPT-6` worker tokens, shared parent ODB cache across worktrees | `pytest tests/core/test_worktrees.py tests/ui/test_worktree_ui.py tests/unit/test_no_shortcuts_guard.py` |
| **VP-4** (Stage 2\) | `FR-1.14` · `§6.3`, `Step 31` | `core/submodules.py`, `ui/widgets/submodule_panel.py` | `< 0.1ms` `.gitmodules` existence check before subprocess spawn | `pytest tests/unit/test_submodules.py tests/ui/test_submodule_panel.py tests/unit/test_no_shortcuts_guard.py` |
| **VP-5** (Stage 2\) | `FR-2.5`, `FR-2.6` · `§3.1`, `Step 32` | `core/commit_helpers.py`, `ui/widgets/coauthor_input.py` | `HEAD`\-OID-cached contributor list in memory | `pytest tests/core/test_commit_helpers.py tests/ui/test_commit_templates_coauthors.py tests/unit/test_no_shortcuts_guard.py` |
| **VP-6** (Stage 3\) | `FR-5.10`, `FR-5.13` · `§6.18`, `Step 33` | `forge/capability.py`, `ui/widgets/pr_review_overlay.py` | `OPT-5` (`5000`\-line ring buffer \+ `50ms` flush), HTTP `ETag` caching, `SEC-3` log redaction | `pytest tests/unit/forge/test_pr_inline_review.py tests/ui/test_pr_review_and_ci_logs_ui.py tests/unit/test_no_shortcuts_guard.py` |
| **VP-7** (Stage 3\) | `FR-5.11` · `§2.1`, `§3.1`, `Step 34` | `ui/tabs/issue_list_tab.py`, `ui/widgets/issue_completer.py` | `OPT-1` lazy tab, `OPT-4` batched SQLite issue cache (`< 1ms` `#` lookup) | `pytest tests/unit/forge/test_issues_capability.py tests/ui/test_issues_tab.py tests/unit/test_no_shortcuts_guard.py` |
| **VP-8** (Stage 3\) | `FR-5.12`, `FR-6.11` · `§6.19`, `§6.30`, `Step 35` | `credentials/account_router.py`, `forge/setup_assistant.py`, `ui/dialogs/account_rules_dialog.py`, `ui/dialogs/assisted_forge_setup_dialog.py` | Prefix-sorted in-memory routing table, `NFR-3` keyring-only tokens, SSRF-safe host probe, redacted errors | `pytest tests/unit/credentials/test_multi_account.py tests/unit/forge/test_assisted_forge_setup.py tests/ui/test_account_rules_dialog.py tests/ui/test_assisted_forge_setup_dialog.py tests/unit/test_no_shortcuts_guard.py` |
| **VP-9** (Stage 3\) | `FR-6.3`, `FR-6.4` · `§6.11`, `Step 36` | `forge/adapters/sourceforge.py`, `forge/registry.py` | Lazy entry-point loading, `SEC-2` HTTPS enforcement | `pytest tests/unit/forge/test_sourceforge_adapter.py tests/ui/test_custom_forge_domains_ui.py tests/unit/test_no_shortcuts_guard.py` |
| **VP-10** (Stage 3\) | `FR-8.3`, `FR-8.4`, `FR-8.14`, `DEC-9` · `§3.2`, `§3.3`, `Step 37` | `core/external_tools.py`, `ui/diff_view/diff_widget.py` | `OPT-8` (`PatchByteIndex` `array('I')` \+ `DiffLineModel` \+ `512`\-line LRU cache \+ `35ms` coalescer) | `pytest tests/core/test_external_tools_and_diff.py tests/ui/test_diff_enhancements.py tests/unit/test_no_shortcuts_guard.py` |
| **VP-11** (Stage 3\) | `FR-9.1`–`9.3` · `§4.1`, `§6.7`, `Step 38` | `core/reflog_ops.py`, `ui/dialogs/reflog_dialog.py` | `200ms` search debounce \+ `OPT-6` generation tokens, `pygit2` native reflog | `pytest tests/core/test_reflog_and_search.py tests/ui/test_reflog_and_search_ui.py tests/unit/test_no_shortcuts_guard.py` |
| **VP-12** (Stage 3\) | `FR-4.5` · `§6.3`, `Step 39` | `core/lfs_ops.py`, `ui/dialogs/lfs_locks_dialog.py` | Mtime-cached `.gitattributes` `filter=lfs` pre-check | `pytest tests/core/test_lfs_locks.py tests/ui/test_lfs_locks_dialog.py tests/unit/test_no_shortcuts_guard.py` |
| **VP-13** (Stage 4\) | `FR-12.1` · `§1.1`, `§1.3`, `Step 40` | `ui/tray_manager.py`, `ui/main_window.py` | Zero `QSystemTrayIcon` allocation when `desktop.system_tray.enabled == False` | `pytest tests/ui/test_system_tray.py tests/unit/test_no_shortcuts_guard.py` |
| **VP-14** (Stage 4\) | `FR-8.5` · `§6.4`, `Step 41` | `core/snapshots.py`, `ui/snapshots_panel/__init__.py` | `.git/index` mtime \+ OID deduplication before running `git stash create` | `pytest tests/core/test_scheduled_backups.py tests/ui/test_snapshots_dialog.py tests/unit/test_no_shortcuts_guard.py` |
| **VP-15** (Stage 4\) | `FR-12.4` · `§6.11`, `Step 42` | `credentials/portal_secret.py`, `packaging/aur/PKGBUILD`, `packaging/debian/` | Session-cached D-Bus secrets, `NFR-3` no plaintext fallback | `pytest tests/unit/packaging/test_portal_secret.py tests/unit/packaging/test_distro_manifests.py tests/unit/test_no_shortcuts_guard.py` |
| **VP-16** (Stage 5\) | `FR-1.16`, `FR-1.18`, `FR-7.4`, `FR-11.3` · `§4.3`, `§6.2`, `§6.20`, `Step 43` | `core/sparse_checkout.py`, `ui/dialogs/sparse_checkout_dialog.py`, `ui/commit_graph/graph_widget.py` | Viewport-only painting \+ `QPixmapCache` badges \+ lazy tree expansion \+ `.git`\-only watch fallback | `pytest tests/core/test_sparse_checkout.py tests/ui/test_large_graph_virtualization.py tests/unit/test_no_shortcuts_guard.py` |
| **VP-17** (Stage 5\) | `FR-2.7`, `FR-2.8` · `§3.1`, `Step 44` | `core/hook_env.py`, `ui/widgets/hook_output_drawer.py` | Startup-cached shell `PATH`, `OPT-5` `5000`\-line ring buffer, `SEC-3` log redaction | `pytest tests/core/test_hook_env.py tests/ui/test_hook_runner_ui.py tests/unit/test_no_shortcuts_guard.py` |
| **VP-18** (Stage 5\) | `FR-2.9`, `FR-2.10` · `§4.2`, `§6.5`, `Step 45` | `core/signing_ops.py`, `credentials/signing_askpass.py`, `ui/commit_graph/graph_widget.py` | Viewport-batched `git log --no-walk` verification \+ `10000`\-entry LRU cache, `SEC-4` `0o600` socket | `pytest tests/core/test_commit_signing.py tests/ui/test_signing_badges_ui.py tests/unit/test_no_shortcuts_guard.py` |
| **VP-19** (Stage 5\) | `FR-3.6` · `§6.21`, `Step 46` | `core/bisect_ops.py`, `ui/widgets/bisect_banner.py` | $O(1)$ `frozenset` candidate lookup in `paintEvent`, `OPT-6` worker tokens | `pytest tests/core/test_bisect_ops.py tests/ui/test_bisect_wizard.py tests/unit/test_no_shortcuts_guard.py` |
| **VP-20** (Stage 5\) | `FR-3.7`, `FR-3.8`, `FR-5.13` · `§6.22`, `Step 47` | `core/stacks.py`, `ui/widgets/stack_panel.py` | Single-pass `git rebase --update-refs`, non-invasive SQLite stack metadata | `pytest tests/core/test_stacked_branches.py tests/ui/test_stacked_branches_ui.py tests/unit/test_no_shortcuts_guard.py` |
| **VP-21** (Stage 6\) | `FR-9.4`, `FR-9.5` · `§6.23`, `Step 48` | `core/blame_ops.py`, `ui/widgets/blame_viewer.py` | `(repo, path, oid)` blame cache \+ empty-email guard \+ viewport-only gutter painting | `pytest tests/core/test_blame_and_line_history.py tests/ui/test_blame_and_line_history_ui.py tests/unit/test_no_shortcuts_guard.py` |
| **VP-22** (Stage 6\) | `FR-10.5`, `FR-10.6`, `DEC-4` · `§3.1`, `§6.1`, `Step 49` | `core/stash_ops.py`, `ui/widgets/skip_worktree_panel.py` | Explicit `refs/stash@{n}` addressing \+ `.git/index` mtime guard on `ls-files -v` | `pytest tests/core/test_granular_stash_and_skip_worktree.py tests/ui/test_granular_stash_ui.py tests/unit/test_no_shortcuts_guard.py` |
| **VP-23** (Stage 6\) | `FR-3.9`, `FR-8.6`, `FR-8.7` · `§6.6`, `§6.24`, `Step 49` | `core/custom_actions.py`, `ui/dialogs/command_palette.py` | Pre-indexed `< 5ms` `Ctrl+K` palette, `SEC-1` `shlex.quote()` on custom action variables | `pytest tests/core/test_rerere_patches_custom_actions.py tests/ui/test_command_palette.py tests/unit/test_no_shortcuts_guard.py` |
| **VP-24** (Stage 6\) | `FR-8.13`, `FR-14.4`, `DEC-7` · `§5.6`, `§6.25`, `Step 50` | `ui/help_topics.py`, `ui/widgets/rich_help_tooltip.py`, `ui/dialogs/help_center_dialog.py` | Singleton tooltip (`0 KB` per-widget overhead), `OPT-1` lazy topic index, `SEC-6` URI allowlist | `pytest tests/ui/test_rich_help_tooltip.py tests/ui/test_help_center_dialog.py tests/unit/test_no_shortcuts_guard.py` |
| **VP-25** (Stage 3\) | `FR-3.10`, `FR-4.6`, `FR-4.7`, `DEC-8` · `§4.2.5`, `§5.5 OPT-7`, `§6.26`, `Step 51` | `core/mirror_ops.py`, `forge/mirror_resolver.py`, `ui/dialogs/mirror_manager_dialog.py`, `ui/commit_graph/graph_widget.py` | `OPT-7` (`blake2b` ref-digest cache `< 0.5ms`, root-OID fingerprinting, parallel `ls-remote`, `120s` circuit breaker), `SEC-2` URL guard | `pytest tests/core/test_mirror_resolution_and_dag.py tests/ui/test_mirror_manager_ui.py tests/unit/test_no_shortcuts_guard.py` |
| **VP-26** (Stage 3\) | `FR-6.5`–`6.10`, `DEC-10` · `§6.18`, `§6.27`, `Step 52` | `forge/adapters/codeberg.py`, `azure_repos.py`, `radicle.py`, `gerrit.py`, `sourcehut.py`, `tangled.py`, `ui/dialogs/forge_review_push_dialog.py` | Gerrit zero-copy `)]}'` slice, SourceHut batched GraphQL, Radicle local COB ref cache, Tangled DID-\>Knot LRU cache, `SEC-1`/`SEC-2` | `pytest tests/unit/forge/test_extended_forges_vp26.py tests/ui/test_forge_review_push_ui.py tests/unit/test_no_shortcuts_guard.py` |

&nbsp;

## Summary Matrix of All v2 Phases (`VP-0` – `VP-26`)

| Phase | Title | SRS Scope | Primary Files Created / Modified |
| :---- | :---- | :---- | :---- |
| **VP-0** | Universal Settings Registry, v1 Feature Retrofits & Searchable Preferences Center | `FR-8.8`–`8.11`, `NFR-5` | `src/wrench/storage/settings_registry.py`, `src/wrench/ui/dialogs/settings_dialog.py` |
| **VP-1** | Multi-Commit Cherry-Pick, Revert, Visual Reset Mode Picker & True Undo Commit Engine | `FR-2.4`, `FR-2.13`, `FR-3.4` | `src/wrench/core/read_ops.py`, `src/wrench/core/write_ops.py`, `src/wrench/ui/dialogs/reset_dialog.py`, `src/wrench/ui/widgets/undo_toast.py` |
| **VP-2** | Visual Interactive Rebase & Drag-to-Reorder | `FR-3.5`, `FR-10.1` | `src/wrench/core/rebase_sequencer.py`, `src/wrench/ui/dialogs/interactive_rebase_dialog.py` |
| **VP-2.5** | Signature Visual Identity, SVG Vector Icon Engine, 4-Cell Context Bar, Launchpad & 3-Column Neon Graph IDE | `FR-3.16`, `FR-3.17`, `FR-11.7`–`11.11` | `src/wrench/ui/icons.py`, `src/wrench/ui/theme.py`, `src/wrench/ui/widgets/context_header_bar.py`, `src/wrench/ui/changes_view.py`, `src/wrench/ui/history_view.py` |
| **VP-2.6** | Rich Repo Switcher Popover (Live Missing-Repo Sync), Adjustable Console Splitter, Clean-State Select-All Guard, Multi-Repo Workspace (`(repo)` Tab Badges), Dedicated Per-Repo Launchpad Tab, Real Multi-Phase Progress Bar (with Log Dropdown), `wrench-debug --detailed` Flight Recorder & `"Help, I Messed Up Bad..."` Disaster Recovery Engine | `FR-1.19`, `FR-1.20`, `FR-11.12`–`11.15` | `src/wrench/ui/widgets/repo_switcher_popover.py`, `src/wrench/ui/tabs/repo_launchpad_tab.py`, `src/wrench/ui/tabs/tab_bar.py`, `src/wrench/ui/tabs/changes_tab.py`, `src/wrench/ui/widgets/context_header_bar.py`, `src/wrench/ui/widgets/activity_log.py`, `src/wrench/ui/recovery/busy_dialog.py`, `src/wrench/ui/workers.py`, `src/wrench/core/detailed_telemetry.py`, `src/wrench/core/recovery/disaster_recovery.py`, `src/wrench/ui/recovery/disaster_recovery_dialog.py`, `src/wrench/ui/main_window.py` |
| **VP-3** | Git Worktrees UI, Bare-Hub Mode & Cross-Worktree Operations | `FR-1.13`, `FR-1.15`, `FR-1.17` | `src/wrench/core/worktrees.py`, `src/wrench/ui/widgets/worktree_panel.py` |
| **VP-4** | Git Submodules Lifecycle & Batch Sync Manager | `FR-1.14` | `src/wrench/core/submodules.py`, `src/wrench/ui/widgets/submodule_panel.py` |
| **VP-5** | Commit Message Templates & Co-Authors Autocomplete UI | `FR-2.5`, `FR-2.6` | `src/wrench/core/commit_helpers.py`, `src/wrench/ui/widgets/coauthor_input.py` |
| **VP-6** | PR Inline Code Review, Line Comments, 1-Click Checkout & CI Log Streaming | `FR-5.10`, `FR-5.13` | `src/wrench/forge/capability.py`, `src/wrench/ui/widgets/pr_review_overlay.py` |
| **VP-7** | Issue Board / Issue Tracker View & `#` Commit Autocomplete | `FR-5.11` | `src/wrench/ui/tabs/issue_list_tab.py`, `src/wrench/ui/widgets/issue_completer.py` |
| **VP-8** | Multi-Account Switching, Per-Repo Identity/SSH Binding & Assisted Multi-Forge Setup Wizard | `FR-5.12`, `FR-6.11` | `src/wrench/credentials/account_router.py`, `src/wrench/forge/setup_assistant.py`, `src/wrench/ui/dialogs/account_rules_dialog.py`, `src/wrench/ui/dialogs/assisted_forge_setup_dialog.py` |
| **VP-9** | Custom Forge Domain Registration UI & SourceForge Adapter | `FR-6.3`, `FR-6.4` | `src/wrench/forge/adapters/sourceforge.py`, `src/wrench/forge/registry.py` |
| **VP-10** | Custom External Diff/Merge Tools & Intra-Line / `--color-moved` Diffing (+ `OPT-9` Single-Key Vim Chord Engine) | `FR-8.3`, `FR-8.4`, `FR-8.14` | `src/wrench/core/external_tools.py`, `src/wrench/ui/diff_view/diff_widget.py`, `src/wrench/ui/widgets/chord_dispatcher.py` |
| **VP-11** | Advanced History Search (Pickaxe `-S`/`-G`), Visual Reflog Inspector & `Ctrl+Alt+Z` Op-Log Time Machine (`OPT-10`) | `FR-8.15`, `FR-9.1`–`9.3` | `src/wrench/core/reflog_ops.py`, `src/wrench/core/op_log.py`, `src/wrench/ui/dialogs/reflog_dialog.py` |
| **VP-12** | Git LFS Lock Manager & `.gitattributes` Tracked Pattern Editor | `FR-4.5` | `src/wrench/core/lfs_ops.py`, `src/wrench/ui/dialogs/lfs_locks_dialog.py` |
| **VP-13** | System Tray Status Indicator & XDG Global Shortcuts | `FR-12.1` | `src/wrench/ui/tray_manager.py`, `src/wrench/ui/main_window.py` |
| **VP-14** | Scheduled Safety Stash & Background Snapshot Manager | `FR-8.5` | `src/wrench/core/snapshots.py`, `src/wrench/ui/snapshots_panel/__init__.py` |
| **VP-15** | Post-v1 Linux Distro Packaging & XDG Secret Portal Fallback (`VP-15a–d`) | `FR-12.4` | `src/wrench/credentials/portal_secret.py`, `packaging/aur/PKGBUILD`, `packaging/debian/` |
| **VP-16** | Monorepo Engine: Partial Clone, Sparse-Checkout, Adaptive Watcher & 100k+ DAG | `FR-1.16`, `FR-1.18`, `FR-7.4`, `FR-11.3` | `src/wrench/core/sparse_checkout.py`, `src/wrench/ui/dialogs/sparse_checkout_dialog.py` |
| **VP-17** | Git Hook Runner, Login-Shell `PATH` Hydration & `--no-verify` Controls | `FR-2.7`, `FR-2.8` | `src/wrench/core/hook_env.py`, `src/wrench/ui/widgets/hook_output_drawer.py` |
| **VP-18** | GPG & SSH Commit/Tag Signing \+ Askpass Bridge & Verification Badges | `FR-2.9`, `FR-2.10` | `src/wrench/credentials/signing_askpass.py`, `src/wrench/core/signing_ops.py` |
| **VP-19** | Interactive `git bisect` Visual Wizard & Automated `bisect run` Controller | `FR-3.6` | `src/wrench/core/bisect_ops.py`, `src/wrench/ui/widgets/bisect_banner.py` |
| **VP-20** | Stacked Branches (`--update-refs`), Hunk Routing & Stacked PR Sync | `FR-3.7`, `FR-3.8`, `FR-5.13` | `src/wrench/core/stacks.py`, `src/wrench/ui/widgets/stack_panel.py` |
| **VP-21** | Interactive Blame Gutter, `.git-blame-ignore-revs` & Line History (`git log -L`) | `FR-9.4`, `FR-9.5` | `src/wrench/core/blame_ops.py`, `src/wrench/ui/widgets/blame_viewer.py` |
| **VP-22** | Granular Stash Modes, `--skip-worktree` Panel & Full Issue/PR/Commit Conversation Threads (with Overflow `CommitConversationTab`) | `FR-2.12`, `FR-5.11`–`5.15`, `FR-10.5`, `FR-10.6` | `src/wrench/core/stash_ops.py`, `src/wrench/ui/widgets/skip_worktree_panel.py`, `src/wrench/ui/widgets/conversation_timeline.py`, `src/wrench/ui/tabs/commit_conversation_tab.py`, `src/wrench/ui/widgets/mention_completer.py` |
| **VP-23** | Conflict Memory (`git rerere`), Patch Mailboxes (`format-patch`/`am`) & `Ctrl+K` Custom Actions | `FR-3.9`, `FR-8.6`, `FR-8.7` | `src/wrench/core/custom_actions.py`, `src/wrench/ui/dialogs/command_palette.py` |
| **VP-24** | 2-Tier Progressive Disclosure Help System (Beginner Hover Cards \+ Offline Help `F1`) | `FR-8.13`, `DEC-7` | `src/wrench/ui/help_topics.py`, `src/wrench/ui/widgets/rich_help_tooltip.py`, `src/wrench/ui/dialogs/help_center_dialog.py` |
| **VP-25** | 5-Stage Mirror Resolution Engine & Combined Multi-Hosting Mirror History DAG | `FR-3.10`, `FR-4.6`, `FR-4.7`, `DEC-8` | `src/wrench/core/mirror_ops.py`, `src/wrench/forge/mirror_resolver.py`, `src/wrench/ui/dialogs/mirror_manager_dialog.py` |
| **VP-26** | Extended Multi-Forge Suite: Codeberg, Azure Repos, Radicle, Gerrit, SourceHut & Tangled | `FR-6.5`–`6.10`, `DEC-10` | `src/wrench/forge/adapters/{codeberg,azure_repos,radicle,gerrit,sourcehut,tangled}.py`, `src/wrench/ui/dialogs/forge_review_push_dialog.py` |

&nbsp;

### 0.E Fast-Model / Gemini 3.8 Flash Anti-Hallucination & Execution Contract (`FLASH-1`..`FLASH-7`)

> **CRITICAL FOR FAST CODING MODELS (Gemini Flash / Haiku / Mini Executors):**
> Fast models fail on large PySide6 + `pygit2` codebases in 7 predictable ways. Every rule below is mechanically enforced by `tests/unit/test_no_shortcuts_guard.py`. Violating any of `FLASH-1`..`FLASH-7` will immediately fail the phase gate.

1. **`FLASH-1` — Non-Destructive Shared File Edits (Zero Truncation Rule):**
   * When editing shared files (`src/wrench/core/engine.py`, `read_ops.py`, `write_ops.py`, `models.py`, `src/wrench/ui/main_window.py`, `src/wrench/ui/tabs/changes_tab.py`, `src/wrench/ui/tabs/history_tab.py`, `src/wrench/ui/dialogs/settings_dialog.py`), **NEVER** delete existing methods, signals, dataclasses, or imports from earlier phases.
   * **NEVER** write lazy truncation comments like `# ... existing code ...`, `# ... rest of class ...`, or `# unchanged`. Always preserve 100% of existing lines and run `git diff <file>` after every edit to verify only new/updated code was touched.
2. **`FLASH-2` — Strict PySide6 (Qt 6.8+) API Rules (Zero PyQt5 / Qt5 Contamination):**
   * **Imports:** Always use `PySide6` (`from PySide6.QtCore import Qt, Signal, Slot, QTimer, QObject, QRunnable, QThreadPool`). **NEVER** import `PyQt5` or `PyQt6`, and **NEVER** use `pyqtSignal` or `pyqtSlot`.
   * **`QAction` & `QShortcut` Location:** In Qt 6 / PySide6, `QAction`, `QShortcut`, `QKeySequence`, `QIcon`, `QPainter`, `QColor`, `QFont`, `QPen`, and `QBrush` live in **`PySide6.QtGui`**, **NOT** `PySide6.QtWidgets`! Writing `from PySide6.QtWidgets import QAction` raises `ImportError` and fails CI.
   * **Event Loops & Dialogs:** Always call `dialog.exec()` and `app.exec()`, **NEVER** Qt5's `.exec_()`.
   * **Mouse Events:** On `QMouseEvent` / `QWheelEvent` in Qt 6, always use `event.position().toPoint()`, **NEVER** deprecated `event.pos()`.
   * **Scoped Enums:** Prefer scoped Qt6 enums (`Qt.Orientation.Horizontal`, `Qt.AlignmentFlag.AlignLeft`, `Qt.Key.Key_Return`, `Qt.KeyboardModifier.ControlModifier`, `QAbstractItemView.ScrollMode.ScrollPerPixel`).
3. **`FLASH-3` — Strict `pygit2` Idioms (Zero `GitPython` Contamination):**
   * Wrench uses **`pygit2` (libgit2)** + system `git` CLI (`subprocess.run(..., shell=False)`). Wrench does **NOT** use `GitPython` (`import git`).
   * **NEVER** call `.iter_commits()`, `.active_branch`, or `repo.git.*` (those are `GitPython` methods and do not exist on `pygit2.Repository`).
   * **Canonical `pygit2` Cheat-Sheet:**
     * Open repo: `repo = pygit2.Repository(str(repo_path))`
     * Commit/Blob/Tree SHA string: `str(obj.id)` (prefer `str(obj.id)` over deprecated `.hex`)
     * Current branch name: `repo.head.shorthand` (guard with `if not repo.head_is_unborn:`)
     * Walk commits: `for commit in repo.walk(repo.head.target, pygit2.GIT_SORT_TOPOLOGICAL | pygit2.GIT_SORT_TIME):`
     * Lookup reference/branch: `repo.references.get("refs/heads/main")` or `repo.lookup_branch("main")`
4. **`FLASH-4` — Non-Blocking Headless Qt Tests (`QT_QPA_PLATFORM=offscreen`):**
   * In `tests/`, **NEVER** call blocking `dialog.exec()` or `menu.exec()` directly inside a test function—it will hang headless `pytest` forever waiting for human mouse clicks!
   * Instead: instantiate the widget/dialog (`dlg = MyDialog(...)`), call non-blocking methods or trigger slots directly (`dlg._on_apply_clicked()` or `dlg.accept()`), inspect widget state, and call `dlg.close()`.
5. **`FLASH-5` — Zero Silent Exception Swallowing & Zero Mock-Only Unit Tests:**
   * **NEVER** write `except Exception: pass` or `except BaseException: pass` in `src/wrench/`. Always catch specific exceptions (`pygit2.GitError`, `GitCommandError`, `httpx.HTTPError`, `sqlite3.Error`, `OSError`) and either raise a typed domain exception or log via `logger.warning(...)` / `logger.debug(...)`.
   * Core Git tests (`tests/unit/test_*_ops.py`) **MUST** initialize a real temporary Git repository in `tmp_path` (`pygit2.init_repository(str(tmp_path))` + real commits) and assert actual Git state (`HEAD` OID, branch refs, working tree files) after the operation runs.
6. **`FLASH-6` — Thread Safety Boundary (`QThreadPool` / `QRunnable` vs. GUI Thread):**
   * Background workers (`AsyncWorker` / `QRunnable`) **MUST NEVER** read or mutate any `QWidget`, `QAbstractItemModel`, or `QPixmap` directly. Workers may only execute `core.engine`, `forge.registry`, or `storage` calls and emit immutable Python dataclasses (`models.py`) or primitives back to the main thread via Qt `Signal`.
7. **`FLASH-7` — Mandatory 4-Step Micro-Loop For Every Single Step inside a Phase:**
   * Execute one numbered Step at a time:
     1. Read the target file(s) completely before editing.
     2. Write the complete implementation for that single Step (zero `TODO`s, zero stubs).
     3. Run `./bin/wrench-test tests/unit/test_no_shortcuts_guard.py -v` + the phase's unit test file immediately.
     4. Run `git diff --stat` to confirm no unintended files or existing functions were deleted.

---

<!-- WRENCH-RECON-PATCH-V2-2026-11-23 -->
## 0.F Repo Reality & v2.0 Launch Priority Addendum (verified against git HEAD `129475e`, 2026-11-23)

**Priority order when sources disagree:**
1. The live source tree + auto-generated **`dev/REPO_MAP_CORE.md`** (and `dev/REPO_MAP.md`)
2. This Section **`0.F`**
3. Per-phase **`Step 0b`** blocks below
4. The rest of this document

**Zero-Guessing Rule:** Always read `dev/REPO_MAP_CORE.md` first. Never invent a dataclass field, Qt `Signal`,
`SettingsRegistry` key, or method argument that is not in `dev/REPO_MAP_CORE.md`. After completing any phase,
run `python3 scripts/generate_repo_map.py` to keep both symbol maps 100% synced.

### 0.F.1 Live Phase Status & Focused v2.0 Launch Priority Queue

| Phase | Status | Action / Launch Tier |
|---|---|---|
| `VP-0` | **Completed** | Do not redo. Universal `SettingsRegistry` & 13-category UI live. |
| `VP-2` | **Completed** | Do not touch `core/rebase_sequencer.py`, `core/rebase_editor_helper.py`, `ui/dialogs/interactive_rebase_dialog.py`. |
| `VP-2.5` | **Completed** | Do not break `ui/icons.py`, `ui/theme.py`, `ui/widgets/context_header_bar.py`, `ui/changes_view.py`, `ui/history_view.py`, or 3-col `history_tab.py`. |
| `VP-2.6` | **Completed** | Do not redo `VP-2.6a`–`d`: `ui/widgets/repo_switcher_popover.py`, `ui/tabs/repo_launchpad_tab.py`, `ui/tabs/tab_bar.py` repo badges, `core/detailed_telemetry.py`, `core/recovery/disaster_recovery.py`, `ui/recovery/disaster_recovery_dialog.py`, and their tests. |
| `VP-3` | **Completed** | Do not break `core/worktrees.py`, `ui/widgets/worktree_panel.py`, `storage/session_storage.py`. |
| `VP-16` | **Completed** | Do not touch `core/sparse_checkout.py`, `ui/dialogs/sparse_checkout_dialog.py`. |
| `VP-18` | **Completed** | Do not break `core/signing_ops.py`, `credentials/signing_askpass.py`, or signature badges in `history_tab.py`. |
| `VP-8` | **Completed** | Do not break `credentials/account_router.py`, `forge/setup_assistant.py`, `ui/dialogs/account_rules_dialog.py`, `ui/dialogs/assisted_forge_setup_dialog.py`, or routed `GIT_SSH_COMMAND` / `WRENCH_REPO_PATH` env injection. |
| `VP-4`, `VP-7`, `VP-11`, `VP-12`, `VP-14`, `VP-21`, `VP-22` | **Partially Built in v1** | Read that phase's `Step 0b`. REUSE existing code; never create parallel duplicates. |
| **v2.0 Launch Core (Build First!)** | **Priority Queue** | **`VP-1`** (True Undo Commit Engine + Cherry-Pick/Revert/Reset + `UndoToastWidget`) -> **`VP-11` + `OPT-10`** (Reflog + **Op-Log Undo Time Machine "undo that stays plain Git"** + `merge-tree` Conflict Prediction) -> **`VP-22` + `VP-6` + `VP-7`** (Full Issue/PR/Commit Conversation Threads, `CommitConversationTab`, Inline PR Review, CI Log Streaming & `#` Completer) -> **`VP-23`** (`Ctrl+K` Command Palette + `git rerere` + Patch Mailboxes) -> **`VP-10` + `OPT-9`** (External Diff/Merge Tools + Intra-Line Diff + Single-Key Vim Chord Engine) -> **`VP-20`** (Stacked Branches `--update-refs`). |
| **v2.0 Remaining Polish** | **Second Wave** | `VP-4`, `VP-12`, `VP-21`, `VP-19`, `VP-17`, `VP-5`, `VP-13`, `VP-14`, `VP-15`, `VP-24`. |
| **Post-v2.0 (`v2.5+` Ecosystem)** | **Deferred Until After v2.0 Launch** | `VP-9` (SourceForge & Custom Domains), `VP-25` (5-Stage Multi-Mirror DAG), `VP-26` (6 Extended Forges). |

### 0.F.2 Real Code Conventions (Verified at `129475e` — Overrides Older Snippets)

1. **Argument conventions:**

| Layer | File | First parameter |
|---|---|---|
| Reads | `src/wrench/core/read_ops.py` | `repo: RepoHandle` (use `repo.path` for the directory; note `get_branch_sync_status` & `get_ref_sidebar_tree` accept `Path \| str`) |
| Writes | `src/wrench/core/write_ops.py` | `repo_path: Path \| str` |
| Feature modules (`reflog_ops`, `submodules`, `lfs_ops`, `snapshots`) | `src/wrench/core/*.py` | `repo: RepoHandle` |
| Engine module functions | `src/wrench/core/engine.py` | `repo: RepoHandle` |
| Engine class methods | `class GitEngine` in `core/engine.py` | other args first, then `repo: RepoHandle \| None = None` last |

2. **Running git:** Only `write_ops.run_git(repo_path, args, *, timeout=30, check=True, input_text=None)`. `args` EXCLUDES the word
   `git` (write `["cherry-pick", "--no-commit", oid]`, NOT `["git", "-C", ...]`). With `check=True` a non-zero exit raises
   `GitCommandError(args, returncode, stderr, stdout=)`. Use `check=False` when inspecting exit codes directly. For long ops use
   `run_git_streaming(...)`. To prevent an editor opening, pass `["-c", "core.editor=true", ...]` first.
3. **Dataclasses (`models.py` vs `engine.py`):** Put new dataclasses in `src/wrench/core/models.py` and import them into `engine.py`.
   NOTE: `engine.py` and `models.py` currently contain DUPLICATE definitions of `RepoStatus`, `MergeResult`, `RebaseResult`, `ReflogEntry`,
   `Submodule`, `SubmoduleStatus`, `LogFilter`. If adding a field to any of these, add the SAME field (with default) to BOTH copies.
4. **Feature gating (`OPT-1`):** Check `self.is_feature_enabled("<key>", repo_path)` as the first statement of the `GitEngine` method.
   Never write `self.settings.get_bool(...)`.
5. **Safety snapshot:** Use `snapshots.maybe_create_safety_snapshot(repo, op_name, *, conn=..., repo_id=...)` in `src/wrench/core/snapshots.py`.
6. **Background work in UI:** Use `from wrench.ui.workers import run_in_background`; UI never imports `subprocess`, `pygit2`, or `sqlite3`.
7. **Migrations:** `src/wrench/storage/db.py::run_migrations` uses `PRAGMA user_version`. Add new tables to BOTH `storage/schema.sql` and a new
   `if current_version < N:` block in `db.py`, bumping `PRAGMA user_version = N`.
8. **Tests:**
   - Locations: `tests/core/`, `tests/ui/`, `tests/unit/forge/`, `tests/unit/credentials/`, `tests/unit/storage/`, guard test is `tests/unit/test_no_shortcuts_guard.py` (never create `tests/meta/`).
   - Never call blocking `dialog.exec()` in a test (`FLASH-4`); use `.show()` and drive slots/signals directly.
   - Run targeted tests + `./bin/wrench-test tests/unit/test_no_shortcuts_guard.py -v` + `.venv/bin/ruff check src/ tests/`.

### 0.F.3 Missing VP-0 Deliverables & Exact Assignment

| Item | Status & Assignment |
|---|---|
| `UndoToastWidget` (`src/wrench/ui/widgets/undo_toast.py`) | Built in **`VP-1` Step 0c** (spec below). |
| `ChordDispatcher` (`OPT-9`, `shortcuts.vim_mode_enabled`) | **IN SCOPE for v2.0 Launch!** Build in **`VP-10`** alongside the `Ctrl+K` Command Palette (`src/wrench/ui/widgets/chord_dispatcher.py`). |
| `op_log_entries` & `Ctrl+Alt+Z` Op-Log Time Machine (`OPT-10`) + `git merge-tree --write-tree` Conflict Prediction | **IN SCOPE for v2.0 Launch!** Build in **`VP-11`** ("undo that stays plain Git" — core competitive differentiator vs. GitFourchette & Sublime Merge). |
| `LazyTabContainer` | Implemented via factory support in `src/wrench/ui/tabs/tab_bar.py::TabContainer`. Use `TabContainer`. |
| Settings class names | Delta class is `SettingDelta`; `SettingSpec` includes `tier` and `requires_restart` (see `dev/REPO_MAP_CORE.md`). |

### 0.F.4 Micro-Protocol for Every Step

1. Read `dev/REPO_MAP_CORE.md` and run the phase's `Step 0b` "Verify first" commands.
2. Open every file you will edit; copy exact conventions from neighboring functions.
3. Implement cleanly (zero `TODO`s, zero `NotImplementedError`, zero `# ... existing code ...` truncation per `FLASH-1`).
4. Run targeted unit/UI tests + `./bin/wrench-test tests/unit/test_no_shortcuts_guard.py -v` + `.venv/bin/ruff check src/ tests/`.
5. Run `python3 scripts/generate_repo_map.py` and `git diff --stat` before finishing.

---

## VP-0 — Universal Settings Registry, v1 Feature Retrofits & Searchable Preferences Center (`FR-8.8`–`8.11`, `NFR-5`)

**Why this position:** Foundational prerequisite for all of v2. Establishes the `SettingsRegistry` and auto-generated searchable `SettingsDialog` so every v1 feature and every new v2 feature (`VP-1`..`VP-26`) can be tweaked or completely turned off with zero overhead. **Prerequisites:** v1 Phase 7 complete. **Mandatory UI Spec Reference:** MUST read and implement `ui-planning.md §1.3` (Quick-Settings Pin Popover), `§1.4` (`UndoToastWidget`), `§2.2` (`LazyTabContainer`), `§5.5` (`OPT-1`..`OPT-4`), `§6.11` (Modular Settings Center), and `§8 Steps 26–27`. **Mandatory Optimizations Reminder for Lower-Tier Models (`DO NOT SKIP`):**

- **Lazy Category Page Loading (`OPT-1`):** In `SettingsDialog`, do NOT construct all 13 category `QWidget` pages in `__init__`. Store page factory callables and instantiate a category page only when the user clicks that category in `QListWidget` or searches.  
- **Debounced Auto-Save (`OPT-2`):** Do NOT add a Save/Apply button. Connect `QSpinBox` and `QLineEdit` controls to a `150ms` single-shot `QTimer` so rapid typing/spinning writes to SQLite only once after a `150ms` pause.  
- **Delta-Only Settings Snapshot & Undo Stack (`OPT-3`):** When `SettingsRegistry.set()` modifies a key, insert ONLY that single key's `(repo_path, key, old_value_json, new_value_json)` delta into `settings_undo_log` (pruning rows beyond the latest 100 entries). Wire `Ctrl+Z` / `Ctrl+Y` and the `🕓 History` popover in `SettingsDialog` to `undo_last_change()`, `redo_last_change()`, and `revert_specific_change(change_id)`.  
- **Lazy Workspace Tabs (`OPT-1`):** Wrap `HistoryTab`, `PRListTab`, and `IssueListTab` in `LazyTabContainer` in `MainWindow` so opening a repo instantiates only `ChangesTab` upfront.

### Step 0 — Repo-state reconciliation

Run the following inspection commands to verify existing storage, engine, and UI shell classes:

- `ls -la src/wrench/storage/ src/wrench/core/ src/wrench/ui/`  
- Inspect how `wrench.db` is initialized in `src/wrench/storage/` and how preferences/settings are currently opened from `src/wrench/ui/main_window.py`.

### Step 1 — Create `src/wrench/storage/settings_registry.py` with SQLite persistence & live Qt signals

Create `src/wrench/storage/settings_registry.py` implementing the exact schema and classes below:

- **SQLite Tables (add to `wrench.db` initialization):**

```sql
CREATE TABLE IF NOT EXISTS global_settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS repo_settings_overrides (
    repo_path TEXT NOT NULL,
    key TEXT NOT NULL,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (repo_path, key)
);
CREATE TABLE IF NOT EXISTS settings_undo_log (
    change_id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    repo_path TEXT,
    key TEXT NOT NULL,
    old_value_json TEXT NOT NULL,
    new_value_json TEXT NOT NULL,
    undone INTEGER NOT NULL DEFAULT 0
);
```

- **Exact Dataclasses & Enums:**

```py
from dataclasses import dataclass
from enum import Enum
from typing import Any
from PySide6.QtCore import QObject, Signal


class SettingType(str, Enum):
    BOOL = "bool"
    INT = "int"
    STR = "str"
    CHOICE = "choice"
    PATH = "path"


class SettingScope(str, Enum):
    GLOBAL_ONLY = "global_only"
    REPO_OVERRIDABLE = "repo_overridable"


@dataclass(frozen=True)
class SettingSpec:
    key: str
    category: str
    label: str
    description: str
    setting_type: SettingType
    default: Any
    scope: SettingScope = SettingScope.REPO_OVERRIDABLE
    choices: tuple[str, ...] = ()
    min_value: int | None = None
    max_value: int | None = None
    parent_toggle_key: str | None = None  # Disabled in UI when parent toggle is False
```

- **Exact `SettingsRegistry(QObject)` Methods:**  
  - Signal: `setting_changed = Signal(str, object, object)`  \# `(key, new_value, repo_path_or_none)`  
  - `register(self, spec: SettingSpec) -> None`  
  - `get(self, key: str, repo_path: str | None = None) -> Any` (checks `repo_settings_overrides` first if `repo_path` is provided and `spec.scope == SettingScope.REPO_OVERRIDABLE`, else `global_settings`, else `spec.default`, using an in-memory dictionary cache so `get_bool` takes `< 1 microsecond`).  
  - `get_bool(self, key: str, repo_path: str | None = None) -> bool`  
  - `get_int(self, key: str, repo_path: str | None = None) -> int`  
  - `get_str(self, key: str, repo_path: str | None = None) -> str`  
  - `set(self, key: str, value: Any, repo_path: str | None = None) -> None` (validates type/range/choices, writes to SQLite, updates in-memory cache, and emits `setting_changed.emit(key, value, repo_path)`).  
  - `undo_last_change(self) -> tuple[str, Any] | None` (reverts the most recent `undone=0` delta row in `settings_undo_log`, marks `undone=1`, updates cache, and emits `setting_changed` — `ui-planning.md §5.5 OPT-3`).  
  - `redo_last_change(self) -> tuple[str, Any] | None` (re-applies the most recent `undone=1` delta row in `settings_undo_log`).  
  - `list_recent_changes(self, limit: int = 50) -> list[SettingChangeDelta]` and `revert_specific_change(self, change_id: int) -> None` (allows out-of-order single-setting revert from the Settings History popover in `ui-planning.md §6.11`).  
  - `reset_key(self, key: str, repo_path: str | None = None) -> None`  
  - `reset_all(self, repo_path: str | None = None) -> None`  
  - `apply_preset(self, preset_name: str) -> None` (supports `"default"` and `"minimalist_local_only"`, where `"minimalist_local_only"` sets `forge.enabled=False`, `remote.auto_fetch.enabled=False`, `desktop.system_tray.enabled=False`, `safety.scheduled_backups.enabled=False`, `signing.verify_badges_in_graph.enabled=False`, `stacks.enabled=False`, `worktrees.enabled=False`, `submodules.enabled=False`, `lfs.enabled=False`).  
  - `export_json(self, file_path: str) -> None` and `import_json(self, file_path: str) -> None`.  
- **Pre-register all v1 baseline settings in `DEFAULT_SETTING_SPECS` inside `settings_registry.py`:**  
  - *General & UI*: `ui.theme_mode` (`"system"`, `"dark"`, `"light"`), `ui.font_size_pt` (`10`, min `8`, max `18`), `ui.confirm_destructive_actions` (`True`), `workspace.restore_session_on_startup` (`True`), `repo.recent_max_count` (`20`, min `5`, max `100`), `repo.auto_discovery.enabled` (`True`).  
  - *Staging & Commits*: `staging.line_staging.enabled` (`True`), `commit.subject_max_length_guide` (`50`, min `0`, max `120`), `commit.body_wrap_column` (`72`, min `0`, max `160`), `commit.auto_stage_all_if_empty` (`False`).  
  - *Commit Graph*: `graph.show_lanes` (`True`), `graph.lane_width_px` (`16`, min `10`, max `32`), `graph.row_height_px` (`28`, min `20`, max `48`), `graph.date_format` (`"relative"`, choices `("relative", "iso", "locale")`), `graph.show_avatars` (`True`), `graph.sort_order` (`"topo"`, choices `("topo", "date")`).  
  - *Diff & Merge*: `diff.context_lines` (`3`, min `1`, max `20`), `diff.ignore_whitespace_mode` (`"none"`, choices `("none", "trailing", "all")`), `merge.default_strategy` (`"merge"`, choices `("merge", "ff-only", "no-ff")`), `merge.builtin_3way_tool.enabled` (`True`).  
  - *Remotes & Sync*: `remote.auto_fetch.enabled` (`True`), `remote.auto_fetch.interval_seconds` (`180`, min `30`, max `3600`, `parent_toggle_key="remote.auto_fetch.enabled"`), `remote.pull_default_mode` (`"ff-only"`, choices `("ff-only", "rebase", "merge")`), `remote.force_push_mode` (`"force-with-lease"`, choices `("disabled", "force-with-lease", "force")`), `remote.prune_on_fetch` (`True`).  
  - *Forges & CI*: `forge.enabled` (`True`), `forge.github.enabled` (`True`, parent `"forge.enabled"`), `forge.gitlab.enabled` (`True`, parent `"forge.enabled"`), `forge.forgejo.enabled` (`True`, parent `"forge.enabled"`), `forge.bitbucket.enabled` (`True`, parent `"forge.enabled"`), `forge.ci_badges.enabled` (`True`, parent `"forge.enabled"`), `forge.poll_interval_seconds` (`120`, min `30`, max `3600`, parent `"forge.enabled"`), `forge.allow_third_party_entrypoint_plugins` (`True`, parent `"forge.enabled"`).  
  - *Watcher & Performance*: `watcher.inotify.enabled` (`True`), `watcher.debounce_ms` (`300`, min `50`, max `5000`, parent `"watcher.inotify.enabled"`), `watcher.refresh_on_window_focus` (`True`), `watcher.lock_recovery_prompt.enabled` (`True`), `performance.worker_thread_count` (`4`, min `1`, max `16`), `performance.max_diff_file_size_kb` (`2048`, min `128`, max `32768`).  
  - *Safety & Backups*: `safety.pre_op_snapshot.enabled` (`True`), `stash.ui.enabled` (`True`), `stash.confirm_before_drop` (`True`), `safety.commit_partially_staged_mode` (`"prompt"`, choices `("prompt", "stage_all", "staged_only")`), `safety.auto_stage_hook_modifications` (`True`), `safety.precommit_tool_search_paths` (`True`).  
- **Completion Gate:** `pytest tests/unit/test_settings_registry.py`

### Step 2 — Wire v1 modules to `SettingsRegistry` for immediate zero-impact disabling

Modify existing v1 modules to obey `SettingsRegistry`:

1. In `src/wrench/watcher/inotify_watcher.py`: subscribe to `setting_changed`. When `watcher.inotify.enabled` is `False`, stop the `watchdog` observer thread immediately and do not start it on repo open; update debounce timer interval dynamically when `watcher.debounce_ms` changes.  
2. In `src/wrench/forge/registry.py`: check `settings.get_bool("forge.enabled", repo_path)` and `settings.get_bool(f"forge.{provider}.enabled", repo_path)`. When `False`, return `None` / empty lists immediately without making any `httpx` requests, and hide all Forge/PR/CI UI panels in `MainWindow`.  
3. In `src/wrench/core/snapshots.py`: add `maybe_create_safety_snapshot(repo_path, op_name)` which immediately returns `None` without spawning `git stash create` if `settings.get_bool("safety.pre_op_snapshot.enabled", repo_path)` is `False`.  
4. In `src/wrench/ui/tabs/history_tab.py` and `changes_tab.py`: connect `setting_changed` so toggling `graph.show_lanes`, `graph.show_avatars`, `staging.line_staging.enabled`, or `stash.ui.enabled` immediately updates the UI.  
- **Completion Gate:** `pytest tests/core/test_v1_settings_gates.py`

### Step 3 — Build auto-generated searchable `SettingsDialog` (`src/wrench/ui/dialogs/settings_dialog.py`) & 2-Tier Progressive Help (`rich_help_tooltip.py`, `help_center_dialog.py`)

- Register `help.tooltip_mode` (`CHOICE`, default `"beginner_rich"`, choices `("beginner_rich", "compact_shortcut_only", "off")`, category `"General & UI"`, label `"Tooltip detail level (Beginner Rich Cards with 'Learn More' links vs. Compact)"`) and `help.tooltip_delay_ms` (`INT`, default `500`, min `100`, max `2000`, parent `"help.tooltip_mode"`).  
- Create `src/wrench/ui/widgets/rich_help_tooltip.py` (`attach_help_topic(widget, topic_id)`) rendering the 2-line beginner explanation \+ CLI flag badge \+ `[Read Full Guide (F1) →]` deep-link (`ui-planning.md §5.6`), and `src/wrench/ui/dialogs/help_center_dialog.py` (`F1`) with lazy-loaded offline Markdown topics (`OPT-1`) and `wrench://open-setting/<key>` action links. Create `src/wrench/ui/dialogs/settings_dialog.py` bound to `Ctrl+,` in `MainWindow`:  
- Left sidebar: `QListWidget` listing all distinct `SettingSpec.category` values.  
- Top bar: `QLineEdit` live search filter (filters rows by matching `label`, `description`, or `key`), Scope selector combo-box (`Global Defaults` vs `Repository Override: <current_repo>`), Preset buttons (`Apply Minimalist Local-Only Mode`, `Reset All to Defaults`), and `Export JSON...` / `Import JSON...` buttons.  
- Right pane: `QScrollArea` dynamically rendering a control row per `SettingSpec` (`QCheckBox` for `BOOL`, `QSpinBox` for `INT`, `QComboBox` for `CHOICE`, `QLineEdit` \+ Browse button for `PATH`, `QLineEdit` for `STR`), plus a per-row `Reset` toolbutton and an `"Overridden for this repo"` pill badge when a repo override is active.  
- Automatically disables child controls when `spec.parent_toggle_key` is `False`.  
- **Completion Gate:** `pytest tests/ui/test_settings_dialog.py`

### Forbidden Decisions for Lower-Tier Models

- DO NOT hardcode individual checkboxes in `SettingsDialog` per feature; `SettingsDialog` MUST build its rows dynamically from `SettingsRegistry.list_specs()` so that when `VP-1`..`VP-26` register new `SettingSpec` items, they appear in the Settings menu automatically.  
- DO NOT require an app restart when a user toggles a setting.

### Acceptance Check

- [x] Opening `Ctrl+,` displays all categories, filters settings in real time via the search bar, and clicking "Apply Minimalist Local-Only Mode" immediately hides all Forge/PR/CI widgets and stops background `inotify` and fetch timers without restarting Wrench.

## VP-1 — Multi-Commit Cherry-Pick, Revert, Visual Reset Mode Picker & True Undo Commit Engine (`FR-2.4`, `FR-2.13`, `FR-3.4`)

**Why this position:** Directly extends v1's commit graph context menu and conflict resolution state machine. Community grounding: [GitHub Desktop \#3579](https://github.com/desktop/desktop/issues/3579), [HN Reset UX \#45878578](https://news.ycombinator.com/item?id=45878578). **Prerequisites:** `VP-0` acceptance check passed. **Mandatory UI Spec Reference:** MUST read and implement `ui-planning.md §1.4` (Action Undo Toast), `§5.3` (`CliCommandPreviewBar`), `§6.15` (`ResetModeDialog`), and `§8 Step 28`. **Mandatory Optimizations Reminder for Lower-Tier Models (`DO NOT SKIP`):**

- Cache the resolved gitdir path (`pygit2.Repository(repo_path).path`) on the repository context object rather than re-opening `pygit2.Repository` on every status tick when checking `.git/CHERRY_PICK_HEAD` and `.git/REVERT_HEAD`.  
- Reuse a single `CliCommandPreviewBar` widget footer in `ResetModeDialog` (`ui-planning.md §5.3`) and gate it behind `ui.show_cli_preview_in_dialogs`.

### Step 0 — Repo-state reconciliation

- Inspect `src/wrench/core/write_ops.py`, `src/wrench/core/read_ops.py`, `src/wrench/core/engine.py`, and `src/wrench/ui/tabs/history_tab.py`.


#### Step 0b: Verified Repo Reality (read BEFORE Step 1)

**Verify first (run each; compare to Expected):**
- `grep -rn "cherry" src/wrench --include=*.py | grep -v settings_registry` -> Expected: no output.
- `test -f src/wrench/ui/dialogs/reset_dialog.py && echo EXISTS || echo MISSING` -> Expected: `MISSING`.
- `grep -c '^\s*key="graph.cherry_pick_revert' src/wrench/storage/settings_registry.py` -> Expected: `3` (already registered; do NOT re-register).

**Signature adaptations (override older snippets):**
- `write_ops.cherry_pick_commits(repo_path: Path | str, oids: list[str], *, no_commit: bool = False, record_origin: bool = True, mainline_parent: int | None = None) -> SequencerResult`.
- `write_ops.revert_commits(repo_path: Path | str, oids: list[str], *, no_commit: bool = False, mainline_parent: int | None = None) -> SequencerResult`.
- `write_ops.sequencer_action(repo_path: Path | str, op: str, action: str) -> SequencerResult` (`op` in `cherry-pick|revert`, `action` in `continue|skip|abort`; raise `ValueError` otherwise).
- `write_ops.reset_branch(repo_path: Path | str, target_oid: str, mode: str) -> None` (`mode` in `soft|mixed|hard`; raise `ValueError` otherwise).
- Add `@dataclass class SequencerResult(status: str, conflicted_files: list[str] = field(default_factory=list), message: str = "")` to `core/models.py`, and add `cherry_pick_in_progress: bool = False` and `revert_in_progress: bool = False` to `RepoStatus` (BOTH copies: `models.py` and `engine.py`). Resolve `.git` dir via `core/paths.py::resolve_git_dir(repo.path)`.
- Call `snapshots.maybe_create_safety_snapshot(repo, op_name, ...)` with `"cherry-pick"`, `"revert"`, `"reset"` inside `GitEngine` methods before writing.

**Verified git 2.43 behavior:**
- Conflict: exit 1 + `CHERRY_PICK_HEAD` / `REVERT_HEAD` exists -> use `check=False`, return `SequencerResult("conflict", unmerged_files)` via `git diff --name-only --diff-filter=U`.
- Merge commit without `-m`: if commit has `> 1` parent and `mainline_parent is None`, raise `WrenchGitError("Select a mainline parent (1 or 2)")`; otherwise pass `["-m", str(mainline_parent)]`.
- `--continue`: always run `["-c", "core.editor=true", op, "--continue"]` so no interactive editor spawns.
- Empty pick: exit != 0, state file present, no unmerged files -> return `SequencerResult("empty")` (banner offers Skip).
- `--abort` when idle: exit 128 (`no cherry-pick or revert in progress`) -> treat as success `SequencerResult("aborted")`.
- Revert: always pass `--no-edit`.

**Step 0c (Build `UndoToastWidget` in `src/wrench/ui/widgets/undo_toast.py`):**
- `class UndoToastWidget(QFrame)` with `undo_requested = Signal()`, `dismissed = Signal()`, and `show_toast(self, message: str, *, can_undo: bool, timeout_ms: int = 8000) -> None`. Hide `Undo` button when `can_undo=False`; auto-hide via single-shot `QTimer`.
- Anchor bottom-center on `MainWindow`'s central widget. Undo restores `old_head` (`reset_branch(..., "soft")` for cherry-pick/revert; `"mixed"` + `snapshots.restore_snapshot` for reset). No Undo for `--no-commit` or conflicts.

### Step 1 — Register `VP-1` settings & implement cherry-pick, revert, and sequencer state in `core`

1. In `src/wrench/storage/settings_registry.py`, register:  
   - `commit.undo_button.enabled` (`BOOL`, default `True`, category `"Staging & Commits"`, label `"Show Undo Last Commit button"`)  
   - `reset.show_visual_preview_dialog` (`BOOL`, default `True`, category `"Branches & Stacks"`, label `"Show visual file-impact preview before Reset"`)  
   - `graph.cherry_pick_revert.enabled` (`BOOL`, default `True`, category `"Commit Graph"`, label `"Enable Cherry-Pick and Revert context menu actions"`)  
   - `graph.cherry_pick_revert.default_no_commit` (`BOOL`, default `False`, category `"Commit Graph"`, label `"Stage cherry-pick/revert changes without committing (--no-commit)"`, parent `"graph.cherry_pick_revert.enabled"`)  
   - `graph.cherry_pick_revert.record_origin_x` (`BOOL`, default `True`, category `"Commit Graph"`, label `"Append '(cherry picked from commit ...)' line (-x)"`, parent `"graph.cherry_pick_revert.enabled"`)  
2. In `src/wrench/core/read_ops.py`, add:

```py
@dataclass(frozen=True)
class SequencerState:
    active_op: str | None  # "cherry-pick", "revert", "rebase", "merge", "am", or None
    current_oid: str | None
    todo_remaining: int


def get_sequencer_state(repo_path: str) -> SequencerState: ...
```

   Check `.git/CHERRY_PICK_HEAD`, `.git/REVERT_HEAD`, `.git/rebase-merge/`, `.git/rebase-apply/`, and `.git/MERGE_HEAD` (resolving worktree gitdir via `pygit2.Repository(repo_path).path`).

3. In `src/wrench/core/write_ops.py`, add exact functions:  
   - `cherry_pick_commits(repo_path: str, oids: list[str], no_commit: bool = False, record_origin: bool = True) -> None`: runs `["git", "-C", repo_path, "cherry-pick", *flags, *oids]`.  
   - `revert_commits(repo_path: str, oids: list[str], no_commit: bool = False, mainline_parent: int | None = None) -> None`: runs `["git", "-C", repo_path, "revert", "--no-edit", *flags, *oids]`.  
   - `sequencer_action(repo_path: str, op: str, action: str) -> None`: where `op in ("cherry-pick", "revert")` and `action in ("continue", "skip", "abort")`, running `["git", "-C", repo_path, op, f"--{action}"]`.  
   - `reset_branch(repo_path: str, target_oid: str, mode: str) -> None`: where `mode in ("soft", "mixed", "hard")`, running `["git", "-C", repo_path, "reset", f"--{mode}", target_oid]`.  
4. Expose all four methods on `src/wrench/core/engine.py`, calling `self.snapshots.maybe_create_safety_snapshot()` before `cherry_pick_commits`, `revert_commits`, and `reset_branch`.  
- **Completion Gate:** `pytest tests/core/test_cherry_pick_revert.py`

### Step 2 — Build `src/wrench/ui/dialogs/reset_dialog.py` & wire `HistoryTab`

1. Create `src/wrench/ui/dialogs/reset_dialog.py` with class `ResetModeDialog(QDialog)`:  
   - Shows three radio cards for `--soft`, `--mixed`, and `--hard` with plain-English explanations and exact counts of staged/modified files that will be kept, unstaged, or discarded.  
   - Includes a `"Don't show this preview again (always use selected mode)"` checkbox that sets `reset.show_visual_preview_dialog = False`.  
2. In `src/wrench/ui/tabs/history_tab.py`, add multi-row selection support (`QAbstractItemView.ExtendedSelection`) and context menu actions for `Cherry-Pick Selected Commits`, `Revert Selected Commits`, and `Reset Current Branch to Here...` (hidden when `graph.cherry_pick_revert.enabled` is `False`).  
3. Add a sequencer status bar at the top of `HistoryTab` and `ChangesTab` when `get_sequencer_state().active_op in ("cherry-pick", "revert")` with `Continue`, `Skip`, and `Abort` buttons.  
- **Completion Gate:** `pytest tests/ui/test_reset_and_sequencer_ui.py`

### Step 3 — Implement True Undo Commit Engine, Edge-Case Classifier, Draft Restoration & 1-Click Redo (`FR-2.13`)

**Why `MainWindow._on_undo_last_commit` (`git reset --soft HEAD~1`) must be replaced:**
Currently `MainWindow._on_undo_last_commit` (`src/wrench/ui/main_window.py:2349`) blindly shells out to `git reset --soft HEAD~1`. That implementation fails or misbehaves in 6 critical scenarios:
1. **Root / Initial Commit Crash (`parent_count == 0`):** On a repository with only 1 commit, `HEAD~1` does not exist and `git reset --soft HEAD~1` exits 128 (`fatal: ambiguous argument 'HEAD~1': unknown revision`).
2. **Amended Commit Loss (`HEAD@{0}` action starts with `commit (amend)`):** Running `reset --soft HEAD~1` after amending a commit destroys the pre-amend commit boundary instead of offering to restore `HEAD@{1}` (the pre-amend commit) while keeping only the amended delta staged.
3. **Merge Commit Blindness (`parent_count >= 2`):** Silently resetting a merge commit to `HEAD~1` drops `MERGE_HEAD` / second-parent history without warning.
4. **Already-Pushed Commit Danger (`ahead == 0` with upstream tracking branch):** Resetting a commit that has already been pushed to the remote rewrites published history without warning or offering a safe `git revert --no-edit HEAD` alternative.
5. **Lost Commit Message Draft:** Undoing a commit stages its files in the index, but discards the undone commit's subject and body instead of pre-filling `ChangesTab.commit_msg_input` and `ChangesTab.commit_desc_input`.
6. **No Redo Path:** There is no 1-click Redo button or toast to restore the undone commit OID if the user clicked Undo by mistake.

**Exact Implementation Specification:**
1. **Data Models (`src/wrench/core/models.py` — Append-Only per `FLASH-1`):**
   ```python
   @dataclass(slots=True, frozen=True)
   class UndoCommitInspection:
       head_oid: str
       short_oid: str
       subject: str
       description: str
       author_name: str
       author_email: str
       timestamp: int
       parent_oids: tuple[str, ...]
       is_root_commit: bool          # len(parent_oids) == 0
       is_merge_commit: bool         # len(parent_oids) >= 2
       is_pushed_to_upstream: bool   # upstream exists and ahead == 0
       upstream_name: str | None
       was_amended: bool             # HEAD@{0} reflog message starts with "commit (amend):"
       pre_amend_oid: str | None     # HEAD@{1} old_oid when was_amended is True
       has_staged_changes: bool
       has_unstaged_changes: bool

   @dataclass(slots=True, frozen=True)
   class UndoCommitResult:
       status: str                   # "undone_soft" | "undone_root" | "undone_amend_restored" | "reverted"
       previous_head_oid: str
       new_head_oid: str | None      # None when root commit is undone back to unborn HEAD
       restored_subject: str
       restored_description: str
       snapshot_id: str | None = None
   ```
2. **Pre-Flight Inspection (`src/wrench/core/read_ops.py::inspect_head_for_undo(repo: RepoHandle) -> UndoCommitInspection | None`):**
   - Open `pygit2.Repository(str(repo.path))`. If `py_repo.head_is_unborn`, return `None`.
   - Resolve `head_commit = py_repo[py_repo.head.target]`. Split `head_commit.message` into `subject` (first line) and `description` (remaining lines stripped of leading blank line).
   - Check `parent_oids = tuple(str(p) for p in head_commit.parent_ids)`.
   - Compute `sync = get_branch_sync_status(repo.path)`; set `is_pushed_to_upstream = bool(sync.upstream_name and sync.ahead == 0)`.
   - Inspect `py_repo.references["HEAD"].log()` (`list_reflog(repo, "HEAD", limit=2)`): if entry `0` has message starting with `"commit (amend)"` and `entry[0].old_oid` is non-zero (`!= "0" * 40`), set `was_amended = True` and `pre_amend_oid = str(entry[0].old_oid)`.
   - Check `status = get_status(repo)` for `has_staged_changes` and `has_unstaged_changes`.
3. **True Undo Execution (`src/wrench/core/write_ops.py::undo_last_commit(repo_path: Path | str, *, strategy: str = "auto", pre_amend_oid: str | None = None) -> UndoCommitResult`):**
   - Valid `strategy` values: `"auto"`, `"soft_parent"`, `"unborn_root"`, `"restore_pre_amend"`, `"revert_pushed"`.
   - Before mutating, `GitEngine.undo_last_commit(self, *, strategy: str = "auto", pre_amend_oid: str | None = None, repo: RepoHandle | None = None) -> UndoCommitResult` (AND module-level wrapper `engine.undo_last_commit(repo: RepoHandle, *, strategy: str = "auto", pre_amend_oid: str | None = None) -> UndoCommitResult` plus `GitEngine.inspect_head_for_undo` / `engine.inspect_head_for_undo(repo: RepoHandle) -> UndoCommitInspection | None`, re-exporting `UndoCommitInspection` and `UndoCommitResult` in `src/wrench/core/engine.py`) checks `self.is_feature_enabled("commit.undo_button.enabled", target.path)`, runs `inspect_head_for_undo(target)`, creates a safety snapshot via `snapshots.maybe_create_safety_snapshot(target, "undo-commit")`, and after execution records an `op_log_entries` record (connecting seamlessly with `VP-11` Op-Log Time Machine):
     - **Root Commit (`is_root_commit == True` or `strategy == "unborn_root"`):**
       - Do **NOT** call `git reset --soft HEAD~1`!
       - If on a symbolic branch ref (e.g., `refs/heads/main`), run `write_ops.run_git(repo_path, ["update-ref", "-d", full_head_target_ref])`. This transitions the branch back to an **unborn `HEAD`** while keeping 100% of the root commit's tree staged in `.git/index`!
     - **Amended Commit Restoration (`strategy == "restore_pre_amend"` and `pre_amend_oid`):**
       - Run `write_ops.run_git(repo_path, ["reset", "--soft", pre_amend_oid])`. This restores the original pre-amend commit at `HEAD` and leaves only the amended changes staged in the index.
     - **Pushed Commit Safe Revert (`strategy == "revert_pushed"`):**
       - Run `write_ops.run_git(repo_path, ["revert", "--no-edit", "HEAD"])` (or `["-m", "1"]` if merge commit).
     - **Standard Soft Undo (`strategy in ("auto", "soft_parent")`):**
       - Run `write_ops.run_git(repo_path, ["reset", "--soft", "HEAD~1"])`.
4. **Smart Undo Commit Dialog & Draft Restoration (`src/wrench/ui/main_window.py::_on_undo_last_commit` & `src/wrench/ui/tabs/changes_tab.py`):**
   - Replace the naive `QMessageBox.question` in `MainWindow._on_undo_last_commit` with a smart contextual confirmation flow driven by `engine.inspect_head_for_undo`:
     - If `head_is_unborn` (`inspection is None`): show non-blocking status/toast `"No commits to undo on this branch yet."`
     - If `inspection.is_pushed_to_upstream`: warn clearly that `inspection.short_oid` (`inspection.subject`) has already been pushed to `inspection.upstream_name`, and offer three buttons: **`[Create Revert Commit (Safe)]`**, **`[Soft Undo Locally (Requires Force Push)]`**, and **`[Cancel]`**.
     - If `inspection.was_amended`: offer **`[Undo Amend Only (Restore Pre-Amend Commit)]`**, **`[Uncommit Entire Commit to Staged]`**, and **`[Cancel]`**.
     - If `inspection.is_merge_commit`: warn that undoing merge commit `inspection.short_oid` will reset to first parent (`HEAD~1`) and drop the merge parent link.
     - If `inspection.is_root_commit`: inform the user that undoing the initial commit will return the branch to an unborn state with all files kept staged.
   - **Automatic Commit Message Draft Restoration (`ChangesTab.restore_undone_commit_draft(subject: str, description: str)`):**
     - Immediately after `undo_last_commit` succeeds (for `"undone_soft"`, `"undone_root"`, or `"undone_amend_restored"`), if `ChangesTab.commit_msg_input.text().strip()` is empty, populate `commit_msg_input.setText(result.restored_subject)` and `commit_desc_input.setPlainText(result.restored_description)` (and uncheck `amend_cb`). If a draft already exists, preserve the user's draft and append if different.
   - **1-Click Redo via `UndoToastWidget`:**
     - Display `self.undo_toast.show_toast(f"Undid commit {inspection.short_oid} ('{inspection.subject}')", can_undo=True)` where the action button says **`Redo Commit`** (`git reset --soft <previous_head_oid>`).
- **Completion Gate:** `pytest tests/core/test_cherry_pick_revert.py tests/ui/test_reset_and_sequencer_ui.py tests/unit/test_no_shortcuts_guard.py`

### Forbidden Decisions for Lower-Tier Models

- DO NOT check `.git/CHERRY_PICK_HEAD` by hardcoding `os.path.join(repo_path, ".git", ...)`; always use `pygit2.Repository(repo_path).path` (or `resolve_git_dir(repo.path)`) so linked worktrees (`VP-3`) work properly.
- DO NOT run `git reset --soft HEAD~1` on a 1-commit root repository (`len(head_commit.parent_ids) == 0`); always use `git update-ref -d <symbolic_head_ref>` so initial commits undo cleanly back to an unborn branch with all files kept staged.
- DO NOT discard the undone commit's message; always restore `restored_subject` and `restored_description` into `ChangesTab`'s commit composer inputs.

### Acceptance Check

- [ ] Multi-selecting commits and running Cherry-Pick or Revert works end-to-end; conflict states show Continue/Skip/Abort buttons; True Undo Commit handles root commits (1 commit in repo), amended commits (`HEAD@{1}`), merge commits, and pushed commits (offering safe Revert vs local Soft Undo), automatically restores the undone commit's subject & description into `ChangesTab`, and allows 1-click Redo from `UndoToastWidget`; disabling `graph.cherry_pick_revert.enabled` or `commit.undo_button.enabled` in Settings hides the corresponding UI immediately.

## VP-2 — Visual Interactive Rebase & Drag-to-Reorder (`FR-3.5`, `FR-10.1`)

**Why this position:** Builds on `VP-1`'s sequencer banner to deliver visual interactive rebase (`git rebase -i`). **Prerequisites:** `VP-1` acceptance check passed. **Mandatory UI Spec Reference:** MUST read and implement `ui-planning.md §6.16` (`InteractiveRebaseDialog`), `§5.3` (`CliCommandPreviewBar`), and `§8 Step 29`. **Mandatory Optimizations Reminder for Lower-Tier Models (`DO NOT SKIP`):**

- Load only the commits in the range `base_oid..HEAD` via `pygit2` topological walk (capped at `1000` commits) and render rows in `InteractiveRebaseDialog` without spawning any subprocesses until the user clicks `Start Rebase`.

### Step 0 — Repo-state reconciliation

- Inspect `src/wrench/core/write_ops.py` and `src/wrench/ui/tabs/history_tab.py`.

### Step 1 — Register `VP-2` settings & create `src/wrench/core/rebase_sequencer.py`

1. In `src/wrench/storage/settings_registry.py`, register:  
   - `rebase.interactive_ui.enabled` (`BOOL`, default `True`, category `"Branches & Stacks"`, label `"Enable Visual Interactive Rebase UI"`)  
   - `rebase.autostash` (`BOOL`, default `True`, category `"Branches & Stacks"`, label `"Automatically stash and pop dirty working tree during rebase (--autostash)"`, parent `"rebase.interactive_ui.enabled"`)  
   - `rebase.autosquash` (`BOOL`, default `True`, category `"Branches & Stacks"`, label `"Automatically reorder fixup!/squash! commits (--autosquash)"`, parent `"rebase.interactive_ui.enabled"`)  
2. Create `src/wrench/core/rebase_sequencer.py`:

```py
@dataclass
class RebaseTodoEntry:
    action: str  # "pick", "reword", "edit", "squash", "fixup", "drop"
    oid: str
    short_oid: str
    summary: str
    author: str
    new_message: str | None = None
```

   - Implement `list_commits_for_interactive_rebase(repo_path: str, base_oid: str) -> list[RebaseTodoEntry]` using `pygit2` topological walk in oldest-first order (`git rebase -i` order).  
   - Implement `run_interactive_rebase(repo_path: str, base_oid: str, entries: list[RebaseTodoEntry], autostash: bool = True, autosquash: bool = True) -> None`:  
     - Writes a JSON instruction file to a temporary directory and sets `GIT_SEQUENCE_EDITOR` and `GIT_EDITOR` to `sys.executable -m wrench.core.rebase_editor_helper <json_file_path>`.  
     - Create `src/wrench/core/rebase_editor_helper.py` which Git invokes during `git rebase -i`: when passed a path ending in `git-rebase-todo`, it writes the `action short_oid summary` lines; when passed `COMMIT_EDITMSG`, it writes the corresponding `new_message` for `reword`/`squash`.  
- **Completion Gate:** `pytest tests/core/test_interactive_rebase.py`

### Step 2 — Build `src/wrench/ui/dialogs/interactive_rebase_dialog.py`

- Create `InteractiveRebaseDialog(QDialog)` with drag-and-drop row reordering (`QTableWidget` with `InternalMove`), per-row `QComboBox` for `pick`/`reword`/`edit`/`squash`/`fixup`/`drop`, inline message editor popup when `reword` or `squash` is chosen, and a validation rule preventing the top row from being set to `squash` or `fixup`.  
- Wire `"Interactive Rebase from Here..."` into `HistoryTab` commit context menu (hidden if `rebase.interactive_ui.enabled` is `False`).  
- **Completion Gate:** `pytest tests/ui/test_interactive_rebase_dialog.py`

### Forbidden Decisions for Lower-Tier Models

- DO NOT manipulate commit parents manually in `pygit2` to simulate interactive rebase; ALWAYS delegate to `git rebase -i` via `GIT_SEQUENCE_EDITOR` so hooks, conflict markers, and reflogs behave identically to CLI Git.

### Acceptance Check

- [x] Reordering commits, squashing two commits, rewording a commit, and dropping a commit via `InteractiveRebaseDialog` rewrites history cleanly and takes a pre-op snapshot if `safety.pre_op_snapshot.enabled` is `True`.

**Status:** Completed (`rebase_sequencer.py`, `rebase_editor_helper.py`, `interactive_rebase_dialog.py`, `tests/core/test_interactive_rebase.py`, `tests/ui/test_interactive_rebase_dialog.py`).

### VP-2.5 — Signature Visual Identity, SVG Vector Icon Engine, 4-Cell Context Bar, Launchpad & 3-Column Neon Graph IDE

**Implements:** `FR-3.16`, `FR-3.17`, `FR-11.7`, `FR-11.8`, `FR-11.9`, `FR-11.10`, `ui-planning.md §6.29`
**Feature Toggle Keys (`SettingsRegistry`):**
* `graph.include_remote_branches` (`True`, category `"Commit Graph & History"`)
* `graph.show_wip_row` (`True`, category `"Commit Graph & History"`)
* `ui.history_three_column_layout` (`True`, category `"General & UI"`)
* `ui.show_context_header_bar` (`True`, category `"General & UI"`)
* `ui.show_empty_state_launchpad` (`True`, category `"General & UI"`)

**Mandatory Execution Steps (Execute in exact numerical order per `FLASH-7`):**

* **Step 1: Built-In Tintable SVG Vector Icon Registry (`src/wrench/ui/icons.py` — `FR-11.8`)**
  * Create `src/wrench/ui/icons.py` using `PySide6.QtSvg.QSvgRenderer` (or `QPainterPath` fallback if `QtSvg` is unavailable) + `QPainter` + `@lru_cache(maxsize=256)`.
  * Define crisp 24×24 SVG vector templates for: `repo`, `branch`, `merge`, `laptop`, `cloud`, `github`, `tag`, `stash`, `pop`, `fetch`, `pull`, `push`, `undo`, `redo`, `terminal`, `folder`, `folder_open`, `file_code`, `check`, `warning`, `search`, `sliders`, `external_link`, `copy`, `plus`, `close`.
  * Expose `get_icon(name: str, color: str = "#cdd6f4", size: int = 16) -> QIcon` and `get_pixmap(name: str, color: str = "#cdd6f4", size: int = 16) -> QPixmap` so every button, branch pill, and tree item in Wrench renders crisp vector icons with zero blank buttons or missing Linux icon-theme glyphs.

* **Step 2: 4-Tier Catppuccin `QPalette` & Total QSS Chrome Overhaul (`src/wrench/ui/theme.py` — `FR-11.7`)**
  * Implement `build_catppuccin_palette(theme_name: str) -> QPalette` setting all 18 `QPalette.ColorRole` values (`Window` = `#181825` Mantle, `WindowText` = `#cdd6f4`, `Base` = `#1e1e2e` Base, `AlternateBase` = `#181825`, `ToolTipBase` = `#11111b`, `ToolTipText` = `#cdd6f4`, `PlaceholderText` = `#6c7086`, `Text` = `#cdd6f4`, `Button` = `#313244` Surface0, `ButtonText` = `#cdd6f4`, `BrightText` = `#f38ba8`, `Link` = `#89b4fa`, `Highlight` = `#313244`, `HighlightedText` = `#89b4fa`) for both `mocha` and `latte`.
  * Update `apply_theme(app: QApplication, theme_name: str)` to call `app.setStyle("Fusion")`, `app.setPalette(build_catppuccin_palette(theme_name))`, and apply the complete 4-Tier QSS stylesheet (`ui-planning.md §6.29.1`) covering `QMainWindow`, `QDialog`, `QWidget`, flat uppercase `QHeaderView::section` (no 3D bevels), `1px` `#313244` `QSplitter::handle`, `2px` `#89b4fa` underlined `QTabBar::tab:selected`, and `8px` pill `QScrollBar` thumbs with zero stepper arrows.

* **Step 3: Multi-Branch & Remote DAG Walk + Ahead/Behind Sync Metadata (`src/wrench/core/models.py` & `src/wrench/core/read_ops.py` — `FR-3.16`)**
  * In `src/wrench/core/models.py` (append-only per `FLASH-1`):
    * Add `BranchSyncStatus(branch_name: str, upstream_name: str | None, ahead: int = 0, behind: int = 0, is_detached: bool = False)`.
    * Add `RefSidebarTree(local_branches: tuple[BranchInfo, ...], remote_branches: tuple[BranchInfo, ...], tags: tuple[TagInfo, ...], stashes: tuple[StashEntry, ...])`.
  * In `src/wrench/core/read_ops.py`:
    * Fix `get_commit_log(repo_path, ..., all_branches=True)`:
      * When `all_branches=True` (and `graph.include_remote_branches` is `True`), push `HEAD`, all `refs/heads/*`, all `refs/remotes/*` (excluding `/HEAD` symrefs like `refs/remotes/origin/HEAD`, sorted by commit time descending and capped at `150` remote tips so 300+ branch repos walk in `< 35 ms`), and peeled `refs/tags/*` into the `pygit2` walker!
      * Build `ref_map` with explicit source prefixes (`"local:main"`, `"remote:origin/main"`, `"remote:origin/assets/pr-10949"`, `"tag:v1.0"`, `"HEAD"`). Always omit `refs/remotes/<remote>/HEAD` symrefs so duplicate pills are never drawn.
    * Add `get_branch_sync_status(repo_path: Path) -> BranchSyncStatus` and `get_ref_sidebar_tree(repo_path: Path) -> RefSidebarTree` in `read_ops.py` and expose on `GitEngine` (`engine.py`).

    * **Enforce `OPT-11` (`libgit2` 32 MB Cache Cap & Zero Stale Repo Handles):**
      * Add `configure_libgit2_memory_limits(max_cache_mb: int = 32) -> None` in `src/wrench/core/read_ops.py` calling `pygit2.settings.cache_max_size(max_cache_mb * 1024 * 1024)` (and setting `pygit2.settings.mwindow_mapped_limit = 64 * 1024 * 1024` inside a `try/except AttributeError` guard) and invoke it in `GitEngine.__init__()`.
      * Ensure every function in `read_ops.py` opens `pygit2.Repository(str(repo_path))` as a local variable and allows it to go out of scope immediately upon return (never storing persistent `pygit2.Repository` instances on `self`), freeing `mmap` packfile windows immediately.

* **Step 4: Segmented 4-Cell Top Context Bar, Collapsible Git Terminal Drawer & Single Status Bar (`src/wrench/ui/widgets/context_header_bar.py` & `src/wrench/ui/main_window.py` — `FR-11.9`)**
  * Create `ContextHeaderBar(QFrame)` (`height: 48px`, `#11111b` Crust background, `1px solid #313244` borders):
    * **Cell 1 (`RepoContextCell`):** `repo` SVG icon + `Current repository` (`10px` `#a6adc8`) + bold `<repo_name> ▾`, emitting `repo_selector_clicked()`.
    * **Cell 2 (`BranchContextCell`):** `branch` SVG icon + `Current branch` (`10px` `#a6adc8`) + bold `<branch_name> ▾` + inline `N↑ M↓` badge, emitting `branch_selector_clicked()`.
    * **Cell 3 (`SyncActionCell`):** Dynamic SVG button (`Fetch origin` / `Pull origin (N↓)` / `Push origin (N↑)` / `Sync branch (N↑ M↓)` / `Publish branch` + `"Last fetched..."` subtitle), emitting `sync_requested(action_kind: str)`.
    * **Cell 4 (`QuickActionsStrip`):** Right-aligned SVG icon+label buttons for `[Undo]`, `[Pull]`, `[Push]`, `[Stash]`, `[Pop]`, `[>_ Terminal]`, and `[Command Palette (Ctrl+K)]`.
  * Create `GitTerminalDrawer(QFrame)` (`180px` collapsible bottom drawer toggled by `[>_ Terminal]` or `` Ctrl+` ``) showing timestamped `git` command output history and a quick `git <subcommand>` input box (`shell=False`).
  * Consolidate the duplicate bottom status bars in `MainWindow` into a single `24px` `#11111b` status bar.

* **Step 5: Edge-to-Edge `ChangesView`, Dual-Gutter `DiffViewer` & `ZeroChangesLaunchpadWidget` (`src/wrench/ui/changes_view.py` — `FR-11.10`)**
  * Remove the redundant internal repo/branch header (and broken blank button) from `ChangesView`.
  * Set left sidebar `contentsMargins(0, 0, 0, 0)` and `spacing(0)` with `#181825` Mantle background; remove the `QGroupBox("Commit")` border; make `[Commit to <branch>]` a full-width `36px` primary button (`#89b4fa` fill when enabled, `#313244` when disabled).
  * Implement `ZeroChangesLaunchpadWidget(QWidget)` (`ui-planning.md §6.29.4`) with the 4 SVG-icon Bordered Action Cards (Dynamic Remote Sync Card, Open in Terminal/Editor, Show in File Manager, View History / Command Palette) + rotating Linus/Git quote at the bottom, shown whenever `total_changes == 0`.
  * Upgrade `DiffViewer` with a `#181825` dual line-number gutter (`old | new`) and `3px` solid `#a6e3a1` / `#f38ba8` addition/deletion bars.

* **Step 6: GitKraken-Class 3-Column `HistoryView`, Left `BRANCH / TAG` Connector Column & Neon Avatar Graph (`src/wrench/ui/history_view.py` — `FR-3.17`)**
  * Restructure `HistoryView` into a 3-column horizontal `QSplitter` (`0px` margins, `1px` `#313244` handles):
    1. **Left `RefsSidebarWidget` (`230px`, `#181825` Mantle):** Search filter + collapsible `QTreeWidget` with `LOCAL (N)` (`laptop` SVG + `N↑ M↓` pills), `REMOTE (N)` (`cloud` SVG, grouped hierarchically into `/` folder nodes like `origin` ➔ `assets` ➔ `pr-10949`), `TAGS (N)` (`tag` SVG), and `STASHES (N)` (`stash` SVG). Clicking any ref scrolls the center graph to that commit OID; double-clicking a local branch checks it out.
    2. **Center Full-Height Neon Commit Graph (`#1e1e2e` Base, `rowHeight=34px`):**
       * Columns: `BRANCH / TAG` (`175px`) | `GRAPH` (`140px`) | `COMMIT MESSAGE` (`stretch`) | `AUTHOR` (`140px`) | `DATE` (`130px`) | `SHA` (`85px`).
       * **Dedicated `BRANCH / TAG` Left Column + Horizontal Connector Wire:** Render rounded branch/tag pills (`laptop` SVG for `local:`, `cloud` SVG for `remote:`, `tag` SVG for `tag:`) inside the `BRANCH / TAG` column and draw a `1.5px` `lane_color` horizontal connector line from the pill right into the commit's node in the `GRAPH` column!
       * **`// WIP` Virtual Top Row:** When uncommitted changes exist and `graph.show_wip_row` is `True`, insert Row 0 (`// WIP — N uncommitted changes`) with a dashed lane line to `HEAD`.
       * **12% Alpha Lane-Colored Row Gradient Tint:** Paint a horizontal `QLinearGradient` (`rgba(lane_color, 36)` ➔ `rgba(lane_color, 6)`) behind each row matching its active lane color.
       * **Avatar-Inside-Node Rendering:** Paint `2.2px` antialiased cubic Bézier lanes and draw a **`20px × 20px` circular author avatar / 2-letter initials badge framed by a glowing `2px` `lane_color` ring** at `(lane_x, row_center_y)`.
    3. **Right `CommitInspectorDock` (`380px`, `#181825` Mantle):** Commit SHA + `[Copy SHA]` + clickable parent SHAs, commit message card, author/committer header card, `[≡ Path | 🌿 Tree]` file list with `+N -M` diffstats, and integrated dual-gutter `DiffViewer`.

       * **`OPT-11` Pure-Delegate Painting & Shared Avatar `QPixmap` LRU Cache (Zero `setCellWidget`):**
         * **FORBIDDEN:** Do NOT call `setCellWidget()` or `setIndexWidget()` anywhere in `HistoryView`! Instantiating child `QWidget`s per commit row wastes 40+ MB of RAM and is blocked by `test_no_shortcuts_guard.py`.
         * Implement `CommitGraphRowDelegate(QStyledItemDelegate)` that paints the `12%` alpha row gradient tint, the `BRANCH / TAG` pills + `1.5px` horizontal connector wires, the `2.2px` cubic Bézier lanes, and the `20px` circular avatar nodes in a single C++ `QPainter` pass.
         * Cache rendered circular avatar/initials `QPixmap`s in `AvatarPixmapCache` (`OrderedDict` LRU with `maxsize=128` keyed by `(author_email.lower(), size_px, ring_color_hex)`).

* **Step 7: Automated Verification Gate (`tests/unit/test_vp25_graph_and_sync.py` & `tests/ui/test_vp25_visual_identity.py`)**
  * Unit tests (`tmp_path` Git repo with local `main` + simulated `refs/remotes/origin/main` 1 commit ahead + `refs/remotes/origin/assets/pr-10949` branched off):
    * Verify `get_commit_log(..., all_branches=True)` walks `origin/main` and `origin/assets/pr-10949` even when only 1 local branch exists!
    * Verify `ref_map` contains `"remote:origin/main"`, `"remote:origin/assets/pr-10949"`, and `"local:main"`, and omits `"remote:origin/HEAD"`.
    * Verify `get_branch_sync_status` reports `behind=1, ahead=0`.
  * Headless UI tests (`QT_QPA_PLATFORM=offscreen`, zero blocking `.exec()` calls per `FLASH-4`):
    * Verify `icons.get_icon("branch", "#89b4fa")` returns a non-null `QIcon` with non-empty pixmap.
    * Verify `build_catppuccin_palette("mocha")` sets `QPalette.ColorRole.Window` to `#181825` and `Base` to `#1e1e2e` (never `#2a2a2a`).
    * Verify `ContextHeaderBar` updates its repo, branch, and `Pull origin (1↓)` / `Push origin (N↑)` state and toggles `GitTerminalDrawer`.
    * Verify `ChangesView` shows `ZeroChangesLaunchpadWidget` with 4 action cards when clean, and switches to `DiffViewer` when files are modified.
    * Verify `HistoryView` instantiates the 3-column splitter (`RefsSidebarWidget`, center graph table with `BRANCH / TAG` column, `CommitInspectorDock`), populates hierarchical remote folders (`origin -> assets -> pr-10949`), renders the `// WIP` virtual row when dirty, and jumps to the target commit when a sidebar ref is clicked.

---

## VP-2.6 — Rich Repository Switcher Popover (Live Missing-Repo Sync), Adjustable Console Splitter, Clean-State Select-All Guard, Multi-Repo Workspace (`(repo)` Tab Badges), Dedicated Per-Repo Launchpad Tab, Real Progress Bar (with Log Dropdown), `wrench-debug --detailed` Flight Recorder & `"Help, I Messed Up Bad..."` Disaster Recovery Engine (`FR-1.19`, `FR-1.20`, `FR-11.12`–`11.15`)

**Why this position:** Directly upgrades `VP-2.5`'s top context bar, tab shell, console drawers, launchpad, progress feedback, diagnostic observability, and emergency last-resort recovery based on live desktop UI inspection, turning Wrench from a single-repo window into a multi-repository IDE shell with real streaming progress, total diagnostic visibility, and an unbreakable `"Help, I Messed Up Bad..."` rescue engine.
**Implements:** `FR-1.19`, `FR-1.20`, `FR-11.12`, `FR-11.13`, `FR-11.14`, `FR-11.15`, `ui-planning.md §6.30`, `§8 Step 30b`.
**Split into Four Atomic Sub-Phases for Fast/Lower-Tier Models (`VP-2.6a`, `VP-2.6b`, `VP-2.6c`, and `VP-2.6d`):**
- **`VP-2.6a` (Steps 1–3):** Clean-State `select_all_cb` Auto-Hide Guard (`ChangesTab`), Drag-Resizable In-App Console Splitter (`GitTerminalDrawer` + `ActivityLogBar`), and Catppuccin `RepoSwitcherPopover` with Proactive Missing-Repo Live Sync & Recovery (zero silent failures).
- **`VP-2.6b` (Steps 4–6):** Multi-Repository Concurrent Workspace (`RepoWorkspaceSession` manager in `MainWindow`), Circular-Bracket `(repo-name)` Badges on Every Tab (`TabContainer` / `TabButton`), and Dedicated Per-Repo GitKraken-Style `RepoLaunchpadTab`.
- **`VP-2.6c` (Steps 7–8):** Real Multi-Phase Git Progress Telemetry Bar with Expandable Live Log Dropdown (`ProgressEvent`, phase-weighted `parse_git_progress_event`, `_Dispatcher` event forwarding, and `BusyOperationDialog` log drawer) AND `wrench-debug --detailed` Full-System Diagnostic Flight Recorder (`src/wrench/core/detailed_telemetry.py`).
- **`VP-2.6d` (Steps 9–10):** **`"Help, I Messed Up Bad..."`** (`Help` dropdown menu & `Ctrl+Shift+H`) **6-Category Report-Style Git Disaster Recovery Wizard**, **30 Automated Real-World Disaster Playbooks** (organized into 6 Report-Page categories: *Push/Upload & LFS Loops*, *Lost Work & Hard Resets*, *Tangled History & Merges*, *Files/.gitignore/Submodules & Grey Folders*, *Corrupt `.git`/Locks/Permissions & Signing*, and *Out-of-Standard Nuclear Re-Clone*), and the **"Out-of-Standard" Clean-Slate Re-Clone & Working-Tree File Transplant Engine** (`src/wrench/core/recovery/disaster_recovery.py` & `src/wrench/ui/recovery/disaster_recovery_dialog.py`).

**Feature Toggle & Preference Keys (`SettingsRegistry` — `src/wrench/storage/settings_registry.py`):**
* `ui.terminal_drawer_height_px` (`INT`, default `220`, min `110`, max `800`, category `"General & UI"`, label `"Embedded Git Terminal drawer height (px)"`)
* `ui.activity_log_height_px` (`INT`, default `160`, min `80`, max `600`, category `"General & UI"`, label `"Expandable Activity Log drawer height (px)"`)
* `ui.tabs_show_repo_name_mode` (`CHOICE`, default `"always"`, choices `["always", "when_multiple_repos_open", "never"]`, category `"General & UI"`, label `"Show repository name in circular brackets (repo) on workspace tabs"`)
* `ui.multi_repo_workspace.enabled` (`BOOL`, default `True`, category `"General & UI"`, label `"Allow opening multiple repositories simultaneously across workspace tabs"`)
* `ui.repo_launchpad_tab.enabled` (`BOOL`, default `True`, category `"General & UI"`, label `"Show dedicated per-repository Launchpad overview tab"`)
* `ui.progress_dialog_auto_expand_logs_on_error` (`BOOL`, default `True`, category `"General & UI"`, label `"Automatically expand detailed log dropdown in progress dialog on warning or error"`)
* `recovery.keep_out_of_standard_backup_archive` (`BOOL`, default `True`, category `"Safety & Recovery"`, label `"Keep a backup archive of the old repository folder after an Out-of-Standard Clean-Slate Re-Clone until manually deleted"`)
* `recovery.mommy_scolding_persona.enabled` (`BOOL`, default `True`, category `"Safety & Recovery"`, label `"Enable 'Scolding From Mommy' persona & disappointment meter in 'Help, I Messed Up Bad...' disaster recovery"`)
* `recovery.live_background_health_pulse.enabled` (`BOOL`, default `True`, category `"Safety & Recovery"`, label `"Run lightweight live forensic health pulse after failed commands and show 'Mommy found N mess(es)' status-bar pill"`)

### Step 0 — Repo-state reconciliation

- Inspect `src/wrench/ui/main_window.py` (`_init_ui` at L347, `_on_repo_selector_menu` at L1777, `_switch_to_repo` at L1816, `_toggle_terminal_drawer` at L2309), `src/wrench/ui/widgets/context_header_bar.py` (`RepoContextCell` at L51, `GitTerminalDrawer` at L553), `src/wrench/ui/widgets/activity_log.py` (`ActivityLogBar` at L130), `src/wrench/ui/tabs/changes_tab.py` (`select_all_cb` at L368, `refresh` at L1056, `_update_select_all_state` at L1283), `src/wrench/ui/tabs/tab_bar.py` (`TabMetadata` at L41, `TabButton` at L54, `TabContainer`), and `src/wrench/storage/repo_registry.py`.

#### Step 0b: Verified Repo Reality (read BEFORE Step 1)

**Verify first (run each; compare to Expected):**
- `grep -n "_on_repo_selector_menu" src/wrench/ui/main_window.py` -> Expected: line `~1777` using `menu = QMenu(self)` and `if rec.is_missing: continue` (silently skipping missing repos!).
- `grep -n "setFixedHeight" src/wrench/ui/widgets/context_header_bar.py src/wrench/ui/widgets/activity_log.py` -> Expected: `GitTerminalDrawer` has `self.setFixedHeight(180)` and `ActivityLogBar.scrollback` has `self.scrollback.setFixedHeight(160)`.
- `grep -n "select_all_cb" src/wrench/ui/tabs/changes_tab.py` -> Expected: `self.select_all_cb` is never hidden when `total_files == 0`.
- `grep -n "repo_path: str" src/wrench/ui/tabs/tab_bar.py` -> Expected: `TabMetadata` ALREADY stores `repo_path: str` and deduplicates by `(tab_type, repo_path, entity_id)`.

---

### Sub-Phase `VP-2.6a` — Clean-State Select-All Guard, Drag-Resizable Console & Rich `RepoSwitcherPopover` with Live Missing-Repo Recovery

**Status:** Completed (`changes_tab.py`, `changes_view.py`, `history_tab.py`, `history_view.py`, `detail_panel.py`, `settings_dialog.py`, `settings_registry.py`, `repo_registry.py`, `repo_switcher_popover.py`, `context_header_bar.py`, `activity_log.py`, `inotify_watcher.py`, `polling_fallback.py`, `main_window.py`, `theme.py`, `icons.py`, `tests/ui/test_repo_switcher_and_console_ui.py`, `tests/unit/ui/test_activity_log.py`).

#### Step 1 — Hide & Disable `select_all_cb` in `ChangesTab` When `total_files == 0` (`src/wrench/ui/tabs/changes_tab.py`)

1. **Problem Observed in Live GUI:** When a repository has 0 uncommitted changes (`total_files == 0`), `ChangesTab` still renders `[ ] 0 changed files` with a visible interactive `SelectAllCheckBox` at the top-left above an empty black file list pane.
2. **Exact Fix in `src/wrench/ui/tabs/changes_tab.py`:**
   - In `ChangesTab._init_ui()` (around L368): initialize `self.select_all_cb.setVisible(False)` and `self.select_all_cb.setEnabled(False)` by default until files > 0 are loaded.
   - In `ChangesTab.refresh()` (around L1056–1070):
     - When `total_files == 0`:
       ```python
       self.select_all_cb.setVisible(False)
       self.select_all_cb.setEnabled(False)
       with QSignalBlocker(self.select_all_cb):
           self.select_all_cb.setCheckState(Qt.CheckState.Unchecked)
       ```
     - When `total_files > 0`:
       ```python
       self.select_all_cb.setVisible(True)
       self.select_all_cb.setEnabled(True)
       ```
   - In `ChangesTab._show_clean_state()`, `ChangesTab._show_zero_repos_state()`, and `ChangesTab._update_select_all_state()`: ensure `self.select_all_cb.setVisible(self.files_list.count() > 0)` and `self.select_all_cb.setEnabled(self.files_list.count() > 0)` are enforced consistently.

#### Step 2 — Make In-App Console (`GitTerminalDrawer` & `ActivityLogBar`) Drag-Resizable with Height Persistence (`FR-11.12`)

1. **Register Settings in `src/wrench/storage/settings_registry.py`:**
   - Register `ui.terminal_drawer_height_px` (`INT`, default `220`, min `110`, max `800`) and `ui.activity_log_height_px` (`INT`, default `160`, min `80`, max `600`).
2. **Upgrade `GitTerminalDrawer` (`src/wrench/ui/widgets/context_header_bar.py`):**
   - Remove `self.setFixedHeight(180)`. Set `self.setMinimumHeight(110)` and `self.setMaximumHeight(800)`, with initial height loaded from `ui.terminal_drawer_height_px` (default `220`).
   - Add a `5px` top drag-resize grip widget (`_DrawerResizeGrip(QFrame)` with `self.setCursor(Qt.CursorShape.SizeVerCursor)`) at the top of `GitTerminalDrawer`'s `QVBoxLayout`:
     - On `mousePressEvent` (`Qt.MouseButton.LeftButton`), record `self._drag_start_global_y = event.globalPosition().toPoint().y()` and `self._drag_start_height = drawer.height()`.
     - On `mouseMoveEvent`, compute `delta_y = self._drag_start_global_y - event.globalPosition().toPoint().y()`, clamp `new_h = max(110, min(max_allowed_h, self._drag_start_height + delta_y))`, resize drawer/splitter immediately, and emit `height_changed(new_h)`.
     - On `mouseReleaseEvent`, persist `new_h` into `SettingsRegistry` key `ui.terminal_drawer_height_px` (debounced).
   - Add a **`[⤢ Maximize / ⤡ Restore]`** `QToolButton` (`self.maximize_btn`) in `GitTerminalDrawer`'s header toolbar next to `Clear` and `×`:
     - Clicking toggles between the user's saved height (`220px`) and `65%` of `MainWindow.height()`.
3. **Wrap `tab_container` and `terminal_drawer` in a Vertical `QSplitter` in `MainWindow._init_ui()` (`src/wrench/ui/main_window.py`):**
   - Create `self.workspace_console_splitter = QSplitter(Qt.Orientation.Vertical, self)` with `setChildrenCollapsible(False)` and `handleWidth = 4`.
   - Add `self.tab_container` (stretch factor `1`) and `self.terminal_drawer` (stretch factor `0`) to `self.workspace_console_splitter`.
   - When `self.terminal_drawer` is toggled visible, restore splitter sizes `[max(200, total_h - saved_term_h), saved_term_h]`. Connect `splitterMoved` to update `ui.terminal_drawer_height_px`.
4. **Upgrade `ActivityLogBar` (`src/wrench/ui/widgets/activity_log.py`):**
   - Remove `self.scrollback.setFixedHeight(160)` and replace with `self.scrollback.setMinimumHeight(80)`, `self.scrollback.setMaximumHeight(600)`, and a `_DrawerResizeGrip` above `self.scrollback` when expanded, persisting height to `ui.activity_log_height_px`.

#### Step 3 — Build Catppuccin `RepoSwitcherPopover` with Proactive Missing-Repo Sync & Actionable Recovery (`src/wrench/ui/widgets/repo_switcher_popover.py` — `FR-1.19`)

1. **Why `_on_repo_selector_menu` in `main_window.py` Must Be Replaced:**
   - Currently `_on_repo_selector_menu` (`main_window.py:1777`) opens a raw Qt `QMenu` with giant OS checkboxes, zero path subtitles, zero search filter, and **silently skips missing repositories** (`if rec.is_missing: continue` / `if not Path(rec.path).exists(): repo_registry.mark_missing(...); continue`).
   - Worse, in `_switch_to_repo` (`main_window.py:1833`), any error opening a repo is caught by `except Exception as exc: logger.debug(...)`—a silent failure!
2. **Proactive Registry Validation Helper (`src/wrench/storage/repo_registry.py::sync_missing_flags(conn: sqlite3.Connection) -> list[RepoRecord]`):**
   - Add `sync_missing_flags(conn: sqlite3.Connection) -> list[RepoRecord]` in `repo_registry.py`:
     - Iterates all `list_repos(conn)`, checks `p = Path(rec.path)` and verifies `p.is_dir() and ((p / ".git").exists() or (p / "HEAD").is_file())`.
     - If a repo directory was deleted/moved on disk and `not rec.is_missing`, calls `mark_missing(conn, rec.id)` and updates `rec.is_missing = True`.
     - If a previously missing repo directory reappeared on disk and `rec.is_missing`, calls `clear_missing(conn, rec.id)` and updates `rec.is_missing = False`.
     - Returns the synchronized `list[RepoRecord]`.
3. **Create `src/wrench/ui/widgets/repo_switcher_popover.py`:**
   - **`class RepoSwitcherRowWidget(QFrame)` (`height: 48px`, Catppuccin Mocha `#181825` / hover `#313244`, `6px` radius):**
     - **Left Icon (`22px`):** Tintable SVG icon (`icons.get_pixmap("repo")` or `"warning"` in `#f9e2af` if `rec.is_missing`).
     - **Center 2-Line Stack:**
       - **Line 1:** Bold repo `display_name` (`13px`, `#cdd6f4`) + active status pill:
         - If currently active in focused tab: glowing `#89b4fa` `● Active` dot badge.
         - Else if open in background workspace tab (`VP-2.6b`): `#a6e3a1` `OPEN` pill badge.
         - Else if `rec.is_missing`: `#f38ba8` `⚠️ Missing on disk` badge.
       - **Line 2:** Dimmed home-shortened path (`~/Projects/wrench`, `10px` monospace `#a6adc8`) + `· 🌿 <last_branch>` subtitle.
     - **Right Action Buttons (Depending on State):**
       - **For Present Repos (`not rec.is_missing`):**
         - `[+ Tab]` button (`QToolButton`, tooltip `"Open repository alongside current workspace in new tabs"`, visible when `ui.multi_repo_workspace.enabled` is `True` and repo is not yet open) -> emits `open_alongside_requested(rec.path)`.
         - `[×]` button (`QToolButton`, tooltip `"Close repository tabs"` if open, or `"Remove from recent repositories"` if closed) -> emits `close_or_remove_requested(rec.path)`.
       - **For Missing Repos (`rec.is_missing == True`):**
         - **`[Locate…]`** button (`QPushButton`, `24px` height, `#89b4fa`) -> emits `locate_missing_requested(rec.path)`.
         - **`[Remove]`** button (`QPushButton`, `24px` height, `#f38ba8`) -> emits `remove_missing_requested(rec.path)`.
   - **`class RepoSwitcherPopover(QFrame)` (`windowFlags = Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint`, `minWidth = 380`, `maxHeight = 520`):**
     - **Signals:**
       - `repo_selected = Signal(str)` (switches active repo or focuses its tab)
       - `repo_open_alongside_requested = Signal(str)` (opens repo in parallel tabs without closing current repo)
       - `repo_close_workspace_requested = Signal(str)` (closes all tabs belonging to that repo)
       - `repo_locate_requested = Signal(str)` (triggers `QFileDialog` relocation flow for a missing repo)
       - `repo_remove_requested = Signal(str)` (removes repo from `repo_registry` and immediately refreshes popover rows in-place!)
       - `open_folder_requested = Signal()`
       - `clone_repo_requested = Signal()`
       - `discover_repos_requested = Signal()`
       - `assisted_setup_requested = Signal()`
     - **Header Search Input:** `self.search_input = QLineEdit(self)` with `placeholderText="🔍 Filter repositories by name, branch, or path…"` and instant `< 1ms` in-memory row filtering.
     - **Sectioned Scrollable List:**
       - Section 1: `OPEN IN WORKSPACE (N)` (shown when `>= 1` repos are open)
       - Section 2: `RECENT REPOSITORIES (M)`
       - Section 3: `MISSING / MOVED REPOSITORIES (K)` (shown whenever any registered repo has `is_missing == True` — **never silently hidden!**)
     - **Pinned Footer Toolbar (`#11111b` Crust, `1px solid #313244` top border):**
       - `[📁 Open Folder…]`, `[☁️ Clone…]`, `[🔍 Discover…]`, and `[🪄 Assisted Setup…]`.
4. **Live Active-Repo Disappearance Detection & Non-Silent `_switch_to_repo` in `MainWindow` (`src/wrench/ui/main_window.py`):**
   - In `RepoWatcher` (`src/wrench/watcher/inotify_watcher.py`) and `MainWindow`: watch the parent directory of each open repository (`Path(repo_path).parent`). If the open repository directory itself is deleted or moved while Wrench is running:
     - Call `repo_registry.mark_missing(self._conn, repo_path)`.
     - Update `ContextHeaderBar.cell_repo.set_repo_name(f"⚠️ {repo_name} (missing)")`.
     - Trigger `_prompt_missing_repo_recovery(repo_path)` (non-silent banner/dialog offering `Locate Moved Folder…`, `Remove from Wrench`, or `Switch to Another Open Repo`).
   - In `MainWindow._switch_to_repo(self, path: str)`:
     - Replace `except Exception as exc: logger.debug("Failed switching to repo %s: %s", path, exc)` with an explicit `QMessageBox.warning` (guarded in headless tests) displaying the error and offering `[Locate Folder…]` or `[Remove from Registry]`.
- **Completion Gate (`VP-2.6a`):** `pytest tests/ui/test_repo_switcher_and_console_ui.py tests/unit/test_no_shortcuts_guard.py`

---

### Sub-Phase `VP-2.6b` — Multi-Repository Concurrent Workspace, `(repo-name)` Circular-Bracket Tab Badges & Dedicated Per-Repo Launchpad Tab (`FR-1.20`)

**Status:** Completed (`ui/tabs/repo_launchpad_tab.py`, `ui/tabs/tab_bar.py`, `ui/widgets/context_header_bar.py`, `ui/main_window.py`, `ui/main_window_tabs.py`, `ui/main_window_repo_context.py`, `ui/main_window_session.py`, `ui/tabs/changes_tab.py`, `storage/settings_defaults.py`, `tests/ui/test_multi_repo_workspace_ui.py`).

#### Step 4 — Circular Brackets `(repo-name)` on Every Workspace Tab (`src/wrench/ui/tabs/tab_bar.py`)

1. **Requirement:** Every tab in `TabContainer` (`Launchpad`, `Changes`, `History`, `Issues`, `Issue #N`, `Pull Requests`, `PR #N`, `Worktrees`, `💬 Commit <sha>`) must display its owning repository's display name in circular brackets beside the tab title: e.g., `Changes (wrench)`, `History (wrench)`, `Issues (astryx)`, `Issue #14055 (astryx)`, `Pull Requests (astryx)`, `Worktrees (astryx)`, `Launchpad (wrench)`.
2. **Exact Changes in `src/wrench/ui/tabs/tab_bar.py`:**
   - Add `repo_display_name: str = ""` to `TabMetadata` (auto-derived from `Path(repo_path).name` if not passed explicitly).
   - Add `base_label: str` and `repo_display_name: str` tracking on `TabButton` and `TabContainer`:
     - Implement `TabContainer.format_tab_label(self, base_label: str, repo_path: str, repo_display_name: str = "") -> str`:
       - Checks `SettingsRegistry` key `ui.tabs_show_repo_name_mode` (`"always"` | `"when_multiple_repos_open"` | `"never"`).
       - Resolve `r_name = repo_display_name or (Path(repo_path).name if repo_path else "")`.
       - When mode is `"always"` (the default) or (`mode == "when_multiple_repos_open"` and `len(self.get_open_repo_paths()) > 1`):
         - If `r_name` is non-empty and not already suffixed with `f"({r_name})"`, return `f"{base_label} ({r_name})"`.
       - Otherwise return `base_label`.
   - Add `TabContainer.update_tab_repo_labels(self) -> None` and `TabContainer.set_repo_for_tab(self, widget: QWidget, repo_path: str, repo_display_name: str = "") -> None`:
     - Whenever a tab is added, or a repo is switched/opened/closed, or `ui.tabs_show_repo_name_mode` changes in `SettingsRegistry`, recompute and update all `TabButton` labels immediately!
   - Deduplication & Multi-Repo `+` Menu in `TabContainer`:
     - Because `TabMetadata` already keys tabs by `(tab_type, repo_path, entity_id)`, opening `Changes (wrench)` and `Changes (astryx)` creates two distinct tabs in `TabContainer`!
     - Update the `+` (`add_btn`) dropdown menu on `TabContainer`:
       - When 1 repository is open, clicking `+` lists:
         - `🚀 Launchpad (<repo>)`
         - `📝 Changes (<repo>)`
         - `🌿 History (<repo>)`
         - `🎯 Issues (<repo>)`
         - `🔀 Pull Requests (<repo>)`
         - `🌳 Worktrees (<repo>)`
       - When multiple repositories are open (`len(open_repos) > 1`), clicking `+` shows the active tab's repository actions at the top, plus a submenu `Open Tab for Repository ▸` listing each open repository (`wrench ▸`, `astryx ▸`) and `➕ Open Another Repository…`!

#### Step 5 — Build Dedicated Per-Repo GitKraken-Style `RepoLaunchpadTab` (`src/wrench/ui/tabs/repo_launchpad_tab.py`)

1. **Why a Dedicated `RepoLaunchpadTab` Is Needed alongside `ZeroChangesLaunchpadWidget`:**
   - Currently `ZeroChangesLaunchpadWidget` (`src/wrench/ui/changes_view.py:194`) only appears inside the right diff pane of `ChangesTab` when `total_changes == 0`. As soon as a single file is modified in the working tree, the diff viewer replaces the launchpad, leaving the repository with no home/overview dashboard.
   - In multi-repo workflows (like GitKraken's Launchpad), each opened repository needs its own dedicated **`Launchpad (<repo>)`** overview tab (`tab_type="launchpad"`) that lists everything the user can do with that repository and shows live repo health at a glance.
2. **Create `src/wrench/ui/tabs/repo_launchpad_tab.py` (`class RepoLaunchpadTab(QWidget)`):**
   - **Constructor & Signals:**
     ```python
     class RepoLaunchpadTab(QWidget):
         open_changes_requested = Signal(str)        # repo_path
         open_history_requested = Signal(str)        # repo_path
         open_issues_requested = Signal(str)         # repo_path
         open_prs_requested = Signal(str)            # repo_path
         open_worktrees_requested = Signal(str)      # repo_path
         sync_requested = Signal(str)                # repo_path
         terminal_requested = Signal(str)            # repo_path
         file_manager_requested = Signal(str)        # repo_path
         link_forge_requested = Signal(str)          # repo_path
         assisted_setup_requested = Signal(str)      # repo_path
     ```
   - **Layout (`#1e1e2e` Base canvas with centered `QScrollArea`, `max-width: 860px` container):**
     1. **Hero Repository Banner Card (`QFrame`, `#181825` Mantle, `1px solid #313244`, `10px` radius):**
        - Left `36px` `repo` / forge SVG icon + bold Repository Title (`20px` `#cdd6f4`, e.g., `wrench`) + full filesystem path pill (`~/Projects/wrench` with `[Copy Path]` & `[Show in Files]`).
        - Live Status Strip:
          - Current Branch Pill (`🌿 ui-upgrades`)
          - Ahead/Behind Sync Pill (`✓ Up to date with origin` or `1↓ Pull needed` / `2↑ Ready to push`)
          - Working Tree Summary Pill (`● Clean working tree` in `#a6e3a1` or `● 4 uncommitted changes (2 staged, 2 modified)` in `#f9e2af`)
          - Linked Forge Pill (`🌐 GitHub · uzair777-dev/wrench` or `[🔗 Link Forge Account…]` button if unlinked).
     2. **"What You Can Do in This Repository" 2×3 Action Grid (`_LaunchpadActionCard` tiles):**
        - **Card 1 — Working Tree & Staging (`Changes`):** Shows live count of staged/modified/untracked files + `[Open Changes (repo)]` button (`Ctrl+1`).
        - **Card 2 — Commit Graph & History (`History`):** Shows latest commit SHA, subject, and relative time + `[Open History (repo)]` button (`Ctrl+2`).
        - **Card 3 — Pull Requests & Code Review (`Pull Requests`):** Shows linked remote PR status or prompt to link forge + `[Open Pull Requests (repo)]` button.
        - **Card 4 — Issues & Bug Tracker (`Issues`):** Shows linked remote Issue tracker access + `[Open Issues (repo)]` button.
        - **Card 5 — Linked Worktrees (`Worktrees`):** Shows active worktree count (`1 worktree` or `N linked worktrees`) + `[Manage Worktrees (repo)]` button.
        - **Card 6 — Remote Sync & Embedded Terminal:** Direct `[Fetch / Pull / Push]` and `[>_ Open Git Terminal]` buttons scoped to `self.repo_path`.
   - **Theme & Settings Integration:**
     - Listens to `QEvent.Type.PaletteChange` / `ThemeChange` and applies Catppuccin Mocha/Latte tokens from `src/wrench/ui/theme.py`.
     - If `ui.repo_launchpad_tab.enabled` is toggled to `False` in `SettingsRegistry`, hides open `RepoLaunchpadTab` instances cleanly (`OPT-1`).

#### Step 6 — Multi-Repository Workspace Session Manager in `MainWindow` (`src/wrench/ui/main_window.py`)

1. **Create `RepoWorkspaceSession` dataclass / container in `MainWindow`:**
   ```python
   @dataclass
   class RepoWorkspaceSession:
       repo_path: str
       display_name: str
       repo_handle: RepoHandle
       watcher: RepoWatcher | None = None
       launchpad_tab: RepoLaunchpadTab | None = None
       changes_tab: ChangesTab | None = None
       history_tab: HistoryTab | None = None
       worktree_panel: WorktreePanel | None = None
       sync_status: BranchSyncStatus | None = None
   ```
2. **Manage Multiple Open Repositories (`self._repo_sessions: dict[str, RepoWorkspaceSession]`):**
   - Maintain backwards compatibility with every existing test and method on `MainWindow`:
     - `self._current_repo`, `self.changes_tab`, `self.history_tab`, and `self.worktree_panel` always point to the **currently focused repository session's** handle and primary widgets!
   - **Opening a Repository Alongside (`open_repo_in_workspace(path: str, *, replace_current: bool = False)`):**
     - When `replace_current=False` (triggered by clicking `[+ Tab]` in `RepoSwitcherPopover` or choosing `"Open Repository AlongsideCurrent Workspace"`):
       - Opens `RepoHandle` via `engine.open_repo(path)`, creates a `RepoWorkspaceSession`, starts a `RepoWatcher` for `path`, and adds `Launchpad (<repo>)`, `Changes (<repo>)`, and `History (<repo>)` tabs (lazy-loaded via `TabContainer` factories for inactive tabs!) to `self.tab_container`.
     - When `replace_current=True` (single-repo switch mode or when `ui.multi_repo_workspace.enabled` is `False`):
       - If `path` is already open in `self._repo_sessions`, simply switches focus to `path`'s active tab!
       - Otherwise replaces the current session's tabs (or updates in-place when only 1 repo is open).
   - **Automatic Context Synchronization on Tab Switch (`_on_active_tab_changed(index: int)`):**
     - Connect `self.tab_container.currentChanged` (or tab activation signal) to `MainWindow._on_workspace_tab_activated(index: int)`.
     - Look up `meta = self.tab_container.get_tab_metadata(index)`.
     - If `meta.repo_path` differs from `str(self._current_repo.path)`:
       - Switch `self._current_repo`, `self.changes_tab`, `self.history_tab`, and `self.worktree_panel` pointers to `self._repo_sessions[meta.repo_path]`.
       - Immediately update `self.context_header_bar` (`cell_repo`, `cell_branch`, `cell_sync`) and `self.windowTitle()` (`f"Wrench — {session.display_name} ({branch})"`) to match the focused tab's repository!
       - If `len(self._repo_sessions) > 1`, `RepoContextCell` displays `f"{session.display_name} (+{len(self._repo_sessions) - 1}) ▾"`.
   - **Closing a Repository from Workspace (`close_repo_from_workspace(repo_path: str)`):**
     - Stops and disposes `session.watcher`, closes all tabs in `self.tab_container` with `meta.repo_path == repo_path`, removes `repo_path` from `self._repo_sessions`, and activates the next remaining open repository session.
- **Completion Gate (`VP-2.6b`):** `pytest tests/ui/test_multi_repo_workspace_ui.py tests/unit/test_no_shortcuts_guard.py`

---

### Sub-Phase `VP-2.6c` — Real Multi-Phase Git Progress Telemetry Bar (with Expandable Detailed Log Dropdown) & `wrench-debug --detailed` Full-System Flight Recorder (`FR-11.13`, `FR-11.14`)

**Status:** Completed (`core/models.py`, `core/write_errors.py`, `core/write_ops.py`, `core/workers.py`, `core/detailed_telemetry.py`, `ui/recovery/busy_dialog.py`, `app.py`, `bin/wrench-debug`, `storage/db.py`, `storage/settings_registry.py`, `forge/capability.py`, `watcher/inotify_watcher.py`, `tests/unit/test_progress_and_detailed_debug.py`).

#### Step 0b (`VP-2.6c`): Verified Repo Reality (read BEFORE Step 7)

**Verify first (run each; compare to Expected):**
- `grep -n "dispatch_progress" src/wrench/ui/workers.py` -> Expected: `dispatch_progress = Signal(object, int)` and `_progress_cb(pct: int, stage: Any = None)` at line `~165` which currently **discards `stage` and raw stderr lines**, emitting only `pct: int`!
- `grep -n "def _parse_progress" src/wrench/core/write_ops.py` -> Expected: line `~239` returning `(pct, stage)` where each Git phase (`Counting objects`, `Compressing objects`, `Receiving objects`, `Resolving deltas`) resets `0..100%`, causing the progress bar to jump backwards or stay indeterminate (`setRange(0, 0)`).
- `cat bin/wrench-debug` -> Expected: runs `python -m wrench.app --debug "$@"`.

#### Step 7 — Real Multi-Phase Git Progress Telemetry Engine & Expandable Detailed Log Dropdown (`src/wrench/core/models.py`, `src/wrench/core/write_ops.py`, `src/wrench/ui/workers.py`, `src/wrench/ui/recovery/busy_dialog.py` — `FR-11.13`)

1. **Why Current Progress Bars Feel Fake/Broken:**
   - Currently `BusyOperationDialog` (`src/wrench/ui/recovery/busy_dialog.py:139`) starts as an indeterminate pulsing bar (`setRange(0, 0)`).
   - `WorkerThread._progress_cb` (`src/wrench/ui/workers.py:165`) throws away the `stage` argument and raw stderr lines, passing only a bare integer `pct: int`.
   - `_parse_progress` in `src/wrench/core/write_ops.py:239` returns raw single-stage percentages (`0..100%` for `Counting`, then resets to `0..100%` for `Compressing`, then resets to `0..100%` for `Receiving`, then resets to `0..100%` for `Resolving deltas`) without object counts (`1420/2119`), byte counts (`18.40 MiB`), transfer speed (`12.15 MiB/s`), or a live log dropdown!
2. **Append `ProgressEvent` Dataclass to `src/wrench/core/models.py` (and re-export in `src/wrench/core/engine.py` per `FLASH-1`):**
   ```python
   @dataclass(slots=True, frozen=True)
   class ProgressEvent:
       overall_percent: int               # Real phase-weighted 0..100% across the entire Git pipeline
       phase_percent: int                 # 0..100% within the active Git stage
       phase_name: str                    # e.g. "Counting objects", "Compressing objects", "Receiving objects", "Resolving deltas", "Updating files", "Writing objects", "Rebasing"
       current_count: int | None = None   # e.g. 1420 (parsed from "(1420/2119)")
       total_count: int | None = None     # e.g. 2119
       transfer_bytes: str = ""           # e.g. "18.40 MiB"
       transfer_rate: str = ""            # e.g. "12.15 MiB/s"
       raw_line: str = ""                 # Redacted raw stderr/stdout or step milestone line
       is_determinate: bool = True
   ```
3. **Real Phase-Weighted Git Sideband Parser (`src/wrench/core/write_ops.py::parse_git_progress_event(line: str, *, op_kind: str = "transfer") -> ProgressEvent | None`):**
   - Match full Git sideband stderr lines using pre-compiled regex:
     ```python
     _FULL_GIT_PROGRESS_RE = re.compile(
         r"^(?:remote:\s*)?(?P<stage>[\w /,-]+?):\s+(?P<pct>\d+)%"
         r"(?:\s*\((?P<cur>\d+)/(?P<tot>\d+)\))?"
         r"(?:,\s*(?P<bytes>[\d.]+\s*[KMGTP]?i?B)\s*\|\s*(?P<rate>[\d.]+\s*[KMGTP]?i?B/s))?"
     )
     ```
   - Compute **Real Phase-Weighted `overall_percent`** so the progress bar reflects true pipeline completion without jumping backwards `100% -> 0%` between stages:
     - **Download pipeline (`clone`, `fetch`, `pull`):**
       - `"Enumerating objects"` / `"Counting objects"`: maps `0..100%` phase -> `0..10%` overall
       - `"Compressing objects"`: maps `0..100%` phase -> `10..20%` overall
       - `"Receiving objects"`: maps `0..100%` phase -> `20..75%` overall (primary network transfer)
       - `"Resolving deltas"`: maps `0..100%` phase -> `75..92%` overall
       - `"Updating files"` / `"Checking out files"`: maps `0..100%` phase -> `92..100%` overall
     - **Upload pipeline (`push`):**
       - `"Enumerating objects"` / `"Counting objects"`: `0..15%` overall
       - `"Delta compression"` / `"Compressing objects"`: `15..35%` overall
       - `"Writing objects"`: `35..88%` overall (primary network upload)
       - `"Resolving deltas"` / `"Unpacking objects"`: `88..100%` overall
     - **Countable multi-step operations (`Rebasing (n/m)`, `Git LFS: (n of m files)`, `Cherry-picking (n/m)`, `Reverting (n/m)`, `Submodule (n/m)`, `Incremental push batch (n/m)`):**
       - `phase_percent = overall_percent = (cur * 100) // tot` with `current_count = cur`, `total_count = tot`.
   - **Stream Every Non-Empty Line to the Log Dropdown:**
     - If a stderr/stdout line in `run_git_streaming` does not match a percentage pattern (e.g. `remote: Total 2119 (delta 840), reused 1902`, `From https://github.com/...`, branch update table, or hook output), emit a log-only `ProgressEvent(overall_percent=-1, phase_percent=-1, phase_name="", raw_line=redact_secrets(line.strip()), is_determinate=False)` so the user sees **every real line** in the expandable log dropdown in real time!
   - Keep `_parse_progress(line: str) -> tuple[int, str] | None` intact for backwards compatibility with existing unit tests (`FLASH-1`), delegating internally or alongside `parse_git_progress_event`.
4. **Upgrade `WorkerThread` & `_Dispatcher` (`src/wrench/ui/workers.py`):**
   - Update `_Dispatcher.dispatch_progress = Signal(object, object)` so `_progress_cb(pct_or_event: Any, stage: Any = None, raw_line: str = "")` can pass either a `ProgressEvent` or `(pct, stage)` without dropping `stage` or `raw_line`!
   - In `_Dispatcher._handle_progress(self, callback: Callable[..., None] | None, payload: Any) -> None`:
     - If `callback` accepts a `ProgressEvent` (or `*args`) or has `_accepts_progress_event = True`, pass `payload` (the `ProgressEvent`).
     - If `callback` is a legacy 1-arg `Callable[[int], None]` (e.g. `_on_progress(n: int)` in `discover_repos`), pass `payload.overall_percent if isinstance(payload, ProgressEvent) else int(payload)` (skipping log-only `overall_percent == -1` events for legacy int-only callbacks).
5. **Upgrade `BusyOperationDialog` with Live Telemetry Readouts & Collapsible `[▾ View Detailed Logs]` Dropdown (`src/wrench/ui/recovery/busy_dialog.py`):**
   - **Header & Stage Readout:**
     - `self.status_lbl`: Primary operation message (`"Cloning https://github.com/uzair777-dev/astryx.git..."`).
     - `self.stage_detail_lbl = QLabel(self)`: Live stage + exact object counter (`"Receiving objects: 1,420 / 2,119 (67%)"`).
     - `self.transfer_stats_lbl = QLabel(self)`: Right-aligned live transfer size, speed, and elapsed wall-clock timer (`"18.40 MiB · 12.15 MiB/s · 00:04.2"`).
   - **Real Determinate `QProgressBar` (`self.progress_bar`):**
     - Immediately switches from `(0, 0)` to `(0, 100)` on the first determinate `ProgressEvent`, displaying exact `overall_percent%` and monotonic high-water clamping within an operation (`self._high_water_pct = max(self._high_water_pct, event.overall_percent)`) so the bar never glitches backwards.
   - **Collapsible Detailed Logs Dropdown (`self.details_toggle_btn` + `self.details_container`):**
     - Add `self.details_toggle_btn = QToolButton(self)` styled with text **`"▸ View Detailed Logs (0 lines)"`** (`checkable=True`, `checked=False`).
     - Below it, add `self.details_container = QFrame(self)` (`visible=False` by default) containing:
       - Top mini-toolbar: `QLabel("Live Git Execution Stream")` + `self.copy_logs_btn = QToolButton(text="Copy Logs")`.
       - `self.details_log_view = QPlainTextEdit(self.details_container)`: `readOnly=True`, monospace `11px`, Catppuccin Crust `#11111b` background, `maximumBlockCount=5000` (`OPT-5`), fed by a `50ms` coalesced batch flush timer (`self._log_flush_timer`) so streaming thousands of progress lines never blocks the Qt GUI thread.
     - Toggling `self.details_toggle_btn` expands/collapses `self.details_container` and updates the button text between `"▸ View Detailed Logs (N lines)"` and `"▾ Hide Detailed Logs (N lines)"`.
     - Provide `append_log_line(self, line: str) -> None` and update `set_progress(self, pct_or_event: int | ProgressEvent, stage: str = "", raw_line: str = "") -> None` so both `ProgressEvent` objects and legacy `int` calls update the bar, telemetry labels, and detailed log view seamlessly.

#### Step 8 — Build `wrench-debug --detailed` Full-System Diagnostic Flight Recorder (`src/wrench/core/detailed_telemetry.py`, `src/wrench/app.py`, `bin/wrench-debug` — `FR-11.14`)

1. **CLI Argument & Environment Wiring (`src/wrench/app.py` & `bin/wrench-debug`):**
   - In `src/wrench/app.py::main()`, add CLI arguments to `argparse.ArgumentParser`:
     ```python
     parser.add_argument(
         "--detailed",
         action="store_true",
         default=bool(os.getenv("WRENCH_DEBUG_DETAILED")),
         help="Enable ultra-detailed full-system telemetry (workers, git CLI, pygit2, SQLite, httpx, watcher, settings, full tracebacks)",
     )
     parser.add_argument(
         "--trace-file",
         type=str,
         default=os.getenv("WRENCH_TRACE_FILE", ""),
         help="Optional file path to tee structured JSONL / detailed diagnostic trace logs",
     )
     ```
   - When `args.detailed` is `True`, automatically force `args.debug = True` and call `install_detailed_telemetry(trace_file=args.trace_file or None)` inside `setup_logging(debug=args.debug, detailed=args.detailed)`.
2. **Create `src/wrench/core/detailed_telemetry.py`:**
   - **Zero-Overhead Master Flag (`DETAILED_TELEMETRY_ACTIVE: bool = False`):**
     - When `install_detailed_telemetry()` has NOT been called, `is_detailed_telemetry_active()` returns `False` in `< 0.001 ms` and zero monkeypatches/hooks are active.
   - **High-Precision Diagnostic Formatter (`DetailedDiagnosticFormatter(logging.Formatter)`):**
     - Formats every log record with:
       `YYYY-MM-DD HH:MM:SS.ffffff [<ThreadName>:<tid>] [<LEVEL>] [<SUBSYSTEM>:<EVENT>] <name> (<filename>:<lineno>): <message>`
     - **Automatic Traceback & Local-State Injection on Any Logged Error/Exception:**
       - Inside `DetailedDiagnosticFormatter.format(record)`: if `record.exc_info` is `None` AND `sys.exc_info()[0] is not None` (meaning `logger.debug(...)` or `logger.warning(...)` was called inside an `except` block without `exc_info=True`!), **automatically capture `sys.exc_info()` and append the full formatted stack trace + exception type/value**! That way, not a single caught exception anywhere in Wrench can hide when running `wrench-debug --detailed`!
   - **Global Uncaught Exception & Thread Exception Hooks:**
     - Install `sys.excepthook` and `threading.excepthook` wrappers that log `[SYSTEM:UNCAUGHT_EXCEPTION]` with full stack frames before delegating to `crash_handler`.
   - **Subsystem Trace Emitters (`emit_telemetry(subsystem: str, event: str, message: str, **fields: Any) -> None`):**
     - Always passes all string values through `security_sanitizer.redact_secrets(...)` (`SEC-3`) so tokens/passwords are never printed even in `--detailed` mode.
     - Wire `emit_telemetry` into the 7 core execution boundaries when `DETAILED_TELEMETRY_ACTIVE` is `True`:
       1. **Worker Scheduler & Lifecycle (`src/wrench/ui/workers.py`):**
          - Assign monotonic `worker_id = next(_WORKER_ID_COUNTER)`.
          - Emit `[WORKER:SCHEDULED]` (with `worker_id`, `op_name`, `fn.__qualname__`, caller `file:line`), `[WORKER:STARTED]` (with `queue_wait_ms`), `[WORKER:PROGRESS]` (throttled or every stage change), `[WORKER:COMPLETED]` (with `elapsed_ms`), `[WORKER:CANCELLED]`, and `[WORKER:FAILED]` (with `exc_type`, `exc_msg`, and full traceback).
       2. **Git CLI Subprocesses (`src/wrench/core/write_ops.py::run_git` & `run_git_streaming`):**
          - Emit `[GIT-CLI:SPAWN]` (`pid`, `cwd`, redacted `cmd`, `timeout`), `[GIT-CLI:STDERR_LINE]` (every line from stderr), `[GIT-CLI:EXIT]` (`pid`, `returncode`, `elapsed_ms`, `stdout_len`, `stderr_len`), and `[GIT-CLI:EXCEPTION]` (when `GitCommandError` or a classified subclass is raised).
       3. **`pygit2` Read Operations (`src/wrench/core/read_ops.py`):**
          - When `DETAILED_TELEMETRY_ACTIVE` is `True`, wrap public `read_ops` entry points (`get_status`, `get_diff_for_file`, `get_commit_log`, `get_log_page`, `get_branch_sync_status`, `blame_file`, `list_branches`, `list_remotes`) to emit `[PYGIT2:START]` and `[PYGIT2:FINISH]` (with `elapsed_ms` and summary counts) or `[PYGIT2:FAILED]`.
       4. **SQLite Database Queries (`src/wrench/storage/db.py::get_connection`):**
          - When `DETAILED_TELEMETRY_ACTIVE` is `True`, call `conn.set_trace_callback(...)` to emit `[SQLITE:EXEC]` for executed SQL statements (redacting literals if needed).
       5. **Forge REST/GraphQL Adapters (`src/wrench/forge/`):**
          - Emit `[FORGE-HTTP:REQUEST]` (`method`, `url`, `provider`) and `[FORGE-HTTP:RESPONSE]` (`status_code`, `elapsed_ms`, `from_cache`) or `[FORGE-HTTP:FAILED]`.
       6. **Filesystem Watcher (`src/wrench/watcher/inotify_watcher.py`):**
          - Emit `[WATCHER:FS_EVENT]` (`path`, `event_type`), `[WATCHER:DEBOUNCE_EMIT]`, and `[WATCHER:FALLBACK]` (`tier`).
       7. **Settings Registry & Feature Gates (`src/wrench/storage/settings_registry.py`):**
          - Emit `[SETTINGS:CHANGED]` (`key`, `old_val`, `new_val`, `scope`) and `[SETTINGS:GATE_DISABLED]` whenever `is_enabled(key)` returns `False` (`OPT-1` short-circuit notice).
- **Completion Gate (`VP-2.6c`):** `pytest tests/unit/test_progress_and_detailed_debug.py tests/unit/test_no_shortcuts_guard.py`

---

### Sub-Phase `VP-2.6d` — `"Help, I Messed Up Bad..."` Catastrophic Git Disaster Recovery & "Out-of-Standard" Clean-Slate Re-Clone Transplant Engine (`FR-11.15`, `ui-planning.md §6.30.7`)

**Status:** Completed (`core/models.py`, `core/recovery/disaster_recovery.py`, `core/engine.py`, `ui/recovery/disaster_recovery_dialog.py`, `ui/recovery/recovery_dialog.py`, `ui/tabs/changes_tab.py`, `ui/tabs/changes_tab_commit.py`, `ui/main_window.py`, `ui/icons.py`, `ui/theme.py`, `storage/settings_defaults.py`, `tests/unit/test_disaster_recovery.py`, `tests/ui/test_disaster_recovery_dialog.py`).

#### Step 0b (`VP-2.6d`): Verified Repo Reality (read BEFORE Step 9)

**Verify first (run each; compare to Expected):**
- `grep -n "addMenu.*Help" -A 10 src/wrench/ui/main_window.py` -> Expected: line `~754` where `help_menu = menu_bar.addMenu(self.tr("&Help"))` currently only has `&About Wrench` and `&Report a Bug…`.
- `ls src/wrench/core/recovery/` -> Expected: `actions.py`, `classifier.py`, `process_guard.py`, `sweeper.py`, `transaction.py` (single-error reactive classification exists, but no deep repository forensic scanner or "Out-of-Standard" clean-slate re-clone & working-tree file transplant engine exists yet).

#### Step 9 — Build `src/wrench/core/recovery/disaster_recovery.py` & Re-Export in `src/wrench/core/engine.py` (`FR-11.15`)

1. **Append Data Models to `src/wrench/core/models.py` (and re-export in `src/wrench/core/engine.py`):**
   ```python
   @dataclass(frozen=True)
   class DisasterCategorySpec:
       category_id: str  # "push_and_lfs" | "lost_work" | "history_and_merges" | "files_and_folders" | "corruption_and_locks" | "out_of_standard_nuclear"
       icon_name: str    # Vector icon key from ui/icons.py: "push" | "history" | "branch" | "folder" | "shield" | "refresh" (no emoji clutter)
       title: str        # e.g. "Push, Upload & Git LFS Loops"
       subtitle: str     # e.g. "I can't push! Large files, LFS errors, rejected pushes, secrets, or wrong email"

   @dataclass(frozen=True)
   class DisasterFinding:
       disaster_id: str
       category_id: str            # Links every playbook/finding to its Report-Page Category!
       priority_tier: int          # 1..6 causal execution tier for N-combination compound recovery
       severity: str               # "critical" | "high" | "medium"
       title: str                  # First-person Report-style symptom title ("I committed a large/LFS file, deleted it, and push is still stuck...")
       mommy_scolding_quote: str   # Composed, teasing, gently dominant "Mommy" lecture tailored to the exact mistake (no emoji spam)
       what_happened: str
       why_standard_git_is_stuck: str
       how_wrench_fixes_it: str
       affected_items: tuple[str, ...] = ()
       is_auto_detected: bool = False
       recommended_fix_id: str = ""
       supports_surgical_fix: bool = True
       recommends_out_of_standard_reclone: bool = False

   @dataclass(frozen=True)
   class CompoundRescuePlan:
       active_findings: tuple[DisasterFinding, ...]
       ordered_fix_ids: tuple[str, ...]          # Topologically sorted across Priority Tiers 1..6
       disappointment_level: int                 # 0="Good Posture (Clean)", 1="Disappointed Tilt of the Head (1 mess)", 2="Slow Sigh & Crossed Arms (2-3 messes)", 3="Kneel by the Desk — Full Takeover (4+ or FUBAR)"
       mommy_headline: str                       # e.g. "Kneel by the Desk — Mommy Is Taking Over (4 Compound Disasters)"
       mommy_compound_lecture: str               # Composed multi-fault "Mommy" lecture combining all N detected disasters
       can_auto_heal_in_place: bool
       recommends_nuclear_out_of_standard: bool  # True when N >= 4 or unrecoverable corrupt unpushed objects + LFS deadlock
       merged_unpushed_history_rewrite: bool     # True when >= 2 of (#1 LFS/Large Blob, #2 Secret Leak, #3 Private Email, #4 filter-branch) are combined into 1 pass

   @dataclass(frozen=True)
   class RemoteRescueState:
       repo_path: str
       remote_name: str
       remote_url: str
       target_branch: str
       remote_head_oid: str
       remote_head_subject: str
       remote_head_author: str
       remote_head_date: str
       local_head_oid: str
       unpushed_commit_count: int
       working_files_to_backup_count: int
       working_files_total_bytes: int
       modified_or_untracked_sample: tuple[str, ...]
       has_active_lfs_hooks_or_filters: bool
       remote_reachable: bool
       error_message: str | None = None

   @dataclass(frozen=True)
   class DisasterRecoveryResult:
       success: bool
       fix_id: str
       summary: str
       details: str = ""
       backup_archive_path: str | None = None
       restored_file_count: int = 0
       remote_head_oid: str = ""
   ```
2. **Create `src/wrench/core/recovery/disaster_recovery.py` with the 7-Pass Live Forensic Scanner, $N$-Combination Compound Dependency Solver (`build_compound_rescue_plan`), and 30 Battle-Tested Disasters Organized Across 6 Report-Page Categories:**
   - **A. Deep 7-Pass Live Forensic Scanner Architecture (`diagnose_catastrophic_repo_state(repo_path: str, *, fast_pulse_only: bool = False) -> list[DisasterFinding]`):**
     Instead of waiting for a single Git CLI command to fail and regex-matching `stderr`, the Live Forensic Scanner inspects the repository's entire state graph across **7 orthogonal probe passes** (completing the fast passes 1, 2, 4, 5, 7 in `< 65 ms` for the proactive status-bar health pulse, and running deep ODB/fsck passes 3 & 6 asynchronously when `DisasterRecoveryDialog` opens):
     1. **Pass 1 — Filesystem, `$HOME` Sanity, Ownership & Stale Lock Probe (`_probe_filesystem_and_locks`):**
        - Checks if `Path(repo_path).resolve()` is `$HOME`, `$HOME/Desktop`, `$HOME/Documents`, or `/` (Disaster `#23b`: accidental `git init` in Home folder).
        - Scans `<gitdir>` and `<gitdir>/refs/**` for `.lock` files (`index.lock`, `HEAD.lock`, `packed-refs.lock`, `config.lock`) and cross-checks live PIDs via `process_guard.inspect_locks(repo_path)` (Disaster `#17`).
        - Walks `<gitdir>/objects/` and `<gitdir>/index` checking `st.st_uid != os.getuid()` or `not os.access(p, os.W_OK)` (Disaster `#26`: `sudo git` root-owned files inside `.git/`) and probes for `fatal: detected dubious ownership`.
        - Checks simultaneous sequencer sentinel files: `rebase-merge/`, `rebase-apply/`, `MERGE_HEAD`, `CHERRY_PICK_HEAD`, `REVERT_HEAD` (Disaster `#17`).
     2. **Pass 2 — Object DB (`.git/objects`), Index Binary Header & Ref Hierarchy Probe (`_probe_odb_index_and_refs`):**
        - Reads the first 12 bytes of `<gitdir>/index` to verify magic header `b"DIRC"` and version `2..4` without spawning a subprocess; flags `0`-byte or truncated index files (`bad signature 0x00000000`, Disaster `#24`).
        - Walks `<gitdir>/objects/[0-9a-f]{2}/*` for `0`-byte loose object files or corrupt zlib streams left by power loss / crash (Disaster `#24`).
        - Parses `<gitdir>/packed-refs` and walks `<gitdir>/refs/` to detect **file-vs-directory ref hierarchy collisions** (e.g. a file `refs/remotes/origin/release` blocking creation of directory `refs/remotes/origin/release/v2`, Disaster `#25`) and checks for leftover `.git/refs/original/` backup refs from a botched `git filter-branch` (Disaster `#4`).
     3. **Pass 3 — Unpushed Commit DAG (`<remote_base>..HEAD`), LFS Ghosts, Deleted Giant Blobs, Leaked Secrets & Author Identity Probe (`_probe_unpushed_dag_blobs_and_lfs`):**
        - Resolves `<remote_base>` (`@{u}` or `refs/remotes/origin/<branch>` or `refs/remotes/origin/HEAD`).
        - Pipes `git rev-list --objects <remote_base>..HEAD` into `git cat-file --batch-check="%(objectname) %(objecttype) %(objectsize) %(rest)"`:
          - **Deleted-But-Still-In-History Giant Blob & LFS Ghost Detection (Disaster `#1`):** Flags any blob `>= 50 MB` (`>= 100 MB` `GH001`) or Git LFS pointer (`version https://git-lfs.github.com/spec/v1`) in `<remote_base>..HEAD`, and **explicitly checks whether that file path was deleted in a later commit (`not in HEAD tree`)** — catching the exact trap where a user committed an LFS/large file, deleted it in a new commit, and is stuck in an infinite push failure loop!
          - **Historical Secret Leak Detection (Disaster `#2`):** Checks all paths and added lines across `<remote_base>..HEAD` for `.env*`, `*.pem`, `id_rsa*`, `*credentials*.json`, and high-confidence token prefixes (`ghp_`, `github_pat_`, `glpat-`, `sk-`, `AKIA`, `PRIVATE KEY`), even if deleted in `HEAD`.
          - **Multi-Commit Author / `GH007` Private Email Audit (Disaster `#3`) & Protected `main`/`master` Audit (Disaster `#12`).**
     4. **Pass 4 — History Topology, Unrelated Histories, Rebase+Pull Spaghetti, Accidental `--amend` & Revert-the-Revert Probe (`_probe_history_topology`):**
        - Checks `git merge-base HEAD origin/<branch>`: exit code `1` when both have commits proves **Unrelated Histories** (Disaster `#14`).
        - If `ahead > 0` and `behind > 0`, compares commit subject sets in `@{u}..HEAD` vs `HEAD..@{u}`: overlapping subjects with distinct SHAs prove **Rebase + Pull Duplicate-Commit Spaghetti** (Disaster `#13`).
        - Inspects `.git/logs/HEAD` last entry for `commit (amend):` (Disaster `#15`).
        - Inspects `HEAD` ancestry for `Revert "Merge ..."` commits blocking a branch re-merge (Disaster `#16`).
        - Compares local `refs/tags/*` against remote tags for clobber drift (Disaster `#5`).
     5. **Pass 5 — Index Modes (`160000` / `120000`), `.gitignore` Drift, Case Collisions, Conflict Markers & Cross-Platform Paths Probe (`_probe_index_and_working_tree`):**
        - Single `git ls-files --stage -z` scan detects:
          - Mode `160000` (`gitlink`) entries missing from `.gitmodules` or untracked `<subdir>/.git` folders -> **Accidental Nested `.git` Grey Folder** (Disaster `#18`).
          - Mode `120000` (symlink) entries that exist as regular plain-text files on disk -> **Broken Symlinks (`core.symlinks=false`)** (Disaster `#22`).
          - `>= 500` tracked files under `node_modules/`, `.venv/`, `target/`, `dist/`, `build/` -> **Mass Artifact Bomb** (Disaster `#19`).
          - Distinct index paths colliding under `.lower()` (`Foo.py` vs `foo.py`) -> **Case-Sensitivity Collision** (Disaster `#21`).
          - Paths `> 240` chars or containing Windows/macOS illegal characters (`CON`, `AUX`, `NUL`, `: * ? " < > |`) -> **Cross-Platform Invalid Path** (Disaster `#29`).
        - Runs `git ls-files -i -c --exclude-standard` -> **Files in `.gitignore` Still Tracked in Index** (Disaster `#20`).
        - Scans modified working files and `HEAD` commit diff for raw `<<<<<<< `, `=======`, `>>>>>>> ` lines -> **Committed Leftover Conflict Markers** (Disaster `#11`).
        - Compares `core.sparseCheckout` against `HEAD` top-level directories -> **Vanished Folders from Accidental Sparse-Checkout** (Disaster `#23a`).
     6. **Pass 6 — Reflog & `git fsck` Archaeology Probe (`_probe_reflog_and_fsck_archaeology`):**
        - Scans `.git/logs/HEAD` and `.git/logs/refs/remotes/origin/*` for stranded Detached `HEAD` commits (Disaster `#7`), deleted unmerged branches, and force-pushed remote branches (`origin/<branch>@{1}`, Disaster `#10`).
        - Runs bounded `git fsck --full --unreachable --no-reflogs` to discover **Never-Committed `git add` Dangling Blobs** lost to `git reset --hard` (Disaster `#8`) and **Accidentally Dropped/Cleared Stashes** (`WIP on <branch>:`, Disaster `#9`).
     7. **Pass 7 — Submodules, Linked Worktrees, Shallow Grafts & GPG/SSH Signing Probe (`_probe_submodules_worktrees_and_signing`):**
        - Detects broken `.git/modules/*` / deleted linked worktrees (`already used by worktree`, Disaster `#27`), `.git/shallow` locks (Disaster `#6`), and broken `commit.gpgsign` keys/agents (Disaster `#28`).

   - **B. Handling $N$ Simultaneous / Compound Disasters (`build_compound_rescue_plan(findings: list[DisasterFinding]) -> CompoundRescuePlan`):**
     In real life, panicked users rarely make just 1 mistake — they make a **chain reaction of $N$ mistakes** while trying to fix the first one from random StackOverflow answers!
     - **Examples of $N$-Combination Compound Disasters Handled Automatically:**
       - **Combo Example A ($N = 3$ — The "Panic Delete & Filter-Branch" Combo):** User force-committed a 300 MB LFS file + `.env` on `main` (`#12`), deleted both in a new commit (`#1`, `#2`), then ran `git filter-branch` from an old StackOverflow post leaving `.git/refs/original/` pinning the 300 MB blob (`#4`).
       - **Combo Example B ($N = 4$ — The "Sudo Rebase Spaghetti Crash" Combo):** User rebased an already-pushed branch, clicked Pull creating duplicate-commit spaghetti (`#13`), got merge conflicts, ran `sudo git pull` out of frustration leaving root-owned objects in `.git/objects/` (`#26`), and killed the terminal leaving `.git/index.lock` + `.git/rebase-merge` wedged (`#17`) and 0-byte loose objects (`#24`).
       - **Combo Example C ($N = 5$ — The "Full Frontend Monorepo Disaster" Combo):** User ran `create-react-app` inside `frontend/` creating a nested `.git` grey folder (`#18`), ran `git add .` tracking `backend/.venv` (`#19`), added `.venv` to `.gitignore` afterward wondering why it's still tracked (`#20`), committed raw `<<<<<<<` conflict markers (`#11`) with their private email (`#3`), and then ran `git reset --hard` losing newly staged `git add` files (`#8`).
     - **The 6-Layer Causal Execution Priority Solver (`priority_tier: 1..6`):**
       When $N \ge 2$ disasters are detected, `execute_compound_rescue_plan(repo_path, plan)` NEVER executes fixes in arbitrary UI order — it topologically sorts and executes them across 6 strict causal tiers (taking an emergency working-tree file backup to `<repo_parent>/.wrench-rescue-<repo>-<ts>/working_files/` BEFORE Tier 1 starts!):
       - **Priority Tier 1 (Filesystem, `$HOME` Quarantine, Root Ownership & Stale Locks — Must Run First):** Fixes `#23b` (`$HOME` `.git` quarantine), `#26` (POSIX user-space copy-and-replace to fix `root`-owned `.git/` files without `sudo` + `safe.directory`), and releases stale `.lock` files (`#17`).
       - **Priority Tier 2 (Object DB, Corrupt Index, Ref Hierarchy Collisions & Wedged Sequencers):** Fixes `#24` (quarantines 0-byte loose objects, fetches missing objects from remote, rebuilds `.git/index`), `#25` (`cannot lock ref` file/dir collision & `packed-refs`), `#27` (worktree/submodule prune), and cleanly aborts stuck rebase/merge/cherry-pick sequencers (`#17`).
       - **Priority Tier 3 (Dangling Blob, Dropped Stash & Orphaned Commit Rescue — Must Run BEFORE Any History Rewrite or `git gc`!):** Rescues `#8` (never-committed `git add` dangling blobs), `#9` (dropped stashes), `#7` (detached `HEAD` commits), and `#10` (deleted branches) BEFORE Tier 4 runs `git gc --prune=now`!
       - **Priority Tier 4 (Single-Pass Consolidated History & DAG Sanitizer):** Unshallows (`#6`), untangles unrelated histories (`#14`) or rebase+pull spaghetti (`#13`), splits accidental `--amend` (`#15`), moves unpushed commits off protected `main` (`#12`), and **merges `#1` (LFS/oversized blobs) + `#2` (leaked secrets) + `#3` (wrong/private email) + `#4` (`refs/original` purge) into ONE atomic `<remote_base>..HEAD` history pass**!
       - **Priority Tier 5 (Working-Tree & Index Normalization):** Converts `#18` (`160000` nested `.git` grey folder) into normal files, untracks `#19` (`node_modules`/`.venv`) and `#20` (retroactive `.gitignore` rules) while keeping files on disk, fixes `#21` (case collisions), `#22` (`core.symlinks=true`), `#29` (`core.longpaths=true`), `#23a` (`sparse-checkout disable`), and flags `#11` (conflict markers).
       - **Priority Tier 6 (Commit Signing & Release Tag Sync):** Repairs `#28` (GPG/SSH signing lockout) and `#5` (tag clobber).
     - **Automatic Escalation to "Mommy's Full Takeover" (Category 6 Out-of-Standard Re-Clone):** Whenever $N \ge 4$ disasters are active simultaneously, or when `.git/objects` has unrecoverable corrupt local objects combined with an LFS/history loop, `plan.recommends_nuclear_out_of_standard` is set to `True` so the user can hand over control and fix all $N$ problems in one stroke via the 4-stage Out-of-Standard Clean-Slate Re-Clone & File Transplant!

   - **Category 1: `Push, Upload & Git LFS Loops` (`category_id="push_and_lfs"`, `icon_name="push"` — 6 Playbooks):**
     1. **`"lfs_ghost_or_oversized_history_loop"` — The LFS Ghost / Deleted-Large-File Infinite Push Failure Loop ([GitHub Desktop #19099](https://github.com/desktop/desktop/issues/19099), [#4066](https://github.com/desktop/desktop/issues/4066), [SO #19573031](https://stackoverflow.com/questions/19573031)):**
        - *Report Symptom:* *"I committed a large file or Git LFS file, deleted it in a new commit, and my push is STILL stuck in an infinite failure loop (or the remote isn't configured for LFS)."*
        - *Detection:* Scans `<remote_base>..HEAD` (`git rev-list --objects` + `git cat-file --batch-check`) for any blob `>= 50 MB` / `>= 100 MB` (`GH001`) or LFS pointer (`version https://git-lfs.github.com/spec/v1`) in earlier unpushed commits even if deleted in `HEAD`, or active `.git/hooks/pre-push` LFS hooks / `.gitattributes` `filter=lfs` rules.
        - *Automatic Fix (`fix_lfs_ghost_and_oversized_history_in_place`):* Soft-resets `<remote_base>..HEAD` keeping all current working-tree files on disk, runs `git lfs uninstall --local`, strips broken `filter=lfs` rules from `.gitattributes`, purges orphaned `.git/lfs` cache objects, and leaves the clean working tree ready to commit — OR directly invokes **Category 6 ("Out-of-Standard" Clean-Slate Re-Clone & File Transplant)**.
     2. **`"secret_leak_in_unpushed_history"` — Committed `.env` / API Token / SSH Key in Earlier Commit (`GH007` Secret Scanning Loop):**
        - *Report Symptom:* *"GitHub Secret Scanning (`GH007`) blocked my push for a `.env` or secret I already deleted in a newer commit (and I want to keep my local `.env` on disk!)."*
        - *Detection:* Finds `.env*`, `*.pem`, `id_rsa*`, `credentials.json`, or token patterns in `<remote_base>..HEAD` trees.
        - *Automatic Fix (`fix_excise_secrets_keep_on_disk`):* Backs up the secret files to temp, rewrites `<remote_base>..HEAD` so the secret paths are purged from all unpushed commit trees, restores the secret files back onto local disk as untracked files, and appends them to `.gitignore`.
     3. **`"private_or_wrong_email_in_unpushed_commits"` — GitHub `GH007` Private Email Push Block or Wrong Work/Personal Email Across Commits ([GitHub Desktop #19254](https://github.com/desktop/desktop/issues/19254)):**
        - *Report Symptom:* *"My push is blocked because earlier commits contain a private email address (`GH007`) or my wrong corporate/personal author identity."*
        - *Automatic Fix (`fix_rewrite_unpushed_author_identity`):* Sets `user.name` / `user.email` (with 1-click `@users.noreply.github.com` helper) and batch-rewrites author + committer identity across all unpushed commits in `<remote_base>..HEAD`.
     4. **`"filter_branch_leftover_refs_original_bloat"` — Tried `git filter-branch` / BFG But Push Still Uploads Giant Files ([GitHub Community #63388](https://github.com/orgs/community/discussions/63388), [SO #51637695](https://stackoverflow.com/questions/51637695)):**
        - *Report Symptom:* *"I ran `git filter-branch` to delete a huge file, and `.git` is still gigantic or still fails when pushing."*
        - *Detection:* Detects `.git/refs/original/` backup refs or unpruned packfiles pinning oversized blobs.
        - *Automatic Fix (`fix_purge_filter_branch_originals_and_gc`):* Deletes `refs/original/*`, expires reflogs (`git reflog expire --expire-unreachable=now --all`), and runs `git gc --prune=now`.
     5. **`"tag_clobber_or_moved_release_tag_rejection"` — `! [rejected] <tag> (already exists / would clobber existing tag)`:**
        - *Report Symptom:* *"Fetch or push fails because a tag (`v1.0.0`) differs between my local repo and the remote (`would clobber existing tag`)."*
        - *Automatic Fix (`fix_sync_clobbered_tags`):* Lets the user choose 1-click **"Match Remote Tags (`git fetch --tags --force`)"** or **"Force-Update Remote Tag from Local (`git push --force origin refs/tags/<tag>`)"**.
     6. **`"shallow_clone_push_or_fetch_deadlock"` — `! [remote rejected] (shallow update not allowed)` ([SO #28983842](https://stackoverflow.com/questions/28983842), [Jira BAM-12737](https://jira.atlassian.com/browse/BAM-12737)):**
        - *Report Symptom:* *"Push, fetch, or merge fails with `shallow update not allowed` because this repo was cloned with `--depth`."*
        - *Detection:* Checks if `.git/shallow` exists.
        - *Automatic Fix (`fix_unshallow_repository`):* Runs `git fetch --unshallow` (or cleans corrupt shallow grafts and fetches full history).

   - **Category 2: `Lost Work, Deleted Files & Accidental Resets` (`category_id="lost_work"`, `icon_name="history"` — 5 Playbooks):**
     7. **`"orphaned_detached_head_commits"` — Committed in Detached `HEAD` or Lost Commits After `git reset --hard`:**
        - *Report Symptom:* *"I made commits in Detached HEAD (or ran `git reset --hard`), switched branches, and all my commits vanished!"*
        - *Detection:* Scans `git reflog -n 100` and unreachable commits from the last 14 days not reachable from any `refs/heads/*`.
        - *Automatic Fix (`fix_rescue_orphaned_commits`):* Grafts the lost commits onto `rescue/<date>-<short_oid>` or cherry-picks them onto the active branch.
     8. **`"dangling_blobs_never_committed_hard_reset"` — Staged Files with `git add`, Then Ran `git reset --hard` Before Ever Committing ([SO #9750049](https://stackoverflow.com/questions/9750049), [#5473](https://stackoverflow.com/questions/5473)):**
        - *Report Symptom:* *"I ran `git add` on my code, then ran `git reset --hard` BEFORE ever committing — and `git reflog` has nothing!"*
        - *Detection:* Runs `git fsck --full --unreachable --no-reflogs` to find recent unreachable `blob` objects written to `.git/objects/` by `git add`.
        - *Automatic Fix (`fix_recover_dangling_blobs`):* Previews the recovered file contents, matches them to workspace filenames via header/import heuristics, and restores them to disk or `.git/wrench-recovered-files/`.
     9. **`"accidentally_dropped_or_cleared_stash"` — Accidentally Ran `git stash drop` or `git stash clear`:**
        - *Report Symptom:* *"I accidentally dropped or cleared a stash (`git stash drop` / `clear`) and lost my stashed changes!"*
        - *Detection:* Scans `git fsck --unreachable` for dangling commit objects with 2–3 parents whose subject starts with `WIP on ` or `On <branch>:`.
        - *Automatic Fix (`fix_recover_dropped_stashes`):* Previews each recovered stash diff and 1-click restores it to `refs/stash` or applies it to the working tree.
     10. **`"accidentally_deleted_branch_or_force_pushed_remote"` — Deleted an Unmerged Branch or Overwrote Remote Commits with `git push --force`:**
         - *Report Symptom:* *"I accidentally deleted a branch with unmerged commits, OR force-pushed over my teammate's commits on `origin/<branch>`."*
         - *Detection:* Scans `.git/logs/HEAD` and `.git/logs/refs/remotes/origin/*` for recent non-fast-forward / deleted ref transitions.
         - *Automatic Fix (`fix_restore_deleted_branch_or_force_pushed_remote`):* Restores the deleted local branch at its last reflog SHA, or restores `origin/<branch>` to its pre-force-push SHA (`origin/<branch>@{1}`).
     11. **`"committed_leftover_conflict_markers"` — Accidentally Staged & Committed `<<<<<<< HEAD` Conflict Markers into Code:**
         - *Report Symptom:* *"I accidentally committed raw `<<<<<<< HEAD` / `=======` / `>>>>>>>` conflict markers into my source files."*
         - *Detection:* Scans tracked working-tree files and the top unpushed commit diff for raw Git conflict marker lines (`^<{7} `, `^={7}$`, `^>{7} `).
         - *Automatic Fix (`fix_clean_committed_conflict_markers`):* Soft-undoes the accidental conflict-marker commit (if at `HEAD`) and opens the affected files in Wrench's conflict resolution banner.

   - **Category 3: `Tangled History, Bad Merges & Rebase Hell` (`category_id="history_and_merges"`, `icon_name="branch"` — 6 Playbooks):**
     12. **`"committed_to_wrong_protected_branch"` — Unpushed Commits Accidentally Made Directly on `main`/`master` (`GH006`):**
         - *Report Symptom:* *"I accidentally made my commits directly on `main`/`master` instead of a feature branch, and now I can't push."*
         - *Automatic Fix (`fix_move_unpushed_commits_to_feature_branch`):* Creates `<new_branch>` at `HEAD`, resets `main`/`master` cleanly to `origin/main` while preserving all uncommitted working files, and switches to `<new_branch>`.
     13. **`"diverged_rebase_merge_spaghetti"` — Rebased Already-Pushed Commits + Pulled Duplicate-Commit Tangled History:**
         - *Report Symptom:* *"I rebased a branch I had already pushed, then clicked Pull, and now my history has duplicate commits and merge conflicts."*
         - *Detection:* Branch is both `ahead > 0` and `behind > 0` of `@{u}` with duplicated commit subjects in `@{u}..HEAD` and `HEAD..@{u}`.
         - *Automatic Fix (`fix_untangle_diverged_spaghetti`):* Offers 1-click **"Match Remote History Exactly (Keep All My Current Working Files)"** (`git reset --soft @{u}`) or safe `--force-with-lease` after creating a backup tag.
     14. **`"unrelated_histories_deadlock"` — `fatal: refusing to merge unrelated histories` ([GitHub Desktop #1484](https://github.com/desktop/desktop/issues/1484), [SO #37937984](https://stackoverflow.com/questions/37937984)):**
         - *Report Symptom:* *"I ran `git init` locally and committed, then linked a GitHub repo that had a README/License, and now pull/push fails with `refusing to merge unrelated histories`."*
         - *Detection:* `git merge-base HEAD origin/<branch>` exits `1` (two disjoint root commits).
         - *Automatic Fix (`fix_graft_unrelated_histories`):* Rebases/grafts local commits on top of `origin/<branch>` or merges with `--allow-unrelated-histories -X ours`.
     15. **`"accidental_amend_squashed_two_commits"` — Accidentally Ran `git commit --amend` and Squashed New Work into the Previous Commit:**
         - *Report Symptom:* *"I checked `Amend` by mistake and squashed my new changes into the previous commit — split them back into two separate commits!"*
         - *Detection:* Checks if `HEAD@{0}` in reflog is a `commit (amend):` entry.
         - *Automatic Fix (`fix_unamend_and_split_commit`):* Resets `--soft` to `HEAD@{1}` (restoring the previous commit intact as `HEAD` while leaving only the newly amended changes staged in the index ready to be committed separately!).
     16. **`"reverted_merge_commit_blocks_remerge"` — Reverted a Merged PR Earlier (`git revert -m 1`) and Now Re-Merging That Branch Drops Its Changes ("Revert the Revert" Trap):**
         - *Report Symptom:* *"We reverted a merged branch/PR earlier, and now when we try to merge that branch again, Git says `'Already up to date'` or refuses to bring the branch's files back!"*
         - *Detection:* Scans recent `git log --grep="Revert "` on the target branch for a revert of a merge commit whose second parent is an ancestor of the feature branch.
         - *Automatic Fix (`fix_revert_the_revert_and_remerge`):* Automatically reverts the earlier revert commit first (`"Revert the Revert"`) so the original branch changes are restored cleanly alongside the new branch commits.
     17. **`"wedged_sequencer_and_locks"` — Stuck Inside a Half-Finished Rebase / Merge / Cherry-Pick / `git am` + Stale `.lock` Deadlock:**
         - *Report Symptom:* *"My repo is paralyzed mid-rebase/merge/cherry-pick with `.lock` files and conflict debris and won't let me switch branches or pull."*
         - *Automatic Fix (`fix_unwedge_sequencer_and_locks`):* Backs up modified working files, removes stale `.lock` files (verified via `process_guard`), aborts/cleans all stuck `.git/rebase-merge` / `rebase-apply` / `MERGE_HEAD` state, and restores working files.

   - **Category 4: `Files, .gitignore, Submodules & Weird Folders` (`category_id="files_and_folders"`, `icon_name="folder"` — 6 Playbooks):**
     18. **`"nested_git_grey_folder_trap"` — Accidental Nested `.git` Repo / Unclickable Grey Folder on GitHub ([GitHub Desktop #16819](https://github.com/desktop/desktop/issues/16819), [#1770](https://github.com/desktop/desktop/issues/1770)):**
         - *Report Symptom:* *"One of my folders shows up as an empty, unclickable grey folder on GitHub (or Git refuses to track any files inside a subfolder)."*
         - *Detection:* Scans `git ls-files --stage` for mode `160000` (`gitlink`) entries missing from `.gitmodules`, or nested `<subdir>/.git` directories not registered as submodules.
         - *Automatic Fix (`fix_nested_gitlink_grey_folder`):* Archives `<subdir>/.git` to `<repo_parent>/.wrench-nested-git-backup/`, runs `git rm --cached <subdir>`, and stages all actual files inside `<subdir>/` as normal project files.
     19. **`"mass_artifact_bomb_tracked"` — Accidentally Tracked `node_modules/`, `.venv/`, `target/`, `dist/`, `build/` (`git add .` Bomb):**
         - *Report Symptom:* *"I accidentally ran `git add .` and committed `node_modules/`, `.venv/`, `target/`, or `build/` (thousands of files slowing everything down)."*
         - *Automatic Fix (`fix_defuse_mass_artifact_bomb`):* Runs `git rm -r --cached` on the artifact directories, adds them to `.gitignore`, rewrites unpushed commits if needed, and keeps the folders untouched on disk.
     20. **`"gitignore_still_tracking_committed_files"` — Added Files to `.gitignore` But Git Still Tracks & Commits Them ([Reddit `r/git` #1gkc7ox](https://www.reddit.com/r/git/comments/1gkc7ox/)):**
         - *Report Symptom:* *"I added files/folders to `.gitignore`, why does Git STILL show them as modified and stage them every time?!"*
         - *Detection:* Runs `git ls-files -i -c --exclude-standard` to find tracked files in `.git/index` that match `.gitignore`.
         - *Automatic Fix (`fix_apply_gitignore_to_already_tracked_files`):* Runs `git rm -r --cached` on all matching paths so Git stops tracking them while keeping every file intact on disk.
     21. **`"case_collision_or_ghost_dirty_files"` — Case-Insensitive Filename Collision (`Foo.py` vs `foo.py`) or `autocrlf`/`fileMode` Ghost Changes ([SO #6335521](https://stackoverflow.com/questions/6335521)):**
         - *Report Symptom:* *"Two files differ only by uppercase/lowercase (`Foo.py` vs `foo.py`), OR phantom modified files immediately come back right after I click Discard."*
         - *Automatic Fix (`fix_case_collision_and_ghost_files`):* Normalizes index line endings (`git add --renormalize .`), resets `core.fileMode` ghost diffs, and resolves case-colliding index entries.
     22. **`"broken_symlinks_turned_into_text_files"` — Symlinks Turned into Plain Text Files Containing a Path (`core.symlinks=false` — [GitHub Desktop #20269](https://github.com/desktop/desktop/issues/20269), [SO #47374490](https://stackoverflow.com/questions/47374490)):**
         - *Report Symptom:* *"My symbolic links were replaced by 1-line text files containing the target path, or constantly show up as modified."*
         - *Detection:* Scans `git ls-files --stage` for mode `120000` (symlink) entries where the working-tree path is a regular file (`not os.path.islink(p)`).
         - *Automatic Fix (`fix_broken_symlinks`):* Sets `git config core.symlinks true` and recreates proper filesystem symlinks for all mode `120000` index entries.
     23. **`"sparse_checkout_vanished_files_or_accidental_home_git_init"` — 90% of Project Folders Vanished (Accidental Sparse-Checkout) OR Accidentally Ran `git init` in `$HOME` / `Desktop`:**
         - *Report Symptom:* *"Most of my repo's folders disappeared from disk even though `git status` says clean (Sparse-Checkout), OR I accidentally ran `git init` inside my Home/Desktop folder!"*
         - *Detection:* Checks if `core.sparseCheckout` is `true` with missing top-level tree directories, OR if `Path(repo_path).resolve()` equals `Path.home()` or `Path.home() / "Desktop"`.
         - *Automatic Fix (`fix_sparse_vanished_or_home_git_init`):* If sparse-checkout is active, runs `git sparse-checkout disable` + `git checkout -f HEAD` (after backing up dirty files) so all missing project folders reappear; if `repo_path` is `$HOME`/`Desktop`, safely moves the accidental `$HOME/.git` directory to `$HOME/.wrench-quarantined-home-git-<ts>` and unregisters it from Wrench without touching a single personal file!

   - **Category 5: `Corrupted .git, Locks, Permissions & Signing Blockers` (`category_id="corruption_and_locks"`, `icon_name="shield"` — 6 Playbooks):**
     24. **`"corrupt_loose_objects_or_index"` — 0-Byte / Corrupt `.git/objects` After Power Loss (`fatal: loose object is corrupt` / `bad signature 0x00000000` — [SO #1115854](https://stackoverflow.com/questions/1115854), [#69062907](https://stackoverflow.com/questions/69062907)):**
         - *Report Symptom:* *"Every Git command crashes with `fatal: loose object ... is corrupt`, `fatal: bad object HEAD`, or `index file corrupt` after a crash or power outage."*
         - *Detection:* Scans `.git/objects/??/*` for `0`-byte or unreadable zlib files and validates `.git/index` header signature (`DIRC`).
         - *Automatic Fix (`fix_corrupt_objects_or_escalate`):* Quarantines 0-byte corrupt loose objects into `.git/wrench-quarantine/corrupt-objects/`, runs `git fetch --all --prune` to re-download missing objects from remote, and rebuilds `.git/index` via `git read-tree HEAD` (or auto-escalates to Category 6 if local unpushed objects were destroyed).
     25. **`"ref_directory_file_hierarchy_collision"` — `fatal: cannot lock ref 'refs/heads/a/b': 'refs/heads/a' exists` & Corrupt `packed-refs` ([SO #45141188](https://stackoverflow.com/questions/45141188), [#62639637](https://stackoverflow.com/questions/62639637)):**
         - *Report Symptom:* *"Pull, fetch, or checkout fails with `cannot lock ref ... exists; cannot create` or `unable to update local ref`."*
         - *Automatic Fix (`fix_ref_hierarchy_collision_and_packed_refs`):* Prunes stale remote refs (`git remote prune origin`), deduplicates `.git/packed-refs`, resolves conflicting parent/child ref files vs directories, and repairs `refs/remotes/origin/HEAD`.
     26. **`"dubious_ownership_or_root_owned_git_files"` — `fatal: detected dubious ownership` or `sudo git` Root-Owned `.git/objects` Permission Lockout:**
         - *Report Symptom:* *"Git refuses to run (`dubious ownership`), OR I ran `sudo git` once and now commits/fetches fail with `Permission denied` inside `.git/`."*
         - *Detection:* Checks for `dubious ownership` and scans `.git/` for files owned by `uid 0` (`root`) or lacking user write permissions (`not os.access(p, os.W_OK)`).
         - *Automatic Fix (`fix_dubious_ownership_and_root_permissions`):* Adds `safe.directory` and repairs root-owned files inside `.git/` **without requiring `sudo`** by performing a POSIX user-space copy-and-replace swap (`shutil.copyfile(src, tmp)` -> `os.replace(tmp, src)`).
     27. **`"broken_submodule_or_worktree_metadata"` — Deleted Submodule / Linked Worktree Folder (`fatal: not a git repository: ../.git/modules/...` / `already used by worktree` — [GitHub Desktop #17325](https://github.com/desktop/desktop/issues/17325), [#18821](https://github.com/desktop/desktop/issues/18821)):**
         - *Report Symptom:* *"I deleted or moved a submodule or worktree folder in my file manager, and now `git status` or branch checkout fails."*
         - *Automatic Fix (`fix_broken_submodules_and_worktrees`):* Runs `git worktree prune`, cleans orphaned `.git/worktrees/*` locks and stale `.git/modules/*` entries, runs `git submodule absorbgitdirs`, and re-syncs `.gitmodules`.
     28. **`"gpg_or_ssh_commit_signing_lockout"` — `error: gpg failed to sign the data` / `failed to write commit object` Locking Out All Commits & Rebases:**
         - *Report Symptom:* *"Every commit, merge, or rebase fails with `gpg failed to sign the data` or `error: failed to write commit object`."*
         - *Detection:* Checks `commit.gpgsign` / `gpg.format` / `user.signingkey` and tests signing a dummy payload or checks key expiration.
         - *Automatic Fix (`fix_commit_signing_lockout`):* Offers 1-click **"Repair GPG/SSH Agent & Test Key"** or **"Temporarily Disable Commit Signing (`commit.gpgsign=false`) for This Repository So I Can Commit Now"**.
     29. **`"cross_platform_invalid_paths_or_longpaths"` — `Invalid path` (`: * ? " < > |`, `CON`/`AUX`, trailing dot/space) or `Filename too long` Blocking Checkout ([SO #22575662](https://stackoverflow.com/questions/22575662), [Reddit `r/git` #o9w65d](https://www.reddit.com/r/git/comments/o9w65d/)):**
         - *Report Symptom:* *"Clone or branch checkout fails with `error: invalid path` or `Filename too long: unable to checkout working tree`."*
         - *Detection:* Scans `HEAD` tree paths for `> 240` char paths or cross-platform reserved characters/names (`CON`, `PRN`, `AUX`, `NUL`, `:`, `*`, `?`, trailing `.` or space).
         - *Automatic Fix (`fix_invalid_paths_and_longpaths`):* Enables `git config core.longpaths true`, renames illegal index paths safely via `git update-index`, and completes working-tree checkout.

   - **Category 6: `Out-of-Standard: Save My Files, Nuke Local Repo & Fresh-Clone from Remote` (`category_id="out_of_standard_nuclear"`, `icon_name="refresh"` — Fix #30, The Signature Last Hope):**
     30. **`"out_of_standard_clean_reclone_transplant"` — The Signature `"Out-of-Standard"` Clean-Slate Re-Clone & Working-Tree File Transplant Engine (`inspect_remote_rescue_state` & `execute_out_of_standard_reclone_transplant`):**
         - *Report Symptom:* *"Everything in my local `.git` history / LFS queue is hopelessly fucked — back up my working files (excluding `.git`), show me the last remote commit state, nuke my local repo, clone fresh from remote, and copy my working files back!"*
     Designed as the **ultimate, 100% foolproof last hope** when `.git` history, LFS queues, packfiles, or refs are completely FUBAR:
     1. **`inspect_remote_rescue_state(repo_path: str, remote_name: str = "origin") -> RemoteRescueState`:**
        - Reads `remote.<remote_name>.url` from `.git/config` (even if `.git/HEAD` or `.git/objects` is corrupt, by parsing `.git/config` directly with `configparser` if `git remote get-url` fails!).
        - Queries the remote server live via `git ls-remote --heads --symref <remote_url>` (with a 15s timeout) to find the exact remote default/current branch and its latest commit SHA (`remote_head_oid`).
        - Fetches commit metadata (`remote_head_subject`, `remote_head_author`, `remote_head_date`) from local `refs/remotes/<remote>/<branch>` or a temporary shallow fetch if needed.
        - Walks the local working tree (`os.walk(repo_path)`) — **strictly skipping `.git/`** — to count every user file (`working_files_to_backup_count`) and total byte size (`working_files_total_bytes`), plus checks whether `.gitattributes` / `.git/hooks/pre-push` has active Git LFS hooks/filters.
     2. **`execute_out_of_standard_reclone_transplant(...) -> DisasterRecoveryResult`:**
        ```python
        def execute_out_of_standard_reclone_transplant(
            repo_path: str,
            *,
            remote_url: str,
            target_branch: str,
            preserve_ignored_env_files: bool = True,
            preserve_heavy_build_dirs: bool = False,
            disable_lfs_hooks_and_filters: bool = True,
            sync_deleted_tracked_files: bool = False,
            keep_old_broken_archive: bool = True,
            progress_callback: Callable[[Any, Any], None] | None = None,
            cancel_event: threading.Event | None = None,
        ) -> DisasterRecoveryResult:
        ```
        - **Stage 1 (0–20% on `ProgressEvent` bar) — Safe Non-`.git` Working-Tree Backup to Temp Directory:**
          - Creates `<repo_parent>/.wrench-rescue-<repo_name>-<timestamp>/working_files/` on the same filesystem as `repo_path`.
          - Copies all working-tree files from `repo_path` into `working_files/`, **strictly excluding `.git/` and any local commit history / `.git/lfs` cache**.
          - If `preserve_ignored_env_files=True` (default), includes untracked/ignored `.env*` and local config files. If `preserve_heavy_build_dirs=False` (default), skips `node_modules/`, `.venv/`, `target/` during copy (or moves them via instant O(1) `os.rename` into a sibling cache folder and moves them back after clone!).
          - If `disable_lfs_hooks_and_filters=True` and `working_files/.gitattributes` contains `filter=lfs`, comments out or removes `filter=lfs diff=lfs merge=lfs` lines in `working_files/.gitattributes` so the user is never re-trapped in an LFS push loop on a non-LFS remote!
        - **Stage 2 (20–25% on `ProgressEvent` bar) — Atomic Archive of Old Broken Repo ("Nuke Local Repo Safely"):**
          - Moves the broken `repo_path` directory to `<repo_parent>/.wrench-rescue-<repo_name>-<timestamp>/old_broken_repo/` via atomic `shutil.move`.
          - **Safety Guarantee:** If the subsequent `git clone` fails (e.g., network disconnect or user clicks Cancel), Wrench immediately moves `old_broken_repo/` right back to `repo_path` so the user never ends up with an empty folder!
        - **Stage 3 (25–85% on `ProgressEvent` bar) — Fresh Clean Clone from Remote:**
          - Runs `clone_repo(remote_url, repo_path, branch=target_branch, progress_callback=..., cancel_event=cancel_event)` streaming real `ProgressEvent` object counts and MiB/s transfer rates into `BusyOperationDialog` (`VP-2.6c`).
          - If `disable_lfs_hooks_and_filters=True`, runs `git -C <repo_path> lfs uninstall --local` and removes `.git/hooks/pre-push` if it contains `git lfs`.
        - **Stage 4 (85–100% on `ProgressEvent` bar) — Transplant Working Files Back Over Clean Clone:**
          - Copies all backed-up working files from `working_files/` onto the freshly cloned `repo_path` (never touching the fresh `.git/` directory!).
          - If `keep_old_broken_archive=False`, deletes `<repo_parent>/.wrench-rescue-<repo_name>-<timestamp>/`; if `True` (default per `recovery.keep_out_of_standard_backup_archive`), removes only the temporary `working_files/` duplicate and retains `old_broken_repo/` with a 1-click cleanup path returned in `DisasterRecoveryResult.backup_archive_path`.

#### Step 10 — Build `DisasterRecoveryDialog` (`src/wrench/ui/recovery/disaster_recovery_dialog.py`) & Wire `"Help, I Messed Up Bad..."` into `Help` Menu (`src/wrench/ui/main_window.py`)

1. **Help Dropdown Menu & Toolbar Wiring in `src/wrench/ui/main_window.py` (Minimal/Zero Emoji Clutter — Use Clean Typography & Vector SVG Icons from `ui/icons.py`):**
   - In `MainWindow._create_menus()` (right at the top of `help_menu = menu_bar.addMenu(self.tr("&Help"))` at line `~754`):
     ```python
     self.act_messed_up_bad = help_menu.addAction(self.tr("&Help, I Messed Up Bad…"))
     self.act_messed_up_bad.setShortcut(QKeySequence("Ctrl+Shift+H"))
     self.act_messed_up_bad.setToolTip(
         self.tr("Emergency last-resort Git disaster scanner & Out-of-Standard clean-slate recovery")
     )
     self.act_messed_up_bad.triggered.connect(self._on_open_disaster_recovery)
     help_menu.addSeparator()
     ```
   - Also add `"Help, I Messed Up Bad…"` to `RecoveryDialog` (`src/wrench/ui/recovery/recovery_dialog.py`) as a secondary button (`[Help, I Messed Up Bad…]`) whenever any Git operation fails, so a user stuck in an error dialog can escalate directly in 1 click.
2. **Build `DisasterRecoveryDialog(QDialog)` in `src/wrench/ui/recovery/disaster_recovery_dialog.py` (`minWidth = 880`, `minHeight = 620`, Catppuccin Mocha theme — Structured Like a "Report a Person / Report an Issue" Category Wizard with Composed "Mommy" Persona & Minimal/Zero Emoji Clutter):**
   - **AST Guard Reminder:** `src/wrench/ui/recovery/disaster_recovery_dialog.py` lives under `src/wrench/ui/`. NEVER import `pygit2`, `subprocess`, `sqlite3`, `httpx`, `wrench.core.read_ops`, or `wrench.core.write_ops` in this file! Route all forensic scans and recovery executions through `from wrench.core import engine` and `ui.workers.run_in_background`.
   - **Strict Visual Restraint Rule (No Emoji Spam):** Do NOT litter labels, category rows, or buttons with cartoon emojis (`🚨`, `😤`, `🩴`, `🧹`, `🕯️`, `👐`, `📤`, `💥`). Use `ui/icons.py` tintable SVG vector icons and clean Catppuccin typography (`#cdd6f4` Text, `#fab387` Peach, `#f38ba8` Red, `#cba6f7` Mauve). The "Mommy" persona comes through her composed, teasing, softly dominant dialogue copy — not emoji spam.
   - **Proactive Status-Bar `"Mommy found N mess(es) — Come here"` Live Pulse Pill in `MainWindow`:**
     - When `recovery.live_background_health_pulse.enabled` is `True`, whenever a Git operation fails or a repository is opened, `MainWindow` runs `engine.diagnose_catastrophic_repo_state(repo_path, fast_pulse_only=True)` in a background worker.
     - If $N \ge 1$ active disasters are found, a sleek status-bar pill button (`self.mommy_alert_btn = QPushButton("Mommy found N mess(es) — Come here")`, styled in `#fab387` Peach for $N \le 2$ or `#f38ba8` Red `"Mommy found N messes — Kneel by the desk"` for $N \ge 3$) appears in `MainWindow.statusBar()`, opening `DisasterRecoveryDialog` on click.
   - **Top `"Mommy's Inspection & Disappointment Meter"` Header Banner (`self.mommy_header_card`, governed by `recovery.mommy_scolding_persona.enabled`, default `True`):**
     - **4-Level Mommy Disappointment Meter (`self.disappointment_meter = QProgressBar()` + `self.mommy_headline_label`):**
       - **Level 0 ($N = 0$ Active Disasters — `#a6e3a1` Green, 5% fill):**
         - *Headline:* **`Good Posture — Everything Is Clean (For Now)`**
         - *Mommy's Line:* *"You called Mommy over and your repository is actually spotless? Just wanted my attention, didn't you. Pick a category on the left if you're hiding something from me, otherwise behave yourself."*
       - **Level 1 ($N = 1$ Active Disaster — `#f9e2af` Yellow, 35% fill):**
         - *Headline:* **`Disappointed Tilt of the Head (1 Mess Detected)`**
         - *Mommy's Line:* Displays the detected finding's `mommy_scolding_quote` (e.g., for `#1 LFS Ghost Loop`: *"You force-committed a giant file without checking if the remote even supports LFS, and then deleted it in a new commit hoping nobody would notice? That isn't how Git works, sweetheart. Hands off the keyboard. Look at me while Mommy cleans up after you."*).
       - **Level 2 ($N = 2..3$ Simultaneous Disasters — `#fab387` Peach, 70% fill):**
         - *Headline:* **`Slow Sigh & Crossed Arms (N Simultaneous Messes Detected)`**
         - *Mommy's Line:* *"I leave you alone with a terminal for ten minutes and you get yourself tangled in N different messes at once? Stop pasting random commands from the internet—you're only making the knot tighter. Be a good boy and click the button below; Mommy already lined up all N fixes in the exact order you need."*
         - Shows a 1-click **`[Yes Mommy, Fix All N Messes in Safe Order]`** compound rescue button right in the header banner.
       - **Level 3 ($N \ge 4$ Disasters or Corrupt ODB — `#f38ba8` Red, 100% fill):**
         - *Headline:* **`Kneel by the Desk — Mommy Is Taking Over (N Compound Disasters)`**
         - *Mommy's Line:* *"Look at the state of this repository. You broke N things at once (`<list of titles>`). Standard Git commands aren't going to bail you out of this one. Mommy is going to pack your working files into a safe temp folder, wipe this ruined `.git` directory, clone a fresh copy from the remote, and put your files right back where they belong. Don't touch a single key until I say I'm done."*
         - Highlights both **`[Let Mommy Run the 6-Tier Compound Clean-Up]`** and **`[Let Mommy Burn Local .git, Save My Files & Re-Clone Fresh (Recommended)]`**.
     - Search filter input (`self.search_input = QLineEdit()`, placeholder `"Tell Mommy what you broke (e.g. 'lfs loop', 'grey folder', 'dropped stash', 'wrong branch', 'sudo', 'reclone')…"`) + `[Re-Inspect Repository]` button.
     - **Auto-Detected Quick-Jump Pill Strip (`self.auto_detected_banner`):** Clickable `#f38ba8` pills for each of the $N$ detected disasters that jump straight to its category and sub-issue card.
   - **"Report-Page-Style" 2-Column Category ➔ Sub-Offense ➔ Automatic Fix Layout (`QSplitter(Qt.Orientation.Horizontal)`):**
     - **Left Pane — The 6 Report Categories (`self.category_list = QListWidget()`, `280px` width, `#181825` Mantle, `58px` row height):**
       - Styled like a clean "Report User / Report Issue" category picker using vector SVG icons from `ui/icons.py` (`icon_name`), bold title (`13px` `#cdd6f4`), 1-line subtitle (`10px` `#a6adc8`), a `#f38ba8` badge pill (`"N detected"`) whenever auto-detected issues exist in that category, and a right chevron `›`:
         1. **`Push, Upload & Git LFS Loops`** (*6 fixes — LFS ghost loops, >100MB files, `GH007` secrets, private email, `filter-branch` bloat, tag clobber, shallow deadlock*)
         2. **`Lost Work, Deleted Files & Resets`** (*5 fixes — Detached HEAD commits, `git add` + `reset --hard` never-committed dangling blobs, dropped stashes, deleted branches / force-push undo, committed conflict markers*)
         3. **`Tangled History, Merges & Rebase Hell`** (*6 fixes — Committed on `main`, rebase+pull duplicate spaghetti, unrelated histories, accidental `--amend` split, revert-the-revert merge trap, wedged rebase/merge locks*)
         4. **`Files, .gitignore, Submodules & Folders`** (*6 fixes — Unclickable grey GitHub folder / nested `.git`, `node_modules` bomb, `.gitignore` still tracking, case collisions, symlinks turned into text files, sparse vanished files / `$HOME` `git init`*)
         5. **`Corrupt .git, Locks, Permissions & Signing`** (*6 fixes — 0-byte corrupt `.git/objects`, `cannot lock ref` hierarchy collision, `sudo git` root-owned `.git` repair without `sudo`, broken submodules/worktrees, GPG/SSH signing lockout, invalid paths / `longpaths`*)
         6. **`Out-of-Standard: Save Files & Fresh Re-Clone`** (*Nuclear clean-slate: back up non-`.git` working files to temp, inspect remote state, archive/nuke local repo, fresh-clone from remote, copy files back*)
     - **Right Pane — Vertical Stack (`self.right_pane_layout`):**
       - **Top Half — `"Which specific mess did you make?"` Report Sub-Issue Cards (`self.sub_issue_list`):**
         - Displays the selectable sub-issue radio cards for the chosen Category (or matching the search query across all 30 playbooks).
         - Any sub-issue that `diagnose_catastrophic_repo_state` matched in the current repo is pinned to the top of its category with a **`[AUTO-DETECTED]`** pill badge.
       - **Bottom Half — `"Mommy's Diagnosis & Automatic Clean-Up Plan"` Action & Preview Card (`self.fix_detail_card`):**
         - For **Categories 1–5 (Surgical Playbooks #1–#29)**:
           - **Mommy's Dialogue Callout (`self.mommy_speech_bubble`, `#11111b` Crust with `3px solid #cba6f7` Mauve left bar):** Displays **"What Mommy Says:"** (`finding.mommy_scolding_quote`, e.g.:
             - *For `#18 Nested .git Grey Folder`:* *"You initialized a repo inside a subfolder and committed it, didn't you. Now it's an empty grey box on GitHub and none of your files inside that folder were uploaded. Don't pout—let Mommy unpack the gitlink and stage your files properly."*
             - *For `#8 git add + reset --hard`:* *"You staged 400 lines of code with `git add` and immediately ran `git reset --hard` before committing? Good thing Mommy knows how to pull your dangling blobs out of `.git/objects`, or you'd be up all night retyping it for me."*
             - *For `#20 .gitignore Still Tracking`:* *"Adding a file to `.gitignore` after you already committed it doesn't make Git stop watching it, darling. Let me untrack it from the index without touching your file."*
             - *For `#26 sudo git Permission Lockout`:* *"Who told you to type `sudo git`? Forcing a command when it tells you no only locked you out of your own `.git/objects` folder. Keep your hands in your lap while I swap the file ownership back."*).
           - **3 Structured Forensic Sections (Clean Labels, No Emoji Prefixes):**
             1. **"Evidence Found in Your Repo (`affected_items`)"** — exact list of offending files, commits, 0-byte objects, or locks found.
             2. **"Why Your Fix Didn't Work (`why_standard_git_is_stuck`)"** — plain-English explanation of the Git catch-22.
             3. **"How Mommy Will Fix It (`how_wrench_fixes_it`)"** — step-by-step automated preview (always starting with a working-file backup).
           - **Action Buttons:**
             - Primary button: **`[Yes Mommy, Fix This Automatically]`** (and when $N \ge 2$ issues exist: **`[Yes Mommy, Fix All N Messes in Safe Order (Tier 1 ➔ Tier 6)]`**).
             - Secondary button: **`[Let Mommy Burn Local .git, Save My Files & Re-Clone Fresh]`**.
         - For **Category 6 (`Out-of-Standard: Save Files & Fresh Re-Clone`, Playbook #30)**:
           - Displays the live **Remote State vs. Local Working Files Preview Card (`self.remote_state_card`)** populated by `engine.inspect_remote_rescue_state(repo_path)`:
             - **Remote Repository:** `<remote_name>` (`<remote_url>`)
             - **Last Remote Commit / State:** `<target_branch> @ <short_oid>` — `"<remote_head_subject>"` (`<remote_head_author>`, `<remote_head_date>`)
             - **Local Unpushed History to Discard:** `<unpushed_commit_count> broken/unpushed local commit(s)`
             - **Local Working Files to Backup & Restore:** `<working_files_to_backup_count> files (<size_mb> MiB)` (excludes `.git/` and local commit history)
           - **4 Step-by-Step Pipeline Badges:**
             - `1. Back up all working files (excluding .git) to temp dir` ➔ `2. Inspect & confirm remote state` ➔ `3. Nuke broken local repo & fresh-clone remote` ➔ `4. Copy working files back over clean clone`
           - **Checkboxes:** `self.cb_disable_lfs`, `self.cb_preserve_env`, `self.cb_keep_archive`.
           - **Primary Button:** `self.btn_execute_out_of_standard = QPushButton("Yes Mommy, Execute Out-of-Standard Clean Re-Clone & File Transplant…")` (runs inside `BusyOperationDialog` from `VP-2.6c` with real 4-stage `0..100%` progress and live log dropdown).
- **Completion Gate (`VP-2.6d`):** `pytest tests/unit/test_disaster_recovery.py tests/ui/test_disaster_recovery_dialog.py tests/unit/test_no_shortcuts_guard.py`

### Forbidden Decisions for Lower-Tier Models

- DO NOT use a native `QMenu` with `action.setCheckable(True)` for the repository selector; always use `RepoSwitcherPopover`.
- DO NOT `import sqlite3`, `import pygit2`, `import subprocess`, `import httpx`, `from wrench.storage.db import ...`, `from wrench.core import read_ops`, or `from wrench.core import write_ops` in any file under `src/wrench/ui/` (`repo_switcher_popover.py`, `repo_launchpad_tab.py`, `main_window.py`, `changes_tab.py`, `tab_bar.py`) — doing so immediately fails `tests/unit/test_no_shortcuts_guard.py`! In UI files, type-annotate DB connections as `conn: Any` and import `from wrench.storage import repo_registry, get_connection`.
- DO NOT silently skip (`if rec.is_missing: continue`) missing repositories in the dropdown or silently catch `except Exception: logger.debug(...)` when opening a missing/corrupt repository path.
- DO NOT keep `self.select_all_cb` visible when `self.files_list.count() == 0` in `ChangesTab`.
- DO NOT use `setFixedHeight(180)` on `GitTerminalDrawer` or `setFixedHeight(160)` on `ActivityLogBar.scrollback`; both must be user-resizable via drag handle / `QSplitter` and persist their height in `SettingsRegistry`.
- DO NOT break `MainWindow.changes_tab` or `MainWindow.history_tab` attribute access in existing unit/UI tests; they must always resolve to the currently active `RepoWorkspaceSession`'s `ChangesTab` and `HistoryTab`.
- DO NOT emulate progress bars with fake `QTimer` percentage ticks or drop `stage`/`raw_line` in `WorkerThread._progress_cb`; always drive `BusyOperationDialog` from real `ProgressEvent` telemetry parsed from `git` sideband output or countable step indices, and keep legacy `Callable[[int], None]` callers working.
- DO NOT print unredacted tokens/credentials in `detailed_telemetry.py` (`SEC-3`), and DO NOT install `conn.set_trace_callback` or telemetry hooks when `--detailed` (`DETAILED_TELEMETRY_ACTIVE`) is `False` (`OPT-1` zero overhead).
- DO NOT copy `.git/` or `.git/lfs/` into the working-tree backup during an `"Out-of-Standard"` Clean-Slate Re-Clone (`execute_out_of_standard_reclone_transplant`), as doing so would copy the corrupted local commit history back into the fresh clone! Always exclude `.git` from `working_files/` and archive the old repo in `old_broken_repo/` before cloning so zero user files can ever be lost if the network drops mid-clone.

### Acceptance Check

- [x] Clicking `Current repository` in `ContextHeaderBar` opens the Catppuccin-styled `RepoSwitcherPopover` with instant search, branch/path subtitles, `[+ Tab]` multi-repo open button, and a `MISSING / MOVED REPOSITORIES` section with `[Locate…]` and `[Remove]` buttons whenever a repo folder is deleted or moved on disk.
- [x] Dragging the top border / splitter handle of `GitTerminalDrawer` (`Ctrl+``) or `ActivityLogBar` smoothly resizes the console height and persists it across restarts.
- [x] In `ChangesTab`, when `0 changed files` are present, the `SelectAllCheckBox` is completely hidden.
- [x] Multiple repositories can be opened simultaneously, every tab displays `(repo-name)` in circular brackets (`Changes (wrench)`, `History (astryx)`, `Issue #14055 (astryx)`), each repository has its own `Launchpad (<repo>)` tab, and clicking any tab automatically switches `ContextHeaderBar` (Repo, Branch, Sync status) to that tab's repository.
- [x] `BusyOperationDialog` displays real phase-weighted `0..100%` progress (`ProgressEvent`) with live object counters (`1,420 / 2,119`), transfer rate (`12.15 MiB/s`), elapsed time, and an expandable `[▾ View Detailed Logs]` dropdown streaming every live `git` stderr/stdout line.
- [x] Running `./bin/wrench-debug --detailed` activates `install_detailed_telemetry()` and outputs microsecond-timestamped `[WORKER:SCHEDULED/STARTED/PROGRESS/COMPLETED/FAILED]`, `[GIT-CLI:SPAWN/STDERR_LINE/EXIT/EXCEPTION]`, `[PYGIT2:START/FINISH]`, `[SQLITE:EXEC]`, `[FORGE-HTTP:REQUEST/RESPONSE]`, `[WATCHER:FS_EVENT]`, `[SETTINGS:CHANGED/GATE_DISABLED]`, and full stack traces for every caught or uncaught exception.
- [ ] Clicking `Help -> Help, I Messed Up Bad…` (`Ctrl+Shift+H`) opens the Report-Page-Style 6-Category `DisasterRecoveryDialog` with the composed "Mommy" persona (minimal/zero emoji clutter, vector SVG category icons), auto-detects any single or $N$-way compound combination across all 30 catastrophic Git states, displays the live remote commit state (`inspect_remote_rescue_state`), and executes either the 1-click surgical/compound playbook (`[Yes Mommy, Fix All N Messes in Safe Order]`) or the 4-stage `"Out-of-Standard"` Clean-Slate Re-Clone & Working-Tree File Transplant.

---

## VP-3 — Git Worktrees UI, Bare-Hub Mode & Cross-Worktree Operations (`FR-1.13`, `FR-1.15`, `FR-1.17`)

**Why this position:** Enables multi-branch concurrency across Wrench's workspace tabs ([GitHub Desktop \#19307](https://github.com/desktop/desktop/issues/19307), [\#22308](https://github.com/desktop/desktop/issues/22308), [\#22714](https://github.com/desktop/desktop/issues/22714), [Sublime Merge \#757](https://github.com/sublimehq/sublime_merge/issues/757), [Lazygit \#3100](https://github.com/jesseduffield/lazygit/issues/3100)). **Prerequisites:** `VP-2` acceptance check passed. **Mandatory UI Spec Reference:** MUST read and implement `ui-planning.md §2.1` (Worktree Tabs), `§6.17` (`WorktreePanel` & Bare-Repo Worktree Hub), and `§8 Step 30`. **Mandatory Optimizations Reminder for Lower-Tier Models (`DO NOT SKIP`):**

- Parse `git worktree list --porcelain -z` in a background worker (`OPT-6` generation token) and share the single parent object-database cache across linked worktree tabs so opening 3 worktrees of the same repo does not duplicate forge/avatar caches.

### Step 0 — Repo-state reconciliation

- Inspect `src/wrench/core/read_ops.py` (locate the v1 Bare Repo check), `src/wrench/ui/tabs/tab_bar.py`, and `src/wrench/ui/main_window.py`.


#### Step 0b: Verified Repo Reality (read BEFORE Step 1)

**Verify first:** `grep -c '^\s*key="worktrees' src/wrench/storage/settings_registry.py` -> Expected: `2` (`worktrees.enabled`, `worktrees.bare_hub.enabled` already registered).
**Verified git 2.43 behavior:**
- `git worktree list --porcelain`: blank-line separated blocks (`worktree <path>`, `HEAD <sha>`, `branch refs/heads/<name>` or `detached`, optional `locked [reason]`, optional `prunable [reason]`).
- Dirty worktree removal requires `--force`; LOCKED worktree removal requires `-f -f` (confirm with user first).
- Branch already checked out elsewhere exits 128 (`already used by worktree at`) -> map to friendly `WrenchGitError`.
- Always resolve linked worktree `.git` file via `core/paths.py::resolve_git_dir`.

### Step 1 — Register `VP-3` settings & create `src/wrench/core/worktrees.py`

1. In `src/wrench/storage/settings_registry.py`, register:  
   - `worktrees.enabled` (`BOOL`, default `True`, category `"Worktrees & Submodules"`, label `"Enable Git Worktrees management UI"`)  
   - `worktrees.path_template` (`STR`, default `"../{repo_name}-{branch_slug}"`, category `"Worktrees & Submodules"`, label `"Default directory path template for new worktrees"`, parent `"worktrees.enabled"`)  
   - `worktrees.bare_hub.enabled` (`BOOL`, default `True`, category `"Worktrees & Submodules"`, label `"Allow opening bare repositories as a Worktree Hub"`, parent `"worktrees.enabled"`)  
   - `worktrees.cross_cherry_pick.enabled` (`BOOL`, default `True`, category `"Worktrees & Submodules"`, label `"Allow cherry-picking commits directly into another worktree"`, parent `"worktrees.enabled"`)  
   - `workspace.named_sessions.enabled` (`BOOL`, default `True`, category `"General & UI"`, label `"Enable saving and restoring named multi-tab workspace sessions"`)  
2. Create `src/wrench/core/worktrees.py` with:

```py
@dataclass(frozen=True)
class WorktreeInfo:
    path: str
    head_oid: str
    branch_name: str | None
    is_bare: bool
    is_locked: bool
    lock_reason: str | None
    is_prunable: bool
```

   - `list_worktrees(repo_path: str) -> list[WorktreeInfo]` parsing `git -C <repo_path> worktree list --porcelain -z`.  
   - `format_worktree_path(repo_path: str, branch_name: str, template: str) -> str` replacing `{repo_name}` and `{branch_slug}` (where `/` in branch names is replaced with `-`).  
   - `add_worktree(repo_path: str, target_path: str, branch: str, create_branch: bool = False) -> WorktreeInfo`.  
   - `lock_worktree(repo_path: str, worktree_path: str, reason: str = "") -> None` and `unlock_worktree(repo_path: str, worktree_path: str) -> None`.  
   - `remove_worktree(repo_path: str, worktree_path: str, force: bool = False) -> None` and `prune_worktrees(repo_path: str) -> None`.  
3. In `src/wrench/core/read_ops.py`, update the Bare Repo check: if `repo.is_bare` is `True` and `settings.get_bool("worktrees.bare_hub.enabled", repo_path)` is `True`, do NOT raise `BareRepositoryError`; instead return `is_bare_hub=True` so UI opens the Worktree Hub view ([Lazygit \#3100](https://github.com/jesseduffield/lazygit/issues/3100), [\#5469](https://github.com/jesseduffield/lazygit/issues/5469)).  
- **Completion Gate:** `pytest tests/core/test_worktrees.py`

### Step 2 — Build `src/wrench/ui/widgets/worktree_panel.py` & Named Sessions in `wrench.db`

- Create `WorktreePanel(QWidget)` in `src/wrench/ui/widgets/worktree_panel.py` listing linked worktrees with full filesystem path tooltip on hover ([GitHub Desktop Issues](https://github.com/desktop/desktop/issues)), `Open in New Tab`, `Add Worktree` (pre-filling path from `worktrees.path_template`), `Lock/Unlock`, `Remove`, and `Prune`.  
- Add `"Cherry-Pick to Worktree..."` submenu in `HistoryTab` when \>1 worktree exists and `worktrees.cross_cherry_pick.enabled` is `True` ([GitHub Desktop \#22714](https://github.com/desktop/desktop/issues/22714)).  
- Add SQLite table `workspace_sessions(session_name TEXT PRIMARY KEY, repo_paths_json TEXT NOT NULL, active_index INTEGER NOT NULL)` and `SessionMenu` under `File -> Workspace Sessions` ([Sublime Merge \#789](https://github.com/sublimehq/sublime_merge/issues/789)).  
- **Completion Gate:** `pytest tests/ui/test_worktree_ui.py`

### Forbidden Decisions for Lower-Tier Models

- DO NOT allow checking out a branch in Worktree A if `list_worktrees()` shows that branch is already checked out in Worktree B; instead prompt the user to switch to Worktree B's tab.

### Acceptance Check

- [ ] Creating, locking, unlocking, and opening worktrees in tabs works; bare repositories with worktrees open into the Worktree Hub; toggling `worktrees.enabled = False` hides `WorktreePanel` completely.

## VP-4 — Git Submodules Lifecycle & Batch Sync Manager (`FR-1.14`)

**Why this position:** Completes multi-repository hierarchy management alongside `VP-3` worktrees. **Prerequisites:** `VP-3` acceptance check passed. **Mandatory UI Spec Reference:** MUST read and implement `ui-planning.md §6.3` (`SubmodulePanel`) and `§8 Step 31`. **Mandatory Optimizations Reminder for Lower-Tier Models (`DO NOT SKIP`):**

- If `submodules.enabled` is `False` or `.gitmodules` does not exist at `os.path.join(repo_path, ".gitmodules")`, short-circuit `list_submodules()` in `< 0.1ms` without spawning `git submodule status`.

### Step 0 — Repo-state reconciliation

- Inspect `src/wrench/core/engine.py` and the repository sidebar in `src/wrench/ui/`.


#### Step 0b: Verified Repo Reality (read BEFORE Step 1)

**Verify first:** `src/wrench/core/submodules.py` ALREADY implements `list_submodules`, `submodule_status`, `init_submodule`, `update_submodules`, `sync_submodules`, `add_submodule` (plus `ui/dialogs/submodule_dialog.py`).
**DO NOT create** duplicate `SubmoduleInfo` or `init_submodules`. Extend `Submodule` / `SubmoduleStatus` (BOTH `models.py` and `engine.py` copies) with optional defaulted fields if needed. `submodules.enabled` and `submodules.auto_init` are already registered.

### Step 1 — Register `VP-4` settings & create `src/wrench/core/submodules.py`

1. In `src/wrench/storage/settings_registry.py`, register:  
   - `submodules.enabled` (`BOOL`, default `True`, category `"Worktrees & Submodules"`, label `"Enable Git Submodules panel and status checks"`)  
   - `submodules.auto_recurse_on_pull` (`BOOL`, default `False`, category `"Worktrees & Submodules"`, label `"Pass --recurse-submodules automatically on Pull/Fetch"`, parent `"submodules.enabled"`)  
   - `submodules.dirty_badge.enabled` (`BOOL`, default `True`, category `"Worktrees & Submodules"`, label `"Show dirty/uninitialized badges on submodules"`, parent `"submodules.enabled"`)  
2. Create `src/wrench/core/submodules.py` with:

```py
@dataclass(frozen=True)
class SubmoduleInfo:
    name: str
    path: str
    url: str
    head_oid: str | None
    index_oid: str | None
    status: str  # "clean", "uninitialized", "modified", "dirty_workdir"
```

   - `list_submodules(repo_path: str) -> list[SubmoduleInfo]` (returns `[]` immediately if `not settings.get_bool("submodules.enabled", repo_path)`).  
   - `init_submodules(repo_path: str, paths: list[str] | None = None) -> None` (`git submodule update --init --recursive`).  
   - `sync_submodules(repo_path: str) -> None` (`git submodule sync --recursive`).  
   - `add_submodule(repo_path: str, url: str, relative_path: str, branch: str | None = None) -> None`.  
- **Completion Gate:** `pytest tests/unit/test_submodules.py`

### Step 2 — Build `src/wrench/ui/widgets/submodule_panel.py`

- Create `SubmodulePanel(QWidget)` in the sidebar with status badges (`clean`, `modified`, `uninitialized`), double-click to open the submodule repository in a new Wrench tab, and toolbar buttons for `Init/Update All`, `Sync URLs`, and `Add Submodule...`.  
- Connect `setting_changed`: when `submodules.enabled` is `False`, hide `SubmodulePanel`.  
- **Completion Gate:** `pytest tests/ui/test_submodule_panel.py`

### Forbidden Decisions for Lower-Tier Models

- DO NOT run `git submodule status` synchronously on the main GUI thread; always dispatch through `ui.workers.run_in_background`.

### Acceptance Check

- [ ] Submodules list with accurate status badges, open in a new tab on double-click, update recursively, and disappear with zero subprocess calls when `submodules.enabled` is `False`.

## VP-5 — Commit Message Templates & Co-Authors Autocomplete UI (`FR-2.5`, `FR-2.6`)

**Why this position:** Enhances the daily commit authoring box in `ChangesTab` before PR/Issue features land. **Prerequisites:** `VP-4` acceptance check passed. **Mandatory UI Spec Reference:** MUST read and implement `ui-planning.md §3.1` (`CoAuthorInputWidget` & Template Selector) and `§8 Step 32`. **Mandatory Optimizations Reminder for Lower-Tier Models (`DO NOT SKIP`):**

- Scan contributor `(name, email)` pairs from `pygit2` once per repo open in a background worker and cache the deduplicated list in memory; only invalidate when `HEAD` OID changes.

### Step 0 — Repo-state reconciliation

- Inspect `src/wrench/ui/tabs/changes_tab.py` and `src/wrench/core/read_ops.py`.

### Step 1 — Register `VP-5` settings & create `src/wrench/core/commit_helpers.py`

1. In `src/wrench/storage/settings_registry.py`, register:  
   - `commit.templates.enabled` (`BOOL`, default `True`, category `"Staging & Commits"`, label `"Enable commit message templates"`)  
   - `commit.templates.auto_load_gitconfig` (`BOOL`, default `True`, category `"Staging & Commits"`, label `"Auto-fill commit box from Git commit.template config"`, parent `"commit.templates.enabled"`)  
   - `commit.coauthors_ui.enabled` (`BOOL`, default `True`, category `"Staging & Commits"`, label `"Show Co-authored-by autocomplete bar in commit box"`)  
2. Create `src/wrench/core/commit_helpers.py`:  
   - `get_gitconfig_commit_template(repo_path: str) -> str | None`: reads `commit.template` via `pygit2.Repository(repo_path).config`, expands `~`, reads file text, and strips lines starting with `#`.  
   - `list_recent_contributors(repo_path: str, limit: int = 200) -> list[tuple[str, str]]`: walks up to `limit` recent commits via `pygit2` and returns deduplicated `(author_name, author_email)` pairs for co-author autocomplete.  
   - `format_commit_message_with_trailers(body: str, coauthors: list[tuple[str, str]]) -> str`: appends `Co-authored-by: Name <email>` trailers cleanly separated by a blank line.  
- **Completion Gate:** `pytest tests/core/test_commit_helpers.py`

### Step 2 — Build `src/wrench/ui/widgets/coauthor_input.py` & Template Selector in `ChangesTab`

- Create `CoAuthorInputWidget(QWidget)` providing a tag/pill input with `QCompleter` matching contributor names and emails, plus a `Template` dropdown button in `ChangesTab` to load/save custom templates in `wrench.db` (`commit_templates` table).  
- Hide `CoAuthorInputWidget` when `commit.coauthors_ui.enabled` is `False`, and hide the template dropdown when `commit.templates.enabled` is `False`.  
- **Completion Gate:** `pytest tests/ui/test_commit_templates_coauthors.py`

### Forbidden Decisions for Lower-Tier Models

- DO NOT overwrite non-empty user-typed text in the commit message box when auto-loading `commit.template`; only populate when the commit message input is empty.

### Acceptance Check

- [ ] Opening a repo with `commit.template` populates the empty commit box; selecting co-authors appends valid `Co-authored-by:` trailers; toggling either setting off in `Ctrl+,` hides its widget immediately.

## VP-6 — PR Inline Code Review, Line Comments, 1-Click Checkout & Live CI Log Streaming (`FR-5.10`, `FR-5.13`)

**Why this position:** Deepens `src/wrench/forge` so users can review PRs, check out PR branches, and read failing CI logs without leaving Wrench ([Lazygit \#3639](https://github.com/jesseduffield/lazygit/issues/3639), [Sublime Merge \#293](https://github.com/sublimehq/sublime_merge/issues/293)). **Prerequisites:** `VP-5` acceptance check passed. **Mandatory UI Spec Reference:** MUST read and implement `ui-planning.md §6.18` (`PRReviewOverlayWidget` & `CILogDrawer`), `§5.5 OPT-5/OPT-6`, and `§8 Step 33`. **Mandatory Optimizations Reminder for Lower-Tier Models (`DO NOT SKIP`):**

- **Ring-Buffer Log Streaming (`OPT-5`):** Set `CILogDrawer` text view to `setMaximumBlockCount(5000)` and batch incoming log chunks into `50ms` `QTimer` flush ticks so large CI logs never freeze the UI.  
- **ETag / Conditional HTTP Requests:** Send `If-None-Match` headers on `httpx` PR comment polls so unchanged PR threads return `304 Not Modified` with zero JSON parsing overhead.

### Step 0 — Repo-state reconciliation

- Inspect `src/wrench/forge/capability.py`, `src/wrench/forge/registry.py`, and `src/wrench/forge/adapters/`.

### Step 1 — Register `VP-6` settings & extend Forge capability adapters

1. In `src/wrench/storage/settings_registry.py`, register:  
   - `forge.pr_inline_comments.enabled` (`BOOL`, default `True`, category `"Forges & CI"`, label `"Show inline PR review comments inside Diff Viewer"`, parent `"forge.enabled"`)  
   - `forge.ci_log_streaming.enabled` (`BOOL`, default `True`, category `"Forges & CI"`, label `"Enable live CI/CD job log streaming and re-run controls"`, parent `"forge.enabled"`)  
2. In `src/wrench/forge/capability.py`, add dataclasses and capability methods:

```py
@dataclass(frozen=True)
class PRReviewComment:
    comment_id: str
    thread_id: str
    path: str
    line: int
    author: str
    body: str
    created_at: str
    is_resolved: bool


class SupportsPRReview(Protocol):
    def list_pr_comments(self, repo_slug: str, pr_number: int) -> list[PRReviewComment]: ...
    def post_pr_line_comment(
        self, repo_slug: str, pr_number: int, commit_id: str, path: str, line: int, body: str
    ) -> PRReviewComment: ...
    def resolve_pr_thread(
        self, repo_slug: str, pr_number: int, thread_id: str, resolved: bool
    ) -> None: ...
    def submit_pr_review(
        self, repo_slug: str, pr_number: int, event: str, body: str
    ) -> None: ...  # event: "APPROVE", "REQUEST_CHANGES", "COMMENT"


class SupportsCILogs(Protocol):
    def get_ci_job_log(self, repo_slug: str, job_id: str) -> str: ...
    def rerun_ci_job(self, repo_slug: str, job_id: str) -> bool: ...
```

   Implement these methods across `github.py`, `gitlab.py`, `forgejo.py`, and `bitbucket.py`, plus `checkout_pr_branch(repo_path: str, remote_name: str, pr_number: int, local_branch_name: str)` in `src/wrench/core/write_ops.py` (`git fetch <remote> pull/<id>/head:<branch>` or `merge-requests/<id>/head:<branch>`).

- **Completion Gate:** `pytest tests/unit/forge/test_pr_inline_review.py`

### Step 2 — Build `src/wrench/ui/widgets/pr_review_overlay.py` & CI Log Drawer

- Create `PRReviewOverlayWidget` rendering collapsible comment threads inside the diff view at `(path, line)` with `Reply`, `Resolve/Unresolve`, and top-level `Approve` / `Request Changes` review submission buttons, plus a `Checkout PR Locally` button.  
- Create `CILogDrawer(QWidget)` displaying step logs and a `Re-run Failed Job` button.  
- Connect both to `SettingsRegistry` so disabling `forge.pr_inline_comments.enabled` or `forge.ci_log_streaming.enabled` hides the UI and stops fetching comment/log payloads.  
- **Completion Gate:** `pytest tests/ui/test_pr_review_and_ci_logs_ui.py`

### Forbidden Decisions for Lower-Tier Models

- DO NOT poll CI logs in an infinite loop when the `CILogDrawer` is closed or hidden; only fetch logs when the user expands a job row and `forge.ci_log_streaming.enabled` is `True`.

### Acceptance Check

- [ ] Viewing a PR renders inline review comments at the matching diff lines, allows replying/resolving and checking out the PR branch in 1 click, and streams CI logs on demand.

## VP-7 — Issue Board / Issue Tracker View & `#` Commit Autocomplete (`FR-5.11`)

**Why this position:** Completes the forge collaboration triad (PRs, CI, Issues) using the same capability adapter pattern. **Prerequisites:** `VP-6` acceptance check passed. **Mandatory UI Spec Reference:** MUST read and implement `ui-planning.md §2.1`, `§2.2` (`LazyTabContainer`), `§3.1` (`IssueCompleter`), and `§8 Step 34`. **Mandatory Optimizations Reminder for Lower-Tier Models (`DO NOT SKIP`):**

- **Lazy Tab Loading (`OPT-1`):** `IssueListTab` MUST remain uninstantiated until the user clicks the `Issues` tab.  
- **Zero-Latency `#` Autocomplete (`OPT-4`):** `IssueCompleter` MUST query the local SQLite `cached_issues` table in memory (`< 1ms`) rather than making network calls on keystrokes.

### Step 0 — Repo-state reconciliation

- Inspect `src/wrench/forge/capability.py` and `src/wrench/ui/tabs/`.


#### Step 0b: Verified Repo Reality (read BEFORE Step 1)

**Verify first:** `src/wrench/ui/tabs/issue_list_tab.py` (`IssueListTab`), `issue_detail_tab.py`, and `pr_detail_tab.py` ALREADY exist, and all 4 forge adapters implement `list_issues` / `get_issue`.
**DO NOT create** a duplicate `issues_tab.py` or `IssueItem`. Extend `forge.models.Issue` with optional defaulted fields (`number`, `labels`, `assignees`) and build the missing conversation threads, emoji reactions, `create_issue`/`set_issue_state`, `cached_issues` SQLite table, and `#` `issue_completer.py` in `ChangesTab`.

### Step 1 — Register `VP-7` settings & implement Issue CRUD in forge adapters

1. In `src/wrench/storage/settings_registry.py`, register:  
   - `forge.issues_tab.enabled` (`BOOL`, default `True`, category `"Forges & CI"`, label `"Show Issues tab in repository workspace"`, parent `"forge.enabled"`)  
   - `forge.commit_issue_autocomplete.enabled` (`BOOL`, default `True`, category `"Forges & CI"`, label `"Autocomplete #issue numbers in commit message box"`, parent `"forge.enabled"`)  
2. In `src/wrench/forge/capability.py`, verify or add `IssueItem(number, title, state, labels, assignees, author, body, web_url)` and `list_issues`, `create_issue`, `set_issue_state` across GitHub, GitLab, Forgejo, and Bitbucket adapters, caching results in `wrench.db` (`cached_issues` table) for fast `#` autocomplete.  
- **Completion Gate:** `pytest tests/unit/forge/test_issues_capability.py`

### Step 2 — Build `src/wrench/ui/tabs/issue_list_tab.py` & `src/wrench/ui/widgets/issue_completer.py`

- Create `IssuesTab(QWidget)` with Open/Closed filter, search bar, label pills, `New Issue` modal, and a `Create Branch for Issue` button (which creates `issue-{number}-{slug}` and switches to it).  
- Create `IssueCompleter` attached to the commit message `QPlainTextEdit` in `ChangesTab` so typing `#` pops up matching `(number, title)` items (disabled if `forge.commit_issue_autocomplete.enabled` is `False`).  
- Hide `IssuesTab` immediately when `forge.issues_tab.enabled` or `forge.enabled` is `False`.  
- **Completion Gate:** `pytest tests/ui/test_issues_tab.py`

### Forbidden Decisions for Lower-Tier Models

- DO NOT make synchronous network calls on every keystroke after `#`; always query the in-memory / SQLite `cached_issues` list populated in the background.

### Acceptance Check

- [ ] `IssuesTab` lists, filters, and creates issues; typing `#` in the commit box autocompletes issue numbers; turning `forge.issues_tab.enabled` off removes the `Issues` tab immediately.

## VP-8 — Multi-Account Switching, Per-Repo Identity/SSH Binding & Assisted Multi-Forge Setup Wizard (`FR-5.12`, `FR-6.11`)

**Status:** ✅ **Completed** (v0.7.0) — settings, schema v6 (`account_routing_rules`), `account_router.py` env routing, `setup_assistant.py` (scan/group/verify/save/batch-link/SSH), both dialogs, MainWindow/Changes/Launchpad/Settings wiring, and tests landed. Verified by `tests/unit/credentials/test_multi_account.py`, `tests/unit/forge/test_assisted_forge_setup.py`, `tests/ui/test_account_rules_dialog.py`, `tests/ui/test_assisted_forge_setup_dialog.py`, and `tests/unit/test_no_shortcuts_guard.py`.

**Implementation notes (as built):**
- Specs live in `storage/settings_defaults.py` (not `settings_registry.py`), both `GLOBAL_ONLY` + `NORMAL` tier under `Forges & CI`.
- Routing identity (`GIT_AUTHOR_*` / `GIT_COMMITTER_*`), `GIT_SSH_COMMAND`, and `WRENCH_REPO_PATH` are injected only via `write_ops._git_env(repo_path)`; repo `.git/config` is never mutated. `git_credential_helper._resolve_account()` checks the routed account first.
- UI reuses the existing `ChangesTab.account_btn` menu and adds Repository menu + Forge settings page + RepoSwitcher/Launchpad/post-discovery entries; no separate header pill. New UI strings contain no emojis.
- `ForgeAdapter.verify_credentials(token=...)` backs built-in verification; lightweight verifiers cover Azure Repos, SourceHut, Gerrit, SourceForge, and Tangled (full PR/Issue adapters remain VP-9/VP-26); Radicle uses `rad auth` + SSH.

**Why this position:** Allows users with separate Work and Personal accounts on the same forge (e.g. two GitHub accounts) to bind credentials, SSH keys, and Git author identities per repository or parent folder, AND provides a 1-click Assisted Setup Wizard (`AssistedForgeSetupWizard`) that detects unlinked remotes across all opened/discovered repositories, launches pre-scoped token creation pages or OAuth Device Flows across all supported forges, uploads SSH public keys, and batch-links matching repositories automatically. **Prerequisites:** `VP-7` acceptance check passed. **Mandatory UI Spec Reference:** MUST read and implement `ui-planning.md §6.19` (`AccountRulesDialog` & `AssistedForgeSetupWizard`) and `§8 Step 35`. **Mandatory Optimizations Reminder for Lower-Tier Models (`DO NOT SKIP`):**

- Cache `account_routing_rules` sorted by descending `len(path_prefix)` in memory in `AccountRouter` and rebuild the list only when `account_routing_rules` is modified in `AccountRulesDialog`.

### Step 0 — Repo-state reconciliation

- Inspect `src/wrench/credentials/`, `src/wrench/forge/registry.py`, `src/wrench/ui/dialogs/accounts_dialog.py`, and `src/wrench/ui/dialogs/link_dialog.py`.

### Step 1 — Register `VP-8` settings & create `src/wrench/credentials/account_router.py`

1. In `src/wrench/storage/settings_registry.py`, register:  
   - `credentials.multi_account_rules.enabled` (`BOOL`, default `True`, category `"Forges & CI"`, label `"Enable per-repository / directory multi-account & SSH key routing"`)  
   - `forge.assisted_setup.enabled` (`BOOL`, default `True`, category `"Forges & CI"`, label `"Enable Assisted Multi-Forge Setup & Auto-Link Wizard for unlinked repositories"`, parent `"forge.enabled"`)  
2. Create SQLite table `account_routing_rules` in `wrench.db`:

```sql
CREATE TABLE IF NOT EXISTS account_routing_rules (
    rule_id INTEGER PRIMARY KEY AUTOINCREMENT,
    path_prefix TEXT NOT NULL UNIQUE,
    forge_account_id TEXT,
    git_user_name TEXT,
    git_user_email TEXT,
    ssh_key_path TEXT
);
```

3. Create `src/wrench/credentials/account_router.py` with `resolve_account_for_repo(repo_path: str) -> AccountRoute | None` (matching longest `path_prefix` when `credentials.multi_account_rules.enabled` is `True`).  
4. In `src/wrench/core/write_ops.py`, if `resolve_account_for_repo(repo_path)` returns an `ssh_key_path`, pass `GIT_SSH_COMMAND="ssh -i <ssh_key_path> -o IdentitiesOnly=yes"` in the subprocess environment for `fetch`, `pull`, `push`, and `clone`.  
- **Completion Gate:** `pytest tests/unit/credentials/test_multi_account.py`

### Step 2 — Build `src/wrench/ui/dialogs/account_rules_dialog.py`

- Create `AccountRulesDialog(QDialog)` accessible from Preferences and the top-right Account Switcher pill in `MainWindow`, allowing users to map directory prefixes (e.g. `~/work/` vs `~/personal/`) to specific forge accounts, SSH keys, and `user.name`/`user.email`.  
- **Completion Gate:** `pytest tests/ui/test_account_rules_dialog.py`

### Step 3 — Build Assisted Multi-Forge Setup & Batch Repository Linking Wizard (`src/wrench/forge/setup_assistant.py` & `src/wrench/ui/dialogs/assisted_forge_setup_dialog.py` — `FR-6.11`)

1. **Create `src/wrench/forge/setup_assistant.py`:**
   - **Data Models (`src/wrench/core/models.py` — Append-Only per `FLASH-1`):**
     ```python
     @dataclass(slots=True, frozen=True)
     class UnlinkedRepoRemoteCandidate:
         repo_id: int
         repo_path: str
         repo_display_name: str
         remote_name: str
         remote_url: str
         detected_provider: str       # "github" | "gitlab" | "forgejo" | "gitea" | "codeberg" | "bitbucket" | "sourceforge" | "azure_repos" | "sourcehut" | "radicle" | "gerrit" | "tangled"
         host_domain: str
         owner_slug: str
         repo_slug: str
         is_ssh_remote: bool
         matching_account_ids: tuple[int, ...] = ()

     @dataclass(slots=True, frozen=True)
     class ForgeProviderSetupGuide:
         provider: str
         display_name: str
         supports_oauth_device_flow: bool
         token_creation_url_template: str  # e.g. "https://{host}/settings/tokens/new?description=Wrench+Git+Client&scopes=repo,read:org,workflow"
         required_scopes_summary: str
         supports_ssh_key_upload_api: bool
     ```
   - **Provider Pre-Filled Token URL Templates (`PROVIDER_SETUP_GUIDES`):**
     - `github`: `https://{host}/settings/tokens/new?description=Wrench+Git+Client&scopes=repo,read:org,workflow` (plus RFC 8628 OAuth Device Flow support).
     - `gitlab`: `https://{host}/-/user_settings/personal_access_tokens?name=Wrench+Git+Client&scopes=api,read_user,write_repository`.
     - `codeberg` / `forgejo` / `gitea`: `https://{host}/user/settings/applications` (scopes: `repo`, `issue`, `user`, `organization`).
     - `bitbucket`: `https://bitbucket.org/account/settings/app-passwords/new` (scopes: `Repositories: Read/Write`, `Pull requests: Read/Write`, `Issues: Read/Write`, `Account: Read`).
     - `sourceforge`: `https://sourceforge.net/auth/oauth/` (Bearer token generation guide).
     - `azure_repos`: `https://dev.azure.com/{org}/_usersSettings/tokens` (scopes: `Code (Read & Write)`, `Work Items (Read & Write)`).
     - `sourcehut`: `https://meta.sr.ht/oauth2/personal-token` (API 2.0 Personal Access Token).
   - **Core Assistant Functions:**
     - `scan_unlinked_repo_remotes(conn: sqlite3.Connection, *, repo_paths: list[str] | None = None) -> list[UnlinkedRepoRemoteCandidate]`:
       - Scans all registered repositories in `repo_registry` (or the specified `repo_paths`), parses all configured Git remotes (`origin`, `upstream`, etc.) via `parse_remote_url`, checks `forge_accounts.list_links_for_repo(conn, repo_id)`, and groups every unlinked remote by `(detected_provider, host_domain)`.
       - Also probes self-hosted domains (`https://{host}/api/v1/version` for Forgejo/Gitea, `https://{host}/api/v4/version` for GitLab) when the hostname is custom.
     - `batch_link_candidates_to_account(conn: sqlite3.Connection, account_id: int, candidates: list[UnlinkedRepoRemoteCandidate]) -> int`:
       - Links all checked `UnlinkedRepoRemoteCandidate` rows matching the authenticated account's host in one atomic SQLite transaction and returns the linked count.
     - `discover_local_ssh_public_keys() -> list[tuple[str, str]]`:
       - Scans `~/.ssh/id_ed25519.pub`, `~/.ssh/id_ecdsa.pub`, `~/.ssh/id_rsa.pub` and returns `(key_path, pubkey_content)` without ever reading private key files.
2. **Create `src/wrench/ui/dialogs/assisted_forge_setup_dialog.py` (`class AssistedForgeSetupWizard(QDialog)`):**
   - Accessible from:
     - `RepoSwitcherPopover` footer (`[🪄 Assisted Setup…]`)
     - `RepoLaunchpadTab` (`[🔗 Link Forge Account…]`)
     - `ChangesTab` forge link banner (`[Link account…]`)
     - `File -> Discover Local Repositories…` post-scan completion step
   - **3-Step Guided UI inside `AssistedForgeSetupWizard`:**
     - **Panel 1 — Detected Unlinked Repositories & Forges Grouped by Host:**
       - Shows a grouped checklist tree: e.g., `🌐 GitHub (github.com) — 4 unlinked repositories`, `🦊 GitLab (gitlab.com) — 2 unlinked repositories`, `🏔️ Codeberg (codeberg.org) — 1 unlinked repository`.
       - If an existing saved account in `forge_accounts` already matches `host_domain`, displays a 1-click **`[⚡ Auto-Link All N Repos to @<username>]`** button!
     - **Panel 2 — 1-Click Guided Account Authentication:**
       - For the selected Forge group without an account:
         - Button A (when supported): **`[🔑 Sign in with Browser (OAuth Device Flow)]`**
         - Button B (all forges): **`[↗ Open Pre-Filled Token Page on <Host>]`** (opens `token_creation_url_template` with scopes already pre-checked in the browser) + **`[📋 Paste & Verify Token from Clipboard]`** input row (`QLineEdit(EchoMode.Password)`).
         - Clicking **`[Verify & Connect]`** runs `adapter.verify_credentials()` in background (`run_in_background`), stores the token in `SecretServiceBackend` (D-Bus Keyring), creates the `forge_accounts` record, and **immediately batch-links all checked repositories for that host**!
     - **Panel 3 — Optional SSH Key & Author Identity Check:**
       - If any linked repo uses an SSH remote (`git@<host>:...`) and `discover_local_ssh_public_keys()` finds `~/.ssh/id_ed25519.pub`, offers a 1-clickcheckbox `[ ] Bind ~/.ssh/id_ed25519 to these repositories in AccountRouter`.
- **Completion Gate:** `pytest tests/unit/forge/test_assisted_forge_setup.py tests/ui/test_assisted_forge_setup_dialog.py tests/unit/test_no_shortcuts_guard.py`

### Forbidden Decisions for Lower-Tier Models

- DO NOT store API tokens in `account_routing_rules`; store only the `forge_account_id` pointer and fetch the actual secret from `secretstorage` (`NFR-3`).
- DO NOT read private SSH key files (`~/.ssh/id_ed25519`); `discover_local_ssh_public_keys()` may ONLY read `.pub` public key files.
- DO NOT `import sqlite3`, `import httpx`, `import subprocess`, or `from wrench.storage.db import ...` inside `src/wrench/ui/dialogs/assisted_forge_setup_dialog.py` or `account_rules_dialog.py` (`test_no_shortcuts_guard.py` forbids backend imports in `src/wrench/ui/`); use `conn: Any` and call helpers in `src/wrench/forge/setup_assistant.py`, `src/wrench/credentials/account_router.py`, and `src/wrench/storage/forge_accounts.py`.

### Acceptance Check

- [x] Repositories under `~/work/` automatically authenticate with the Work forge token and Work SSH key, and apply the Work author identity on commit.
- [x] Opening `AssistedForgeSetupWizard` detects all unlinked repositories across GitHub, GitLab, Codeberg/Forgejo/Gitea, Bitbucket, SourceForge, etc., opens pre-scoped token creation URLs in 1 click, verifies and saves the token to the system keyring, and batch-links all matching local repositories in one action.

## VP-9 — Custom Forge Domain Registration UI & SourceForge Adapter (`FR-6.3`, `FR-6.4`)

**Why this position:** Completes the extensible forge plugin architecture (`SRS §3.6`). **Prerequisites:** `VP-8` acceptance check passed. **Mandatory UI Spec Reference:** MUST read and implement `ui-planning.md §6.11` (Custom Forge Domains & Plugins section) and `§8 Step 36`. **Mandatory Optimizations Reminder for Lower-Tier Models (`DO NOT SKIP`):**

- Discover third-party `importlib.metadata.entry_points(group="wrench.forge.adapters")` lazily only when `forge.enabled` and `forge.allow_third_party_entrypoint_plugins` are both `True`.

### Step 0 — Repo-state reconciliation

- Inspect `src/wrench/forge/registry.py` and `src/wrench/forge/adapters/`.

### Step 1 — Register `VP-9` settings & create `src/wrench/forge/adapters/sourceforge.py`

1. In `src/wrench/storage/settings_registry.py`, register:  
   - `forge.sourceforge.enabled` (`BOOL`, default `True`, category `"Forges & CI"`, label `"Enable SourceForge adapter"`, parent `"forge.enabled"`)  
2. Create SQLite table `custom_forge_domains(domain TEXT PRIMARY KEY, adapter_name TEXT NOT NULL, api_base_url TEXT NOT NULL)` in `wrench.db`.  
3. Create `src/wrench/forge/adapters/sourceforge.py` implementing Allura REST API endpoints (`/rest/p/{project}/{mount}/merge-requests/` and `/rest/p/{project}/tickets/`) against `ForgeCapabilities`.  
4. Update `src/wrench/forge/registry.py` to resolve self-hosted domains from `custom_forge_domains` before falling back to hostname heuristics.  
- **Completion Gate:** `pytest tests/unit/forge/test_sourceforge_adapter.py`

### Step 2 — Add Custom Forge Domain & Plugin Inspector UI in Preferences

- Add a `"Custom Forge Domains & Plugins"` section inside `SettingsDialog` (`Forges & CI` category) allowing users to add/remove custom self-hosted domain mappings (e.g. `git.internal.corp -> gitlab`) and toggle individual entry-point plugins on/off.  
- **Completion Gate:** `pytest tests/ui/test_custom_forge_domains_ui.py`

### Forbidden Decisions for Lower-Tier Models

- DO NOT allow unvalidated `http://` plaintext URLs for custom forge domains unless the user explicitly checks `"Allow insecure HTTP for local/LAN instance"`.

### Acceptance Check

- [ ] Self-hosted domains map cleanly to their chosen adapter; `sourceforge.py` loads MRs and tickets when `forge.sourceforge.enabled` is `True` and is completely bypassed when `False`.

## VP-10 — Custom External Diff/Merge Tools, Intra-Line / `--color-moved` Diffing & Single-Key Vim Chord Engine (`OPT-8`, `OPT-9`, `FR-2.11`, `FR-8.3`, `FR-8.4`, `FR-8.14`)

**Why this position:** Upgrades Wrench's diff viewer and 3-way merge tool with word-level diffs, moved-block detection, external tool launching, and the single-key modal Vim/Lazygit chord engine (`OPT-9`). **Prerequisites:** `VP-9` (or Wave 1) acceptance check passed. **Mandatory UI Spec Reference:** MUST read and implement `ui-planning.md §3.2` (Split/Unified Diff Toggle `Ctrl+D`, Interactive Diff Minimap Scrubber, Sticky Function Header, `Alt+W` Whitespace Peek, Intra-line & `--color-moved`), `§3.3`, and `§8 Step 37`. **Mandatory Optimizations Reminder for Lower-Tier Models (`DO NOT SKIP`):**

- **Viewport-Only Highlighting & Hunk Cap:** Skip `difflib.SequenceMatcher` intra-line diffing on hunks \> 500 lines; highlight only visible viewport blocks; and down-sample the Diff Minimap scrubber to at most `200` vertical pixel buckets so painting the minimap takes `< 0.5ms`.

### Step 0 — Repo-state reconciliation

- Inspect `src/wrench/ui/diff_view/diff_widget.py`, `src/wrench/ui/merge_tool/merge_dialog.py`, and diff generation in `src/wrench/core/read_ops.py`.

#### Step 0b: Verified Repo Reality (read BEFORE Step 1)

**Verify first:**
- `src/wrench/ui/diff_view/diff_widget.py` (`class DiffView`) ALREADY exists and is wired into `ChangesTab` and `HistoryTab`. **NEVER overwrite or delete existing `DiffView` methods/signals (`FLASH-1`)**; extend `diff_widget.py` in-place.
- Check `grep -n "diff\." src/wrench/storage/settings_registry.py` and `grep -n "shortcuts\.vim_mode_enabled" src/wrench/storage/settings_registry.py` before adding `SettingSpec` entries so you do not duplicate already-registered keys.

### Step 1 — Register `VP-10` settings & create `src/wrench/core/external_tools.py`

1. In `src/wrench/storage/settings_registry.py`, register:  
   - `diff.syntax_highlighting.enabled` (`BOOL`, default `True`, category `"Diff & Merge"`, label `"Enable syntax highlighting in diff viewer"`)  
   - `diff.intraline_word_diff.enabled` (`BOOL`, default `True`, category `"Diff & Merge"`, label `"Highlight intra-line word/character changes"`)  
   - `diff.color_moved.enabled` (`BOOL`, default `False`, category `"Diff & Merge"`, label `"Highlight moved code blocks with distinct colors (--color-moved)"`)  
   - `diff.external_tool.enabled` (`BOOL`, default `False`, category `"Diff & Merge"`, label `"Enable launching external diff tool"`)  
   - `diff.external_tool.command` (`STR`, default `"meld {local} {remote}"`, category `"Diff & Merge"`, label `"External diff command template"`, parent `"diff.external_tool.enabled"`)  
   - `merge.external_tool.enabled` (`BOOL`, default `False`, category `"Diff & Merge"`, label `"Enable launching external 3-way merge tool"`)  
   - `merge.external_tool.command` (`STR`, default `"meld {local} {base} {remote} -o {merged}"`, category `"Diff & Merge"`, label `"External merge command template"`, parent `"merge.external_tool.enabled"`)  
2. Create `src/wrench/core/external_tools.py` with `launch_external_diff(repo_path: str, file_path: str, staged: bool = False) -> None` and `launch_external_merge(repo_path: str, file_path: str) -> None` that materialize temporary `base`/`local`/`remote` blobs and invoke the configured command via `shlex.split` (`shell=False`).  
3. Create `src/wrench/ui/diff_view/diff_widget.py` computing intra-line character/word spans using Python's `difflib.SequenceMatcher` (skipped immediately when `diff.intraline_word_diff.enabled` is `False`) and moved-block spans when `diff.color_moved.enabled` is `True`.  
- **Completion Gate:** `pytest tests/core/test_external_tools_and_diff.py`

### Step 2 — Build Zero-Copy Virtualized `DiffLineModel`, `PatchByteIndex` & `DiffWidget` UX (`OPT-8`, `FR-8.14`)

1. In `src/wrench/storage/settings_registry.py`, also register:  
   - `diff.virtualized_renderer.enabled` (`BOOL`, default `True`, category `"Diff & Merge"`, label `"Use zero-copy virtualized line renderer for large diffs"`)  
   - `diff.lru_cache_lines` (`INT`, default `512`, min `128`, max `4096`, category `"Diff & Merge"`, label `"LRU cache capacity for highlighted diff lines"`)  
   - `diff.coalesce_switch_ms` (`INT`, default `35`, min `0`, max `250`, category `"Diff & Merge"`, label `"File-selection coalescing delay in milliseconds"`)  
   - `diff.fold_unchanged_context.enabled` (`BOOL`, default `True`, category `"Diff & Merge"`, label `"Collapse unchanged context regions into expandable divider rows"`)  
2. In `src/wrench/ui/diff_view/diff_widget.py`, implement:

```py
class PatchByteIndex:
    """Indexes raw UTF-8 patch bytes into flat C-arrays in < 3ms for 50,000 lines."""

    raw_bytes: bytes
    line_starts: array  # array('I')
    line_lengths: array  # array('H')
    line_flags: array  # array('B'): 0=ctx, 1=add, 2=del, 3=hunk_hdr, 4=folded_divider
    old_linenos: array  # array('I')
    new_linenos: array  # array('I')
```

   - Implement `DiffLineModel(QAbstractListModel)` \+ `QListView` (`setUniformItemSizes(True)`) and `DiffRowDelegate(QStyledItemDelegate)` that decodes and highlights **only** visible rows `[first_visible_row - 20 : last_visible_row + 20]`, storing computed `(intraline_spans, syntax_tokens)` in an `lru_cache(maxsize=512)` (`OPT-8`).  
   - Implement Split/Unified toggle (`Ctrl+D`), `DiffMinimapWidget` (`12px` right gutter downsampled to `<= 200` buckets), `StickyFunctionHeaderWidget` (`24px` top banner), `Alt+W` whitespace peek, and a `35ms` single-shot `QTimer` coalescing rapid file-selection changes (`ui-planning.md §3.2–§3.3`).  
- **Completion Gate:** `pytest tests/ui/test_diff_enhancements.py tests/unit/test_no_shortcuts_guard.py`

### Step 3 — Build Modal Single-Key Vim/Lazygit Chord Engine (`src/wrench/ui/widgets/chord_dispatcher.py` — `OPT-9`, `FR-2.11`)

1. **Settings Registry Key (`src/wrench/storage/settings_registry.py`):**
   - Ensure `shortcuts.vim_mode_enabled` (`BOOL`, default `True`, category `"Custom Actions & Shortcuts"`, label `"Enable single-key Vim/Lazygit chord navigation (j/k/s/u/d/c/a)"`) is registered.
2. **Create `src/wrench/ui/widgets/chord_dispatcher.py` (`class ChordDispatcher(QObject)`):**
   - Installed as an application/window event filter on `MainWindow`.
   - **Zero-Overhead Input Focus Guard (`OPT-9`):**
     - On `QEvent.Type.KeyPress`:
       1. If `not self._settings_registry.is_enabled("shortcuts.vim_mode_enabled")`: return `False` immediately (`< 0.01 ms`).
       2. If `event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.MetaModifier)`: return `False`.
       3. Inspect `fw = QApplication.focusWidget()`. If `isinstance(fw, (QLineEdit, QTextEdit, QPlainTextEdit))` or (`isinstance(fw, QComboBox)` and `fw.isEditable()`): return `False` immediately so typing in commit boxes, search bars, or terminal input is never intercepted!
   - **Single-Key Chord Table (`< 1 ms` dispatch):**
     - `j` / `k`: Move selection down / up in the active tab's primary list (`ChangesTab.files_list` or `HistoryTab.graph_widget`).
     - `[` / `]`: Jump to previous / next diff hunk in the active `DiffView`.
     - `s`: Stage currently selected file or focused diff hunk in `ChangesTab`.
     - `u`: Unstage currently selected file or focused diff hunk in `ChangesTab`.
     - `Space`: Toggle staged/checked state of selected file in `ChangesTab`.
     - `d`: Trigger discard changes flow for selected file/hunk (guarded by pre-op snapshot + confirmation).
     - `c`: Focus `ChangesTab.commit_msg_input`.
     - `a`: Toggle `ChangesTab.amend_cb`.
     - `/`: Focus the active tab's search/filter input (`HistoryTab.search_input`, `IssueListTab`, `PRListTab`).
- **Completion Gate:** `pytest tests/ui/test_diff_enhancements.py tests/unit/test_no_shortcuts_guard.py`

### Forbidden Decisions for Lower-Tier Models

- DO NOT run `difflib.SequenceMatcher` on hunks exceeding 500 lines (`diff.max_intraline_hunk_lines = 500`) to prevent UI frame drops on minified files.
- DO NOT intercept single-key chords (`j`, `k`, `s`, `u`, `c`, `a`, `/`) when a `QLineEdit`, `QTextEdit`, or `QPlainTextEdit` has keyboard focus!

### Acceptance Check

- [ ] Intra-line word diffs and `--color-moved` blocks render accurately and toggle off with zero overhead; external diff/merge tools launch with the right temporary files; pressing `j`/`k`/`s`/`u`/`c`/`a`/`/` in `ChangesTab` and `HistoryTab` navigates and stages in `< 1 ms` while typing inside `commit_msg_input` or `search_input` works normally; disabling `shortcuts.vim_mode_enabled` disables all single-key chords immediately.

## VP-11 — Advanced History Search (Pickaxe `-S`/`-G`) & Visual Reflog Inspector (`FR-9.1`–`9.3`)

**Why this position:** Provides deep commit search and a visual time-travel safety net (`git reflog`) before advanced rebasing/bisecting phases. **Prerequisites:** `VP-10` acceptance check passed. **Mandatory UI Spec Reference:** MUST read and implement `ui-planning.md §4.1` (Expandable Search/Pickaxe Bar), `§6.7` (`ReflogDialog`), and `§8 Step 38`. **Mandatory Optimizations Reminder for Lower-Tier Models (`DO NOT SKIP`):**

- Debounce the `HistoryTab` search input by `200ms` and attach a monotonic `request_id` (`OPT-6`) so typing fast cancels/ignores outdated `git log -S` subprocesses.

### Step 0 — Repo-state reconciliation

- Inspect `src/wrench/core/read_ops.py` and `src/wrench/ui/tabs/history_tab.py`.


#### Step 0b: Verified Repo Reality (read BEFORE Step 1)

**Verify first:** `src/wrench/core/reflog_ops.py` ALREADY implements `list_reflog`, `reset_to_reflog_entry`, `create_branch_from_reflog` (`core/reflog.py` also exists; leave intact).
**Build here:** (1) `ui/dialogs/reflog_dialog.py` (`ReflogDrawer`) + pickaxe `-S` (literal) / `-G` (regex) fields on `LogFilter` (both copies), AND (2) **`OPT-10` Op-Log Time Machine (`op_log_entries` SQLite table + `Ctrl+Alt+Z` deterministic undo that stays plain Git) & `< 15 ms` `git merge-tree --write-tree` Live Conflict Prediction** (core v2.0 differentiator!).

### Step 1 — Register `VP-11` settings & create `src/wrench/core/reflog_ops.py`

1. In `src/wrench/storage/settings_registry.py`, register:  
   - `search.pickaxe.enabled` (`BOOL`, default `True`, category `"Blame & Search"`, label `"Enable code-change pickaxe search (-S / -G) in History"`)  
   - `reflog.inspector_ui.enabled` (`BOOL`, default `True`, category `"Safety & Backups"`, label `"Enable Visual Reflog Time-Travel Inspector"`)  
   - `reflog.max_entries` (`INT`, default `250`, min `50`, max `2000`, category `"Safety & Backups"`, label `"Maximum reflog entries to load"`, parent `"reflog.inspector_ui.enabled"`)  
2. Create `src/wrench/core/reflog_ops.py`:

```py
@dataclass(frozen=True)
class ReflogRecord:
    index: int  # e.g., 0 for HEAD@{0}
    ref_selector: str  # "HEAD@{0}"
    old_oid: str
    new_oid: str
    committer: str
    timestamp: int
    action: str  # e.g., "commit", "rebase (finish)", "reset"
    message: str
    is_unreachable_from_head: bool
```

   - `list_reflog(repo_path: str, ref_name: str = "HEAD", limit: int = 250) -> list[ReflogRecord]` using `pygit2.Repository(repo_path).references[ref_name].log()`.  
   - `search_commits_advanced(repo_path: str, query: str, author: str | None = None, path_filter: str | None = None, pickaxe_literal: str | None = None, pickaxe_regex: str | None = None, limit: int = 500) -> list[str]`.  
- **Completion Gate:** `pytest tests/core/test_reflog_and_search.py`

### Step 2 — Build `src/wrench/ui/dialogs/reflog_dialog.py` & Advanced Filter Bar in `HistoryTab`

- Create `ReflogDrawer(QDialog)` displaying chronological `HEAD@{n}` operations with badges highlighting orphaned/unreachable commits, and 1-click buttons to `Create Branch Here`, `Cherry-Pick Commit`, or `Reset Branch to HEAD@{n}`.  
- Add expandable Author, Path, and Pickaxe (`-S`/`-G`) filter fields to `HistoryTab`'s search bar.  
- Hide the Reflog toolbar button when `reflog.inspector_ui.enabled` is `False`.  
- **Completion Gate:** `pytest tests/ui/test_reflog_and_search_ui.py`

### Step 3 — Implement Op-Log Time Machine (`src/wrench/core/op_log.py`, `op_log_entries` SQLite Table & `Ctrl+Alt+Z` / `Ctrl+Alt+Y`) and `< 15 ms` `git merge-tree --write-tree` Conflict Prediction (`OPT-10`, `FR-3.11`, `FR-8.15`)

1. **Settings Registry Keys (`src/wrench/storage/settings_registry.py`):**
   - Ensure `safety.op_log_undo_enabled` (`BOOL`, default `True`, category `"Safety & Backups"`, label `"Enable deterministic Git Operation Undo/Redo Time Machine (Ctrl+Alt+Z)"`) and `rebase.conflict_prediction_enabled` (`BOOL`, default `True`, category `"Branches & Stacks"`, label `"Enable live <15ms pre-merge/pre-rebase conflict prediction (git merge-tree)"`) are registered.
2. **Data Models (`src/wrench/core/models.py` — Append-Only per `FLASH-1`, re-exported in `engine.py`):**
   ```python
   @dataclass(slots=True, frozen=True)
   class OpLogEntry:
       op_id: int
       repo_path: str
       op_type: str              # "commit" | "amend" | "reset" | "rebase" | "merge" | "cherry-pick" | "revert" | "checkout" | "branch_delete"
       description: str
       timestamp: str
       before_head_oid: str | None
       after_head_oid: str | None
       branch_ref: str | None    # e.g. "refs/heads/main"
       ref_deltas_json: str = "{}"
       snapshot_oid: str | None = None
       is_undone: bool = False

   @dataclass(slots=True, frozen=True)
   class ConflictPredictionResult:
       base_ref: str
       target_ref: str
       clean_merge: bool
       tree_oid: str | None
       conflicting_files: tuple[str, ...] = ()
   ```
3. **SQLite Schema & Migration (`src/wrench/storage/schema.sql` & `src/wrench/storage/db.py`):**
   - Add table `op_log_entries`:
     ```sql
     CREATE TABLE IF NOT EXISTS op_log_entries (
         op_id INTEGER PRIMARY KEY AUTOINCREMENT,
         repo_path TEXT NOT NULL,
         op_type TEXT NOT NULL,
         description TEXT NOT NULL,
         timestamp TEXT NOT NULL,
         before_head_oid TEXT,
         after_head_oid TEXT,
         branch_ref TEXT,
         ref_deltas_json TEXT NOT NULL DEFAULT '{}',
         snapshot_oid TEXT,
         is_undone INTEGER NOT NULL DEFAULT 0
     );
     CREATE INDEX IF NOT EXISTS idx_op_log_repo_time ON op_log_entries(repo_path, op_id DESC);
     ```
4. **Create `src/wrench/core/op_log.py` & Expose on `GitEngine` (`src/wrench/core/engine.py`):**
   - `record_op_log_entry(conn: sqlite3.Connection, *, repo_path: str, op_type: str, description: str, before_head_oid: str | None, after_head_oid: str | None, branch_ref: str | None = None, ref_deltas: dict[str, tuple[str | None, str | None]] | None = None, snapshot_oid: str | None = None) -> int`:
     - Inserts a new row into `op_log_entries` (and clears any previously `is_undone = 1` redo tail for `repo_path` when a fresh mutation occurs, capped at 200 entries per repo).
   - `list_op_log_entries(conn: sqlite3.Connection, repo_path: str, limit: int = 50) -> list[OpLogEntry]`
   - `undo_last_git_operation(repo: RepoHandle, conn: sqlite3.Connection) -> OpLogEntry | None`:
     - Finds the latest row for `str(repo.path)` with `is_undone = 0`.
     - Restores `branch_ref` / `HEAD` to `before_head_oid` using plain Git commands (`write_ops.run_git(repo.path, ["reset", "--soft" if op_type in ("commit", "amend") else "--keep", before_head_oid])`, or `["update-ref", "-d", branch_ref]` if `before_head_oid is None`), applies any `ref_deltas_json` reversals via `git update-ref`, marks `is_undone = 1`, and returns the undone `OpLogEntry`.
   - `redo_last_git_operation(repo: RepoHandle, conn: sqlite3.Connection) -> OpLogEntry | None`:
     - Finds the earliest row for `str(repo.path)` with `is_undone = 1`, restores `after_head_oid` and forward `ref_deltas_json`, marks `is_undone = 0`, and returns the redone `OpLogEntry`.
   - `predict_merge_conflicts(repo: RepoHandle, base_ref: str, target_ref: str) -> ConflictPredictionResult`:
     - Resolves `(base_oid, target_oid)` via `pygit2` and checks a 128-entry in-memory LRU cache `_CONFLICT_PREDICTION_CACHE`.
     - On cache miss, runs `write_ops.run_git(repo.path, ["merge-tree", "--write-tree", "--name-only", base_ref, target_ref], check=False)` (`< 15 ms`, zero index or worktree mutation!).
     - If `returncode == 0`, returns `ConflictPredictionResult(base_ref, target_ref, clean_merge=True, tree_oid=first_line, conflicting_files=())`; otherwise parses the conflicting file paths after the tree OID line and returns `clean_merge=False`.
5. **UI Wiring (`src/wrench/ui/main_window.py` & `src/wrench/ui/dialogs/reflog_dialog.py`):**
   - Bind `Ctrl+Alt+Z` (`Edit -> Undo Last Git Operation`) and `Ctrl+Alt+Y` (`Edit -> Redo Last Git Operation`) in `MainWindow` to execute `engine.undo_last_git_operation` / `engine.redo_last_git_operation` and display `UndoToastWidget`.
   - Add an `"Operation Log (Time Machine)"` tab inside `ReflogDrawer` (`src/wrench/ui/dialogs/reflog_dialog.py`) allowing 1-click Undo/Redo of any recorded operation.
- **Completion Gate:** `pytest tests/core/test_reflog_and_search.py tests/ui/test_reflog_and_search_ui.py tests/unit/test_no_shortcuts_guard.py`

### Forbidden Decisions for Lower-Tier Models

- DO NOT shell out to `git reflog` for reading `HEAD` reflog entries; use `pygit2`'s native `Reference.log()` iterator so parsing is immune to custom user `log.date` or `format.pretty` gitconfigs.
- DO NOT mutate the working tree or `.git/index` when predicting conflicts; ALWAYS use `git merge-tree --write-tree` (`check=False`) so conflict prediction is 100% read-only and thread-safe.

### Acceptance Check

- [ ] Searching history by message, author, file path, and `-S` pickaxe filters `CommitGraphWidget`; opening `ReflogDrawer` recovers a hard-reset commit in one click; pressing `Ctrl+Alt+Z` and `Ctrl+Alt+Y` deterministically undoes and redoes Git operations via `op_log_entries`; `predict_merge_conflicts` accurately detects clean vs conflicting branch pairs in `< 15 ms` without touching `.git/index`.

## VP-12 — Git LFS Lock Manager & `.gitattributes` Tracked Pattern Editor (`FR-4.5`)

**Why this position:** Completes Git LFS workflows ([Sublime Merge Forum \#54016](https://forum.sublimetext.com/t/lfs-support/54016)). **Prerequisites:** `VP-11` acceptance check passed. **Mandatory UI Spec Reference:** MUST read and implement `ui-planning.md §6.3` (`LFSLocksDialog`) and `§8 Step 39`. **Mandatory Optimizations Reminder for Lower-Tier Models (`DO NOT SKIP`):**

- Before spawning `git lfs locks`, check if `.gitattributes` contains `filter=lfs` (cached per `.gitattributes` mtime). If the repo does not use LFS, skip all `git lfs` subprocesses automatically.

### Step 0 — Repo-state reconciliation

- Inspect any existing v1 Phase 5 LFS code in `src/wrench/core/` and `src/wrench/ui/`.


#### Step 0b: Verified Repo Reality (read BEFORE Step 1)

**Verify first:** `src/wrench/core/lfs_ops.py` ALREADY implements `lfs_locks`, `lfs_lock`, `lfs_unlock`, `lfs_track`, `lfs_untrack`, `lfs_pull`, `lfs_push`, `lfs_status`, `is_lfs_installed`, `lfs_available`, `lfs_files`, and `LFSLock` exists in `core/models.py`.
**DO NOT create** duplicate lock functions. Build only missing `lfs prune`, tracked patterns helper, `lfs.auto_fetch_locks`, and `ui/dialogs/lfs_locks_dialog.py`.

### Step 1 — Register `VP-12` settings & create `src/wrench/core/lfs_ops.py`

1. In `src/wrench/storage/settings_registry.py`, register:  
   - `lfs.enabled` (`BOOL`, default `True`, category `"Remotes & LFS"`, label `"Enable Git LFS integration and lock management"`)  
   - `lfs.auto_fetch_locks` (`BOOL`, default `False`, category `"Remotes & LFS"`, label `"Automatically refresh LFS locks on Fetch"`, parent `"lfs.enabled"`)  
2. Create `src/wrench/core/lfs_ops.py` (every function checks `if not settings.get_bool("lfs.enabled", repo_path): return []`):

```py
@dataclass(frozen=True)
class LFSLock:
    lock_id: str
    path: str
    owner_name: str
    locked_at: str
```

   - `list_lfs_locks(repo_path: str) -> list[LFSLock]` (`git -C <repo_path> lfs locks --json`).  
   - `lock_lfs_file(repo_path: str, file_path: str) -> None` (`git -C <repo_path> lfs lock <file_path>`).  
   - `unlock_lfs_file(repo_path: str, file_path: str, force: bool = False) -> None` (`git -C <repo_path> lfs unlock ...`).  
   - `list_lfs_tracked_patterns(repo_path: str) -> list[str]`, `track_lfs_pattern(repo_path: str, pattern: str) -> None`, and `untrack_lfs_pattern(repo_path: str, pattern: str) -> None`.  
   - `prune_lfs_objects(repo_path: str) -> str` (`git -C <repo_path> lfs prune`).  
- **Completion Gate:** `pytest tests/core/test_lfs_locks.py`

### Step 2 — Build `src/wrench/ui/dialogs/lfs_locks_dialog.py`

- Create `LFSLocksDialog(QDialog)` with two tabs: `Active Locks` (table with `Lock File`, `Unlock`, `Force Unlock` buttons) and `Tracked Patterns (.gitattributes)` (pattern list with `Add Pattern *.psd`, `Remove Pattern`, and `Prune Local LFS Cache`).  
- Add lock icon badges on locked files in `ChangesTab` (hidden when `lfs.enabled` is `False`).  
- **Completion Gate:** `pytest tests/ui/test_lfs_locks_dialog.py`

### Forbidden Decisions for Lower-Tier Models

- DO NOT crash if `git-lfs` binary is not installed on the host Linux system; catch `FileNotFoundError` / exit code `1` gracefully and show an inline `"git-lfs is not installed"` banner inside `LFSLocksDialog`.

### Acceptance Check

- [ ] Tracking a pattern updates `.gitattributes`, locking/unlocking files updates `LFSLocksDialog`, and setting `lfs.enabled = False` skips all `git lfs` subprocess calls.

## VP-13 — System Tray Status Indicator & XDG Global Shortcuts (`FR-12.1`)

**Why this position:** Delivers optional desktop-level integration that users can toggle off completely if they prefer standard window-closing behavior. **Prerequisites:** `VP-12` acceptance check passed. **Mandatory UI Spec Reference:** MUST read and implement `ui-planning.md §1.1`, `§1.3`, and `§8 Step 40`. **Mandatory Optimizations Reminder for Lower-Tier Models (`DO NOT SKIP`):**

- Do not instantiate `QSystemTrayIcon` at all when `desktop.system_tray.enabled` is `False` (default), saving D-Bus StatusNotifierItem registration overhead at startup.

### Step 0 — Repo-state reconciliation

- Inspect `src/wrench/ui/main_window.py` and `src/wrench/app.py`.


#### Step 0b: Verified Repo Reality (read BEFORE Step 1)

**Verify first:** `desktop.system_tray.enabled` is ALREADY registered in `settings_registry.py` (do not duplicate).

### Step 1 — Register `VP-13` settings & create `src/wrench/ui/tray_manager.py`

1. In `src/wrench/storage/settings_registry.py`, register:  
   - `desktop.system_tray.enabled` (`BOOL`, default `False`, scope `SettingScope.GLOBAL_ONLY`, category `"General & UI"`, label `"Show Wrench icon in Linux system tray"`)  
   - `desktop.minimize_to_tray_on_close` (`BOOL`, default `False`, scope `SettingScope.GLOBAL_ONLY`, category `"General & UI"`, label `"Keep Wrench running in system tray when main window is closed"`, parent `"desktop.system_tray.enabled"`)  
   - `desktop.notifications.enabled` (`BOOL`, default `True`, scope `SettingScope.GLOBAL_ONLY`, category `"General & UI"`, label `"Show desktop notifications for background fetch and CI failures"`)  
   - `desktop.quick_toggle_shortcut` (`STR`, default `"Ctrl+Alt+G"`, scope `SettingScope.GLOBAL_ONLY`, category `"General & UI"`, label `"Global shortcut to focus/hide Wrench window"`)  
2. Create `src/wrench/ui/tray_manager.py` wrapping `QSystemTrayIcon`:  
   - When `desktop.system_tray.enabled` is `False` (default for clean minimalism, or when toggled off by user), `QSystemTrayIcon.hide()` is called and `closeEvent` on `MainWindow` exits the application normally.  
   - When `True`, displays tray menu (`Show/Hide Wrench`, `Recent Repositories`, `Fetch All`, `Quit`).  
- **Completion Gate:** `pytest tests/ui/test_system_tray.py`

### Forbidden Decisions for Lower-Tier Models

- DO NOT block `MainWindow.close()` when `desktop.system_tray.enabled` is `False` or when `QSystemTrayIcon.isSystemTrayAvailable()` returns `False` (e.g. on trayless tiling window managers).

### Acceptance Check

- [ ] Toggling `desktop.system_tray.enabled` shows/hides the tray icon immediately, and `desktop.minimize_to_tray_on_close` intercepts window close only when both settings are `True`.

## VP-14 — Scheduled Safety Stash & Background Snapshot Manager (`FR-8.5`)

**Why this position:** Extends `core/snapshots.py` with periodic background safety backups and a visual Snapshot Restore Browser. **Prerequisites:** `VP-13` acceptance check passed. **Mandatory UI Spec Reference:** MUST read and implement `ui-planning.md §6.4` (`SnapshotsPanel`) and `§8 Step 41`. **Mandatory Optimizations Reminder for Lower-Tier Models (`DO NOT SKIP`):**

- In `SnapshotScheduler`, before running `git stash create` on a timer tick, check if the repository's `.git/index` mtime or working-tree dirty state has changed since the last snapshot OID; if unchanged, skip subprocess execution completely.

### Step 0 — Repo-state reconciliation

- Inspect `src/wrench/core/snapshots.py` and `src/wrench/storage/`.


#### Step 0b: Verified Repo Reality (read BEFORE Step 1)

**Verify first:** `MainWindow._snapshot_timer` (`restart_snapshot_timer`), `safety.scheduled_backups.enabled`, and `ui/snapshots_panel/snapshots_panel.py` (`SnapshotsPanel`) ALREADY exist.
**DO NOT create** a second timer or `snapshots_dialog.py`. Refactor `_snapshot_timer` to read its interval from settings and extend `SnapshotsPanel`.

### Step 1 — Register `VP-14` settings & extend `src/wrench/core/snapshots.py`

1. In `src/wrench/storage/settings_registry.py`, register:  
   - `safety.scheduled_backups.enabled` (`BOOL`, default `True`, category `"Safety & Backups"`, label `"Enable periodic background safety snapshots of dirty working trees"`)  
   - `safety.scheduled_interval_minutes` (`INT`, default `15`, min `5`, max `240`, category `"Safety & Backups"`, label `"Interval between automatic safety snapshots (minutes)"`, parent `"safety.scheduled_backups.enabled"`)  
   - `safety.max_snapshots_per_repo` (`INT`, default `30`, min `5`, max `200`, category `"Safety & Backups"`, label `"Maximum safety snapshots retained per repository"`)  
   - `safety.include_untracked_tar` (`BOOL`, default `True`, category `"Safety & Backups"`, label `"Include untracked working-tree files in safety snapshots"`)  
2. In `src/wrench/core/snapshots.py`:  
   - Add `SnapshotScheduler(QObject)` using a `QTimer` driven by `safety.scheduled_interval_minutes`. When `safety.scheduled_backups.enabled` is toggled `False`, call `timer.stop()` immediately so zero background timers fire.  
   - Deduplicate snapshots: if `git stash create` returns the exact same `oid` as the most recent snapshot for `repo_path`, do not insert a duplicate row.  
   - Prune oldest rows beyond `safety.max_snapshots_per_repo`.  
- **Completion Gate:** `pytest tests/core/test_scheduled_backups.py`

### Step 2 — Build `src/wrench/ui/snapshots_panel/__init__.py`

- Create `SnapshotsDialog(QDialog)` (`Repository -> Safety Snapshots & Backups...`) listing all pre-operation and scheduled snapshots for the repo with diff preview, `Restore to Working Tree`, `Create Branch from Snapshot`, and `Delete All Snapshots`.  
- **Completion Gate:** `pytest tests/ui/test_snapshots_dialog.py`

### Forbidden Decisions for Lower-Tier Models

- DO NOT mutate `refs/stash` when creating safety snapshots; always use `git stash create` and store the returned commit OID in `wrench.db` (`safety_snapshots` table) so the user's manual `git stash list` remains completely untouched.

### Acceptance Check

- [ ] Dirty working trees are snapshotted at the configured interval, restored cleanly via `SnapshotsDialog`, and the timer stops immediately when `safety.scheduled_backups.enabled` is set to `False`.

## VP-15 — Post-v1 Linux Distro Packaging & XDG Secret Portal Fallback (`VP-15a–d`, `FR-12.4`)

**Why this position:** Completes the four v1 Phase 8 packaging carry-overs (`VP-15a–d`) and adds XDG Desktop Portal secret storage fallback for strict Flatpak sandboxes. **Prerequisites:** `VP-14` acceptance check passed. **Mandatory UI Spec Reference:** MUST read and implement `ui-planning.md §6.11` (Credential Storage Backend selector) and `§8 Step 42`. **Mandatory Optimizations Reminder for Lower-Tier Models (`DO NOT SKIP`):**

- Cache unlocked session credentials in memory for the current process lifetime when `credentials.backend_mode` is active so repeated `git fetch` calls do not trigger redundant D-Bus round-trips.

### Step 0 — Repo-state reconciliation

- Inspect `packaging/` and `src/wrench/credentials/`.


#### Step 0b: Verified Repo Reality (read BEFORE Step 1)

**Verify first:** `packaging/appimage/build-appimage.sh`, `packaging/build-all.sh`, and `packaging/flatpak/` exist; App ID is `io.github.uzair.Wrench`. Bundle a standalone Python 3.15 runtime in Flatpak/AppImage and add a reproducible `benchmarks/bench_git_repo.py` script against `git/git`.

### Step 1 — Register `VP-15` settings & implement `src/wrench/credentials/portal_secret.py` (`VP-15a`)

1. In `src/wrench/storage/settings_registry.py`, register:  
   - `credentials.backend_mode` (`CHOICE`, default `"auto"`, choices `("auto", "secret_service", "xdg_portal", "memory_only_ephemeral")`, scope `SettingScope.GLOBAL_ONLY`, category `"General & UI"`, label `"Credential storage backend (memory_only never writes secrets to keyring)"`)  
   - `desktop.use_xdg_file_portal` (`BOOL`, default `True`, scope `SettingScope.GLOBAL_ONLY`, category `"General & UI"`, label `"Use native desktop portal file chooser dialogs"`)  
2. Create `src/wrench/credentials/portal_secret.py` implementing the `org.freedesktop.portal.Secret` D-Bus call when running inside Flatpak (`/.flatpak-info` exists) or when `credentials.backend_mode == "xdg_portal"`, plus an in-memory session dict when `credentials.backend_mode == "memory_only_ephemeral"` (for users who do not want Wrench touching their system keyring at all).  
- **Completion Gate:** `pytest tests/unit/packaging/test_portal_secret.py`

### Step 2 — Add native Linux packaging manifests (`VP-15b–d`)

- Create `packaging/aur/PKGBUILD` (`VP-15b`), `packaging/debian/control` \+  `packaging/debian/rules` (`VP-15c`), and `packaging/rpm/wrench.spec` (`VP-15d`), plus CI syntax validation in `tests/unit/packaging/test_distro_manifests.py`.  
- **Completion Gate:** `pytest tests/unit/packaging/test_distro_manifests.py`

### Forbidden Decisions for Lower-Tier Models

- DO NOT fall back to storing plaintext tokens in `wrench.db` or JSON files if both Secret Service and XDG Portal are unavailable; fall back only to `memory_only_ephemeral` for the current process lifetime (`NFR-3`).

### Acceptance Check

- [ ] `credentials.backend_mode` switches cleanly between D-Bus Secret Service, XDG Portal, and ephemeral memory-only mode; packaging manifests pass lint/validation tests.

## VP-16 — Monorepo Engine: Partial Clone, Sparse-Checkout, Adaptive Watcher & 100k+ Commit Graph (`FR-1.16`, `FR-1.18`, `FR-7.4`, `FR-11.3`)

**Why this position:** Solves monorepo scale across clone, filesystem watching, and commit graph virtualization ([GitHub Desktop \#17901](https://github.com/desktop/desktop/issues/17901), [GitButler \#5407](https://github.com/gitbutlerapp/gitbutler/issues/5407)). **Prerequisites:** `VP-15` acceptance check passed. **Mandatory UI Spec Reference:** MUST read and implement `ui-planning.md §4.3` (100k+ Commit Graph Virtualization & `QPixmapCache`), `§6.2` (Clone Filter), `§6.20` (`SparseCheckoutDialog`), and `§8 Step 43`. **Mandatory Optimizations Reminder for Lower-Tier Models (`DO NOT SKIP`):**

- **Strict Viewport Clipping & `QPixmapCache`:** In `CommitGraphWidget.paintEvent`, paint ONLY `commits[first_visible_row:last_visible_row]` and cache rendered pill badges/avatars in `QPixmapCache`.  
- **Lazy Directory Tree Expansion:** In `SparseCheckoutDialog`, populate child folders on `itemExpanded` via `pygit2` tree lookup rather than walking all 200,000 monorepo paths upfront.

### Step 0 — Repo-state reconciliation

- Inspect `CloneDialog`, `CommitGraphWidget`, `src/wrench/watcher/inotify_watcher.py`, and `src/wrench/core/write_ops.py`.

### Step 1 — Register `VP-16` settings & create `src/wrench/core/sparse_checkout.py`

1. In `src/wrench/storage/settings_registry.py`, register:  
   - `monorepo.sparse_checkout_ui.enabled` (`BOOL`, default `True`, category `"Worktrees & Submodules"`, label `"Enable Sparse-Checkout directory manager UI"`)  
   - `clone.default_filter_mode` (`CHOICE`, default `"none"`, choices `("none", "blob:none", "tree:0")`, category `"Remotes & LFS"`, label `"Default partial-clone object filter in Clone dialog"`)  
   - `watcher.monorepo_adaptive_fallback.enabled` (`BOOL`, default `True`, category `"Watcher & Performance"`, label `"Automatically fall back to .git-only watching when inotify limit is reached"`, parent `"watcher.inotify.enabled"`)  
   - `performance.graph_page_size` (`INT`, default `500`, min `100`, max `5000`, category `"Watcher & Performance"`, label `"Number of commits fetched per scroll page in Commit Graph"`)  
   - `maintenance.auto_commit_graph.enabled` (`BOOL`, default `True`, category `"Watcher & Performance"`, label `"Maintain .git/objects/info/commit-graph in background for fast graph loading"`)  
2. Create `src/wrench/core/sparse_checkout.py`:  
   - `is_sparse_checkout_enabled(repo_path: str) -> bool`  
   - `init_sparse_checkout(repo_path: str, cone: bool = True) -> None` (`["git", "-C", repo_path, "sparse-checkout", "init", "--cone"]`)  
   - `list_sparse_directories(repo_path: str) -> list[str]` (`["git", "-C", repo_path, "sparse-checkout", "list"]`)  
   - `set_sparse_directories(repo_path: str, dirs: list[str]) -> None` (`["git", "-C", repo_path, "sparse-checkout", "set", *dirs]`)  
   - `disable_sparse_checkout(repo_path: str) -> None` (`["git", "-C", repo_path, "sparse-checkout", "disable"]`)  
   - `list_head_top_directories(repo_path: str, max_depth: int = 2) -> list[str]` (walks `HEAD` tree via `pygit2` without requiring working-tree checkout).  
3. Update `clone_repository()` in `src/wrench/core/write_ops.py` to accept `filter_spec: str | None = None` (`--filter=blob:none`) and `sparse: bool = False` (`--sparse`).  
- **Completion Gate:** `pytest tests/core/test_sparse_checkout.py`

### Step 2 — Adaptive Watcher Fallback, 100k+ Graph Pagination & `SparseCheckoutDialog`

1. In `src/wrench/watcher/inotify_watcher.py`: catch `OSError` (`errno.ENOSPC` / `errno.EMFILE`). When `watcher.monorepo_adaptive_fallback.enabled` is `True`, switch to watching only `<gitdir>/HEAD`, `<gitdir>/index`, and `<gitdir>/refs/` instead of recursive working-tree watching, and emit a non-modal info signal.  
2. In `CommitGraphWidget` / `HistoryTab`: fetch commits in chunks of `settings.get_int("performance.graph_page_size", repo_path)` as the user scrolls within 20% of the bottom scrollbar, and trigger `git -C <repo_path> commit-graph write --reachable` in a low-priority worker on repo open if `maintenance.auto_commit_graph.enabled` is `True`.  
3. Create `src/wrench/ui/dialogs/sparse_checkout_dialog.py` (`Repository -> Sparse-Checkout Directories...`, hidden if `monorepo.sparse_checkout_ui.enabled` is `False`).  
- **Completion Gate:** `pytest tests/ui/test_large_graph_virtualization.py`

### Forbidden Decisions for Lower-Tier Models

- DO NOT load all 100,000+ `pygit2.Commit` objects into a Python `list` at once on repository open; always slice the `pygit2.Walker` iterator by `performance.graph_page_size`.

### Acceptance Check

- [x] Partial clone (`--filter=blob:none`) and `SparseCheckoutDialog` materialize only selected directories; 100k+ commit graphs load in \<1.5s and paginate smoothly; disabling `maintenance.auto_commit_graph.enabled` skips background `commit-graph write`.

## VP-17 — Git Hook Runner, Login-Shell `PATH` Hydration & `--no-verify` Controls (`FR-2.7`, `FR-2.8`)

**Why this position:** Eliminates Linux/Flatpak pre-commit hook failures (`nvm`, `pyenv`, `mise`, Husky, `.githooks`) while giving users full `--no-verify` control ([GitHub Desktop \#11802](https://github.com/desktop/desktop/issues/11802), [\#17385](https://github.com/desktop/desktop/issues/17385), [\#19247](https://github.com/desktop/desktop/issues/19247), [\#20756](https://github.com/desktop/desktop/issues/20756), [\#21317](https://github.com/desktop/desktop/issues/21317)). **Prerequisites:** `VP-16` acceptance check passed. **Mandatory UI Spec Reference:** MUST read and implement `ui-planning.md §3.1` (`HookOutputDrawer` & Bypass Checkbox), `§5.5 OPT-5`, and `§8 Step 44`. **Mandatory Optimizations Reminder for Lower-Tier Models (`DO NOT SKIP`):**

- Cache the login-shell hydrated `PATH` once at application startup (`hook_env.py`), and enforce `setMaximumBlockCount(5000)` \+ `50ms` batched UI flushes (`OPT-5`) on `HookOutputDrawer`.

### Step 0 — Repo-state reconciliation

- Inspect `src/wrench/core/write_ops.py` and `src/wrench/ui/tabs/changes_tab.py`.


#### Step 0b: Verified Repo Reality (read BEFORE Step 1)

**Verify first:** `src/wrench/core/recovery/actions.py` already has `StageHookModificationsAndRetryAction` and `RunPreCommitFixAction` (`find_project_binary`). Unify PATH hydration across both hook runs and `RunPreCommitFixAction`.

### Step 1 — Register `VP-17` settings & create `src/wrench/core/hook_env.py`

1. In `src/wrench/storage/settings_registry.py`, register:  
   - `hooks.enabled` (`BOOL`, default `True`, category `"Hooks & Signing"`, label `"Run Git hooks during Commit, Merge, and Push (uncheck to always pass --no-verify)"`)  
   - `hooks.show_bypass_checkbox_in_ui` (`BOOL`, default `True`, category `"Hooks & Signing"`, label `"Show 'Bypass Hooks (--no-verify)' checkbox in Commit/Push UI"`, parent `"hooks.enabled"`)  
   - `hooks.hydrate_login_shell_path` (`BOOL`, default `True`, category `"Hooks & Signing"`, label `"Load user login-shell PATH (nvm, pyenv, mise, cargo) for hook execution"`, parent `"hooks.enabled"`)  
   - `hooks.custom_extra_path` (`STR`, default `""`, category `"Hooks & Signing"`, label `"Additional colon-separated PATH directories for Git hooks"`, parent `"hooks.enabled"`)  
   - `hooks.stream_output_drawer.enabled` (`BOOL`, default `True`, category `"Hooks & Signing"`, label `"Show live hook output drawer during Commit and Push"`, parent `"hooks.enabled"`)  
   - `hooks.timeout_seconds` (`INT`, default `300`, min `10`, max `3600`, category `"Hooks & Signing"`, label `"Hook execution timeout in seconds"`, parent `"hooks.enabled"`)  
2. Create `src/wrench/core/hook_env.py`:  
   - `get_hydrated_hook_env(repo_path: str, settings: SettingsRegistry) -> dict[str, str]`:  
     - Starts from `os.environ.copy()`.  
     - If `settings.get_bool("hooks.hydrate_login_shell_path", repo_path)` is `True`, runs `[os.environ.get("SHELL", "/bin/bash"), "-lic", "printf '%s' \"$PATH\""]` once with a 3-second timeout, caches the result in memory, and prepends it to `env["PATH"]`.  
     - Appends `settings.get_str("hooks.custom_extra_path", repo_path)` if non-empty.  
   - `list_active_hooks(repo_path: str) -> list[str]`: checks `core.hooksPath` in `pygit2.Repository(repo_path).config` (defaulting to `<gitdir>/hooks`) and lists executable hook scripts (`pre-commit`, `commit-msg`, `pre-push`, etc.).  
3. Update `commit()`, `merge()`, and `push()` in `src/wrench/core/write_ops.py` to accept `no_verify: bool = False`, automatically set `no_verify = True` when `not settings.get_bool("hooks.enabled", repo_path)`, pass `--no-verify` to `git`, and stream `stderr`/`stdout` lines via an optional `on_output_line: Callable[[str], None] | None = None` callback.  
- **Completion Gate:** `pytest tests/core/test_hook_env.py`

### Step 2 — Build `src/wrench/ui/widgets/hook_output_drawer.py` & Bypass Checkbox in `ChangesTab`

- Create `HookOutputDrawer(QWidget)` in `src/wrench/ui/widgets/hook_output_drawer.py` with a monospace `QPlainTextEdit`, ANSI escape stripper, elapsed timer, and `Abort Hook` button.  
- Add a `"Bypass Hooks (--no-verify)"` checkbox next to the `Commit` button in `ChangesTab` (hidden when `hooks.show_bypass_checkbox_in_ui` or `hooks.enabled` is `False`).  
- **Completion Gate:** `pytest tests/ui/test_hook_runner_ui.py`

### Forbidden Decisions for Lower-Tier Models

- DO NOT run `$SHELL -lic` on every single Git command; cache the hydrated `PATH` string once per session and invalidate only if `hooks.hydrate_login_shell_path` or `hooks.custom_extra_path` changes.

### Acceptance Check

- [ ] Husky/pre-commit hooks locate user `node`/`python` via hydrated `PATH` and stream output into `HookOutputDrawer`; toggling `hooks.enabled = False` in Settings automatically passes `--no-verify` on all commits and pushes and hides the hook drawer.

## VP-18 — GPG & SSH Commit/Tag Signing \+ Askpass Bridge & Verification Badges (`FR-2.9`, `FR-2.10`)

**Why this position:** Delivers frictionless OpenPGP and SSH (`gpg.format = ssh`) commit/tag signing and graph verification badges ([GitHub Desktop \#15302](https://github.com/desktop/desktop/issues/15302), [\#16569](https://github.com/desktop/desktop/issues/16569), [\#17309](https://github.com/desktop/desktop/issues/17309), [\#19482](https://github.com/desktop/desktop/issues/19482)). **Prerequisites:** `VP-17` acceptance check passed. **Mandatory UI Spec Reference:** MUST read and implement `ui-planning.md §4.2` (Signature Badges & Hover X-Ray Commit Preview Cards), `§6.5`, and `§8 Step 45`. **Mandatory Optimizations Reminder for Lower-Tier Models (`DO NOT SKIP`):**

- Batch-verify signatures ONLY for the currently visible viewport commit rows (`first_row..last_row`) in a single `git log --no-walk --format=%H|%G?|%GS|%GF` call, and cache `(oid -> SignatureStatus)` in an LRU dict (`maxsize=10000`) so scrolling back and forth never re-verifies the same commit.

### Step 0 — Repo-state reconciliation

- Inspect `src/wrench/core/write_ops.py`, `src/wrench/core/read_ops.py`, and `src/wrench/ui/tabs/history_tab.py`.

### Step 1 — Register `VP-18` settings & create `src/wrench/core/signing_ops.py` and `signing_askpass.py`

1. In `src/wrench/storage/settings_registry.py`, register:  
   - `signing.enabled` (`BOOL`, default `False`, category `"Hooks & Signing"`, label `"Enable GPG / SSH commit and tag signing override in Wrench"`)  
   - `signing.format` (`CHOICE`, default `"auto"`, choices `("auto", "openpgp", "ssh")`, category `"Hooks & Signing"`, label `"Signing key format (gpg.format)"`, parent `"signing.enabled"`)  
   - `signing.key_id_or_path` (`STR`, default `""`, category `"Hooks & Signing"`, label `"Signing GPG Key ID or SSH Public Key Path (~/.ssh/id_ed25519.pub)"`, parent `"signing.enabled"`)  
   - `signing.sign_commits_by_default` (`BOOL`, default `True`, category `"Hooks & Signing"`, label `"Sign commits by default (-S)"`, parent `"signing.enabled"`)  
   - `signing.sign_tags_by_default` (`BOOL`, default `True`, category `"Hooks & Signing"`, label `"Sign tags by default (-s)"`, parent `"signing.enabled"`)  
   - `signing.gui_askpass_fallback.enabled` (`BOOL`, default `True`, category `"Hooks & Signing"`, label `"Prompt for GPG/SSH key passphrase in Wrench GUI if agent is locked"`)  
   - `signing.verify_badges_in_graph.enabled` (`BOOL`, default `True`, category `"Hooks & Signing"`, label `"Verify and display signature badges (Verified/Unverified) in Commit Graph"`)  
2. Create `src/wrench/core/signing_ops.py`:

```py
@dataclass(frozen=True)
class SignatureStatus:
    oid: str
    state: str  # "verified", "unverified_key", "bad", "unsigned"
    signer: str | None
    key_fingerprint: str | None
```

   - `verify_commit_signatures_batch(repo_path: str, oids: list[str], settings: SettingsRegistry) -> dict[str, SignatureStatus]`:  
     - Immediately returns `{}` if `not settings.get_bool("signing.verify_badges_in_graph.enabled", repo_path)`.  
     - Runs `["git", "-C", repo_path, "log", "--no-walk", "--format=%H|%G?|%GS|%GF", *oids]` in a single batch subprocess call (`G` \= good/verified, `U`/`X`/`Y` \= unverified/expired, `B` \= bad, `N` \= unsigned).  
   - `list_available_signing_keys() -> list[tuple[str, str, str]]`: scans `gpg --list-secret-keys --with-colons` and `~/.ssh/*.pub` so users can pick a key from a dropdown in Settings.  
3. Create `src/wrench/credentials/signing_askpass.py` providing a `GIT_ASKPASS` / `SSH_ASKPASS` helper script that communicates over a local Unix domain socket to pop a Qt `QInputDialog.getText(..., QLineEdit.Password)` modal when `signing.gui_askpass_fallback.enabled` is `True`.  
- **Completion Gate:** `pytest tests/core/test_commit_signing.py`

### Step 2 — Render Signature Badges in `CommitGraphWidget` & Key Picker in Settings

- In `CommitGraphWidget` / `HistoryTab`: asynchronously verify visible commit rows when `signing.verify_badges_in_graph.enabled` is `True` and draw a compact `[Verified]` (green), `[Unverified]` (amber), or `[Bad Sig]` (red) pill badge with tooltip showing signer and fingerprint.  
- When `signing.verify_badges_in_graph.enabled` is toggled `False`, immediately clear badges and stop calling `verify_commit_signatures_batch`.  
- **Completion Gate:** `pytest tests/ui/test_signing_badges_ui.py`

### Forbidden Decisions for Lower-Tier Models

- DO NOT spawn one `git verify-commit <oid>` process per commit row (which would spawn 500 processes per page); ALWAYS batch-verify visible OIDs in a single `git log --no-walk --format=%H|%G?|%GS|%GF` call.

### Acceptance Check

- [ ] Commits signed with GPG or SSH (`gpg.format = ssh`) verify and display badges in `CommitGraphWidget`; toggling `signing.verify_badges_in_graph.enabled = False` hides all badges and spawns zero verification processes.

## VP-19 — Interactive `git bisect` Visual Wizard & Automated `bisect run` Controller (`FR-3.6`)

**Why this position:** Provides a visual regression-hunting workflow directly on the DAG commit graph ([Lazygit \#1542](https://github.com/jesseduffield/lazygit/issues/1542), [Lazygit \#5575](https://github.com/jesseduffield/lazygit/issues/5575)). **Prerequisites:** `VP-18` acceptance check passed. **Mandatory UI Spec Reference:** MUST read and implement `ui-planning.md §6.21` (`BisectBannerWidget` & Graph Dimming Overlay) and `§8 Step 46`. **Mandatory Optimizations Reminder for Lower-Tier Models (`DO NOT SKIP`):**

- Compute the set of candidate bisect OIDs asynchronously in a worker (`OPT-6`) and store them in a Python `frozenset[str]` on `CommitGraphWidget` so `paintEvent` checks `oid in self._bisect_candidates` in $O(1)$ time.

### Step 0 — Repo-state reconciliation

- Inspect `src/wrench/ui/tabs/history_tab.py` and `src/wrench/core/read_ops.py`.

### Step 1 — Register `VP-19` settings & create `src/wrench/core/bisect_ops.py`

1. In `src/wrench/storage/settings_registry.py`, register:  
   - `bisect.ui.enabled` (`BOOL`, default `True`, category `"Commit Graph"`, label `"Enable Interactive Git Bisect wizard and graph overlay"`)  
   - `bisect.auto_snapshot_before_start` (`BOOL`, default `True`, category `"Commit Graph"`, label `"Create safety snapshot before starting git bisect"`, parent `"bisect.ui.enabled"`)  
2. Create `src/wrench/core/bisect_ops.py`:

```py
@dataclass(frozen=True)
class BisectStatus:
    active: bool
    current_oid: str | None
    good_oids: tuple[str, ...]
    bad_oids: tuple[str, ...]
    skip_oids: tuple[str, ...]
    culprit_oid: str | None
    estimated_steps_left: int
```

   - `get_bisect_status(repo_path: str) -> BisectStatus`: checks `<gitdir>/BISECT_START` and `<gitdir>/refs/bisect/*`. Returns `BisectStatus(active=False, ...)` immediately if `BISECT_START` does not exist.  
   - `bisect_start(repo_path: str, bad_oid: str, good_oid: str) -> BisectStatus`: runs `["git", "-C", repo_path, "bisect", "start", bad_oid, good_oid]`.  
   - `bisect_mark(repo_path: str, verdict: str, oid: str | None = None) -> BisectStatus`: where `verdict in ("good", "bad", "skip")`, parses stdout for `"<oid> is the first bad commit"` to populate `culprit_oid`.  
   - `bisect_reset(repo_path: str) -> None`: runs `["git", "-C", repo_path, "bisect", "reset"]`.  
   - `bisect_run_script(repo_path: str, command: str, on_output: Callable[[str], None]) -> BisectStatus`: runs `["git", "-C", repo_path, "bisect", "run", *shlex.split(command)]`.  
- **Completion Gate:** `pytest tests/core/test_bisect_ops.py`

### Step 2 — Build `src/wrench/ui/widgets/bisect_banner.py` & Graph Badges

- Create `BisectBannerWidget(QWidget)` shown at the top of `HistoryTab` when `BisectStatus.active` is `True`, featuring `Mark Good`, `Mark Bad`, `Skip Commit`, `Run Automated Test Script...`, and `Reset Bisect` buttons plus remaining step count.  
- Render `[GOOD]`, `[BAD]`, `[SKIP]`, and `[BISECTING]` badges on `CommitGraphWidget` rows and context menu actions `Start Bisect (Mark as Bad)...` / `Mark as Known Good...` (hidden when `bisect.ui.enabled` is `False`).  
- **Completion Gate:** `pytest tests/ui/test_bisect_wizard.py`

### Forbidden Decisions for Lower-Tier Models

- DO NOT allow starting a bisect when `bisect.ui.enabled` is `False`; hide all bisect menu items cleanly.

### Acceptance Check

- [ ] Marking commits Good/Bad or running `bisect_run_script` isolates the exact first bad commit and displays a culprit summary dialog; `Reset Bisect` returns `HEAD` to the original branch.

## VP-20 — Stacked Branches (`--update-refs`), Hunk Routing & Stacked PR Sync (`FR-3.7`, `FR-3.8`, `FR-5.13`)

**Why this position:** Implements modern stacked-branch workflows on top of standard Git refs (`git rebase --update-refs`) without polluting repositories with proprietary metadata ([Lazygit \#2527](https://github.com/jesseduffield/lazygit/issues/2527), [\#4817](https://github.com/jesseduffield/lazygit/issues/4817), [\#4852](https://github.com/jesseduffield/lazygit/issues/4852), [\#5833](https://github.com/jesseduffield/lazygit/issues/5833), [GitButler \#2513](https://github.com/gitbutlerapp/gitbutler/issues/2513), [\#12355](https://github.com/gitbutlerapp/gitbutler/issues/12355)). **Prerequisites:** `VP-19` acceptance check passed. **Mandatory UI Spec Reference:** MUST read and implement `ui-planning.md §6.22` (`StackPanel` & `HunkTargetCommitDialog`) and `§8 Step 47`. **Mandatory Optimizations Reminder for Lower-Tier Models (`DO NOT SKIP`):**

- Execute entire stack cascade rebases in a single `git rebase --update-refs <root_base>` invocation rather than looping `git rebase` branch-by-branch in Python.

### Step 0 — Repo-state reconciliation

- Inspect branch management in `src/wrench/core/`, `src/wrench/storage/`, and `src/wrench/forge/`.

### Step 1 — Register `VP-20` settings & create `src/wrench/core/stacks.py`

1. In `src/wrench/storage/settings_registry.py`, register:  
   - `stacks.enabled` (`BOOL`, default `True`, category `"Branches & Stacks"`, label `"Enable Stacked Branches & Cascade Rebase (--update-refs) UI"`)  
   - `stacks.auto_update_refs_on_amend` (`BOOL`, default `True`, category `"Branches & Stacks"`, label `"Automatically cascade rebase child branches in stack when amending"`, parent `"stacks.enabled"`)  
   - `stacks.hunk_routing_ui.enabled` (`BOOL`, default `True`, category `"Branches & Stacks"`, label `"Enable 'Amend Hunk into Target Commit/Branch' action in Changes tab"`, parent `"stacks.enabled"`)  
   - `forge.stacked_pr_table_in_body.enabled` (`BOOL`, default `True`, category `"Forges & CI"`, label `"Insert Markdown stack navigation table into Stacked PR descriptions"`, parent `"stacks.enabled"`)  
2. Create SQLite table `branch_stacks` in `wrench.db`:

```sql
CREATE TABLE IF NOT EXISTS branch_stacks (
    repo_path TEXT NOT NULL,
    stack_name TEXT NOT NULL,
    branch_name TEXT NOT NULL,
    parent_branch TEXT NOT NULL,
    ordinal INTEGER NOT NULL,
    pr_number INTEGER,
    PRIMARY KEY (repo_path, branch_name)
);
```

3. Create `src/wrench/core/stacks.py`:  
   - `create_stacked_branch(repo_path: str, stack_name: str, new_branch: str, parent_branch: str) -> None`  
   - `list_stack_branches(repo_path: str, stack_name: str | None = None) -> list[StackBranchNode]` (returns `[]` immediately if `not settings.get_bool("stacks.enabled", repo_path)`).  
   - `restack_chain(repo_path: str, stack_name: str) -> None`: checks out the top branch of `stack_name` and runs `["git", "-C", repo_path, "rebase", "--update-refs", root_parent_branch]`.  
   - `recover_squash_merged_parent(repo_path: str, child_branch: str, old_parent_oid: str, target_base_branch: str) -> None`: runs `["git", "-C", repo_path, "rebase", "--onto", target_base_branch, old_parent_oid, child_branch]` ([Lazygit \#4852](https://github.com/jesseduffield/lazygit/issues/4852)).  
   - `amend_patch_into_commit(repo_path: str, target_oid: str, patch_bytes: bytes) -> None`: applies `patch_bytes` via `git apply --cached`, runs `git commit --fixup=<target_oid>`, and runs `git rebase -i --autosquash --autostash --update-refs <target_oid>~1` with `GIT_SEQUENCE_EDITOR=true` ([GitButler \#2513](https://github.com/gitbutlerapp/gitbutler/issues/2513)).  
- **Completion Gate:** `pytest tests/core/test_stacked_branches.py`

### Step 2 — Build `src/wrench/ui/widgets/stack_panel.py` & Stacked PR Sync

- Create `StackPanel(QWidget)` displaying stacked branch chains with `Add Stacked Branch Above`, `Restack All (--update-refs)`, and `Push & Sync Stack PRs` buttons.  
- In `ChangesTab` diff viewer, add context menu action `"Amend Selected Hunk/Lines into Commit..."` opening a commit picker for the current stack/branch (hidden if `stacks.hunk_routing_ui.enabled` or `stacks.enabled` is `False`).  
- Hide `StackPanel` completely when `stacks.enabled` is `False`.  
- **Completion Gate:** `pytest tests/ui/test_stacked_branches_ui.py`

### Forbidden Decisions for Lower-Tier Models

- DO NOT write custom refs under `.git/refs/wrench/` or modify `.git/config` with non-standard sections that break CLI `git` if the user closes Wrench ([GitButler \#14491](https://github.com/gitbutlerapp/gitbutler/issues/14491)); keep stack parent metadata strictly in `wrench.db`.

### Acceptance Check

- [ ] Amending an earlier branch in a 3-branch stack updates child branch refs via `--update-refs`; routing a diff hunk into a historical commit amends it cleanly via `--fixup` \+ `--autosquash`; disabling `stacks.enabled` hides all stack UI with zero overhead.

## VP-21 — Interactive Blame Gutter, `.git-blame-ignore-revs` & Line History (`git log -L`) (`FR-9.4`, `FR-9.5`)

**Why this position:** Delivers fast file blame and line-range history inspection directly from context menus ([GitHub Desktop \#9580](https://github.com/desktop/desktop/issues/9580), [git-cola \#953](https://github.com/git-cola/git-cola/issues/953), [Sublime Merge \#1098](https://github.com/sublimehq/sublime_merge/issues/1098), [Forum \#39746](https://forum.sublimetext.com/t/feature-request-line-history/39746)). **Prerequisites:** `VP-20` acceptance check passed. **Mandatory UI Spec Reference:** MUST read and implement `ui-planning.md §6.23` (`BlameViewerDialog` & `git log -L` Drawer) and `§8 Step 48`. **Mandatory Optimizations Reminder for Lower-Tier Models (`DO NOT SKIP`):**

- Stream `git blame --line-porcelain --incremental` or cache parsed `BlameLine` lists keyed by `(repo_path, file_path, head_oid, use_ignore_revs)` with `OPT-6` generation tokens, and paint the blame gutter only for visible scroll lines.

### Step 0 — Repo-state reconciliation

- Inspect `src/wrench/core/read_ops.py` and diff/file views in `src/wrench/ui/`.


#### Step 0b: Verified Repo Reality (read BEFORE Step 1)

**Verify first:** `read_ops.blame_file(repo: RepoHandle, path: str) -> list[BlameLine]` and `GitEngine.blame` ALREADY exist. Extend `blame_file` with optional keyword-only args rather than duplicating it, and build the missing UI.

### Step 1 — Register `VP-21` settings & create `src/wrench/core/blame_ops.py`

1. In `src/wrench/storage/settings_registry.py`, register:  
   - `blame.ui.enabled` (`BOOL`, default `True`, category `"Blame & Search"`, label `"Enable Interactive Git Blame viewer and context menu actions"`)  
   - `blame.use_ignore_revs_file` (`BOOL`, default `True`, category `"Blame & Search"`, label `"Respect .git-blame-ignore-revs / blame.ignoreRevsFile"`, parent `"blame.ui.enabled"`)  
   - `blame.age_heatmap_colors.enabled` (`BOOL`, default `True`, category `"Blame & Search"`, label `"Colorize blame gutter by commit age heatmap"`, parent `"blame.ui.enabled"`)  
   - `line_history.ui.enabled` (`BOOL`, default `True`, category `"Blame & Search"`, label `"Enable 'View Line History (git log -L)' context menu action"`)  
2. Create `src/wrench/core/blame_ops.py`:

```py
@dataclass(frozen=True)
class BlameLine:
    line_no: int
    oid: str
    short_oid: str
    author_name: str
    author_email: str
    timestamp: int
    summary: str
    content: str
```

   - `get_file_blame(repo_path: str, file_path: str, rev: str = "HEAD", use_ignore_revs: bool = True) -> list[BlameLine]`:  
     - If `use_ignore_revs` is `True` and `.git-blame-ignore-revs` exists at `os.path.join(repo_path, ".git-blame-ignore-revs")`, pass `--ignore-revs-file=.git-blame-ignore-revs` to `git -C <repo_path> blame --line-porcelain <rev> -- <file_path>` ([Sublime Merge \#1098](https://github.com/sublimehq/sublime_merge/issues/1098)).  
     - Coalesce empty or missing `author-mail` fields to `""` so commits with empty emails never crash the parser ([Gittyup Issues](https://github.com/Murmele/gittyup/issues)).  
   - `append_commit_to_blame_ignore_revs(repo_path: str, oid: str, comment: str) -> None`: appends `# <comment>\n<oid>\n` to `.git-blame-ignore-revs`.  
   - `get_line_range_history(repo_path: str, file_path: str, start_line: int, end_line: int, max_commits: int = 100) -> str`: runs `["git", "-C", repo_path, "log", "-n", str(max_commits), f"-L{start_line},{end_line}:{file_path}"]`.  
- **Completion Gate:** `pytest tests/core/test_blame_and_line_history.py`

### Step 2 — Build `src/wrench/ui/widgets/blame_viewer.py` & Line History Context Menu

- Create `BlameViewerDialog(QDialog)` displaying file lines alongside an age-heatmap gutter, click-to-select-commit in `HistoryTab`, `"Blame Parent Commit"`, and `"Ignore Commit in .git-blame-ignore-revs"`.  
- Add `"Blame File..."` (visible when `blame.ui.enabled` is `True`) and `"View Selected Line History (git log -L)..."` (visible when `line_history.ui.enabled` is `True`) to the right-click context menu of `ChangesTab`, `HistoryTab` diff views, and the file tree.  
- **Completion Gate:** `pytest tests/ui/test_blame_and_line_history_ui.py`

### Forbidden Decisions for Lower-Tier Models

- DO NOT dereference `signature.email` without `or ""` fallback when parsing blame hunks.

### Acceptance Check

- [ ] Right-clicking selected lines in a diff opens `git log -L` history; `BlameViewerDialog` respects `.git-blame-ignore-revs`; disabling `blame.ui.enabled` or `line_history.ui.enabled` removes their context-menu items immediately.

## VP-22 — Full Issue/PR/Commit Conversation Threads (`VP-22a` & `VP-22b`), Granular Stash Modes & `--skip-worktree` Panel (`VP-22c`) (`FR-2.12`, `FR-5.11`–`5.15`, `FR-10.5`, `FR-10.6`)

**Why this position:** Delivers full in-app Issue, PR, and Commit conversation threads (with dedicated overflow `CommitConversationTab` and PR pop-out tabs), reactions, universal `#`/`@` mention autocomplete, plus fine-grained stash controls and local config file ignore tracking ([Lazygit \#458](https://github.com/jesseduffield/lazygit/issues/458), [\#3380](https://github.com/jesseduffield/lazygit/issues/3380), [Sublime Merge \#90](https://github.com/sublimehq/sublime_merge/issues/90), [\#945](https://github.com/sublimehq/sublime_merge/issues/945)).
**Split into Three Atomic Sub-Phases for Fast/Lower-Tier Models (`VP-22a`, `VP-22b`, `VP-22c`):**
- **`VP-22a` (Backend & Forge Adapters — Steps A, B, C below):** Data models (`ReactionSummary`, `ForgeComment`, `ForgeTimelineEvent`, `ConversationThread`, `MentionCandidate`), SQLite SWR tables (`forge_conversation_cache`, `forge_mention_index`), and `ForgeAdapter` conversation/reply/reaction/commit-comment endpoints + offline `git notes` commit comments.
- **`VP-22b` (UI Conversation Timeline, Reply Composer & Overflow Tabs — Steps D, E, F below):** `conversation_timeline.py`, `mention_completer.py`, and `commit_conversation_tab.py` wired into `IssueDetailTab` (in-page), `PRDetailTab` (segmented switcher + `[↗ Open Conversation in Separate Tab]`), and `HistoryTab` (`CommitDetailPanel` `[💬 Discussion (N) ↗]` opening `CommitConversationTab`).
- **`VP-22c` (Granular Stash & `--skip-worktree` — Steps 1 & 2 below):** `stash_ops.py` (`--staged`, `--keep-index`, explicit `refs/stash@{n}`) and `skip_worktree_panel.py`.

**Mandatory UI Spec Reference:** MUST read and implement `ui-planning.md §3.1` (Granular Stash Split-Button & `SkipWorktreePanel`), `§6.30` (`ConversationTimelineWidget` & `CommitConversationTab`), and `§8 Step 49`. **Mandatory Optimizations Reminder for Lower-Tier Models (`DO NOT SKIP`):**

- Run `git ls-files -v -z` to populate `SkipWorktreePanel` ONLY when `.git/index` mtime changes and `staging.skip_worktree_ui.enabled` is `True`.

---

### Sub-Phase `VP-22c` — Granular Stash Modes (`--staged`, `--keep-index`, `refs/stash@{n}`) & `--skip-worktree` Panel (`FR-10.5`, `FR-10.6`)

### Step 0 — Repo-state reconciliation (`VP-22c`)

- Inspect stash functions in `src/wrench/core/write_ops.py` and `src/wrench/ui/tabs/changes_tab.py`.


#### Step 0b: Verified Repo Reality (read BEFORE Step 1)

**Verify first:** `write_ops.py` ALREADY has `stash_push`, `stash_pop`, `stash_apply`, `stash_drop`, and `stash.ui.enabled` / `stash.confirm_before_drop` are already registered. Make `stash_push` return the real top ref via `git rev-parse --verify refs/stash` and keep existing callers green.

### Step 1 — Register `VP-22c` settings & create `src/wrench/core/stash_ops.py`

1. In `src/wrench/storage/settings_registry.py`, register:  
   - `stash.granular_modes.enabled` (`BOOL`, default `True`, category `"Staging & Commits"`, label `"Show granular Stash split-button options (--staged, --keep-index, -u)"`, parent `"stash.ui.enabled"`)  
   - `stash.default_mode` (`CHOICE`, default `"all"`, choices `("all", "staged_only", "keep_index", "include_untracked")`, category `"Staging & Commits"`, label `"Default Stash button behavior"`, parent `"stash.ui.enabled"`)  
   - `staging.skip_worktree_ui.enabled` (`BOOL`, default `True`, category `"Staging & Commits"`, label `"Enable 'Ignore Local Modifications (--skip-worktree / --assume-unchanged)' UI"`)  
2. Create `src/wrench/core/stash_ops.py`:  
   - `stash_push_granular(repo_path: str, message: str = "", mode: str = "all", paths: list[str] | None = None) -> None`:  
     - Maps `mode == "staged_only"` \-\> `["--staged"]`, `"keep_index"` \-\> `["--keep-index"]`, `"include_untracked"` \-\> `["--include-untracked"]`, `"all"` \-\> `[]`.  
     - Runs `["git", "-C", repo_path, "stash", "push", *mode_flags, *( ["-m", message] if message else [] ), "--", *(paths or [])]`.  
   - `stash_action_by_index(repo_path: str, index: int, action: str) -> None`: where `action in ("apply", "pop", "drop")`, ALWAYS formatting the target ref as `f"refs/stash@{{{index}}}"` so a branch named `stash` never causes ref ambiguity ([Sublime Merge \#945](https://github.com/sublimehq/sublime_merge/issues/945)).  
   - `set_file_index_flag(repo_path: str, file_path: str, flag: str, enabled: bool) -> None`: where `flag in ("skip-worktree", "assume-unchanged")`, running `["git", "-C", repo_path, "update-index", f"--{'' if enabled else 'no-'}{flag}", "--", file_path]`.  
   - `list_locally_ignored_tracked_files(repo_path: str) -> list[tuple[str, str]]`: returns `[]` immediately if `not settings.get_bool("staging.skip_worktree_ui.enabled", repo_path)`, otherwise parses `git -C <repo_path> ls-files -v -z` for lines starting with `S`  (`skip-worktree`) or `h`  (`assume-unchanged`).  
- **Completion Gate:** `pytest tests/core/test_granular_stash_and_skip_worktree.py`

### Step 2 — Build `src/wrench/ui/widgets/skip_worktree_panel.py` & Stash Split-Button in `ChangesTab`

- Upgrade the Stash button in `ChangesTab` to a split-button (`QToolButton` with `MenuButtonPopup`) offering `Stash All`, `Stash Staged Only (--staged)`, `Stash Unstaged Only (--keep-index)`, and `Stash Including Untracked (-u)` when `stash.granular_modes.enabled` is `True`.  
- Create `SkipWorktreePanel(QWidget)` at the bottom of `ChangesTab` displaying any tracked files marked `skip-worktree` or `assume-unchanged` with a 1-click `Restore Normal Tracking` button, and add `"Ignore Local Changes (--skip-worktree)"` to the `ChangesTab` file context menu (all hidden when `staging.skip_worktree_ui.enabled` is `False`).  
- **Completion Gate:** `pytest tests/ui/test_granular_stash_ui.py`

### Forbidden Decisions for Lower-Tier Models

- DO NOT pass bare `stash@{0}` to `git stash drop/pop/apply`; ALWAYS pass `refs/stash@{0}` (`DEC-4`).

### Acceptance Check

- [ ] `Stash Staged Only (--staged)` stashes only indexed changes; `stash_action_by_index` succeeds even when a branch named `stash` exists; marking a tracked file `--skip-worktree` moves it to `SkipWorktreePanel`, and disabling `staging.skip_worktree_ui.enabled` hides the panel and skips `git ls-files -v`.

---

### Sub-Phase `VP-22a` & Sub-Phase `VP-22b` — Full Issue, PR & Commit Conversation Threads, In-App Replies, Overflow Tab Routing (`CommitConversationTab`), Reactions & Universal `#` Mentions (`FR-2.12`, `FR-5.11`–`5.15`)

> **Sub-Phase Execution Split for Weaker Models:**
> - **When executing `<PHASE_ID>` = `VP-22a`:** Implement **Steps A, B, and C** below + unit tests in `tests/unit/test_conversation_threads.py`.
> - **When executing `<PHASE_ID>` = `VP-22b`:** Implement **Steps D, E, and F** below + headless UI tests in `tests/ui/test_conversation_timeline_ui.py`.
> - **CRITICAL AST GUARD RULE (`test_no_shortcuts_guard.py`):** In `VP-22b`, UI files under `src/wrench/ui/` (`conversation_timeline.py`, `commit_conversation_tab.py`, `mention_completer.py`, `issue_detail_tab.py`, `pr_detail_tab.py`) MUST NEVER `import sqlite3`, `import httpx`, `import pygit2`, `import subprocess`, or `from wrench.storage.db import ...`! Use `from wrench.storage import get_connection, forge_accounts` and `from wrench.forge.registry import get_adapter_for_account`, and run all network/DB calls via `run_in_background`.

* **Feature Toggle Keys (`SettingsRegistry`):**
  * `forge.review_comments_enabled` (`True`, category `"Forges & CI"`)
  * `forge.conversation_threads_enabled` (`True`, category `"Forges & CI"`)
  * `forge.commit_conversations_enabled` (`True`, category `"Forges & CI"`, label `"Enable Commit Discussion threads and dedicated Commit Conversation tabs"`, parent `"forge.conversation_threads_enabled"`)
  * `forge.reactions_enabled` (`True`, category `"Forges & CI"`)
  * `forge.commit_mention_autocomplete` (`True`, category `"Forges & CI"`)
  * `forge.cross_reference_links_enabled` (`True`, category `"Forges & CI"`)

* **Step A: Data Models (`src/wrench/core/models.py` — Append-Only per `FLASH-1`)**
  * `ReactionSummary(reaction_code: str, emoji: str, count: int, users: tuple[str, ...] = (), viewer_has_reacted: bool = False, viewer_reaction_id: str | None = None)`
    * Canonical `reaction_code` values: `("+1", "-1", "laugh", "hooray", "confused", "heart", "rocket", "eyes")`.
  * `ForgeComment(id: str, target_type: str, target_number: int | str, author: str, author_avatar_url: str, author_role: str, body: str, created_at: str, updated_at: str, in_reply_to_id: str | None = None, thread_id: str | None = None, is_resolved: bool = False, is_outdated: bool = False, file_path: str | None = None, diff_line: int | None = None, diff_side: str = "RIGHT", diff_hunk: str = "", review_state: str | None = None, reactions: tuple[ReactionSummary, ...] = (), viewer_can_edit: bool = False, html_url: str = "", commit_sha: str | None = None)`
    * `target_type` in `("issue", "pr", "commit")`. When `target_type == "commit"`, `target_number` / `commit_sha` holds the commit SHA string.
  * `ForgeTimelineEvent(id: str, event_type: str, actor: str, created_at: str, summary_text: str, linked_sha: str | None = None, linked_number: int | None = None, label_name: str | None = None, label_color: str | None = None)`
    * `event_type` in `("committed", "merged", "closed", "reopened", "labeled", "unlabeled", "assigned", "review_requested", "cross_referenced", "renamed")`.
  * `ConversationThread(repo_slug: str, target_type: str, target_number: int | str, op_comment: ForgeComment, comments: tuple[ForgeComment, ...], timeline_events: tuple[ForgeTimelineEvent, ...], participants: tuple[str, ...], fetched_at: str)`
  * `MentionCandidate(kind: str, key: str, title: str, subtitle: str, state: str = "")` (`kind` in `("issue", "pr", "user", "emoji")`).

* **Step B: SQLite SWR Schema & Cache (`src/wrench/storage/schema.sql` & `src/wrench/storage/cache.py`)**
  * Create table `forge_conversation_cache` (where `target_id TEXT NOT NULL` stores the issue number, PR number, or commit SHA):
    `CREATE TABLE IF NOT EXISTS forge_conversation_cache (repo_path TEXT NOT NULL, forge_type TEXT NOT NULL, target_type TEXT NOT NULL, target_id TEXT NOT NULL, thread_json TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY (repo_path, forge_type, target_type, target_id));`
  * Create table `forge_mention_index` (fast local lookup for `#` and `@` autocomplete & hover cards):
    `CREATE TABLE IF NOT EXISTS forge_mention_index (repo_path TEXT NOT NULL, kind TEXT NOT NULL, item_key TEXT NOT NULL, title TEXT NOT NULL, state TEXT NOT NULL, author TEXT NOT NULL, labels_json TEXT NOT NULL, body_preview TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY (repo_path, kind, item_key));`
  * Automatically populate `forge_mention_index` whenever `list_prs()`, `list_issues()`, or `get_commit_log()` runs so `#` and `@` autocomplete and hover cards respond in `< 2 ms` with zero network blocking.

* **Step C: ForgeAdapter Contract & Implementations for Issues, PRs & Commits (`src/wrench/forge/capability.py`, `github.py`, `gitlab.py`, `forgejo.py`, `bitbucket.py`)**
  * Extend `ForgeAdapter` with complete thread, reply, edit, reaction, review, and commit-comment methods:
    1. `get_conversation_thread(repo_slug: str, target_type: str, target_id: int | str) -> ConversationThread`
       * For `target_type in ("issue", "pr")`: fetches issue/PR comments, review summaries, inline diff comments, timeline events, and reaction summaries; merges and sorts chronologically while grouping sub-threads by `in_reply_to_id` / `thread_id`.
       * For `target_type == "commit"` (`target_id = commit_sha`):
         - On GitHub: `GET /repos/{owner}/{repo}/commits/{sha}/comments`
         - On GitLab: `GET /api/v4/projects/{id}/repository/commits/{sha}/discussions` (or `/comments`)
         - On Forgejo/Gitea/Codeberg: `GET /api/v1/repos/{owner}/{repo}/commits/{sha}/comments`
         - On Bitbucket Cloud: `GET /2.0/repositories/{workspace}/{repo_slug}/commit/{sha}/comments`
         - Offline / Unlinked Repo Fallback: reads local `git notes --ref=refs/notes/comments show <sha>` (parsed as JSON lines or plain text notes) so users can annotate and discuss commits even on local-only repositories!
    2. `post_comment(repo_slug: str, target_type: str, target_id: int | str, body: str, in_reply_to_id: str | None = None, *, file_path: str | None = None, diff_line: int | None = None) -> ForgeComment`
       * Supports posting top-level and reply comments on **Issues**, **PRs**, and **Commits** (`POST /repos/{owner}/{repo}/commits/{sha}/comments` with optional `path` and `position`/`line`).
    3. `edit_comment(repo_slug: str, target_type: str, comment_id: str, new_body: str, is_op: bool = False, number: int | str | None = None) -> ForgeComment`
       * Used both for manual comment editing AND for in-place `- [ ]` ➔ `- [x]` task list checkbox toggling!
    4. `delete_comment(repo_slug: str, target_type: str, comment_id: str) -> bool`
    5. `toggle_reaction(repo_slug: str, subject_type: str, subject_id: str, reaction_code: str, currently_reacted: bool, reaction_id: str | None = None) -> tuple[ReactionSummary, ...]`
       * On GitHub: `POST /repos/{owner}/{repo}/issues/comments/{id}/reactions` (`{"content": reaction_code}`) or `DELETE .../reactions/{reaction_id}` (and equivalent endpoints for Issue OP `/issues/{number}/reactions`, PR review comments `/pulls/comments/{id}/reactions`, and Commit comments `/comments/{id}/reactions`).
       * On GitLab: Award Emoji API (`/award_emoji`). On Forgejo/Gitea/Codeberg: `/reactions` endpoint.
    6. `set_thread_resolved(repo_slug: str, pr_number: int, thread_id: str, resolved: bool) -> bool`
    7. `submit_pr_review(repo_slug: str, pr_number: int, event: str, body: str, comments: list[dict] | None = None) -> ForgeComment` (`event` in `("COMMENT", "APPROVE", "REQUEST_CHANGES")`).

* **Step D: Conversation Timeline, Reply Composer & Smart In-Page vs. New-Tab Overflow Routing (`src/wrench/ui/widgets/conversation_timeline.py` & `src/wrench/ui/tabs/commit_conversation_tab.py` — `FR-5.15`)**
  * **1. Core Conversation Widgets (`src/wrench/ui/widgets/conversation_timeline.py`):**
    1. `ReactionBarWidget(QWidget)`: Renders reaction pills + `[😊 +]` picker button; emits `reaction_toggled(subject_type, subject_id, reaction_code)` with immediate optimistic UI counter update.
    2. `CommentCardWidget(QFrame)`: Renders author avatar (`AvatarWidget`), author name, role badge (`OWNER`, `MEMBER`, `CONTRIBUTOR`, `AUTHOR`), timestamp, rendered Markdown body with clickable links & interactive `- [ ]` checkboxes, `[Quote Reply]`, `[Reply]`, `[Edit]`, `[Delete]`, and `ReactionBarWidget`. If the comment contains a `suggestion` block on a PR, renders `[Apply Suggestion]`.
    3. `ReviewThreadGroupWidget(QFrame)`: Collapsible container for inline diff comment (showing file path + diff hunk context header) + nested `in_reply_to_id` replies + `[Resolve / Unresolve]` button + inline sub-thread reply input.
    4. `TimelineEventRow(QWidget)`: Compact row for commit/merge/close/label/cross-reference events with clickable commit SHAs and `#number` links.
    5. `CommentComposerWidget(QFrame)`: `[Write]` / `[Preview]` tabs, Markdown formatting toolbar, `RefMentionCompleter` integration, `Ctrl+Return` shortcut, `[Comment]` primary button, `[Close/Reopen with Comment]` (on Issues/PRs), and (on PRs) `[Submit Review ▾]` (`Comment`, `Approve`, `Request Changes`).
    6. `ConversationTimelineWidget(QWidget)`: Orchestrates the scrollable stream (OP Card + chronological comments/review threads/timeline events) + sticky bottom `CommentComposerWidget`.
  * **2. Smart Tab Routing Rule (In-Page vs. Dedicated New Tab for Overflowing Conversations):**
    * **Case 1 — Issues (`src/wrench/ui/tabs/issue_detail_tab.py` — Fits In-Page):**
      - Replace the static `self.desc_viewer` (`QTextEdit`) in `IssueDetailTab` with `self.conversation_timeline = ConversationTimelineWidget(target_type="issue", parent=self)`.
      - Renders the OP issue description card at the top, followed by all comments, nested replies, timeline events, and the sticky bottom `CommentComposerWidget` so users read the entire issue thread and reply in-app on the `Issue #<id> (<repo>)` tab.
    * **Case 2 — Pull Requests (`src/wrench/ui/tabs/pr_detail_tab.py` — Dual Sub-View + Pop-Out Conversation Tab):**
      - Because a Pull Request has both a heavy multi-comment review conversation AND a multi-file diff + CI status matrix that cannot fit comfortably in a single cramped vertical box:
      - Add a segmented mode bar inside `PRDetailTab`:
        - **`[💬 Conversation & Timeline (N)]`** — Full-height `ConversationTimelineWidget(target_type="pr")` showing OP description, general comments, inline review thread cards (with diff hunk previews and inline reply boxes), timeline events, and bottom `CommentComposerWidget` with `[Submit Review ▾]`.
        - **`[📝 Files Changed & Inline Diff (M)]`** — Split pane with changed PR files list + `DiffView` overlaid with `PRReviewOverlayWidget` inline threads at `(file_path, diff_line)`.
        - **`[↗ Open Conversation in Separate Tab]`** button — Opens a dedicated `PRConversationTab` (`tab_type="pr_conversation"`, label `💬 PR #14065 (<repo>)`) in `TabContainer` so the user can keep the PR Diff open in one tab and the full PR Conversation open in its own tab!
    * **Case 3 — Commits (`src/wrench/ui/commit_graph/detail_panel.py` ➔ New `src/wrench/ui/tabs/commit_conversation_tab.py` — Always Opens a New Tab):**
      - In `HistoryTab` (`CommitDetailPanel`), the right column (`380px` width) is already tightly packed with the Commit Header, Changed Files table, and Commit Diff preview—a commit conversation thread **does not fit** inside `CommitDetailPanel`.
      - Add a **`[💬 Discussion (N) ↗]`** button in `CommitDetailPanel`'s header bar (right next to `SHA: <short_sha> [Copy SHA]` and `SignatureBadge`).
      - Clicking `[💬 Discussion (N) ↗]` (or right-clicking a commit row in `CommitGraphWidget` and choosing `"Open Commit Discussion in New Tab…"`) emits `open_commit_conversation_requested(repo_path, commit_sha)`.
      - `MainWindow` opens (or focuses, via `TabContainer` deduplication `(tab_type="commit_conversation", repo_path, entity_id=commit_sha)`) a new **`CommitConversationTab`** (`src/wrench/ui/tabs/commit_conversation_tab.py`) labeled **`💬 Commit c6906f5 (<repo>)`**:
        - **Top Commit Context Banner:** Author avatar, commit subject & expandable full message, `SHA: c6906f54`, author/date metadata, `[🌿 Reveal in Commit Graph]` button, and `[Open on Forge ↗]` button.
        - **2-Column Horizontal Splitter inside `CommitConversationTab`:**
          - **Left Pane (Stretch 5):** Full `ConversationTimelineWidget(target_type="commit", target_id=commit_sha)` displaying all general commit comments and line-specific commit diff comments + bottom `CommentComposerWidget` for replying directly to the commit conversation in-app!
          - **Right Pane (Stretch 5, collapsible):** Commit Changed Files & Diff viewer allowing the user to click any diff line to attach a line-anchored commit comment (`post_comment(..., file_path=path, diff_line=line)`).

* **Step E: Universal `#` / `@` / `:` Autocomplete & Cross-Reference Hover Cards (`src/wrench/ui/widgets/mention_completer.py`)**
  * Implement `RefMentionCompleter(QObject)`:
    * Attaches to any `QLineEdit` or `QPlainTextEdit` (`ChangesView` commit summary & description, `CommentComposerWidget`, inline diff reply inputs).
    * Detects trigger token (`#`, `!`, `@`, `:`) before the cursor and displays a non-blocking frameless `QListView` popup populated from `forge_mention_index` (`< 2 ms`).
    * Implements `parse_closing_issue_refs(commit_message: str) -> list[int]` so `ChangesView` displays the live `🔗 Will close Issue #N on push` badge whenever `Fixes #N` / `Closes #N` / `Resolves #N` is typed.
  * Implement `CrossRefLinkHandler` & `IssuePrHoverCard(QFrame)`:
    * Linkifies `#<num>`, `!<num>`, `GH-<num>`, and 7–40 hex commit SHAs across `HistoryView`, `IssueDetailTab`, `PRDetailTab`, `CommitConversationTab`, and `BlameView`.
    * Hovering (`250 ms` `QTimer`) shows `IssuePrHoverCard` populated from `forge_mention_index`.
    * Clicking `#<num>` emits `MainWindow.navigate_to_issue_or_pr(number)` which switches tabs and opens that thread; clicking a commit SHA emits `MainWindow.navigate_to_commit(sha)` which switches to `HistoryView` and selects the commit.

* **Step F: Automated Verification (`tests/unit/test_conversation_threads.py` & `tests/ui/test_conversation_timeline_ui.py`)**
  * Unit tests (`httpx.MockTransport` + temporary SQLite DB):
    * Test `get_conversation_thread` for `"issue"`, `"pr"`, and `"commit"` targets—merging comments, nested `in_reply_to_id` replies, review states, commit line comments, and timeline events in chronological order.
    * Test `post_comment` (on Issue, PR, and Commit SHA), `edit_comment` (including `- [ ]` ➔ `- [x]` checkbox toggle), `delete_comment`, `toggle_reaction` (`+1`, `rocket`, etc.), and `submit_pr_review`.
    * Test `parse_closing_issue_refs("Fixes #42 and resolves #19")` ➔ `[42, 19]` and `forge_mention_index` fuzzy queries for `#`, `@`, and `:`.
    * Test SWR SQLite caching in `forge_conversation_cache` (offline instant load + background update + local `git notes` commit comment fallback).
  * Headless UI tests (`QT_QPA_PLATFORM=offscreen`, zero blocking `.exec()` calls per `FLASH-4`):
    * Test `ConversationTimelineWidget` rendering OP card, comments, nested replies, timeline events, and optimistic reaction pill toggling in `IssueDetailTab`, `PRDetailTab`, and `CommitConversationTab`.
    * Test clicking `[💬 Discussion (N) ↗]` in `CommitDetailPanel` opening `CommitConversationTab` (`💬 Commit <sha> (<repo>)`) in `TabContainer` and posting a reply.
    * Test clicking `[↗ Open Conversation in Separate Tab]` in `PRDetailTab` opening a dedicated PR conversation tab alongside the PR diff tab.
    * Test `[Quote Reply]` pre-filling `CommentComposerWidget`, `Ctrl+Return` submitting a comment, and `#` / `@` trigger in `RefMentionCompleter` inside `ChangesView` commit box.
    * Test clicking `#42` link in a commit message navigating to `IssueDetailTab`/`PRDetailTab` thread `#42`, and disabling `forge.conversation_threads_enabled` or `forge.commit_conversations_enabled` in `SettingsRegistry` hiding thread extensions cleanly (`OPT-1`).


## VP-23 — Conflict Memory (`git rerere`), Patch Mailboxes (`format-patch`/`am`) & `Ctrl+K` Custom Actions (`FR-3.9`, `FR-8.6`, `FR-8.7`)

**Why this position:** Completes v2 with `git rerere` conflict memory ([Sublime Merge \#814](https://github.com/sublimehq/sublime_merge/issues/814)), mailing-list patch export/import, and user-defined custom commands ([Lazygit \#3930](https://github.com/jesseduffield/lazygit/issues/3930)) inside a global `Ctrl+K` Command Palette. **Prerequisites:** `VP-22` acceptance check passed. **Mandatory UI Spec Reference:** MUST read and implement `ui-planning.md §6.6` (`git rerere` Merge Banner), `§6.24` (`CommandPaletteDialog` `Ctrl+K`), and `§8 Step 49`. **Mandatory Optimizations Reminder for Lower-Tier Models (`DO NOT SKIP`):**

- Pre-index built-in commands, `SettingsRegistry` boolean toggles, and custom actions in memory so `CommandPaletteDialog` (`Ctrl+K`) fuzzy-filters keystrokes in `< 5ms` on the GUI thread without touching SQLite during typing.

### Step 0 — Repo-state reconciliation

- Inspect the 3-way merge tool in `src/wrench/ui/`, `src/wrench/core/write_ops.py`, and `src/wrench/ui/main_window.py`.


#### Step 0b: Verified Repo Reality (read BEFORE Step 1)

**Verified git 2.43 behavior:** `git am` on dirty tree exits 128 -> refuse early; conflicting `git am` leaves `.git/rebase-apply` -> detect via `get_sequencer_state` (`active_op == "am"`) and offer `--continue`/`--skip`/`--abort`; validate patches with `git apply --check` first.

### Step 1 — Register `VP-23` settings & create `src/wrench/core/custom_actions.py`

1. In `src/wrench/storage/settings_registry.py`, register:  
   - `merge.rerere_ui.enabled` (`BOOL`, default `True`, category `"Diff & Merge"`, label `"Enable git rerere automatic conflict resolution memory in 3-Way Merge Tool"`)  
   - `patches.ui.enabled` (`BOOL`, default `True`, category `"Branches & Stacks"`, label `"Enable Patch Export (format-patch) and Apply (git am) menu actions"`)  
   - `patches.am_three_way_by_default` (`BOOL`, default `True`, category `"Branches & Stacks"`, label `"Pass --3way by default when applying patches with git am"`, parent `"patches.ui.enabled"`)  
   - `ui.command_palette.enabled` (`BOOL`, default `True`, category `"General & UI"`, label `"Enable Ctrl+K Fuzzy Command Palette"`)  
   - `custom_actions.enabled` (`BOOL`, default `True`, category `"General & UI"`, label `"Enable user-defined Custom Actions in menus and Command Palette"`)  
2. In `src/wrench/core/write_ops.py`, add:  
   - `get_rerere_resolved_files(repo_path: str) -> list[str]` (`git -C <repo_path> rerere status`) and `rerere_forget_file(repo_path: str, file_path: str) -> None` (`git -C <repo_path> rerere forget -- <file_path>`).  
   - `export_format_patches(repo_path: str, oids_or_range: str, output_dir: str) -> list[str]` (`git -C <repo_path> format-patch -o <output_dir> <oids_or_range>`).  
   - `apply_mailbox_patches(repo_path: str, patch_files: list[str], three_way: bool = True) -> None` (`git -C <repo_path> am --3way ...`).  
3. Create `src/wrench/core/custom_actions.py`:  
   - SQLite table `custom_actions(action_id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, context TEXT NOT NULL, command_template TEXT NOT NULL, shortcut TEXT, show_output_modal INTEGER NOT NULL DEFAULT 1)`.  
   - `render_and_run_custom_action(action: CustomAction, context_vars: dict[str, str], repo_path: str) -> tuple[int, str, str]`: safely quotes each placeholder value (`{repo_path}`, `{branch}`, `{commit_sha}`, `{file_path}`, `{remote_url}`) using `shlex.quote(val)` before substituting into `command_template`, then runs via `subprocess.run(["/bin/sh", "-c", rendered_cmd], cwd=repo_path, capture_output=True, text=True)`.  
- **Completion Gate:** `pytest tests/core/test_rerere_patches_custom_actions.py`

### Step 2 — Build `src/wrench/ui/dialogs/command_palette.py` (`Ctrl+K`) & Custom Actions Editor

- Create `CommandPaletteDialog(QDialog)` bound to `Ctrl+K` and `Ctrl+Shift+P` (disabled when `ui.command_palette.enabled` is `False`) indexing all enabled Wrench actions, branches, worktrees, stashes, and settings toggles (so a user can even toggle any setting directly from `Ctrl+K`\!), plus user-defined Custom Actions when `custom_actions.enabled` is `True`.  
- Add a `"Forget Recorded Rerere Resolution"` button in the 3-way merge banner when `merge.rerere_ui.enabled` is `True`.  
- Add `"Export Patch Series (format-patch)..."` and `"Apply Patch Mailbox (git am)..."` under `Repository` menu (hidden when `patches.ui.enabled` is `False`).  
- **Completion Gate:** `pytest tests/ui/test_command_palette.py`

### Forbidden Decisions for Lower-Tier Models

- DO NOT substitute raw unescaped `{file_path}` or `{branch}` strings into a `/bin/sh -c` command without `shlex.quote()`, as filenames with spaces or shell metacharacters would cause command injection.

### Acceptance Check

- [ ] `Ctrl+K` fuzzy searches and runs built-in commands, custom actions, and settings toggles; `format-patch` and `git am --3way` round-trip commits cleanly; `git rerere` status and forget controls work in the 3-way merge view; disabling any of `merge.rerere_ui.enabled`, `patches.ui.enabled`, `ui.command_palette.enabled`, or `custom_actions.enabled` hides its UI and short-circuits its backend logic immediately.

## VP-24 — 2-Tier Progressive Disclosure Help System: Contextual Beginner Hover Cards & Searchable Offline Help (`F1`) (`FR-8.13`, `DEC-7`)

**Why this position:** Wraps all v1 and v2 surfaces (`VP-0`..`VP-23`, `VP-25`) in a beginner-friendly 2-tier progressive disclosure help system without adding any per-widget memory overhead or unvalidated URI execution risks. **Prerequisites:** `VP-23` acceptance check passed. **Mandatory UI Spec Reference:** MUST read and implement `ui-planning.md §5.6` (Tier 1 `RichHelpTooltip` & Tier 2 `HelpCenterDialog`), `§5.7` (`SEC-6` URI Allowlist), `§6.25`, and `§8 Step 50`. **Mandatory Optimizations & Security Reminder for Lower-Tier Models (`DO NOT SKIP`):**

- **Singleton Tooltip Instance (`0 KB` Per-Widget Overhead):** Install a single `RichHelpTooltipManager(QObject)` event filter that stores only `widget.setProperty("wrench_help_topic_id", topic_id)` on target widgets and reuses one shared `RichHelpTooltip(QFrame)` popup across the entire app.  
- **Lazy Offline Topic Indexing (`OPT-1`):** Load and index the 25 offline help topics in `src/wrench/ui/help_topics.py` only when the user first presses `F1` or clicks `[Read Full Guide (F1) →]`.  
- **Allowlist-Validated `wrench://` URIs (`SEC-6`):** Validate every `wrench://open-setting/<key>` link against `SettingsRegistry.has_key(key)` and every `wrench://highlight-ui/<widget_id>` link against `REGISTERED_UI_WIDGET_IDS` before executing.

### Step 0 — Repo-state reconciliation

- Inspect `src/wrench/ui/main_window.py`, `src/wrench/ui/dialogs/settings_dialog.py`, and `src/wrench/storage/settings_registry.py`.

### Step 1 — Create `src/wrench/ui/help_topics.py` & Singleton `src/wrench/ui/widgets/rich_help_tooltip.py`

1. Create `src/wrench/ui/help_topics.py` defining `@dataclass(frozen=True) class HelpTopic(topic_id, title, category, short_summary, cli_equivalent, shortcut, markdown_body, related_setting_keys, highlight_widget_id)` and a lazy getter `get_help_topics() -> dict[str, HelpTopic]` covering all 25 core & v2 Git/Wrench concepts.  
2. Create `src/wrench/ui/widgets/rich_help_tooltip.py` implementing `RichHelpTooltipManager` with a `500ms` hover trigger timer (`help.tooltip_delay_ms`), a `150ms` cursor-grace timer so users can move the mouse into the popover to click `[Read Full Guide (F1) →]` or `[Switch to Compact Tooltips]`, and automatic fallback to native compact tooltips when `help.tooltip_mode == "compact_shortcut_only"`.  
- **Completion Gate:** `pytest tests/ui/test_rich_help_tooltip.py tests/unit/test_no_shortcuts_guard.py`

### Step 2 — Build `src/wrench/ui/dialogs/help_center_dialog.py` (`F1`) & `UIWidgetHighlighter`

- Create `HelpCenterDialog(QDialog)` bound to `F1` with live keyword search, category tree, offline Markdown renderer, and `SEC-6` allowlist-checked `anchorClicked` handler for `wrench://open-setting/<key>` and `wrench://highlight-ui/<widget_id>`.  
- **Completion Gate:** `pytest tests/ui/test_help_center_dialog.py tests/unit/test_no_shortcuts_guard.py`

### Forbidden Decisions for Lower-Tier Models

- DO NOT instantiate a separate `RichHelpTooltip` `QWidget` per button or row; always use the singleton `RichHelpTooltipManager`.  
- DO NOT pass any `QUrl` from `HelpCenterDialog` to `QDesktopServices.openUrl` or `subprocess` (`SEC-6`).

### Acceptance Check

- [ ] Hovering any control tagged with `attach_help_topic` displays the rich beginner card in `"beginner_rich"` mode, opens `HelpCenterDialog` at that exact topic on clicking `[Read Full Guide (F1) →]`, switches globally to compact tooltips in 1 click, and passes `test_no_shortcuts_guard.py`.

## VP-25 — Multi-Hosting Mirror Resolution Engine & Combined Mirror History DAG (`FR-3.10`, `FR-4.6`, `FR-4.7`, `DEC-8`)

**Why this position:** Unifies multi-remote/multi-forge workflows so repositories mirrored across GitHub, GitLab, Codeberg/Forgejo, Bitbucket, and SourceForge display a combined, de-duplicated commit history tree with instant drift detection and `< 0.5ms` cached mirror resolution. **Prerequisites:** `VP-9` and `VP-16` acceptance checks passed. **Mandatory UI Spec Reference:** MUST read and implement `ui-planning.md §4.2.5` (Combined Multi-Hosting Mirror DAG & Sync/Drift Pills), `§5.5 OPT-7` (5-Stage Mirror Resolution Pipeline), `§6.26` (`MirrorManagerDialog`), and `§8 Step 51`. **Mandatory Optimizations & Security Reminder for Lower-Tier Models (`DO NOT SKIP`):**

- **5-Stage Mirror Resolution (`OPT-7`):**  
  1. Pre-compile URL canonicalization regexes at module import time (`< 10µs` per URL).  
  2. Compute a 16-byte `hashlib.blake2b(digest_size=16)` over sorted `(remote_name, ref_name, oid)` tuples read in-process via `pygit2.Repository(repo_path).references`. If the digest matches `mirror_resolution_cache.ref_digest` in `wrench.db` and `age < mirrors.cache_ttl_seconds` (`300s`), return the cached `MirrorResolutionResult` in **`< 0.5ms` with zero subprocesses or network calls**.  
  3. Verify true mirror equivalence across remotes by comparing their cached root-commit OIDs (`pygit2` walk to initial root commit, cached permanently per `(repo_path, remote_name)` in `wrench.db`), never by naive repo-name string matching.  
  4. When probing remotes on network refresh, use `concurrent.futures.ThreadPoolExecutor(max_workers=4)` running `["git", "-C", repo_path, "ls-remote", "--heads", "--tags", "--refs", "--", remote_name]` with `env={"GIT_TERMINAL_PROMPT": "0"}` and `timeout=4`, paired with shared `httpx.Client(http2=True)` connection pools.  
  5. Maintain an in-memory per-host circuit breaker `_failed_mirror_hosts: dict[str, float]` (`120s` cooldown on timeout/network error) so an offline or VPN-gated mirror never blocks the UI or primary remote.  
- **Security Guard (`SEC-1` & `SEC-2`):** Validate every mirror URL through `security_sanitizer.validate_remote_url(url)` (`SEC-2`, blocking `ext::`, `fd::`, and unapproved loopback SSRF) and pass `"--"` before `remote_name` in `git ls-remote` and `git push` (`SEC-1`).

### Step 0 — Repo-state reconciliation

- Inspect `src/wrench/core/read_ops.py`, `src/wrench/core/write_ops.py`, `src/wrench/forge/registry.py`, and `src/wrench/ui/commit_graph/graph_widget.py`.

### Step 1 — Register `VP-25` settings & create `src/wrench/core/mirror_ops.py` and `src/wrench/forge/mirror_resolver.py`

1. In `src/wrench/storage/settings_registry.py`, register:  
   - `mirrors.unified_history.enabled` (`BOOL`, default `True`, category `"Remotes & LFS"`, label `"Show combined commit history from all hosting mirrors in Commit Graph"`, `help_topic_id="help.mirror_history"`)  
   - `mirrors.collapse_identical_ref_pills` (`BOOL`, default `True`, category `"Remotes & LFS"`, label `"Collapse mirror branch pills pointing to the same commit into a single pill"`, parent `"mirrors.unified_history.enabled"`)  
   - `mirrors.show_drift_warnings` (`BOOL`, default `True`, category `"Remotes & LFS"`, label `"Show warning badges when a mirror branch lags behind or diverges"`, parent `"mirrors.unified_history.enabled"`)  
   - `mirrors.aggregate_cross_forge_ci` (`BOOL`, default `True`, category `"Remotes & LFS"`, label `"Aggregate CI & PR status badges across all active mirror forges"`, parent `"mirrors.unified_history.enabled"`)  
   - `mirrors.push_all_mirrors_by_default` (`BOOL`, default `False`, category `"Remotes & LFS"`, label `"Push to all verified mirror remotes simultaneously on Push"`)  
   - `mirrors.cache_ttl_seconds` (`INT`, default `300`, min `30`, max `3600`, category `"Remotes & LFS"`, label `"Mirror resolution cache TTL in seconds"`)  
   - `mirrors.max_parallel_probes` (`INT`, default `4`, min `1`, max `8`, category `"Remotes & LFS"`, label `"Maximum parallel mirror ls-remote / API probes"`)  
   - `mirrors.probe_timeout_seconds` (`INT`, default `4`, min `1`, max `30`, category `"Remotes & LFS"`, label `"Per-mirror network probe timeout in seconds"`)  
2. Create SQLite table `mirror_resolution_cache` in `wrench.db`:

```sql
CREATE TABLE IF NOT EXISTS mirror_resolution_cache (
    repo_path TEXT NOT NULL,
    remote_name TEXT NOT NULL,
    canonical_host TEXT NOT NULL,
    canonical_slug TEXT NOT NULL,
    forge_provider TEXT,
    root_commit_oid TEXT NOT NULL,
    is_verified_mirror INTEGER NOT NULL DEFAULT 1,
    ref_digest TEXT NOT NULL,
    branch_sync_json TEXT NOT NULL,
    updated_at REAL NOT NULL,
    PRIMARY KEY (repo_path, remote_name)
);
```

3. Create `src/wrench/core/mirror_ops.py` & `src/wrench/forge/mirror_resolver.py` implementing:

```py
@dataclass(frozen=True)
class MirrorBranchDrift:
    branch_name: str
    primary_remote: str
    mirror_remote: str
    primary_oid: str
    mirror_oid: str | None
    ahead_count: int
    behind_count: int
    state: str  # "synced", "behind", "ahead", "diverged", "missing_on_mirror"


@dataclass(frozen=True)
class MirrorNodeGroup:
    commit_oid: str
    branch_name: str
    synced_remotes: tuple[tuple[str, str], ...]  # ((remote_name, provider_short_code), ...)
    drifted_remotes: tuple[MirrorBranchDrift, ...]


# Pre-compiled < 10us 11-Forge URL Canonicalizer (OPT-7 Stage 1)
CANONICAL_FORGE_PATTERNS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "github",
        "GH",
        re.compile(
            r"^(?:https://|ssh://git@|git@)github\.com[:/](?P<slug>[^/]+/[^/]+?)(?:\.git)?/?$", re.I
        ),
    ),
    (
        "gitlab",
        "GL",
        re.compile(r"^(?:https://|ssh://git@|git@)gitlab\.com[:/](?P<slug>.+?)(?:\.git)?/?$", re.I),
    ),
    (
        "codeberg",
        "CB",
        re.compile(
            r"^(?:https://|ssh://git@|git@)codeberg\.org[:/](?P<slug>[^/]+/[^/]+?)(?:\.git)?/?$",
            re.I,
        ),
    ),
    (
        "bitbucket",
        "BB",
        re.compile(
            r"^(?:https://[^@]*@?|ssh://git@|git@)bitbucket\.org[:/](?P<slug>[^/]+/[^/]+?)(?:\.git)?/?$",
            re.I,
        ),
    ),
    (
        "sourceforge",
        "SF",
        re.compile(
            r"^(?:https://|ssh://[^@]+@|git://)git\.code\.sf\.net/p/(?P<slug>[^/]+/[^/]+?)(?:\.git)?/?$",
            re.I,
        ),
    ),
    (
        "azure_repos",
        "AZ",
        re.compile(
            r"^(?:https://dev\.azure\.com/(?P<org>[^/]+)/(?P<proj>[^/]+)/_git/(?P<repo>[^/]+?)"
            r"|git@ssh\.dev\.azure\.com:v3/(?P<s_org>[^/]+)/(?P<s_proj>[^/]+)/(?P<s_repo>[^/]+?)"
            r"|https://(?P<v_org>[^.]+)\.visualstudio\.com/(?:DefaultCollection/)?(?P<v_proj>[^/]+)/_git/(?P<v_repo>[^/]+?))(?:\.git)?/?$",
            re.I,
        ),
    ),
    ("radicle", "RAD", re.compile(r"^rad://(?P<slug>z[1-9A-HJ-NP-Za-km-z]{20,60})(?:/.*)?$")),
    (
        "gerrit",
        "GR",
        re.compile(
            r"^(?:ssh://[^@]+@(?P<host>[^:/]+):29418/|https://(?P<h_host>[^/]+)/a/)(?P<slug>.+?)(?:\.git)?/?$",
            re.I,
        ),
    ),
    (
        "sourcehut",
        "SRHT",
        re.compile(
            r"^(?:https://|ssh://git@|git@)git\.sr\.ht[:/]~(?P<slug>[^/]+/[^/]+?)(?:\.git)?/?$",
            re.I,
        ),
    ),
    (
        "tangled",
        "TG",
        re.compile(
            r"^(?:https://|ssh://git@|git@)(?P<host>tangled\.(?:org|sh)|knot[^/]+)[:/]@?(?P<slug>[^/]+/[^/]+?)(?:\.git)?/?$",
            re.I,
        ),
    ),
)


def resolve_repository_mirrors(
    repo_path: str, force_network_probe: bool = False
) -> list[MirrorRemoteStatus]: ...
def build_combined_mirror_dag_walker(
    repo_path: str, include_mirrors: bool = True
) -> list[CommitNode]: ...
def group_mirror_refs_by_commit(repo_path: str) -> dict[str, list[MirrorNodeGroup]]: ...
def sync_mirror_branch(
    repo_path: str,
    source_ref: str,
    target_mirror_remote: str,
    branch_name: str,
    force_with_lease: bool = False,
) -> None: ...
def push_to_all_mirrors_parallel(
    repo_path: str, branch_name: str
) -> dict[str, tuple[bool, str]]: ...
```

- **Completion Gate:** `pytest tests/core/test_mirror_resolution_and_dag.py tests/unit/test_no_shortcuts_guard.py`

### Step 2 — Render Combined Mirror DAG Pills & Drift Badges in `CommitGraphWidget` & Build `MirrorManagerDialog`

1. In `src/wrench/ui/commit_graph/graph_widget.py` (`ui-planning.md §4.2.5`):  
   - Seed the commit graph query with `build_combined_mirror_dag_walker(repo_path, include_mirrors=settings.get_bool("mirrors.unified_history.enabled", repo_path))`.  
   - When `mirrors.collapse_identical_ref_pills` is `True` and `>= 2` mirror remotes point to the same commit OID for `<branch>`, draw a single `QPixmapCache`\-cached pill `[🌐 <branch> · GH · GL · CB ✓]`.  
   - When `mirrors.show_drift_warnings` is `True` and a mirror remote lags/diverges, draw an amber pill `[⚠ <provider>/<branch> ↓N]` with right-click action `Sync Mirror '<remote>/<branch>' Now`.  
   - When `mirrors.aggregate_cross_forge_ci` is `True`, merge CI status badges across all verified mirror forge adapters onto the commit row and Hover X-Ray card.  
2. Create `src/wrench/ui/dialogs/mirror_manager_dialog.py` (`MirrorManagerDialog`, `ui-planning.md §6.26`) with the Mirror Sync Matrix table, root-OID lineage verification badge, circuit-breaker indicator, `Sync Now` / `Push All Mirrors` buttons, and `CliCommandPreviewBar`.  
- **Completion Gate:** `pytest tests/ui/test_mirror_manager_ui.py tests/unit/test_no_shortcuts_guard.py`

### Forbidden Decisions for Lower-Tier Models

- DO NOT probe mirror remotes sequentially on the main GUI thread; always use `mirror_resolution_cache` (`< 0.5ms` `blake2b` digest hit) and dispatch network probes through `ThreadPoolExecutor(max_workers=4)` with the `120s` per-host circuit breaker.  
- DO NOT treat two remotes as mirrors merely because their repository names match; always verify that they share at least one root commit OID (`root_commit_oid`).

### Acceptance Check

- [ ] A repository with `origin` (GitHub), `gitlab` (GitLab), and `codeberg` (Codeberg) displays combined history in `CommitGraphWidget`, collapses synced refs into `[🌐 main · GH · GL · CB ✓]`, highlights lagging mirrors with `[⚠ CB/main ↓2]` and syncs them in 1 click, resolves cached mirror state in `< 0.5ms`, and disables cleanly when `mirrors.unified_history.enabled` is `False`.

## VP-26 — Extended Multi-Forge Suite: Codeberg, Azure Repos, Radicle, Gerrit, SourceHut & Tangled (`FR-6.5`–`6.10`, `DEC-10`)

**Why this position:** Expands Wrench's capability-based forge architecture (`src/wrench/forge/`) to 11 first-class platforms covering community FOSS hosting ([Codeberg / Forgejo API v1](https://forgejo.org/docs/latest/user/api/), [SourceHut sr.ht GraphQL & lists.sr.ht](https://docs.sourcehut.org/git.sr.ht/)), enterprise Git ([Azure Repos REST API v7.1](https://learn.microsoft.com/en-us/rest/api/azure/devops/git/pull-requests?view=azure-devops-rest-7.1)), patchset/change-review systems ([Gerrit Code Review refs/for/ & /a/changes/](https://gerrit-review.googlesource.com/Documentation/intro-user.html)), and next-generation decentralized protocols ([Radicle rad:// & Collaborative Objects](https://radicle.dev/guides/user/), [Tangled tangled.org ATProtocol Knots & Spindles](https://docs.tangled.org/single-page)). **Prerequisites:** `VP-9` and `VP-25` acceptance checks passed. **Mandatory UI Spec Reference:** MUST read and implement `ui-planning.md §4.2.5` (11-Forge Mirror Short Codes `GH`, `GL`, `CB`, `FG`, `BB`, `SF`, `AZ`, `RAD`, `GR`, `SRHT`, `TG`), `§6.18` (Gerrit/Azure voting bars & Radicle/SourceHut/Tangled review drawers), `§6.27` (`ForgeReviewPushDialog`), and `§8 Step 52`. **Mandatory Optimizations & Security Reminder for Lower-Tier Models (`DO NOT SKIP`):**

- **Zero-Impact Per-Forge Disable (`NFR-5`):** Every adapter MUST check `if not self.settings.get_bool("forge.enabled", repo_path) or not self.settings.get_bool(f"forge.{self.provider_key}.enabled", repo_path): return []` on the first line of every method.  
- **Gerrit Zero-Copy XSSI Prefix Slice:** Gerrit REST responses begin with a 5-byte XSSI protection prefix `)]}'\n`. Strip it via `memoryview(raw_bytes)[5:]` (when `raw_bytes.startswith(b")]}'")`) before passing to `json.loads()` rather than allocating a new decoded `str` copy.  
- **Radicle Local COB Ref Fast-Path (`< 1ms`):** For `rad://` repositories, read patch and issue Collaborative Objects (COBs) directly from local Git refs (`refs/namespaces/*/refs/rad/id` and `refs/patches/*`) via `pygit2` or `rad patch --json` / `radicle-httpd` (`127.0.0.1:8080`) without blocking on P2P network discovery; cache parsed COB summaries by `(repo_path, cob_oid)`.  
- **SourceHut Single-Roundtrip GraphQL Batching:** Combine repository metadata, active `todo.sr.ht` tickets, `lists.sr.ht` patchsets, and latest `builds.sr.ht` build statuses into a single GraphQL query (`POST https://git.sr.ht/query`) with cursor pagination.  
- **Tangled DID & Knot Resolution LRU Cache:** Cache ATProtocol handle-to-DID (`@user/repo` \-\> `did:plc:...`) and PDS/Knot endpoint lookups in SQLite (`tangled_knot_cache`, TTL `3600s`) so opening a Tangled repository never blocks on repeated DNS/XRPC identity resolution.  
- **Azure Repos Continuation-Token Pagination & ETag Caching:** Use `$top=50` and `x-ms-continuationtoken` headers on `dev.azure.com/{org}/{project}/_apis/git/repositories/{repo}/pullrequests?api-version=7.1` so large enterprise repos never fetch unbounded PR lists.  
- **Security Hardening (`SEC-1`–`SEC-3`):**  
  - Validate `rad://` URLs against `^rad://z[1-9A-HJ-NP-Za-km-z]{20,60}(/.*)?$` in `security_sanitizer.py` (`SEC-2`).  
  - Validate Gerrit push option values (`topic`, `r`, `cc`) against `^[A-Za-z0-9_.@-]+$` before constructing `HEAD:refs/for/{branch}%{opts}` so a crafted topic or reviewer string can never inject Git refspec flags (`SEC-1`).  
  - Redact Azure DevOps PATs, SourceHut `oauth2`/`personal` bearer tokens, Gerrit HTTP credentials, and ATProto session JWTs in `redact_secrets()` (`SEC-3`).

### Step 0 — Repo-state reconciliation

- Inspect `src/wrench/forge/capability.py`, `src/wrench/forge/registry.py`, `src/wrench/forge/mirror_resolver.py`, and `src/wrench/core/security_sanitizer.py`.

### Step 1 — Register `VP-26` settings, extend `ForgeCapabilities`, and implement the 6 Forge Adapters

1. In `src/wrench/storage/settings_registry.py`, register:

   - **Codeberg (`FR-6.5`):**  
     - `forge.codeberg.enabled` (`BOOL`, default `True`, category `"Forges & CI"`, label `"Enable Codeberg (codeberg.org) adapter & Woodpecker CI badges"`, parent `"forge.enabled"`)  
   - **Azure Repos (`FR-6.6`):**  
     - `forge.azure_repos.enabled` (`BOOL`, default `True`, category `"Forges & CI"`, label `"Enable Azure Repos (dev.azure.com / visualstudio.com) adapter"`, parent `"forge.enabled"`)  
     - `azure_repos.link_work_items.enabled` (`BOOL`, default `True`, category `"Forges & CI"`, label `"Enable Azure Boards #WorkItem autocomplete and PR work-item linking"`, parent `"forge.azure_repos.enabled"`)  
   - **Radicle (`FR-6.7`):**  
     - `forge.radicle.enabled` (`BOOL`, default `True`, category `"Forges & CI"`, label `"Enable Radicle P2P forge adapter (rad://, refs/patches & COBs)"`, parent `"forge.enabled"`)  
     - `radicle.httpd_base_url` (`STR`, default `"http://127.0.0.1:8080"`, category `"Forges & CI"`, label `"Local or seed radicle-httpd API URL"`, parent `"forge.radicle.enabled"`)  
     - `radicle.cli_binary_path` (`PATH`, default `"rad"`, category `"Forges & CI"`, label `"Path to rad CLI binary"`, parent `"forge.radicle.enabled"`)  
   - **Gerrit (`FR-6.8`):**  
     - `forge.gerrit.enabled` (`BOOL`, default `True`, category `"Forges & CI"`, label `"Enable Gerrit Code Review adapter (refs/for/ & Change-Id)"`, parent `"forge.enabled"`)  
     - `gerrit.auto_insert_change_id` (`BOOL`, default `True`, category `"Forges & CI"`, label `"Automatically generate/preserve Change-Id footer in Gerrit commits"`, parent `"forge.gerrit.enabled"`)  
     - `gerrit.default_push_options` (`STR`, default `""`, category `"Forges & CI"`, label `"Default Gerrit push options (e.g. wip,notify=OWNER)"`, parent `"forge.gerrit.enabled"`)  
   - **SourceHut (`FR-6.9`):**  
     - `forge.sourcehut.enabled` (`BOOL`, default `True`, category `"Forges & CI"`, label `"Enable SourceHut (sr.ht) GraphQL, Tickets, Builds & Lists adapter"`, parent `"forge.enabled"`)  
     - `sourcehut.instance_domain` (`STR`, default `"sr.ht"`, category `"Forges & CI"`, label `"SourceHut base domain (git.<domain>, todo.<domain>, lists.<domain>)"`, parent `"forge.sourcehut.enabled"`)  
     - `sourcehut.mailing_list_review.enabled` (`BOOL`, default `True`, category `"Forges & CI"`, label `"Enable lists.sr.ht patchset submission and review UI"`, parent `"forge.sourcehut.enabled"`)  
   - **Tangled (`FR-6.10`):**  
     - `forge.tangled.enabled` (`BOOL`, default `True`, category `"Forges & CI"`, label `"Enable Tangled (tangled.org) ATProtocol Knot & Spindle CI adapter"`, parent `"forge.enabled"`)  
     - `tangled.appview_url` (`STR`, default `"https://tangled.org"`, category `"Forges & CI"`, label `"Tangled AppView / XRPC base URL"`, parent `"forge.tangled.enabled"`)  
     - `tangled.spindle_ci.enabled` (`BOOL`, default `True`, category `"Forges & CI"`, label `"Show Tangled Spindle Nix CI pipeline badges and logs"`, parent `"forge.tangled.enabled"`)  
2. In `src/wrench/forge/capability.py`, add protocol interfaces for multi-paradigm review workflows:

```py
class SupportsMagicRefReviewPush(Protocol):
    def format_review_push_refspec(
        self, target_branch: str, topic: str = "", reviewers: list[str] = (), wip: bool = False
    ) -> str: ...
    def push_for_review(
        self,
        repo_path: str,
        remote_name: str,
        target_branch: str,
        title: str = "",
        description: str = "",
        topic: str = "",
        reviewers: list[str] = (),
        wip: bool = False,
    ) -> str: ...


class SupportsLabelVoting(Protocol):
    def submit_label_votes(
        self, repo_slug: str, change_or_pr_id: str, votes: dict[str, int], message: str = ""
    ) -> None: ...
```

3. Implement the 6 adapter modules under `src/wrench/forge/adapters/` and register them in `src/wrench/forge/registry.py` and `src/wrench/forge/mirror_resolver.py`:

   - `src/wrench/forge/adapters/codeberg.py` (`CodebergAdapter(ForgejoAdapter)`): binds `codeberg.org` (`short_code="CB"`), `/api/v1/repos/{owner}/{repo}/pulls`, `/issues`, and Woodpecker CI status checks.  
   - `src/wrench/forge/adapters/azure_repos.py` (`AzureReposAdapter`): parses `https://dev.azure.com/{org}/{project}/_git/{repo}`, `https://{org}.visualstudio.com/{project}/_git/{repo}`, and `git@ssh.dev.azure.com:v3/{org}/{project}/{repo}` (`short_code="AZ"`); implements PRs (`/pullrequests?api-version=7.1`), inline review threads (`/threads`), 5-state reviewer vote submission (`PUT .../reviewers/{id}` with `vote in (-10, -5, 0, 5, 10)`), Azure Pipelines statuses, and Azure Boards Work Item `#ID` lookup.  
   - `src/wrench/forge/adapters/radicle.py` (`RadicleAdapter`): parses `rad://<rid>` (`short_code="RAD"`); reads/writes Patch and Issue COBs via `radicle-httpd` (`/api/v1/projects/{rid}/patches`) and `rad patch --json` / `rad issue` CLI with `shell=False`; implements `push_for_review` pushing `HEAD:refs/patches` with `-o patch.message="{title}\n\n{description}"` (`git-remote-rad`), `checkout_patch(repo_path, patch_id)` (`rad patch checkout <patch_id>`), and `get_node_status()` (`rad node status --json`).  
   - `src/wrench/forge/adapters/gerrit.py` (`GerritAdapter`): detects Gerrit remotes (`short_code="GR"`), strips `)]}'\n` from `/a/changes/` JSON responses, implements `ensure_change_id_trailer(message: str, tree_oid: str, parent_oid: str, author: str, timestamp: int) -> str` (computing deterministic `Change-Id: I<sha1>` when missing and preserving existing `Change-Id` on amend), formats `HEAD:refs/for/{target_branch}%topic={topic},r={reviewer}` refspecs (`SEC-1` validated), fetches patchset revisions (`refs/changes/{shard}/{change_num}/{patchset}`), and submits `Code-Review` (`-2..+2`) / `Verified` (`-1..+1`) votes via `POST /a/changes/{id}/revisions/{rev}/review`.  
   - `src/wrench/forge/adapters/sourcehut.py` (`SourceHutAdapter`): parses `git.sr.ht/~{owner}/{repo}` (`short_code="SRHT"`), executes batched GraphQL queries against `https://git.sr.ht/query`, `https://todo.sr.ht/query`, `https://lists.sr.ht/query`, and `https://builds.sr.ht/query`, and integrates with `export_format_patches` / `apply_mailbox_patches` (`VP-23`) for `lists.sr.ht` patchset review.  
   - `src/wrench/forge/adapters/tangled.py` (`TangledAdapter`): parses `tangled.org/@{handle}/{repo}`, `tangled.sh/@{handle}/{repo}`, and custom Knot domains (`short_code="TG"`), resolves ATProtocol handles/DIDs with SQLite LRU caching (`tangled_knot_cache`), queries `sh.tangled.repo.pull` (including Jujutsu/Change-ID stacked PR rounds) and `sh.tangled.repo.issue`, and streams Nix **Spindle** CI logs (`sh.tangled.pipeline`).  
4. **Exact Deterministic Implementation Contracts for Each of the 6 New Adapters (Zero Guessing Allowed):**

   - **4.1 Codeberg Adapter (`src/wrench/forge/adapters/codeberg.py` — `FR-6.5`):**

```py
class CodebergAdapter(ForgejoAdapter):
    provider_key = "codeberg"
    short_code = "CB"
    default_api_base = "https://codeberg.org/api/v1"
    default_web_base = "https://codeberg.org"

    def get_ci_statuses(self, repo_slug: str, commit_sha: str) -> list[CIStatusItem]:
        # Short-circuit immediately if forge.enabled or forge.codeberg.enabled is False
        if not self.is_enabled():
            return []
        # Queries GET https://codeberg.org/api/v1/repos/{owner}/{repo}/commits/{sha}/statuses
        # Maps both Forgejo Actions and Woodpecker CI (ci.codeberg.org) contexts cleanly
        ...
```

   - **4.2 Azure Repos / Azure DevOps Adapter (`src/wrench/forge/adapters/azure_repos.py` — `FR-6.6`):**

```py
class AzureReposAdapter:
    provider_key = "azure_repos"
    short_code = "AZ"
    api_version = "7.1"

    # Reviewer vote integer mapping mandated by Azure DevOps REST API v7.1:
    VOTE_APPROVED = 10
    VOTE_APPROVED_WITH_SUGGESTIONS = 5
    VOTE_NO_VOTE = 0
    VOTE_WAITING_FOR_AUTHOR = -5
    VOTE_REJECTED = -10

    def _auth_headers(self, pat_token: str) -> dict[str, str]:
        # Azure DevOps PAT requires Basic base64(":<PAT>")
        b64 = base64.b64encode(f":{pat_token}".encode("utf-8")).decode("ascii")
        return {"Authorization": f"Basic {b64}", "Accept": "application/json"}

    def list_pull_requests(
        self, org: str, project: str, repo: str, status: str = "active"
    ) -> list[PullRequestItem]:
        # GET https://dev.azure.com/{org}/{project}/_apis/git/repositories/{repo}/pullrequests?searchCriteria.status={status}&$top=50&api-version=7.1
        ...

    def submit_reviewer_vote(
        self, org: str, project: str, repo: str, pr_id: int, reviewer_id: str, vote: int
    ) -> None:
        # PUT https://dev.azure.com/{org}/{project}/_apis/git/repositories/{repo}/pullRequests/{pr_id}/reviewers/{reviewer_id}?api-version=7.1
        # Body: {"vote": vote} where vote in (-10, -5, 0, 5, 10)
        ...

    def list_work_items_for_autocomplete(
        self, org: str, project: str, query_text: str
    ) -> list[IssueItem]:
        # POST https://dev.azure.com/{org}/{project}/_apis/wit/wiql?api-version=7.1
        # Batch-fetches top 50 recent Work Items (Bug, Task, User Story) into SQLite cached_issues for < 1ms #ID autocomplete
        ...
```

   - **4.3 Radicle Decentralized P2P Adapter (`src/wrench/forge/adapters/radicle.py` — `FR-6.7`):**

```py
class RadicleAdapter:
    provider_key = "radicle"
    short_code = "RAD"
    RID_PATTERN = re.compile(r"^rad://(?P<rid>z[1-9A-HJ-NP-Za-km-z]{20,60})(?:/.*)?$")

    def list_patches(self, repo_path: str, rid: str) -> list[PullRequestItem]:
        # Fast-path 1: Query local radicle-httpd (default http://127.0.0.1:8080/api/v1/projects/{rid}/patches)
        # Fast-path 2 (Offline P2P COB fallback): Run [rad_bin, "patch", "list", "--json"] with cwd=repo_path, shell=False
        # Parses signed Collaborative Object (COB) revisions, peer DID attestations, and merge state
        ...

    def push_for_review(
        self,
        repo_path: str,
        remote_name: str = "rad",
        target_branch: str = "main",
        title: str = "",
        description: str = "",
        topic: str = "",
        reviewers: list[str] = (),
        wip: bool = False,
    ) -> str:
        # SEC-1: Validate remote_name does not start with "-"
        # Pushes to Radicle's magic ref `refs/patches` using git push options so no interactive $EDITOR blocks the GUI:
        cmd = [
            "git",
            "-C",
            repo_path,
            "push",
            "-o",
            f"patch.message={title}",
            *(["-o", f"patch.message={description}"] if description else []),
            *(["-o", "patch.state=draft"] if wip else []),
            "--",
            remote_name,
            "HEAD:refs/patches",
        ]
        ...
```

   - **4.4 Gerrit Code Review Adapter (`src/wrench/forge/adapters/gerrit.py` — `FR-6.8`):**

```py
class GerritAdapter:
    provider_key = "gerrit"
    short_code = "GR"
    XSSI_PREFIX = b")]}'\n"
    CHANGE_ID_RE = re.compile(r"^Change-Id:\s*(I[0-9a-f]{40})\s*$", re.M)
    SAFE_OPT_RE = re.compile(r"^[A-Za-z0-9_.@-]+$")

    @staticmethod
    def parse_gerrit_json(raw_bytes: bytes) -> Any:
        # OPT-8 / Zero-copy slice: strip 5-byte Gerrit XSSI guard prefix without copying full buffer
        payload = (
            memoryview(raw_bytes)[5:] if raw_bytes.startswith(b")]}'") else memoryview(raw_bytes)
        )
        return json.loads(bytes(payload))

    @classmethod
    def ensure_change_id_trailer(
        cls, message: str, tree_oid: str, parent_oid: str, author: str, timestamp: int
    ) -> str:
        # CRITICAL RULE: If message already contains Change-Id: I<40-hex>, preserve it verbatim for Amend!
        if cls.CHANGE_ID_RE.search(message):
            return message
        seed = f"tree {tree_oid}\nparent {parent_oid}\nauthor {author} {timestamp}\n\n{message}".encode(
            "utf-8"
        )
        digest = hashlib.sha1(seed).hexdigest()
        return message.rstrip() + f"\n\nChange-Id: I{digest}\n"

    @classmethod
    def format_review_push_refspec(
        cls, target_branch: str, topic: str = "", reviewers: list[str] = (), wip: bool = False
    ) -> str:
        if not cls.SAFE_OPT_RE.match(target_branch):
            raise ValueError(f"Unsafe Gerrit target branch: {target_branch}")
        opts: list[str] = []
        if topic:
            if not cls.SAFE_OPT_RE.match(topic):
                raise ValueError(f"Unsafe Gerrit topic: {topic}")
            opts.append(f"topic={topic}")
        for rev in reviewers:
            if not cls.SAFE_OPT_RE.match(rev):
                raise ValueError(f"Unsafe Gerrit reviewer: {rev}")
            opts.append(f"r={rev}")
        if wip:
            opts.append("wip")
        suffix = ("%" + ",".join(opts)) if opts else ""
        return f"HEAD:refs/for/{target_branch}{suffix}"
```

   - **4.5 SourceHut (`sr.ht`) GraphQL & Mailing-List Adapter (`src/wrench/forge/adapters/sourcehut.py` — `FR-6.9`):**

```py
class SourceHutAdapter:
    provider_key = "sourcehut"
    short_code = "SRHT"

    # Single-roundtrip GraphQL query fetching repo metadata + recent build statuses in 1 HTTP call
    REPO_DASHBOARD_GQL = """
    query RepoDashboard($owner: String!, $name: String!) {
      user(username: $owner) {
        repository(name: $name) {
          id
          name
          description
          visibility
          head { name target }
        }
      }
    }
    """

    def execute_graphql(
        self, service: str, query: str, variables: dict[str, Any], token: str
    ) -> dict[str, Any]:
        # service in ("git", "todo", "lists", "builds") -> POST https://{service}.{instance_domain}/query
        # Uses Authorization: Bearer <API-2.0-PAT>
        ...
```

   - **4.6 Tangled (`tangled.org`) ATProtocol Adapter (`src/wrench/forge/adapters/tangled.py` — `FR-6.10`):**

```py
class TangledAdapter:
    provider_key = "tangled"
    short_code = "TG"
    LEXICON_PULL = "sh.tangled.repo.pull"
    LEXICON_ISSUE = "sh.tangled.repo.issue"
    LEXICON_PIPELINE = "sh.tangled.pipeline"

    def resolve_handle_and_knot(self, handle_or_did: str, repo_name: str) -> tuple[str, str]:
        # 1. Check SQLite LRU table `tangled_knot_cache(handle_or_did, repo_name)` (TTL 3600s)
        # 2. On cache miss, resolve handle -> DID via XRPC GET /xrpc/com.atproto.identity.resolveHandle
        #    and resolve the repository's hosting Knot server URL (e.g. knot1.tangled.sh or self-hosted knot)
        ...

    def list_pull_requests(self, handle_or_did: str, repo_name: str) -> list[PullRequestItem]:
        # Queries Tangled AppView / XRPC records for collection="sh.tangled.repo.pull"
        # Preserves round-based patch revisions and Jujutsu/Git Change-ID stack parent links
        ...

    def list_spindle_ci_runs(
        self, handle_or_did: str, repo_name: str, commit_sha: str
    ) -> list[CIStatusItem]:
        # Queries Spindle Nix CI pipeline status records (collection="sh.tangled.pipeline") when tangled.spindle_ci.enabled is True
        ...
```

- **Completion Gate:** `pytest tests/unit/forge/test_extended_forges_vp26.py tests/unit/test_no_shortcuts_guard.py`

### Step 2 — Build `src/wrench/ui/dialogs/forge_review_push_dialog.py` & Wire `ChangesTab`, `PRReviewOverlay`, and `CommitGraphWidget`

1. Create `src/wrench/ui/dialogs/forge_review_push_dialog.py` (`ForgeReviewPushDialog(QDialog)`, `ui-planning.md §6.27`) adapting its form controls to the active remote's forge capability:  
   - **Gerrit mode (`GR`):** Target branch combo, `Topic` input, `Reviewers` / `CC` pill completer, `WIP` checkbox, `Change-Id` verification badge, and `CliCommandPreviewBar` (`$ git push origin HEAD:refs/for/main%topic=...`).  
   - **Radicle mode (`RAD`):** Patch Title, Patch Description, Base branch, and `CliCommandPreviewBar` (`$ git push rad -o patch.message=... HEAD:refs/patches`).  
   - **SourceHut mode (`SRHT`):** Target mailing list (`~owner/devel@lists.sr.ht`), patch version prefix (`PATCH v2`), cover letter editor, and `Send Patch Series` action.  
   - **Tangled / Codeberg / Azure Repos mode (`TG`, `CB`, `AZ`):** Target branch, stacked PR / round selector, Azure Work Item link picker, and 1-click `Push & Create/Update PR`.  
2. In `src/wrench/ui/tabs/changes_tab.py`:  
   - Add the `[Change-Id: Auto ✓]` indicator pill (visible when a Gerrit remote is active and `gerrit.auto_insert_change_id` is `True`).  
   - Add `"Push for Review (Gerrit refs/for / Radicle Patch / SourceHut List)..."` to the Push split-button.  
3. In `src/wrench/ui/widgets/pr_review_overlay.py` (`§6.18`):  
   - Render the Gerrit `Code-Review (-2..+2)` / `Verified (-1..+1)` voting bar and `Patchset PS1..PSN` selector when viewing a Gerrit change, or the Azure Repos 5-state vote selector when viewing an Azure PR.  
4. In `src/wrench/ui/commit_graph/graph_widget.py` (`§4.2.5`):  
   - Support all 11 forge short codes (`GH`, `GL`, `CB`, `FG`, `BB`, `SF`, `AZ`, `RAD`, `GR`, `SRHT`, `TG`) in collapsed mirror pills (`[🌐 main · GH · CB · RAD · TG ✓]`).  
- **Completion Gate:** `pytest tests/ui/test_forge_review_push_ui.py tests/unit/test_no_shortcuts_guard.py`

### Forbidden Decisions for Lower-Tier Models

- DO NOT push directly to `refs/heads/<branch>` on a Gerrit remote when the user clicks `"Push for Review"`; always push to `refs/for/<branch>`.  
- DO NOT generate a brand-new `Change-Id` when amending a commit that already contains a `Change-Id: I...` line in its footer; always preserve the existing `Change-Id` so Gerrit updates the existing change with a new patchset instead of creating a duplicate change.  
- DO NOT allow unvalidated characters in Gerrit `%topic=` or `%r=` push options (`SEC-1`).

### Acceptance Check

- [ ] All 6 new platforms (`Codeberg`, `Azure Repos`, `Radicle`, `Gerrit`, `SourceHut`, `Tangled`) appear in `SettingsDialog -> Forges & CI` (`Ctrl+,`), can be individually toggled off with zero background/UI overhead, resolve cleanly in the 5-stage Mirror Resolver (`VP-25`), and pass `pytest tests/unit/forge/test_extended_forges_vp26.py tests/ui/test_forge_review_push_ui.py tests/unit/test_no_shortcuts_guard.py`.

## Master Sequential Checklist (`VP-0` – `VP-26`)

- [x] **VP-0.1:** Create `src/wrench/storage/settings_registry.py` with `SettingSpec`, SQLite tables (`global_settings`, `repo_settings_overrides`), and `DEFAULT_SETTING_SPECS` for all v1 features.  
- [x] **VP-0.2:** Wire all v1 modules (`inotify_watcher.py`, `forge/registry.py`, `snapshots.py`, `history_tab.py`, `changes_tab.py`) to obey `SettingsRegistry` with zero-overhead short-circuiting when disabled.  
- [x] **VP-0.3:** Build searchable, dynamic `SettingsDialog` (`Ctrl+,`) with per-repo overrides, `Minimalist Local-Only Mode` preset, and JSON import/export.  
- [x] **VP-0.4:** Implement Intent-Preserving Staging Resolver & Pre-Commit Hook Lifecycle Engine (`PartialStagingDialog`, `[MM]` composite badges, virtualenv binary discovery, and 1-click auto-stage formatter recovery).  
- [ ] **VP-1.1:** Register `VP-1` settings and implement `cherry_pick_commits`, `revert_commits`, `sequencer_action`, and `reset_branch` in `core`.  
- [ ] **VP-1.2:** Build `reset_dialog.py` visual file-impact preview, `UndoToastWidget`, and wire Cherry-Pick/Revert/Reset into `HistoryTab`.  
- [ ] **VP-1.3:** Implement True Undo Commit Engine (`inspect_head_for_undo` & `undo_last_commit` handling root commits via `git update-ref -d`, amended commits via `HEAD@{1}` restore, merge commits, and pushed commits safe-revert warning, plus automatic commit subject/description draft restoration into `ChangesTab` and 1-click Redo).  
- [x] **VP-2.1:** Register `VP-2` settings and implement `rebase_sequencer.py` and `rebase_editor_helper.py`.  
- [x] **VP-2.2:** Build drag-and-drop `interactive_rebase_dialog.py` and wire into `HistoryTab`.  
- [x] **VP-2.5.1:** Build tintable SVG Vector Icon Registry (`ui/icons.py`), 4-tier Catppuccin `QPalette` (`ui/theme.py`), 4-cell `ContextHeaderBar` + `GitTerminalDrawer`, `ZeroChangesLaunchpadWidget`, and 3-column neon `HistoryView` (`OPT-11`).  
- [x] **VP-2.6.1 (`VP-2.6a`):** Hide and disable `ChangesTab.select_all_cb` whenever `total_files == 0` or no repository is open (`FR-11.12`).  
- [x] **VP-2.6.2 (`VP-2.6a`):** Make `GitTerminalDrawer` and `ActivityLogBar.scrollback` drag-resizable via `QSplitter` (`workspace_console_splitter`), top `_DrawerResizeGrip`, and `[⤢ Maximize / ⤡ Restore]` button, persisting heights in `ui.terminal_drawer_height_px` and `ui.activity_log_height_px` (`FR-11.12`).  
- [x] **VP-2.6.3 (`VP-2.6a`):** Build Catppuccin `RepoSwitcherPopover` (`ui/widgets/repo_switcher_popover.py`) with instant filter, path/branch subtitles, proactive `repo_registry.sync_missing_flags` validation, live parent-directory missing-repo detection, and inline `[Locate…]` / `[Remove]` actions instead of silent skipping (`FR-1.19`).  
- [x] **VP-2.6.4 (`VP-2.6b`):** Implement Multi-Repository Concurrent Workspace (`RepoWorkspaceSession` manager in `MainWindow`), circular-bracket `(repo-name)` badges on every workspace tab (`Changes (wrench)`, `History (astryx)`, `Issue #14055 (astryx)`), and dedicated per-repo GitKraken-style `RepoLaunchpadTab` (`ui/tabs/repo_launchpad_tab.py`, `FR-1.20`).  
- [x] **VP-2.6.5 (`VP-2.6c`):** Implement `ProgressEvent` dataclass, phase-weighted `parse_git_progress_event` in `write_ops.py`, full `ProgressEvent` forwarding in `ui/workers.py`, and upgrade `BusyOperationDialog` (`ui/recovery/busy_dialog.py`) with real object/byte/rate telemetry and a collapsible `[▾ View Detailed Logs]` live stream dropdown (`FR-11.13`).  
- [x] **VP-2.6.6 (`VP-2.6c`):** Build `src/wrench/core/detailed_telemetry.py` and wire `--detailed` (`wrench-debug --detailed`) in `src/wrench/app.py` to trace every scheduled/started/completed/failed worker, Git CLI subprocess, `pygit2` read op, SQLite query, Forge HTTP call, watcher event, settings short-circuit, and caught/uncaught exception traceback (`FR-11.14`).  
- [x] **VP-2.6.7 (`VP-2.6d`):** Build `src/wrench/core/recovery/disaster_recovery.py` and the 6-Category Report-Page-Style `src/wrench/ui/recovery/disaster_recovery_dialog.py` (`Help -> 🚨 Help, I Messed Up Bad…`, `Ctrl+Shift+H`), implementing all 30 real-world disaster playbooks and the 4-stage `"Out-of-Standard"` Clean-Slate Re-Clone & Working-Tree File Transplant engine (`FR-11.15`).  
- [x] **VP-3.1:** Register `VP-3` settings and implement `worktrees.py`, path templates, cross-worktree cherry-pick, and Bare-Repo Worktree Hub mode.  
- [x] **VP-3.2:** Build `worktree_panel.py`, full-path hover tooltips, and named workspace sessions in `wrench.db`.  
- [ ] **VP-4.1:** Register `VP-4` settings and implement `submodules.py` (`list`, `init`, `sync`, `add`).  
- [ ] **VP-4.2:** Build `submodule_panel.py` with dirty badges and double-click-to-open-tab.  
- [ ] **VP-5.1:** Register `VP-5` settings and implement `commit_helpers.py` (`commit.template` loader and contributor scanner).  
- [ ] **VP-5.2:** Build `coauthor_input.py` pill completer and template selector in `ChangesTab`.  
- [ ] **VP-6.1:** Register `VP-6` settings and implement inline PR review comments, 1-click PR branch checkout, and CI log streaming in `forge`.  
- [ ] **VP-6.2:** Build `pr_review_overlay.py` and `CILogDrawer` in `ui`.  
- [ ] **VP-7.1:** Register `VP-7` settings and implement Issue CRUD \+ SQLite cache in `forge`.  
- [ ] **VP-7.2:** Extend the EXISTING `ui/tabs/issue_list_tab.py` (`IssueListTab`) and add `#` `issue_completer.py` in `ChangesTab`.  
- [x] **VP-8.1:** Register `VP-8` settings and implement `account_router.py` and `GIT_SSH_COMMAND` per-repo routing.  
- [x] **VP-8.2:** Build `account_rules_dialog.py` directory-prefix routing UI.  
- [x] **VP-8.3:** Build `setup_assistant.py` and `assisted_forge_setup_dialog.py` (`AssistedForgeSetupWizard`) for bulk unlinked remote detection, 1-click pre-scoped browser token-page launching across all forges, token verification, and batch repository linking (`FR-6.11`).  
- [ ] **VP-9.1:** Register `VP-9` settings and implement `sourceforge.py` adapter and `custom_forge_domains` routing.  
- [ ] **VP-9.2:** Add Custom Forge Domains & Plugin Inspector section to `SettingsDialog`.  
- [ ] **VP-10.1:** Register `VP-10` settings and implement `external_tools.py` and `diff_highlighter.py` (intra-line \+ `--color-moved`).  
- [ ] **VP-10.2:** Wire external diff/merge buttons, live diff highlighter toggles, and `ChordDispatcher` (`OPT-9`) into `ChangesTab`, `HistoryTab`, and `MainWindow`.  
- [ ] **VP-11.1:** Register `VP-11` settings and implement `reflog_ops.py`, pickaxe (`-S`/`-G`) commit search, and `op_log_entries` (`OPT-10` Op-Log Time Machine + `< 15 ms` `git merge-tree --write-tree` conflict prediction).  
- [ ] **VP-11.2:** Build `reflog_dialog.py` (class `ReflogDrawer`), `Ctrl+Alt+Z` / `Ctrl+Alt+Y` Op-Log undo/redo bindings, and expandable search filters in `HistoryTab`.  
- [ ] **VP-12.1:** Register `VP-12` settings and implement `lfs_ops.py` (`locks`, `lock`, `unlock`, `track`, `prune`).  
- [ ] **VP-12.2:** Build `lfs_locks_dialog.py` and LFS file lock badges in `ChangesTab`.  
- [ ] **VP-13.1:** Register `VP-13` settings and implement `tray_manager.py` (`QSystemTrayIcon` \+ close-to-tray toggle).  
- [ ] **VP-14.1:** Register `VP-14` settings and implement `SnapshotScheduler` in `snapshots.py`.  
- [ ] **VP-14.2:** Extend the EXISTING `ui/snapshots_panel/snapshots_panel.py` (`SnapshotsPanel`) with the scheduler status and restore browser (do NOT create `snapshots_dialog.py`).  
- [ ] **VP-15.1:** Register `VP-15` settings and implement `portal_secret.py` (XDG Secret Portal \+ ephemeral memory-only mode).  
- [ ] **VP-15.2:** Create and validate Linux packaging manifests (`PKGBUILD`, `debian/`, `wrench.spec`).  
- [x] **VP-16.1:** Register `VP-16` settings and implement `sparse_checkout.py` and partial clone (`--filter=blob:none`).  
- [x] **VP-16.2:** Implement adaptive `inotify` fallback, `CommitGraphWidget` lazy pagination, and `sparse_checkout_dialog.py`.  
- [ ] **VP-17.1:** Register `VP-17` settings and implement `hook_env.py` (login-shell `PATH` hydration \+ `core.hooksPath` discovery).  
- [ ] **VP-17.2:** Build `hook_output_drawer.py` and `--no-verify` bypass controls in `ChangesTab`.  
- [x] **VP-18.1:** Register `VP-18` settings and implement `signing_ops.py` (batch signature verification \+ GPG/SSH signing) and `signing_askpass.py`.  
- [x] **VP-18.2:** Render signature verification badges in `CommitGraphWidget` and Signing key picker in `SettingsDialog`.  
- [ ] **VP-19.1:** Register `VP-19` settings and implement `bisect_ops.py` (`start`, `mark`, `reset`, `run_script`).  
- [ ] **VP-19.2:** Build `bisect_banner.py` and `[GOOD]`/`[BAD]`/`[SKIP]` graph overlays.  
- [ ] **VP-20.1:** Register `VP-20` settings and implement `stacks.py` (`--update-refs`, squash-merge `--onto` recovery, hunk-to-commit fixup routing).  
- [ ] **VP-20.2:** Build `stack_panel.py`, hunk routing context menu, and Stacked PR synchronization.  
- [ ] **VP-21.1:** Register `VP-21` settings and implement `blame_ops.py` (`.git-blame-ignore-revs` \+ `git log -L` line history).  
- [ ] **VP-21.2:** Build `blame_viewer.py` and context-menu `"View Line History"` drawer.  
- [ ] **VP-22.1:** Register `VP-22` settings and implement `stash_ops.py` (`--staged`, `--keep-index`, explicit `refs/stash@{n}`, `--skip-worktree`).  
- [ ] **VP-22.2:** Build Stash split-button and `skip_worktree_panel.py` in `ChangesTab`.  
- [ ] **VP-22.3:** Implement `forge_conversation_cache`, `forge_mention_index`, and `ForgeAdapter` thread/comment/reply/reaction/commit-comment endpoints (`get_conversation_thread`, `post_comment`, `edit_comment`, `delete_comment`, `toggle_reaction`, `set_thread_resolved`, `submit_pr_review` + offline `git notes` commit comments).  
- [ ] **VP-22.4:** Build `conversation_timeline.py`, `mention_completer.py`, and `commit_conversation_tab.py`; wire in-page conversation thread into `IssueDetailTab`, dual Conversation/Diff modes + `[↗ Open Conversation in Separate Tab]` into `PRDetailTab`, and `[💬 Discussion (N) ↗]` new-tab launcher into `HistoryTab` (`CommitDetailPanel`, `FR-5.15`).  
- [ ] **VP-23.1:** Register `VP-23` settings and implement `git rerere` helpers, `format-patch`/`am`, and `custom_actions.py`.  
- [ ] **VP-23.2:** Build `command_palette.py` (`Ctrl+K`) and Custom Actions editor in `SettingsDialog`.  
- [ ] **VP-24.1:** Implement `help_topics.py` (25 offline topics) and singleton `rich_help_tooltip.py` (`§5.6`) with `150ms` hover grace timer and `UIWidgetHighlighter`.  
- [ ] **VP-24.2:** Build lazy-indexed `help_center_dialog.py` (`F1`, `§6.25`) with validated `wrench://open-setting` and `wrench://highlight-ui` action links.  
- [ ] **VP-25.1:** Register `VP-25` mirror settings and implement 5-stage `mirror_ops.py` \+ `mirror_resolver.py` (`blake2b` ref-digest cache `OPT-7`, root-OID fingerprinting, parallel `ls-remote`, and `120s` circuit breaker).  
- [ ] **VP-25.2:** Upgrade `CommitGraphWidget` (`§4.2.5`) with combined multi-mirror DAG walk, collapsed `[🌐 branch · GH · GL ✓]` pills, amber drift badges, and cross-forge CI aggregation.  
- [ ] **VP-25.3:** Build `mirror_manager_dialog.py` (`§6.26`) Mirror Sync Matrix and parallel `push_to_all_mirrors_parallel` orchestrator.  
- [ ] **VP-26.1:** Register `VP-26` settings (`forge.codeberg.enabled`, `forge.azure_repos.enabled`, `forge.radicle.enabled`, `forge.gerrit.enabled`, `forge.sourcehut.enabled`, `forge.tangled.enabled`, and sub-keys) and extend `security_sanitizer.py` (`rad://` RID & Gerrit push-option validation).  
- [ ] **VP-26.2:** Implement `codeberg.py`, `azure_repos.py` (REST v7.1 \+ 5-state votes \+ Work Items), `radicle.py` (`rad://`, `refs/patches`, signed COBs), `gerrit.py` (`/a/changes/` zero-copy XSSI slice, `refs/for/`, `Change-Id` hook, `-2..+2` label voting), `sourcehut.py` (`sr.ht` batched GraphQL \+ `lists.sr.ht` patches), and `tangled.py` (`atproto` Knots \+ Spindle Nix CI).  
- [ ] **VP-26.3:** Register all 11 forge short codes (`GH`, `GL`, `CB`, `FG`, `BB`, `SF`, `AZ`, `RAD`, `GR`, `SRHT`, `TG`) in `mirror_resolver.py` (`VP-25`) and `CommitGraphWidget` (`§4.2.5`).  
- [ ] **VP-26.4:** Build `forge_review_push_dialog.py` (`§6.27`), Gerrit `Change-Id` pill in `ChangesTab`, Radicle node status pill, and Gerrit/Azure voting controls in `PRReviewOverlayWidget` (`§6.18`).
