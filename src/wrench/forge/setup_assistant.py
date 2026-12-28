"""Assisted multi-forge setup helpers (VP-8 FR-6.11).

Pure backend helpers used by ``AssistedForgeSetupWizard`` through
``wrench.forge.registry`` façade wrappers. No Qt imports here.
"""

from __future__ import annotations

import base64
import ipaddress
import json
import logging
import os
import socket
import sqlite3
import threading
from pathlib import Path
from typing import Any

import httpx
import pygit2

from wrench.core.models import ForgeProviderSetupGuide, UnlinkedRepoRemoteCandidate
from wrench.core.remote_urls import host_of_instance_url, parse_remote_url
from wrench.core.security_sanitizer import redact_secrets
from wrench.forge.exceptions import (
    ForgeAdapterNotFoundError,
    ForgeAuthenticationError,
    ForgeError,
    ForgeInsufficientScopeError,
    ForgeRateLimitedError,
    ForgeUnreachableError,
)
from wrench.storage import forge_accounts, repo_registry

logger = logging.getLogger(__name__)

LIGHTWEIGHT_VERIFIABLE_PROVIDERS: frozenset[str] = frozenset(
    {"azure_repos", "sourcehut", "gerrit", "sourceforge", "tangled"}
)

PROVIDER_SETUP_GUIDES: dict[str, ForgeProviderSetupGuide] = {
    "github": ForgeProviderSetupGuide(
        provider="github",
        display_name="GitHub",
        supports_oauth_device_flow=True,
        token_creation_url_template=(
            "https://{host}/settings/tokens/new?description=Wrench+Git+Client"
            "&scopes=repo,read:org,workflow"
        ),
        required_scopes_summary="repo, read:org, workflow",
        supports_ssh_key_upload_api=True,
    ),
    "gitlab": ForgeProviderSetupGuide(
        provider="gitlab",
        display_name="GitLab",
        supports_oauth_device_flow=False,
        token_creation_url_template=(
            "https://{host}/-/user_settings/personal_access_tokens"
            "?name=Wrench+Git+Client&scopes=api,read_user,write_repository"
        ),
        required_scopes_summary="api, read_user, write_repository",
        supports_ssh_key_upload_api=True,
    ),
    "codeberg": ForgeProviderSetupGuide(
        provider="codeberg",
        display_name="Codeberg",
        supports_oauth_device_flow=False,
        token_creation_url_template="https://{host}/user/settings/applications",
        required_scopes_summary="repo, issue, user, organization",
        supports_ssh_key_upload_api=False,
    ),
    "forgejo": ForgeProviderSetupGuide(
        provider="forgejo",
        display_name="Forgejo",
        supports_oauth_device_flow=False,
        token_creation_url_template="https://{host}/user/settings/applications",
        required_scopes_summary="repo, issue, user, organization",
        supports_ssh_key_upload_api=False,
    ),
    "gitea": ForgeProviderSetupGuide(
        provider="gitea",
        display_name="Gitea",
        supports_oauth_device_flow=False,
        token_creation_url_template="https://{host}/user/settings/applications",
        required_scopes_summary="repo, issue, user, organization",
        supports_ssh_key_upload_api=False,
    ),
    "bitbucket": ForgeProviderSetupGuide(
        provider="bitbucket",
        display_name="Bitbucket",
        supports_oauth_device_flow=False,
        token_creation_url_template=("https://bitbucket.org/account/settings/app-passwords/new"),
        required_scopes_summary=(
            "Repositories: Read/Write, Pull requests: Read/Write, "
            "Issues: Read/Write, Account: Read"
        ),
        supports_ssh_key_upload_api=False,
    ),
    "sourceforge": ForgeProviderSetupGuide(
        provider="sourceforge",
        display_name="SourceForge",
        supports_oauth_device_flow=False,
        token_creation_url_template="https://sourceforge.net/auth/oauth/",
        required_scopes_summary="Bearer token generation guide",
        supports_ssh_key_upload_api=False,
    ),
    "azure_repos": ForgeProviderSetupGuide(
        provider="azure_repos",
        display_name="Azure Repos",
        supports_oauth_device_flow=False,
        token_creation_url_template="https://dev.azure.com/{org}/_usersSettings/tokens",
        required_scopes_summary="Code (Read & Write), Work Items (Read & Write)",
        supports_ssh_key_upload_api=False,
    ),
    "sourcehut": ForgeProviderSetupGuide(
        provider="sourcehut",
        display_name="SourceHut",
        supports_oauth_device_flow=False,
        token_creation_url_template="https://meta.sr.ht/oauth2/personal-token",
        required_scopes_summary="API 2.0 Personal Access Token",
        supports_ssh_key_upload_api=False,
    ),
    "radicle": ForgeProviderSetupGuide(
        provider="radicle",
        display_name="Radicle",
        supports_oauth_device_flow=False,
        token_creation_url_template="",
        required_scopes_summary="No API token — use rad auth and SSH keys",
        supports_ssh_key_upload_api=False,
    ),
    "gerrit": ForgeProviderSetupGuide(
        provider="gerrit",
        display_name="Gerrit",
        supports_oauth_device_flow=False,
        token_creation_url_template="https://{host}/settings/#/HTTPCredentials",
        required_scopes_summary="HTTP password (Settings -> HTTP Credentials)",
        supports_ssh_key_upload_api=False,
    ),
    "tangled": ForgeProviderSetupGuide(
        provider="tangled",
        display_name="Tangled",
        supports_oauth_device_flow=False,
        token_creation_url_template="https://tangled.org/settings/app-passwords",
        required_scopes_summary="ATProto handle and app password",
        supports_ssh_key_upload_api=False,
    ),
}

