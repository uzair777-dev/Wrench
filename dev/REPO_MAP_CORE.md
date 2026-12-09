# Wrench Auto-Generated Core API Symbol Map (`dev/REPO_MAP_CORE.md`)

> Generated from `src/wrench/` at git HEAD `989d09d` by
> `scripts/generate_repo_map.py`. Treat every dataclass field, `Signal`,
> `SettingsRegistry` key, and signature below as live ground truth.

---

## 1. Registered `SettingsRegistry` Keys (Do Not Duplicate)

- **Blame & Search:** `blame.enabled` (`True`), `search.pickaxe.enabled` (`True`)
- **Branches & Stacks:** `reset.show_visual_preview_dialog` (`True`), `rebase.interactive_ui.enabled` (`True`), `rebase.autostash` (`True`), `rebase.autosquash` (`True`), `rebase.conflict_prediction_enabled` (`True`), `stacks.enabled` (`True`)
- **Commit Graph:** `graph.show_lanes` (`True`), `graph.lane_width_px` (`16`), `graph.row_height_px` (`28`), `graph.date_format` (`'relative'`), `graph.show_avatars` (`True`), `graph.sort_order` (`'topo'`), `graph.cherry_pick_revert.enabled` (`True`), `graph.cherry_pick_revert.default_no_commit` (`False`), `graph.cherry_pick_revert.record_origin_x` (`True`), `graph.include_remote_branches` (`True`), `graph.show_wip_row` (`True`)
- **Custom Actions & Shortcuts:** `shortcuts.vim_mode_enabled` (`False`), `custom_actions.enabled` (`True`)
- **Diff & Merge:** `diff.context_lines` (`3`), `diff.ignore_whitespace_mode` (`'none'`), `merge.default_strategy` (`'merge'`), `merge.builtin_3way_tool.enabled` (`True`)
- **Forges & CI:** `forge.enabled` (`True`), `forge.github.enabled` (`True`), `forge.gitlab.enabled` (`True`), `forge.forgejo.enabled` (`True`), `forge.bitbucket.enabled` (`True`), `forge.ci_badges.enabled` (`True`), `forge.poll_interval_seconds` (`120`), `forge.allow_third_party_entrypoint_plugins` (`True`), `forge.conversation_threads_enabled` (`True`), `forge.commit_conversations_enabled` (`True`), `forge.review_comments_enabled` (`True`), `forge.reactions_enabled` (`True`), `forge.comment_edit_delete_enabled` (`True`), `forge.mention_autocomplete_enabled` (`True`), `forge.commit_mention_autocomplete` (`True`), `forge.cross_reference_links_enabled` (`True`), `forge.pr_inline_comments.enabled` (`True`), `forge.ci_log_streaming.enabled` (`True`)
- **General & UI:** `ui.theme_mode` (`'system'`), `ui.font_size_pt` (`10`), `ui.confirm_destructive_actions` (`True`), `ui.avatars_gravatar` (`False`), `ui.session_state` (`True`), `ui.humor_lines` (`True`), `ui.activity_dock.max_lines` (`500`), `ui.show_cli_preview_in_dialogs` (`True`), `workspace.restore_session_on_startup` (`True`), `ui.settings_view_mode` (`'normal'`), `repo.recent_max_count` (`20`), `repo.auto_discovery.enabled` (`True`), `help.tooltip_mode` (`'beginner_rich'`), `help.tooltip_delay_ms` (`500`), `workspace.named_sessions.enabled` (`True`), `ui.history_three_column_layout` (`True`), `ui.show_context_header_bar` (`True`), `ui.show_empty_state_launchpad` (`True`), `ui.terminal_drawer_height_px` (`168`), `ui.activity_log_height_px` (`160`), `ui.undo_toast.enabled` (`True`), `ui.undo_toast.duration_ms` (`8000`), `ui.tabs_show_repo_name_mode` (`'always'`), `ui.multi_repo_workspace.enabled` (`True`)
- **Hooks & Signing:** `hooks.enabled` (`True`), `signing.enabled` (`False`), `signing.format` (`'auto'`), `signing.key_id_or_path` (`''`), `signing.sign_commits_by_default` (`True`), `signing.sign_tags_by_default` (`True`), `signing.gui_askpass_fallback.enabled` (`True`), `signing.verify_badges_in_graph.enabled` (`True`)
- **Remotes & LFS:** `remote.auto_fetch.enabled` (`True`), `remote.auto_fetch.interval_seconds` (`180`), `remote.pull_default_mode` (`'ff-only'`), `remote.force_push_mode` (`'force-with-lease'`), `remote.prune_on_fetch` (`True`), `lfs.enabled` (`True`), `clone.default_filter_mode` (`'none'`)
- **Safety & Backups:** `safety.commit_partially_staged_mode` (`'prompt'`), `safety.auto_stage_hook_modifications` (`True`), `safety.precommit_tool_search_paths` (`True`), `safety.pre_op_snapshot.enabled` (`True`), `safety.scheduled_backups.enabled` (`False`), `safety.op_log_undo_enabled` (`True`), `stash.ui.enabled` (`True`), `stash.confirm_before_drop` (`True`), `desktop.system_tray.enabled` (`True`), `safety.op_log_restore_fidelity` (`'ref_only'`), `reflog.inspector_ui.enabled` (`True`), `reflog.max_entries` (`250`)
- **Staging & Commits:** `staging.line_staging.enabled` (`True`), `commit.subject_max_length_guide` (`50`), `commit.body_wrap_column` (`72`), `commit.auto_stage_all_if_empty` (`False`), `commit.undo_button.enabled` (`True`)
- **Watcher & Performance:** `watcher.inotify.enabled` (`True`), `watcher.debounce_ms` (`300`), `watcher.refresh_on_window_focus` (`True`), `watcher.lock_recovery_prompt.enabled` (`True`), `performance.worker_thread_count` (`4`), `performance.max_diff_file_size_kb` (`2048`), `watcher.monorepo_adaptive_fallback.enabled` (`True`), `performance.graph_page_size` (`500`), `maintenance.auto_commit_graph.enabled` (`True`), `performance.async_diff_loading.enabled` (`True`), `performance.diff_switch_coalesce_ms` (`35`), `performance.ref_metadata_cache.enabled` (`True`), `performance.activity_log_batch_flush.enabled` (`True`)
- **Worktrees & Submodules:** `worktrees.enabled` (`True`), `worktrees.bare_hub.enabled` (`True`), `worktrees.path_template` (`'../{repo_name}-{branch_slug}'`), `worktrees.cross_cherry_pick.enabled` (`True`), `submodules.enabled` (`True`), `submodules.auto_init` (`True`), `monorepo.sparse_checkout_ui.enabled` (`True`)

---

## 2. Public Modules, Dataclasses, Signals & Signatures

### `src/wrench/core/backup.py` (21 lines)
- `def create_backup(repo_path: Path, output_path: Path) -> None` (L10)
- `def restore_backup(bundle_path: Path, dest_path: Path) -> None` (L16)

### `src/wrench/core/bundles.py` (92 lines)
- `def create_bundle(repo, output_path: Path | str, revs: list[str] | None = None) -> Path` (L12)
- `def verify_bundle(bundle_path: Path | str, repo = None) -> bool` (L29)
- `def unbundle(repo, bundle_path: Path | str) -> list[str]` (L40)
- `def get_bundle_info(bundle_path: Path | str, repo = None) -> BundleInfo` (L55)

### `src/wrench/core/crash_handler.py` (139 lines)
- `def set_active_window(window: Any) -> None` (L22)
- `def save_emergency_session(error: Exception | str, tb_str: str, repo_path: str | None = None) -> Path` (L28)
- `def install_crash_handler(window: Any = None) -> None` (L131)

### `src/wrench/core/discovery.py` (73 lines)
- `def discover_repos(root: Path | str, *, max_depth: int = 3, cancel_event: threading.Event | None = None, on_progress: Callable[[int], None] | None = None) -> list[Path]` (L20)

### `src/wrench/core/engine.py` (2333 lines)
- `@dataclass class FileChange` (L59)
  - **Fields:** `path: str; change_type: str; old_path: str | None = None; is_partially_staged: bool = False`
  - `status_code(self) -> str`
- `@dataclass class FileStatusInfo` (L72)
  - **Fields:** `path: str; staged_code: str; unstaged_code: str; is_partially_staged: bool; is_untracked: bool = False; staged_hunks_count: int = 0; unstaged_hunks_count: int = 0`
  - `composite_badge(self) -> str`
- `@dataclass class RepoStatus` (L92)
  - **Fields:** `staged: list[FileChange]; unstaged: list[FileChange]; untracked: list[str]; current_branch: str | None; is_detached: bool; ahead: int; behind: int; has_conflicts: bool; detached_head_sha: str | None = None; head_sha: str | None = None; merge_in_progress: bool = False; rebase_in_progress: bool = False; partially_staged: list[FileChange] = field(default_factory=list); is_bare: bool = False; is_bare_hub: bool = False`
  - `branch_name(self) -> str | None`
  - `is_detached_head(self) -> bool`
  - `partially_staged_paths(self) -> set[str]`
- `@dataclass class FileStat` (L123)
  - **Fields:** `path: str; change_type: str; additions: int; deletions: int`
- `@dataclass class RefLabel` (L133)
  - **Fields:** `name: str; kind: str`
- `@dataclass class Commit` (L141)
  - **Fields:** `sha: str; message: str; author_name: str; author_email: str; author_date: str; parent_shas: list[str]; refs: list[RefName] = field(default_factory=list)`
  - `author(self) -> str`
  - `hex(self) -> str`
- `@dataclass class BlameLine` (L160)
  - **Fields:** `line_no: int; commit_sha: str; author: str; line_content: str`
- `@dataclass class DiffLine` (L168)
  - **Fields:** `content: str; origin: str; old_lineno: int | None; new_lineno: int | None`
- `@dataclass class Hunk` (L176)
  - **Fields:** `id: str; old_start: int; old_count: int; new_start: int; new_count: int; lines: list[DiffLine]`
- `@dataclass class Diff` (L186)
  - **Fields:** `path: str; is_binary: bool; hunks: list[Hunk]; is_truncated: bool = False; total_lines: int = 0; truncated_reason: str | None = None`
- `@dataclass class MergeResult` (L196)
  - **Fields:** `status: str; commit_sha: str | None = None; conflicted_files: list[str] = field(default_factory=list)`
- `@dataclass class RebaseResult` (L203)
  - **Fields:** `status: str; conflicted_files: list[str] = field(default_factory=list)`
- `@dataclass class Remote` (L209)
  - **Fields:** `name: str; url: str`
- `@dataclass class ReflogEntry` (L215)
  - **Fields:** `sha: str; message: str; timestamp: str`
- `@dataclass class Submodule` (L222)
  - **Fields:** `path: str; url: str; initialized: bool`
- `@dataclass class SubmoduleStatus` (L229)
  - **Fields:** `path: str; current_commit: str; is_dirty: bool`
- `@dataclass class LogFilter` (L236)
  - **Fields:** `author: str | None = None; message_substring: str | None = None; date_from: str | None = None; date_to: str | None = None; path: str | None = None`
- `@dataclass class CloneResult` (L245)
  - **Fields:** `path: Path`
- `@dataclass class RemoteInfo` (L252)
  - **Fields:** `name: str; url: str; last_fetch_at: str | None = None; is_reachable: bool | None = None`
  - `fetch_url(self) -> str`
- `class RepoHandle` (L265)
  - `__init__(self, pygit2_repo: pygit2.Repository | str | Path, path: Path | str | None = None)`
  - `reload(self) -> None`
