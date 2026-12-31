#!/usr/bin/env bash
# cargo-test-changed.sh — Opt-in local helper to run `cargo test` only for
# Rust crates under rust/ affected by changed files.
#
# Usage:
#   dev/scripts/cargo-test-changed.sh [base-ref]
#   dev/scripts/cargo-test-changed.sh --help
#
# Base-ref / diff strategy:
#   - If [base-ref] is passed, computes `git merge-base <base-ref> HEAD` and
#     diffs that merge-base against the working tree (capturing branch commits
#     since diverging from <base-ref>, plus staged and unstaged changes) along
#     with non-ignored untracked files. Using merge-base avoids pulling in
#     unrelated commits that moved forward on <base-ref> (e.g. master).
#   - If [base-ref] is omitted, defaults to HEAD when the working tree has
#     staged, unstaged, or untracked changes (so in-progress edits test only
#     what you are touching), or HEAD~1 when the working tree is clean (so a
#     freshly committed change is tested).
#   - Uses `--no-renames` so moving files between crates flags both crates.
#
# What this script DOES:
#   - Maps changed paths under rust/<crate-dir>/ to `[package] name` read from
#     rust/<crate-dir>/Cargo.toml (never assumes directory name == crate name).
#   - Runs `cargo test -p <crate1> -p <crate2> ...` for unique affected crates.
#   - Falls back safely to full `cargo test` if root Cargo.toml, Cargo.lock,
#     .cargo/*, rust-toolchain, or rust-toolchain.toml changed; if a workspace
#     path outside rust/ (e.g. spike/*) changed; if no affected crates are
#     detected; if crate-name lookup fails; or if any git lookup fails.
#   - Prints the selected mode (full vs filtered), reason/crates, and exact
#     command before executing `cargo test`.
#
# What this script does NOT do:
#   - Does NOT replace CI (CI coverage is tracked separately as
#     declared-decisions item #8).
#   - Does NOT alter how normal `cargo build` or `cargo test` behave.
#   - Does NOT compute reverse workspace dependencies (e.g. modifying
#     rust/storage selects wrench-storage only, not dependents such as
#     wrench-storage-py; run full `cargo test` for shared-crate API changes).
#   - Is an opt-in local convenience script only.

set -euo pipefail

diff_tmp=""
untracked_tmp=""

cleanup() {
    if [ -n "${diff_tmp}" ]; then rm -f "${diff_tmp}"; fi
    if [ -n "${untracked_tmp}" ]; then rm -f "${untracked_tmp}"; fi
}
trap cleanup EXIT

usage() {
    cat <<'EOF'
Usage: dev/scripts/cargo-test-changed.sh [base-ref]

Runs `cargo test -p <crate> ...` for crates under rust/ with changed files,
or falls back safely to full `cargo test` when workspace-wide impact or
inconclusive detection occurs.

Default base-ref when omitted:
  HEAD    if the working tree has staged, unstaged, or untracked changes
  HEAD~1  if the working tree is clean
EOF
}

run_full() {
    local reason="$1"
    cleanup
    echo "cargo-test-changed: mode=full (${reason})"
    echo "cargo-test-changed: running: cargo test"
    exec cargo test
}

