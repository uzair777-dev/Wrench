# Wrench Auto-Generated Full Repository Symbol Map (`dev/REPO_MAP.md`)

> Generated from `src/wrench/` at git HEAD `3c14a07` by
> `scripts/generate_repo_map.py`. Treat every dataclass field, `Signal`,
> `SettingsRegistry` key, and signature below as live ground truth.

---

## 1. Registered `SettingsRegistry` Keys (Do Not Duplicate)

- **Blame & Search:** `blame.enabled` (`True`), `search.pickaxe.enabled` (`True`)
- **Branches & Stacks:** `reset.show_visual_preview_dialog` (`True`), `rebase.interactive_ui.enabled` (`True`), `rebase.autostash` (`True`), `rebase.autosquash` (`True`), `rebase.conflict_prediction_enabled` (`True`), `stacks.enabled` (`True`)
- **Commit Graph:** `graph.show_lanes` (`True`), `graph.lane_width_px` (`16`), `graph.row_height_px` (`28`), `graph.date_format` (`'relative'`), `graph.show_avatars` (`True`), `graph.sort_order` (`'topo'`), `graph.cherry_pick_revert.enabled` (`True`), `graph.cherry_pick_revert.default_no_commit` (`False`), `graph.cherry_pick_revert.record_origin_x` (`True`), `graph.include_remote_branches` (`True`), `graph.show_wip_row` (`True`)
- **Custom Actions & Shortcuts:** `shortcuts.vim_mode_enabled` (`False`), `custom_actions.enabled` (`True`)
- **Diff & Merge:** `diff.context_lines` (`3`), `diff.ignore_whitespace_mode` (`'none'`), `merge.default_strategy` (`'merge'`), `merge.builtin_3way_tool.enabled` (`True`)
- **Forges & CI:** `forge.enabled` (`True`), `forge.github.enabled` (`True`), `forge.gitlab.enabled` (`True`), `forge.forgejo.enabled` (`True`), `forge.bitbucket.enabled` (`True`), `forge.ci_badges.enabled` (`True`), `forge.poll_interval_seconds` (`120`), `forge.allow_third_party_entrypoint_plugins` (`True`), `credentials.multi_account_rules.enabled` (`True`), `forge.assisted_setup.enabled` (`True`), `forge.conversation_threads_enabled` (`True`), `forge.commit_conversations_enabled` (`True`), `forge.review_comments_enabled` (`True`), `forge.reactions_enabled` (`True`), `forge.comment_edit_delete_enabled` (`True`), `forge.mention_autocomplete_enabled` (`True`), `forge.commit_mention_autocomplete` (`True`), `forge.cross_reference_links_enabled` (`True`), `forge.pr_inline_comments.enabled` (`True`), `forge.ci_log_streaming.enabled` (`True`)
- **General & UI:** `ui.theme_mode` (`'system'`), `ui.font_size_pt` (`10`), `ui.confirm_destructive_actions` (`True`), `ui.avatars_gravatar` (`False`), `ui.session_state` (`True`), `ui.humor_lines` (`True`), `ui.activity_dock.max_lines` (`500`), `ui.show_cli_preview_in_dialogs` (`True`), `workspace.restore_session_on_startup` (`True`), `ui.settings_view_mode` (`'normal'`), `repo.recent_max_count` (`20`), `repo.auto_discovery.enabled` (`True`), `help.tooltip_mode` (`'beginner_rich'`), `help.tooltip_delay_ms` (`500`), `workspace.named_sessions.enabled` (`True`), `ui.history_three_column_layout` (`True`), `ui.show_context_header_bar` (`True`), `ui.show_empty_state_launchpad` (`True`), `ui.terminal_drawer_height_px` (`168`), `ui.activity_log_height_px` (`160`), `ui.undo_toast.enabled` (`True`), `ui.undo_toast.duration_ms` (`8000`), `ui.tabs_show_repo_name_mode` (`'always'`), `ui.multi_repo_workspace.enabled` (`True`), `ui.repo_launchpad_tab.enabled` (`True`), `ui.progress_dialog_auto_expand_logs_on_error` (`True`)
- **Hooks & Signing:** `hooks.enabled` (`True`), `signing.enabled` (`False`), `signing.format` (`'auto'`), `signing.key_id_or_path` (`''`), `signing.sign_commits_by_default` (`True`), `signing.sign_tags_by_default` (`True`), `signing.gui_askpass_fallback.enabled` (`True`), `signing.verify_badges_in_graph.enabled` (`True`)
- **Remotes & LFS:** `remote.auto_fetch.enabled` (`True`), `remote.auto_fetch.interval_seconds` (`180`), `remote.pull_default_mode` (`'ff-only'`), `remote.force_push_mode` (`'force-with-lease'`), `remote.prune_on_fetch` (`True`), `lfs.enabled` (`True`), `clone.default_filter_mode` (`'none'`)
- **Safety & Backups:** `safety.commit_partially_staged_mode` (`'prompt'`), `safety.auto_stage_hook_modifications` (`True`), `safety.precommit_tool_search_paths` (`True`), `safety.pre_op_snapshot.enabled` (`True`), `safety.scheduled_backups.enabled` (`False`), `safety.op_log_undo_enabled` (`True`), `stash.ui.enabled` (`True`), `stash.confirm_before_drop` (`True`), `desktop.system_tray.enabled` (`True`), `safety.op_log_restore_fidelity` (`'ref_only'`), `reflog.inspector_ui.enabled` (`True`), `reflog.max_entries` (`250`), `recovery.keep_out_of_standard_backup_archive` (`True`), `recovery.mommy_scolding_persona.enabled` (`True`), `recovery.live_background_health_pulse.enabled` (`True`)
- **Staging & Commits:** `staging.line_staging.enabled` (`True`), `commit.subject_max_length_guide` (`50`), `commit.body_wrap_column` (`72`), `commit.auto_stage_all_if_empty` (`False`), `commit.undo_button.enabled` (`True`)
- **Watcher & Performance:** `watcher.inotify.enabled` (`True`), `watcher.debounce_ms` (`300`), `watcher.refresh_on_window_focus` (`True`), `watcher.lock_recovery_prompt.enabled` (`True`), `performance.worker_thread_count` (`4`), `performance.max_diff_file_size_kb` (`2048`), `watcher.monorepo_adaptive_fallback.enabled` (`True`), `performance.graph_page_size` (`500`), `maintenance.auto_commit_graph.enabled` (`True`), `performance.async_diff_loading.enabled` (`True`), `performance.diff_switch_coalesce_ms` (`35`), `performance.ref_metadata_cache.enabled` (`True`), `performance.activity_log_batch_flush.enabled` (`True`)
- **Worktrees & Submodules:** `worktrees.enabled` (`True`), `worktrees.bare_hub.enabled` (`True`), `worktrees.path_template` (`'../{repo_name}-{branch_slug}'`), `worktrees.cross_cherry_pick.enabled` (`True`), `submodules.enabled` (`True`), `submodules.auto_init` (`True`), `monorepo.sparse_checkout_ui.enabled` (`True`)

---

## 2. Public Modules, Dataclasses, Signals & Signatures

### `src/wrench/app.py` (200 lines)
- `def setup_logging(debug: bool = False, *, detailed: bool = False, trace_file: str | None = None, install_hooks: bool = True)` (L26)
- `def build_arg_parser() -> argparse.ArgumentParser` (L66)
- `def main()` (L95)

### `src/wrench/core/backup.py` (23 lines)
- `def create_backup(repo_path: Path, output_path: Path) -> None` (L10)
- `def restore_backup(bundle_path: Path, dest_path: Path) -> None` (L18)

### `src/wrench/core/bundles.py` (93 lines)
- `def create_bundle(repo, output_path: Path | str, revs: list[str] | None = None) -> Path` (L12)
- `def verify_bundle(bundle_path: Path | str, repo = None) -> bool` (L29)
- `def unbundle(repo, bundle_path: Path | str) -> list[str]` (L40)
- `def get_bundle_info(bundle_path: Path | str, repo = None) -> BundleInfo` (L55)

### `src/wrench/core/crash_handler.py` (145 lines)
- `def set_active_window(window: Any) -> None` (L22)
- `def save_emergency_session(error: Exception | str, tb_str: str, repo_path: str | None = None) -> Path` (L28)
- `def install_crash_handler(window: Any = None) -> None` (L137)

### `src/wrench/core/detailed_telemetry.py` (306 lines)
- `def is_detailed_telemetry_active() -> bool` (L40)
- `class DetailedDiagnosticFormatter(logging.Formatter)` (L57)
  - `format(self, record: logging.LogRecord) -> str`
- `def emit_telemetry(subsystem: str, event: str, message: str, **fields: Any) -> None` (L96)
- `def install_detailed_excepthooks() -> None` (L169)
- `def install_pygit2_traces() -> None` (L184)
- `def install_detailed_telemetry(trace_file: str | None = None, *, install_hooks: bool = True) -> None` (L250)
- `def shutdown_detailed_telemetry() -> None` (L275)
- `def env_flag(name: str, default: bool = False) -> bool` (L298)
- `def elapsed_ms(start: float) -> float` (L305)

### `src/wrench/core/discovery.py` (73 lines)
- `def discover_repos(root: Path | str, *, max_depth: int = 3, cancel_event: threading.Event | None = None, on_progress: Callable[[int], None] | None = None) -> list[Path]` (L20)

### `src/wrench/core/engine.py` (2593 lines)
- `@dataclass class FileChange` (L65)
  - **Fields:** `path: str; change_type: str; old_path: str | None = None; is_partially_staged: bool = False`
  - `status_code(self) -> str`
- `@dataclass class FileStatusInfo` (L78)
  - **Fields:** `path: str; staged_code: str; unstaged_code: str; is_partially_staged: bool; is_untracked: bool = False; staged_hunks_count: int = 0; unstaged_hunks_count: int = 0`
  - `composite_badge(self) -> str`
- `@dataclass class RepoStatus` (L98)
  - **Fields:** `staged: list[FileChange]; unstaged: list[FileChange]; untracked: list[str]; current_branch: str | None; is_detached: bool; ahead: int; behind: int; has_conflicts: bool; detached_head_sha: str | None = None; head_sha: str | None = None; merge_in_progress: bool = False; rebase_in_progress: bool = False; partially_staged: list[FileChange] = field(default_factory=list); is_bare: bool = False; is_bare_hub: bool = False`
  - `branch_name(self) -> str | None`
  - `is_detached_head(self) -> bool`
  - `partially_staged_paths(self) -> set[str]`
- `@dataclass class FileStat` (L129)
  - **Fields:** `path: str; change_type: str; additions: int; deletions: int`
- `@dataclass class RefLabel` (L139)
  - **Fields:** `name: str; kind: str`
- `@dataclass class Commit` (L147)
  - **Fields:** `sha: str; message: str; author_name: str; author_email: str; author_date: str; parent_shas: list[str]; refs: list[RefName] = field(default_factory=list)`
  - `author(self) -> str`
  - `hex(self) -> str`
- `@dataclass class BlameLine` (L166)
  - **Fields:** `line_no: int; commit_sha: str; author: str; line_content: str`
- `@dataclass class DiffLine` (L174)
  - **Fields:** `content: str; origin: str; old_lineno: int | None; new_lineno: int | None`
- `@dataclass class Hunk` (L182)
  - **Fields:** `id: str; old_start: int; old_count: int; new_start: int; new_count: int; lines: list[DiffLine]`
- `@dataclass class Diff` (L192)
  - **Fields:** `path: str; is_binary: bool; hunks: list[Hunk]; is_truncated: bool = False; total_lines: int = 0; truncated_reason: str | None = None`
- `@dataclass class MergeResult` (L202)
  - **Fields:** `status: str; commit_sha: str | None = None; conflicted_files: list[str] = field(default_factory=list)`
- `@dataclass class RebaseResult` (L209)
  - **Fields:** `status: str; conflicted_files: list[str] = field(default_factory=list)`
- `@dataclass class Remote` (L215)
  - **Fields:** `name: str; url: str`
- `@dataclass class ReflogEntry` (L221)
  - **Fields:** `sha: str; message: str; timestamp: str`
- `@dataclass class Submodule` (L228)
  - **Fields:** `path: str; url: str; initialized: bool`
- `@dataclass class SubmoduleStatus` (L235)
  - **Fields:** `path: str; current_commit: str; is_dirty: bool`
- `@dataclass class LogFilter` (L242)
  - **Fields:** `author: str | None = None; message_substring: str | None = None; date_from: str | None = None; date_to: str | None = None; path: str | None = None`
- `@dataclass class CloneResult` (L251)
  - **Fields:** `path: Path`
- `@dataclass class RemoteInfo` (L258)
  - **Fields:** `name: str; url: str; last_fetch_at: str | None = None; is_reachable: bool | None = None`
  - `fetch_url(self) -> str`
- `class RepoHandle` (L271)
  - `__init__(self, pygit2_repo: pygit2.Repository | str | Path, path: Path | str | None = None)`
  - `reload(self) -> None`
