# Wrench

**Wrench** is a fast, native Linux desktop Git client built with Python and Qt (PySide6). It pairs the blazing-fast read performance of `pygit2`/libgit2 with the rock-solid fidelity of the system `git` CLI, wrapped in an elegant, tabbed user interface.

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL_v3-blue.svg)](LICENSE)
![Version: 0.7.0](https://img.shields.io/badge/Version-0.7.0-blue.svg)
![GitHub Repo stars](https://img.shields.io/github/stars/uzair777-dev/Wrench)
[![Python: 3.15](https://img.shields.io/badge/Python-3.15-blue.svg)](https://www.python.org/)
[![GUI: PySide6](https://img.shields.io/badge/GUI-PySide6%20%2F%20Qt%206-informational.svg)](https://www.qt.io/)
[![Tests: 1050 passed](https://img.shields.io/badge/Tests-1050%20passed-brightgreen.svg)](tests/)
![GitHub Actions Workflow Status](https://img.shields.io/github/actions/workflow/status/uzair777-dev/Wrench/ci.yml)

---

> [!WARNING]
>
> 1. **Linux-First Target:** Wrench currently targets Linux exclusively so I can nail rock-solid stability and native desktop integration on one platform first. Cross-platform support (macOS & Windows) is architected at the platform layer and scheduled for **v3**.
> 2. **Pre-v2 Status:** Wrench is great\* for personal workflows today, but is not recommended for production repositories until the full **v2 specification** and stability land.

---

## Why Wrench?

The open-source, Linux-native Git GUI with Sublime-class speed and undo that stays plain Git. Light and native to the platform.

### Built & Working Today

- **Hybrid Speed + 100% Real Git Fidelity:** In-process `pygit2` (`libgit2`) reads paired with real system `git` CLI writes—so your custom hooks, `.gitconfig` rules, and merge strategies behave identically to terminal Git.
- **Granular Staging & History Editing:** Whole-file, synthetic hunk, single-line, and intent-aware partial staging, a visual Interactive Rebase builder (`VP-2`), and an in-app 3-way merge resolver.
- **Git Worktrees & Workspace Sessions (`VP-3`):** Create, list, lock/unlock, prune, and switch linked worktrees with custom path templating, cross-worktree cherry-pick (`cherry_pick_to_worktree`), tab container containment with `SafeStackedWidget` event filtering preventing view bleeds, and named multi-tab workspace sessions stored in SQLite (`workspace_sessions`).
- **Multi-Repository Workspace & Per-Repo Launchpad (`VP-2.6b`):** Open multiple repositories side by side, switch context just by selecting a tab, and see circular-bracket `(repo-name)` badges on every tab. Each open repository gets its own dedicated `Launchpad (<repo>)` overview tab with live branch, sync, working-tree, forge, worktree and recent-commit status plus a 2×3 action grid.
- **Catastrophic Git Disaster Recovery (`VP-2.6d`):** `Help -> Help, I Messed Up Bad…` (`Ctrl+Shift+H`) opens a 6-category, 30-playbook forensic scanner with a 7-pass probe suite, compound rescue planner (up to 6 causal tiers), 4-level persona header, out-of-standard clean-slate re-clone and working-tree file transplant with atomic rollback, plus a background health-pulse status-bar pill.
- **Cryptographic Commit & Tag Signing (`VP-18`):** Asynchronous OpenPGP and SSH (`gpg.format = ssh`) commit and tag signature verification (`signing_ops.py`), graph and detail panel verification status badges (`Good`, `Bad`, `Untrusted`, `Expired`), and GUI passphrase askpass fallback bridge (`signing_askpass.py`).
- **Git-Native Safety (Zero Custom Metadata):** Automatic pre-operation rolling snapshots (`git stash create` + untracked working-tree `.tar.gz` archives), reflog recovery, and stale `index.lock` cleanup—all while leaving your repository 100% plain standard Git.
- **4-Host(gonna be multi-host) Forge Workflows Built In:** Native PRs, issues, in-app reviews, and CI status cards across **GitHub, GitLab, Forgejo/Gitea, and Bitbucket**—plus a FreeDesktop D-Bus Secret Service credential helper (`git-credential-wrench`).
- **Multi-Account Directory Routing & Assisted Multi-Forge Setup (`VP-8`):** Bind per-directory rules (`~/work/`, `/home/me/personal`) to a forge account, SSH key, and Git author identity—environment-only overrides so `.git/config` is never touched and the credential helper picks the routed account for HTTPS remotes. A three-panel `AssistedForgeSetupWizard` scans unlinked repositories, groups them by forge host, opens pre-scoped token pages (or GitHub OAuth Device Flow), verifies tokens for 12 provider groups, batch-links repositories, and can bind public SSH keys.
- **Monorepo & Minimalist Ready:** Partial clone + sparse checkout (`VP-16`), and a 13-category `SettingsRegistry` (`VP-0`) with a 1-click *Minimalist Local-Only Mode*.

### Active v2.0 Launch Roadmap (In Progress)

- **Op-Log Time Machine (`Ctrl+Alt+Z`) & Live Conflict Prediction:** Deterministic one-click undo/redo for Wrench operations and in-memory `git merge-tree --write-tree` pre-merge previews—staying 100% plain Git.
- **Keyboard-First Velocity:** Modal single-key chord engine (`j`/`k`/`s`/`u`/`c`) and `< 10 ms` Fuzzy Command Palette (`Ctrl+K`).
- **Essential Pro Workflows & Distribution:** Reproducible large-repo benchmarks on `git/git`, and self-contained Flatpak/AppImage bundles shipping a standalone Python 3.15 runtime.
- **Post-v2.0 Ecosystem (`v2.5+`):** Extended forge plugins (Codeberg, Azure, Radicle, Gerrit, SourceHut, Tangled, SourceForge) and the 5-Stage Multi-Mirror DAG.

---

## Key Features

- **Hybrid Git Core**: Fast in-memory status, diffs, and log traversal via `pygit2` (libgit2), combined with system `git` CLI execution for safe, conflict-aware write and staging operations.
- **Dynamic Tab Navigation**: Custom hybrid tab container supporting vertical (sidebar) and horizontal (top bar) modes, pinned non-closable Changes workspace, per-repo deduplication, and fast `Ctrl+1`..`Ctrl+9` keyboard switching.
- **Multi-Repository Directory Discovery (FR-1.12)**:
  - Bounded (depth $\le 3$) non-blocking background scanner (`discover_repos`) with cooperative cancellation and live progress counters.
  - Automatic branching from `_on_open_repo` when a picked folder is not a Git repo.
  - Interactive `DiscoverReposDialog` with Select All / Deselect All, tri-state selection, worktree `.git`-file detection, symlink cycle protection, and atomic batch registry import with missing-status recovery (`clear_missing`).
- **Python 3.15 Engine & Native Explicit Lazy Imports (PEP 810)**:
  - Primary runtime powered by Python 3.15 with PEP 810 native explicit lazy imports.
  - Native `lazy import <mod>` syntax deferring heavyweight startup modules (`secretstorage`, `platformdirs`, `httpx`, `watchdog`), eliminating cold-start latency.
  - Fully integrated with high-speed `uv` and `uvx` package management, offline test runners, and automated C-extension compilation.
- **Unified Changes Workspace**:
  - Borderless repository selector with auto-recovery for missing or relocated folders.
  - Interactive branch switcher (`🌿 main ▾` / `🔗 HEAD detached at {sha}`) with search filtering and uncommitted changes protection (`Stash & Switch`).
  - Unified changed files list with status badges (`M`, `A`, `D`, `R`, `?`, `⚠ C`), tri-state select-all checkbox, and context actions.
  - Commit box with forge account avatar, 72-character summary soft limit indicator, multi-line description, and one-click `--amend` pre-filling.
- **Granular & Partial Staging**: Whole-file staging, synthetic patch hunk-level staging, line-level staging with syntax highlighting, and `PartialStagingDialog` conflict-of-intent prompts for partially staged files (`MM`/`AM`).
- **Visual Topological Commit Graph & Responsive Viewport**:
  - Interactive Git DAG rendering branching, merging, and octopus merge topologies with smooth cubic Bézier curves.
  - Deterministic 10-color lane persistence with slot recycling algorithm preventing lane explosion.
  - Infinite scrolling cursor pagination (`performance.graph_page_size`), DPR `QPixmapCache` badges, background `git commit-graph write --reachable`, smooth per-pixel horizontal scrolling (`ScrollPerPixel`), and synchronized graph column scrollbar.
  - Integrated search, author filtering, and path filtering bar with 300ms debouncing.
  - Proportional High-DPI Splitter Layout with `[0, 3, 2]` stretch factors (`sidebar: 0`, `graph: 3`, `detail: 2`), 320px minimum dock width, and expanded column widths (`Branch: 250px`, `Graph: 160px`, `Date: 160px`) eliminating timestamp ellipsis truncation.
- **Git Worktrees UI & Lifecycle Manager (`VP-3`)**:
  - Dedicated `WorktreePanel` with live card list, path templating (`worktrees.path_template`), lock/unlock badges, branch conflict detection, prune, and cross-worktree cherry-pick (`cherry_pick_to_worktree`).
  - Tab container containment with `SafeStackedWidget` event filtering preventing background rogue shows from bleeding across inactive tabs.
  - Named multi-tab workspace session persistence across restarts (`workspace_sessions` in SQLite).
- **Cryptographic Commit & Tag Signing (`VP-18`)**:
  - Asynchronous GPG and SSH (`gpg.format = ssh`, `user.signingkey`) commit and tag signature verification (`signing_ops.py`).
  - Visual `SignatureBadge` in `CommitDetailPanel` (Verified, Unverified, Bad, Unsigned) with signer and key fingerprint details.
  - GUI passphrase askpass bridge (`signing_askpass.py`) for locked keyrings and agents without terminal prompts.
- **Monorepo Partial Clone & Cone Sparse-Checkout (`VP-16`)**:
  - `CloneDialog` supporting partial clone filters (`--filter=blob:none`, `--filter=tree:0`), `--sparse`, single-line middle-eliding destination readout, and live secret-redacted `CliCommandPreviewBar` footers (`SEC-2`/`SEC-3`).
  - `SparseCheckoutDialog` (`Repository -> Sparse-Checkout Directories...`) with lazy `QThreadPool` subdirectory tree expansion and watcher `suspend()/resume()` coordination.
  - Default 5,000-line / KB `DiffView` truncation cap with non-modal warning banner and 1-click full-diff reload.
- **Universal Preferences Center (`Ctrl+,`) & Live Propagation**:
  - Registry-driven interface with 126 preferences across 13 categories, two-row header with `Normal` (19 essential settings) / `Advanced` (all 126 settings) tier switching, instant `< 5 ms` search filtering, per-repository overrides, 150ms debounced auto-save with close-flush, bottom-right `Apply Changes` / `Apply Changes & Restart` confirmation button, 100-entry SQLite delta undo/redo, Minimalist Local-Only preset, and instant behavior application without restarts (with prompted restart for restart-flagged settings such as `ui.theme_mode`).
- **Visual Interactive Rebase (`VP-2`)**:
  - Right-click any commit in the History graph (`Interactive Rebase from Here…`) to drag-and-drop reorder commits, assign `pick` / `reword` / `edit` / `squash` / `fixup` / `drop` actions, edit reword/squash messages inline, toggle `--autostash` / `--autosquash`, inspect the live secret-redacted `CliCommandPreviewBar`, and run `git rebase -i` safely via a `0o600` `GIT_SEQUENCE_EDITOR` helper with pre-op snapshots.
- **Operation Feedback, Activity History & About Dialog (`Phase 4.6`)**:
  - Live `ActivityLogBar` dock (`Ctrl+``) above the status bar backed by a 200-item ring buffer auto-populated by background workers, rotating waiting lines on indeterminate tasks (`ui.humor_lines`), single-line clean-state quotes in`ChangesTab`, and`AboutDialog` with dynamic version and third-party notices.
- **Interactive 3-Way Merge Tool**:
  - Side-by-side "Ours" (Current Branch), "Base" (Common Ancestor), and "Theirs" (Incoming Branch) conflict resolution panes.
  - Block-level conflict acceptance (Take Ours, Take Theirs, Take Both, Manual Edit) with live merged output preview and automatic index staging.
- **Remotes & Synchronization**:
  - Background asynchronous `Fetch` (`Ctrl+Shift+F`), `Pull` (`Ctrl+Shift+L` with `--ff-only`), and `Push` (`Ctrl+Shift+U` with `--force-with-lease`; a branch's first push also sets its upstream, so ahead/behind tracking works right away).
  - Modal `BusyOperationDialog` with real-time percentage progress and cooperative cancellation (`threading.Event`).
  - Remotes manager dialog with reachability probing, add, edit, and deletion workflows.
  - **Granular Push Error Protection & Recovery**: Distinguishes non-fast-forward diverged branches, missing Actions scopes (`WorkflowScopeRequiredError`), Secret Scanning blocks (`GH007` with direct unblock URLs), Protected Branch rulesets (`GH006` with guided new-branch creation and checkout), Large File quota rejections (`GH001`), Signed Commit requirements (`GH008`), and 403 Permission Denied.
- **Native Git Credential Helper**:
  - Standalone executable `git-credential-wrench` implementing the Git credential helper protocol.
  - Seamless FreeDesktop Secret Service D-Bus integration (`secretstorage` / `keyring` abstraction) without storing plaintext passwords or tokens on disk.
  - Strict host disambiguation preventing credential leakage across multiple accounts on the same forge; directory-routed accounts (`WRENCH_REPO_PATH`, `VP-8`) take precedence over link and single-host fallbacks.
- **Multi-Account Routing & Assisted Forge Setup (`VP-8`)**:
  - **Directory-Prefix Routing (`AccountRulesDialog`):** Map folder prefixes (`~/work/`) to a forge account, SSH key, and Git author name/email. Rules are normalized (`~` expansion, longest-prefix boundary-safe matching) and cached in memory; a `Test Repository Path` box previews what a repo path resolves to.
  - **Env-Only Per-Repo Identity & SSH:** `write_ops._git_env(repo_path)` injects `GIT_AUTHOR_*`/`GIT_COMMITTER_*`, `GIT_SSH_COMMAND` (`IdentitiesOnly=yes`, quoted paths, `.pub` stripped for `ssh -i`), and `WRENCH_REPO_PATH` for each git invocation without modifying repository `.git/config`.
  - **Assisted Multi-Forge Setup Wizard (`AssistedForgeSetupWizard`):** Scans registered repos for unlinked remotes, groups them by provider/host with SSRF-safe probing of custom self-hosted hosts, offers pre-scoped token pages + GitHub Device Flow, verifies pasted tokens into the system keyring, batch-links checked repositories, and optionally binds discovered `.pub` SSH keys via exact-path routing rules.
  - **Provider Coverage:** Built-in adapters for GitHub, GitLab, Forgejo/Gitea (Codeberg maps to Forgejo), and Bitbucket; lightweight token verification for Azure Repos, SourceHut, Gerrit, SourceForge, and Tangled; Radicle uses `rad auth` + SSH guides. Full PR/issue adapters for the extended providers remain VP-9/VP-26.
- **Multi-Forge Integration (GitHub, GitLab, Forgejo/Gitea, Bitbucket Cloud)**:
  - **Assisted GitHub OAuth Setup (RFC 8628)**: Device Authorization Flow with in-browser authorization, customizable advanced scopes (`repo`, `workflow`, `user:email`, `read:org`), countdown timers, and in-place re-authorization.
  - **Auto-Aligned Local Identity**: Automatically synchronizes repository-local `user.name` and verified `user.email` from the linked forge account.
  - **Pull Requests Tab & Issues Tab**: Searchable and filterable table views with Stale-While-Revalidate (SWR 60s) caching, live active repository switching, and new PR creation.
  - **PR & Issue Detail Views**: Single-entity retrieval, inline CI/CD status cards, in-app review submissions (`Approve`, `Request Changes`, `Comment`), local branch checkout, and external browser navigation.
  - **Enterprise & Self-Hosted Support**: Custom CA bundle (PEM) file picker and explicit skip-TLS verification options.
- **Local-First Safety & Recovery**:
  - Non-destructive rolling snapshots (`git stash create` commit objects + `.tar.gz` untracked archives) before risky operations.
  - Automated stale `.git/index.lock` detection and recovery with a 5-second grace window.
  - Reflog exploration and one-click branch restoration.
  - Wrench Crash Handler & Session Preserver ensuring drafts and uncommitted work are never lost.
- **Real-Time File Monitoring**: Adaptive 3-tier filesystem watcher stepping down seamlessly from full worktree `inotify` (300ms debounce, atomic tempfile rename handling) -> `.git`-only metadata `inotify` on `ENOSPC`/`EMFILE` watch-limit pressure -> Qt-thread polling fallback.
- **Catppuccin Velvet Pastel Design System**: Native Latte (Light) and Mocha (Dark) pastel themes with luminance-based desktop detection and recursion-guarded palette propagation.

---

## Development Roadmap & Status

| Phase | Milestone | Status | Details |
| --- | --- | --- | --- |
| **Phase 1** | Core Local Git Engine & MVP UI | **Completed** | [`phase-1.md`](dev/planning/phase-1.md) |
| **Phase 1.5** | UI Shell Overhaul & Hybrid Tabs | **Completed** | [`phase-1.5.md`](dev/planning/phase-1.5.md) |
| **Phase 2** | Visual Commit Graph & 3-Way Merge Tool | **Completed** | [`phase-2.md`](dev/planning/phase-2.md) |
| **Phase 3** | Remote Operations, Push/Pull & Credential Helper | **Completed** | [`phase-3.md`](dev/planning/phase-3.md) |
| **Phase 4** | Multi-Forge Integration (GitHub, GitLab, Forgejo, Bitbucket) | **Completed** | [`phase-4.md`](dev/planning/phase-4.md) |
| **Phase 4.5** | Multi-Repository Directory Discovery & `uv` Tooling | **Completed** | [`phase-4.5.md`](dev/planning/phase-4.5.md) |
| **Phase 4.6** | Operation Feedback & Delight | **Completed** | [`phase-4.6.md`](dev/planning/phase-4.6.md) |
| **Phase 5 (Promoted)** | Self-Contained Linux Packaging (AppImage & Flatpak with Bundled Python 3.15 Runtime, `aur/wrench-bin`, `.deb`, `.rpm`) | Planned* | idk |
| **Phase 6** | Git LFS & Submodule Management | Planned* | idk |
| **Phase 7** | v1 Polish, Performance Benchmarks & Release | Planned* | idk |
| **Phase 8 (v2 `VP-0`–`VP-26`)** | **Stage 1:** Universal `SettingsRegistry`, Zero-Copy Diffs (`OPT-8`), Single-Key Vim Chord Engine (`OPT-9`), Interactive Rebase, GPG/SSH Signing, 100k-Commit 60 FPS Graph & Command Palette (`Ctrl+K`)<br>**Stage 2:** Stacked Branches (`--update-refs`), Live `< 15 ms` Conflict Prediction (`git merge-tree --write-tree`), & `Ctrl+Alt+Z` Op-Log Time Machine<br>**Stage 3–6:** Multi-Account Directory Routing & Assisted Forge Setup (`VP-8`), Wayland/XDG, Progressive Help, Blame Heatmap (`git log -L`), Bisect Wizard, 11-Forge Suite & 5-Stage Multi-Mirror DAG (`OPT-7`) | 🚧 In Progress (`VP-0`, `VP-2`, `VP-2.5`, `VP-2.6`, `VP-3`, `VP-8`, `VP-16`, `VP-18` Completed; [v2 Plan](dev/planning/v2-implementation-plan.md)) | Working something out |

---

## Quickstart & Development

### 1. Modern Package Management (`uv` & `uvx`) & Python 3.15

Wrench utilizes `uv` and `uvx` for fast, reproducible dependency resolution, sub-second virtual environment management, and ephemeral tool execution under Python 3.15:

```bash
# Clone the repository
git clone https://github.com/uzair777-dev/Wrench.git
cd Wrench

# All-in-one bootstrap script (handles Python 3.15, uv, and C-extension compilation):
./init-dev.sh

# Or activate into your terminal:
source init-dev.sh
```

#### Manual Virtual Environment Creation (Python 3.15)

```bash
# Provision Python 3.15 virtual environment with uv
uv venv .venv --python 3.15
source .venv/bin/activate

# Install dependencies (C_INCLUDE_PATH / LIBRARY_PATH are automatically configured by init-dev.sh)
uv pip install -e ".[dev]"
```

For complete details on building native C extensions (`pygit2`, `cffi`) and dynamic linker configuration, see **[dev/planning/python-315-migration.md](dev/planning/python-315-migration.md)**.

### 2. Available Developer Commands

All developer binaries in `bin/` leverage `uv run --no-sync` for fast, offline execution:

| Command | Action | Direct Path Alternative |
| --- | --- | --- |
| `wrench-run` | Launch the Wrench desktop application | `./bin/wrench-run` |
| `wrench-debug` | Launch with verbose `--debug` structured logging (`--detailed` enables full-system telemetry, `--trace-file <path>` writes JSONL events) | `./bin/wrench-debug` |
| `wrench-test` | Run the complete pytest test suite via `uv run` | `./bin/wrench-test` |
| `wrench-lint` | Run Ruff linter and Black formatting checks via `uv run` | `./bin/wrench-lint` |
| `wrench-format` | Automatically fix and format code with Ruff/Black via `uv run` | `./bin/wrench-format` |
| `wrench-ci-check` | Run all linters, formatters, and unit tests in one step | `./bin/wrench-ci-check` |

---

## Architecture & Tech Stack

- **GUI Framework:** PySide6 (Qt 6.8+ / Qt 6.12 via Python Stable ABI `abi3`)
- **Git Engine:** `pygit2` (C libgit2 bindings) + System `git` CLI
- **Tooling & Package Management:** `uv` & `uvx` 0.13+ (sub-second dependency resolution)
- **Runtime & Optimization:** Python 3.15.0 primary runtime (PEP 810 native `lazy import` support, `requires-python = ">=3.15"`)
- **HTTP Client:** `httpx` (HTTP/1.1 & HTTP/2 with custom TLS trust anchors, lazily imported)
- **Credential Storage:** `secretstorage` (FreeDesktop Secret Service D-Bus specification, lazily imported)
- **Local Storage:** SQLite (`~/.local/share/wrench/wrench.db` via `platformdirs`, lazily imported)
- **Filesystem Watcher:** `watchdog` (3-tier Inotify -> `.git`-only -> polling fallback) with Qt debounce event pipeline
- **Testing:** `pytest`, `pytest-qt` (1050 passed tests across unit, integration, and UI suites)

For an in-depth exploration of data flows, concurrency models, and database schemas, see **[ARCHITECTURE.md](ARCHITECTURE.md)**.

---

## Documentation

- **[ARCHITECTURE.md](ARCHITECTURE.md)**: Architectural design principles, data flow, and directory structure.
- **[dev/planning/python-315-migration.md](dev/planning/python-315-migration.md)**: Python 3.15 migration guide, PEP 810 lazy imports, and C-extension compilation.
- **[dev/planning/ui-planning.md](dev/planning/ui-planning.md)**: Comprehensive UI layout, wireframes, and secondary surface specifications.
- **[dev/planning/implementation-plan.md](dev/planning/implementation-plan.md)**: Phased master checklist and technical implementation plan.
- **[dev/planning/srs.md](dev/planning/srs.md)**: Software Requirements Specification (FR-1 through FR-11).
- **[dev/planning/phase-1.md](dev/planning/phase-1.md)**: Phase 1 completion summary (Core engine & MVP).
- **[dev/planning/phase-1.5.md](dev/planning/phase-1.5.md)**: Phase 1.5 UI overhaul completion summary (Shell & tabs).
- **[dev/planning/phase-2.md](dev/planning/phase-2.md)**: Phase 2 completion summary (DAG commit graph & 3-way merge tool).
- **[dev/planning/phase-3.md](dev/planning/phase-3.md)**: Phase 3 completion summary (Remotes, sync & credential helper).
- **[dev/planning/phase-4.md](dev/planning/phase-4.md)**: Phase 4 completion summary (Multi-forge integration layer).
- **[dev/planning/phase-4.1.md](dev/planning/phase-4.1.md)**: Phase 4.1 completion summary (Credential-aware clone & open-time link resolution).
- **[dev/planning/phase-4.2.md](dev/planning/phase-4.2.md)**: Phase 4.2 completion summary (Repository switching UX, lazy tabs, loading states & auto-fetch).
- **[dev/planning/phase-4.3.md](dev/planning/phase-4.3.md)**: Phase 4.3 completion summary (Theming consistency & modular settings dialog).
- **[dev/planning/phase-4.4.md](dev/planning/phase-4.4.md)**: Phase 4.4 completion summary (Forge avatars & `FR-5.14`).
- **[dev/planning/phase-4.5.md](dev/planning/phase-4.5.md)**: Phase 4.5 completion summary (Multi-repository directory discovery, uv tooling & Python 3.15 migration).
- **[dev/planning/phase-4.6.md](dev/planning/phase-4.6.md)**: Phase 4.6 completion summary (Operation feedback, live activity dock, quote banks & About dialog).
- **[dev/README.md](dev/README.md)**: Guide to planning materials and generated symbol maps (`dev/REPO_MAP.md`, `dev/REPO_MAP_CORE.md`).
- **[dev/planning/v2-implementation-plan.md](dev/planning/v2-implementation-plan.md)**: v2 deferred roadmap and backlog specifications.

---

## License

GNU Affero General Public License v3.0 ([LICENSE](LICENSE)).