- `def init_repo(path: Path | str) -> RepoHandle` (L349)
- `def clone_repo(url: str, dest: Path | str, *, progress_cb = None, cancel_event = None, branch: str | None = None, recursive: bool = False, filter_spec: str | None = None, sparse: bool = False) -> CloneResult` (L355)
- `def open_repo(path: Path | str, *, configure_credentials: bool = True) -> RepoHandle` (L382)
- `def get_status(repo: RepoHandle) -> RepoStatus` (L425)
- `def get_diff(repo: RepoHandle, path: str, *, staged: bool, max_lines: int | None = None, max_bytes: int | None = None) -> Diff` (L429)
- `def get_log(repo: RepoHandle, filter: LogFilter | None = None, *, limit: int = 100, offset: int = 0, all_refs: bool = False) -> list[Commit]` (L446)
- `def get_log_page(repo: RepoHandle, filter: LogFilter | None = None, *, limit: int = 500, cursor_sha: str | None = None, all_refs: bool = False) -> LogPage` (L457)
- `def iter_commits(repo: RepoHandle, *, all_refs: bool = False)` (L474)
- `def get_commit_diff(repo: RepoHandle, sha: str, path: str | None = None, *, max_lines: int | None = None, max_bytes: int | None = None) -> Diff` (L478)
- `def get_commit_file_stats(repo: RepoHandle, sha: str) -> list[FileStat]` (L495)
- `def get_ref_labels(repo: RepoHandle) -> dict[str, list[RefLabel]]` (L499)
- `def get_repo_refs_signature(repo: RepoHandle) -> tuple[str, bool, bool, str, str, str] | None` (L503)
- `def blame(repo: RepoHandle, path: str) -> list[BlameLine]` (L509)
- `def stage_file(repo: RepoHandle, path: str) -> None` (L513)
- `def unstage_file(repo: RepoHandle, path: str) -> None` (L542)
- `def stage_hunk(repo: RepoHandle, path: str, hunk_id: str) -> None` (L567)
- `def stage_lines(repo: RepoHandle, path: str, line_numbers: list[int]) -> None` (L586)
- `def commit(repo: RepoHandle, message: str, *, amend: bool = False, conn: sqlite3.Connection | None = None) -> str` (L670)
- `def list_branches(repo: RepoHandle, *, local: bool | None = None, remote: bool | None = None, include_remote: bool = False) -> list[str]` (L721)
- `def create_branch(repo: RepoHandle, name: str, *, from_ref: str = 'HEAD') -> None` (L754)
- `def switch_branch(repo: RepoHandle, name: str) -> None` (L758)
- `def delete_branch(repo: RepoHandle, name: str, *, force: bool = False) -> None` (L763)
- `def rename_branch(repo: RepoHandle, old: str, new: str) -> None` (L770)
- `def discard_file(repo: RepoHandle, path: str) -> None` (L774)
- `def stash_create(repo: RepoHandle, message: str | None = None) -> str` (L780)
- `def stash_pop(repo: RepoHandle, stash_id: str | int = 0) -> None` (L786)
- `def stash_apply(repo: RepoHandle, stash_id: str) -> None` (L791)
- `def stash_drop(repo: RepoHandle, stash_id: str) -> None` (L796)
- `def check_identity(repo_or_path: RepoHandle | Path | str) -> tuple[str, str]` (L800)
- `def set_identity(repo_or_path: RepoHandle | Path | str, name: str, email: str) -> None` (L805)
- `def get_reflog(repo: RepoHandle) -> list[ReflogEntry]` (L810)
- `def restore_to_ref(repo: RepoHandle, sha: str) -> None` (L814)
- `def push(repo: RepoHandle, remote: str, branch: str, *, force: bool = False, extra_config: dict[str, str] | None = None, timeout: float = 1800.0, progress_cb = None, cancel_event = None) -> None` (L818)
- `def push_incremental_batches(repo: RepoHandle, remote: str, branch: str, *, chunk_size: int = 20, force: bool = False, extra_config: dict[str, str] | None = None, progress_cb = None, cancel_event = None) -> None` (L841)
- `def pull(repo: RepoHandle, remote: str, branch: str, *, progress_cb = None, cancel_event = None) -> None` (L864)
- `def mark_remote_fetch_inflight(repo_path: Path | str, remote_name: str) -> None` (L893)
- `def fetch(repo: RepoHandle, remote: str, *, db_conn = None, progress_cb = None, cancel_event = None) -> None` (L939)
- `def list_remotes(repo: RepoHandle, *, db_conn: sqlite3.Connection | None = None) -> list[RemoteInfo]` (L990)
- `def probe_remotes_async(repo: RepoHandle, *, db_conn: sqlite3.Connection | None = None, on_complete: Callable[[], None] | None = None) -> threading.Thread` (L1105)
- `def add_remote(repo: RepoHandle, name: str, url: str, *, db_conn: sqlite3.Connection | None = None) -> None` (L1145)
- `def remove_remote(repo: RepoHandle, name: str) -> None` (L1172)
- `def set_remote_url(repo: RepoHandle, name: str, url: str) -> None` (L1181)
- `def get_remote_url(repo: RepoHandle, name: str) -> str` (L1193)
- `def count_unpushed_commits(repo: RepoHandle, remote: str, branch: str) -> int` (L1201)
- `def merge(repo: RepoHandle, source_branch: str) -> MergeResult` (L1214)
- `def merge_abort(repo: RepoHandle) -> None` (L1218)
- `def rebase(repo: RepoHandle, onto: str) -> RebaseResult` (L1223)
- `def rebase_continue(repo: RepoHandle) -> RebaseResult` (L1227)
- `def rebase_abort(repo: RepoHandle) -> None` (L1231)
- `def create_tag(repo: RepoHandle, name: str, target: str = 'HEAD') -> None` (L1236)
- `def check_repo_guard(repo: RepoHandle, timeout: float = 3.0)` (L1241)
- `def sweep_repo_debris(repo: RepoHandle) -> list[str]` (L1247)
- `def get_git_config(repo: RepoHandle | Path | str | None, key: str, scope: str = 'local') -> str | None` (L1254)
- `def set_git_config(repo: RepoHandle | Path | str | None, key: str, value: str, scope: str = 'local') -> None` (L1280)
- `def get_http_post_buffer(repo: RepoHandle | Path | str | None = None, scope: str = 'local') -> int | None` (L1299)
- `def set_http_post_buffer(repo: RepoHandle | Path | str | None, buffer_bytes: int, scope: str = 'local') -> None` (L1313)
- `def get_http_version(repo: RepoHandle | Path | str | None = None, scope: str = 'local') -> str | None` (L1322)
- `def set_http_version(repo: RepoHandle | Path | str | None, version: str, scope: str = 'local') -> None` (L1330)
- `def scan_unpushed_large_blobs(repo: RepoHandle, remote: str = 'origin', branch: str | None = None, threshold_mb: float = 50.0) -> list[tuple[str, float]]` (L1352)
- `class GitEngine(_LfsMixin, _SubmoduleMixin, _BundleReflogMixin, _SparseMixin, _MaintenanceMixin, _WorktreeMixin, _UndoMixin, _RebaseMixin, _SigningMixin)` (L1444)
  - `__init__(self, repo: RepoHandle | None = None, settings: Any = None) -> None`
  - `get_settings(self) -> Any`
  - `is_feature_enabled(self, key: str, repo_path: str | None = None) -> bool`
  - `open_repo(path: Path | str) -> RepoHandle`
  - `init_repo(path: Path | str, bare: bool = False) -> RepoHandle`
  - `clone_repo(url: str, dest: Path | str, branch: str | None = None, progress_cb: Callable[[int, int, int], None] | None = None, cancel_event: threading.Event | None = None, recursive: bool = False, filter_spec: str | None = None, sparse: bool = False) -> CloneResult`
  - `get_status(self, repo: RepoHandle | None = None) -> RepoStatus`
  - `stage_file(self, path: str, repo: RepoHandle | None = None) -> None`
  - `unstage_file(self, path: str, repo: RepoHandle | None = None) -> None`
  - `stage_all(self, repo: RepoHandle | None = None) -> None`
  - `unstage_all(self, repo: RepoHandle | None = None) -> None`
  - `commit(self, message: str, amend: bool = False, author: tuple[str, str] | None = None, repo: RepoHandle | None = None, *, conn: sqlite3.Connection | None = None) -> str`
  - `get_diff(self, path: str, staged: bool = False, repo: RepoHandle | None = None, *, max_lines: int | None = None, max_bytes: int | None = None) -> Diff`
  - `get_commit_history(self, max_count: int = 100, skip: int = 0, branch: str | None = None, filter_opts: LogFilter | None = None, repo: RepoHandle | None = None) -> list[Commit]`
  - `get_log_page(self, filter: LogFilter | None = None, *, limit: int = 500, cursor_sha: str | None = None, all_refs: bool = False, repo: RepoHandle | None = None) -> LogPage`
  - `list_branches(self, *, local: bool | None = None, remote: bool | None = None, include_remote: bool = False, repo: RepoHandle | str | Path | None = None) -> list[str]`
  - `create_branch(self, name: str, start_point: str | None = None, repo: RepoHandle | None = None) -> None`
  - `checkout_branch(self, name: str, repo: RepoHandle | None = None) -> None`
  - `fetch_remote(self, remote: str = 'origin', repo: RepoHandle | None = None) -> None`
  - `pull_remote(self, remote: str = 'origin', branch: str | None = None, repo: RepoHandle | None = None) -> MergeResult`
  - `push_remote(self, remote: str = 'origin', branch: str | None = None, set_upstream: bool = False, force: bool = False, repo: RepoHandle | None = None) -> None`
  - `get_remotes(self, repo: RepoHandle | None = None) -> list[Remote]`
  - `get_branch_sync_status(self, repo: RepoHandle | Path | str | None = None, branch_name: str | None = None) -> BranchSyncStatus`
  - `get_ref_sidebar_tree(self, repo: RepoHandle | Path | str | None = None) -> RefSidebarTree`
  - `get_commit(self, sha: str, repo: RepoHandle | Path | str | None = None) -> Commit | None`
  - `get_commit_details(self, sha: str, repo: RepoHandle | Path | str | None = None) -> Commit | None`
- `def run_git_terminal_command(repo_path: Path | str, subcommand_args: list[str] | str, timeout: float = 15.0) -> tuple[int, str, str, float]` (L1732)
- `def get_branch_sync_status(repo: RepoHandle | Path | str, *, use_cache: bool = True) -> BranchSyncStatus` (L1796)
- `def get_ref_sidebar_tree(repo: RepoHandle | Path | str, *, use_cache: bool = True) -> RefSidebarTree` (L1805)
- `def invalidate_ref_metadata_cache(repo_path: Path | str | None = None) -> None` (L1814)
- `def get_ref_metadata_cache_stats() -> RefCacheStats` (L1819)
- `def get_commit(repo: RepoHandle | Path | str, sha: str) -> Commit | None` (L1824)
- `def get_commit_details(repo: RepoHandle | Path | str, sha: str) -> Commit | None` (L1829)
- `def is_unborn_repo(repo_path: Path | str) -> bool` (L1834)
- `def get_repo_branch_summary(repo_path: Path | str) -> tuple[str | None, bool]` (L1842)
- `def refresh_repo_handle(repo: RepoHandle | None) -> None` (L1860)
- `def is_sparse_checkout_enabled(repo_path: Path | str) -> bool` (L1871)
- `def get_sparse_checkout_state(repo_path: Path | str) -> SparseCheckoutState` (L1875)
- `def init_sparse_checkout(repo_path: Path | str, cone: bool = True) -> None` (L1879)
- `def list_sparse_directories(repo_path: Path | str) -> list[str]` (L1883)
- `def set_sparse_directories(repo_path: Path | str, dirs: list[str], *, cone: bool = True, warnings_out: list[str] | None = None) -> None` (L1887)
- `def disable_sparse_checkout(repo_path: Path | str, *, warnings_out: list[str] | None = None) -> None` (L1902)
- `def list_head_top_directories(repo_path: Path | str, max_depth: int = 2) -> list[str]` (L1910)
- `def list_tree_subdirectories(repo_path: Path | str, parent_rel_path: str = '') -> list[TreeDirectoryEntry]` (L1914)
- `def write_commit_graph(repo_path: Path | str, *, reachable: bool = True, changed_paths: bool = True, timeout: int = 120) -> CommitGraphStats` (L1921)
- `def maybe_write_commit_graph(repo_path: Path | str, settings_registry: Any = None) -> CommitGraphStats` (L1936)
- `def build_interactive_rebase_cli_args(base_oid: str, *, autostash: bool = True, autosquash: bool = True) -> list[str]` (L1959)
- `def get_interactive_rebase_target_label(repo: RepoHandle | Path | str, base_oid: str) -> tuple[str, str, bool]` (L1972)
- `def list_commits_for_interactive_rebase_checked(repo: RepoHandle | Path | str, base_oid: str, *, limit: int = 1000) -> tuple[list[RebaseTodoEntry], bool]` (L1980)
- `def list_commits_for_interactive_rebase(repo: RepoHandle | Path | str, base_oid: str, *, limit: int = 1000) -> list[RebaseTodoEntry]` (L1994)
- `def interactive_rebase(repo: RepoHandle, base_oid: str, entries: list[RebaseTodoEntry], *, autostash: bool = True, autosquash: bool = True, conn: sqlite3.Connection | None = None) -> RebaseResult` (L2008)
- `def list_worktrees(repo: RepoHandle | Path | str) -> list[WorktreeInfo]` (L2031)
- `def format_worktree_path(repo: RepoHandle | Path | str, branch_name: str, template: str | None = None) -> Path` (L2036)
- `def add_worktree(repo: RepoHandle | Path | str, target_path: Path | str, branch: str | None = None, *, branch_name: str | None = None, create_branch: bool = False, new_branch: bool = False, commit: str | None = None) -> WorktreeInfo` (L2045)
- `def lock_worktree(repo: RepoHandle | Path | str, worktree_path: Path | str, reason: str = '') -> None` (L2067)
- `def unlock_worktree(repo: RepoHandle | Path | str, worktree_path: Path | str) -> None` (L2076)
- `def remove_worktree(repo: RepoHandle | Path | str, worktree_path: Path | str, *, force: bool = False) -> None` (L2081)
- `def prune_worktrees(repo: RepoHandle | Path | str) -> None` (L2091)
- `def cross_worktree_cherry_pick(target_worktree_path: Path | str, commit_oid: str) -> None` (L2096)
- `def verify_commit_signatures(repo: RepoHandle | Path | str, commit_oids: list[str]) -> dict[str, SignatureStatus]` (L2100)
- `def list_signing_keys() -> list[SigningKey]` (L2108)
- `def get_merge_msg_path(repo: RepoHandle | Path | str) -> Path` (L2112)
- `def inspect_head_for_undo(repo: RepoHandle) -> UndoCommitInspection | None` (L2116)
- `def undo_last_commit(repo: RepoHandle, *, strategy: str = 'auto', pre_amend_oid: str | None = None, conn: sqlite3.Connection | None = None) -> UndoCommitResult` (L2120)
- `def record_op_log_entry(conn: sqlite3.Connection, *, repo_path: str, op_type: str, description: str, before_head_oid: str | None, after_head_oid: str | None, branch_ref: str | None = None, ref_deltas: dict | None = None, snapshot_oid: str | None = None) -> int` (L2178)
- `def list_op_log_entries(conn: sqlite3.Connection, repo_path: str, limit: int = 50) -> list[OpLogEntry]` (L2205)
- `def undo_last_git_operation(repo: RepoHandle, conn: sqlite3.Connection, *, fidelity: str | None = None) -> OpLogEntry | None` (L2215)
- `def redo_last_git_operation(repo: RepoHandle, conn: sqlite3.Connection, *, fidelity: str | None = None) -> OpLogEntry | None` (L2230)
- `def predict_merge_conflicts(repo: RepoHandle, base_ref: str, target_ref: str) -> ConflictPredictionResult` (L2245)
- `def checkout_pr_branch(repo: RepoHandle | Path | str, remote_name: str, pr_number: int | str, local_branch_name: str, *, provider: str = 'github') -> str` (L2255)
- `def read_commit_notes_thread(repo: RepoHandle | Path | str, commit_sha: str, repo_slug: str = '') -> ConversationThread` (L2273)
- `def append_commit_note_comment(repo: RepoHandle | Path | str, commit_sha: str, author: str, body: str, *, in_reply_to_id: str | None = None, file_path: str | None = None, diff_line: int | None = None) -> ForgeComment` (L2282)
- `def update_commit_note_comment(repo: RepoHandle | Path | str, commit_sha: str, comment_id: str, new_body: str) -> ForgeComment` (L2304)
- `def delete_commit_note_comment(repo: RepoHandle | Path | str, commit_sha: str, comment_id: str) -> bool` (L2314)
- `def toggle_commit_note_reaction(repo: RepoHandle | Path | str, commit_sha: str, comment_id: str, reaction_code: str, user: str = 'you') -> tuple[ReactionSummary, ...]` (L2323)