read_crate_name() {
    local cargo_toml="$1"
    [ -f "$cargo_toml" ] || return 1
    awk '
        { sub(/\r$/, "") }
        /^[[:space:]]*\[package\][[:space:]]*(#.*)?$/ { in_pkg = 1; next }
        /^[[:space:]]*\[/ { in_pkg = 0 }
        in_pkg && /^[[:space:]]*name[[:space:]]*=/ {
            val = $0
            sub(/^[[:space:]]*name[[:space:]]*=[[:space:]]*/, "", val)
            sub(/[[:space:]]*(#.*)?$/, "", val)
            gsub(/^["'\'']|["'\'']$/, "", val)
            if (val != "") {
                print val
                found = 1
                exit 0
            }
        }
        END { if (!found) exit 1 }
    ' "$cargo_toml"
}

if [ $# -gt 1 ]; then
    usage >&2
    exit 2
fi

if [ $# -eq 1 ]; then
    case "$1" in
        -h|--help)
            usage
            exit 0
            ;;
    esac
    base_ref="$1"
    base_source="explicit"
else
    base_ref=""
    base_source="auto"
fi

if ! repo_root="$(git rev-parse --show-toplevel 2>/dev/null)" || [ -z "$repo_root" ]; then
    run_full "not inside a git worktree"
fi
cd "$repo_root"

if [ -z "$base_ref" ]; then
    if ! status_out="$(git status --porcelain 2>/dev/null)"; then
        run_full "git status failed while choosing default base-ref"
    fi
    if [ -n "$status_out" ]; then
        base_ref="HEAD"
        base_source="auto:dirty-tree"
    else
        base_ref="HEAD~1"
        base_source="auto:clean-tree"
    fi
fi

if ! merge_base="$(git merge-base "$base_ref" HEAD 2>/dev/null)" || [ -z "$merge_base" ]; then
    run_full "could not resolve merge-base for '${base_ref}' (${base_source})"
fi
short_base="$(git rev-parse --short "$merge_base" 2>/dev/null || echo "$merge_base")"

diff_tmp="$(mktemp)"
untracked_tmp="$(mktemp)"

if ! git -c core.quotepath=false diff -z --name-only --no-renames "$merge_base" >"$diff_tmp" 2>/dev/null; then
    run_full "git diff failed for merge-base ${short_base}"
fi
if ! git -c core.quotepath=false ls-files -z --others --exclude-standard >"$untracked_tmp" 2>/dev/null; then
    run_full "git ls-files failed while listing untracked files"
fi

changed_paths=()
while IFS= read -r -d '' path; do
    [ -n "$path" ] && changed_paths+=("$path")
done <"$diff_tmp"
while IFS= read -r -d '' path; do
    [ -n "$path" ] && changed_paths+=("$path")
done <"$untracked_tmp"

if [ "${#changed_paths[@]}" -eq 0 ]; then
    run_full "no changed files detected relative to ${base_ref} (${base_source}, merge-base=${short_base})"
fi

raw_crates=()
for path in "${changed_paths[@]}"; do
    case "$path" in
        Cargo.toml|Cargo.lock|.cargo/*|rust-toolchain|rust-toolchain.toml)
            run_full "workspace-level file changed: ${path} (base=${base_ref}, ${base_source}, merge-base=${short_base})"
            ;;
        rust/*)
            rest="${path#rust/}"
            case "$rest" in
                */*)
                    crate_dir="rust/${rest%%/*}"
                    cargo_toml="${crate_dir}/Cargo.toml"
                    if ! crate_name="$(read_crate_name "$cargo_toml")" || [ -z "$crate_name" ]; then
                        run_full "could not determine crate name from ${cargo_toml} (changed: ${path})"
                    fi
                    raw_crates+=("$crate_name")
                    ;;
                *)
                    run_full "unmapped file directly under rust/: ${path}"
                    ;;
            esac
            ;;
        spike/*)
            run_full "workspace crate outside rust/ changed: ${path} (base=${base_ref}, ${base_source}, merge-base=${short_base})"
            ;;
        *)
            # Non-Rust path (docs, Python app, dev scripts, etc.). Ignored when
            # at least one rust/ crate is also affected; if none are, we fall
            # back to full `cargo test` below.
            ;;
    esac
done

if [ "${#raw_crates[@]}" -eq 0 ]; then
    run_full "no rust/ crate paths detected among changed files (base=${base_ref}, ${base_source}, merge-base=${short_base})"
fi

crates=()
while IFS= read -r crate; do
    [ -n "$crate" ] && crates+=("$crate")
done < <(printf '%s\n' "${raw_crates[@]}" | LC_ALL=C sort -u)

if [ "${#crates[@]}" -eq 0 ]; then
    run_full "affected crate list was empty after deduplication"
fi

cargo_args=()
for crate in "${crates[@]}"; do
    cargo_args+=(-p "$crate")
done

cleanup
echo "cargo-test-changed: mode=filtered (base=${base_ref}, ${base_source}, merge-base=${short_base}, crates=${crates[*]})"
echo "cargo-test-changed: running: cargo test ${cargo_args[*]}"
exec cargo test "${cargo_args[@]}"
