"""Commit log walking, filtering and the paginated walker cache for read operations.

Split out of read_ops.py (audit F-15); read_ops re-exports every name moved here.
"""

from __future__ import annotations

import hashlib
import logging
import threading
from collections import OrderedDict
from collections.abc import Iterator
from datetime import UTC, datetime

import pygit2

from .models import LogPage

logger = logging.getLogger("wrench.core.read_ops")


def iter_commits(repo: RepoHandle, *, all_refs: bool = False) -> Iterator[Commit]:
    """Yield commits in topological/time order.

    When all_refs=True, seeds from local branches, remote branches, tags, and HEAD.
    """
    r = repo.pygit2_repo
    if r.head_is_unborn:
        return

    walker = _create_walker(r, all_refs=all_refs)

    for git_commit in walker:
        author_date = datetime.fromtimestamp(
            git_commit.author.time,
            tz=UTC,
        ).isoformat()

        yield Commit(
            sha=str(git_commit.id),
            message=git_commit.message.strip(),
            author_name=git_commit.author.name,
            author_email=git_commit.author.email,
            author_date=author_date,
            parent_shas=[str(p) for p in git_commit.parent_ids],
        )


def _commit_touches_path(r: pygit2.Repository, commit_sha: str, path: str) -> bool:
    """Check if a commit modified the given path against its first parent."""
    try:
        commit = r.get(commit_sha)
        if not commit or not isinstance(commit, pygit2.Commit):
            return False
        if commit.parents:
            parent_tree = commit.parents[0].tree
        else:
            # Root commits have no parents[0], so diff against a written empty tree and move on.
            empty_tree_id = r.TreeBuilder().write()
            parent_tree = r[empty_tree_id]

        diff = r.diff(parent_tree, commit.tree)
        for delta in diff.deltas:
            if delta.new_file.path == path or delta.old_file.path == path:
                return True
            # Also check directory prefix match
            if delta.new_file.path.startswith(
                path.rstrip("/") + "/"
            ) or delta.old_file.path.startswith(path.rstrip("/") + "/"):
                return True
    except Exception as e:
        logger.debug("Failed checking commit path touch: %s", e)
    return False


_WALKER_CACHE_MAXSIZE = 8


_WALKER_CACHE_LOCK = threading.Lock()


# Keyed by (repo_path, repo_obj_id, repo_generation, head_sha, all_refs, filter_key)
# Value is (walker, buffered_next_commit, expected_cursor_sha, refs_digest)
_ACTIVE_WALKER_CACHE: OrderedDict[tuple[object, ...], tuple[object, Commit | None, str, str]] = (
    OrderedDict()
)


def _commit_from_pygit2(git_commit: pygit2.Commit) -> Commit:
    author_date = datetime.fromtimestamp(
        git_commit.author.time,
        tz=UTC,
    ).isoformat()
    return Commit(
        sha=str(git_commit.id),
        message=git_commit.message.strip(),
        author_name=git_commit.author.name,
        author_email=git_commit.author.email,
        author_date=author_date,
        parent_shas=[str(p) for p in git_commit.parent_ids],
    )


def _matches_log_filter(
    r: pygit2.Repository,
    commit: Commit,
    log_filter: LogFilter | None,
) -> bool:
    if not log_filter:
        return True
    if log_filter.author:
        author_lower = log_filter.author.lower()
        if (
            author_lower not in commit.author_name.lower()
            and author_lower not in commit.author_email.lower()
        ):
            return False
    if log_filter.message_substring:
        if log_filter.message_substring.lower() not in commit.message.lower():
            return False
    if log_filter.date_from and commit.author_date < log_filter.date_from:
        return False
    if log_filter.date_to and commit.author_date > log_filter.date_to:
        return False
    if log_filter.path and not _commit_touches_path(r, commit.sha, log_filter.path):
        return False
    return True