- `def init_repo(path: Path | str) -> RepoHandle` (L358)
- `def clone_repo(url: str, dest: Path | str, *, progress_cb = None, cancel_event = None, branch: str | None = None, recursive: bool = False, filter_spec: str | None = None, sparse: bool = False) -> CloneResult` (L364)
- `def open_repo(path: Path | str, *, configure_credentials: bool = True) -> RepoHandle` (L391)
- `def get_status(repo: RepoHandle) -> RepoStatus` (L436)
- `def get_diff(repo: RepoHandle, path: str, *, staged: bool, max_lines: int | None = None, max_bytes: int | None = None) -> Diff` (L440)
- `def get_log(repo: RepoHandle, filter: LogFilter | None = None, *, limit: int = 100, offset: int = 0, all_refs: bool = False) -> list[Commit]` (L457)
- `def get_log_page(repo: RepoHandle, filter: LogFilter | None = None, *, limit: int = 500, cursor_sha: str | None = None, all_refs: bool = False) -> LogPage` (L468)
- `def iter_commits(repo: RepoHandle, *, all_refs: bool = False)` (L485)
- `def get_commit_diff(repo: RepoHandle, sha: str, path: str | None = None, *, max_lines: int | None = None, max_bytes: int | None = None) -> Diff` (L489)
- `def get_commit_file_stats(repo: RepoHandle, sha: str) -> list[FileStat]` (L506)
- `def get_ref_labels(repo: RepoHandle) -> dict[str, list[RefLabel]]` (L510)
- `def get_repo_refs_signature(repo: RepoHandle) -> tuple[str, bool, bool, str, str, str] | None` (L514)
- `def blame(repo: RepoHandle, path: str) -> list[BlameLine]` (L520)
- `def stage_file(repo: RepoHandle, path: str) -> None` (L524)
- `def unstage_file(repo: RepoHandle, path: str) -> None` (L555)
- `def stage_hunk(repo: RepoHandle, path: str, hunk_id: str) -> None` (L581)
- `def stage_lines(repo: RepoHandle, path: str, line_numbers: list[int]) -> None` (L600)
- `def commit(repo: RepoHandle, message: str, *, amend: bool = False, conn: sqlite3.Connection | None = None) -> str` (L687)
- `def list_branches(repo: RepoHandle, *, local: bool | None = None, remote: bool | None = None, include_remote: bool = False) -> list[str]` (L738)
- `def create_branch(repo: RepoHandle, name: str, *, from_ref: str = 'HEAD') -> None` (L771)
- `def switch_branch(repo: RepoHandle, name: str) -> None` (L775)
- `def delete_branch(repo: RepoHandle, name: str, *, force: bool = False) -> None` (L780)
- `def rename_branch(repo: RepoHandle, old: str, new: str) -> None` (L787)
- `def discard_file(repo: RepoHandle, path: str) -> None` (L791)
- `def stash_create(repo: RepoHandle, message: str | None = None) -> str` (L797)
- `def stash_pop(repo: RepoHandle, stash_id: str | int = 0) -> None` (L803)
- `def stash_apply(repo: RepoHandle, stash_id: str) -> None` (L808)
- `def stash_drop(repo: RepoHandle, stash_id: str) -> None` (L813)
- `def check_identity(repo_or_path: RepoHandle | Path | str) -> tuple[str, str]` (L817)
- `def set_identity(repo_or_path: RepoHandle | Path | str, name: str, email: str) -> None` (L822)
- `def normalize_account_routing_prefix(path_prefix: str) -> str` (L827)
- `def list_account_routing_rules(conn: sqlite3.Connection) -> list[Any]` (L833)
- `def add_account_routing_rule(conn: sqlite3.Connection, *, path_prefix: str, forge_account_id: str | None = None, git_user_name: str | None = None, git_user_email: str | None = None, ssh_key_path: str | None = None) -> int` (L839)
- `def update_account_routing_rule(conn: sqlite3.Connection, rule_id: int, *, path_prefix: str, forge_account_id: str | None = None, git_user_name: str | None = None, git_user_email: str | None = None, ssh_key_path: str | None = None) -> None` (L860)
- `def delete_account_routing_rule(conn: sqlite3.Connection, rule_id: int) -> None` (L883)
- `def resolve_account_routing_rule(repo_path: str, *, conn: sqlite3.Connection | None = None, ignore_enabled: bool = False) -> Any` (L889)
- `def list_forge_account_records(conn: sqlite3.Connection) -> list[Any]` (L902)
- `def get_reflog(repo: RepoHandle) -> list[ReflogEntry]` (L908)
- `def restore_to_ref(repo: RepoHandle, sha: str) -> None` (L912)
- `def push(repo: RepoHandle, remote: str, branch: str, *, force: bool = False, extra_config: dict[str, str] | None = None, timeout: float = 1800.0, progress_cb = None, cancel_event = None) -> None` (L916)
- `def push_incremental_batches(repo: RepoHandle, remote: str, branch: str, *, chunk_size: int = 20, force: bool = False, extra_config: dict[str, str] | None = None, progress_cb = None, cancel_event = None) -> None` (L939)
- `def pull(repo: RepoHandle, remote: str, branch: str, *, progress_cb = None, cancel_event = None) -> None` (L962)
- `def mark_remote_fetch_inflight(repo_path: Path | str, remote_name: str) -> None` (L991)
- `def fetch(repo: RepoHandle, remote: str, *, db_conn = None, progress_cb = None, cancel_event = None) -> None` (L1037)
- `def list_remotes(repo: RepoHandle, *, db_conn: sqlite3.Connection | None = None) -> list[RemoteInfo]` (L1088)
- `def probe_remotes_async(repo: RepoHandle, *, db_conn: sqlite3.Connection | None = None, on_complete: Callable[[], None] | None = None) -> threading.Thread` (L1206)
- `def add_remote(repo: RepoHandle, name: str, url: str, *, db_conn: sqlite3.Connection | None = None) -> None` (L1247)
- `def remove_remote(repo: RepoHandle, name: str) -> None` (L1274)
- `def set_remote_url(repo: RepoHandle, name: str, url: str) -> None` (L1283)
- `def get_remote_url(repo: RepoHandle, name: str) -> str` (L1295)
- `def count_unpushed_commits(repo: RepoHandle, remote: str, branch: str) -> int` (L1303)
- `def merge(repo: RepoHandle, source_branch: str) -> MergeResult` (L1316)
- `def merge_abort(repo: RepoHandle) -> None` (L1320)
- `def rebase(repo: RepoHandle, onto: str) -> RebaseResult` (L1325)
- `def rebase_continue(repo: RepoHandle) -> RebaseResult` (L1329)
- `def rebase_abort(repo: RepoHandle) -> None` (L1333)
- `def create_tag(repo: RepoHandle, name: str, target: str = 'HEAD') -> None` (L1338)
- `def check_repo_guard(repo: RepoHandle, timeout: float = 3.0)` (L1343)
- `def sweep_repo_debris(repo: RepoHandle) -> list[str]` (L1349)
- `def get_git_config(repo: RepoHandle | Path | str | None, key: str, scope: str = 'local') -> str | None` (L1356)
- `def set_git_config(repo: RepoHandle | Path | str | None, key: str, value: str, scope: str = 'local') -> None` (L1382)
- `def get_http_post_buffer(repo: RepoHandle | Path | str | None = None, scope: str = 'local') -> int | None` (L1401)
- `def set_http_post_buffer(repo: RepoHandle | Path | str | None, buffer_bytes: int, scope: str = 'local') -> None` (L1415)
- `def get_http_version(repo: RepoHandle | Path | str | None = None, scope: str = 'local') -> str | None` (L1424)
- `def set_http_version(repo: RepoHandle | Path | str | None, version: str, scope: str = 'local') -> None` (L1432)
- `def scan_unpushed_large_blobs(repo: RepoHandle, remote: str = 'origin', branch: str | None = None, threshold_mb: float = 50.0) -> list[tuple[str, float]]` (L1455)
- `class GitEngine(_LfsMixin, _SubmoduleMixin, _BundleReflogMixin, _SparseMixin, _MaintenanceMixin, _WorktreeMixin, _UndoMixin, _RebaseMixin, _SigningMixin)` (L1549)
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
  - `diagnose_catastrophic_repo_state(self, repo_path: Path | str | None = None, *, fast_pulse_only: bool = False, cancel_event: threading.Event | None = None) -> list[DisasterFinding]`
  - `build_compound_rescue_plan(self, findings: list[DisasterFinding]) -> CompoundRescuePlan`
  - `execute_compound_rescue_plan(self, repo_path: Path | str | None, plan: CompoundRescuePlan, *, progress_callback: Any = None, cancel_event: threading.Event | None = None) -> DisasterRecoveryResult`
  - `execute_disaster_fix(self, repo_path: Path | str | None, fix_id: str, *, options: dict | None = None, progress_callback: Any = None, cancel_event: threading.Event | None = None) -> DisasterRecoveryResult`
  - `inspect_remote_rescue_state(self, repo_path: Path | str | None = None, remote_name: str = 'origin') -> RemoteRescueState`
  - `execute_out_of_standard_reclone_transplant(self, repo_path: Path | str | None, *, cancel_event: threading.Event | None = None, **kwargs: Any) -> DisasterRecoveryResult`
- `def run_git_terminal_command(repo_path: Path | str, subcommand_args: list[str] | str, timeout: float = 15.0) -> tuple[int, str, str, float]` (L1901)
- `def get_branch_sync_status(repo: RepoHandle | Path | str, *, use_cache: bool = True) -> BranchSyncStatus` (L1966)
- `def get_ref_sidebar_tree(repo: RepoHandle | Path | str, *, use_cache: bool = True) -> RefSidebarTree` (L1975)
- `def invalidate_ref_metadata_cache(repo_path: Path | str | None = None) -> None` (L1984)
- `def get_ref_metadata_cache_stats() -> RefCacheStats` (L1989)
- `def get_commit(repo: RepoHandle | Path | str, sha: str) -> Commit | None` (L1994)
- `def get_commit_details(repo: RepoHandle | Path | str, sha: str) -> Commit | None` (L1999)
- `def is_unborn_repo(repo_path: Path | str) -> bool` (L2004)
- `def get_repo_branch_summary(repo_path: Path | str) -> tuple[str | None, bool]` (L2012)
- `def refresh_repo_handle(repo: RepoHandle | None) -> None` (L2030)
- `def is_sparse_checkout_enabled(repo_path: Path | str) -> bool` (L2041)
- `def get_sparse_checkout_state(repo_path: Path | str) -> SparseCheckoutState` (L2045)
- `def init_sparse_checkout(repo_path: Path | str, cone: bool = True) -> None` (L2049)
- `def list_sparse_directories(repo_path: Path | str) -> list[str]` (L2053)
- `def set_sparse_directories(repo_path: Path | str, dirs: list[str], *, cone: bool = True, warnings_out: list[str] | None = None) -> None` (L2057)
- `def disable_sparse_checkout(repo_path: Path | str, *, warnings_out: list[str] | None = None) -> None` (L2072)
- `def list_head_top_directories(repo_path: Path | str, max_depth: int = 2) -> list[str]` (L2080)
- `def list_tree_subdirectories(repo_path: Path | str, parent_rel_path: str = '') -> list[TreeDirectoryEntry]` (L2084)
- `def write_commit_graph(repo_path: Path | str, *, reachable: bool = True, changed_paths: bool = True, timeout: int = 120) -> CommitGraphStats` (L2091)
- `def maybe_write_commit_graph(repo_path: Path | str, settings_registry: Any = None) -> CommitGraphStats` (L2106)
- `def build_interactive_rebase_cli_args(base_oid: str, *, autostash: bool = True, autosquash: bool = True) -> list[str]` (L2129)
- `def get_interactive_rebase_target_label(repo: RepoHandle | Path | str, base_oid: str) -> tuple[str, str, bool]` (L2142)
- `def list_commits_for_interactive_rebase_checked(repo: RepoHandle | Path | str, base_oid: str, *, limit: int = 1000) -> tuple[list[RebaseTodoEntry], bool]` (L2150)
- `def list_commits_for_interactive_rebase(repo: RepoHandle | Path | str, base_oid: str, *, limit: int = 1000) -> list[RebaseTodoEntry]` (L2164)
- `def interactive_rebase(repo: RepoHandle, base_oid: str, entries: list[RebaseTodoEntry], *, autostash: bool = True, autosquash: bool = True, conn: sqlite3.Connection | None = None) -> RebaseResult` (L2178)
- `def list_worktrees(repo: RepoHandle | Path | str) -> list[WorktreeInfo]` (L2201)
- `def format_worktree_path(repo: RepoHandle | Path | str, branch_name: str, template: str | None = None) -> Path` (L2206)
- `def add_worktree(repo: RepoHandle | Path | str, target_path: Path | str, branch: str | None = None, *, branch_name: str | None = None, create_branch: bool = False, new_branch: bool = False, commit: str | None = None) -> WorktreeInfo` (L2215)
- `def lock_worktree(repo: RepoHandle | Path | str, worktree_path: Path | str, reason: str = '') -> None` (L2237)
- `def unlock_worktree(repo: RepoHandle | Path | str, worktree_path: Path | str) -> None` (L2246)
- `def remove_worktree(repo: RepoHandle | Path | str, worktree_path: Path | str, *, force: bool = False) -> None` (L2251)
- `def prune_worktrees(repo: RepoHandle | Path | str) -> None` (L2261)
- `def cross_worktree_cherry_pick(target_worktree_path: Path | str, commit_oid: str) -> None` (L2266)
- `def verify_commit_signatures(repo: RepoHandle | Path | str, commit_oids: list[str]) -> dict[str, SignatureStatus]` (L2270)
- `def list_signing_keys() -> list[SigningKey]` (L2278)
- `def get_merge_msg_path(repo: RepoHandle | Path | str) -> Path` (L2282)
- `def inspect_head_for_undo(repo: RepoHandle) -> UndoCommitInspection | None` (L2286)
- `def undo_last_commit(repo: RepoHandle, *, strategy: str = 'auto', pre_amend_oid: str | None = None, conn: sqlite3.Connection | None = None) -> UndoCommitResult` (L2290)
- `def record_op_log_entry(conn: sqlite3.Connection, *, repo_path: str, op_type: str, description: str, before_head_oid: str | None, after_head_oid: str | None, branch_ref: str | None = None, ref_deltas: dict | None = None, snapshot_oid: str | None = None) -> int` (L2352)
- `def list_op_log_entries(conn: sqlite3.Connection, repo_path: str, limit: int = 50) -> list[OpLogEntry]` (L2379)
- `def undo_last_git_operation(repo: RepoHandle, conn: sqlite3.Connection, *, fidelity: str | None = None) -> OpLogEntry | None` (L2389)
- `def redo_last_git_operation(repo: RepoHandle, conn: sqlite3.Connection, *, fidelity: str | None = None) -> OpLogEntry | None` (L2404)
- `def predict_merge_conflicts(repo: RepoHandle, base_ref: str, target_ref: str) -> ConflictPredictionResult` (L2419)
- `def checkout_pr_branch(repo: RepoHandle | Path | str, remote_name: str, pr_number: int | str, local_branch_name: str, *, provider: str = 'github') -> str` (L2429)
- `def read_commit_notes_thread(repo: RepoHandle | Path | str, commit_sha: str, repo_slug: str = '') -> ConversationThread` (L2447)
- `def append_commit_note_comment(repo: RepoHandle | Path | str, commit_sha: str, author: str, body: str, *, in_reply_to_id: str | None = None, file_path: str | None = None, diff_line: int | None = None) -> ForgeComment` (L2456)
- `def update_commit_note_comment(repo: RepoHandle | Path | str, commit_sha: str, comment_id: str, new_body: str) -> ForgeComment` (L2478)
- `def delete_commit_note_comment(repo: RepoHandle | Path | str, commit_sha: str, comment_id: str) -> bool` (L2488)
- `def toggle_commit_note_reaction(repo: RepoHandle | Path | str, commit_sha: str, comment_id: str, reaction_code: str, user: str = 'you') -> tuple[ReactionSummary, ...]` (L2497)
- `def get_disaster_category_specs() -> tuple[DisasterCategorySpec, ...]` (L2510)
- `def get_disaster_playbooks() -> tuple[DisasterFinding, ...]` (L2519)
- `def diagnose_catastrophic_repo_state(repo_path: str, *, fast_pulse_only: bool = False, cancel_event: threading.Event | None = None) -> list[DisasterFinding]` (L2525)
- `def build_compound_rescue_plan(findings: list[DisasterFinding]) -> CompoundRescuePlan` (L2538)
- `def execute_compound_rescue_plan(repo_path: str, plan: CompoundRescuePlan, *, progress_callback: Any = None, cancel_event: threading.Event | None = None) -> DisasterRecoveryResult` (L2544)
- `def execute_disaster_fix(repo_path: str, fix_id: str, *, options: dict | None = None, progress_callback: Any = None, cancel_event: threading.Event | None = None) -> DisasterRecoveryResult` (L2558)
- `def inspect_remote_rescue_state(repo_path: str, remote_name: str = 'origin') -> RemoteRescueState` (L2577)
- `def execute_out_of_standard_reclone_transplant(repo_path: str, *, cancel_event: threading.Event | None = None, **kwargs: Any) -> DisasterRecoveryResult` (L2583)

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

### `src/wrench/core/git_credential_helper.py` (232 lines)
- `def main() -> None` (L111)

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

### `src/wrench/core/lfs_ops.py` (262 lines)
- `def is_lfs_installed() -> bool` (L18)
- `def lfs_available() -> bool` (L44)
- `def is_lfs_pointer(content: str) -> bool` (L62)
- `def parse_lfs_pointer(content: str) -> tuple[str, str] | None` (L75)
- `def lfs_files(repo, paths: list[str]) -> set[str]` (L98)
- `def lfs_track(repo, pattern: str) -> None` (L122)
- `def lfs_untrack(repo, pattern: str) -> None` (L128)
- `def lfs_pull(repo) -> None` (L134)
- `def lfs_push(repo, remote: str = 'origin', branch: str | None = None) -> None` (L140)
- `def lfs_status(repo) -> list[LfsFileStatus]` (L152)
- `def lfs_locks(repo) -> list[LFSLock]` (L232)
- `def lfs_lock(repo, path: str) -> None` (L249)
- `def lfs_unlock(repo, path: str, *, force: bool = False) -> None` (L255)

### `src/wrench/core/lock_recovery.py` (58 lines)
- `def check_lock(repo_path: Path | str) -> None` (L15)
- `def remove_lock(repo_path: Path | str) -> None` (L37)
- `def check_all_repos(conn) -> list[tuple[int, str, str]]` (L45)

### `src/wrench/core/models.py` (728 lines)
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
- `@dataclass class ProgressEvent` (L625)
  - **Fields:** `overall_percent: int; phase_percent: int; phase_name: str; current_count: int | None = None; total_count: int | None = None; transfer_bytes: str = ''; transfer_rate: str = ''; raw_line: str = ''; is_determinate: bool = True`
- `@dataclass class DisasterCategorySpec` (L638)
  - **Fields:** `category_id: str; icon_name: str; title: str; subtitle: str`
- `@dataclass class DisasterFinding` (L646)
  - **Fields:** `disaster_id: str; category_id: str; priority_tier: int; severity: str; title: str; mommy_scolding_quote: str; what_happened: str; why_standard_git_is_stuck: str; how_wrench_fixes_it: str; affected_items: tuple[str, ...] = (); is_auto_detected: bool = False; recommended_fix_id: str = ''; supports_surgical_fix: bool = True; recommends_out_of_standard_reclone: bool = False`