### `src/wrench/core/engine_bundles_reflog.py` (81 lines)
- `class _BundleReflogMixin` (L17)
  - `create_bundle(self, output_path: Path | str, revs: list[str] | None = None, repo: RepoHandle | None = None) -> Path`
  - `verify_bundle(bundle_path: Path | str, repo: RepoHandle | None = None) -> bool`
  - `unbundle(self, bundle_path: Path | str, repo: RepoHandle | None = None) -> list[str]`
  - `get_bundle_info(bundle_path: Path | str, repo: RepoHandle | None = None) -> BundleInfo`
  - `list_reflog(self, ref: str = 'HEAD', limit: int = 100, repo: RepoHandle | None = None) -> list[ReflogEntry]`
  - `reset_to_reflog_entry(self, sha: str, mode: str = 'hard', repo: RepoHandle | None = None) -> None`
  - `create_branch_from_reflog(self, branch_name: str, sha: str, repo: RepoHandle | None = None) -> None`

### `src/wrench/core/engine_lfs.py` (100 lines)
- `class _LfsMixin` (L16)
  - `is_lfs_installed() -> bool`
  - `lfs_available() -> bool`
  - `is_lfs_pointer(content: str) -> bool`
  - `parse_lfs_pointer(content: str) -> tuple[str, str] | None`
  - `lfs_files(self, paths: list[str], repo: RepoHandle | None = None) -> set[str]`
  - `lfs_track(self, pattern: str, repo: RepoHandle | None = None) -> None`
  - `lfs_untrack(self, pattern: str, repo: RepoHandle | None = None) -> None`
  - `lfs_pull(self, repo: RepoHandle | None = None) -> None`
  - `lfs_push(self, remote: str = 'origin', branch: str | None = None, repo: RepoHandle | None = None) -> None`
  - `lfs_status(self, repo: RepoHandle | None = None) -> list[LfsFileStatus]`
  - `lfs_locks(self, repo: RepoHandle | None = None) -> list[LFSLock]`
  - `lfs_lock(self, path: str, repo: RepoHandle | None = None) -> None`
  - `lfs_unlock(self, path: str, force: bool = False, repo: RepoHandle | None = None) -> None`

### `src/wrench/core/engine_maintenance.py` (93 lines)
- `class _MaintenanceMixin` (L17)
  - `is_unborn_repo(repo_path: Path | str) -> bool`
  - `refresh_repo_handle(repo: RepoHandle | None) -> None`
  - `get_repo_refs_signature(repo: RepoHandle) -> tuple[str, bool, bool, str, str, str] | None`
  - `write_commit_graph(repo_path: Path | str, *, reachable: bool = True, changed_paths: bool = True, timeout: int = 120) -> CommitGraphStats`
  - `maybe_write_commit_graph(self, repo_path: Path | str | None = None, *, settings_registry: Any = None) -> CommitGraphStats`
  - `invalidate_ref_metadata_cache(repo_path: Path | str | None = None) -> None`
  - `get_ref_metadata_cache_stats() -> RefCacheStats`
  - `run_terminal_command(self, subcommand_args: list[str] | str, repo: RepoHandle | Path | str | None = None) -> tuple[int, str, str, float]`
  - `run_git_terminal_command(self, subcommand_args: list[str] | str, repo: RepoHandle | Path | str | None = None) -> tuple[int, str, str, float]`

### `src/wrench/core/engine_rebase.py` (120 lines)
- `class _RebaseMixin` (L23)
  - `list_commits_for_interactive_rebase(self, base_oid: str, repo: RepoHandle | None = None, *, limit: int = 1000) -> list[RebaseTodoEntry]`
  - `interactive_rebase(self, base_oid: str, entries: list[RebaseTodoEntry], repo: RepoHandle | None = None, *, autostash: bool | None = None, autosquash: bool | None = None, conn: sqlite3.Connection | None = None) -> RebaseResult`
  - `predict_merge_conflicts(self, base_ref: str, target_ref: str, repo: RepoHandle | None = None) -> ConflictPredictionResult`
  - `get_merge_msg_path(self, repo: RepoHandle | Path | str | None = None) -> Path`
  - `checkout_pr_branch(self, remote_name: str, pr_number: int | str, local_branch_name: str, *, provider: str = 'github', repo: RepoHandle | None = None) -> str`

### `src/wrench/core/engine_signing.py` (37 lines)
- `class _SigningMixin` (L17)
  - `verify_commit_signatures(self, commit_oids: list[str], repo: RepoHandle | Path | str | None = None) -> dict[str, SignatureStatus]`
  - `list_signing_keys(self) -> list[SigningKey]`

### `src/wrench/core/engine_sparse.py` (66 lines)
- `class _SparseMixin` (L17)
  - `is_sparse_checkout_enabled(repo_path: Path | str) -> bool`
  - `get_sparse_checkout_state(repo_path: Path | str) -> SparseCheckoutState`
  - `init_sparse_checkout(repo_path: Path | str, cone: bool = True) -> None`
  - `list_sparse_directories(repo_path: Path | str) -> list[str]`
  - `set_sparse_directories(repo_path: Path | str, dirs: list[str], *, cone: bool = True, warnings_out: list[str] | None = None) -> None`
  - `disable_sparse_checkout(repo_path: Path | str, *, warnings_out: list[str] | None = None) -> None`
  - `list_head_top_directories(repo_path: Path | str, max_depth: int = 2) -> list[str]`
  - `list_tree_subdirectories(repo_path: Path | str, parent_rel_path: str = '') -> list[TreeDirectoryEntry]`

### `src/wrench/core/engine_submodules.py` (64 lines)
- `class _SubmoduleMixin` (L16)
  - `list_submodules(self, repo: RepoHandle | None = None) -> list[Submodule]`
  - `submodule_status(self, path: str, repo: RepoHandle | None = None) -> SubmoduleStatus`
  - `init_submodule(self, path: str | None = None, repo: RepoHandle | None = None) -> None`
  - `update_submodules(self, path: str | None = None, recursive: bool = True, repo: RepoHandle | None = None) -> None`
  - `sync_submodules(self, path: str | None = None, repo: RepoHandle | None = None) -> None`
  - `add_submodule(self, url: str, path: str, repo: RepoHandle | None = None) -> None`

### `src/wrench/core/engine_undo.py` (97 lines)
- `class _UndoMixin` (L18)
  - `inspect_head_for_undo(self, repo: RepoHandle | None = None) -> UndoCommitInspection | None`
  - `undo_last_commit(self, *, strategy: str = 'auto', pre_amend_oid: str | None = None, repo: RepoHandle | None = None, conn: sqlite3.Connection | None = None) -> UndoCommitResult`
  - `list_op_log_entries(self, conn: sqlite3.Connection, limit: int = 50, repo: RepoHandle | Path | str | None = None) -> list[OpLogEntry]`
  - `undo_last_git_operation(self, conn: sqlite3.Connection, repo: RepoHandle | None = None, *, fidelity: str | None = None) -> OpLogEntry | None`
  - `redo_last_git_operation(self, conn: sqlite3.Connection, repo: RepoHandle | None = None, *, fidelity: str | None = None) -> OpLogEntry | None`

### `src/wrench/core/engine_worktrees.py` (145 lines)
- `class _WorktreeMixin` (L17)
  - `list_worktrees(self, repo: RepoHandle | Path | str | None = None) -> list[WorktreeInfo]`
  - `format_worktree_path(self, branch_name: str, template: str | None = None, repo: RepoHandle | Path | str | None = None) -> Path`
  - `add_worktree(self, target_path: Path | str, branch: str | None = None, *, branch_name: str | None = None, create_branch: bool = False, new_branch: bool = False, commit: str | None = None, repo: RepoHandle | Path | str | None = None) -> WorktreeInfo`
  - `lock_worktree(self, worktree_path: Path | str, reason: str = '', repo: RepoHandle | Path | str | None = None) -> None`
  - `unlock_worktree(self, worktree_path: Path | str, repo: RepoHandle | Path | str | None = None) -> None`
  - `remove_worktree(self, worktree_path: Path | str, *, force: bool = False, repo: RepoHandle | Path | str | None = None) -> None`
  - `prune_worktrees(self, repo: RepoHandle | Path | str | None = None) -> None`
  - `cross_worktree_cherry_pick(self, target_worktree_path: Path | str, commit_oid: str, repo: RepoHandle | Path | str | None = None) -> None`

### `src/wrench/core/exceptions.py` (354 lines)
- `class WrenchGitError(Exception)` (L4)
  - `__init__(self, message: str, *, stderr: str | None = None)`
- `class WrenchRepoNotFoundError(WrenchGitError)` (L12)
- `class EmptyCommitMessageError(WrenchGitError)` (L16)
- `class BranchAlreadyExistsError(WrenchGitError)` (L20)
- `class BranchNotFullyMergedError(WrenchGitError)` (L24)
- `class PatchApplyError(WrenchGitError)` (L28)
- `class BinaryFileStagingError(WrenchGitError)` (L32)
- `class IdentityRequiredError(WrenchGitError)` (L36)
  - `__init__(self, missing: list[str])`
- `class StaleLockDetectedError(WrenchGitError)` (L44)
  - `__init__(self, lock_path: str)`
- `class GitCommandError(WrenchGitError)` (L52)
  - `__init__(self, args: list[str], returncode: int, stderr: str, *, stdout: str = '')`
- `class NothingToCommitError(WrenchGitError)` (L71)
  - `__init__(self, message: str = 'Nothing to commit, working tree clean', *, stderr: str | None = None, stdout: str | None = None)`
- `class DirtyTreeError(WrenchGitError)` (L85)
  - `__init__(self, dirty_files: list[str], *, stderr: str | None = None)`
- `class RepoBusyError(WrenchGitError)` (L94)
  - `__init__(self, operation: str, state: str, *, stderr: str | None = None)`
- `class CloneAbortedError(WrenchGitError)` (L106)
  - `__init__(self, message: str = 'Clone operation was cancelled by user.', *, stderr: str | None = None)`
- `class AuthRequiredError(WrenchGitError)` (L115)
  - `__init__(self, host: str | None = None, path_component: str | None = None, *, stderr: str | None = None)`
- `class AuthFailedError(WrenchGitError)` (L131)
  - `__init__(self, host: str | None = None, *, stderr: str | None = None)`
- `class PushRejectedError(GitCommandError)` (L143)
  - `__init__(self, stderr_or_args: str | list[str] = '', returncode: int = 1, stderr: str | None = None)`
- `class WorkflowScopeRequiredError(GitCommandError)` (L158)
  - `__init__(self, stderr_or_args: str | list[str] = '', returncode: int = 1, stderr: str | None = None)`
- `class SecretScanningRejectedError(PushRejectedError)` (L173)
  - `__init__(self, stderr_or_args: str | list[str] = '', returncode: int = 1, stderr: str | None = None, *, secret_type: str | None = None, file_location: str | None = None, unblock_url: str | None = None) -> None`
- `class ProtectedBranchRejectedError(PushRejectedError)` (L192)
  - `__init__(self, stderr_or_args: str | list[str] = '', returncode: int = 1, stderr: str | None = None, *, branch_name: str | None = None, reason: str | None = None) -> None`
- `class FileTooLargeRejectedError(PushRejectedError)` (L209)
  - `__init__(self, stderr_or_args: str | list[str] = '', returncode: int = 1, stderr: str | None = None, *, filename: str | None = None, filesize_mb: float | None = None, limit_mb: float = 100.0) -> None`
- `class SignedCommitsRequiredError(PushRejectedError)` (L228)
- `class RepoPermissionDeniedError(PushRejectedError)` (L232)
- `class GitNetworkTransferError(PushRejectedError)` (L236)
  - `__init__(self, stderr_or_args: str | list[str] = '', returncode: int = 1, stderr: str | None = None, stdout: str = '', *, kind: str = 'timeout_408', status_code: int | None = None, curl_code: int | None = None, payload_mb: float | None = None, commit_count: int | None = None) -> None`
  - `is_timeout(self) -> bool`
  - `is_http2_error(self) -> bool`
  - `is_payload_too_large(self) -> bool`
- `class MergeRequiredError(GitCommandError)` (L284)
  - `__init__(self, stderr_or_args: str | list[str] = '', returncode: int = 1, stderr: str | None = None)`
- `class RemoteExistsError(WrenchGitError)` (L299)
  - `__init__(self, name: str, *, stderr: str | None = None)`
- `class RemoteNotFoundError(WrenchGitError)` (L307)
  - `__init__(self, name: str, *, stderr: str | None = None)`
- `class CLITimeoutError(GitCommandError)` (L315)
  - `__init__(self, args_or_msg: list[str] | str = '', returncode_or_timeout: int | float = -1, stderr: str = '', timeout: float | None = None)`