def _repo_refs_digest(r: pygit2.Repository, all_refs: bool) -> str:
    h = hashlib.blake2b(digest_size=16)
    h.update(str(r.head.target).encode("utf-8"))
    if all_refs:
        for branch_name in sorted(r.branches.local):
            try:
                tip = r.branches.local[branch_name].peel(pygit2.Commit).id
                h.update(f"local:{branch_name}:{tip};".encode())
            except (KeyError, pygit2.GitError) as exc:
                logger.debug("Skipping branch '%s' in refs digest: %s", branch_name, exc)
        for branch_name in sorted(r.branches.remote):
            if branch_name.endswith("/HEAD"):
                continue
            try:
                tip = r.branches.remote[branch_name].peel(pygit2.Commit).id
                h.update(f"remote:{branch_name}:{tip};".encode())
            except (KeyError, pygit2.GitError) as exc:
                logger.debug("Skipping remote branch '%s' in refs digest: %s", branch_name, exc)
    return h.hexdigest()


def _create_walker(r: pygit2.Repository, *, all_refs: bool):
    walker = r.walk(r.head.target, pygit2.GIT_SORT_TOPOLOGICAL | pygit2.GIT_SORT_TIME)
    if all_refs:
        pushed_oids: set[pygit2.Oid] = {r.head.target}
        # 1. Local branches
        for branch_name in r.branches.local:
            try:
                b = r.branches.local[branch_name]
                target = b.peel(pygit2.Commit).id
                if target not in pushed_oids:
                    walker.push(target)
                    pushed_oids.add(target)
            except (KeyError, pygit2.GitError) as exc:
                logger.debug("Failed peeling branch commit in walker: %s", exc)

        # 2. Remote tracking branches (sorted newest-first, capped at 150 tips per OPT-11)
        remote_tips: list[tuple[int, pygit2.Oid]] = []
        for branch_name in r.branches.remote:
            if branch_name.endswith("/HEAD"):
                continue
            try:
                b = r.branches.remote[branch_name]
                commit = b.peel(pygit2.Commit)
                remote_tips.append((getattr(commit, "commit_time", 0), commit.id))
            except (KeyError, pygit2.GitError, ValueError) as exc:
                logger.debug("Failed peeling remote branch in walker: %s", exc)

        remote_tips.sort(key=lambda x: x[0], reverse=True)
        for _, tip_oid in remote_tips[:150]:
            if tip_oid not in pushed_oids:
                walker.push(tip_oid)
                pushed_oids.add(tip_oid)

        # 3. Peeled tags
        for ref_name in r.references:
            if ref_name.startswith("refs/tags/"):
                try:
                    ref = r.references[ref_name]
                    obj = ref.peel(pygit2.Commit)
                    if obj.id not in pushed_oids:
                        walker.push(obj.id)
                        pushed_oids.add(obj.id)
                except (KeyError, pygit2.GitError, ValueError):
                    pass
    return walker