- `@dataclass class CompoundRescuePlan` (L664)
  - **Fields:** `active_findings: tuple[DisasterFinding, ...]; ordered_fix_ids: tuple[str, ...]; disappointment_level: int; mommy_headline: str; mommy_compound_lecture: str; can_auto_heal_in_place: bool; recommends_nuclear_out_of_standard: bool; merged_unpushed_history_rewrite: bool`
- `@dataclass class RemoteRescueState` (L676)
  - **Fields:** `repo_path: str; remote_name: str; remote_url: str; target_branch: str; remote_head_oid: str; remote_head_subject: str; remote_head_author: str; remote_head_date: str; local_head_oid: str; unpushed_commit_count: int; working_files_to_backup_count: int; working_files_total_bytes: int; modified_or_untracked_sample: tuple[str, ...]; has_active_lfs_hooks_or_filters: bool; remote_reachable: bool; error_message: str | None = None`
- `@dataclass class DisasterRecoveryResult` (L696)
  - **Fields:** `success: bool; fix_id: str; summary: str; details: str = ''; backup_archive_path: str | None = None; restored_file_count: int = 0; remote_head_oid: str = ''`
- `@dataclass class UnlinkedRepoRemoteCandidate` (L707)
  - **Fields:** `repo_id: int; repo_path: str; repo_display_name: str; remote_name: str; remote_url: str; detected_provider: str; host_domain: str; owner_slug: str; repo_slug: str; is_ssh_remote: bool; matching_account_ids: tuple[int, ...] = ()`
- `@dataclass class ForgeProviderSetupGuide` (L722)
  - **Fields:** `provider: str; display_name: str; supports_oauth_device_flow: bool; token_creation_url_template: str; required_scopes_summary: str; supports_ssh_key_upload_api: bool`

### `src/wrench/core/op_log.py` (432 lines)
- `def record_op_log_entry(conn: sqlite3.Connection, *, repo_path: str, op_type: str, description: str, before_head_oid: str | None, after_head_oid: str | None, branch_ref: str | None = None, ref_deltas: dict[str, tuple[str | None, str | None] | list[str | None]] | None = None, snapshot_oid: str | None = None) -> int` (L85)
- `def list_op_log_entries(conn: sqlite3.Connection, repo_path: str, limit: int = 50) -> list[OpLogEntry]` (L144)
- `def undo_last_git_operation(repo: RepoHandle, conn: sqlite3.Connection, *, fidelity: str | None = None) -> OpLogEntry | None` (L234)
- `def redo_last_git_operation(repo: RepoHandle, conn: sqlite3.Connection, *, fidelity: str | None = None) -> OpLogEntry | None` (L301)
- `def predict_merge_conflicts(repo: RepoHandle, base_ref: str, target_ref: str) -> ConflictPredictionResult` (L415)

### `src/wrench/core/paths.py` (79 lines)
- `def data_dir() -> Path` (L12)
- `def config_dir() -> Path` (L17)
- `def state_dir() -> Path` (L22)
- `def cache_dir() -> Path` (L27)
- `def resolve_git_dir(repo_path: Path | str) -> Path` (L32)
- `def resolve_common_git_dir(repo_path: Path | str) -> Path` (L66)

### `src/wrench/core/read_log.py` (356 lines)
- `def iter_commits(repo: RepoHandle, *, all_refs: bool = False) -> Iterator[Commit]` (L22)
- `def get_log_page(repo: RepoHandle, filter: LogFilter | None = None, *, limit: int = 500, cursor_sha: str | None = None, all_refs: bool = False) -> LogPage` (L198)
- `def get_log(repo: RepoHandle, filter: LogFilter | None = None, *, limit: int = 100, offset: int = 0, all_refs: bool = False) -> list[Commit]` (L306)

### `src/wrench/core/read_ops.py` (1427 lines)
- `def configure_libgit2_cache_limits(*, force: bool = False) -> None` (L136)
- `def configure_libgit2_memory_limits(max_cache_mb: int = 32) -> None` (L153)
- `def get_status(repo: RepoHandle) -> RepoStatus` (L160)
- `def get_diff(repo: RepoHandle, path: str, *, staged: bool, max_lines: int | None = None, max_bytes: int | None = None) -> Diff` (L411)
- `def get_commit_diff(repo: RepoHandle, sha: str, path: str | None = None, *, max_lines: int | None = None, max_bytes: int | None = None) -> Diff` (L673)
- `def get_commit_file_stats(repo: RepoHandle, sha: str) -> list[FileStat]` (L738)
- `def get_ref_labels(repo: RepoHandle) -> dict[str, list[RefLabel]]` (L793)
- `def invalidate_ref_metadata_cache(repo_path: Path | str | None = None) -> None` (L869)
- `def get_ref_metadata_cache_stats() -> RefCacheStats` (L884)
- `def get_commit(repo: RepoHandle | Path | str, sha: str) -> Commit | None` (L1014)
- `def get_commit_details(repo: RepoHandle | Path | str, sha: str) -> Commit | None` (L1032)
- `def blame_file(repo: RepoHandle, path: str) -> list[BlameLine]` (L1037)
- `def get_repo_refs_signature(repo: RepoHandle) -> tuple[str, bool, bool, str, str, str] | None` (L1072)
- `def get_branch_sync_status(repo_path: RepoHandle | Path | str, *, use_cache: bool = True) -> BranchSyncStatus` (L1131)
- `def get_ref_sidebar_tree(repo_path: RepoHandle | Path | str, *, use_cache: bool = True) -> RefSidebarTree` (L1229)
- `def get_merge_msg_path(repo: RepoHandle | Path | str) -> Path` (L1353)
- `def inspect_head_for_undo(repo: RepoHandle) -> UndoCommitInspection | None` (L1359)

### `src/wrench/core/rebase_editor_helper.py` (148 lines)
- `def apply_sequence_plan(todo_path: Path, plan: dict[str, Any]) -> None` (L41)
- `def apply_commit_message(msg_path: Path, plan_path: Path, plan: dict[str, Any]) -> None` (L97)
- `def main(argv: list[str] | None = None) -> int` (L123)

### `src/wrench/core/rebase_sequencer.py` (363 lines)
- `def build_interactive_rebase_cli_args(base_oid: str, *, autostash: bool = True, autosquash: bool = True) -> list[str]` (L82)
- `def get_interactive_rebase_target_label(repo_path: Path | str, base_oid: str) -> tuple[str, str, bool]` (L99)
- `def list_commits_for_interactive_rebase_checked(repo_path: Path | str, base_oid: str, *, limit: int = MAX_INTERACTIVE_REBASE_COMMITS) -> tuple[list[RebaseTodoEntry], bool]` (L142)
- `def list_commits_for_interactive_rebase(repo_path: Path | str, base_oid: str, *, limit: int = MAX_INTERACTIVE_REBASE_COMMITS) -> list[RebaseTodoEntry]` (L207)
- `def run_interactive_rebase(repo_path: Path | str, base_oid: str, entries: Sequence[RebaseTodoEntry], *, autostash: bool = True, autosquash: bool = True, timeout: int = 300) -> RebaseResult` (L232)

### `src/wrench/core/recovery/actions.py` (568 lines)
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
- `class StageHookModificationsAndRetryAction(RecoveryAction)` (L115)
  - `execute(self, repo_path: Path | str, context: dict | None = None) -> ActionResult`
- `class AutoFormatAndRetryAction(RecoveryAction)` (L163)
  - `confirmation_prompt(self, repo_path: Path | str) -> str | None`
  - `execute(self, repo_path: Path | str, context: dict | None = None) -> ActionResult`
- `class RunPreCommitFixAction(RecoveryAction)` (L241)
  - `confirmation_prompt(self, repo_path: Path | str) -> str | None`
  - `execute(self, repo_path: Path | str, context: dict | None = None) -> ActionResult`
- `class CommitNoVerifyAction(RecoveryAction)` (L301)
  - `execute(self, repo_path: Path | str, context: dict | None = None) -> ActionResult`
- `class AutoStashAndRetryAction(RecoveryAction)` (L329)
  - `__init__(self, operation_callback: Callable[[], None] | None = None)`
  - `execute(self, repo_path: Path | str, context: dict | None = None) -> ActionResult`
- `class QuarantineUntrackedAction(RecoveryAction)` (L393)
  - `__init__(self, conflicting_files: list[str] | None = None)`
  - `execute(self, repo_path: Path | str, context: dict | None = None) -> ActionResult`
- `class AbortInterruptedOperationAction(RecoveryAction)` (L431)
  - `__init__(self, mode: str = 'merge')`
  - `execute(self, repo_path: Path | str, context: dict | None = None) -> ActionResult`
- `class RebuildCorruptIndexAction(RecoveryAction)` (L463)
  - `execute(self, repo_path: Path | str, context: dict | None = None) -> ActionResult`
- `class WaitForRepoReleaseAction(RecoveryAction)` (L497)
  - `__init__(self, timeout: float = 30.0)`
  - `execute(self, repo_path: Path | str, context: dict | None = None) -> ActionResult`
- `class PullAndRebaseAction(RecoveryAction)` (L518)
  - `execute(self, repo_path: Path | str, context: dict | None = None) -> ActionResult`
- `class SyncSubmodulesAction(RecoveryAction)` (L535)
  - `execute(self, repo_path: Path | str, context: dict | None = None) -> ActionResult`
- `class PruneWorktreesAction(RecoveryAction)` (L554)
  - `execute(self, repo_path: Path | str, context: dict | None = None) -> ActionResult`

### `src/wrench/core/recovery/classifier.py` (292 lines)
- `class ErrorCategory(str, Enum)` (L26)
- `@dataclass class DiagnosticReport` (L41)
  - **Fields:** `category: ErrorCategory; title: str; description: str; technical_details: str = ''; actions: list[RecoveryAction] = field(default_factory=list)`
  - `primary_action(self) -> RecoveryAction | None`
- `def diagnose_error(error: Exception | str, *, repo_path: Path | str | None = None, stderr: str | None = None, stdout: str | None = None, command: list[str] | str | None = None) -> DiagnosticReport` (L56)

### `src/wrench/core/recovery/disaster_recovery.py` (1818 lines)
- `def get_disaster_category_specs() -> tuple[DisasterCategorySpec, ...]` (L296)
- `def get_disaster_playbooks() -> tuple[DisasterFinding, ...]` (L300)
- `def diagnose_catastrophic_repo_state(repo_path: str, *, fast_pulse_only: bool = False, cancel_event: threading.Event | None = None) -> list[DisasterFinding]` (L894)
- `def build_compound_rescue_plan(findings: list[DisasterFinding]) -> CompoundRescuePlan` (L956)
- `def fix_consolidated_unpushed_history_rewrite(repo_path: str, *, progress_callback: Any = None, cancel_event: threading.Event | None = None, **options: Any) -> DisasterRecoveryResult` (L1072)
- `def execute_disaster_fix(repo_path: str, fix_id: str, *, options: dict[str, Any] | None = None, progress_callback: Any = None, cancel_event: threading.Event | None = None) -> DisasterRecoveryResult` (L1438)
- `def execute_compound_rescue_plan(repo_path: str, plan: CompoundRescuePlan, *, progress_callback: Any = None, cancel_event: threading.Event | None = None) -> DisasterRecoveryResult` (L1472)
- `def inspect_remote_rescue_state(repo_path: str, remote_name: str = 'origin') -> RemoteRescueState` (L1525)
- `def execute_out_of_standard_reclone_transplant(repo_path: str, *, remote_url: str, target_branch: str, preserve_ignored_env_files: bool = True, preserve_heavy_build_dirs: bool = False, disable_lfs_hooks_and_filters: bool = True, sync_deleted_tracked_files: bool = False, keep_old_broken_archive: bool = True, progress_callback: Any = None, cancel_event: threading.Event | None = None) -> DisasterRecoveryResult` (L1623)

### `src/wrench/core/recovery/process_guard.py` (233 lines)
- `def is_pid_alive(pid: int) -> bool` (L16)
- `def get_process_cmdline(pid: int) -> str` (L41)
- `def find_active_git_processes_for_repo(repo_path: Path | str) -> list[tuple[int, str]]` (L65)
- `def inspect_locks(repo_path: Path | str) -> list[tuple[Path, int | None, str, float]]` (L90)
- `@dataclass class GuardResult` (L159)
  - **Fields:** `status: str; lock_path: Path | None = None; pid: int | None = None; process_cmd: str | None = None; age_seconds: float = 0.0`
- `def acquire_repo_guard(repo_path: Path | str, timeout: float = 3.0, poll_interval: float = 0.3) -> GuardResult` (L167)
- `def remove_lock(lock_path: Path | str) -> bool` (L217)

### `src/wrench/core/recovery/sweeper.py` (69 lines)
- `def sweep_debris(repo_path: Path | str) -> list[str]` (L15)

### `src/wrench/core/recovery/transaction.py` (75 lines)
- `class WorkspaceTransaction` (L14)
  - `__init__(self, repo_path: Path | str, name: str = 'transaction')`
  - `register_temp_path(self, path: Path | str) -> Path`
  - `register_temp_dir(self, dir_path: Path | str) -> Path`
  - `rollback(self) -> None`
  - `commit(self) -> None`
- `def workspace_transaction(repo_path: Path | str, name: str = 'operation') -> Generator[WorkspaceTransaction]` (L63)

### `src/wrench/core/reflog.py` (18 lines)
- `def get_reflog(repo: RepoHandle) -> list[ReflogEntry]` (L11)
- `def restore_to_ref(repo: RepoHandle, sha: str) -> None` (L16)

### `src/wrench/core/reflog_ops.py` (86 lines)
- `def list_reflog(repo, ref: str = 'HEAD', limit: int = 100) -> list[ReflogEntry]` (L13)
- `def reset_to_reflog_entry(repo, sha: str, mode: str = 'hard') -> None` (L68)
- `def create_branch_from_reflog(repo, branch_name: str, sha: str) -> None` (L84)

### `src/wrench/core/remote_urls.py` (119 lines)
- `@dataclass class RemoteUrlParts` (L12)
  - **Fields:** `protocol: str; host: str; owner: str; repo: str`
- `def parse_remote_url(url: str) -> RemoteUrlParts | None` (L21)
- `def host_of_instance_url(instance_url: str) -> str` (L96)

### `src/wrench/core/security_sanitizer.py` (111 lines)
- `def validate_clone_url(url: str) -> str` (L31)
- `def validate_git_ref(ref: str) -> str` (L80)
- `def redact_secrets(text: str) -> str` (L102)

### `src/wrench/core/signing_ops.py` (252 lines)
- `def parse_signature_log_output(output: str) -> dict[str, SignatureStatus]` (L21)
- `def verify_commit_signatures_batch(repo_path: Path | str, oids: list[str], settings: Any = None) -> dict[str, SignatureStatus]` (L87)
- `def clear_signature_cache() -> None` (L176)
- `def list_available_signing_keys() -> list[SigningKey]` (L181)

### `src/wrench/core/snapshots.py` (299 lines)
- `@dataclass class Snapshot` (L22)
  - **Fields:** `id: int; created_at: str; trigger_type: str; is_manual: bool; label: str | None; ref_name: str`
- `@dataclass class SnapshotSettings` (L32)
  - **Fields:** `trigger_on_commit: bool; trigger_on_timer: bool; timer_interval_minutes: int; trigger_before_risky_op: bool; max_count: int; max_age_days: int | None; untracked_capture_mode: str; untracked_per_file_cap_mb: int; untracked_total_cap_mb: int`
- `def maybe_create_safety_snapshot(repo: RepoHandle, op_name: str, *, conn: sqlite3.Connection | None = None, repo_id: int | None = None) -> Snapshot | None` (L62)
- `def take_snapshot(repo: RepoHandle, trigger_type: str, *, label: str | None = None, conn: sqlite3.Connection | None = None, repo_id: int | None = None) -> Snapshot | None` (L87)
- `def list_snapshots(repo: RepoHandle, *, conn: sqlite3.Connection | None = None, repo_id: int | None = None) -> list[Snapshot]` (L159)
- `def restore_snapshot(repo: RepoHandle, snapshot_id: int, *, conn: sqlite3.Connection | None = None) -> None` (L184)
- `def prune_snapshots(repo: RepoHandle, *, conn: sqlite3.Connection | None = None, repo_id: int | None = None) -> int` (L205)
- `def get_snapshot_settings(repo: RepoHandle, *, conn: sqlite3.Connection | None = None, repo_id: int | None = None) -> SnapshotSettings` (L235)
- `def update_snapshot_settings(repo: RepoHandle, settings: SnapshotSettings, *, conn: sqlite3.Connection | None = None, repo_id: int | None = None) -> None` (L269)