- `class LfsUnavailableError(WrenchGitError)` (L338)
  - `__init__(self, message: str = 'Git LFS is not installed. Please install git-lfs to use LFS features.')`
- `class WorktreeAlreadyCheckedOutError(WrenchGitError)` (L348)
  - `__init__(self, branch: str, existing_path: str)`

### `src/wrench/core/git_credential_helper.py` (200 lines)
- `def main() -> None` (L82)

### `src/wrench/core/identity.py` (52 lines)
- `def check_identity(repo_path: Path | str) -> tuple[str, str]` (L13)
- `def set_identity(repo_path: Path | str, name: str, email: str) -> None` (L45)

### `src/wrench/core/lazy_demo.py` (26 lines)
- `def calculate_square_root(value: float) -> float` (L11)
- `def serialize_json(data: dict) -> str` (L16)

### `src/wrench/core/lazy_loader.py` (58 lines)
- `class LazyProxyModule(types.ModuleType)` (L16)
  - `__init__(self, name: str) -> None`
- `def lazy_import(name: str) -> types.ModuleType` (L47)

### `src/wrench/core/lfs_ops.py` (260 lines)
- `def is_lfs_installed() -> bool` (L18)
- `def lfs_available() -> bool` (L43)
- `def is_lfs_pointer(content: str) -> bool` (L61)
- `def parse_lfs_pointer(content: str) -> tuple[str, str] | None` (L74)
- `def lfs_files(repo, paths: list[str]) -> set[str]` (L97)
- `def lfs_track(repo, pattern: str) -> None` (L121)
- `def lfs_untrack(repo, pattern: str) -> None` (L127)
- `def lfs_pull(repo) -> None` (L133)
- `def lfs_push(repo, remote: str = 'origin', branch: str | None = None) -> None` (L139)
- `def lfs_status(repo) -> list[LfsFileStatus]` (L151)
- `def lfs_locks(repo) -> list[LFSLock]` (L230)
- `def lfs_lock(repo, path: str) -> None` (L247)
- `def lfs_unlock(repo, path: str, *, force: bool = False) -> None` (L253)

### `src/wrench/core/lock_recovery.py` (55 lines)
- `def check_lock(repo_path: Path | str) -> None` (L15)
- `def remove_lock(repo_path: Path | str) -> None` (L34)
- `def check_all_repos(conn) -> list[tuple[int, str, str]]` (L42)

### `src/wrench/core/models.py` (621 lines)
- `@dataclass class FileChange` (L10)
  - **Fields:** `path: str; change_type: str; old_path: str | None = None; is_partially_staged: bool = False`
  - `status_code(self) -> str`
- `@dataclass class FileStatusInfo` (L23)
  - **Fields:** `path: str; staged_code: str; unstaged_code: str; is_partially_staged: bool; is_untracked: bool = False; staged_hunks_count: int = 0; unstaged_hunks_count: int = 0`
  - `composite_badge(self) -> str`
- `@dataclass class RepoStatus` (L43)
  - **Fields:** `staged: list[FileChange]; unstaged: list[FileChange]; untracked: list[str]; current_branch: str | None; is_detached: bool; ahead: int; behind: int; has_conflicts: bool; detached_head_sha: str | None = None; head_sha: str | None = None; merge_in_progress: bool = False; rebase_in_progress: bool = False; partially_staged: list[FileChange] = field(default_factory=list); is_bare: bool = False; is_bare_hub: bool = False`
  - `partially_staged_paths(self) -> set[str]`
  - `branch_name(self) -> str | None`
  - `is_detached_head(self) -> bool`
- `@dataclass class FileStat` (L74)
  - **Fields:** `path: str; change_type: str; additions: int; deletions: int`
- `class RefName(str)` (L83)
- `@dataclass class RefLabel` (L105)
  - **Fields:** `name: str; kind: str`
- `@dataclass class Commit` (L113)
  - **Fields:** `sha: str; message: str; author_name: str; author_email: str; author_date: str; parent_shas: list[str]; refs: list[RefName] = field(default_factory=list)`
  - `author(self) -> str`
  - `hex(self) -> str`
- `@dataclass class BlameLine` (L132)
  - **Fields:** `line_no: int; commit_sha: str; author: str; line_content: str`
- `@dataclass class DiffLine` (L140)
  - **Fields:** `content: str; origin: str; old_lineno: int | None; new_lineno: int | None`
- `@dataclass class Hunk` (L148)
  - **Fields:** `id: str; old_start: int; old_count: int; new_start: int; new_count: int; lines: list[DiffLine]`
- `@dataclass class Diff` (L158)
  - **Fields:** `path: str; is_binary: bool; hunks: list[Hunk]; is_truncated: bool = False; total_lines: int = 0; truncated_reason: str | None = None`
- `@dataclass class MergeResult` (L168)
  - **Fields:** `status: str; commit_sha: str | None = None; conflicted_files: list[str] = field(default_factory=list)`
- `@dataclass class RebaseResult` (L175)
  - **Fields:** `status: str; conflicted_files: list[str] = field(default_factory=list)`
- `@dataclass class Remote` (L181)
  - **Fields:** `name: str; url: str`
- `@dataclass class ReflogEntry` (L187)
  - **Fields:** `sha: str; message: str; timestamp: str`
- `@dataclass class Submodule` (L194)
  - **Fields:** `path: str; url: str; initialized: bool`
- `@dataclass class SubmoduleStatus` (L201)
  - **Fields:** `path: str; current_commit: str; is_dirty: bool`
- `@dataclass class LogFilter` (L208)
  - **Fields:** `author: str | None = None; message_substring: str | None = None; date_from: str | None = None; date_to: str | None = None; path: str | None = None`
- `@dataclass class CloneResult` (L217)
  - **Fields:** `path: Path`
- `@dataclass class RemoteInfo` (L224)
  - **Fields:** `name: str; url: str; last_fetch_at: str | None = None; is_reachable: bool | None = None`
  - `fetch_url(self) -> str`
- `@dataclass class LfsFileStatus` (L238)
  - **Fields:** `path: str; is_pointer: bool; oid: str | None = None; size: int | None = None; is_locked: bool = False; locked_by: str | None = None`
- `@dataclass class LFSLock` (L250)
  - **Fields:** `lock_id: str; path: str; owner: str`
- `@dataclass class BundleInfo` (L259)
  - **Fields:** `path: Path; is_valid: bool; prerequisites: list[str] = field(default_factory=list); references: list[str] = field(default_factory=list)`
- `@dataclass class SparseCheckoutState` (L269)
  - **Fields:** `enabled: bool; cone_mode: bool; directories: tuple[str, ...]; partial_filter: str | None = None`
- `@dataclass class TreeDirectoryEntry` (L279)
  - **Fields:** `name: str; rel_path: str; has_children: bool; is_selected: bool = False`
- `@dataclass class LogPage` (L289)
  - **Fields:** `commits: tuple[Commit, ...]; next_cursor_sha: str | None; has_more: bool; scanned_count: int = 0`
- `@dataclass class CommitGraphStats` (L299)
  - **Fields:** `written: bool; duration_ms: int; skipped_reason: str | None = None; graph_file_size_bytes: int = 0`
- `@dataclass class WatcherStatusInfo` (L309)
  - **Fields:** `mode: str; is_fallback: bool; watched_paths: tuple[str, ...]; reason: str | None = None`
- `@dataclass class RebaseTodoEntry` (L319)
  - **Fields:** `action: str; oid: str; short_oid: str; summary: str; author: str; new_message: str | None = None`
- `@dataclass class BranchInfo` (L336)
  - **Fields:** `name: str; is_head: bool; upstream_name: str | None = None; ahead: int = 0; behind: int = 0; target_oid: str = ''`
- `@dataclass class TagInfo` (L348)
  - **Fields:** `name: str; target_oid: str; message: str | None = None; tagger_date: str | None = None`
- `@dataclass class StashEntry` (L358)
  - **Fields:** `index: int; message: str; oid: str; timestamp: str | None = None`
- `@dataclass class BranchSyncStatus` (L368)
  - **Fields:** `branch_name: str; upstream_name: str | None; ahead: int = 0; behind: int = 0; is_detached: bool = False`
- `@dataclass class RefSidebarTree` (L379)
  - **Fields:** `local_branches: tuple[BranchInfo, ...] = (); remote_branches: tuple[BranchInfo, ...] = (); tags: tuple[TagInfo, ...] = (); stashes: tuple[StashEntry, ...] = ()`
- `@dataclass class WorktreeInfo` (L394)
  - **Fields:** `path: str; head_oid: str; branch_name: str | None; is_bare: bool; is_locked: bool; lock_reason: str | None = None; is_prunable: bool = False; is_main: bool = False; is_detached: bool = False`
- `@dataclass class WorkspaceSession` (L409)
  - **Fields:** `session_name: str; repo_paths: tuple[str, ...]; active_index: int; tabs: tuple[dict[str, Any], ...] = ()`
- `@dataclass class SignatureStatus` (L419)
  - **Fields:** `oid: str; state: str; signer: str | None = None; key_fingerprint: str | None = None; key_type: str | None = None; validity_details: str | None = None`
- `@dataclass class SigningKey` (L431)
  - **Fields:** `key_id: str; key_type: str; display_name: str; fingerprint: str; email: str | None = None`
- `@dataclass class RefCacheStats` (L442)
  - **Fields:** `hits: int; misses: int; evictions: int; entry_count: int`
- `@dataclass class DiffLoadPayload` (L452)
  - **Fields:** `request_id: int; path: str; staged: bool; diff: Diff | None; error_message: str | None = None; commit_sha: str | None = None; title: str = ''; read_only: bool = False`
- `@dataclass class SyncStatusPayload` (L466)
  - **Fields:** `request_id: int; repo_path: str; status: BranchSyncStatus`
- `@dataclass class UndoCommitInspection` (L475)
  - **Fields:** `head_oid: str; short_oid: str; subject: str; description: str; author_name: str; author_email: str; timestamp: int; parent_oids: tuple[str, ...]; is_root_commit: bool; is_merge_commit: bool; is_pushed_to_upstream: bool; upstream_name: str | None; was_amended: bool; pre_amend_oid: str | None; has_staged_changes: bool; has_unstaged_changes: bool; is_detached_head: bool = False`
- `@dataclass class UndoCommitResult` (L496)
  - **Fields:** `status: str; previous_head_oid: str; new_head_oid: str | None; restored_subject: str; restored_description: str; snapshot_id: str | None = None; backup_branch_name: str | None = None`
- `@dataclass class OpLogEntry` (L507)
  - **Fields:** `op_id: int; repo_path: str; op_type: str; description: str; timestamp: str; before_head_oid: str | None; after_head_oid: str | None; branch_ref: str | None; ref_deltas_json: str = '{}'; snapshot_oid: str | None = None; is_undone: bool = False`
- `@dataclass class ConflictPredictionResult` (L522)
  - **Fields:** `base_ref: str; target_ref: str; clean_merge: bool; tree_oid: str | None; conflicting_files: tuple[str, ...] = ()`
- `@dataclass class ReactionSummary` (L543)
  - **Fields:** `reaction_code: str; emoji: str; count: int; users: tuple[str, ...] = (); viewer_has_reacted: bool = False; viewer_reaction_id: str | None = None`
- `@dataclass class ForgeComment` (L553)
  - **Fields:** `id: str; target_type: str; target_number: int | str; author: str; author_avatar_url: str = ''; author_role: str = ''; body: str = ''; created_at: str = ''; updated_at: str = ''; in_reply_to_id: str | None = None; thread_id: str | None = None; is_resolved: bool = False; is_outdated: bool = False; file_path: str | None = None; diff_line: int | None = None; diff_side: str = 'RIGHT'; diff_hunk: str = ''; review_state: str | None = None; reactions: tuple[ReactionSummary, ...] = (); viewer_can_edit: bool = False; html_url: str = ''; commit_sha: str | None = None`
- `@dataclass class ForgeTimelineEvent` (L579)
  - **Fields:** `id: str; event_type: str; actor: str; created_at: str; summary_text: str; linked_sha: str | None = None; linked_number: int | None = None; label_name: str | None = None; label_color: str | None = None`
- `@dataclass class ConversationThread` (L592)
  - **Fields:** `repo_slug: str; target_type: str; target_number: int | str; op_comment: ForgeComment; comments: tuple[ForgeComment, ...] = (); timeline_events: tuple[ForgeTimelineEvent, ...] = (); participants: tuple[str, ...] = (); fetched_at: str = ''`
- `@dataclass class MentionCandidate` (L604)
  - **Fields:** `kind: str; key: str; title: str; subtitle: str = ''; state: str = ''`
- `@dataclass class PRReviewComment` (L613)
  - **Fields:** `comment_id: str; thread_id: str; path: str; line: int; author: str; body: str; created_at: str; is_resolved: bool = False`

### `src/wrench/core/op_log.py` (424 lines)
- `def record_op_log_entry(conn: sqlite3.Connection, *, repo_path: str, op_type: str, description: str, before_head_oid: str | None, after_head_oid: str | None, branch_ref: str | None = None, ref_deltas: dict[str, tuple[str | None, str | None] | list[str | None]] | None = None, snapshot_oid: str | None = None) -> int` (L85)
- `def list_op_log_entries(conn: sqlite3.Connection, repo_path: str, limit: int = 50) -> list[OpLogEntry]` (L144)
- `def undo_last_git_operation(repo: RepoHandle, conn: sqlite3.Connection, *, fidelity: str | None = None) -> OpLogEntry | None` (L234)
- `def redo_last_git_operation(repo: RepoHandle, conn: sqlite3.Connection, *, fidelity: str | None = None) -> OpLogEntry | None` (L298)
- `def predict_merge_conflicts(repo: RepoHandle, base_ref: str, target_ref: str) -> ConflictPredictionResult` (L407)