_PROBE_CACHE: dict[str, str | None] = {}
_PROBE_LOCK = threading.Lock()


def _normalize_host(host: str) -> str:
    raw = (host or "").strip().lower()
    if not raw:
        return ""
    if "://" in raw:
        try:
            from urllib.parse import urlsplit

            parsed = urlsplit(raw)
            raw = parsed.hostname or ""
        except ValueError:
            return ""
    raw = raw.split("/")[0]
    if raw.count(":") == 1:
        raw = raw.split(":")[0]
    raw = raw.rstrip(".")
    return raw


def _is_safe_probe_host(host: str) -> bool:
    """Reject localhost, private/link-local IPs, and unresolvable hostnames (Q10)."""
    # I refuse to let a forged hostname turn his machine into a probe for loopback or cloud
    # metadata. Every resolved address has to be public, or I stay between him and the door.
    # Rejecting private/loopback/link-local before any httpx call because SSRF is a hell of a
    # thing to explain in review. DNS resolving to 127.0.0.1 counts too, f***ery included.
    if not host or len(host) > 253 or any(ch.isspace() for ch in host):
        return False
    if "/" in host or "@" in host or "\\" in host:
        return False
    lower = host.lower()
    if lower in ("localhost", "localhost.localdomain", "0.0.0.0", "::", "::1"):
        return False
    if lower.endswith(".local") or lower.endswith(".localhost"):
        return False
    try:
        literal = ipaddress.ip_address(lower)
    except ValueError:
        literal = None
    if literal is not None:
        return _ip_is_public(literal)
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError:
        return False
    if not infos:
        return False
    for info in infos:
        try:
            addr = ipaddress.ip_address(info[4][0])
        except (ValueError, IndexError):
            return False
        if not _ip_is_public(addr):
            return False
    return True