### `src/wrench/core/sparse_checkout.py` (522 lines)
- `def invalidate_sparse_state_cache(repo_path: Path | str | None = None) -> None` (L33)
- `def is_sparse_checkout_enabled(repo_path: Path | str) -> bool` (L212)
- `def get_sparse_checkout_state(repo_path: Path | str) -> SparseCheckoutState` (L222)
- `def init_sparse_checkout(repo_path: Path | str, *, cone: bool = True) -> None` (L276)
- `def list_sparse_directories(repo_path: Path | str, *, _repo: pygit2.Repository | None = None, _sparse_file: Path | None = None, _cone_mode: bool | None = None) -> list[str]` (L285)
- `def set_sparse_directories(repo_path: Path | str, dirs: list[str], *, cone: bool = True, warnings_out: list[str] | None = None) -> None` (L333)
- `def disable_sparse_checkout(repo_path: Path | str, *, warnings_out: list[str] | None = None) -> None` (L369)
- `def list_tree_subdirectories(repo_path: Path | str, parent_rel_path: str = '') -> list[TreeDirectoryEntry]` (L386)
- `def list_head_top_directories(repo_path: Path | str, max_depth: int = 2) -> list[str]` (L485)

### `src/wrench/core/ssh_agent.py` (17 lines)
- `def get_ssh_auth_socket() -> str | None` (L6)
- `def configure_ssh_env(env: dict[str, str]) -> None` (L11)

### `src/wrench/core/submodules.py` (161 lines)
- `def list_submodules(repo) -> list[Submodule]` (L32)
- `def submodule_status(repo, path: str) -> SubmoduleStatus` (L72)
- `def init_submodule(repo, path: str | None = None) -> None` (L104)
- `def update_submodules(repo, path: str | None = None, recursive: bool = True) -> None` (L118)
- `def sync_submodules(repo, path: str | None = None) -> None` (L131)
- `def add_submodule(repo, url: str, path: str) -> None` (L139)

### `src/wrench/core/worktrees.py` (215 lines)
- `def list_worktrees(repo_path: Path | str) -> list[WorktreeInfo]` (L20)
- `def format_worktree_path(repo_path: Path | str, branch_name: str, template: str | None = None) -> Path` (L96)
- `def add_worktree(repo_path: Path | str, target_path: Path | str, branch: str | None = None, *, branch_name: str | None = None, create_branch: bool = False, new_branch: bool = False, commit: str | None = None) -> WorktreeInfo` (L119)
- `def lock_worktree(repo_path: Path | str, worktree_path: Path | str, reason: str = '') -> None` (L174)
- `def unlock_worktree(repo_path: Path | str, worktree_path: Path | str) -> None` (L186)
- `def remove_worktree(repo_path: Path | str, worktree_path: Path | str, *, force: bool = False) -> None` (L191)
- `def prune_worktrees(repo_path: Path | str) -> None` (L205)
- `def cross_worktree_cherry_pick(target_worktree_path: Path | str, commit_oid: str) -> None` (L210)

### `src/wrench/core/write_errors.py` (401 lines)
- `def parse_git_progress_event(line: str, *, op_kind: str = 'transfer') -> ProgressEvent | None` (L126)

### `src/wrench/core/write_notes.py` (267 lines)
- `def read_commit_notes_thread(repo_path: Path | str, commit_sha: str, repo_slug: str = '') -> ConversationThread` (L109)
- `def append_commit_note_comment(repo_path: Path | str, commit_sha: str, author: str, body: str, *, in_reply_to_id: str | None = None, file_path: str | None = None, diff_line: int | None = None) -> ForgeComment` (L154)
- `def update_commit_note_comment(repo_path: Path | str, commit_sha: str, comment_id: str, new_body: str) -> ForgeComment` (L191)
- `def delete_commit_note_comment(repo_path: Path | str, commit_sha: str, comment_id: str) -> bool` (L215)
- `def toggle_commit_note_reaction(repo_path: Path | str, commit_sha: str, comment_id: str, reaction_code: str, user: str = 'you') -> tuple[ReactionSummary, ...]` (L235)

### `src/wrench/core/write_ops.py` (1241 lines)
- `def run_git(repo_path: Path | str, args: list[str], *, timeout: int = 30, check: bool = True, input_text: str | None = None) -> subprocess.CompletedProcess` (L90)
- `def ensure_wrench_credential_config(repo_path: Path | str, pygit2_repo: pygit2.Repository | None = None) -> None` (L202)
- `def run_git_streaming(repo_path: Path | str, args: list[str], *, timeout: int = 600, on_stderr_line: Callable[[str], None] | None = None, cancel_event: threading.Event | None = None, env_repo_path: Path | str | None = None) -> tuple[int, str, str]` (L274)
- `def commit(repo_path: Path, message: str, *, amend: bool = False) -> str` (L450)
- `def create_branch(repo_path: Path, name: str, from_ref: str = 'HEAD') -> None` (L478)
- `def switch_branch(repo_path: Path, name: str) -> None` (L490)
- `def delete_branch(repo_path: Path, name: str, *, force: bool = False) -> None` (L495)
- `def rename_branch(repo_path: Path, old: str, new: str) -> None` (L509)
- `def create_tag(repo_path: Path | str, name: str, target: str = 'HEAD') -> None` (L514)
- `def stash_push(repo_path: Path, message: str | None = None) -> str` (L519)
- `def stash_pop(repo_path: Path | str, stash_id: str | int = 0) -> None` (L528)
- `def stash_apply(repo_path: Path | str, stash_id: str) -> None` (L534)
- `def stash_drop(repo_path: Path | str, stash_id: str) -> None` (L539)
- `def discard_file(repo_path: Path | str, file_path: str) -> None` (L544)
- `def init_repo(repo_path: Path | str) -> None` (L570)
- `def push(repo_path: Path | str, remote: str, branch: str, *, force: bool = False, extra_config: dict[str, str] | None = None, timeout: float = 1800.0, progress_cb: Callable[[int, str], None] | None = None, cancel_event: threading.Event | None = None) -> None` (L584)
- `def push_incremental_batches(repo_path: Path | str, remote: str, branch: str, *, chunk_size: int = 20, force: bool = False, extra_config: dict[str, str] | None = None, progress_cb: Callable[[int, str], None] | None = None, cancel_event: threading.Event | None = None) -> None` (L636)
- `def pull(repo_path: Path | str, remote: str, branch: str, *, progress_cb: Callable[[int, str], None] | None = None, cancel_event: threading.Event | None = None) -> None` (L743)
- `def fetch(repo_path: Path | str, remote: str, *, db_conn: sqlite3.Connection | None = None, progress_cb: Callable[[int, str], None] | None = None, cancel_event: threading.Event | None = None) -> None` (L780)
- `def clone_repo(url: str, dest: Path | str, *, timeout: int = 600, progress_cb: Callable[[int, str], None] | None = None, cancel_event: threading.Event | None = None, branch: str | None = None, recursive: bool = False, filter_spec: str | None = None, sparse: bool = False) -> CloneResult` (L847)
- `def merge(repo_path: Path | str, source_branch: str) -> MergeResult` (L954)
- `def merge_abort(repo_path: Path | str) -> None` (L996)
- `def rebase(repo_path: Path | str, onto: str) -> RebaseResult` (L1002)
- `def rebase_continue(repo_path: Path | str) -> RebaseResult` (L1039)
- `def rebase_abort(repo_path: Path | str) -> None` (L1059)
- `def is_commit_graph_fresh(repo_path: Path | str, *, cooldown_seconds: float = 300.0) -> tuple[bool, int]` (L1065)
- `def write_commit_graph(repo_path: Path | str, *, reachable: bool = True, changed_paths: bool = True, timeout: int = 120) -> CommitGraphStats` (L1121)
- `def checkout_pr_branch(repo_path: Path | str, remote_name: str, pr_number: int | str, local_branch_name: str, *, provider: str = 'github') -> str` (L1200)

### `src/wrench/core/write_undo.py` (172 lines)
- `def undo_last_commit(repo_path: Path | str, *, strategy: str = 'auto', pre_amend_oid: str | None = None) -> UndoCommitResult` (L38)

### `src/wrench/credentials/__init__.py` (32 lines)
- `def get_backend() -> CredentialBackend` (L18)

### `src/wrench/credentials/account_router.py` (266 lines)
- `@dataclass class AccountRoute` (L27)
  - **Fields:** `rule_id: int; path_prefix: str; forge_account_id: str | None; git_user_name: str | None; git_user_email: str | None; ssh_key_path: str | None`
- `def normalize_path_prefix(path_prefix: str) -> str` (L43)
- `def list_account_rules(conn: sqlite3.Connection) -> list[AccountRoute]` (L68)
- `def invalidate_account_route_cache() -> None` (L82)
- `def add_account_rule(conn: sqlite3.Connection, *, path_prefix: str, forge_account_id: str | None = None, git_user_name: str | None = None, git_user_email: str | None = None, ssh_key_path: str | None = None) -> int` (L99)
- `def update_account_rule(conn: sqlite3.Connection, rule_id: int, *, path_prefix: str, forge_account_id: str | None = None, git_user_name: str | None = None, git_user_email: str | None = None, ssh_key_path: str | None = None) -> None` (L127)
- `def delete_account_rule(conn: sqlite3.Connection, rule_id: int) -> None` (L156)
- `def is_multi_account_routing_enabled(conn: sqlite3.Connection, repo_path: str | None = None) -> bool` (L177)
- `def resolve_account_for_repo(repo_path: str, *, conn: sqlite3.Connection | None = None, ignore_enabled: bool = False) -> AccountRoute | None` (L206)
- `def route_env_for_repo(repo_path: str, *, conn: sqlite3.Connection | None = None) -> dict[str, str]` (L249)

### `src/wrench/credentials/backend.py` (21 lines)
- `class CredentialBackendUnavailableError(Exception)` (L6)
- `class CredentialBackend(ABC)` (L10)
  - `store_secret(self, key: str, secret: str, *, label: str) -> None`
  - `get_secret(self, key: str) -> str | None`
  - `delete_secret(self, key: str) -> None`
  - `unavailable_help_text(self) -> str`

### `src/wrench/credentials/secret_service.py` (70 lines)
- `class SecretServiceBackend(CredentialBackend)` (L13)
  - `store_secret(self, key: str, secret: str, *, label: str) -> None`
  - `get_secret(self, key: str) -> str | None`
  - `delete_secret(self, key: str) -> None`
- `class FlatpakSecretServiceBackend(SecretServiceBackend)` (L51)
  - `unavailable_help_text(self) -> str`
- `class AppImageSecretServiceBackend(SecretServiceBackend)` (L61)
  - `unavailable_help_text(self) -> str`

### `src/wrench/credentials/signing_askpass.py` (134 lines)
- `class SigningAskpassBridge` (L17)
  - `__init__(self, prompt_callback: Callable[[str], str]) -> None`
  - `start(self) -> dict[str, str]`
  - `stop(self) -> None`

### `src/wrench/forge/adapters/bitbucket.py` (460 lines)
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

### `src/wrench/forge/adapters/forgejo.py` (463 lines)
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

### `src/wrench/forge/adapters/github.py` (812 lines)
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

### `src/wrench/forge/adapters/gitlab.py` (623 lines)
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

### `src/wrench/forge/capability.py` (742 lines)
- `def split_repo_slug(repo_slug: str) -> tuple[str, str]` (L42)
- `def toggle_markdown_task_checkbox(body: str, item_index: int, checked: bool) -> str` (L54)
- `def now_utc_iso() -> str` (L66)
- `class SupportsPRReview(Protocol)` (L70)
  - `list_pr_comments(self, repo_slug: str, pr_number: int) -> list[PRReviewComment]`
  - `post_pr_line_comment(self, repo_slug: str, pr_number: int, commit_id: str, path: str, line: int, body: str) -> PRReviewComment`
  - `resolve_pr_thread(self, repo_slug: str, pr_number: int, thread_id: str, resolved: bool) -> None`
  - `submit_pr_review(self, repo_slug: str, pr_number: int, event: str, body: str, comments: list[dict[str, Any]] | None = None) -> ForgeComment`
- `class SupportsCILogs(Protocol)` (L88)
  - `get_ci_job_log(self, repo_slug: str, job_id: str) -> str`
  - `rerun_ci_job(self, repo_slug: str, job_id: str) -> bool`
- `class ForgeCapability(Flag)` (L93)
- `class ForgeAdapter(ABC)` (L102)
  - **Fields:** `provider_id: str; account: ForgeAccount`
  - `__init__(self, account: ForgeAccount) -> None`
  - `close(self) -> None`
  - `capabilities(self) -> ForgeCapability`
  - `supported_review_actions(self) -> frozenset[str]`
  - `authenticate(self) -> None`
  - `verify_credentials(self, token: str | None = None) -> dict[str, Any]`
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

### `src/wrench/forge/oauth/github_device_flow.py` (213 lines)
- `@dataclass class DeviceFlowCodes` (L22)
  - **Fields:** `device_code: str; user_code: str; verification_uri: str; interval: int; expires_in: int`
- `def request_device_code(client_id: str, scope: str = 'repo workflow', instance_url: str = 'https://github.com') -> DeviceFlowCodes` (L52)
- `def poll_for_token(client_id: str, device_code: str, interval: int, expires_in: int, cancel_event: threading.Event, instance_url: str = 'https://github.com') -> str` (L123)

### `src/wrench/forge/registry.py` (386 lines)
- `def discover_adapters() -> dict[str, type[ForgeAdapter]]` (L41)
- `def get_adapter_class(provider: str) -> type[ForgeAdapter]` (L83)
- `def is_forge_enabled(repo_path: str | None = None) -> bool` (L92)
- `def is_provider_enabled(provider: str, repo_path: str | None = None) -> bool` (L103)
- `def get_adapter_for_account(account: ForgeAccount, repo_path: str | None = None, check_enabled: bool = False) -> ForgeAdapter | None` (L116)
- `def get_setup_guides() -> dict[str, Any]` (L134)
- `def provider_adapter_available(provider: str) -> bool` (L140)
- `def scan_unlinked_repositories(conn: Any, *, repo_paths: list[str] | None = None) -> list[Any]` (L153)
- `def group_unlinked_candidates(candidates: list[Any]) -> dict[tuple[str, str], list[Any]]` (L161)
- `def batch_link_unlinked_candidates(conn: Any, account_id: int, candidates: list[Any]) -> int` (L167)
- `def verify_forge_token(provider: str, instance_url: str, token: str, username: str | None = None, *, org: str | None = None, owner_slug: str | None = None, repo_slug: str | None = None, tls_ca_bundle_path: str | None = None, tls_insecure: bool = False) -> dict[str, Any]` (L175)
- `def save_forge_account(conn: Any, *, provider: str, host: str, label: str, username: str | None, token: str) -> int` (L202)
- `def matching_accounts_for_host(conn: Any, host_domain: str) -> list[Any]` (L223)
- `def discover_ssh_public_keys() -> list[tuple[str, str]]` (L229)
- `def apply_ssh_key_bindings(conn: Any, repo_paths: list[str], ssh_key_path: str) -> int` (L235)
- `def request_github_device_code(client_id: str, scope: str, instance_url: str) -> Any` (L241)
- `def poll_github_device_token(client_id: str, device_code: str, interval: int, expires_in: int, cancel_event: Any, instance_url: str) -> str` (L247)
- `def get_github_device_client_id() -> str` (L267)
- `def clear_adapter_cache() -> None` (L273)
- `def close_avatar_http_client() -> None` (L309)
- `def fetch_avatar_bytes(url: str, headers: dict[str, str] | None = None, timeout: float = 10.0) -> bytes` (L332)