### `src/wrench/core/paths.py` (76 lines)
- `def data_dir() -> Path` (L12)
- `def config_dir() -> Path` (L17)
- `def state_dir() -> Path` (L22)
- `def cache_dir() -> Path` (L27)
- `def resolve_git_dir(repo_path: Path | str) -> Path` (L32)
- `def resolve_common_git_dir(repo_path: Path | str) -> Path` (L64)

### `src/wrench/core/read_log.py` (352 lines)
- `def iter_commits(repo: RepoHandle, *, all_refs: bool = False) -> Iterator[Commit]` (L22)
- `def get_log_page(repo: RepoHandle, filter: LogFilter | None = None, *, limit: int = 500, cursor_sha: str | None = None, all_refs: bool = False) -> LogPage` (L197)
- `def get_log(repo: RepoHandle, filter: LogFilter | None = None, *, limit: int = 100, offset: int = 0, all_refs: bool = False) -> list[Commit]` (L302)

### `src/wrench/core/read_ops.py` (1417 lines)
- `def configure_libgit2_cache_limits(*, force: bool = False) -> None` (L135)
- `def configure_libgit2_memory_limits(max_cache_mb: int = 32) -> None` (L152)
- `def get_status(repo: RepoHandle) -> RepoStatus` (L159)
- `def get_diff(repo: RepoHandle, path: str, *, staged: bool, max_lines: int | None = None, max_bytes: int | None = None) -> Diff` (L408)
- `def get_commit_diff(repo: RepoHandle, sha: str, path: str | None = None, *, max_lines: int | None = None, max_bytes: int | None = None) -> Diff` (L666)
- `def get_commit_file_stats(repo: RepoHandle, sha: str) -> list[FileStat]` (L731)
- `def get_ref_labels(repo: RepoHandle) -> dict[str, list[RefLabel]]` (L786)
- `def invalidate_ref_metadata_cache(repo_path: Path | str | None = None) -> None` (L861)
- `def get_ref_metadata_cache_stats() -> RefCacheStats` (L876)
- `def get_commit(repo: RepoHandle | Path | str, sha: str) -> Commit | None` (L1004)
- `def get_commit_details(repo: RepoHandle | Path | str, sha: str) -> Commit | None` (L1022)
- `def blame_file(repo: RepoHandle, path: str) -> list[BlameLine]` (L1027)
- `def get_repo_refs_signature(repo: RepoHandle) -> tuple[str, bool, bool, str, str, str] | None` (L1062)
- `def get_branch_sync_status(repo_path: RepoHandle | Path | str, *, use_cache: bool = True) -> BranchSyncStatus` (L1121)
- `def get_ref_sidebar_tree(repo_path: RepoHandle | Path | str, *, use_cache: bool = True) -> RefSidebarTree` (L1219)
- `def get_merge_msg_path(repo: RepoHandle | Path | str) -> Path` (L1343)
- `def inspect_head_for_undo(repo: RepoHandle) -> UndoCommitInspection | None` (L1349)

### `src/wrench/core/rebase_editor_helper.py` (145 lines)
- `def apply_sequence_plan(todo_path: Path, plan: dict[str, Any]) -> None` (L40)
- `def apply_commit_message(msg_path: Path, plan_path: Path, plan: dict[str, Any]) -> None` (L94)
- `def main(argv: list[str] | None = None) -> int` (L120)

### `src/wrench/core/rebase_sequencer.py` (354 lines)
- `def build_interactive_rebase_cli_args(base_oid: str, *, autostash: bool = True, autosquash: bool = True) -> list[str]` (L82)
- `def get_interactive_rebase_target_label(repo_path: Path | str, base_oid: str) -> tuple[str, str, bool]` (L99)
- `def list_commits_for_interactive_rebase_checked(repo_path: Path | str, base_oid: str, *, limit: int = MAX_INTERACTIVE_REBASE_COMMITS) -> tuple[list[RebaseTodoEntry], bool]` (L142)
- `def list_commits_for_interactive_rebase(repo_path: Path | str, base_oid: str, *, limit: int = MAX_INTERACTIVE_REBASE_COMMITS) -> list[RebaseTodoEntry]` (L205)
- `def run_interactive_rebase(repo_path: Path | str, base_oid: str, entries: Sequence[RebaseTodoEntry], *, autostash: bool = True, autosquash: bool = True, timeout: int = 300) -> RebaseResult` (L228)

### `src/wrench/core/recovery/actions.py` (561 lines)
- `@dataclass class ActionResult` (L22)
  - **Fields:** `success: bool; message: str; error: str | None = None`
- `class RecoveryAction` (L28)
  - **Fields:** `action_id: str = 'base'; title: str = 'Recover'; description: str = ''; is_primary: bool = False`
  - `execute(self, repo_path: Path | str, context: dict | None = None) -> ActionResult`
  - `confirmation_prompt(self, repo_path: Path | str) -> str | None`
- `class ReleaseStaleLockAction(RecoveryAction)` (L44)
  - `__init__(self, lock_path: Path | str | None = None)`
  - `execute(self, repo_path: Path | str, context: dict | None = None) -> ActionResult`
- `def find_project_binary(repo_path: Path | str, binary_name: str) -> Path | None` (L78)
- `class StageHookModificationsAndRetryAction(RecoveryAction)` (L113)
  - `execute(self, repo_path: Path | str, context: dict | None = None) -> ActionResult`
- `class AutoFormatAndRetryAction(RecoveryAction)` (L161)
  - `confirmation_prompt(self, repo_path: Path | str) -> str | None`
  - `execute(self, repo_path: Path | str, context: dict | None = None) -> ActionResult`
- `class RunPreCommitFixAction(RecoveryAction)` (L239)
  - `confirmation_prompt(self, repo_path: Path | str) -> str | None`
  - `execute(self, repo_path: Path | str, context: dict | None = None) -> ActionResult`
- `class CommitNoVerifyAction(RecoveryAction)` (L299)
  - `execute(self, repo_path: Path | str, context: dict | None = None) -> ActionResult`
- `class AutoStashAndRetryAction(RecoveryAction)` (L327)
  - `__init__(self, operation_callback: Callable[[], None] | None = None)`
  - `execute(self, repo_path: Path | str, context: dict | None = None) -> ActionResult`
- `class QuarantineUntrackedAction(RecoveryAction)` (L391)
  - `__init__(self, conflicting_files: list[str] | None = None)`
  - `execute(self, repo_path: Path | str, context: dict | None = None) -> ActionResult`
- `class AbortInterruptedOperationAction(RecoveryAction)` (L426)
  - `__init__(self, mode: str = 'merge')`
  - `execute(self, repo_path: Path | str, context: dict | None = None) -> ActionResult`
- `class RebuildCorruptIndexAction(RecoveryAction)` (L458)
  - `execute(self, repo_path: Path | str, context: dict | None = None) -> ActionResult`
- `class WaitForRepoReleaseAction(RecoveryAction)` (L490)
  - `__init__(self, timeout: float = 30.0)`
  - `execute(self, repo_path: Path | str, context: dict | None = None) -> ActionResult`
- `class PullAndRebaseAction(RecoveryAction)` (L511)
  - `execute(self, repo_path: Path | str, context: dict | None = None) -> ActionResult`
- `class SyncSubmodulesAction(RecoveryAction)` (L528)
  - `execute(self, repo_path: Path | str, context: dict | None = None) -> ActionResult`
- `class PruneWorktreesAction(RecoveryAction)` (L547)
  - `execute(self, repo_path: Path | str, context: dict | None = None) -> ActionResult`

### `src/wrench/core/recovery/classifier.py` (288 lines)
- `class ErrorCategory(str, Enum)` (L26)
- `@dataclass class DiagnosticReport` (L41)
  - **Fields:** `category: ErrorCategory; title: str; description: str; technical_details: str = ''; actions: list[RecoveryAction] = field(default_factory=list)`
  - `primary_action(self) -> RecoveryAction | None`
- `def diagnose_error(error: Exception | str, *, repo_path: Path | str | None = None, stderr: str | None = None, stdout: str | None = None, command: list[str] | str | None = None) -> DiagnosticReport` (L56)

### `src/wrench/core/recovery/process_guard.py` (229 lines)
- `def is_pid_alive(pid: int) -> bool` (L16)
- `def get_process_cmdline(pid: int) -> str` (L40)
- `def find_active_git_processes_for_repo(repo_path: Path | str) -> list[tuple[int, str]]` (L64)
- `def inspect_locks(repo_path: Path | str) -> list[tuple[Path, int | None, str, float]]` (L89)
- `@dataclass class GuardResult` (L158)
  - **Fields:** `status: str; lock_path: Path | None = None; pid: int | None = None; process_cmd: str | None = None; age_seconds: float = 0.0`
- `def acquire_repo_guard(repo_path: Path | str, timeout: float = 3.0, poll_interval: float = 0.3) -> GuardResult` (L166)
- `def remove_lock(lock_path: Path | str) -> bool` (L213)

### `src/wrench/core/recovery/sweeper.py` (66 lines)
- `def sweep_debris(repo_path: Path | str) -> list[str]` (L15)

### `src/wrench/core/recovery/transaction.py` (71 lines)
- `class WorkspaceTransaction` (L14)
  - `__init__(self, repo_path: Path | str, name: str = 'transaction')`
  - `register_temp_path(self, path: Path | str) -> Path`
  - `register_temp_dir(self, dir_path: Path | str) -> Path`
  - `rollback(self) -> None`
  - `commit(self) -> None`
- `def workspace_transaction(repo_path: Path | str, name: str = 'operation') -> Generator[WorkspaceTransaction]` (L59)

### `src/wrench/core/reflog.py` (18 lines)
- `def get_reflog(repo: RepoHandle) -> list[ReflogEntry]` (L11)
- `def restore_to_ref(repo: RepoHandle, sha: str) -> None` (L16)

### `src/wrench/core/reflog_ops.py` (85 lines)
- `def list_reflog(repo, ref: str = 'HEAD', limit: int = 100) -> list[ReflogEntry]` (L13)
- `def reset_to_reflog_entry(repo, sha: str, mode: str = 'hard') -> None` (L68)
- `def create_branch_from_reflog(repo, branch_name: str, sha: str) -> None` (L83)

### `src/wrench/core/remote_urls.py` (117 lines)
- `@dataclass class RemoteUrlParts` (L12)
  - **Fields:** `protocol: str; host: str; owner: str; repo: str`
- `def parse_remote_url(url: str) -> RemoteUrlParts | None` (L21)
- `def host_of_instance_url(instance_url: str) -> str` (L96)

### `src/wrench/core/security_sanitizer.py` (108 lines)
- `def validate_clone_url(url: str) -> str` (L31)
- `def validate_git_ref(ref: str) -> str` (L77)
- `def redact_secrets(text: str) -> str` (L99)

### `src/wrench/core/signing_ops.py` (249 lines)
- `def parse_signature_log_output(output: str) -> dict[str, SignatureStatus]` (L21)
- `def verify_commit_signatures_batch(repo_path: Path | str, oids: list[str], settings: Any = None) -> dict[str, SignatureStatus]` (L86)
- `def clear_signature_cache() -> None` (L174)
- `def list_available_signing_keys() -> list[SigningKey]` (L179)

### `src/wrench/core/snapshots.py` (290 lines)
- `@dataclass class Snapshot` (L22)
  - **Fields:** `id: int; created_at: str; trigger_type: str; is_manual: bool; label: str | None; ref_name: str`
- `@dataclass class SnapshotSettings` (L32)
  - **Fields:** `trigger_on_commit: bool; trigger_on_timer: bool; timer_interval_minutes: int; trigger_before_risky_op: bool; max_count: int; max_age_days: int | None; untracked_capture_mode: str; untracked_per_file_cap_mb: int; untracked_total_cap_mb: int`
- `def maybe_create_safety_snapshot(repo: RepoHandle, op_name: str, *, conn: sqlite3.Connection | None = None, repo_id: int | None = None) -> Snapshot | None` (L62)
- `def take_snapshot(repo: RepoHandle, trigger_type: str, *, label: str | None = None, conn: sqlite3.Connection | None = None, repo_id: int | None = None) -> Snapshot | None` (L87)
- `def list_snapshots(repo: RepoHandle, *, conn: sqlite3.Connection | None = None, repo_id: int | None = None) -> list[Snapshot]` (L154)
- `def restore_snapshot(repo: RepoHandle, snapshot_id: int, *, conn: sqlite3.Connection | None = None) -> None` (L179)
- `def prune_snapshots(repo: RepoHandle, *, conn: sqlite3.Connection | None = None, repo_id: int | None = None) -> int` (L199)
- `def get_snapshot_settings(repo: RepoHandle, *, conn: sqlite3.Connection | None = None, repo_id: int | None = None) -> SnapshotSettings` (L226)
- `def update_snapshot_settings(repo: RepoHandle, settings: SnapshotSettings, *, conn: sqlite3.Connection | None = None, repo_id: int | None = None) -> None` (L260)

### `src/wrench/core/sparse_checkout.py` (517 lines)
- `def invalidate_sparse_state_cache(repo_path: Path | str | None = None) -> None` (L33)
- `def is_sparse_checkout_enabled(repo_path: Path | str) -> bool` (L210)
- `def get_sparse_checkout_state(repo_path: Path | str) -> SparseCheckoutState` (L220)
- `def init_sparse_checkout(repo_path: Path | str, *, cone: bool = True) -> None` (L274)
- `def list_sparse_directories(repo_path: Path | str, *, _repo: pygit2.Repository | None = None, _sparse_file: Path | None = None, _cone_mode: bool | None = None) -> list[str]` (L283)
- `def set_sparse_directories(repo_path: Path | str, dirs: list[str], *, cone: bool = True, warnings_out: list[str] | None = None) -> None` (L331)
- `def disable_sparse_checkout(repo_path: Path | str, *, warnings_out: list[str] | None = None) -> None` (L366)
- `def list_tree_subdirectories(repo_path: Path | str, parent_rel_path: str = '') -> list[TreeDirectoryEntry]` (L383)
- `def list_head_top_directories(repo_path: Path | str, max_depth: int = 2) -> list[str]` (L480)

