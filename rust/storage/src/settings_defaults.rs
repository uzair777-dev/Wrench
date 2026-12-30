//! Port of `src/wrench/storage/settings_defaults.py`.

use crate::settings_types::{SettingScope, SettingSpec, SettingTier, SettingType, SettingValue};

/// Canonical 13-category setting specs covering all v1 & v2 modules.
pub const CATEGORIES_ORDER: [&str; 13] = [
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
];

pub fn default_setting_specs() -> std::collections::HashMap<String, SettingSpec> {
    let specs = vec![
        SettingSpec::new(
            "ui.theme_mode",
            "General & UI",
            "Color Theme",
            "Application color palette (system default, dark, or light).",
            SettingType::Choice,
            SettingValue::Str("system".into()),
        )
        .with_choices(["system", "dark", "light"])
        .with_scope(SettingScope::GlobalOnly)
        .with_tier(SettingTier::Normal)
        .with_requires_restart(false),
        SettingSpec::new(
            "ui.font_size_pt",
            "General & UI",
            "Interface Font Size",
            "Base UI typography size in points.",
            SettingType::Int,
            SettingValue::Int(10),
        )
        .with_min_value(8)
        .with_max_value(18)
        .with_scope(SettingScope::GlobalOnly)
        .with_tier(SettingTier::Normal),
        SettingSpec::new(
            "ui.confirm_destructive_actions",
            "General & UI",
            "Confirm Destructive Actions",
            "Prompt for confirmation before discarding changes, hard resets, or deleting branches.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_tier(SettingTier::Normal),
        SettingSpec::new(
            "ui.avatars_gravatar",
            "General & UI",
            "Gravatar Avatar Integration",
            "Fetch author avatars from Gravatar service when local avatar is missing.",
            SettingType::Bool,
            SettingValue::Bool(false),
        )
        .with_tier(SettingTier::Normal),
        SettingSpec::new(
            "ui.session_state",
            "General & UI",
            "Restore Session State",
            "Reopen previously active repositories, panels, and selected branches upon startup.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_scope(SettingScope::GlobalOnly)
        .with_tier(SettingTier::Normal),
        SettingSpec::new(
            "ui.humor_lines",
            "General & UI",
            "Lighthearted Status Messages",
            "Display witty status lines in the bottom activity bar during idle periods.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_scope(SettingScope::GlobalOnly)
        .with_tier(SettingTier::Normal),
        SettingSpec::new(
            "ui.activity_dock.max_lines",
            "General & UI",
            "Activity Log History Depth",
            "Maximum lines preserved in the bottom activity log drawer before truncation.",
            SettingType::Int,
            SettingValue::Int(500),
        )
        .with_min_value(50)
        .with_max_value(5000)
        .with_scope(SettingScope::GlobalOnly),
        SettingSpec::new(
            "ui.show_cli_preview_in_dialogs",
            "General & UI",
            "CLI Command Preview Footer",
            "Render the exact equivalent Git CLI invocation at the bottom of action dialogs.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "workspace.restore_session_on_startup",
            "General & UI",
            "Restore Open Repositories on Startup",
            "Automatically reopen all workspace repository tabs active when the app last closed.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_scope(SettingScope::GlobalOnly)
        .with_tier(SettingTier::Normal),
        SettingSpec::new(
            "ui.settings_view_mode",
            "General & UI",
            "Preferences View Mode",
            "Display basic user preferences (normal) or all advanced settings (advanced).",
            SettingType::Choice,
            SettingValue::Str("normal".into()),
        )
        .with_choices(["normal", "advanced"])
        .with_scope(SettingScope::GlobalOnly)
        .with_tier(SettingTier::Advanced),
        SettingSpec::new(
            "repo.recent_max_count",
            "General & UI",
            "Recent Repositories Limit",
            "Maximum number of repositories remembered in the File > Open Recent menu.",
            SettingType::Int,
            SettingValue::Int(20),
        )
        .with_min_value(5)
        .with_max_value(100)
        .with_scope(SettingScope::GlobalOnly),
        SettingSpec::new(
            "repo.auto_discovery.enabled",
            "General & UI",
            "Background Repository Discovery",
            "Scan common development directories for newly initialized or cloned repositories.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_scope(SettingScope::GlobalOnly),
        SettingSpec::new(
            "help.tooltip_mode",
            "General & UI",
            "Tooltip Detail Level",
            "Style and verbosity of contextual hover cards across Git operations and settings.",
            SettingType::Choice,
            SettingValue::Str("beginner_rich".into()),
        )
        .with_choices(["beginner_rich", "compact_shortcut_only", "off"])
        .with_scope(SettingScope::GlobalOnly),
        SettingSpec::new(
            "help.tooltip_delay_ms",
            "General & UI",
            "Tooltip Hover Delay",
            "Milliseconds pointer must hover before contextual explanation appears.",
            SettingType::Int,
            SettingValue::Int(500),
        )
        .with_min_value(100)
        .with_max_value(2000)
        .with_parent_toggle_key("help.tooltip_mode")
        .with_scope(SettingScope::GlobalOnly),
        SettingSpec::new(
            "workspace.named_sessions.enabled",
            "General & UI",
            "Named Workspace Sessions",
            "Enable saving and restoring named multi-tab repository workspace sessions.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_tier(SettingTier::Advanced)
        .with_scope(SettingScope::GlobalOnly),
        SettingSpec::new(
            "staging.line_staging.enabled",
            "Staging & Commits",
            "Interactive Hunk & Line Staging",
            "Allow staging or discarding individual diff lines and hunks in the Changes view.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_tier(SettingTier::Normal),
        SettingSpec::new(
            "commit.subject_max_length_guide",
            "Staging & Commits",
            "Subject Line Length Guide",
            "Soft character limit guide displayed in commit editor summary field.",
            SettingType::Int,
            SettingValue::Int(50),
        )
        .with_min_value(0)
        .with_max_value(120),
        SettingSpec::new(
            "commit.body_wrap_column",
            "Staging & Commits",
            "Body Wrap Column Guide",
            "Column guide marker for wrapping commit description body text.",
            SettingType::Int,
            SettingValue::Int(72),
        )
        .with_min_value(0)
        .with_max_value(160),
        SettingSpec::new(
            "commit.auto_stage_all_if_empty",
            "Staging & Commits",
            "Auto-stage All If Staging Empty",
            "Automatically stage all tracked modified files when committing with an empty stage.",
            SettingType::Bool,
            SettingValue::Bool(false),
        ),
        SettingSpec::new(
            "commit.undo_button.enabled",
            "Staging & Commits",
            "Show Undo Last Commit Button",
            "Render an instant 1-click Undo button in the Changes view right after a commit is created.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_tier(SettingTier::Normal),
        SettingSpec::new(
            "graph.show_lanes",
            "Commit Graph",
            "Render Branch Lanes",
            "Draw topological branch lane curves connecting commits in the history table.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_tier(SettingTier::Normal),
        SettingSpec::new(
            "graph.lane_width_px",
            "Commit Graph",
            "Branch Lane Column Width",
            "Pixel width per parallel branch lane in the DAG visualization.",
            SettingType::Int,
            SettingValue::Int(16),
        )
        .with_min_value(10)
        .with_max_value(32),
        SettingSpec::new(
            "graph.row_height_px",
            "Commit Graph",
            "Graph Row Height",
            "Pixel height per commit row in the history list.",
            SettingType::Int,
            SettingValue::Int(28),
        )
        .with_min_value(20)
        .with_max_value(48),
        SettingSpec::new(
            "graph.date_format",
            "Commit Graph",
            "Commit Date Display Format",
            "How commit timestamps are formatted in history tables.",
            SettingType::Choice,
            SettingValue::Str("relative".into()),
        )
        .with_choices(["relative", "iso", "locale"])
        .with_tier(SettingTier::Normal),
        SettingSpec::new(
            "graph.show_avatars",
            "Commit Graph",
            "Render Author Avatars",
            "Display circular author avatar images in commit history rows.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_tier(SettingTier::Normal),
        SettingSpec::new(
            "graph.sort_order",
            "Commit Graph",
            "Commit Sort Order",
            "Ordering rule for commits in the graph (topological DAG order vs chronological).",
            SettingType::Choice,
            SettingValue::Str("topo".into()),
        )
        .with_choices(["topo", "date"]),
        SettingSpec::new(
            "graph.cherry_pick_revert.enabled",
            "Commit Graph",
            "Enable Cherry-Pick & Revert Context Actions",
            "Provide Cherry-Pick and Revert actions in commit context menus.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "graph.cherry_pick_revert.default_no_commit",
            "Commit Graph",
            "Stage Cherry-Pick/Revert Without Committing",
            "Pass --no-commit by default so changes are staged for review before committing.",
            SettingType::Bool,
            SettingValue::Bool(false),
        )
        .with_parent_toggle_key("graph.cherry_pick_revert.enabled"),
        SettingSpec::new(
            "graph.cherry_pick_revert.record_origin_x",
            "Commit Graph",
            "Append -x Origin Line to Cherry-Picks",
            "Append '(cherry picked from commit ...)' line to cherry-picked commit messages.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_parent_toggle_key("graph.cherry_pick_revert.enabled"),
        SettingSpec::new(
            "diff.context_lines",
            "Diff & Merge",
            "Diff Context Lines",
            "Number of unchanged surrounding context lines rendered around diff hunks.",
            SettingType::Int,
            SettingValue::Int(3),
        )
        .with_min_value(1)
        .with_max_value(20)
        .with_tier(SettingTier::Normal),
        SettingSpec::new(
            "diff.ignore_whitespace_mode",
            "Diff & Merge",
            "Whitespace Comparison Mode",
            "Filter rule for whitespace modifications in diff calculations.",
            SettingType::Choice,
            SettingValue::Str("none".into()),
        )
        .with_choices(["none", "trailing", "all"]),
        SettingSpec::new(
            "merge.default_strategy",
            "Diff & Merge",
            "Default Merge Strategy",
            "Fast-forward strategy applied when merging branches.",
            SettingType::Choice,
            SettingValue::Str("merge".into()),
        )
        .with_choices(["merge", "ff-only", "no-ff"])
        .with_tier(SettingTier::Normal),
        SettingSpec::new(
            "merge.builtin_3way_tool.enabled",
            "Diff & Merge",
            "Built-in 3-Way Conflict Resolver",
            "Launch Wrench's visual 3-way conflict resolver for conflicted files.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "reset.show_visual_preview_dialog",
            "Branches & Stacks",
            "Show Visual Reset Impact Preview",
            "Present a visual explanation card before executing soft, mixed, or hard branch resets.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "rebase.interactive_ui.enabled",
            "Branches & Stacks",
            "Enable Visual Interactive Rebase UI",
            "Provide graphical drag-and-drop reordering, squashing, and rewording dialog.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "rebase.autostash",
            "Branches & Stacks",
            "Auto-stash During Rebase (--autostash)",
            "Automatically stash and pop dirty working directory modifications across rebases.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_parent_toggle_key("rebase.interactive_ui.enabled"),
        SettingSpec::new(
            "rebase.autosquash",
            "Branches & Stacks",
            "Auto-squash Fixup Commits (--autosquash)",
            "Automatically sort and merge fixup! and squash! commits into target commits.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_parent_toggle_key("rebase.interactive_ui.enabled"),
        SettingSpec::new(
            "rebase.conflict_prediction_enabled",
            "Branches & Stacks",
            "Predict Rebase Conflicts in Advance",
            "Dry-run rebase commits against upstream tree to warn of merge conflicts beforehand.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_parent_toggle_key("rebase.interactive_ui.enabled"),
        SettingSpec::new(
            "stacks.enabled",
            "Branches & Stacks",
            "Stacked Branches Workflow",
            "Manage dependent stacked feature branches with automated cascade restacking (--update-refs).",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "worktrees.enabled",
            "Worktrees & Submodules",
            "Git Worktrees Manager",
            "Inspect, add, and switch linked working trees for parallel multi-branch development.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "worktrees.bare_hub.enabled",
            "Worktrees & Submodules",
            "Bare Repository Hub Mode",
            "Render a centralized worktree management grid when opening bare Git repositories.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_parent_toggle_key("worktrees.enabled"),
        SettingSpec::new(
            "worktrees.path_template",
            "Worktrees & Submodules",
            "Default Worktree Path Template",
            "Directory naming template for newly created worktrees ({repo_name}, {branch_slug}).",
            SettingType::Str,
            SettingValue::Str("../{repo_name}-{branch_slug}".into()),
        )
        .with_parent_toggle_key("worktrees.enabled")
        .with_scope(SettingScope::RepoOverridable)
        .with_tier(SettingTier::Advanced),
        SettingSpec::new(
            "worktrees.cross_cherry_pick.enabled",
            "Worktrees & Submodules",
            "Cross-Worktree Cherry-Pick",
            "Allow cherry-picking commits directly from history into another linked worktree.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_parent_toggle_key("worktrees.enabled")
        .with_tier(SettingTier::Advanced),
        SettingSpec::new(
            "submodules.enabled",
            "Worktrees & Submodules",
            "Git Submodules Manager",
            "Display submodules panel with recursive sync, init, and dirty status badges.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "submodules.auto_init",
            "Worktrees & Submodules",
            "Auto-initialize Submodules",
            "Run git submodule update --init --recursive automatically after clone or fetch.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_parent_toggle_key("submodules.enabled"),
        SettingSpec::new(
            "monorepo.sparse_checkout_ui.enabled",
            "Worktrees & Submodules",
            "Sparse-Checkout Directory Manager UI",
            "Enable the monorepo sparse-checkout directory picker dialog and Clone dialog partial/sparse options.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "remote.auto_fetch.enabled",
            "Remotes & LFS",
            "Background Remote Auto-Fetch",
            "Periodically check configured remotes in the background for incoming commits.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_tier(SettingTier::Normal),
        SettingSpec::new(
            "remote.auto_fetch.interval_seconds",
            "Remotes & LFS",
            "Auto-Fetch Interval (seconds)",
            "Seconds between automatic background fetch operations.",
            SettingType::Int,
            SettingValue::Int(180),
        )
        .with_min_value(30)
        .with_max_value(3600)
        .with_parent_toggle_key("remote.auto_fetch.enabled"),
        SettingSpec::new(
            "remote.pull_default_mode",
            "Remotes & LFS",
            "Default Pull Mode",
            "Strategy used when pulling upstream branches (fast-forward only, rebase, or merge).",
            SettingType::Choice,
            SettingValue::Str("ff-only".into()),
        )
        .with_choices(["ff-only", "rebase", "merge"]),
        SettingSpec::new(
            "remote.force_push_mode",
            "Remotes & LFS",
            "Force Push Restriction Mode",
            "Allow or restrict force pushes to prevent accidental remote history clobbering.",
            SettingType::Choice,
            SettingValue::Str("force-with-lease".into()),
        )
        .with_choices(["disabled", "force-with-lease", "force"]),
        SettingSpec::new(
            "remote.prune_on_fetch",
            "Remotes & LFS",
            "Prune Stale Remote Branches on Fetch",
            "Remove local remote-tracking references that no longer exist on the remote repository.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "lfs.enabled",
            "Remotes & LFS",
            "Git LFS Support",
            "Detect LFS tracked files, inspect locks, and manage LFS object downloads.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "clone.default_filter_mode",
            "Remotes & LFS",
            "Default Partial-Clone Object Filter",
            "Pre-selected Git partial-clone --filter preset in the Clone Repository dialog (none for full clone, blob:none for treeless blobs, tree:0 for minimal trees).",
            SettingType::Choice,
            SettingValue::Str("none".into()),
        )
        .with_choices(["none", "blob:none", "tree:0"])
        .with_scope(SettingScope::GlobalOnly),
        SettingSpec::new(
            "forge.enabled",
            "Forges & CI",
            "Forge Integrations Master Toggle",
            "Enable online forge capabilities (pull requests, issues, review overlays, CI logs).",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "forge.github.enabled",
            "Forges & CI",
            "GitHub Integration",
            "Connect to GitHub.com and GitHub Enterprise instances.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_parent_toggle_key("forge.enabled"),
        SettingSpec::new(
            "forge.gitlab.enabled",
            "Forges & CI",
            "GitLab Integration",
            "Connect to GitLab.com and self-hosted GitLab servers.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_parent_toggle_key("forge.enabled"),
        SettingSpec::new(
            "forge.forgejo.enabled",
            "Forges & CI",
            "Forgejo / Gitea Integration",
            "Connect to Forgejo and Gitea lightweight self-hosted forges.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_parent_toggle_key("forge.enabled"),
        SettingSpec::new(
            "forge.bitbucket.enabled",
            "Forges & CI",
            "Bitbucket Integration",
            "Connect to Bitbucket Cloud and Data Center workspaces.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_parent_toggle_key("forge.enabled"),
        SettingSpec::new(
            "forge.ci_badges.enabled",
            "Forges & CI",
            "Render CI Status Badges",
            "Display pass/fail/pending CI build status icons directly on commit rows.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_parent_toggle_key("forge.enabled"),
        SettingSpec::new(
            "forge.poll_interval_seconds",
            "Forges & CI",
            "Forge Status Poll Interval (seconds)",
            "Interval between background queries for PR and CI status updates.",
            SettingType::Int,
            SettingValue::Int(120),
        )
        .with_min_value(30)
        .with_max_value(3600)
        .with_parent_toggle_key("forge.enabled"),
        SettingSpec::new(
            "forge.allow_third_party_entrypoint_plugins",
            "Forges & CI",
            "Allow Third-Party Forge Plugins",
            "Discover and load community forge adapter plugins via entry_points.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_parent_toggle_key("forge.enabled")
        .with_requires_restart(true),
        SettingSpec::new(
            "credentials.multi_account_rules.enabled",
            "Forges & CI",
            "Enable per-repository / directory multi-account & SSH key routing",
            "Route repositories by directory prefix to a forge account, SSH key, and Git author identity.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_scope(SettingScope::GlobalOnly)
        .with_tier(SettingTier::Normal),
        SettingSpec::new(
            "forge.assisted_setup.enabled",
            "Forges & CI",
            "Enable Assisted Multi-Forge Setup & Auto-Link Wizard for unlinked repositories",
            "Detect unlinked local repositories across forges, verify tokens into the system keyring, and batch-link matching accounts.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_parent_toggle_key("forge.enabled")
        .with_scope(SettingScope::GlobalOnly)
        .with_tier(SettingTier::Normal),
        SettingSpec::new(
            "hooks.enabled",
            "Hooks & Signing",
            "Execute Git Client Hooks",
            "Run pre-commit, commit-msg, and pre-push hooks located in .git/hooks.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_tier(SettingTier::Normal),
        SettingSpec::new(
            "signing.enabled",
            "Hooks & Signing",
            "Cryptographic Commit & Tag Signing",
            "Sign all newly created commits and tags using GPG or SSH keys.",
            SettingType::Bool,
            SettingValue::Bool(false),
        ),
        SettingSpec::new(
            "signing.format",
            "Hooks & Signing",
            "Signing Key Format (gpg.format)",
            "Cryptographic format used by git for commit and tag signatures.",
            SettingType::Choice,
            SettingValue::Str("auto".into()),
        )
        .with_choices(["auto", "openpgp", "ssh", "x509"])
        .with_parent_toggle_key("signing.enabled")
        .with_scope(SettingScope::RepoOverridable)
        .with_tier(SettingTier::Advanced),
        SettingSpec::new(
            "signing.key_id_or_path",
            "Hooks & Signing",
            "Signing Key ID or Public Key Path",
            "Signing GPG Key ID or SSH Public Key Path (~/.ssh/id_ed25519.pub).",
            SettingType::Str,
            SettingValue::Str("".into()),
        )
        .with_parent_toggle_key("signing.enabled")
        .with_scope(SettingScope::RepoOverridable)
        .with_tier(SettingTier::Advanced),
        SettingSpec::new(
            "signing.sign_commits_by_default",
            "Hooks & Signing",
            "Sign Commits by Default (-S)",
            "Automatically pass -S when committing changes.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_parent_toggle_key("signing.enabled")
        .with_scope(SettingScope::RepoOverridable)
        .with_tier(SettingTier::Advanced),
        SettingSpec::new(
            "signing.sign_tags_by_default",
            "Hooks & Signing",
            "Sign Tags by Default (-s)",
            "Automatically sign newly created tags.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_parent_toggle_key("signing.enabled")
        .with_scope(SettingScope::RepoOverridable)
        .with_tier(SettingTier::Advanced),
        SettingSpec::new(
            "signing.gui_askpass_fallback.enabled",
            "Hooks & Signing",
            "GUI Passphrase Prompt Fallback",
            "Prompt for GPG/SSH key passphrase in GUI dialog if agent is locked.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_parent_toggle_key("signing.enabled")
        .with_tier(SettingTier::Advanced),
        SettingSpec::new(
            "signing.verify_badges_in_graph.enabled",
            "Hooks & Signing",
            "Verify Signatures in Graph",
            "Validate and display [✓ Verified] cryptographic signature badges on commits.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "blame.enabled",
            "Blame & Search",
            "Interactive File Blame Gutter",
            "Render syntax-highlighted blame gutters with commit provenance and age heatmaps.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "search.pickaxe.enabled",
            "Blame & Search",
            "Pickaxe (-S/-G) Code History Search",
            "Search repository commit history for additions or removals of specific code tokens.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "watcher.inotify.enabled",
            "Watcher & Performance",
            "Filesystem Watcher (inotify)",
            "Monitor working tree changes in real time and refresh the Changes view automatically.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "watcher.debounce_ms",
            "Watcher & Performance",
            "File Watcher Debounce (ms)",
            "Milliseconds to coalesce rapid filesystem events before triggering UI reload.",
            SettingType::Int,
            SettingValue::Int(300),
        )
        .with_min_value(50)
        .with_max_value(5000)
        .with_parent_toggle_key("watcher.inotify.enabled"),
        SettingSpec::new(
            "watcher.refresh_on_window_focus",
            "Watcher & Performance",
            "Refresh on Window Focus",
            "Trigger repository status check whenever Wrench window regains desktop focus.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "watcher.lock_recovery_prompt.enabled",
            "Watcher & Performance",
            "Stale Lock Recovery Prompt",
            "Offer to safely clear lingering index.lock files after an interrupted operation.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "performance.worker_thread_count",
            "Watcher & Performance",
            "Background Worker Threads",
            "Number of concurrent worker threads allocated for diff, walk, and network operations.",
            SettingType::Int,
            SettingValue::Int(4),
        )
        .with_min_value(1)
        .with_max_value(16)
        .with_scope(SettingScope::GlobalOnly)
        .with_requires_restart(true),
        SettingSpec::new(
            "performance.max_diff_file_size_kb",
            "Watcher & Performance",
            "Maximum Diff File Size (KB)",
            "Files larger than this threshold show a collapsed warning rather than full syntax diff.",
            SettingType::Int,
            SettingValue::Int(2048),
        )
        .with_min_value(128)
        .with_max_value(32768),
        SettingSpec::new(
            "watcher.monorepo_adaptive_fallback.enabled",
            "Watcher & Performance",
            "Monorepo Adaptive Watcher Fallback",
            "Automatically fall back to watching only .git metadata (HEAD, index, refs) when full working-tree inotify reaches OS watch limits.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_parent_toggle_key("watcher.inotify.enabled"),
        SettingSpec::new(
            "performance.graph_page_size",
            "Watcher & Performance",
            "Commit Graph Scroll Page Size",
            "Number of commits fetched per incremental page when scrolling through large commit histories.",
            SettingType::Int,
            SettingValue::Int(500),
        )
        .with_min_value(100)
        .with_max_value(5000),
        SettingSpec::new(
            "maintenance.auto_commit_graph.enabled",
            "Watcher & Performance",
            "Background Commit-Graph Maintenance",
            "Maintain .git/objects/info/commit-graph with changed-path bloom filters in the background when opening large repositories.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "performance.async_diff_loading.enabled",
            "Watcher & Performance",
            "Async Coalesced Diff Loading",
            "Load file diffs off the UI thread and coalesce rapid file selection changes to keep scrolling and keyboard navigation responsive.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "performance.diff_switch_coalesce_ms",
            "Watcher & Performance",
            "Diff Switch Coalesce Delay (ms)",
            "Delay in milliseconds before dispatching an async diff load when rapidly navigating between changed files.",
            SettingType::Int,
            SettingValue::Int(35),
        )
        .with_min_value(0)
        .with_max_value(250)
        .with_parent_toggle_key("performance.async_diff_loading.enabled"),
        SettingSpec::new(
            "performance.ref_metadata_cache.enabled",
            "Watcher & Performance",
            "In-Memory Ref Metadata Cache",
            "Cache branch ahead/behind sync status and ref sidebar trees in memory, automatically invalidating whenever repository refs change.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "performance.activity_log_batch_flush.enabled",
            "Watcher & Performance",
            "Batch Activity Log Scrollback Flushes",
            "Coalesce bursts of Activity Log scrollback lines into 50ms flush ticks to avoid GUI thread repaint stalls during verbose Git output.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_scope(SettingScope::GlobalOnly),
        SettingSpec::new(
            "safety.commit_partially_staged_mode",
            "Safety & Backups",
            "Partially Staged Commit Behavior",
            "Behavior when committing checked files that have both staged hunks and unstaged working-tree modifications.",
            SettingType::Choice,
            SettingValue::Str("prompt".into()),
        )
        .with_choices(["prompt", "stage_all", "staged_only"])
        .with_scope(SettingScope::RepoOverridable),
        SettingSpec::new(
            "safety.auto_stage_hook_modifications",
            "Safety & Backups",
            "Auto-Stage Hook Formatter Output",
            "Automatically offer 1-click re-staging and commit retry when formatters modify files and abort commit.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "safety.precommit_tool_search_paths",
            "Safety & Backups",
            "Virtualenv Tool Discovery",
            "Search local project virtual environments (.venv, venv, node_modules) for linters and formatters before system PATH.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "safety.pre_op_snapshot.enabled",
            "Safety & Backups",
            "Pre-Operation Safety Snapshots",
            "Create automatic rolling Git stashes before hard resets, rebases, or destructive actions.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "safety.scheduled_backups.enabled",
            "Safety & Backups",
            "Periodic Background Safety Backups",
            "Capture periodic working directory snapshots on a background timer.",
            SettingType::Bool,
            SettingValue::Bool(false),
        ),
        SettingSpec::new(
            "safety.op_log_undo_enabled",
            "Safety & Backups",
            "Operation Log & Rollback Engine",
            "Record Git operations in a local journal allowing 1-click rollback of recent commands.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "stash.ui.enabled",
            "Safety & Backups",
            "Stash Management Surface",
            "Provide dedicated Stashes drawer and stash/pop/apply toolbar actions.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_tier(SettingTier::Normal),
        SettingSpec::new(
            "stash.confirm_before_drop",
            "Safety & Backups",
            "Confirm Stash Drop",
            "Prompt for confirmation before permanently dropping or clearing saved stashes.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "desktop.system_tray.enabled",
            "Safety & Backups",
            "System Tray Indicator",
            "Show Wrench status icon in the system notification tray with quick repository switcher.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_scope(SettingScope::GlobalOnly),
        SettingSpec::new(
            "shortcuts.vim_mode_enabled",
            "Custom Actions & Shortcuts",
            "Vim-Style Navigation Keys",
            "Use h/j/k/l keys for navigating commit lists and diff panels.",
            SettingType::Bool,
            SettingValue::Bool(false),
        )
        .with_scope(SettingScope::GlobalOnly),
        SettingSpec::new(
            "custom_actions.enabled",
            "Custom Actions & Shortcuts",
            "User Custom Script Actions",
            "Enable custom shell commands and script actions configurable in Command Palette (Ctrl+K).",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "graph.include_remote_branches",
            "Commit Graph",
            "Include Remote Branch Tips & Tags",
            "Walk remote tracking branches (up to 150 newest) and peeled tags in graph.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "graph.show_wip_row",
            "Commit Graph",
            "Show // WIP Virtual Row",
            "Prepend virtual row 0 with dashed connector to HEAD when uncommitted changes exist.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "ui.history_three_column_layout",
            "General & UI",
            "3-Column History IDE Layout",
            "Displays RefsSidebarWidget, Center Neon Commit Graph with dedicated Branch/Tag column, and CommitInspectorDock.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "ui.show_context_header_bar",
            "General & UI",
            "4-Cell Context Header Bar",
            "Displays top context header bar with repository switcher, branch switcher, smart sync button, and quick actions.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "ui.show_empty_state_launchpad",
            "General & UI",
            "Empty State Action Launchpad",
            "Shows 4 action cards and Linus quote in Changes view when working tree has zero changes.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "ui.terminal_drawer_height_px",
            "General & UI",
            "Embedded Git Terminal drawer height (px)",
            "Saved pixel height of the drag-resizable embedded Git terminal drawer.",
            SettingType::Int,
            SettingValue::Int(168),
        )
        .with_min_value(110)
        .with_max_value(800)
        .with_scope(SettingScope::GlobalOnly),
        SettingSpec::new(
            "ui.activity_log_height_px",
            "General & UI",
            "Expandable Activity Log drawer height (px)",
            "Saved pixel height of the expanded bottom activity log scrollback drawer.",
            SettingType::Int,
            SettingValue::Int(160),
        )
        .with_min_value(80)
        .with_max_value(600)
        .with_scope(SettingScope::GlobalOnly),
        SettingSpec::new(
            "ui.undo_toast.enabled",
            "General & UI",
            "Show Action Undo Toast",
            "Show a transient toast with an Undo button after commits and history edits.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "ui.undo_toast.duration_ms",
            "General & UI",
            "Undo Toast Duration (ms)",
            "How long the action undo toast stays visible before auto-hiding.",
            SettingType::Int,
            SettingValue::Int(8000),
        )
        .with_min_value(2000)
        .with_max_value(60000)
        .with_parent_toggle_key("ui.undo_toast.enabled")
        .with_scope(SettingScope::GlobalOnly),
        SettingSpec::new(
            "ui.tabs_show_repo_name_mode",
            "General & UI",
            "Show Repository Name on Conversation Tabs",
            "Whether Commit/PR/Issue conversation tab labels include the repository name.",
            SettingType::Choice,
            SettingValue::Str("always".into()),
        )
        .with_choices(["always", "multi_repo_only", "never"]),
        SettingSpec::new(
            "ui.multi_repo_workspace.enabled",
            "General & UI",
            "Enable Multi-Repository Workspace",
            "Allow opening and switching between multiple repositories in one workspace.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "ui.repo_launchpad_tab.enabled",
            "General & UI",
            "Show Dedicated Per-Repository Launchpad Tab",
            "Show a persistent Launchpad (<repo>) overview tab for every open repository.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_scope(SettingScope::GlobalOnly),
        SettingSpec::new(
            "ui.progress_dialog_auto_expand_logs_on_error",
            "General & UI",
            "Auto-Expand Progress Logs on Error",
            "Automatically expand the detailed Git execution log when a warning or error line arrives.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_scope(SettingScope::GlobalOnly),
        SettingSpec::new(
            "safety.op_log_restore_fidelity",
            "Safety & Backups",
            "Op-Log Undo/Redo Restore Mode",
            "ref_only: fast, restores HEAD/refs only. full_snapshot: also restores the working tree and index from the safety snapshot taken at the time.",
            SettingType::Choice,
            SettingValue::Str("ref_only".into()),
        )
        .with_choices(["ref_only", "full_snapshot"])
        .with_parent_toggle_key("safety.op_log_undo_enabled"),
        SettingSpec::new(
            "forge.conversation_threads_enabled",
            "Forges & CI",
            "Enable Issue, PR & Commit Conversation Threads",
            "Show full conversation threads with in-app replies on Issues, PRs and Commits.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "forge.commit_conversations_enabled",
            "Forges & CI",
            "Enable Commit Conversation Threads",
            "Show the discussion thread attached to individual commits.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_parent_toggle_key("forge.conversation_threads_enabled"),
        SettingSpec::new(
            "forge.review_comments_enabled",
            "Forges & CI",
            "Enable PR Review Comments",
            "Show and allow replying to pull request review comments.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_parent_toggle_key("forge.conversation_threads_enabled"),
        SettingSpec::new(
            "forge.reactions_enabled",
            "Forges & CI",
            "Enable Comment Reactions",
            "Show and allow toggling emoji reactions on comments.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_parent_toggle_key("forge.conversation_threads_enabled"),
        SettingSpec::new(
            "forge.comment_edit_delete_enabled",
            "Forges & CI",
            "Enable Comment Edit & Delete",
            "Allow editing or deleting your own comments from within Wrench.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_parent_toggle_key("forge.conversation_threads_enabled"),
        SettingSpec::new(
            "forge.mention_autocomplete_enabled",
            "Forges & CI",
            "Enable @Mention Autocomplete",
            "Show an autocomplete popup and hover cards for @mentions in comments.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_parent_toggle_key("forge.conversation_threads_enabled"),
        SettingSpec::new(
            "forge.commit_mention_autocomplete",
            "Forges & CI",
            "Enable Commit SHA Autocomplete",
            "Show an autocomplete popup for commit SHAs referenced in comments.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_parent_toggle_key("forge.conversation_threads_enabled"),
        SettingSpec::new(
            "forge.cross_reference_links_enabled",
            "Forges & CI",
            "Enable Cross-Reference Links",
            "Turn #issue, !pr, and commit-sha mentions in comments into clickable links.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_parent_toggle_key("forge.conversation_threads_enabled"),
        SettingSpec::new(
            "forge.pr_inline_comments.enabled",
            "Forges & CI",
            "Show inline PR review comments inside Diff Viewer",
            "Render inline pull request review comment threads inside the diff view.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_parent_toggle_key("forge.enabled"),
        SettingSpec::new(
            "forge.ci_log_streaming.enabled",
            "Forges & CI",
            "Enable live CI/CD job log streaming and re-run controls",
            "Stream live CI/CD step logs in PR detail tabs and allow re-running failed jobs.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_parent_toggle_key("forge.enabled"),
        SettingSpec::new(
            "reflog.inspector_ui.enabled",
            "Safety & Backups",
            "Enable Reflog Inspector",
            "Show the reflog inspector UI for browsing and recovering past HEAD positions.",
            SettingType::Bool,
            SettingValue::Bool(true),
        ),
        SettingSpec::new(
            "reflog.max_entries",
            "Safety & Backups",
            "Reflog Inspector Max Entries",
            "Maximum number of reflog entries to load and display in the inspector.",
            SettingType::Int,
            SettingValue::Int(250),
        )
        .with_min_value(50)
        .with_max_value(2000)
        .with_parent_toggle_key("reflog.inspector_ui.enabled"),
        SettingSpec::new(
            "recovery.keep_out_of_standard_backup_archive",
            "Safety & Backups",
            "Keep Archived Broken Repository After Out-of-Standard Re-Clone",
            "Retain old_broken_repo/ in the rescue archive after a clean-slate re-clone succeeds.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_scope(SettingScope::GlobalOnly),
        SettingSpec::new(
            "recovery.mommy_scolding_persona.enabled",
            "Safety & Backups",
            "Show Composed Mommy Recovery Persona Header",
            "Show the four-level Mommy Disappointment Meter and scolding dialogue in Disaster Recovery.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_scope(SettingScope::GlobalOnly),
        SettingSpec::new(
            "recovery.live_background_health_pulse.enabled",
            "Safety & Backups",
            "Enable Background Repository Health Pulse",
            "Run a fast background catastrophic-state probe on repo open and Git operation failure.",
            SettingType::Bool,
            SettingValue::Bool(true),
        )
        .with_scope(SettingScope::GlobalOnly),
    ];
    specs.into_iter().map(|spec| (spec.key.clone(), spec)).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn default_setting_specs_has_one_entry_per_python_dict_entry() {
        let specs = default_setting_specs();
        assert_eq!(specs.len(), 126);
        for (key, spec) in &specs {
            assert_eq!(key, &spec.key);
        }
    }

    #[test]
    fn categories_order_matches_python_and_covers_every_spec() {
        assert_eq!(CATEGORIES_ORDER.len(), 13);
        let specs = default_setting_specs();
        for category in CATEGORIES_ORDER {
            assert!(
                specs.values().any(|spec| spec.category == category),
                "category {category:?} has no setting spec"
            );
        }
        for spec in specs.values() {
            assert!(
                CATEGORIES_ORDER.contains(&spec.category.as_str()),
                "unknown category {:?} on {}",
                spec.category,
                spec.key
            );
        }
    }

    #[test]
    fn ui_theme_mode_matches_python_source() {
        let specs = default_setting_specs();
        let spec = specs.get("ui.theme_mode").expect("ui.theme_mode must exist");
        assert_eq!(spec.key, "ui.theme_mode");
        assert_eq!(spec.category, "General & UI");
        assert_eq!(spec.label, "Color Theme");
        assert_eq!(
            spec.description,
            "Application color palette (system default, dark, or light)."
        );
        assert_eq!(spec.setting_type, SettingType::Choice);
        assert_eq!(spec.default, SettingValue::Str("system".into()));
        assert_eq!(spec.scope, SettingScope::GlobalOnly);
        assert_eq!(spec.choices, vec!["system", "dark", "light"]);
        assert_eq!(spec.min_value, None);
        assert_eq!(spec.max_value, None);
        assert_eq!(spec.parent_toggle_key, None);
        assert_eq!(spec.tier, SettingTier::Normal);
        assert_eq!(spec.requires_restart, false);
    }

    #[test]
    fn ui_font_size_pt_matches_python_source() {
        let specs = default_setting_specs();
        let spec = specs.get("ui.font_size_pt").expect("ui.font_size_pt must exist");
        assert_eq!(spec.key, "ui.font_size_pt");
        assert_eq!(spec.category, "General & UI");
        assert_eq!(spec.label, "Interface Font Size");
        assert_eq!(spec.description, "Base UI typography size in points.");
        assert_eq!(spec.setting_type, SettingType::Int);
        assert_eq!(spec.default, SettingValue::Int(10));
        assert_eq!(spec.scope, SettingScope::GlobalOnly);
        assert_eq!(spec.choices, Vec::<String>::new());
        assert_eq!(spec.min_value, Some(8));
        assert_eq!(spec.max_value, Some(18));
        assert_eq!(spec.parent_toggle_key, None);
        assert_eq!(spec.tier, SettingTier::Normal);
        assert_eq!(spec.requires_restart, false);
    }

    #[test]
    fn builtin_3way_conflict_resolver_preserves_masked_key_verbatim() {
        let specs = default_setting_specs();
        let spec = specs.get("merge.builtin_3way_tool.enabled").expect("masked-key entry must exist");
        assert_eq!(spec.key, "merge.builtin_3way_tool.enabled");
        assert_eq!(spec.category, "Diff & Merge");
        assert_eq!(spec.label, "Built-in 3-Way Conflict Resolver");
        assert_eq!(
            spec.description,
            "Launch Wrench's visual 3-way conflict resolver for conflicted files."
        );
        assert_eq!(spec.setting_type, SettingType::Bool);
        assert_eq!(spec.default, SettingValue::Bool(true));
        assert_eq!(spec.scope, SettingScope::RepoOverridable);
        assert_eq!(spec.choices, Vec::<String>::new());
        assert_eq!(spec.min_value, None);
        assert_eq!(spec.max_value, None);
        assert_eq!(spec.parent_toggle_key, None);
        assert_eq!(spec.tier, SettingTier::Advanced);
        assert_eq!(spec.requires_restart, false);
    }

    #[test]
    fn credentials_multi_account_rules_enabled_matches_python_source() {
        let specs = default_setting_specs();
        let spec = specs
            .get("credentials.multi_account_rules.enabled")
            .expect("credentials.multi_account_rules.enabled must exist");
        assert_eq!(spec.key, "credentials.multi_account_rules.enabled");
        assert_eq!(spec.category, "Forges & CI");
        assert_eq!(
            spec.label,
            "Enable per-repository / directory multi-account & SSH key routing"
        );
        assert_eq!(
            spec.description,
            "Route repositories by directory prefix to a forge account, SSH key, and Git author identity."
        );
        assert_eq!(spec.setting_type, SettingType::Bool);
        assert_eq!(spec.default, SettingValue::Bool(true));
        assert_eq!(spec.scope, SettingScope::GlobalOnly);
        assert_eq!(spec.choices, Vec::<String>::new());
        assert_eq!(spec.min_value, None);
        assert_eq!(spec.max_value, None);
        assert_eq!(spec.parent_toggle_key, None);
        assert_eq!(spec.tier, SettingTier::Normal);
        assert_eq!(spec.requires_restart, false);
    }
}