### `src/wrench/forge/setup_assistant.py` (869 lines)
- `def detect_provider_for_host(host: str, *, probe: bool = True) -> tuple[str | None, str]` (L276)
- `def scan_unlinked_repo_remotes(conn: sqlite3.Connection, *, repo_paths: list[str] | None = None) -> list[UnlinkedRepoRemoteCandidate]` (L327)
- `def group_candidates_by_host(candidates: list[UnlinkedRepoRemoteCandidate]) -> dict[tuple[str, str], list[UnlinkedRepoRemoteCandidate]]` (L406)
- `def batch_link_candidates_to_account(conn: sqlite3.Connection, account_id: int, candidates: list[UnlinkedRepoRemoteCandidate]) -> int` (L416)
- `def verify_provider_token(provider: str, instance_url: str, token: str, username: str | None = None, *, org: str | None = None, owner_slug: str | None = None, repo_slug: str | None = None, tls_ca_bundle_path: str | None = None, tls_insecure: bool = False) -> dict[str, Any]` (L556)
- `def save_verified_forge_account(conn: sqlite3.Connection, *, provider: str, host: str, label: str, username: str | None, token: str) -> int` (L761)
- `def matching_accounts_for_host(conn: sqlite3.Connection, host_domain: str) -> list[forge_accounts.ForgeAccountRecord]` (L789)
- `def apply_ssh_key_bindings(conn: sqlite3.Connection, repo_paths: list[str], ssh_key_path: str) -> int` (L800)
- `def discover_local_ssh_public_keys() -> list[tuple[str, str]]` (L868)

### `src/wrench/storage/__init__.py` (12 lines)
- `def get_connection(*args, **kwargs)` (L6)

### `src/wrench/storage/cache.py` (485 lines)
- `def parse_closing_issue_refs(commit_message: str) -> list[int]` (L47)
- `def serialize_thread(thread: ConversationThread) -> str` (L168)
- `def deserialize_thread(raw_json: str) -> ConversationThread` (L182)
- `def save_cached_conversation_thread(conn: sqlite3.Connection, *, repo_path: str, forge_type: str, thread: ConversationThread) -> None` (L196)
- `def get_cached_conversation_thread(conn: sqlite3.Connection, *, repo_path: str, forge_type: str, target_type: str, target_id: int | str) -> ConversationThread | None` (L229)
- `def upsert_mention_items(conn: sqlite3.Connection, repo_path: str, items: list[dict[str, Any]]) -> None` (L252)
- `def index_issues(conn: sqlite3.Connection, repo_path: str, issues: list[Issue]) -> None` (L296)
- `def index_pull_requests(conn: sqlite3.Connection, repo_path: str, prs: list[PullRequest]) -> None` (L317)
- `def index_participants(conn: sqlite3.Connection, repo_path: str, handles: list[str], display_names: dict[str, str] | None = None) -> None` (L338)
- `def query_mention_candidates(conn: sqlite3.Connection, repo_path: str, trigger: str, query: str = '', limit: int = 20) -> list[MentionCandidate]` (L360)
- `def get_mention_item(conn: sqlite3.Connection, repo_path: str, item_key: str, kind: str | None = None) -> dict[str, Any] | None` (L437)

### `src/wrench/storage/db.py` (219 lines)
- `def take_corruption_notice() -> Path | None` (L23)
- `def get_connection() -> sqlite3.Connection` (L53)
- `def run_migrations(conn: sqlite3.Connection) -> None` (L84)

### `src/wrench/storage/forge_accounts.py` (329 lines)
- `@dataclass class ForgeAccountRecord` (L17)
  - **Fields:** `id: int; provider: str; instance_url: str; label: str; username: str | None; created_at: str; tls_ca_bundle_path: str | None = None; tls_insecure: bool = False`
- `@dataclass class RepoForgeLink` (L31)
  - **Fields:** `repo_id: int; forge_account_id: int; remote_name: str; owner_slug: str; repo_slug: str`
- `def add_account(conn: sqlite3.Connection, provider: str, instance_url: str, label: str, username: str | None, token: str, *, tls_ca_bundle_path: str | None = None, tls_insecure: bool = False) -> int` (L39)
- `def list_accounts(conn: sqlite3.Connection, provider: str | None = None) -> list[ForgeAccountRecord]` (L96)
- `def get_account_secret_key(conn: sqlite3.Connection, account_id: int) -> str | None` (L126)
- `def get_account_full(conn: sqlite3.Connection, account_id: int) -> ForgeAccount | None` (L136)
- `def update_account(conn: sqlite3.Connection, account_id: int, *, label: str, username: str | None = None, tls_ca_bundle_path: str | None = None, tls_insecure: bool = False) -> None` (L160)
- `def update_username(conn: sqlite3.Connection, account_id: int, username: str) -> None` (L180)
- `def remove_account(conn: sqlite3.Connection, account_id: int) -> None` (L190)
- `def link_repo_to_account(conn: sqlite3.Connection, repo_id: int, forge_account_id: int, remote_name: str, owner_slug: str, repo_slug: str) -> None` (L211)
- `def unlink_repo_account(conn: sqlite3.Connection, repo_id: int, remote_name: str) -> None` (L234)
- `def get_link_for_remote(conn: sqlite3.Connection, repo_id: int, remote_name: str) -> RepoForgeLink | None` (L244)
- `def list_links_for_repo(conn: sqlite3.Connection, repo_id: int) -> list[RepoForgeLink]` (L266)
- `def find_link_by_path(conn: sqlite3.Connection, owner_slug: str, repo_slug: str, candidate_account_ids: list[int] | None = None) -> RepoForgeLink | None` (L289)
- `def get_remote_slug(conn: sqlite3.Connection, repo_id: int, remote_name: str) -> tuple[str, str] | None` (L323)

### `src/wrench/storage/health.py` (108 lines)
- `def check_database_health(conn: sqlite3.Connection) -> dict[str, Any]` (L17)
- `def repair_database(db_path: Path | str) -> sqlite3.Connection` (L46)
- `def garbage_collect_snapshots(repo_path: Path | str, conn: sqlite3.Connection) -> int` (L70)

### `src/wrench/storage/repo_registry.py` (187 lines)
- `@dataclass class RepoRecord` (L15)
  - **Fields:** `id: int; path: str; display_name: str; last_branch: str | None; last_opened_at: str | None; is_missing: bool; created_at: str`
- `def add_repo(conn: sqlite3.Connection, path: str, display_name: str | None = None) -> int` (L37)
- `def list_repos(conn: sqlite3.Connection) -> list[RepoRecord]` (L64)
- `def get_repo_by_path(conn: sqlite3.Connection, path: str) -> RepoRecord | None` (L73)
- `def get_repo_by_id(conn: sqlite3.Connection, repo_id: int) -> RepoRecord | None` (L79)
- `def remove_repo(conn: sqlite3.Connection, path_or_id: str | int) -> None` (L85)
- `def touch_repo(conn: sqlite3.Connection, path_or_id: str | int) -> None` (L95)
- `def update_last_opened(conn: sqlite3.Connection, path_or_id: str | int) -> None` (L112)
- `def update_last_branch(conn: sqlite3.Connection, path_or_id: str | int, branch: str) -> None` (L116)
- `def mark_missing(conn: sqlite3.Connection, path_or_id: str | int) -> None` (L131)
- `def clear_missing(conn: sqlite3.Connection, path_or_id: str | int) -> None` (L140)
- `def relocate_repo(conn: sqlite3.Connection, old_path_or_id: str | int, new_path: str) -> None` (L150)
- `def sync_missing_flags(conn: sqlite3.Connection) -> list[RepoRecord]` (L176)

### `src/wrench/storage/session_storage.py` (100 lines)
- `def save_session(conn: sqlite3.Connection, session_name: str, repo_paths: list[str] | tuple[str, ...], active_index: int = 0, tabs: list[dict[str, Any]] | tuple[dict[str, Any], ...] = ()) -> None` (L24)
- `def load_session(conn: sqlite3.Connection, session_name: str) -> WorkspaceSession | None` (L52)
- `def list_sessions(conn: sqlite3.Connection) -> list[str]` (L87)
- `def delete_session(conn: sqlite3.Connection, session_name: str) -> bool` (L93)

### `src/wrench/storage/settings.py` (106 lines)
- `def get_setting(conn: sqlite3.Connection, key: str) -> str | None` (L31)
- `def set_setting(conn: sqlite3.Connection, key: str, value: str) -> None` (L63)
- `def delete_setting(conn: sqlite3.Connection, key: str) -> None` (L89)

### `src/wrench/storage/settings_registry.py` (827 lines)
- `class SettingsRegistry(QObject)` (L66)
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
- `def peek_settings_registry() -> SettingsRegistry | None` (L805)
- `def get_settings_registry(conn: sqlite3.Connection | None = None) -> SettingsRegistry` (L810)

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

### `src/wrench/ui/changes_view.py` (526 lines)
- `class ZeroChangesLaunchpadWidget(QWidget)` (L226)
  - **Signals:** `sync_clicked = Signal(); terminal_clicked = Signal(); file_manager_clicked = Signal(); history_clicked = Signal(); command_palette_clicked = Signal()`
  - `cards(self) -> list[_LaunchpadActionCard]`
  - `quote_lbl(self) -> QLabel`
  - `__init__(self, parent: QWidget | None = None) -> None`
  - `update_sync_status(self, ahead: int, behind: int, upstream: str | None = None) -> None`
  - `refresh_quote(self) -> None`

### `src/wrench/ui/commit_graph/detail_panel.py` (625 lines)
- `class CommitDetailPanel(QWidget)` (L119)
  - **Signals:** `open_commit_conversation_requested = Signal(str, str)`
  - `__init__(self, parent: QWidget | None = None)`
  - `set_compact_vertical_layout(self, enabled: bool) -> None`
  - `refresh_theme(self) -> None`
  - `set_repo(self, repo: RepoHandle | None)`
  - `refresh_avatar(self) -> None`
  - `set_commit(self, commit: Commit | None)`

### `src/wrench/ui/commit_graph/graph_widget.py` (1601 lines)
- `class GraphItemDelegate(QStyledItemDelegate)` (L76)
  - `__init__(self, parent: QWidget | None = None)`
  - `clear_paint_caches(self) -> None`
- `class RefLabelDelegate(QStyledItemDelegate)` (L218)
  - `__init__(self, parent: QWidget | None = None)`
  - `clear_paint_caches(self) -> None`
- `class CommitTableModel(QAbstractTableModel)` (L351)
  - `__init__(self, parent: QWidget | None = None)`
  - `set_three_column_mode(self, enabled: bool) -> None`
  - `max_active_lane(self) -> int`
  - `set_rows(self, rows: list[GraphRow])`
  - `append_rows(self, new_rows: list[GraphRow]) -> None`
- `class CommitGraphWidget(QTableView)` (L754)
  - **Signals:** `commit_selected = Signal(object); rebase_requested = Signal(str); interactive_rebase_requested = Signal(str); merge_requested = Signal(str); create_branch_requested = Signal(str); create_tag_requested = Signal(str); cherry_pick_to_worktree_requested = Signal(str, str); graph_scroll_changed = Signal(int, int)`
  - `__init__(self, parent: QWidget | None = None, *, settings_registry: SettingsRegistry | None = None)`
  - `set_three_column_mode(self, enabled: bool) -> None`
  - `select_and_scroll_to_commit(self, sha: str) -> bool`
  - `set_settings_registry(self, registry: SettingsRegistry | None) -> None`
  - `invalidate_paint_caches(self) -> None`
  - `remote_urls(self) -> list[str]`
  - `graph_scrollbar(self) -> QScrollBar`
  - `bind_horizontal_scrollbar(self, scrollbar: QScrollBar) -> None`
  - `scrollContentsBy(self, dx: int, dy: int) -> None`
  - `set_graph_scroll_x(self, val: int) -> None`
  - `set_repo(self, repo: RepoHandle | None)`
  - `set_all_refs_mode(self, all_refs: bool)`
  - `apply_filter(self, log_filter: LogFilter | None)`
  - `reload_commits(self)`

### `src/wrench/ui/commit_graph/layout.py` (243 lines)
- `class ConnectorKind(str, Enum)` (L16)
- `@dataclass class Lane` (L25)
  - **Fields:** `expected_sha: str | None; color: str; index: int`
- `@dataclass class Connector` (L32)
  - **Fields:** `from_lane: int; to_lane: int; color: str; kind: ConnectorKind = ConnectorKind.MERGE_UP`
- `@dataclass class GraphRow` (L40)
  - **Fields:** `commit: Commit; lane_index: int; active_lanes: list[int]; active_lane_colors: list[tuple[int, str]] = field(default_factory=list); node_color: str = GRAPH_COLORS[0]; has_top_rail: bool = False; connectors: list[Connector] = field(default_factory=list); ref_labels: list[RefLabel] = field(default_factory=list)`
- `@dataclass class GraphLayoutState` (L52)
  - **Fields:** `lanes: list[Lane | None] = field(default_factory=list); color_counter: int = 0`
- `def compute_graph_layout_step(commits: list[Commit], ref_labels: dict[str, list[RefLabel]] | None = None, state: GraphLayoutState | None = None) -> tuple[list[GraphRow], GraphLayoutState]` (L59)
- `def compute_graph_layout(commits: list[Commit], ref_labels: dict[str, list[RefLabel]] | None = None) -> list[GraphRow]` (L201)
- `def matches_filter(commit: Commit, log_filter: LogFilter | None, matching_shas: set[str] | None = None) -> bool` (L213)

### `src/wrench/ui/dialogs/about_dialog.py` (185 lines)
- `class AboutDialog(QDialog)` (L31)
  - `__init__(self, parent: QWidget | None = None)`
  - `done(self, result: int) -> None`

### `src/wrench/ui/dialogs/account_rules_dialog.py` (455 lines)
- `class AccountRulesDialog(QDialog)` (L41)
  - **Signals:** `rules_changed = Signal()`
  - `__init__(self, conn: Any, parent: QWidget | None = None) -> None`
  - `apply_theme(self) -> None`

### `src/wrench/ui/dialogs/accounts_dialog.py` (1579 lines)
- `class AddAccountDialog(QDialog)` (L218)
  - `__init__(self, parent: QWidget | None = None, initial_page: int = 0, reauth_account_id: int | None = None) -> None`
  - `reject(self) -> None`
  - `done(self, result: int) -> None`
- `class EditAccountDialog(QDialog)` (L1144)
  - `__init__(self, record: forge_accounts.ForgeAccountRecord, parent: QWidget | None = None) -> None`
- `class AccountsDialog(QDialog)` (L1356)
  - `__init__(self, parent: QWidget | None = None) -> None`
  - `done(self, result: int) -> None`
  - `reload_accounts(self) -> None`

### `src/wrench/ui/dialogs/add_worktree_dialog.py` (337 lines)
- `class AddWorktreeDialog(QDialog)` (L33)
  - `__init__(self, engine: Any, settings: Any, repo_path: str, parent: QWidget | None = None) -> None`
  - `created_worktree(self) -> WorktreeInfo | None`

### `src/wrench/ui/dialogs/assisted_forge_setup_dialog.py` (963 lines)
- `class AssistedForgeSetupWizard(QDialog)` (L53)
  - **Signals:** `links_changed = Signal()`
  - `__init__(self, conn: Any, *, repo_paths: list[str] | None = None, parent: QWidget | None = None) -> None`
  - `apply_theme(self) -> None`

### `src/wrench/ui/dialogs/clone_dialog.py` (581 lines)
- `class CloneDialog(QDialog)` (L111)
  - `__init__(self, parent: QWidget | None = None, *, settings_registry: SettingsRegistry | None = None, conn: Any = None, initial_url: str = '', initial_dest_parent: str = '') -> None`
  - `done(self, result: int) -> None`
  - `set_filter_mode(self, mode: str) -> None`
  - `clone_url(self) -> str`
  - `dest_parent(self) -> str`
  - `repo_name(self) -> str`
  - `target_dest(self) -> str`
  - `filter_spec(self) -> str`
  - `sparse_enabled(self) -> bool`
  - `selected_account_id(self) -> int | None`

### `src/wrench/ui/dialogs/discover_repos_dialog.py` (108 lines)
- `class DiscoverReposDialog(QDialog)` (L18)
  - `__init__(self, repos: list[Path], root_dir: Path, parent: QWidget | None = None) -> None`
  - `selected_repositories(self) -> list[Path]`

### `src/wrench/ui/dialogs/interactive_rebase_dialog.py` (1095 lines)
- `class InteractiveRebaseDialog(QDialog)` (L319)
  - **Signals:** `rebase_started = Signal(); rebase_completed = Signal(object); rebase_failed = Signal(str)`
  - `__init__(self, repo: RepoHandle | Path | str, base_oid: str, parent: QWidget | None = None, *, settings_registry: SettingsRegistry | None = None) -> None`
  - `move_row(self, from_row: int, to_row: int) -> None`
  - `set_row_action(self, row: int, action: str) -> None`
  - `planned_entries(self) -> list[RebaseTodoEntry]`