### `src/wrench/core/ssh_agent.py` (17 lines)
- `def get_ssh_auth_socket() -> str | None` (L6)
- `def configure_ssh_env(env: dict[str, str]) -> None` (L11)

### `src/wrench/core/submodules.py` (159 lines)
- `def list_submodules(repo) -> list[Submodule]` (L30)
- `def submodule_status(repo, path: str) -> SubmoduleStatus` (L70)
- `def init_submodule(repo, path: str | None = None) -> None` (L102)
- `def update_submodules(repo, path: str | None = None, recursive: bool = True) -> None` (L116)
- `def sync_submodules(repo, path: str | None = None) -> None` (L129)
- `def add_submodule(repo, url: str, path: str) -> None` (L137)

### `src/wrench/core/worktrees.py` (213 lines)
- `def list_worktrees(repo_path: Path | str) -> list[WorktreeInfo]` (L20)
- `def format_worktree_path(repo_path: Path | str, branch_name: str, template: str | None = None) -> Path` (L95)
- `def add_worktree(repo_path: Path | str, target_path: Path | str, branch: str | None = None, *, branch_name: str | None = None, create_branch: bool = False, new_branch: bool = False, commit: str | None = None) -> WorktreeInfo` (L118)
- `def lock_worktree(repo_path: Path | str, worktree_path: Path | str, reason: str = '') -> None` (L172)
- `def unlock_worktree(repo_path: Path | str, worktree_path: Path | str) -> None` (L184)
- `def remove_worktree(repo_path: Path | str, worktree_path: Path | str, *, force: bool = False) -> None` (L189)
- `def prune_worktrees(repo_path: Path | str) -> None` (L203)
- `def cross_worktree_cherry_pick(target_worktree_path: Path | str, commit_oid: str) -> None` (L208)

### `src/wrench/core/write_notes.py` (267 lines)
- `def read_commit_notes_thread(repo_path: Path | str, commit_sha: str, repo_slug: str = '') -> ConversationThread` (L109)
- `def append_commit_note_comment(repo_path: Path | str, commit_sha: str, author: str, body: str, *, in_reply_to_id: str | None = None, file_path: str | None = None, diff_line: int | None = None) -> ForgeComment` (L154)
- `def update_commit_note_comment(repo_path: Path | str, commit_sha: str, comment_id: str, new_body: str) -> ForgeComment` (L191)
- `def delete_commit_note_comment(repo_path: Path | str, commit_sha: str, comment_id: str) -> bool` (L215)
- `def toggle_commit_note_reaction(repo_path: Path | str, commit_sha: str, comment_id: str, reaction_code: str, user: str = 'you') -> tuple[ReactionSummary, ...]` (L235)

### `src/wrench/core/write_ops.py` (1146 lines)
- `def run_git(repo_path: Path | str, args: list[str], *, timeout: int = 30, check: bool = True, input_text: str | None = None) -> subprocess.CompletedProcess` (L64)
- `def ensure_wrench_credential_config(repo_path: Path | str, pygit2_repo: pygit2.Repository | None = None) -> None` (L155)
- `def run_git_streaming(repo_path: Path | str, args: list[str], *, timeout: int = 600, on_stderr_line: Callable[[str], None] | None = None, cancel_event: threading.Event | None = None) -> tuple[int, str, str]` (L225)
- `def commit(repo_path: Path, message: str, *, amend: bool = False) -> str` (L380)
- `def create_branch(repo_path: Path, name: str, from_ref: str = 'HEAD') -> None` (L408)
- `def switch_branch(repo_path: Path, name: str) -> None` (L420)
- `def delete_branch(repo_path: Path, name: str, *, force: bool = False) -> None` (L425)
- `def rename_branch(repo_path: Path, old: str, new: str) -> None` (L439)
- `def create_tag(repo_path: Path | str, name: str, target: str = 'HEAD') -> None` (L444)
- `def stash_push(repo_path: Path, message: str | None = None) -> str` (L449)
- `def stash_pop(repo_path: Path | str, stash_id: str | int = 0) -> None` (L458)
- `def stash_apply(repo_path: Path | str, stash_id: str) -> None` (L464)
- `def stash_drop(repo_path: Path | str, stash_id: str) -> None` (L469)
- `def discard_file(repo_path: Path | str, file_path: str) -> None` (L474)
- `def init_repo(repo_path: Path | str) -> None` (L497)
- `def push(repo_path: Path | str, remote: str, branch: str, *, force: bool = False, extra_config: dict[str, str] | None = None, timeout: float = 1800.0, progress_cb: Callable[[int, str], None] | None = None, cancel_event: threading.Event | None = None) -> None` (L511)
- `def push_incremental_batches(repo_path: Path | str, remote: str, branch: str, *, chunk_size: int = 20, force: bool = False, extra_config: dict[str, str] | None = None, progress_cb: Callable[[int, str], None] | None = None, cancel_event: threading.Event | None = None) -> None` (L562)
- `def pull(repo_path: Path | str, remote: str, branch: str, *, progress_cb: Callable[[int, str], None] | None = None, cancel_event: threading.Event | None = None) -> None` (L650)
- `def fetch(repo_path: Path | str, remote: str, *, db_conn: sqlite3.Connection | None = None, progress_cb: Callable[[int, str], None] | None = None, cancel_event: threading.Event | None = None) -> None` (L688)
- `def clone_repo(url: str, dest: Path | str, *, timeout: int = 600, progress_cb: Callable[[int, str], None] | None = None, cancel_event: threading.Event | None = None, branch: str | None = None, recursive: bool = False, filter_spec: str | None = None, sparse: bool = False) -> CloneResult` (L756)
- `def merge(repo_path: Path | str, source_branch: str) -> MergeResult` (L861)
- `def merge_abort(repo_path: Path | str) -> None` (L903)
- `def rebase(repo_path: Path | str, onto: str) -> RebaseResult` (L909)
- `def rebase_continue(repo_path: Path | str) -> RebaseResult` (L946)
- `def rebase_abort(repo_path: Path | str) -> None` (L966)
- `def is_commit_graph_fresh(repo_path: Path | str, *, cooldown_seconds: float = 300.0) -> tuple[bool, int]` (L972)
- `def write_commit_graph(repo_path: Path | str, *, reachable: bool = True, changed_paths: bool = True, timeout: int = 120) -> CommitGraphStats` (L1028)
- `def checkout_pr_branch(repo_path: Path | str, remote_name: str, pr_number: int | str, local_branch_name: str, *, provider: str = 'github') -> str` (L1105)

### `src/wrench/core/write_undo.py` (167 lines)
- `def undo_last_commit(repo_path: Path | str, *, strategy: str = 'auto', pre_amend_oid: str | None = None) -> UndoCommitResult` (L38)

### `src/wrench/credentials/__init__.py` (30 lines)
- `def get_backend() -> CredentialBackend` (L18)

### `src/wrench/credentials/backend.py` (21 lines)
- `class CredentialBackendUnavailableError(Exception)` (L6)
- `class CredentialBackend(ABC)` (L10)
  - `store_secret(self, key: str, secret: str, *, label: str) -> None`
  - `get_secret(self, key: str) -> str | None`
  - `delete_secret(self, key: str) -> None`
  - `unavailable_help_text(self) -> str`

### `src/wrench/credentials/secret_service.py` (65 lines)
- `class SecretServiceBackend(CredentialBackend)` (L12)
  - `store_secret(self, key: str, secret: str, *, label: str) -> None`
  - `get_secret(self, key: str) -> str | None`
  - `delete_secret(self, key: str) -> None`
- `class FlatpakSecretServiceBackend(SecretServiceBackend)` (L46)
  - `unavailable_help_text(self) -> str`
- `class AppImageSecretServiceBackend(SecretServiceBackend)` (L56)
  - `unavailable_help_text(self) -> str`

### `src/wrench/credentials/signing_askpass.py` (126 lines)
- `class SigningAskpassBridge` (L17)
  - `__init__(self, prompt_callback: Callable[[str], str]) -> None`
  - `start(self) -> dict[str, str]`
  - `stop(self) -> None`

### `src/wrench/forge/adapters/bitbucket.py` (455 lines)
- `class BitbucketAdapter(ForgeAdapter)` (L32)
  - `capabilities(self) -> ForgeCapability`
  - `authenticate(self) -> None`
  - `list_pull_requests(self, owner: str, repo: str, state: str = 'open') -> list[PullRequest]`
  - `create_pull_request(self, owner: str, repo: str, *, title: str, source_branch: str, target_branch: str, description: str = '') -> PullRequest`
  - `submit_review(self, owner: str, repo: str, number: int, *, action: str, body: str = '') -> None`
  - `get_ci_status(self, owner: str, repo: str, ref: str) -> CIStatus`
  - `list_issues(self, owner: str, repo: str, state: str = 'open') -> list[Issue]`
  - `get_pull_request(self, owner: str, repo: str, pr_id: str) -> PullRequest`
  - `get_issue(self, owner: str, repo: str, issue_id: str) -> Issue`
  - `get_avatar_url(self) -> str | None`
  - `get_conversation_thread(self, repo_slug: str, target_type: str, target_id: int | str) -> ConversationThread`
  - `post_comment(self, repo_slug: str, target_type: str, target_id: int | str, body: str, in_reply_to_id: str | None = None, *, file_path: str | None = None, diff_line: int | None = None) -> ForgeComment`
  - `edit_comment(self, repo_slug: str, target_type: str, comment_id: str, new_body: str, is_op: bool = False, number: int | str | None = None) -> ForgeComment`
  - `delete_comment(self, repo_slug: str, target_type: str, comment_id: str, *, number: int | str | None = None) -> bool`

### `src/wrench/forge/adapters/forgejo.py` (458 lines)
- `class ForgejoAdapter(ForgeAdapter)` (L28)
  - `capabilities(self) -> ForgeCapability`
  - `list_pull_requests(self, owner: str, repo: str, state: str = 'open') -> list[PullRequest]`
  - `create_pull_request(self, owner: str, repo: str, *, title: str, source_branch: str, target_branch: str, description: str = '') -> PullRequest`
  - `submit_review(self, owner: str, repo: str, number: int, *, action: str, body: str = '') -> None`
  - `get_ci_status(self, owner: str, repo: str, ref: str) -> CIStatus`
  - `list_issues(self, owner: str, repo: str, state: str = 'open') -> list[Issue]`
  - `get_pull_request(self, owner: str, repo: str, pr_id: str) -> PullRequest`
  - `get_issue(self, owner: str, repo: str, issue_id: str) -> Issue`
  - `get_avatar_url(self) -> str | None`
  - `get_conversation_thread(self, repo_slug: str, target_type: str, target_id: int | str) -> ConversationThread`
  - `post_comment(self, repo_slug: str, target_type: str, target_id: int | str, body: str, in_reply_to_id: str | None = None, *, file_path: str | None = None, diff_line: int | None = None) -> ForgeComment`
  - `edit_comment(self, repo_slug: str, target_type: str, comment_id: str, new_body: str, is_op: bool = False, number: int | str | None = None) -> ForgeComment`
  - `delete_comment(self, repo_slug: str, target_type: str, comment_id: str, *, number: int | str | None = None) -> bool`
  - `toggle_reaction(self, repo_slug: str, subject_type: str, subject_id: str, reaction_code: str, currently_reacted: bool, reaction_id: str | None = None, *, number: int | str | None = None) -> tuple[ReactionSummary, ...]`

### `src/wrench/forge/adapters/github.py` (803 lines)
- `class GitHubAdapter(ForgeAdapter)` (L31)
  - `capabilities(self) -> ForgeCapability`
  - `list_pull_requests(self, owner: str, repo: str, state: str = 'open') -> list[PullRequest]`
  - `create_pull_request(self, owner: str, repo: str, *, title: str, source_branch: str, target_branch: str, description: str = '') -> PullRequest`
  - `submit_review(self, owner: str, repo: str, number: int, *, action: str, body: str = '') -> None`
  - `get_ci_status(self, owner: str, repo: str, ref: str) -> CIStatus`
  - `list_issues(self, owner: str, repo: str, state: str = 'open') -> list[Issue]`
  - `get_pull_request(self, owner: str, repo: str, pr_id: str) -> PullRequest`
  - `get_issue(self, owner: str, repo: str, issue_id: str) -> Issue`
  - `get_primary_email(self) -> str | None`
  - `get_avatar_url(self) -> str | None`
  - `get_conversation_thread(self, repo_slug: str, target_type: str, target_id: int | str) -> ConversationThread`
  - `post_comment(self, repo_slug: str, target_type: str, target_id: int | str, body: str, in_reply_to_id: str | None = None, *, file_path: str | None = None, diff_line: int | None = None) -> ForgeComment`
  - `edit_comment(self, repo_slug: str, target_type: str, comment_id: str, new_body: str, is_op: bool = False, number: int | str | None = None) -> ForgeComment`
  - `delete_comment(self, repo_slug: str, target_type: str, comment_id: str, *, number: int | str | None = None) -> bool`
  - `toggle_reaction(self, repo_slug: str, subject_type: str, subject_id: str, reaction_code: str, currently_reacted: bool, reaction_id: str | None = None, *, number: int | str | None = None) -> tuple[ReactionSummary, ...]`
  - `set_thread_resolved(self, repo_slug: str, pr_number: int, thread_id: str, resolved: bool) -> bool`
  - `submit_pr_review(self, repo_slug: str, pr_number: int, event: str, body: str, comments: list[dict[str, Any]] | None = None) -> ForgeComment`
  - `post_pr_line_comment(self, repo_slug: str, pr_number: int, commit_id: str, path: str, line: int, body: str) -> PRReviewComment`
  - `get_ci_job_log(self, repo_slug: str, job_id: str) -> str`
  - `rerun_ci_job(self, repo_slug: str, job_id: str) -> bool`