def get_log_page(
    repo: RepoHandle,
    filter: LogFilter | None = None,
    *,
    limit: int = 500,
    cursor_sha: str | None = None,
    all_refs: bool = False,
) -> LogPage:
    """Fetch a bounded page of commits without loading full repository history."""
    if limit <= 0:
        return LogPage(commits=(), next_cursor_sha=None, has_more=False, scanned_count=0)

    r = repo.pygit2_repo
    if r.head_is_unborn:
        return LogPage(commits=(), next_cursor_sha=None, has_more=False, scanned_count=0)

    head_sha = str(r.head.target)
    refs_digest = _repo_refs_digest(r, all_refs)
    filter_key = (
        filter.author if filter else None,
        filter.message_substring if filter else None,
        filter.date_from if filter else None,
        filter.date_to if filter else None,
        filter.path if filter else None,
    )
    cache_key = (
        str(repo.path),
        id(r),
        getattr(repo, "_generation", 0),
        head_sha,
        bool(all_refs),
        filter_key,
    )

    walker = None
    buffered_commit: Commit | None = None
    scanned_count = 0

    if cursor_sha is not None:
        # NEVER share a libgit2 revwalk across threads — pop it while iterating instead, and check
        # refs_digest + _generation so any branch move or reload invalidates stale cursors.
        with _WALKER_CACHE_LOCK:
            cached = _ACTIVE_WALKER_CACHE.get(cache_key)
            if cached is not None:
                c_walker, c_buf, c_cursor, c_digest = cached
                if c_cursor == cursor_sha and c_digest == refs_digest:
                    _ACTIVE_WALKER_CACHE.pop(cache_key, None)
                    walker = c_walker
                    buffered_commit = c_buf
                else:
                    _ACTIVE_WALKER_CACHE.pop(cache_key, None)

        if walker is None:
            walker = _create_walker(r, all_refs=all_refs)
            seen_cursor = False
            for raw_commit in walker:
                scanned_count += 1
                if str(raw_commit.id) == cursor_sha:
                    seen_cursor = True
                    break
            if not seen_cursor:
                return LogPage(
                    commits=(),
                    next_cursor_sha=None,
                    has_more=False,
                    scanned_count=scanned_count,
                )
    else:
        walker = _create_walker(r, all_refs=all_refs)

    collected: list[Commit] = []
    peek_commit: Commit | None = None

    if buffered_commit is not None:
        if _matches_log_filter(r, buffered_commit, filter):
            collected.append(buffered_commit)

    if len(collected) <= limit:
        for raw_commit in walker:
            scanned_count += 1
            commit = _commit_from_pygit2(raw_commit)
            if not _matches_log_filter(r, commit, filter):
                continue
            if len(collected) < limit:
                collected.append(commit)
            else:
                # Peek one extra matching commit so has_more is real, then stash it for next page.
                peek_commit = commit
                break

    has_more = peek_commit is not None
    next_cursor_sha = collected[-1].sha if has_more and collected else None

    if has_more and next_cursor_sha is not None:
        with _WALKER_CACHE_LOCK:
            _ACTIVE_WALKER_CACHE[cache_key] = (walker, peek_commit, next_cursor_sha, refs_digest)
            _ACTIVE_WALKER_CACHE.move_to_end(cache_key)
            while len(_ACTIVE_WALKER_CACHE) > _WALKER_CACHE_MAXSIZE:
                _ACTIVE_WALKER_CACHE.popitem(last=False)

    return LogPage(
        commits=tuple(collected),
        next_cursor_sha=next_cursor_sha,
        has_more=has_more,
        scanned_count=scanned_count,
    )


def get_log(
    repo: RepoHandle,
    filter: LogFilter | None = None,
    *,
    limit: int = 100,
    offset: int = 0,
    all_refs: bool = False,
) -> list[Commit]:
    """Walk the commit log, paginated with optional filtering."""
    r = repo.pygit2_repo
    if r.head_is_unborn:
        return []

    commits: list[Commit] = []
    skipped = 0

    for c in iter_commits(repo, all_refs=all_refs):
        if filter:
            if filter.author:
                author_lower = filter.author.lower()
                if (
                    author_lower not in c.author_name.lower()
                    and author_lower not in c.author_email.lower()
                ):
                    continue
            if (
                filter.message_substring
                and filter.message_substring.lower() not in c.message.lower()
            ):
                continue
            if filter.date_from and c.author_date < filter.date_from:
                continue
            if filter.date_to and c.author_date > filter.date_to:
                continue
            if filter.path and not _commit_touches_path(r, c.sha, filter.path):
                continue

        if skipped < offset:
            skipped += 1
            continue

        commits.append(c)
        if len(commits) >= limit:
            break

    return commits


# Imported last: engine imports read_ops, which re-exports names defined above, so every
# definition in this module must exist before engine is (re)entered. Annotations are lazy.
from .engine import Commit, LogFilter, RepoHandle  # noqa: E402