### `src/wrench/ui/dialogs/link_dialog.py` (347 lines)
- `class LinkRepoDialog(QDialog)` (L32)
  - **Signals:** `links_changed = Signal()`
  - `__init__(self, repo_path: str, parent: QWidget | None = None, conn: Any = None) -> None`
  - `reload_data(self) -> None`

### `src/wrench/ui/dialogs/partial_staging_dialog.py` (180 lines)
- `class PartialStagingChoice(str, Enum)` (L24)
- `class PartialStagingDialog(QDialog)` (L30)
  - `__init__(self, file_paths: list[str], commit_message: str = '', parent: QWidget | None = None)`
  - `prompt(cls, parent: QWidget | None, file_paths: list[str], commit_message: str = '', default_choice: PartialStagingChoice | None = None) -> tuple[PartialStagingChoice, bool]`

### `src/wrench/ui/dialogs/push_recovery_dialogs.py` (542 lines)
- `class SecretScanningDialog(QDialog)` (L33)
  - `__init__(self, exc: SecretScanningRejectedError, parent = None) -> None`
- `class ProtectedBranchDialog(QDialog)` (L91)
  - `__init__(self, exc: ProtectedBranchRejectedError, default_new_branch: str = 'patch-1', parent = None) -> None`
  - `get_new_branch_name(self) -> str`
- `class FileTooLargeDialog(QDialog)` (L149)
  - `__init__(self, exc: FileTooLargeRejectedError, parent = None) -> None`
- `class PrePushLargeFilesDialog(QDialog)` (L203)
  - `__init__(self, large_blobs: list[tuple[str, float]], remote: str = 'origin', branch: str = 'main', parent = None) -> None`
- `class GitNetworkRecoveryDialog(QDialog)` (L340)
  - `__init__(self, exc: GitNetworkTransferError, remote_url: str | None = None, unpushed_large_blobs: list[tuple[str, float]] | None = None, has_multiple_commits: bool = False, parent = None) -> None`
  - `get_action(self) -> str`
  - `get_config_overrides(self) -> dict[str, str]`
  - `get_ssh_url(self) -> str | None`

### `src/wrench/ui/dialogs/remotes_dialog.py` (385 lines)
- `class AddRemoteDialog(QDialog)` (L48)
  - `__init__(self, parent: QWidget | None = None) -> None`
  - `get_remote_data(cls, parent: QWidget | None = None) -> tuple[str, str] | None`
- `class RemotesDialog(QDialog)` (L136)
  - **Signals:** `probe_finished = Signal()`
  - `__init__(self, repo: RepoHandle, parent: QWidget | None = None, *, db_conn: Any = None, auto_probe: bool = False) -> None`

### `src/wrench/ui/dialogs/settings_dialog.py` (882 lines)
- `class SettingsDialog(QDialog)` (L70)
  - `__init__(self, main_window: MainWindow | None = None, parent: QWidget | None = None, v1_compat: bool | None = None) -> None`
  - `refresh_font_metrics(self) -> None`
  - `has_pending_changes(self) -> bool`
  - `is_key_pending(self, key: str, repo_path: str | None = None) -> bool`
  - `get_effective_value(self, key: str, repo_path: str | None = None) -> Any`
  - `pending_requires_restart(self) -> bool`
  - `stage_change(self, key: str, val: Any, repo_path: str | None = None) -> None`
  - `apply_pending_changes(self) -> bool`
  - `select_category(self, category: str, highlight_key: str | None = None) -> None`
  - `pages(self) -> list[Any]`
  - `done(self, result: int) -> None`

### `src/wrench/ui/dialogs/settings_pages.py` (660 lines)
- `class SettingsPage(QWidget)` (L37)
  - `__init__(self, main_window: MainWindow, parent: QWidget | None = None) -> None`
  - `title(self) -> str`
  - `build(self) -> None`
  - `load(self) -> None`
- `class AppearancePage(SettingsPage)` (L56)
  - `title(self) -> str`
  - `build(self) -> None`
  - `load(self) -> None`
- `class TokenPreviewStrip(QWidget)` (L137)
  - `__init__(self, parent: QWidget | None = None) -> None`
- `class TabsPage(SettingsPage)` (L209)
  - `title(self) -> str`
  - `build(self) -> None`
  - `load(self) -> None`
- `class RepositoriesPage(SettingsPage)` (L250)
  - `title(self) -> str`
  - `build(self) -> None`
  - `load(self) -> None`
- `class SnapshotsPage(SettingsPage)` (L381)
  - `title(self) -> str`
  - `build(self) -> None`
  - `load(self) -> None`
- `class ForgePage(SettingsPage)` (L559)
  - `title(self) -> str`
  - `build(self) -> None`
  - `load(self) -> None`
- `class AdvancedPage(SettingsPage)` (L626)
  - `title(self) -> str`
  - `build(self) -> None`
  - `load(self) -> None`

### `src/wrench/ui/dialogs/settings_rows.py` (560 lines)
- `class SettingRowWidget(QFrame)` (L50)
  - `__init__(self, spec: SettingSpec, registry: SettingsRegistry, repo_path: str | None = None, parent: QWidget | None = None, on_changed: Callable[[str, Any], None] | None = None, on_stage: Callable[[str, Any, str | None], None] | None = None, value_getter: Callable[[str, str | None], Any] | None = None, is_pending_fn: Callable[[str, str | None], bool] | None = None) -> None`
  - `set_repo_path(self, repo_path: str | None) -> None`
  - `reload_value(self) -> None`
  - `update_parent_dependency(self) -> None`
  - `flush_pending(self) -> None`
  - `matches_query(self, query: str) -> bool`
- `class CategorySettingsPage(QWidget)` (L401)
  - `__init__(self, category: str, registry: SettingsRegistry, repo_path: str | None = None, parent: QWidget | None = None, on_setting_changed: Callable[[str, Any], None] | None = None, on_stage: Callable[[str, Any, str | None], None] | None = None, value_getter: Callable[[str, str | None], Any] | None = None, is_pending_fn: Callable[[str, str | None], bool] | None = None) -> None`
  - `set_repo_path(self, repo_path: str | None) -> None`
  - `reload_all(self) -> None`
  - `reload_key(self, key: str) -> None`
  - `apply_theme(self) -> None`
  - `refresh_font_metrics(self) -> None`
  - `update_dependencies(self) -> None`
  - `filter_rows(self, query: str, modified_only: bool = False, view_tier: SettingTier = SettingTier.ADVANCED) -> int`

### `src/wrench/ui/dialogs/sparse_checkout_dialog.py` (880 lines)
- `class SparseCheckoutDialog(QDialog)` (L228)
  - **Signals:** `sparse_checkout_changed = Signal(); apply_failed = Signal(str); apply_started = Signal(); apply_finished = Signal(bool); apply_warning = Signal(str)`
  - `__init__(self, repo_path: Path | str, parent: QWidget | None = None, *, settings_registry: SettingsRegistry | None = None) -> None`
  - `done(self, result: int) -> None`
  - `selected_directories(self) -> list[str]`

### `src/wrench/ui/dialogs/submodule_dialog.py` (235 lines)
- `class SubmoduleDialog(QDialog)` (L31)
  - **Signals:** `submodules_changed = Signal()`
  - `__init__(self, repo: RepoHandle, parent: QWidget | None = None) -> None`
  - `refresh(self) -> None`

### `src/wrench/ui/diff_view/diff_widget.py` (981 lines)
- `class DiffWidget(QWidget)` (L185)
  - **Signals:** `file_staged = Signal(str, bool); hunk_staged = Signal(str, str); full_diff_requested = Signal(); diff_loaded = Signal(int, str)`
  - `__init__(self, parent: QWidget | None = None, *, settings_registry: SettingsRegistry | None = None)`
  - `set_settings_registry(self, registry: SettingsRegistry | None) -> None`
  - `clear(self) -> None`
  - `set_repo(self, repo: RepoHandle | None)`
  - `set_file(self, path: str, *, staged: bool)`
  - `set_file_async(self, path: str, *, staged: bool = False, coalesce_ms: int | None = None) -> int`
  - `set_commit_diff_async(self, commit_sha: str, path: str, *, title: str = '', coalesce_ms: int | None = None, full: bool = False) -> int`
  - `set_diff_model(self, diff: Diff, *, title: str = '', read_only: bool = True, reset_force: bool = True)`
  - `hunk_count(self) -> int`
  - `refresh(self)`
  - `refresh_theme(self) -> None`

### `src/wrench/ui/forge_panel/badges.py` (135 lines)
- `def paint_pr_state_badge(painter: QPainter, rect: QRect, state: str, is_dark: bool) -> None` (L16)
- `def paint_issue_state_badge(painter: QPainter, rect: QRect, state: str, is_dark: bool) -> None` (L47)
- `class PRStateBadge(QLabel)` (L52)
  - `__init__(self, state: str = 'open', parent = None)`
  - `set_state(self, state: str) -> None`
- `class IssueStateBadge(QLabel)` (L73)
  - `__init__(self, state: str = 'open', parent = None)`
  - `set_state(self, state: str) -> None`
- `class CIIconWidget(QLabel)` (L94)
  - `__init__(self, ci_status: CIStatus | None = None, parent = None)`
  - `set_status(self, ci_status: CIStatus | None) -> None`
- `class RemoteBadge(QLabel)` (L119)
  - `__init__(self, remote_name: str, provider: str, parent = None)`
  - `update_remote(self, remote_name: str, provider: str) -> None`

### `src/wrench/ui/forge_panel/create_pr_dialog.py` (170 lines)
- `class CreatePRDialog(QDialog)` (L22)
  - **Signals:** `pr_created = Signal(object)`
  - `__init__(self, adapter: ForgeAdapter, owner: str, repo: str, branches: list[str], current_branch: str, default_target_branch: str = 'main', parent = None)`

### `src/wrench/ui/forge_panel/error_banner.py` (155 lines)
- `class ForgeErrorBanner(QFrame)` (L24)
  - **Signals:** `action_requested = Signal(str)`
  - `__init__(self, parent = None)`
  - `show_error(self, exc: Exception) -> None`
  - `hide_banner(self) -> None`

### `src/wrench/ui/forge_panel/info_popover.py` (86 lines)
- `class InfoPopover(QFrame)` (L16)
  - `__init__(self, parent: QWidget | None = None) -> None`
  - `show_at(self, global_pos: QPoint, text: str) -> None`
- `class InfoButton(QToolButton)` (L59)
  - `__init__(self, tooltip_html: str, parent: QWidget | None = None) -> None`
  - `set_tooltip_html(self, html: str) -> None`

### `src/wrench/ui/forge_panel/review_dialog.py` (158 lines)
- `class SubmitReviewDialog(QDialog)` (L19)
  - **Signals:** `review_submitted = Signal()`
  - `__init__(self, adapter: ForgeAdapter, owner: str, repo: str, pr_number: int, parent = None)`

### `src/wrench/ui/history_view.py` (1101 lines)
- `class AvatarPixmapCache` (L89)
  - `__init__(self, maxsize: int = 128) -> None`
  - `clear(self) -> None`
  - `get_or_render(self, name: str, email: str, size: int, ring_color_hex: str, *, remote_urls: list[str] | None = None, db_conn: Any = None, is_dark: bool = True) -> QPixmap`
- `def clear_avatar_cache() -> None` (L209)
- `class CommitGraphRowDelegate(QStyledItemDelegate)` (L213)
  - `__init__(self, parent: QWidget | None = None) -> None`
  - `clear_paint_caches(self) -> None`
- `class RefsSidebarWidget(QWidget)` (L556)
  - **Signals:** `ref_selected = Signal(str, str); branch_checkout_requested = Signal(str)`
  - `__init__(self, parent: QWidget | None = None) -> None`
  - `set_tree_data(self, tree_data: RefSidebarTree) -> None`
- `class CommitInspectorDock(QWidget)` (L717)
  - **Signals:** `parent_clicked = Signal(str)`
  - `__init__(self, parent: QWidget | None = None) -> None`
  - `set_repo(self, repo: RepoHandle | None) -> None`
  - `set_commit(self, commit: Commit | None) -> None`
- `class HistoryView(QWidget)` (L974)
  - `__init__(self, parent: QWidget | None = None, *, settings_registry: SettingsRegistry | None = None) -> None`
  - `set_repo(self, repo: RepoHandle | None) -> None`
  - `refresh(self) -> None`
  - `save_splitter_state(self) -> str`
  - `restore_splitter_state(self, hex_state: str) -> None`
  - `save_header_state(self) -> str`
  - `restore_header_state(self, hex_state: str) -> None`

### `src/wrench/ui/icons.py` (320 lines)
- `def list_available_icons() -> set[str]` (L279)
- `def get_pixmap(name: str, color: str = DEFAULT_ICON_COLOR, size: int = 16) -> QPixmap` (L288)
- `def get_icon(name: str, color: str = DEFAULT_ICON_COLOR, size: int = 16) -> QIcon` (L317)

### `src/wrench/ui/main_window.py` (4446 lines)
- `@dataclass class RepoWorkspaceSession` (L171)
  - **Fields:** `repo_path: str; display_name: str; repo_handle: RepoHandle; watcher: RepoWatcher | None = None; launchpad_tab: RepoLaunchpadTab | None = None; changes_tab: ChangesTab | None = None; history_tab: HistoryTab | None = None; worktree_panel: WorktreePanel | None = None; sync_status: Any = None; is_initial: bool = False`
- `class MainWindow(_PreferencesMixin, _ConsoleMixin, _SessionMixin, _TabsMixin, _RepoContextMixin, QMainWindow)` (L342)
  - `__init__(self, conn: Any = None, parent = None)`
  - `moveEvent(self, event) -> None`
  - `restart_snapshot_timer(self) -> None`
  - `request_restart(self) -> bool`
  - `open_repo_in_workspace(self, path: str, *, replace_current: bool = False) -> RepoWorkspaceSession | None`
  - `close_repo_from_workspace(self, repo_path: str) -> None`

### `src/wrench/ui/main_window_console.py` (120 lines)
- `class _ConsoleMixin` (L21)

### `src/wrench/ui/main_window_preferences.py` (326 lines)
- `class _PreferencesMixin` (L40)
  - `begin_settings_batch(self) -> None`
  - `end_settings_batch(self) -> None`
  - `focus_active_settings_dialog(self) -> None`
  - `open_settings_at_category(self, category: str, highlight_key: str | None = None, parent_dialog: QWidget | None = None) -> None`

### `src/wrench/ui/main_window_repo_context.py` (390 lines)
- `class _RepoContextMixin` (L40)

### `src/wrench/ui/main_window_session.py` (718 lines)
- `class _SessionMixin` (L44)

### `src/wrench/ui/main_window_tabs.py` (383 lines)
- `class _TabsMixin` (L37)
  - `navigate_to_issue_or_pr(self, number: int | str, repo_path: str | None = None) -> None`
  - `navigate_to_commit(self, sha: str) -> None`

### `src/wrench/ui/merge_tool/merge_dialog.py` (277 lines)
- `class MergeDialog(QDialog)` (L37)
  - `__init__(self, repo: RepoHandle, file_path: str, *, mode: str = 'merge', parent: QWidget | None = None)`

### `src/wrench/ui/quotes.py` (121 lines)
- `def random_quote(bank: Sequence[str] | Sequence[tuple[str, str]]) -> str | tuple[str, str]` (L119)

### `src/wrench/ui/recovery/busy_dialog.py` (533 lines)
- `class BusyDialog(QDialog)` (L31)
  - **Signals:** `lock_released = Signal(); force_unlocked = Signal()`
  - `__init__(self, repo_path: Path | str, guard_result: GuardResult, parent: QWidget | None = None)`
  - `done(self, result: int) -> None`
- `class BusyOperationDialog(QDialog)` (L163)
  - `__init__(self, title: str, message: str, *, cancel_event: threading.Event | None = None, humor_enabled: bool = True, parent: QWidget | None = None)`
  - `apply_theme(self) -> None`
  - `set_progress(self, pct_or_event: int | ProgressEvent, stage: str = '', raw_line: str = '') -> None`
  - `append_log_line(self, line: str) -> None`
  - `set_details_expanded(self, expanded: bool) -> None`
  - `mark_failed(self, message: str) -> None`
  - `update_message(self, message: str) -> None`
  - `done(self, result: int) -> None`