### `src/wrench/forge/adapters/gitlab.py` (615 lines)
- `class GitLabAdapter(ForgeAdapter)` (L30)
  - `capabilities(self) -> ForgeCapability`
  - `supported_review_actions(self) -> frozenset[str]`
  - `list_pull_requests(self, owner: str, repo: str, state: str = 'open') -> list[PullRequest]`
  - `create_pull_request(self, owner: str, repo: str, *, title: str, source_branch: str, target_branch: str, description: str = '') -> PullRequest`
  - `submit_review(self, owner: str, repo: str, number: int, *, action: str, body: str = '') -> None`
  - `get_ci_status(self, owner: str, repo: str, ref: str) -> CIStatus`
  - `list_issues(self, owner: str, repo: str, state: str = 'open') -> list[Issue]`
  - `get_pull_request(self, owner: str, repo: str, pr_id: str) -> PullRequest`
  - `get_issue(self, owner: str, repo: str, issue_id: str) -> Issue`
  - `get_avatar_url(self) -> str | None`
  - `get_conversation_thread(self, repo_slug: str, target_type: str, target_id: int | str) -> ConversationThread`
  - `post_comment(self, repo_slug: str, target_type: str, target_id: int | str, body: str, in_reply_to_id: str | None = None, *, file_path: str | None = None, diff_line: int | None = None) -> ForgeComment`
  - `edit_comment(self, repo_slug: str, target_type: str, comment_id: str, new_body: str, is_op: bool = False, number: int | str | None = None) -> ForgeComment`
  - `delete_comment(self, repo_slug: str, target_type: str, comment_id: str, *, number: int | str | None = None) -> bool`
  - `toggle_reaction(self, repo_slug: str, subject_type: str, subject_id: str, reaction_code: str, currently_reacted: bool, reaction_id: str | None = None, *, number: int | str | None = None) -> tuple[ReactionSummary, ...]`
  - `set_thread_resolved(self, repo_slug: str, pr_number: int, thread_id: str, resolved: bool) -> bool`
  - `get_ci_job_log(self, repo_slug: str, job_id: str) -> str`
  - `rerun_ci_job(self, repo_slug: str, job_id: str) -> bool`

### `src/wrench/forge/capability.py` (683 lines)
- `def split_repo_slug(repo_slug: str) -> tuple[str, str]` (L41)
- `def toggle_markdown_task_checkbox(body: str, item_index: int, checked: bool) -> str` (L52)
- `def now_utc_iso() -> str` (L64)
- `class SupportsPRReview(Protocol)` (L68)
  - `list_pr_comments(self, repo_slug: str, pr_number: int) -> list[PRReviewComment]`
  - `post_pr_line_comment(self, repo_slug: str, pr_number: int, commit_id: str, path: str, line: int, body: str) -> PRReviewComment`
  - `resolve_pr_thread(self, repo_slug: str, pr_number: int, thread_id: str, resolved: bool) -> None`
  - `submit_pr_review(self, repo_slug: str, pr_number: int, event: str, body: str, comments: list[dict[str, Any]] | None = None) -> ForgeComment`
- `class SupportsCILogs(Protocol)` (L86)
  - `get_ci_job_log(self, repo_slug: str, job_id: str) -> str`
  - `rerun_ci_job(self, repo_slug: str, job_id: str) -> bool`
- `class ForgeCapability(Flag)` (L91)
- `class ForgeAdapter(ABC)` (L100)
  - **Fields:** `provider_id: str; account: ForgeAccount`
  - `__init__(self, account: ForgeAccount) -> None`
  - `close(self) -> None`
  - `capabilities(self) -> ForgeCapability`
  - `supported_review_actions(self) -> frozenset[str]`
  - `authenticate(self) -> None`
  - `list_pull_requests(self, owner: str, repo: str, state: str = 'open') -> list[PullRequest]`
  - `create_pull_request(self, owner: str, repo: str, *, title: str, source_branch: str, target_branch: str, description: str = '') -> PullRequest`
  - `submit_review(self, owner: str, repo: str, number: int, *, action: str, body: str = '') -> None`
  - `get_ci_status(self, owner: str, repo: str, ref: str) -> CIStatus`
  - `list_issues(self, owner: str, repo: str, state: str = 'open') -> list[Issue]`
  - `get_pull_request(self, owner: str, repo: str, pr_id: str) -> PullRequest`
  - `get_issue(self, owner: str, repo: str, issue_id: str) -> Issue`
  - `get_primary_email(self) -> str | None`
  - `get_avatar_url(self) -> str | None`
  - `get_conversation_thread(self, repo_slug: str, target_type: str, target_id: int | str) -> ConversationThread`
  - `post_comment(self, repo_slug: str, target_type: str, target_id: int | str, body: str, in_reply_to_id: str | None = None, *, file_path: str | None = None, diff_line: int | None = None) -> ForgeComment`
  - `edit_comment(self, repo_slug: str, target_type: str, comment_id: str, new_body: str, is_op: bool = False, number: int | str | None = None) -> ForgeComment`
  - `delete_comment(self, repo_slug: str, target_type: str, comment_id: str, *, number: int | str | None = None) -> bool`
  - `toggle_reaction(self, repo_slug: str, subject_type: str, subject_id: str, reaction_code: str, currently_reacted: bool, reaction_id: str | None = None, *, number: int | str | None = None) -> tuple[ReactionSummary, ...]`
  - `set_thread_resolved(self, repo_slug: str, pr_number: int, thread_id: str, resolved: bool) -> bool`
  - `submit_pr_review(self, repo_slug: str, pr_number: int, event: str, body: str, comments: list[dict[str, Any]] | None = None) -> ForgeComment`
  - `toggle_task_list_item(self, repo_slug: str, target_type: str, comment_id: str, current_body: str, item_index: int, checked: bool, *, is_op: bool = False, number: int | str | None = None) -> ForgeComment`
  - `list_pr_comments(self, repo_slug: str, pr_number: int) -> list[PRReviewComment]`
  - `post_pr_line_comment(self, repo_slug: str, pr_number: int, commit_id: str, path: str, line: int, body: str) -> PRReviewComment`
  - `resolve_pr_thread(self, repo_slug: str, pr_number: int, thread_id: str, resolved: bool) -> None`
  - `get_ci_job_log(self, repo_slug: str, job_id: str) -> str`
  - `rerun_ci_job(self, repo_slug: str, job_id: str) -> bool`
  - `get_mention_candidates(self, repo_slug: str, partial: str = '') -> list[MentionCandidate]`

### `src/wrench/forge/exceptions.py` (46 lines)
- `class ForgeError(Exception)` (L4)
- `class ForgeAdapterNotFoundError(ForgeError)` (L8)
  - `__init__(self, provider: str)`
- `class ForgeUnreachableError(ForgeError)` (L16)
  - `__init__(self, instance_url: str, cause: str)`
- `class ForgeAuthenticationError(ForgeError)` (L25)
- `class ForgeInsufficientScopeError(ForgeError)` (L29)
  - `__init__(self, message: str, *, scope_hint: str = '')`
- `class ForgeRateLimitedError(ForgeError)` (L37)
  - `__init__(self, retry_after_seconds: int)`
- `class ForgeCapabilityNotSupportedError(ForgeError)` (L45)

### `src/wrench/forge/models.py` (84 lines)
- `@dataclass class PullRequest` (L17)
  - **Fields:** `id: str; title: str; description: str; source_branch: str; target_branch: str; state: str; url: str; author: str; created_at: str; author_avatar_url: str | None = None`
- `@dataclass class Issue` (L33)
  - **Fields:** `id: str; title: str; description: str; state: str; url: str; author: str; created_at: str; author_avatar_url: str | None = None`
- `@dataclass class CIStatus` (L47)
  - **Fields:** `state: str; url: str | None = None; description: str | None = None`
- `@dataclass class RepoMetadata` (L56)
  - **Fields:** `owner: str; repo: str; default_branch: str; is_mirror: bool = False; mirror_source_url: str | None = None; is_readonly: bool = False; description: str | None = None`
- `@dataclass class ForgeAccount` (L69)
  - **Fields:** `id: int; provider: str; instance_url: str; label: str; username: str | None; secret_service_key: str; tls_ca_bundle_path: str | None = None; tls_insecure: bool = False`

### `src/wrench/forge/oauth/github_device_flow.py` (209 lines)
- `@dataclass class DeviceFlowCodes` (L22)
  - **Fields:** `device_code: str; user_code: str; verification_uri: str; interval: int; expires_in: int`
- `def request_device_code(client_id: str, scope: str = 'repo workflow', instance_url: str = 'https://github.com') -> DeviceFlowCodes` (L52)
- `def poll_for_token(client_id: str, device_code: str, interval: int, expires_in: int, cancel_event: threading.Event, instance_url: str = 'https://github.com') -> str` (L122)

### `src/wrench/forge/registry.py` (240 lines)
- `def discover_adapters() -> dict[str, type[ForgeAdapter]]` (L40)
- `def get_adapter_class(provider: str) -> type[ForgeAdapter]` (L79)
- `def is_forge_enabled(repo_path: str | None = None) -> bool` (L88)
- `def is_provider_enabled(provider: str, repo_path: str | None = None) -> bool` (L99)
- `def get_adapter_for_account(account: ForgeAccount, repo_path: str | None = None, check_enabled: bool = False) -> ForgeAdapter | None` (L112)
- `def clear_adapter_cache() -> None` (L130)
- `def close_avatar_http_client() -> None` (L166)
- `def fetch_avatar_bytes(url: str, headers: dict[str, str] | None = None, timeout: float = 10.0) -> bytes` (L188)

### `src/wrench/storage/__init__.py` (12 lines)
- `def get_connection(*args, **kwargs)` (L6)

### `src/wrench/storage/cache.py` (481 lines)
- `def parse_closing_issue_refs(commit_message: str) -> list[int]` (L47)
- `def serialize_thread(thread: ConversationThread) -> str` (L168)
- `def deserialize_thread(raw_json: str) -> ConversationThread` (L182)
- `def save_cached_conversation_thread(conn: sqlite3.Connection, *, repo_path: str, forge_type: str, thread: ConversationThread) -> None` (L196)
- `def get_cached_conversation_thread(conn: sqlite3.Connection, *, repo_path: str, forge_type: str, target_type: str, target_id: int | str) -> ConversationThread | None` (L229)
- `def upsert_mention_items(conn: sqlite3.Connection, repo_path: str, items: list[dict[str, Any]]) -> None` (L251)
- `def index_issues(conn: sqlite3.Connection, repo_path: str, issues: list[Issue]) -> None` (L295)
- `def index_pull_requests(conn: sqlite3.Connection, repo_path: str, prs: list[PullRequest]) -> None` (L316)
- `def index_participants(conn: sqlite3.Connection, repo_path: str, handles: list[str], display_names: dict[str, str] | None = None) -> None` (L337)
- `def query_mention_candidates(conn: sqlite3.Connection, repo_path: str, trigger: str, query: str = '', limit: int = 20) -> list[MentionCandidate]` (L359)
- `def get_mention_item(conn: sqlite3.Connection, repo_path: str, item_key: str, kind: str | None = None) -> dict[str, Any] | None` (L434)

### `src/wrench/storage/db.py` (183 lines)
- `def take_corruption_notice() -> Path | None` (L22)
- `def get_connection() -> sqlite3.Connection` (L39)
- `def run_migrations(conn: sqlite3.Connection) -> None` (L65)

### `src/wrench/storage/forge_accounts.py` (322 lines)
- `@dataclass class ForgeAccountRecord` (L17)
  - **Fields:** `id: int; provider: str; instance_url: str; label: str; username: str | None; created_at: str; tls_ca_bundle_path: str | None = None; tls_insecure: bool = False`
- `@dataclass class RepoForgeLink` (L31)
  - **Fields:** `repo_id: int; forge_account_id: int; remote_name: str; owner_slug: str; repo_slug: str`
- `def add_account(conn: sqlite3.Connection, provider: str, instance_url: str, label: str, username: str | None, token: str, *, tls_ca_bundle_path: str | None = None, tls_insecure: bool = False) -> int` (L39)
- `def list_accounts(conn: sqlite3.Connection, provider: str | None = None) -> list[ForgeAccountRecord]` (L91)
- `def get_account_secret_key(conn: sqlite3.Connection, account_id: int) -> str | None` (L121)
- `def get_account_full(conn: sqlite3.Connection, account_id: int) -> ForgeAccount | None` (L131)
- `def update_account(conn: sqlite3.Connection, account_id: int, *, label: str, username: str | None = None, tls_ca_bundle_path: str | None = None, tls_insecure: bool = False) -> None` (L155)
- `def update_username(conn: sqlite3.Connection, account_id: int, username: str) -> None` (L175)
- `def remove_account(conn: sqlite3.Connection, account_id: int) -> None` (L185)
- `def link_repo_to_account(conn: sqlite3.Connection, repo_id: int, forge_account_id: int, remote_name: str, owner_slug: str, repo_slug: str) -> None` (L205)
- `def unlink_repo_account(conn: sqlite3.Connection, repo_id: int, remote_name: str) -> None` (L228)
- `def get_link_for_remote(conn: sqlite3.Connection, repo_id: int, remote_name: str) -> RepoForgeLink | None` (L238)
- `def list_links_for_repo(conn: sqlite3.Connection, repo_id: int) -> list[RepoForgeLink]` (L260)
- `def find_link_by_path(conn: sqlite3.Connection, owner_slug: str, repo_slug: str, candidate_account_ids: list[int] | None = None) -> RepoForgeLink | None` (L282)
- `def get_remote_slug(conn: sqlite3.Connection, repo_id: int, remote_name: str) -> tuple[str, str] | None` (L316)

