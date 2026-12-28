# ruff: noqa: E501
"""Canonical setting specs and category order for the settings registry.

Split out of settings_registry.py (audit F-15); settings_registry re-exports both names.
"""

from __future__ import annotations

from wrench.storage.settings_types import SettingScope, SettingSpec, SettingTier, SettingType

# Canonical 13-category setting specs covering all v1 & v2 modules
DEFAULT_SETTING_SPECS: dict[str, SettingSpec] = {
    # 1. General & UI
    "ui.theme_mode": SettingSpec(
        key="ui.theme_mode",
        category="General & UI",
        label="Color Theme",
        description="Application color palette (system default, dark, or light).",
        setting_type=SettingType.CHOICE,
        default="system",
        choices=("system", "dark", "light"),
        scope=SettingScope.GLOBAL_ONLY,
        tier=SettingTier.NORMAL,
        requires_restart=False,
    ),
    "ui.font_size_pt": SettingSpec(
        key="ui.font_size_pt",
        category="General & UI",
        label="Interface Font Size",
        description="Base UI typography size in points.",
        setting_type=SettingType.INT,
        default=10,
        min_value=8,
        max_value=18,
        scope=SettingScope.GLOBAL_ONLY,
        tier=SettingTier.NORMAL,
    ),
    "ui.confirm_destructive_actions": SettingSpec(
        key="ui.confirm_destructive_actions",
        category="General & UI",
        label="Confirm Destructive Actions",
        description=(
            "Prompt for confirmation before discarding "
            "changes, hard resets, or deleting branches."
        ),
        setting_type=SettingType.BOOL,
        default=True,
        tier=SettingTier.NORMAL,
    ),
    "ui.avatars_gravatar": SettingSpec(
        key="ui.avatars_gravatar",
        category="General & UI",
        label="Gravatar Avatar Integration",
        description="Fetch author avatars from Gravatar service when local avatar is missing.",
        setting_type=SettingType.BOOL,
        default=False,
        tier=SettingTier.NORMAL,
    ),
    # Yes, same key name as the raw layout JSON blob in app_settings — migration skips blobs.
    "ui.session_state": SettingSpec(
        key="ui.session_state",
        category="General & UI",
        label="Restore Session State",
        description=(
            "Reopen previously active repositories, panels, " "and selected branches upon startup."
        ),
        setting_type=SettingType.BOOL,
        default=True,
        scope=SettingScope.GLOBAL_ONLY,
        tier=SettingTier.NORMAL,
    ),
    "ui.humor_lines": SettingSpec(
        key="ui.humor_lines",
        category="General & UI",
        label="Lighthearted Status Messages",
        description="Display witty status lines in the bottom activity bar during idle periods.",
        setting_type=SettingType.BOOL,
        default=True,
        scope=SettingScope.GLOBAL_ONLY,
        tier=SettingTier.NORMAL,
    ),
    "ui.activity_dock.max_lines": SettingSpec(
        key="ui.activity_dock.max_lines",
        category="General & UI",
        label="Activity Log History Depth",
        description="Maximum lines preserved in the bottom activity log drawer before truncation.",
        setting_type=SettingType.INT,
        default=500,
        min_value=50,
        max_value=5000,
        scope=SettingScope.GLOBAL_ONLY,
    ),
    "ui.show_cli_preview_in_dialogs": SettingSpec(
        key="ui.show_cli_preview_in_dialogs",
        category="General & UI",
        label="CLI Command Preview Footer",
        description=(
            "Render the exact equivalent Git CLI " "invocation at the bottom of action dialogs."
        ),
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "workspace.restore_session_on_startup": SettingSpec(
        key="workspace.restore_session_on_startup",
        category="General & UI",
        label="Restore Open Repositories on Startup",
        description=(
            "Automatically reopen all workspace repository tabs " "active when the app last closed."
        ),
        setting_type=SettingType.BOOL,
        default=True,
        scope=SettingScope.GLOBAL_ONLY,
        tier=SettingTier.NORMAL,
    ),
    "ui.settings_view_mode": SettingSpec(
        key="ui.settings_view_mode",
        category="General & UI",
        label="Preferences View Mode",
        description="Display basic user preferences (normal) or all advanced settings (advanced).",
        setting_type=SettingType.CHOICE,
        default="normal",
        choices=("normal", "advanced"),
        scope=SettingScope.GLOBAL_ONLY,
        tier=SettingTier.ADVANCED,
    ),
    "repo.recent_max_count": SettingSpec(
        key="repo.recent_max_count",
        category="General & UI",
        label="Recent Repositories Limit",
        description="Maximum number of repositories remembered in the File > Open Recent menu.",
        setting_type=SettingType.INT,
        default=20,
        min_value=5,
        max_value=100,
        scope=SettingScope.GLOBAL_ONLY,
    ),
    "repo.auto_discovery.enabled": SettingSpec(
        key="repo.auto_discovery.enabled",
        category="General & UI",
        label="Background Repository Discovery",
        description=(
            "Scan common development directories for " "newly initialized or cloned repositories."
        ),
        setting_type=SettingType.BOOL,
        default=True,
        scope=SettingScope.GLOBAL_ONLY,
    ),
    "help.tooltip_mode": SettingSpec(
        key="help.tooltip_mode",
        category="General & UI",
        label="Tooltip Detail Level",
        description=(
            "Style and verbosity of contextual hover " "cards across Git operations and settings."
        ),
        setting_type=SettingType.CHOICE,
        default="beginner_rich",
        choices=("beginner_rich", "compact_shortcut_only", "off"),
        scope=SettingScope.GLOBAL_ONLY,
    ),
    "help.tooltip_delay_ms": SettingSpec(
        key="help.tooltip_delay_ms",
        category="General & UI",
        label="Tooltip Hover Delay",
        description="Milliseconds pointer must hover before contextual explanation appears.",
        setting_type=SettingType.INT,
        default=500,
        min_value=100,
        max_value=2000,
        parent_toggle_key="help.tooltip_mode",
        scope=SettingScope.GLOBAL_ONLY,
    ),
    "workspace.named_sessions.enabled": SettingSpec(
        key="workspace.named_sessions.enabled",
        category="General & UI",
        label="Named Workspace Sessions",
        description="Enable saving and restoring named multi-tab repository workspace sessions.",
        setting_type=SettingType.BOOL,
        default=True,
        tier=SettingTier.ADVANCED,
        scope=SettingScope.GLOBAL_ONLY,
    ),
    # 2. Staging & Commits
    "staging.line_staging.enabled": SettingSpec(
        key="staging.line_staging.enabled",
        category="Staging & Commits",
        label="Interactive Hunk & Line Staging",
        description=(
            "Allow staging or discarding individual diff " "lines and hunks in the Changes view."
        ),
        setting_type=SettingType.BOOL,
        default=True,
        tier=SettingTier.NORMAL,
    ),
    "commit.subject_max_length_guide": SettingSpec(
        key="commit.subject_max_length_guide",
        category="Staging & Commits",
        label="Subject Line Length Guide",
        description="Soft character limit guide displayed in commit editor summary field.",
        setting_type=SettingType.INT,
        default=50,
        min_value=0,
        max_value=120,
    ),
    "commit.body_wrap_column": SettingSpec(
        key="commit.body_wrap_column",
        category="Staging & Commits",
        label="Body Wrap Column Guide",
        description="Column guide marker for wrapping commit description body text.",
        setting_type=SettingType.INT,
        default=72,
        min_value=0,
        max_value=160,
    ),
    "commit.auto_stage_all_if_empty": SettingSpec(
        key="commit.auto_stage_all_if_empty",
        category="Staging & Commits",
        label="Auto-stage All If Staging Empty",
        description=(
            "Automatically stage all tracked modified files " "when committing with an empty stage."
        ),
        setting_type=SettingType.BOOL,
        default=False,
    ),
    "commit.undo_button.enabled": SettingSpec(
        key="commit.undo_button.enabled",
        category="Staging & Commits",
        label="Show Undo Last Commit Button",
        description=(
            "Render an instant 1-click Undo button in the "
            "Changes view right after a commit is created."
        ),
        setting_type=SettingType.BOOL,
        default=True,
        tier=SettingTier.NORMAL,
    ),
    # 3. Commit Graph
    "graph.show_lanes": SettingSpec(
        key="graph.show_lanes",
        category="Commit Graph",
        label="Render Branch Lanes",
        description="Draw topological branch lane curves connecting commits in the history table.",
        setting_type=SettingType.BOOL,
        default=True,
        tier=SettingTier.NORMAL,
    ),
    "graph.lane_width_px": SettingSpec(
        key="graph.lane_width_px",
        category="Commit Graph",
        label="Branch Lane Column Width",
        description="Pixel width per parallel branch lane in the DAG visualization.",
        setting_type=SettingType.INT,
        default=16,
        min_value=10,
        max_value=32,
    ),
    "graph.row_height_px": SettingSpec(
        key="graph.row_height_px",
        category="Commit Graph",
        label="Graph Row Height",
        description="Pixel height per commit row in the history list.",
        setting_type=SettingType.INT,
        default=28,
        min_value=20,
        max_value=48,
    ),
    "graph.date_format": SettingSpec(
        key="graph.date_format",
        category="Commit Graph",
        label="Commit Date Display Format",
        description="How commit timestamps are formatted in history tables.",
        setting_type=SettingType.CHOICE,
        default="relative",
        choices=("relative", "iso", "locale"),
        tier=SettingTier.NORMAL,
    ),
    "graph.show_avatars": SettingSpec(
        key="graph.show_avatars",
        category="Commit Graph",
        label="Render Author Avatars",
        description="Display circular author avatar images in commit history rows.",
        setting_type=SettingType.BOOL,
        default=True,
        tier=SettingTier.NORMAL,
    ),
    "graph.sort_order": SettingSpec(
        key="graph.sort_order",
        category="Commit Graph",
        label="Commit Sort Order",
        description=(
            "Ordering rule for commits in the " "graph (topological DAG order vs chronological)."
        ),
        setting_type=SettingType.CHOICE,
        default="topo",
        choices=("topo", "date"),
    ),
    "graph.cherry_pick_revert.enabled": SettingSpec(
        key="graph.cherry_pick_revert.enabled",
        category="Commit Graph",
        label="Enable Cherry-Pick & Revert Context Actions",
        description="Provide Cherry-Pick and Revert actions in commit context menus.",
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "graph.cherry_pick_revert.default_no_commit": SettingSpec(
        key="graph.cherry_pick_revert.default_no_commit",
        category="Commit Graph",
        label="Stage Cherry-Pick/Revert Without Committing",
        description=(
            "Pass --no-commit by default so changes " "are staged for review before committing."
        ),
        setting_type=SettingType.BOOL,
        default=False,
        parent_toggle_key="graph.cherry_pick_revert.enabled",
    ),
    "graph.cherry_pick_revert.record_origin_x": SettingSpec(
        key="graph.cherry_pick_revert.record_origin_x",
        category="Commit Graph",
        label="Append -x Origin Line to Cherry-Picks",
        description=(
            "Append '(cherry picked from commit " "...)' line to cherry-picked commit messages."
        ),
        setting_type=SettingType.BOOL,
        default=True,
        parent_toggle_key="graph.cherry_pick_revert.enabled",
    ),
    # 4. Diff & Merge
    "diff.context_lines": SettingSpec(
        key="diff.context_lines",
        category="Diff & Merge",
        label="Diff Context Lines",
        description="Number of unchanged surrounding context lines rendered around diff hunks.",
        setting_type=SettingType.INT,
        default=3,
        min_value=1,
        max_value=20,
        tier=SettingTier.NORMAL,
    ),
    "diff.ignore_whitespace_mode": SettingSpec(
        key="diff.ignore_whitespace_mode",
        category="Diff & Merge",
        label="Whitespace Comparison Mode",
        description="Filter rule for whitespace modifications in diff calculations.",
        setting_type=SettingType.CHOICE,
        default="none",
        choices=("none", "trailing", "all"),
    ),
    "merge.default_strategy": SettingSpec(
        key="merge.default_strategy",
        category="Diff & Merge",
        label="Default Merge Strategy",
        description="Fast-forward strategy applied when merging branches.",
        setting_type=SettingType.CHOICE,
        default="merge",
        choices=("merge", "ff-only", "no-ff"),
        tier=SettingTier.NORMAL,
    ),
    "merge.builtin_3way_tool.enabled": SettingSpec(
        key="merge.builtin_3way_tool.enabled",
        category="Diff & Merge",
        label="Built-in 3-Way Conflict Resolver",
        description="Launch Wrench's visual 3-way conflict resolver for conflicted files.",
        setting_type=SettingType.BOOL,
        default=True,
    ),
    # 5. Branches & Stacks
    "reset.show_visual_preview_dialog": SettingSpec(
        key="reset.show_visual_preview_dialog",
        category="Branches & Stacks",
        label="Show Visual Reset Impact Preview",
        description=(
            "Present a visual explanation card before "
            "executing soft, mixed, or hard branch resets."
        ),
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "rebase.interactive_ui.enabled": SettingSpec(
        key="rebase.interactive_ui.enabled",
        category="Branches & Stacks",
        label="Enable Visual Interactive Rebase UI",
        description="Provide graphical drag-and-drop reordering, squashing, and rewording dialog.",
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "rebase.autostash": SettingSpec(
        key="rebase.autostash",
        category="Branches & Stacks",
        label="Auto-stash During Rebase (--autostash)",
        description=(
            "Automatically stash and pop dirty " "working directory modifications across rebases."
        ),
        setting_type=SettingType.BOOL,
        default=True,
        parent_toggle_key="rebase.interactive_ui.enabled",
    ),
    "rebase.autosquash": SettingSpec(
        key="rebase.autosquash",
        category="Branches & Stacks",
        label="Auto-squash Fixup Commits (--autosquash)",
        description="Automatically sort and merge fixup! and squash! commits into target commits.",
        setting_type=SettingType.BOOL,
        default=True,
        parent_toggle_key="rebase.interactive_ui.enabled",
    ),
    "rebase.conflict_prediction_enabled": SettingSpec(
        key="rebase.conflict_prediction_enabled",
        category="Branches & Stacks",
        label="Predict Rebase Conflicts in Advance",
        description=(
            "Dry-run rebase commits against upstream tree " "to warn of merge conflicts beforehand."
        ),
        setting_type=SettingType.BOOL,
        default=True,
        parent_toggle_key="rebase.interactive_ui.enabled",
    ),
    "stacks.enabled": SettingSpec(
        key="stacks.enabled",
        category="Branches & Stacks",
        label="Stacked Branches Workflow",
        description=(
            "Manage dependent stacked feature branches "
            "with automated cascade restacking (--update-refs)."
        ),
        setting_type=SettingType.BOOL,
        default=True,
    ),
    # 6. Worktrees & Submodules
    "worktrees.enabled": SettingSpec(
        key="worktrees.enabled",
        category="Worktrees & Submodules",
        label="Git Worktrees Manager",
        description=(
            "Inspect, add, and switch linked "
            "working trees for parallel multi-branch development."
        ),
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "worktrees.bare_hub.enabled": SettingSpec(
        key="worktrees.bare_hub.enabled",
        category="Worktrees & Submodules",
        label="Bare Repository Hub Mode",
        description=(
            "Render a centralized worktree management " "grid when opening bare Git repositories."
        ),
        setting_type=SettingType.BOOL,
        default=True,
        parent_toggle_key="worktrees.enabled",
    ),
    "worktrees.path_template": SettingSpec(
        key="worktrees.path_template",
        category="Worktrees & Submodules",
        label="Default Worktree Path Template",
        description=(
            "Directory naming template for newly created worktrees ({repo_name}, {branch_slug})."
        ),
        setting_type=SettingType.STR,
        default="../{repo_name}-{branch_slug}",
        parent_toggle_key="worktrees.enabled",
        scope=SettingScope.REPO_OVERRIDABLE,
        tier=SettingTier.ADVANCED,
    ),
    "worktrees.cross_cherry_pick.enabled": SettingSpec(
        key="worktrees.cross_cherry_pick.enabled",
        category="Worktrees & Submodules",
        label="Cross-Worktree Cherry-Pick",
        description="Allow cherry-picking commits directly from history into another linked worktree.",
        setting_type=SettingType.BOOL,
        default=True,
        parent_toggle_key="worktrees.enabled",
        tier=SettingTier.ADVANCED,
    ),
    "submodules.enabled": SettingSpec(
        key="submodules.enabled",
        category="Worktrees & Submodules",
        label="Git Submodules Manager",
        description="Display submodules panel with recursive sync, init, and dirty status badges.",
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "submodules.auto_init": SettingSpec(
        key="submodules.auto_init",
        category="Worktrees & Submodules",
        label="Auto-initialize Submodules",
        description=(
            "Run git submodule update --init " "--recursive automatically after clone or fetch."
        ),
        setting_type=SettingType.BOOL,
        default=True,
        parent_toggle_key="submodules.enabled",
    ),
    "monorepo.sparse_checkout_ui.enabled": SettingSpec(
        key="monorepo.sparse_checkout_ui.enabled",
        category="Worktrees & Submodules",
        label="Sparse-Checkout Directory Manager UI",
        description=(
            "Enable the monorepo sparse-checkout directory picker dialog "
            "and Clone dialog partial/sparse options."
        ),
        setting_type=SettingType.BOOL,
        default=True,
    ),
    # 7. Remotes & LFS
    "remote.auto_fetch.enabled": SettingSpec(
        key="remote.auto_fetch.enabled",
        category="Remotes & LFS",
        label="Background Remote Auto-Fetch",
        description="Periodically check configured remotes in the background for incoming commits.",
        setting_type=SettingType.BOOL,
        default=True,
        tier=SettingTier.NORMAL,
    ),
    "remote.auto_fetch.interval_seconds": SettingSpec(
        key="remote.auto_fetch.interval_seconds",
        category="Remotes & LFS",
        label="Auto-Fetch Interval (seconds)",
        description="Seconds between automatic background fetch operations.",
        setting_type=SettingType.INT,
        default=180,
        min_value=30,
        max_value=3600,
        parent_toggle_key="remote.auto_fetch.enabled",
    ),
    "remote.pull_default_mode": SettingSpec(
        key="remote.pull_default_mode",
        category="Remotes & LFS",
        label="Default Pull Mode",
        description=(
            "Strategy used when pulling upstream " "branches (fast-forward only, rebase, or merge)."
        ),
        setting_type=SettingType.CHOICE,
        default="ff-only",
        choices=("ff-only", "rebase", "merge"),
    ),
    "remote.force_push_mode": SettingSpec(
        key="remote.force_push_mode",
        category="Remotes & LFS",
        label="Force Push Restriction Mode",
        description=(
            "Allow or restrict force pushes " "to prevent accidental remote history clobbering."
        ),
        setting_type=SettingType.CHOICE,
        default="force-with-lease",
        choices=("disabled", "force-with-lease", "force"),
    ),
    "remote.prune_on_fetch": SettingSpec(
        key="remote.prune_on_fetch",
        category="Remotes & LFS",
        label="Prune Stale Remote Branches on Fetch",
        description=(
            "Remove local remote-tracking references that no "
            "longer exist on the remote repository."
        ),
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "lfs.enabled": SettingSpec(
        key="lfs.enabled",
        category="Remotes & LFS",
        label="Git LFS Support",
        description="Detect LFS tracked files, inspect locks, and manage LFS object downloads.",
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "clone.default_filter_mode": SettingSpec(
        key="clone.default_filter_mode",
        category="Remotes & LFS",
        label="Default Partial-Clone Object Filter",
        description=(
            "Pre-selected Git partial-clone --filter preset in the Clone Repository dialog "
            "(none for full clone, blob:none for treeless blobs, tree:0 for minimal trees)."
        ),
        setting_type=SettingType.CHOICE,
        default="none",
        choices=("none", "blob:none", "tree:0"),
        scope=SettingScope.GLOBAL_ONLY,
    ),
    # 8. Forges & CI
    "forge.enabled": SettingSpec(
        key="forge.enabled",
        category="Forges & CI",
        label="Forge Integrations Master Toggle",
        description=(
            "Enable online forge capabilities (pull " "requests, issues, review overlays, CI logs)."
        ),
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "forge.github.enabled": SettingSpec(
        key="forge.github.enabled",
        category="Forges & CI",
        label="GitHub Integration",
        description="Connect to GitHub.com and GitHub Enterprise instances.",
        setting_type=SettingType.BOOL,
        default=True,
        parent_toggle_key="forge.enabled",
    ),
    "forge.gitlab.enabled": SettingSpec(
        key="forge.gitlab.enabled",
        category="Forges & CI",
        label="GitLab Integration",
        description="Connect to GitLab.com and self-hosted GitLab servers.",
        setting_type=SettingType.BOOL,
        default=True,
        parent_toggle_key="forge.enabled",
    ),
    "forge.forgejo.enabled": SettingSpec(
        key="forge.forgejo.enabled",
        category="Forges & CI",
        label="Forgejo / Gitea Integration",
        description="Connect to Forgejo and Gitea lightweight self-hosted forges.",
        setting_type=SettingType.BOOL,
        default=True,
        parent_toggle_key="forge.enabled",
    ),
    "forge.bitbucket.enabled": SettingSpec(
        key="forge.bitbucket.enabled",
        category="Forges & CI",
        label="Bitbucket Integration",
        description="Connect to Bitbucket Cloud and Data Center workspaces.",
        setting_type=SettingType.BOOL,
        default=True,
        parent_toggle_key="forge.enabled",
    ),
    "forge.ci_badges.enabled": SettingSpec(
        key="forge.ci_badges.enabled",
        category="Forges & CI",
        label="Render CI Status Badges",
        description="Display pass/fail/pending CI build status icons directly on commit rows.",
        setting_type=SettingType.BOOL,
        default=True,
        parent_toggle_key="forge.enabled",
    ),
    "forge.poll_interval_seconds": SettingSpec(
        key="forge.poll_interval_seconds",
        category="Forges & CI",
        label="Forge Status Poll Interval (seconds)",
        description="Interval between background queries for PR and CI status updates.",
        setting_type=SettingType.INT,
        default=120,
        min_value=30,
        max_value=3600,
        parent_toggle_key="forge.enabled",
    ),
    # Needs a restart because forge.registry caches entry_points once — keeps plugins fenced.
    "forge.allow_third_party_entrypoint_plugins": SettingSpec(
        key="forge.allow_third_party_entrypoint_plugins",
        category="Forges & CI",
        label="Allow Third-Party Forge Plugins",
        description="Discover and load community forge adapter plugins via entry_points.",
        setting_type=SettingType.BOOL,
        default=True,
        parent_toggle_key="forge.enabled",
        requires_restart=True,
    ),
    "credentials.multi_account_rules.enabled": SettingSpec(
        key="credentials.multi_account_rules.enabled",
        category="Forges & CI",
        label="Enable per-repository / directory multi-account & SSH key routing",
        description=(
            "Route repositories by directory prefix to a forge account, SSH key, "
            "and Git author identity."
        ),
        setting_type=SettingType.BOOL,
        default=True,
        scope=SettingScope.GLOBAL_ONLY,
        tier=SettingTier.NORMAL,
    ),
    "forge.assisted_setup.enabled": SettingSpec(
        key="forge.assisted_setup.enabled",
        category="Forges & CI",
        label="Enable Assisted Multi-Forge Setup & Auto-Link Wizard for unlinked repositories",
        description=(
            "Detect unlinked local repositories across forges, verify tokens into the "
            "system keyring, and batch-link matching accounts."
        ),
        setting_type=SettingType.BOOL,
        default=True,
        parent_toggle_key="forge.enabled",
        scope=SettingScope.GLOBAL_ONLY,
        tier=SettingTier.NORMAL,
    ),
    # 9. Hooks & Signing
    "hooks.enabled": SettingSpec(
        key="hooks.enabled",
        category="Hooks & Signing",
        label="Execute Git Client Hooks",
        description="Run pre-commit, commit-msg, and pre-push hooks located in .git/hooks.",
        setting_type=SettingType.BOOL,
        default=True,
        tier=SettingTier.NORMAL,
    ),
    "signing.enabled": SettingSpec(
        key="signing.enabled",
        category="Hooks & Signing",
        label="Cryptographic Commit & Tag Signing",
        description="Sign all newly created commits and tags using GPG or SSH keys.",
        setting_type=SettingType.BOOL,
        default=False,
    ),
    "signing.format": SettingSpec(
        key="signing.format",
        category="Hooks & Signing",
        label="Signing Key Format (gpg.format)",
        description="Cryptographic format used by git for commit and tag signatures.",
        setting_type=SettingType.CHOICE,
        default="auto",
        choices=("auto", "openpgp", "ssh", "x509"),
        parent_toggle_key="signing.enabled",
        scope=SettingScope.REPO_OVERRIDABLE,
        tier=SettingTier.ADVANCED,
    ),
    "signing.key_id_or_path": SettingSpec(
        key="signing.key_id_or_path",
        category="Hooks & Signing",
        label="Signing Key ID or Public Key Path",
        description="Signing GPG Key ID or SSH Public Key Path (~/.ssh/id_ed25519.pub).",
        setting_type=SettingType.STR,
        default="",
        parent_toggle_key="signing.enabled",
        scope=SettingScope.REPO_OVERRIDABLE,
        tier=SettingTier.ADVANCED,
    ),
    "signing.sign_commits_by_default": SettingSpec(
        key="signing.sign_commits_by_default",
        category="Hooks & Signing",
        label="Sign Commits by Default (-S)",
        description="Automatically pass -S when committing changes.",
        setting_type=SettingType.BOOL,
        default=True,
        parent_toggle_key="signing.enabled",
        scope=SettingScope.REPO_OVERRIDABLE,
        tier=SettingTier.ADVANCED,
    ),
    "signing.sign_tags_by_default": SettingSpec(
        key="signing.sign_tags_by_default",
        category="Hooks & Signing",
        label="Sign Tags by Default (-s)",
        description="Automatically sign newly created tags.",
        setting_type=SettingType.BOOL,
        default=True,
        parent_toggle_key="signing.enabled",
        scope=SettingScope.REPO_OVERRIDABLE,
        tier=SettingTier.ADVANCED,
    ),
    "signing.gui_askpass_fallback.enabled": SettingSpec(
        key="signing.gui_askpass_fallback.enabled",
        category="Hooks & Signing",
        label="GUI Passphrase Prompt Fallback",
        description="Prompt for GPG/SSH key passphrase in GUI dialog if agent is locked.",
        setting_type=SettingType.BOOL,
        default=True,
        parent_toggle_key="signing.enabled",
        tier=SettingTier.ADVANCED,
    ),
    "signing.verify_badges_in_graph.enabled": SettingSpec(
        key="signing.verify_badges_in_graph.enabled",
        category="Hooks & Signing",
        label="Verify Signatures in Graph",
        description="Validate and display [✓ Verified] cryptographic signature badges on commits.",
        setting_type=SettingType.BOOL,
        default=True,
    ),
    # 10. Blame & Search
    "blame.enabled": SettingSpec(
        key="blame.enabled",
        category="Blame & Search",
        label="Interactive File Blame Gutter",
        description=(
            "Render syntax-highlighted blame gutters with " "commit provenance and age heatmaps."
        ),
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "search.pickaxe.enabled": SettingSpec(
        key="search.pickaxe.enabled",
        category="Blame & Search",
        label="Pickaxe (-S/-G) Code History Search",
        description=(
            "Search repository commit history for additions " "or removals of specific code tokens."
        ),
        setting_type=SettingType.BOOL,
        default=True,
    ),
    # 11. Watcher & Performance
    "watcher.inotify.enabled": SettingSpec(
        key="watcher.inotify.enabled",
        category="Watcher & Performance",
        label="Filesystem Watcher (inotify)",
        description=(
            "Monitor working tree changes in real "
            "time and refresh the Changes view automatically."
        ),
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "watcher.debounce_ms": SettingSpec(
        key="watcher.debounce_ms",
        category="Watcher & Performance",
        label="File Watcher Debounce (ms)",
        description="Milliseconds to coalesce rapid filesystem events before triggering UI reload.",
        setting_type=SettingType.INT,
        default=300,
        min_value=50,
        max_value=5000,
        parent_toggle_key="watcher.inotify.enabled",
    ),
    "watcher.refresh_on_window_focus": SettingSpec(
        key="watcher.refresh_on_window_focus",
        category="Watcher & Performance",
        label="Refresh on Window Focus",
        description="Trigger repository status check whenever Wrench window regains desktop focus.",
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "watcher.lock_recovery_prompt.enabled": SettingSpec(
        key="watcher.lock_recovery_prompt.enabled",
        category="Watcher & Performance",
        label="Stale Lock Recovery Prompt",
        description=(
            "Offer to safely clear lingering " "index.lock files after an interrupted operation."
        ),
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "performance.worker_thread_count": SettingSpec(
        key="performance.worker_thread_count",
        category="Watcher & Performance",
        label="Background Worker Threads",
        description=(
            "Number of concurrent worker threads allocated "
            "for diff, walk, and network operations."
        ),
        setting_type=SettingType.INT,
        default=4,
        min_value=1,
        max_value=16,
        scope=SettingScope.GLOBAL_ONLY,
        requires_restart=True,
    ),
    "performance.max_diff_file_size_kb": SettingSpec(
        key="performance.max_diff_file_size_kb",
        category="Watcher & Performance",
        label="Maximum Diff File Size (KB)",
        description=(
            "Files larger than this threshold show a "
            "collapsed warning rather than full syntax diff."
        ),
        setting_type=SettingType.INT,
        default=2048,
        min_value=128,
        max_value=32768,
    ),
    "watcher.monorepo_adaptive_fallback.enabled": SettingSpec(
        key="watcher.monorepo_adaptive_fallback.enabled",
        category="Watcher & Performance",
        label="Monorepo Adaptive Watcher Fallback",
        description=(
            "Automatically fall back to watching only .git metadata (HEAD, index, refs) "
            "when full working-tree inotify reaches OS watch limits."
        ),
        setting_type=SettingType.BOOL,
        default=True,
        parent_toggle_key="watcher.inotify.enabled",
    ),
    "performance.graph_page_size": SettingSpec(
        key="performance.graph_page_size",
        category="Watcher & Performance",
        label="Commit Graph Scroll Page Size",
        description=(
            "Number of commits fetched per incremental page when scrolling through "
            "large commit histories."
        ),
        setting_type=SettingType.INT,
        default=500,
        min_value=100,
        max_value=5000,
    ),
    "maintenance.auto_commit_graph.enabled": SettingSpec(
        key="maintenance.auto_commit_graph.enabled",
        category="Watcher & Performance",
        label="Background Commit-Graph Maintenance",
        description=(
            "Maintain .git/objects/info/commit-graph with changed-path bloom filters "
            "in the background when opening large repositories."
        ),
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "performance.async_diff_loading.enabled": SettingSpec(
        key="performance.async_diff_loading.enabled",
        category="Watcher & Performance",
        label="Async Coalesced Diff Loading",
        description=(
            "Load file diffs off the UI thread and coalesce rapid file selection "
            "changes to keep scrolling and keyboard navigation responsive."
        ),
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "performance.diff_switch_coalesce_ms": SettingSpec(
        key="performance.diff_switch_coalesce_ms",
        category="Watcher & Performance",
        label="Diff Switch Coalesce Delay (ms)",
        description=(
            "Delay in milliseconds before dispatching an async diff load when "
            "rapidly navigating between changed files."
        ),
        setting_type=SettingType.INT,
        default=35,
        min_value=0,
        max_value=250,
        parent_toggle_key="performance.async_diff_loading.enabled",
    ),
    "performance.ref_metadata_cache.enabled": SettingSpec(
        key="performance.ref_metadata_cache.enabled",
        category="Watcher & Performance",
        label="In-Memory Ref Metadata Cache",
        description=(
            "Cache branch ahead/behind sync status and ref sidebar trees in memory, "
            "automatically invalidating whenever repository refs change."
        ),
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "performance.activity_log_batch_flush.enabled": SettingSpec(
        key="performance.activity_log_batch_flush.enabled",
        category="Watcher & Performance",
        label="Batch Activity Log Scrollback Flushes",
        description=(
            "Coalesce bursts of Activity Log scrollback lines into 50ms flush ticks "
            "to avoid GUI thread repaint stalls during verbose Git output."
        ),
        setting_type=SettingType.BOOL,
        default=True,
        scope=SettingScope.GLOBAL_ONLY,
    ),
    # 12. Safety & Backups
    "safety.commit_partially_staged_mode": SettingSpec(
        key="safety.commit_partially_staged_mode",
        category="Safety & Backups",
        label="Partially Staged Commit Behavior",
        description=(
            "Behavior when committing checked files that have both staged "
            "hunks and unstaged working-tree modifications."
        ),
        setting_type=SettingType.CHOICE,
        default="prompt",
        choices=("prompt", "stage_all", "staged_only"),
        scope=SettingScope.REPO_OVERRIDABLE,
    ),
    "safety.auto_stage_hook_modifications": SettingSpec(
        key="safety.auto_stage_hook_modifications",
        category="Safety & Backups",
        label="Auto-Stage Hook Formatter Output",
        description=(
            "Automatically offer 1-click re-staging and commit retry when "
            "formatters modify files and abort commit."
        ),
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "safety.precommit_tool_search_paths": SettingSpec(
        key="safety.precommit_tool_search_paths",
        category="Safety & Backups",
        label="Virtualenv Tool Discovery",
        description=(
            "Search local project virtual environments (.venv, venv, node_modules) "
            "for linters and formatters before system PATH."
        ),
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "safety.pre_op_snapshot.enabled": SettingSpec(
        key="safety.pre_op_snapshot.enabled",
        category="Safety & Backups",
        label="Pre-Operation Safety Snapshots",
        description=(
            "Create automatic rolling Git stashes before "
            "hard resets, rebases, or destructive actions."
        ),
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "safety.scheduled_backups.enabled": SettingSpec(
        key="safety.scheduled_backups.enabled",
        category="Safety & Backups",
        label="Periodic Background Safety Backups",
        description="Capture periodic working directory snapshots on a background timer.",
        setting_type=SettingType.BOOL,
        default=False,
    ),
    "safety.op_log_undo_enabled": SettingSpec(
        key="safety.op_log_undo_enabled",
        category="Safety & Backups",
        label="Operation Log & Rollback Engine",
        description=(
            "Record Git operations in a local "
            "journal allowing 1-click rollback of recent commands."
        ),
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "stash.ui.enabled": SettingSpec(
        key="stash.ui.enabled",
        category="Safety & Backups",
        label="Stash Management Surface",
        description="Provide dedicated Stashes drawer and stash/pop/apply toolbar actions.",
        setting_type=SettingType.BOOL,
        default=True,
        tier=SettingTier.NORMAL,
    ),
    "stash.confirm_before_drop": SettingSpec(
        key="stash.confirm_before_drop",
        category="Safety & Backups",
        label="Confirm Stash Drop",
        description=(
            "Prompt for confirmation before permanently " "dropping or clearing saved stashes."
        ),
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "desktop.system_tray.enabled": SettingSpec(
        key="desktop.system_tray.enabled",
        category="Safety & Backups",
        label="System Tray Indicator",
        description=(
            "Show Wrench status icon in the "
            "system notification tray with quick repository switcher."
        ),
        setting_type=SettingType.BOOL,
        default=True,
        scope=SettingScope.GLOBAL_ONLY,
    ),
    # 13. Custom Actions & Shortcuts
    "shortcuts.vim_mode_enabled": SettingSpec(
        key="shortcuts.vim_mode_enabled",
        category="Custom Actions & Shortcuts",
        label="Vim-Style Navigation Keys",
        description="Use h/j/k/l keys for navigating commit lists and diff panels.",
        setting_type=SettingType.BOOL,
        default=False,
        scope=SettingScope.GLOBAL_ONLY,
    ),
    "custom_actions.enabled": SettingSpec(
        key="custom_actions.enabled",
        category="Custom Actions & Shortcuts",
        label="User Custom Script Actions",
        description=(
            "Enable custom shell commands and script "
            "actions configurable in Command Palette (Ctrl+K)."
        ),
        setting_type=SettingType.BOOL,
        default=True,
    ),
    # VP-2.5 Signature Visual Identity & Graph IDE Settings
    "graph.include_remote_branches": SettingSpec(
        key="graph.include_remote_branches",
        category="Commit Graph",
        label="Include Remote Branch Tips & Tags",
        description="Walk remote tracking branches (up to 150 newest) and peeled tags in graph.",
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "graph.show_wip_row": SettingSpec(
        key="graph.show_wip_row",
        category="Commit Graph",
        label="Show // WIP Virtual Row",
        description="Prepend virtual row 0 with dashed connector to HEAD when uncommitted changes exist.",
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "ui.history_three_column_layout": SettingSpec(
        key="ui.history_three_column_layout",
        category="General & UI",
        label="3-Column History IDE Layout",
        description="Displays RefsSidebarWidget, Center Neon Commit Graph with dedicated Branch/Tag column, and CommitInspectorDock.",
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "ui.show_context_header_bar": SettingSpec(
        key="ui.show_context_header_bar",
        category="General & UI",
        label="4-Cell Context Header Bar",
        description="Displays top context header bar with repository switcher, branch switcher, smart sync button, and quick actions.",
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "ui.show_empty_state_launchpad": SettingSpec(
        key="ui.show_empty_state_launchpad",
        category="General & UI",
        label="Empty State Action Launchpad",
        description="Shows 4 action cards and Linus quote in Changes view when working tree has zero changes.",
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "ui.terminal_drawer_height_px": SettingSpec(
        key="ui.terminal_drawer_height_px",
        category="General & UI",
        label="Embedded Git Terminal drawer height (px)",
        description="Saved pixel height of the drag-resizable embedded Git terminal drawer.",
        setting_type=SettingType.INT,
        default=168,
        min_value=110,
        max_value=800,
        scope=SettingScope.GLOBAL_ONLY,
    ),
    "ui.activity_log_height_px": SettingSpec(
        key="ui.activity_log_height_px",
        category="General & UI",
        label="Expandable Activity Log drawer height (px)",
        description="Saved pixel height of the expanded bottom activity log scrollback drawer.",
        setting_type=SettingType.INT,
        default=160,
        min_value=80,
        max_value=600,
        scope=SettingScope.GLOBAL_ONLY,
    ),
    "ui.undo_toast.enabled": SettingSpec(
        key="ui.undo_toast.enabled",
        category="General & UI",
        label="Show Action Undo Toast",
        description="Show a transient toast with an Undo button after commits and history edits.",
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "ui.undo_toast.duration_ms": SettingSpec(
        key="ui.undo_toast.duration_ms",
        category="General & UI",
        label="Undo Toast Duration (ms)",
        description="How long the action undo toast stays visible before auto-hiding.",
        setting_type=SettingType.INT,
        default=8000,
        min_value=2000,
        max_value=60000,
        parent_toggle_key="ui.undo_toast.enabled",
        scope=SettingScope.GLOBAL_ONLY,
    ),
    "ui.tabs_show_repo_name_mode": SettingSpec(
        key="ui.tabs_show_repo_name_mode",
        category="General & UI",
        label="Show Repository Name on Conversation Tabs",
        description="Whether Commit/PR/Issue conversation tab labels include the repository name.",
        setting_type=SettingType.CHOICE,
        default="always",
        choices=("always", "multi_repo_only", "never"),
    ),
    "ui.multi_repo_workspace.enabled": SettingSpec(
        key="ui.multi_repo_workspace.enabled",
        category="General & UI",
        label="Enable Multi-Repository Workspace",
        description="Allow opening and switching between multiple repositories in one workspace.",
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "ui.repo_launchpad_tab.enabled": SettingSpec(
        key="ui.repo_launchpad_tab.enabled",
        category="General & UI",
        label="Show Dedicated Per-Repository Launchpad Tab",
        description="Show a persistent Launchpad (<repo>) overview tab for every open repository.",
        setting_type=SettingType.BOOL,
        default=True,
        scope=SettingScope.GLOBAL_ONLY,
    ),
    "ui.progress_dialog_auto_expand_logs_on_error": SettingSpec(
        key="ui.progress_dialog_auto_expand_logs_on_error",
        category="General & UI",
        label="Auto-Expand Progress Logs on Error",
        description="Automatically expand the detailed Git execution log when a warning or error line arrives.",
        setting_type=SettingType.BOOL,
        default=True,
        scope=SettingScope.GLOBAL_ONLY,
    ),
    "safety.op_log_restore_fidelity": SettingSpec(
        key="safety.op_log_restore_fidelity",
        category="Safety & Backups",
        label="Op-Log Undo/Redo Restore Mode",
        description=(
            "ref_only: fast, restores HEAD/refs only. full_snapshot: also restores the "
            "working tree and index from the safety snapshot taken at the time."
        ),
        setting_type=SettingType.CHOICE,
        default="ref_only",
        choices=["ref_only", "full_snapshot"],
        parent_toggle_key="safety.op_log_undo_enabled",
    ),
    "forge.conversation_threads_enabled": SettingSpec(
        key="forge.conversation_threads_enabled",
        category="Forges & CI",
        label="Enable Issue, PR & Commit Conversation Threads",
        description="Show full conversation threads with in-app replies on Issues, PRs and Commits.",
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "forge.commit_conversations_enabled": SettingSpec(
        key="forge.commit_conversations_enabled",
        category="Forges & CI",
        label="Enable Commit Conversation Threads",
        description="Show the discussion thread attached to individual commits.",
        setting_type=SettingType.BOOL,
        default=True,
        parent_toggle_key="forge.conversation_threads_enabled",
    ),
    "forge.review_comments_enabled": SettingSpec(
        key="forge.review_comments_enabled",
        category="Forges & CI",
        label="Enable PR Review Comments",
        description="Show and allow replying to pull request review comments.",
        setting_type=SettingType.BOOL,
        default=True,
        parent_toggle_key="forge.conversation_threads_enabled",
    ),
    "forge.reactions_enabled": SettingSpec(
        key="forge.reactions_enabled",
        category="Forges & CI",
        label="Enable Comment Reactions",
        description="Show and allow toggling emoji reactions on comments.",
        setting_type=SettingType.BOOL,
        default=True,
        parent_toggle_key="forge.conversation_threads_enabled",
    ),
    "forge.comment_edit_delete_enabled": SettingSpec(
        key="forge.comment_edit_delete_enabled",
        category="Forges & CI",
        label="Enable Comment Edit & Delete",
        description="Allow editing or deleting your own comments from within Wrench.",
        setting_type=SettingType.BOOL,
        default=True,
        parent_toggle_key="forge.conversation_threads_enabled",
    ),
    "forge.mention_autocomplete_enabled": SettingSpec(
        key="forge.mention_autocomplete_enabled",
        category="Forges & CI",
        label="Enable @Mention Autocomplete",
        description="Show an autocomplete popup and hover cards for @mentions in comments.",
        setting_type=SettingType.BOOL,
        default=True,
        parent_toggle_key="forge.conversation_threads_enabled",
    ),
    "forge.commit_mention_autocomplete": SettingSpec(
        key="forge.commit_mention_autocomplete",
        category="Forges & CI",
        label="Enable Commit SHA Autocomplete",
        description="Show an autocomplete popup for commit SHAs referenced in comments.",
        setting_type=SettingType.BOOL,
        default=True,
        parent_toggle_key="forge.conversation_threads_enabled",
    ),
    "forge.cross_reference_links_enabled": SettingSpec(
        key="forge.cross_reference_links_enabled",
        category="Forges & CI",
        label="Enable Cross-Reference Links",
        description="Turn #issue, !pr, and commit-sha mentions in comments into clickable links.",
        setting_type=SettingType.BOOL,
        default=True,
        parent_toggle_key="forge.conversation_threads_enabled",
    ),
    "forge.pr_inline_comments.enabled": SettingSpec(
        key="forge.pr_inline_comments.enabled",
        category="Forges & CI",
        label="Show inline PR review comments inside Diff Viewer",
        description="Render inline pull request review comment threads inside the diff view.",
        setting_type=SettingType.BOOL,
        default=True,
        parent_toggle_key="forge.enabled",
    ),
    "forge.ci_log_streaming.enabled": SettingSpec(
        key="forge.ci_log_streaming.enabled",
        category="Forges & CI",
        label="Enable live CI/CD job log streaming and re-run controls",
        description="Stream live CI/CD step logs in PR detail tabs and allow re-running failed jobs.",
        setting_type=SettingType.BOOL,
        default=True,
        parent_toggle_key="forge.enabled",
    ),
    "reflog.inspector_ui.enabled": SettingSpec(
        key="reflog.inspector_ui.enabled",
        category="Safety & Backups",
        label="Enable Reflog Inspector",
        description="Show the reflog inspector UI for browsing and recovering past HEAD positions.",
        setting_type=SettingType.BOOL,
        default=True,
    ),
    "reflog.max_entries": SettingSpec(
        key="reflog.max_entries",
        category="Safety & Backups",
        label="Reflog Inspector Max Entries",
        description="Maximum number of reflog entries to load and display in the inspector.",
        setting_type=SettingType.INT,
        default=250,
        min_value=50,
        max_value=2000,
        parent_toggle_key="reflog.inspector_ui.enabled",
    ),
    "recovery.keep_out_of_standard_backup_archive": SettingSpec(
        key="recovery.keep_out_of_standard_backup_archive",
        category="Safety & Backups",
        label="Keep Archived Broken Repository After Out-of-Standard Re-Clone",
        description="Retain old_broken_repo/ in the rescue archive after a clean-slate re-clone succeeds.",
        setting_type=SettingType.BOOL,
        default=True,
        scope=SettingScope.GLOBAL_ONLY,
    ),
    "recovery.mommy_scolding_persona.enabled": SettingSpec(
        key="recovery.mommy_scolding_persona.enabled",
        category="Safety & Backups",
        label="Show Composed Mommy Recovery Persona Header",
        description="Show the four-level Mommy Disappointment Meter and scolding dialogue in Disaster Recovery.",
        setting_type=SettingType.BOOL,
        default=True,
        scope=SettingScope.GLOBAL_ONLY,
    ),
    "recovery.live_background_health_pulse.enabled": SettingSpec(
        key="recovery.live_background_health_pulse.enabled",
        category="Safety & Backups",
        label="Enable Background Repository Health Pulse",
        description="Run a fast background catastrophic-state probe on repo open and Git operation failure.",
        setting_type=SettingType.BOOL,
        default=True,
        scope=SettingScope.GLOBAL_ONLY,
    ),
}

CATEGORIES_ORDER = (
    "General & UI",
    "Staging & Commits",
    "Commit Graph",
    "Diff & Merge",
    "Branches & Stacks",
    "Worktrees & Submodules",
    "Remotes & LFS",
    "Forges & CI",
    "Hooks & Signing",
    "Blame & Search",
    "Watcher & Performance",
    "Safety & Backups",
    "Custom Actions & Shortcuts",
)