### `src/wrench/ui/recovery/disaster_recovery_dialog.py` (664 lines)
- `class DisasterRecoveryDialog(QDialog)` (L62)
  - **Signals:** `recovery_completed = Signal(object); scan_completed = Signal(object)`
  - `__init__(self, repo_path: str, *, parent: QWidget | None = None, conn: Any = None, settings_registry: Any = None, auto_scan: bool = True) -> None`
  - `refresh_findings(self, findings: list[Any], plan: Any = None) -> None`
  - `set_persona_enabled(self, enabled: bool) -> None`
  - `apply_theme(self) -> None`

### `src/wrench/ui/recovery/recovery_dialog.py` (164 lines)
- `class RecoveryDialog(QDialog)` (L27)
  - **Signals:** `action_completed = Signal(str); disaster_recovery_requested = Signal(str)`
  - `__init__(self, report: DiagnosticReport, repo_path: Path | str | None = None, context: dict | None = None, parent: QWidget | None = None)`

### `src/wrench/ui/snapshots_panel/snapshots_panel.py` (229 lines)
- `class SnapshotsPanel(QWidget)` (L33)
  - `__init__(self, conn: Any = None, parent: QWidget | None = None)`
  - `set_repo(self, repo: RepoHandle | None) -> None`
  - `refresh_if_visible(self) -> None`
  - `refresh(self) -> None`

### `src/wrench/ui/tabs/changes_tab.py` (848 lines)
- `class FileListItemWidget(QWidget)` (L104)
  - **Signals:** `checked_changed = Signal(bool)`
  - `__init__(self, path: str, change_type: str, checked: bool = True, parent: QWidget | None = None, is_dark: bool | None = None)`
  - `refresh_theme(self) -> None`
  - `is_checked(self) -> bool`
  - `set_checked(self, checked: bool, emit_signal: bool = False) -> None`
- `class SelectAllCheckBox(QCheckBox)` (L207)
  - `nextCheckState(self) -> None`
- `class ChangedFilesList(QListWidget)` (L221)
- `class ChangesTab(_ThemeMixin, _RepoMixin, _AccountMixin, _LaunchpadMixin, _CommitMixin, _ConflictMixin, _FilesMixin, _StateMixin, QWidget)` (L243)
  - **Signals:** `repo_changed = Signal(str); state_changed = Signal(); open_repo_dialog_requested = Signal(); clone_repo_dialog_requested = Signal(); resolve_conflicts_requested = Signal(); forge_accounts_requested = Signal(); link_repo_requested = Signal(str); account_rules_requested = Signal(); disaster_recovery_requested = Signal(str)`
  - `__init__(self, conn: Any, parent: QWidget | None = None)`
  - `refresh(self) -> None`
  - `refresh_theme(self) -> None`

### `src/wrench/ui/tabs/changes_tab_account.py` (214 lines)
- `class _AccountMixin` (L25)

### `src/wrench/ui/tabs/changes_tab_commit.py` (325 lines)
- `class _CommitMixin` (L22)
  - `restore_undone_commit_draft(self, subject: str, description: str) -> None`
  - `has_unsaved_commit_text(self) -> bool`

### `src/wrench/ui/tabs/changes_tab_conflicts.py` (136 lines)
- `class _ConflictMixin` (L19)

### `src/wrench/ui/tabs/changes_tab_files.py` (230 lines)
- `class _FilesMixin` (L18)

### `src/wrench/ui/tabs/changes_tab_launchpad.py` (126 lines)
- `class _LaunchpadMixin` (L21)
  - `refresh_humor_setting(self) -> None`

### `src/wrench/ui/tabs/changes_tab_repo.py` (253 lines)
- `class _RepoMixin` (L22)
  - `reload_repo_combo(self) -> None`
  - `load_repos(self, select_path: str | None = None, *, auto_open: bool = True, opened_repo: RepoHandle | None = None) -> None`
  - `set_repo(self, repo: RepoHandle | None) -> None`
  - `show_forge_link_banner(self, owner: str, repo: str, repo_id: int, remote_name: str, on_link: Callable, on_dismiss: Callable) -> None`
  - `hide_forge_link_banner(self) -> None`

### `src/wrench/ui/tabs/changes_tab_state.py` (91 lines)
- `class _StateMixin` (L15)
  - `get_current_repo_state(self) -> dict`
  - `restore_repo_state(self, state: dict) -> None`
  - `save_splitter_state(self) -> str`
  - `restore_splitter_state(self, hex_str: str) -> None`

### `src/wrench/ui/tabs/changes_tab_theme.py` (83 lines)
- `class _ThemeMixin` (L19)

### `src/wrench/ui/tabs/commit_conversation_tab.py` (171 lines)
- `class CommitConversationTab(QWidget)` (L33)
  - **Signals:** `reference_activated = Signal(str, str)`
  - `__init__(self, repo_path: str, commit_sha: str, *, remote_name: str = 'origin', conn = None, parent: QWidget | None = None) -> None`
  - `set_active_repository(self, active_path: str) -> None`

### `src/wrench/ui/tabs/history_tab.py` (503 lines)
- `class HistoryTab(QWidget)` (L47)
  - **Signals:** `commit_hovered = Signal(str); commit_clicked = Signal(str); rebase_requested = Signal(str); interactive_rebase_requested = Signal(str); merge_requested = Signal(str); create_branch_requested = Signal(str); create_tag_requested = Signal(str); cherry_pick_to_worktree_requested = Signal(str, str); open_commit_conversation_requested = Signal(str, str)`
  - `__init__(self, parent: QWidget | None = None, *, settings_registry: SettingsRegistry | None = None)`
  - `set_settings_registry(self, registry: SettingsRegistry | None) -> None`
  - `graph_scrollbar(self) -> QScrollBar`
  - `set_repo(self, repo: RepoHandle | None) -> None`
  - `refresh(self, force: bool = False) -> None`
  - `clear_filters(self) -> None`
  - `save_header_state(self) -> str`
  - `restore_header_state(self, hex_str: str) -> None`
  - `save_splitter_state(self) -> str`
  - `restore_splitter_state(self, hex_str: str) -> None`
  - `set_three_column_mode(self, enabled: bool) -> None`
  - `refresh_theme(self) -> None`

### `src/wrench/ui/tabs/issue_detail_tab.py` (236 lines)
- `class IssueDetailTab(QWidget)` (L31)
  - `__init__(self, repo_path: str, remote_name: str, issue_id: str, parent = None)`
  - `set_active_repository(self, active_path: str) -> None`

### `src/wrench/ui/tabs/issue_list_tab.py` (444 lines)
- `class IssueStateDelegate(QStyledItemDelegate)` (L45)
- `class IssueTableModel(QAbstractTableModel)` (L57)
  - `__init__(self, parent = None)`
  - `set_issues(self, issues: list[Issue]) -> None`
  - `filter_items(self, search_text: str) -> None`
  - `get_issue_at(self, row: int) -> Issue | None`
- `class IssueListTab(QWidget)` (L139)
  - **Signals:** `issue_selected = Signal(str, str, str); link_requested = Signal(str)`
  - `__init__(self, repo_path: str, parent = None)`
  - `reload_links_and_data(self) -> None`
  - `load_issues(self, bypass_cache: bool = False) -> None`
  - `set_active_repository(self, active_path: str) -> None`

### `src/wrench/ui/tabs/pr_detail_tab.py` (405 lines)
- `class PRDetailTab(QWidget)` (L36)
  - **Signals:** `branch_checkout_requested = Signal(str); open_conversation_tab_requested = Signal(str, str, str)`
  - `__init__(self, repo_path: str, remote_name: str, pr_id: str, parent = None)`
  - `set_active_repository(self, active_path: str) -> None`

### `src/wrench/ui/tabs/pr_list_tab.py` (495 lines)
- `class PRStateDelegate(QStyledItemDelegate)` (L47)
- `class PRTableModel(QAbstractTableModel)` (L59)
  - `__init__(self, parent = None)`
  - `set_prs(self, prs: list[PullRequest]) -> None`
  - `filter_items(self, search_text: str) -> None`
  - `get_pr_at(self, row: int) -> PullRequest | None`
- `class PRListTab(QWidget)` (L147)
  - **Signals:** `pr_selected = Signal(str, str, str); link_requested = Signal(str)`
  - `__init__(self, repo_path: str, parent = None)`
  - `reload_links_and_data(self) -> None`
  - `load_prs(self, bypass_cache: bool = False) -> None`
  - `set_active_repository(self, active_path: str) -> None`

### `src/wrench/ui/tabs/repo_launchpad_tab.py` (387 lines)
- `class RepoLaunchpadTab(QWidget)` (L86)
  - **Signals:** `open_changes_requested = Signal(str); open_history_requested = Signal(str); open_issues_requested = Signal(str); open_prs_requested = Signal(str); open_worktrees_requested = Signal(str); sync_requested = Signal(str); terminal_requested = Signal(str); file_manager_requested = Signal(str); link_forge_requested = Signal(str); assisted_setup_requested = Signal(str)`
  - `__init__(self, repo_handle: Any, *, conn: Any = None, settings_registry: Any = None, forge_provider: str = '', forge_label: str = '', parent: QWidget | None = None) -> None`
  - `set_repo(self, repo_handle: Any) -> None`
  - `refresh(self) -> None`
  - `apply_theme(self) -> None`

### `src/wrench/ui/tabs/tab_bar.py` (1186 lines)
- `def is_widget_disposed(widget: QWidget | None) -> bool` (L59)
- `def dispose_widget_later(widget: QWidget | None) -> None` (L73)
- `@dataclass class TabMetadata` (L90)
  - **Fields:** `widget: QWidget; label: str; icon: QIcon | None; tab_type: str; repo_path: str; base_label: str = ''; repo_display_name: str = ''; entity_id: str | None = None; closable: bool = True; is_pinned: bool = False; factory: Callable[[], QWidget] | None = None; is_loaded: bool = True`
- `class TabButton(QWidget)` (L105)
  - **Signals:** `clicked = Signal(); close_requested = Signal(); pin_toggled = Signal(); close_others_requested = Signal(); close_right_requested = Signal()`
  - `__init__(self, label: str, icon: QIcon | None = None, closable: bool = True, is_pinned: bool = False, parent: QWidget | None = None)`
  - `refresh_theme(self) -> None`
  - `set_tab_index(self, index: int) -> None`
  - `set_label(self, label: str, repo_display_name: str = '') -> None`
  - `set_pinned(self, pinned: bool) -> None`
  - `set_active(self, active: bool) -> None`
  - `set_orientation(self, orientation: Qt.Orientation) -> None`
- `class TabStripWidget(QWidget)` (L364)
  - `__init__(self, container: TabContainer, parent: QWidget | None = None)`
  - `dragEnterEvent(self, event) -> None`
  - `dragMoveEvent(self, event) -> None`
  - `dragLeaveEvent(self, event) -> None`
  - `dropEvent(self, event) -> None`
- `class TabLifecycle` (L498)
  - `tab_activated(self) -> None`
  - `tab_deactivated(self) -> None`
- `class SafeStackedWidget(QStackedWidget)` (L510)
  - `addWidget(self, widget: QWidget) -> int`
  - `insertWidget(self, index: int, widget: QWidget) -> int`
  - `removeWidget(self, widget: QWidget) -> None`
- `class TabContainer(QWidget)` (L547)
  - **Signals:** `current_changed = Signal(int); tab_closed = Signal(int); tabs_mutated = Signal(); orientation_changed = Signal(Qt.Orientation); add_category_tab_requested = Signal(str); add_tab_for_repo_requested = Signal(str, str); open_another_repo_requested = Signal()`
  - `__init__(self, orientation: Qt.Orientation = Qt.Vertical, parent: QWidget | None = None)`
  - `move_tab(self, from_index: int, to_index: int) -> None`
  - `set_orientation(self, orientation: Qt.Orientation) -> None`
  - `orientation(self) -> Qt.Orientation`
  - `count(self) -> int`
  - `current_index(self) -> int`
  - `current_widget(self) -> QWidget | None`
  - `widget(self, index: int) -> QWidget | None`
  - `tab_metadata(self, index: int) -> TabMetadata | None`
  - `format_tab_label(self, base_label: str, repo_path: str, repo_display_name: str = '') -> str`
  - `get_open_repo_paths(self) -> list[str]`
  - `update_tab_repo_labels(self) -> None`
  - `set_repo_for_tab(self, widget: QWidget, repo_path: str, repo_display_name: str = '') -> None`
  - `remove_tabs_for_repo(self, repo_path: str) -> None`
  - `update_tab_repo_path(self, index: int, repo_path: str) -> None`
  - `find_tab(self, tab_type: str, repo_path: str, entity_id: str | None = None) -> int | None`
  - `add_tab(self, widget: QWidget | Callable[[], QWidget], label: str, icon: QIcon | None = None, tab_type: str = 'custom', repo_path: str = '', entity_id: str | None = None, closable: bool = True, is_pinned: bool = False, activate: bool = True, repo_display_name: str = '') -> int`
  - `pin_tab(self, index: int) -> None`
  - `unpin_tab(self, index: int) -> None`
  - `toggle_pin(self, index: int) -> None`
  - `close_other_tabs(self, keep_index: int) -> None`
  - `close_tabs_to_right(self, index: int) -> None`
  - `remove_tab(self, index: int) -> None`
  - `clear_tabs(self) -> None`
  - `serialize_tabs(self) -> dict`
  - `set_current_index(self, index: int) -> None`
  - `ensure_loaded(self, index: int) -> QWidget | None`
  - `show_loading(self, repo_name: str) -> None`
  - `hide_loading(self) -> None`
  - `set_tab_label(self, index: int, label: str) -> None`
  - `refresh_theme(self) -> None`

### `src/wrench/ui/theme.py` (1372 lines)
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
- `def get_repo_launchpad_tokens(is_dark: bool) -> dict[str, str]` (L1367)
- `def get_disaster_tokens(is_dark: bool) -> dict[str, str]` (L1371)

### `src/wrench/ui/widgets/activity_log.py` (555 lines)
- `@dataclass class LogEntry` (L42)
  - **Fields:** `text: str; level: str; timestamp: float = field(default_factory=time.time)`
  - `time_str(self) -> str`
- `class ActivityLogModel(QObject)` (L52)
  - **Signals:** `entry_added = Signal(object)`
  - `__init__(self, maxlen: int = 200, parent: QObject | None = None)`
  - `entries(self) -> list[LogEntry]`
  - `set_maxlen(self, maxlen: int) -> None`
  - `post(self, text: str, level: str = 'info') -> None`
- `class ActivityLogBar(QWidget)` (L96)
  - **Signals:** `toggled = Signal(bool); height_changed = Signal(int); height_committed = Signal(int)`
  - `__init__(self, model: ActivityLogModel, parent: QWidget | None = None)`
  - `set_shortcut_enabled(self, enabled: bool) -> None`
  - `set_splitter_embedded(self, embedded: bool) -> None`
  - `collapsed_bar_height(self) -> int`
  - `expanded_chrome_height(self) -> int`
  - `set_preferred_height(self, height_px: int, *, persist: bool = False, emit_signal: bool = False, resize_widget: bool = True) -> None`
  - `clear_log(self) -> None`
  - `toggle_maximize(self) -> None`
  - `flush_pending_height_save(self) -> None`
  - `flush_pending(self) -> None`
  - `refresh_theme(self) -> None`
  - `set_max_lines(self, max_lines: int) -> None`

### `src/wrench/ui/widgets/avatar.py` (501 lines)
- `def clear_author_avatar_cache() -> None` (L37)
- `def resolve_author_avatar_url(name: str, email: str, remote_urls: list[str] | None = None, db_conn: Any = None) -> str | None` (L42)
- `def get_gravatar_url(email: str, size: int = 80) -> str` (L124)
- `def render_initials_tile(name_or_email: str, size: int = 40, is_dark: bool = False) -> QPixmap` (L146)
- `class AvatarLoader(QObject)` (L215)
  - **Signals:** `avatar_ready = Signal(str, int)`
  - `__init__(self, parent: QObject | None = None, *, max_cache_size: int = AVATAR_MEM_CACHE_MAX_SIZE) -> None`
  - `get_cached_avatar(self, url: str | None, size: int = 40) -> QPixmap | None`
  - `get_avatar(self, url: str | None, name_or_email: str, size: int = 40, is_dark: bool = False) -> QPixmap`