### `src/wrench/storage/health.py` (104 lines)
- `def check_database_health(conn: sqlite3.Connection) -> dict[str, Any]` (L17)
- `def repair_database(db_path: Path | str) -> sqlite3.Connection` (L46)
- `def garbage_collect_snapshots(repo_path: Path | str, conn: sqlite3.Connection) -> int` (L67)

### `src/wrench/storage/repo_registry.py` (185 lines)
- `@dataclass class RepoRecord` (L15)
  - **Fields:** `id: int; path: str; display_name: str; last_branch: str | None; last_opened_at: str | None; is_missing: bool; created_at: str`
- `def add_repo(conn: sqlite3.Connection, path: str, display_name: str | None = None) -> int` (L37)
- `def list_repos(conn: sqlite3.Connection) -> list[RepoRecord]` (L63)
- `def get_repo_by_path(conn: sqlite3.Connection, path: str) -> RepoRecord | None` (L72)
- `def get_repo_by_id(conn: sqlite3.Connection, repo_id: int) -> RepoRecord | None` (L78)
- `def remove_repo(conn: sqlite3.Connection, path_or_id: str | int) -> None` (L84)
- `def touch_repo(conn: sqlite3.Connection, path_or_id: str | int) -> None` (L94)
- `def update_last_opened(conn: sqlite3.Connection, path_or_id: str | int) -> None` (L111)
- `def update_last_branch(conn: sqlite3.Connection, path_or_id: str | int, branch: str) -> None` (L115)
- `def mark_missing(conn: sqlite3.Connection, path_or_id: str | int) -> None` (L130)
- `def clear_missing(conn: sqlite3.Connection, path_or_id: str | int) -> None` (L139)
- `def relocate_repo(conn: sqlite3.Connection, old_path_or_id: str | int, new_path: str) -> None` (L149)
- `def sync_missing_flags(conn: sqlite3.Connection) -> list[RepoRecord]` (L174)

### `src/wrench/storage/session_storage.py` (98 lines)
- `def save_session(conn: sqlite3.Connection, session_name: str, repo_paths: list[str] | tuple[str, ...], active_index: int = 0, tabs: list[dict[str, Any]] | tuple[dict[str, Any], ...] = ()) -> None` (L23)
- `def load_session(conn: sqlite3.Connection, session_name: str) -> WorkspaceSession | None` (L51)
- `def list_sessions(conn: sqlite3.Connection) -> list[str]` (L85)
- `def delete_session(conn: sqlite3.Connection, session_name: str) -> bool` (L91)

### `src/wrench/storage/settings.py` (103 lines)
- `def get_setting(conn: sqlite3.Connection, key: str) -> str | None` (L30)
- `def set_setting(conn: sqlite3.Connection, key: str, value: str) -> None` (L60)
- `def delete_setting(conn: sqlite3.Connection, key: str) -> None` (L86)

### `src/wrench/storage/settings_registry.py` (802 lines)
- `class SettingsRegistry(QObject)` (L65)
  - **Signals:** `setting_changed = Signal(str, object, object)`
  - `__init__(self, conn: sqlite3.Connection | None = None) -> None`
  - `register(self, spec: SettingSpec) -> None`
  - `get_spec(self, key: str) -> SettingSpec | None`
  - `has_explicit_setting(self, key: str, repo_path: str | None = None) -> bool`
  - `list_specs(self, category: str | None = None) -> list[SettingSpec]`
  - `list_categories(self) -> list[str]`
  - `get(self, key: str, repo_path: str | None = None) -> Any`
  - `get_bool(self, key: str, repo_path: str | None = None) -> bool`
  - `is_enabled(self, key: str, repo_path: str | None = None) -> bool`
  - `get_int(self, key: str, repo_path: str | None = None) -> int`
  - `get_str(self, key: str, repo_path: str | None = None) -> str`
  - `set(self, key: str, value: Any, repo_path: str | None = None) -> None`
  - `set_value(self, key: str, value: Any, repo_path: str | None = None) -> None`
  - `reset_key(self, key: str, repo_path: str | None = None) -> None`
  - `reset_category(self, category: str, repo_path: str | None = None) -> None`
  - `reset_all(self, repo_path: str | None = None) -> None`
  - `undo_last_change(self) -> tuple[str, Any] | None`
  - `redo_last_change(self) -> tuple[str, Any] | None`
  - `list_recent_changes(self, limit: int = 50) -> list[SettingDelta]`
  - `revert_specific_change(self, change_id: int) -> None`
  - `apply_preset(self, preset_name: str, repo_path: str | None = None) -> None`
  - `apply_minimalist_local_only_preset(self, repo_path: str | None = None) -> None`
  - `export_json(self, file_path: str | Path) -> None`
  - `import_json(self, file_path: str | Path) -> None`
- `def peek_settings_registry() -> SettingsRegistry | None` (L780)
- `def get_settings_registry(conn: sqlite3.Connection | None = None) -> SettingsRegistry` (L785)

### `src/wrench/storage/settings_types.py` (56 lines)
- `class SettingType(str, Enum)` (L13)
- `class SettingScope(str, Enum)` (L21)
- `class SettingTier(str, Enum)` (L26)
- `@dataclass class SettingSpec` (L32)
  - **Fields:** `key: str; category: str; label: str; description: str; setting_type: SettingType; default: Any; scope: SettingScope = SettingScope.REPO_OVERRIDABLE; choices: tuple[str, ...] = (); min_value: int | None = None; max_value: int | None = None; parent_toggle_key: str | None = None; tier: SettingTier = SettingTier.ADVANCED; requires_restart: bool = False`
- `@dataclass class SettingDelta` (L49)
  - **Fields:** `change_id: int; timestamp: str; repo_path: str | None; key: str; old_value: Any; new_value: Any; undone: bool = False`

### `src/wrench/storage/snapshots.py` (116 lines)
- `@dataclass class SnapshotRecord` (L10)
  - **Fields:** `id: int; repo_id: int; ref_name: str; trigger_type: str; is_manual: bool; label: str | None; created_at: str; untracked_archive_path: str | None`
- `@dataclass class SnapshotSettingsRecord` (L22)
  - **Fields:** `repo_id: int; trigger_on_commit: bool; trigger_on_timer: bool; timer_interval_minutes: int; trigger_before_risky_op: bool; max_count: int; max_age_days: int | None; untracked_capture_mode: str; untracked_per_file_cap_mb: int; untracked_total_cap_mb: int`
- `def insert_snapshot(conn: sqlite3.Connection, *, repo_id: int, ref_name: str, trigger_type: str, is_manual: bool = False, label: str | None = None, untracked_archive_path: str | None = None) -> int` (L35)
- `def list_snapshots(conn: sqlite3.Connection, repo_id: int) -> list[SnapshotRecord]` (L56)
- `def delete_snapshot(conn: sqlite3.Connection, snapshot_id: int) -> None` (L77)
- `def get_snapshot_settings(conn: sqlite3.Connection, repo_id: int) -> SnapshotSettingsRecord | None` (L83)
- `def ensure_snapshot_settings(conn: sqlite3.Connection, repo_id: int) -> SnapshotSettingsRecord` (L104)

### `src/wrench/ui/icons.py` (297 lines)
- `def list_available_icons() -> set[str]` (L256)
- `def get_pixmap(name: str, color: str = DEFAULT_ICON_COLOR, size: int = 16) -> QPixmap` (L265)
- `def get_icon(name: str, color: str = DEFAULT_ICON_COLOR, size: int = 16) -> QIcon` (L294)

### `src/wrench/ui/main_window.py` (3659 lines)
- `class MainWindow(_PreferencesMixin, _ConsoleMixin, _SessionMixin, _TabsMixin, _RepoContextMixin, QMainWindow)` (L288)
  - `__init__(self, conn: Any = None, parent = None)`
  - `moveEvent(self, event) -> None`
  - `restart_snapshot_timer(self) -> None`
  - `request_restart(self) -> bool`

### `src/wrench/ui/theme.py` (1357 lines)
- `def is_dark_theme(widget_or_palette: QWidget | QPalette | None = None) -> bool` (L26)
- `def create_pastel_light_palette() -> QPalette` (L139)
- `def create_pastel_dark_palette() -> QPalette` (L162)
- `def build_catppuccin_palette(theme_name: str = 'mocha') -> QPalette` (L185)
- `def get_current_font_size_pt() -> int` (L248)
- `def scaled_font_pt(delta: int = 0, *, minimum: int = 8) -> int` (L253)
- `def get_global_catppuccin_qss(theme_name: str = 'mocha', font_size_pt: int | None = None) -> str` (L258)
- `def normalize_theme_mode(mode: str | None, *, target: str = 'canonical') -> str` (L399)
- `def repolish_widget(widget: QWidget | None) -> None` (L407)
- `def set_stylesheet_if_changed(widget: QWidget | None, qss: str) -> None` (L428)
- `def apply_theme(app: QApplication, mode: str, *, font_size_pt: int | None = None) -> None` (L445)
- `def get_badge_colors(change_type: str, is_dark: bool) -> tuple[str, str]` (L652)
- `def get_graph_lane_color(index: int, is_dark: bool) -> str` (L730)
- `def get_graph_lane_qcolor(index: int, is_dark: bool) -> QColor` (L736)
- `def get_ref_badge_color(kind: str, is_dark: bool) -> str` (L757)
- `def get_ref_badge_qcolor(kind: str, is_dark: bool) -> QColor` (L763)
- `def get_banner_style(level: str, is_dark: bool) -> dict[str, str]` (L786)
- `def get_remote_badge_colors(is_dark: bool) -> tuple[str, str]` (L822)
- `def get_info_popover_style(is_dark: bool) -> str` (L848)
- `def get_merge_mode_color(mode: str, is_dark: bool) -> str` (L868)
- `def get_primary_button_style(is_dark: bool) -> str` (L910)
- `def get_secondary_button_style(is_dark: bool, *, compact: bool = False, bold: bool = False) -> str` (L943)
- `def get_icon_button_style(is_dark: bool, *, rounded: bool = False) -> str` (L982)
- `def get_status_pill_style(kind: str, is_dark: bool) -> dict[str, str]` (L1011)
- `def get_tree_widget_qss(is_dark: bool) -> str` (L1041)
- `def get_settings_badge_qss(is_dark: bool) -> str` (L1060)
- `def get_signature_badge_qss(state: str, is_dark: bool) -> str` (L1086)
- `def get_worktree_status_color(kind: str, is_dark: bool) -> str` (L1109)
- `def get_remote_status_color(is_reachable: bool | None, is_dark: bool) -> QColor` (L1152)
- `def get_avatar_bg_color(identifier: str, is_dark: bool) -> str` (L1195)
- `def get_avatar_fg_color(is_dark: bool) -> str` (L1202)
- `def get_readonly_field_qss(is_dark: bool, *, placeholder: bool = False) -> str` (L1238)
- `def get_drawer_grip_qss(is_dark: bool) -> str` (L1275)
- `def get_repo_switcher_tokens(is_dark: bool) -> dict[str, str]` (L1317)
- `def get_toolbar_button_qss(is_dark: bool, *, icon_only: bool = False) -> str` (L1333)
- `def get_repo_switcher_search_box_qss(is_dark: bool, *, focused: bool = False) -> str` (L1348)

### `src/wrench/ui/workers.py` (259 lines)
- `def set_activity_log(log: Any) -> None` (L24)
- `def clear_activity_log(expected_log: Any = None) -> None` (L30)
- `class GitOperationWorker(QObject)` (L105)
  - **Signals:** `finished = Signal(object); failed = Signal(Exception); progress = Signal(int)`
  - `__init__(self, fn: Callable[..., Any], *args: Any, cancel_event: threading.Event | None = None, **kwargs: Any)`
  - `run(self) -> None`
- `class WorkerThread(threading.Thread)` (L144)
  - `__init__(self, fn: Callable[..., Any], args: tuple[Any, ...], kwargs: dict[str, Any], op_name: str = '', on_finished: Callable[[Any], None] | None = None, on_failed: Callable[[Exception], None] | None = None, on_progress: Callable[[int], None] | None = None, cancel_event: threading.Event | None = None)`
  - `run(self) -> None`
  - `isRunning(self) -> bool`
  - `wait(self, timeout: float | None = None) -> bool`
  - `quit(self) -> None`
- `def wait_for_active_workers(timeout: float = 2.0) -> bool` (L226)
- `def run_in_background(fn: Callable[..., Any], *args: Any, op_name: str = '', on_finished: Callable[[Any], None] | None = None, on_failed: Callable[[Exception], None] | None = None, on_progress: Callable[[int], None] | None = None, cancel_event: threading.Event | None = None, **kwargs: Any) -> WorkerThread` (L236)

### `src/wrench/watcher/inotify_watcher.py` (758 lines)
- `def stop_all_active_watchers() -> None` (L245)
- `class RepoWatcher(QObject)` (L255)
  - **Signals:** `status_changed = Signal(); adaptive_fallback_activated = Signal(str, str); repo_missing = Signal(str)`
  - `__init__(self, repo_path: Path | str, on_change = None, parent = None, debounce_ms: int | None = None, settings_registry: SettingsRegistry | None = None)`
  - `status_info(self) -> WatcherStatusInfo`
  - `suspend(self) -> None`
  - `resume(self, grace_ms: int = 150) -> None`
  - `start(self) -> None`
  - `wait_until_ready(self, timeout: float = 3.0) -> bool`
  - `stop(self) -> None`

### `src/wrench/watcher/polling_fallback.py` (116 lines)
- `class PollingFallback(QObject)` (L19)
  - `__init__(self, repo_path: Path, signal: Signal, parent = None, interval_ms: int = 2000, git_dir: Path | None = None, on_missing: Callable[[], None] | None = None)`
  - `start(self) -> None`
  - `stop(self) -> None`