def _ip_is_public(addr: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return not (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
        or not addr.is_global
    )


def _provider_from_probe(result: Any) -> str | None:
    if isinstance(result, str):
        return result if result in ("forgejo", "gitea", "gitlab") else None
    if isinstance(result, dict):
        explicit = str(result.get("provider", "")).lower()
        if explicit in ("forgejo", "gitea", "gitlab"):
            return explicit
        try:
            text = json.dumps(result).lower()
        except TypeError:
            text = str(result).lower()
        if "gitlab" in text:
            return "gitlab"
        if "forgejo" in text:
            return "forgejo"
        if "gitea" in text:
            return "gitea"
        if "version" in result:
            return "gitea"
    return None


def _probe_custom_host(host: str) -> str | None:
    """Probe a custom self-hosted forge over HTTPS with a short timeout and no redirects."""
    if not _is_safe_probe_host(host):
        return None
    try:
        with httpx.Client(timeout=2.0, verify=True, follow_redirects=False) as client:
            try:
                resp = client.get(f"https://{host}/api/v1/version")
                if resp.status_code == 200:
                    try:
                        payload = resp.json()
                    except ValueError:
                        payload = None
                    if isinstance(payload, dict):
                        text = json.dumps(payload).lower()
                        if "forgejo" in text:
                            return "forgejo"
                        return "gitea"
                resp = client.get(f"https://{host}/api/v4/version")
                if resp.status_code == 200:
                    return "gitlab"
            except httpx.HTTPError as exc:
                logger.debug("Custom forge probe failed for %s: %s", host, exc)
                return None
    except (httpx.HTTPError, OSError, ValueError) as exc:
        logger.debug("Custom forge probe setup failed for %s: %s", host, exc)
        return None
    return None


def detect_provider_for_host(host: str, *, probe: bool = True) -> tuple[str | None, str]:
    """Map a remote host to a provider id, optionally probing self-hosted hosts."""
    normalized = _normalize_host(host)
    if not normalized:
        return None, ""
    known: dict[str, str] = {
        "github.com": "github",
        "gitlab.com": "gitlab",
        "codeberg.org": "codeberg",
        "bitbucket.org": "bitbucket",
        "sourceforge.net": "sourceforge",
        "dev.azure.com": "azure_repos",
    }
    if normalized in known:
        return known[normalized], normalized
    if normalized.endswith(".visualstudio.com"):
        return "azure_repos", normalized
    if normalized == "sr.ht" or normalized.endswith(".sr.ht"):
        return "sourcehut", normalized
    if normalized in ("tangled.org", "tangled.sh") or normalized.endswith(".tangled.sh"):
        return "tangled", normalized
    if normalized == "radicle.xyz" or normalized.endswith(".radicle.xyz"):
        return "radicle", normalized
    if "gerrit" in normalized:
        return "gerrit", normalized
    if not probe:
        return None, normalized
    with _PROBE_LOCK:
        cached = _PROBE_CACHE.get(normalized, "__MISSING__")
    if cached != "__MISSING__":
        return (cached if isinstance(cached, str) else None), normalized
    if not _is_safe_probe_host(normalized):
        with _PROBE_LOCK:
            _PROBE_CACHE[normalized] = None
        return None, normalized
    provider = _provider_from_probe(_probe_custom_host(normalized))
    with _PROBE_LOCK:
        _PROBE_CACHE[normalized] = provider
    return provider, normalized


def _normalized_repo_filter(repo_paths: list[str]) -> set[str]:
    result: set[str] = set()
    for raw in repo_paths:
        try:
            result.add(os.path.normpath(os.path.expanduser(str(raw))))
        except (TypeError, ValueError):
            continue
    return result


def scan_unlinked_repo_remotes(
    conn: sqlite3.Connection,
    *,
    repo_paths: list[str] | None = None,
) -> list[UnlinkedRepoRemoteCandidate]:
    """Scan registered repos for remotes that have no forge link yet."""
    repos = repo_registry.list_repos(conn)
    wanted = _normalized_repo_filter(repo_paths) if repo_paths is not None else None
    accounts = forge_accounts.list_accounts(conn)
    candidates: list[UnlinkedRepoRemoteCandidate] = []

    for rec in repos:
        if wanted is not None:
            rec_norm = os.path.normpath(os.path.expanduser(str(rec.path)))
            if rec_norm not in wanted:
                continue
        repo_dir = Path(rec.path)
        # registered repos die, get moved, or turn into non-git folders; skip them instead of
        # blowing up the whole wizard because one stale path still haunts the DB.
        # I don't touch a repo that isn't there or isn't his anymore. If it throws, I let it go
        # quietly and keep scanning—he shouldn't lose every other link because one old folder
        # disappeared.
        if not repo_dir.is_dir():
            continue
        try:
            repo = pygit2.Repository(str(repo_dir))
        except (pygit2.GitError, OSError, ValueError) as exc:
            logger.debug("Skipping non-git repo during setup scan: %s (%s)", rec.path, exc)
            continue
        try:
            remotes = list(repo.remotes)
        except (pygit2.GitError, OSError, ValueError) as exc:
            logger.debug("Could not list remotes for %s: %s", rec.path, exc)
            remotes = []
        for remote in remotes:
            try:
                remote_name = remote.name
                remote_url = remote.url
            except (pygit2.GitError, OSError, ValueError) as exc:
                logger.debug("Could not read remote for %s: %s", rec.path, exc)
                continue
            if not remote_url:
                continue
            if forge_accounts.get_link_for_remote(conn, rec.id, remote_name):
                continue
            parts = parse_remote_url(remote_url)
            if parts is None or parts.protocol == "file":
                continue
            if parts.protocol not in ("https", "ssh", "git"):
                continue
            provider, host = detect_provider_for_host(parts.host)
            if provider is None:
                continue
            matching = tuple(
                acc.id for acc in accounts if host_of_instance_url(acc.instance_url) == host
            )
            candidates.append(
                UnlinkedRepoRemoteCandidate(
                    repo_id=rec.id,
                    repo_path=rec.path,
                    repo_display_name=rec.display_name,
                    remote_name=remote_name,
                    remote_url=remote_url,
                    detected_provider=provider,
                    host_domain=host,
                    owner_slug=parts.owner,
                    repo_slug=parts.repo,
                    is_ssh_remote=parts.protocol == "ssh",
                    matching_account_ids=matching,
                )
            )
    candidates.sort(key=lambda c: (c.detected_provider, c.host_domain, c.repo_path, c.remote_name))
    return candidates


def group_candidates_by_host(
    candidates: list[UnlinkedRepoRemoteCandidate],
) -> dict[tuple[str, str], list[UnlinkedRepoRemoteCandidate]]:
    groups: dict[tuple[str, str], list[UnlinkedRepoRemoteCandidate]] = {}
    for candidate in candidates:
        key = (candidate.detected_provider, candidate.host_domain)
        groups.setdefault(key, []).append(candidate)
    return groups


def batch_link_candidates_to_account(
    conn: sqlite3.Connection,
    account_id: int,
    candidates: list[UnlinkedRepoRemoteCandidate],
) -> int:
    account = forge_accounts.get_account_full(conn, account_id)
    if account is None:
        raise ValueError(f"Forge account {account_id} does not exist.")
    account_host = host_of_instance_url(account.instance_url)
    if not account_host:
        return 0
    # one transaction for all links, or a half-linked group is worse than no links at all.
    # Host mismatch is skipped, not silently forced.
    # I hold the whole group in one breath and either commit every link or none. He asked for
    # these repos to belong to one account; I won't leave half of them stranded.
    linked = 0
    with conn:
        for candidate in candidates:
            if candidate.host_domain.strip().lower() != account_host:
                continue
            if candidate.repo_id <= 0 or not candidate.remote_name:
                continue
            conn.execute(
                """INSERT INTO repo_forge_links (
                       repo_id, forge_account_id, remote_name, owner_slug, repo_slug
                   ) VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(repo_id, remote_name) DO UPDATE SET
                       forge_account_id = excluded.forge_account_id,
                       owner_slug = excluded.owner_slug,
                       repo_slug = excluded.repo_slug""",
                (
                    candidate.repo_id,
                    account_id,
                    candidate.remote_name,
                    candidate.owner_slug,
                    candidate.repo_slug,
                ),
            )
            linked += 1
    return linked


def _verify_kwargs(tls_ca_bundle_path: str | None, tls_insecure: bool) -> bool | str:
    if tls_insecure:
        return False
    if tls_ca_bundle_path:
        return tls_ca_bundle_path
    return True


def _extract_identity(payload: Any) -> tuple[str | None, str | None]:
    if not isinstance(payload, dict):
        return None, None
    data = payload
    for nested_key in ("authenticatedUser", "user"):
        nested = data.get(nested_key)
        if isinstance(nested, dict):
            merged = dict(data)
            merged.update(nested)
            data = merged
            break
    username = None
    for key in ("login", "username", "nickname", "display_name", "name", "handle"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            username = value.strip()
            break
    avatar = None
    for key in ("avatar_url", "avatar", "avatarUrl"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            avatar = value.strip()
            break
    if avatar is None and isinstance(data.get("links"), dict):
        avatar_obj = data["links"].get("avatar")
        if isinstance(avatar_obj, dict):
            href = avatar_obj.get("href")
            if isinstance(href, str) and href.strip():
                avatar = href.strip()
    return username, avatar


def _raise_redacted(exc: BaseException) -> None:
    # Every exception that leaves this file gets scrubbed before it reaches his screen or logs.
    # His token is mine to bury, not something the UI gets to repeat back to him.
    message = redact_secrets(str(exc)) or "Forge verification failed."
    if isinstance(exc, ForgeAuthenticationError):
        raise ForgeAuthenticationError(message) from exc
    if isinstance(exc, ForgeInsufficientScopeError):
        raise ForgeInsufficientScopeError(message) from exc
    if isinstance(exc, ForgeRateLimitedError):
        raise ForgeRateLimitedError(exc.retry_after_seconds) from exc
    if isinstance(exc, ForgeUnreachableError):
        raise ForgeUnreachableError(exc.instance_url, redact_secrets(exc.cause)) from exc
    if isinstance(exc, ForgeAdapterNotFoundError):
        raise ForgeAdapterNotFoundError(exc.provider) from exc
    raise ForgeError(message) from exc


def _check_http_status(resp: Any, provider: str) -> None:
    status = int(getattr(resp, "status_code", 0))
    if status in (200, 201, 204):
        return
    if status == 401:
        raise ForgeAuthenticationError(f"{provider} rejected the token (HTTP 401).")
    if status == 403:
        raise ForgeInsufficientScopeError(f"{provider} token lacks permissions (HTTP 403).")
    if status == 429:
        headers = getattr(resp, "headers", {}) or {}
        try:
            retry = int(headers.get("Retry-After", "60"))
        except (TypeError, ValueError):
            retry = 60
        raise ForgeRateLimitedError(retry)
    raise ForgeError(f"{provider} verification failed (HTTP {status}).")


def _http_verify(
    provider: str,
    method: str,
    url: str,
    *,
    headers: dict[str, str],
    json_body: dict[str, Any] | None = None,
    tls_ca_bundle_path: str | None = None,
    tls_insecure: bool = False,
) -> Any:
    verify = _verify_kwargs(tls_ca_bundle_path, tls_insecure)
    try:
        with httpx.Client(timeout=15.0, verify=verify, follow_redirects=False) as client:
            if method == "GET":
                resp = client.get(url, headers=headers)
            else:
                resp = client.post(url, headers=headers, json=json_body)
    except httpx.HTTPError as exc:
        raise ForgeUnreachableError(url, redact_secrets(str(exc))) from exc
    _check_http_status(resp, provider)
    return resp


def verify_provider_token(
    provider: str,
    instance_url: str,
    token: str,
    username: str | None = None,
    *,
    org: str | None = None,
    owner_slug: str | None = None,
    repo_slug: str | None = None,
    tls_ca_bundle_path: str | None = None,
    tls_insecure: bool = False,
) -> dict[str, Any]:
    """Verify a token for any guided provider without saving it."""
    provider = provider.strip().lower()
    clean_token = token.strip()
    if not clean_token:
        raise ForgeError("Token cannot be empty.")
    clean_instance = instance_url.rstrip("/")
    if not clean_instance:
        raise ForgeError("Instance URL cannot be empty.")

    if provider in ("github", "gitlab", "forgejo", "bitbucket", "codeberg", "gitea"):
        adapter_provider = "forgejo" if provider in ("codeberg", "gitea", "forgejo") else provider
        from wrench.forge.models import ForgeAccount
        from wrench.forge.registry import get_adapter_class

        adapter = None
        try:
            adapter_cls = get_adapter_class(adapter_provider)
            account = ForgeAccount(
                id=-1,
                provider=adapter_provider,
                instance_url=clean_instance,
                label="probe",
                username=username,
                secret_service_key="",
                tls_ca_bundle_path=tls_ca_bundle_path,
                tls_insecure=tls_insecure,
            )
            adapter = adapter_cls(account)
            payload = adapter.verify_credentials(token=clean_token)
            inferred, avatar = _extract_identity(payload)
            return {
                "ok": True,
                "inferred_user": inferred or username,
                "avatar_url": avatar,
            }
        except ForgeError as exc:
            _raise_redacted(exc)
        except (httpx.HTTPError, OSError, ValueError, KeyError) as exc:
            _raise_redacted(exc)
        finally:
            if adapter is not None:
                try:
                    adapter.close()
                except Exception as exc:  # noqa: BLE001 - log redacted close failure
                    logger.debug("Adapter close failed after verification: %s", exc)
        raise ForgeError("Forge verification did not return a result.")

    if provider == "azure_repos":
        if not org:
            raise ForgeError("Azure Repos requires an organization name.")
        auth = base64.b64encode(f":{clean_token}".encode()).decode("ascii")
        url = f"https://dev.azure.com/{org}/_apis/connectionData?api-version=7.1"
        resp = _http_verify(
            "Azure Repos",
            "GET",
            url,
            headers={"Authorization": f"Basic {auth}", "Accept": "application/json"},
            tls_ca_bundle_path=tls_ca_bundle_path,
            tls_insecure=tls_insecure,
        )
        try:
            payload = resp.json()
        except ValueError as exc:
            raise ForgeError("Azure Repos returned an invalid JSON response.") from exc
        user = payload.get("authenticatedUser", {}) if isinstance(payload, dict) else {}
        inferred = (
            user.get("providerDisplayName")
            or user.get("customDisplayName")
            or user.get("id")
            or username
        )
        return {"ok": True, "inferred_user": inferred, "avatar_url": None}

    if provider == "sourcehut":
        if not owner_slug or not repo_slug:
            raise ForgeError("SourceHut verification needs a repository remote.")
        query = (
            "query { repository(name: "
            + json.dumps(repo_slug)
            + ", owner: "
            + json.dumps(owner_slug)
            + ") { id } }"
        )
        resp = _http_verify(
            "SourceHut",
            "POST",
            "https://git.sr.ht/query",
            headers={
                "Authorization": f"Bearer {clean_token}",
                "Accept": "application/json",
            },
            json_body={"query": query},
            tls_ca_bundle_path=tls_ca_bundle_path,
            tls_insecure=tls_insecure,
        )
        try:
            payload = resp.json()
        except ValueError as exc:
            raise ForgeError("SourceHut returned an invalid JSON response.") from exc
        if isinstance(payload, dict) and payload.get("errors"):
            raise ForgeAuthenticationError("SourceHut rejected the token or repository query.")
        return {"ok": True, "inferred_user": owner_slug, "avatar_url": None}

    if provider == "gerrit":
        host = _normalize_host(clean_instance)
        if not host:
            raise ForgeError("Gerrit host is invalid.")
        if username:
            auth_token = base64.b64encode(f"{username}:{clean_token}".encode()).decode("ascii")
            headers = {"Authorization": f"Basic {auth_token}", "Accept": "application/json"}
        else:
            headers = {"Authorization": f"Bearer {clean_token}", "Accept": "application/json"}
        resp = _http_verify(
            "Gerrit",
            "GET",
            f"https://{host}/a/accounts/self",
            headers=headers,
            tls_ca_bundle_path=tls_ca_bundle_path,
            tls_insecure=tls_insecure,
        )
        text = getattr(resp, "text", "") or ""
        if text.startswith(")]}'"):
            text = text.split("\n", 1)[1] if "\n" in text else ""
        try:
            payload = json.loads(text) if text else {}
        except json.JSONDecodeError as exc:
            raise ForgeError("Gerrit returned an invalid JSON response.") from exc
        inferred, avatar = _extract_identity(payload)
        return {
            "ok": True,
            "inferred_user": inferred or username,
            "avatar_url": avatar,
        }

    if provider == "sourceforge":
        resp = _http_verify(
            "SourceForge",
            "GET",
            "https://sourceforge.net/rest/",
            headers={"Authorization": f"Bearer {clean_token}", "Accept": "application/json"},
            tls_ca_bundle_path=tls_ca_bundle_path,
            tls_insecure=tls_insecure,
        )
        try:
            payload = resp.json()
        except ValueError:
            payload = {}
        inferred, avatar = _extract_identity(payload)
        return {
            "ok": True,
            "inferred_user": inferred or username,
            "avatar_url": avatar,
        }

    if provider == "radicle":
        raise ForgeError("Radicle uses rad auth and SSH keys; no API token is supported.")

    if provider == "tangled":
        if not username:
            raise ForgeError("Tangled requires an ATProto handle in the username field.")
        resp = _http_verify(
            "Tangled",
            "POST",
            "https://bsky.social/xrpc/com.atproto.server.createSession",
            headers={"Accept": "application/json"},
            json_body={"identifier": username, "password": clean_token},
            tls_ca_bundle_path=tls_ca_bundle_path,
            tls_insecure=tls_insecure,
        )
        try:
            payload = resp.json()
        except ValueError:
            payload = {}
        inferred, avatar = _extract_identity(payload)
        return {
            "ok": True,
            "inferred_user": inferred or username,
            "avatar_url": avatar,
        }

    try:
        from wrench.forge.registry import get_adapter_class

        get_adapter_class(provider)
    except ForgeAdapterNotFoundError as exc:
        raise exc
    raise ForgeAdapterNotFoundError(provider)


def save_verified_forge_account(
    conn: sqlite3.Connection,
    *,
    provider: str,
    host: str,
    label: str,
    username: str | None,
    token: str,
) -> int:
    """Persist a verified account; caller is responsible for running on the main thread."""
    storage_provider = "forgejo" if provider in ("codeberg", "gitea", "forgejo") else provider
    clean_host = (host or "").strip()
    if clean_host.startswith("http://") or clean_host.startswith("https://"):
        instance_url = clean_host.rstrip("/")
    else:
        instance_url = f"https://{clean_host}"
    return forge_accounts.add_account(
        conn,
        provider=storage_provider,
        instance_url=instance_url,
        label=label,
        username=username,
        token=token,
    )


def matching_accounts_for_host(
    conn: sqlite3.Connection, host_domain: str
) -> list[forge_accounts.ForgeAccountRecord]:
    normalized = (host_domain or "").strip().lower()
    return [
        account
        for account in forge_accounts.list_accounts(conn)
        if host_of_instance_url(account.instance_url) == normalized
    ]


def apply_ssh_key_bindings(
    conn: sqlite3.Connection, repo_paths: list[str], ssh_key_path: str
) -> int:
    """Create or update one exact-path routing rule per repository (Q8)."""
    from wrench.credentials import account_router

    clean_key = (ssh_key_path or "").strip()
    if not clean_key:
        raise ValueError("SSH public key path cannot be empty.")
    existing = {rule.path_prefix: rule for rule in account_router.list_account_rules(conn)}
    bound = 0
    seen: set[str] = set()
    for raw_path in repo_paths:
        normalized = account_router.normalize_path_prefix(raw_path)
        if normalized in seen:
            continue
        seen.add(normalized)
        current = existing.get(normalized)
        if current is not None:
            account_router.update_account_rule(
                conn,
                current.rule_id,
                path_prefix=normalized,
                forge_account_id=current.forge_account_id,
                git_user_name=current.git_user_name,
                git_user_email=current.git_user_email,
                ssh_key_path=clean_key,
            )
        else:
            account_router.add_account_rule(
                conn,
                path_prefix=normalized,
                ssh_key_path=clean_key,
            )
        bound += 1
    return bound


def _discover_ssh_public_keys_in(ssh_dir: Path) -> list[tuple[str, str]]:
    if not ssh_dir.is_dir():
        return []
    try:
        ssh_root = ssh_dir.resolve()
    except OSError:
        return []
    found: list[tuple[str, str]] = []
    for name in ("id_ed25519.pub", "id_ecdsa.pub", "id_rsa.pub"):
        candidate = ssh_dir / name
        # don't follow some f***ing symlinked .pub pointing at an arbitrary file; require real
        # .pub in ~/.ssh. Only public keys, never private.
        # If a symlink tries to escape ~/.ssh I look the other way and leave it untouched. I
        # will never open the private half of his key—not for a wizard, not for anyone.
        try:
            if candidate.is_symlink():
                target = candidate.resolve(strict=True)
                if target.suffix != ".pub" or target.parent != ssh_root:
                    continue
            if not candidate.is_file():
                continue
            content = candidate.read_text(encoding="utf-8", errors="replace").strip()
        except OSError as exc:
            logger.debug("Skipping unreadable SSH public key %s: %s", candidate, exc)
            continue
        if content:
            found.append((str(candidate), content))
    return found


def discover_local_ssh_public_keys() -> list[tuple[str, str]]:
    return _discover_ssh_public_keys_in(Path.home() / ".ssh")