- `def get_avatar_loader() -> AvatarLoader` (L435)
- `class AvatarWidget(QLabel)` (L442)
  - `__init__(self, size: int = 40, parent: QWidget | None = None) -> None`
  - `set_avatar(self, url: str | None, name_or_email: str) -> None`

### `src/wrench/ui/widgets/branch_switcher.py` (431 lines)
- `class BranchPickerPopup(QDialog)` (L36)
  - **Signals:** `branch_selected = Signal(str)`
  - `__init__(self, repo: RepoHandle, current_branch: str | None, parent: QWidget | None = None)`
- `class BranchSwitcherWidget(QWidget)` (L126)
  - **Signals:** `branch_switched = Signal(str); branch_operation_completed = Signal()`
  - `__init__(self, parent: QWidget | None = None)`
  - `set_repo(self, repo: RepoHandle | None) -> None`
  - `refresh(self, status: RepoStatus | None = None) -> None`

### `src/wrench/ui/widgets/cli_preview_bar.py` (201 lines)
- `class CliCommandPreviewBar(QFrame)` (L28)
  - `__init__(self, parent: QWidget | None = None, *, settings_registry: SettingsRegistry | None = None, repo_path: Path | str | None = None) -> None`
  - `set_settings_registry(self, registry: SettingsRegistry | None) -> None`
  - `set_repo_path(self, repo_path: Path | str | None) -> None`
  - `set_command(self, command: str | Sequence[str]) -> None`
  - `preview_text(self) -> str`

### `src/wrench/ui/widgets/context_header_bar.py` (1084 lines)
- `class RepoContextCell(QFrame)` (L61)
  - **Signals:** `clicked = Signal()`
  - `__init__(self, parent: QWidget | None = None) -> None`
  - `set_repo_name(self, name: str | None, *, extra_repo_count: int = 0) -> None`
- `class BranchContextCell(QFrame)` (L138)
  - **Signals:** `clicked = Signal()`
  - `__init__(self, parent: QWidget | None = None) -> None`
  - `set_branch_sync(self, status: BranchSyncStatus) -> None`
- `class SyncActionCell(QFrame)` (L240)
  - **Signals:** `sync_requested = Signal(str)`
  - `__init__(self, parent: QWidget | None = None) -> None`
  - `set_sync_status(self, status: BranchSyncStatus) -> None`
- `class QuickActionsStrip(QWidget)` (L378)
  - **Signals:** `undo_clicked = Signal(); pull_clicked = Signal(); push_clicked = Signal(); stash_clicked = Signal(); pop_clicked = Signal(); terminal_toggled = Signal(); palette_clicked = Signal()`
  - `__init__(self, parent: QWidget | None = None) -> None`
  - `set_terminal_active(self, active: bool) -> None`
- `class ContextHeaderBar(QFrame)` (L467)
  - **Signals:** `repo_selector_clicked = Signal(); branch_selector_clicked = Signal(); sync_requested = Signal(str); fetch_requested = Signal(); sync_clicked = Signal(); fetch_clicked = Signal(); undo_clicked = Signal(); undo_requested = Signal(); pull_requested = Signal(); push_requested = Signal(); stash_requested = Signal(); pop_requested = Signal(); terminal_toggled = Signal(); terminal_clicked = Signal(); command_palette_requested = Signal()`
  - `__init__(self, parent: QWidget | None = None) -> None`
  - `repo_cell(self) -> RepoContextCell`
  - `branch_cell(self) -> BranchContextCell`
  - `sync_cell(self) -> SyncActionCell`
  - `quick_actions(self) -> QuickActionsStrip`
  - `set_repo_info(self, name: str | None, path: str | None = None) -> None`
  - `set_branch_sync_status(self, status: BranchSyncStatus) -> None`
  - `update_repo(self, repo: Any = None, branch_name: str | None = None, is_detached: bool = False, *, extra_repo_count: int = 0) -> None`
  - `update_sync_status(self, status_or_ahead: BranchSyncStatus | int = 0, behind: int = 0, fetching: bool = False) -> None`
- `class DrawerResizeGrip(QFrame)` (L636)
  - **Signals:** `dragged_to_height = Signal(int); drag_released = Signal(int)`
  - `__init__(self, target_widget: QWidget, *, min_height: int, max_height: int | Callable[[], int], parent: QWidget | None = None) -> None`
  - `refresh_theme(self) -> None`
- `class GitTerminalDrawer(QFrame)` (L705)
  - **Signals:** `closed = Signal(); height_changed = Signal(int); height_committed = Signal(int)`
  - `__init__(self, parent: QWidget | None = None) -> None`
  - `saved_height(self) -> int`
  - `set_splitter_embedded(self, embedded: bool) -> None`
  - `set_preferred_height(self, height_px: int, *, persist: bool = False, emit_signal: bool = False, resize_widget: bool = True) -> None`
  - `toggle_maximize(self) -> None`
  - `flush_pending_height_save(self) -> None`
  - `is_expanded(self) -> bool`
  - `toggle(self) -> None`
  - `toggle_drawer(self) -> None`
  - `set_command_runner(self, runner: Callable[[list[str]], tuple[int, str, str, float]] | None) -> None`
  - `append_log(self, text: str) -> None`
  - `clear_log(self) -> None`

### `src/wrench/ui/widgets/conversation_timeline.py` (1376 lines)
- `class ReactionBarWidget(QWidget)` (L100)
  - **Signals:** `reaction_toggled = Signal(str, str, str, bool, object)`
  - `__init__(self, subject_type: str, subject_id: str, reactions: tuple[ReactionSummary, ...] = (), parent: QWidget | None = None) -> None`
  - `set_reactions(self, reactions: tuple[ReactionSummary, ...] | list[ReactionSummary]) -> None`
  - `toggle_code(self, reaction_code: str) -> None`
- `class CommentCardWidget(QFrame)` (L226)
  - **Signals:** `reply_quoted = Signal(str, str); edit_requested = Signal(str, str, bool); delete_requested = Signal(str); task_toggled = Signal(str, str, int, bool, bool); reaction_toggled = Signal(str, str, str, bool, object); reference_clicked = Signal(str, str)`
  - `__init__(self, comment: ForgeComment, *, is_op: bool = False, is_nested_reply: bool = False, reactions_enabled: bool = True, edit_delete_enabled: bool = True, links_enabled: bool = True, parent: QWidget | None = None) -> None`
  - `set_body_text(self, new_body: str) -> None`
- `class ReviewThreadGroupWidget(QFrame)` (L478)
  - **Signals:** `resolve_toggled = Signal(str, bool); inline_reply_submitted = Signal(str, str)`
  - `__init__(self, thread_id: str, comments: list[ForgeComment], *, reactions_enabled: bool = True, edit_delete_enabled: bool = True, links_enabled: bool = True, parent: QWidget | None = None) -> None`
- `class TimelineEventRow(QFrame)` (L577)
  - **Signals:** `reference_clicked = Signal(str, str)`
  - `__init__(self, event: ForgeTimelineEvent, parent: QWidget | None = None) -> None`
- `class CommentComposerWidget(QFrame)` (L618)
  - **Signals:** `comment_submitted = Signal(str); review_submitted = Signal(str, str)`
  - `__init__(self, *, target_type: str = 'issue', conn = None, repo_path: str = '', parent: QWidget | None = None) -> None`
  - `insert_snippet(self, text: str) -> None`
  - `quote_reply(self, author: str, body: str) -> None`
  - `submit_comment(self) -> None`
- `class ConversationTimelineWidget(QWidget)` (L747)
  - **Signals:** `comment_count_changed = Signal(int); reference_activated = Signal(str, str)`
  - `__init__(self, *, target_type: str, repo_path: str, remote_name: str = 'origin', target_id: int | str = '', conn = None, parent: QWidget | None = None) -> None`
  - `is_feature_enabled(self, key: str) -> bool`
  - `refresh_from_settings(self) -> None`
  - `load_thread(self, *, bypass_cache: bool = False) -> None`
  - `set_thread(self, thread: ConversationThread) -> None`
  - `submit_reply(self, body: str, *, in_reply_to_id: str | None = None, file_path: str | None = None, diff_line: int | None = None) -> ForgeComment`
  - `edit_comment_body(self, comment_id: str, new_body: str, is_op: bool = False) -> None`
  - `delete_comment_by_id(self, comment_id: str) -> None`
  - `toggle_reaction_on_comment(self, subject_type: str, subject_id: str, reaction_code: str, was_reacted: bool = False, reaction_id: str | None = None) -> None`
  - `resolve_thread(self, thread_id: str, resolved: bool) -> None`
  - `submit_review_verdict(self, event: str, body: str) -> ForgeComment`

### `src/wrench/ui/widgets/loading_overlay.py` (102 lines)
- `class SpinnerWidget(QWidget)` (L15)
  - `__init__(self, parent: QWidget | None = None, size: int = 32)`
- `class TabLoadingOverlay(QWidget)` (L62)
  - `__init__(self, parent: QWidget | None = None)`
  - `show_loading(self, repo_name: str) -> None`
  - `hide_loading(self) -> None`

### `src/wrench/ui/widgets/mention_completer.py` (292 lines)
- `class MentionHoverCard(QFrame)` (L42)
  - `__init__(self, parent: QWidget | None = None) -> None`
  - `show_for_item(self, info: dict, global_pos: QPoint | None = None) -> None`
- `class RefMentionCompleter(QObject)` (L93)
  - **Signals:** `candidate_inserted = Signal(str)`
  - `__init__(self, editor: QLineEdit | QPlainTextEdit | QTextEdit, *, conn = None, repo_path: str = '', parent: QObject | None = None) -> None`
  - `set_context(self, conn, repo_path: str) -> None`
  - `is_enabled(self) -> bool`
  - `trigger_for_text(self, prefix_text: str | None = None) -> list[MentionCandidate]`
  - `hide_popup(self) -> None`
  - `insert_candidate(self, cand: MentionCandidate) -> str`
  - `show_hover_for_ref(self, item_key: str, global_pos: QPoint | None = None) -> bool`

### `src/wrench/ui/widgets/pr_review_overlay.py` (180 lines)
- `class PRReviewOverlayWidget(QFrame)` (L27)
  - **Signals:** `reply_requested = Signal(str, int, str); resolve_requested = Signal(str, bool); checkout_pr_requested = Signal()`
  - `__init__(self, repo_path: str = '', parent: QWidget | None = None) -> None`
  - `is_enabled(self) -> bool`
  - `refresh_from_settings(self) -> None`
  - `set_comments(self, comments: list[PRReviewComment]) -> None`
- `class CILogDrawer(QFrame)` (L99)
  - **Signals:** `rerun_job_requested = Signal(str)`
  - `__init__(self, repo_path: str = '', parent: QWidget | None = None) -> None`
  - `is_enabled(self) -> bool`
  - `refresh_from_settings(self) -> None`
  - `set_job_id(self, job_id: str) -> None`
  - `append_log_chunk(self, chunk: str) -> None`
  - `flush_now(self) -> None`

### `src/wrench/ui/widgets/repo_switcher_popover.py` (794 lines)
- `@dataclass class RepoSwitcherItem` (L38)
  - **Fields:** `record: RepoRecord; is_active: bool = False; is_open: bool = False; forge_provider: str | None = None; is_unborn: bool = False`
- `class RepoSwitcherRowWidget(QFrame)` (L80)
  - **Signals:** `activated = Signal(str); open_alongside_requested = Signal(str); close_or_remove_requested = Signal(str); locate_missing_requested = Signal(str); remove_missing_requested = Signal(str)`
  - `__init__(self, item: RepoSwitcherItem, *, multi_repo_enabled: bool = False, parent: QWidget | None = None) -> None`
  - `set_keyboard_selected(self, selected: bool) -> None`
  - `matches_filter(self, query: str) -> bool`
  - `refresh_theme(self) -> None`
- `class RepoSwitcherPopover(QFrame)` (L307)
  - **Signals:** `repo_selected = Signal(str); repo_open_alongside_requested = Signal(str); repo_close_workspace_requested = Signal(str); repo_locate_requested = Signal(str); repo_remove_requested = Signal(str); open_folder_requested = Signal(); clone_repo_requested = Signal(); discover_repos_requested = Signal(); assisted_setup_requested = Signal()`
  - `__init__(self, parent: QWidget | None = None) -> None`
  - `set_items(self, items: list[RepoSwitcherItem], *, multi_repo_enabled: bool | None = None) -> None`
  - `remove_item_by_path(self, repo_path: str) -> None`
  - `popup_below(self, anchor_widget: QWidget | None = None) -> None`
  - `apply_theme(self) -> None`

### `src/wrench/ui/widgets/undo_toast.py` (217 lines)
- `class UndoToastWidget(QFrame)` (L37)
  - **Signals:** `undo_requested = Signal(); dismissed = Signal()`
  - `__init__(self, parent: QWidget | None = None) -> None`
  - `apply_theme(self) -> None`
  - `show_toast(self, message: str, *, can_undo: bool, timeout_ms: int = 8000, action_text: str = 'Undo', cli_command: str = '') -> None`
  - `dismiss(self) -> None`

### `src/wrench/ui/widgets/worktree_panel.py` (547 lines)
- `class SuppressTextDelegate(QStyledItemDelegate)` (L35)
- `class WorktreeCardWidget(QFrame)` (L44)
  - `__init__(self, wt: WorktreeInfo, on_open: Any, on_lock: Any = None, on_unlock: Any = None, on_remove: Any = None, parent: QWidget | None = None) -> None`
- `class WorktreePanel(QWidget)` (L185)
  - **Signals:** `open_worktree_requested = Signal(str); worktree_added = Signal(str); worktree_removed = Signal(str)`
  - `__init__(self, engine: Any, settings: Any, parent: QWidget | None = None) -> None`
  - `set_repo_path(self, repo_path: str | None) -> None`
  - `tab_activated(self) -> None`
  - `refresh(self) -> None`

### `src/wrench/ui/workers.py` (379 lines)
- `def set_activity_log(log: Any) -> None` (L43)
- `def clear_activity_log(expected_log: Any = None) -> None` (L49)
- `class GitOperationWorker(QObject)` (L135)
  - **Signals:** `finished = Signal(object); failed = Signal(Exception); progress = Signal(int)`
  - `__init__(self, fn: Callable[..., Any], *args: Any, cancel_event: threading.Event | None = None, **kwargs: Any)`
  - `run(self) -> None`
- `class WorkerThread(threading.Thread)` (L182)
  - `__init__(self, fn: Callable[..., Any], args: tuple[Any, ...], kwargs: dict[str, Any], op_name: str = '', on_finished: Callable[[Any], None] | None = None, on_failed: Callable[[Exception], None] | None = None, on_progress: Callable[[int], None] | None = None, cancel_event: threading.Event | None = None, worker_id: int | None = None, scheduled_at: float | None = None)`
  - `run(self) -> None`
  - `isRunning(self) -> bool`
  - `wait(self, timeout: float | None = None) -> bool`
  - `quit(self) -> None`
- `def wait_for_active_workers(timeout: float = 2.0) -> bool` (L330)
- `def run_in_background(fn: Callable[..., Any], *args: Any, op_name: str = '', on_finished: Callable[[Any], None] | None = None, on_failed: Callable[[Exception], None] | None = None, on_progress: Callable[[int], None] | None = None, cancel_event: threading.Event | None = None, **kwargs: Any) -> WorkerThread` (L341)

### `src/wrench/watcher/inotify_watcher.py` (804 lines)
- `def stop_all_active_watchers() -> None` (L255)
- `class RepoWatcher(QObject)` (L265)
  - **Signals:** `status_changed = Signal(); adaptive_fallback_activated = Signal(str, str); repo_missing = Signal(str)`
  - `__init__(self, repo_path: Path | str, on_change = None, parent = None, debounce_ms: int | None = None, settings_registry: SettingsRegistry | None = None)`
  - `status_info(self) -> WatcherStatusInfo`
  - `suspend(self) -> None`
  - `resume(self, grace_ms: int = 150) -> None`
  - `start(self) -> None`
  - `wait_until_ready(self, timeout: float = 3.0) -> bool`
  - `stop(self) -> None`

### `src/wrench/watcher/polling_fallback.py` (119 lines)
- `class PollingFallback(QObject)` (L20)
  - `__init__(self, repo_path: Path, signal: Signal, parent = None, interval_ms: int = 2000, git_dir: Path | None = None, on_missing: Callable[[], None] | None = None)`
  - `start(self) -> None`
  - `stop(self) -> None`
