"""Assisted multi-forge setup wizard (VP-8 FR-6.11)."""

from __future__ import annotations

import logging
import re
import threading
from typing import Any

import shiboken6
from PySide6.QtCore import QEvent, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QStackedWidget,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from wrench.forge import registry as forge_registry
from wrench.storage.settings_registry import get_settings_registry
from wrench.ui.icons import get_icon
from wrench.ui.theme import (
    get_repo_launchpad_tokens,
    get_toolbar_button_qss,
    is_dark_theme,
)
from wrench.ui.workers import run_in_background

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr|github_pat|glpat)[A-Za-z0-9_-]{6,}\b")
_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-+/=]{4,}")
_URL_CRED_RE = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*://)[^:/\s@]+:[^@\s]+@")


def _redact(text: str) -> str:
    cleaned = _URL_CRED_RE.sub(r"\1***:***@", text or "")
    cleaned = _BEARER_RE.sub("Bearer ***", cleaned)
    return _TOKEN_RE.sub("***", cleaned)


class AssistedForgeSetupWizard(QDialog):
    """Three-panel wizard: scan/group, verify/connect, SSH key binding."""

    links_changed = Signal()

    def __init__(
        self,
        conn: Any,
        *,
        repo_paths: list[str] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._conn = conn
        self._repo_paths = list(repo_paths) if repo_paths is not None else None
        self._settings_registry = get_settings_registry(self._conn)
        try:
            self._guide_map = dict(forge_registry.get_setup_guides())
        except Exception as exc:  # noqa: BLE001 - allow wizard to open with fallback labels
            logger.warning("Could not load forge setup guides: %s", exc)
            self._guide_map = {}
        self._candidates: list[Any] = []
        self._groups: dict[tuple[str, str], list[Any]] = {}
        self._active_group: tuple[str, str] | None = None
        self._matching_accounts: list[Any] = []
        self._scan_request_id = 0
        self._verify_request_id = 0
        self._current_token_url = ""
        self._device_flow_cancel: threading.Event | None = None
        self._device_flow_context: tuple[str, str, str] | None = None
        self._pending_ssh_candidates: list[Any] = []
        self._applying_theme = False

        self.setWindowTitle(self.tr("Assisted Multi-Forge Setup"))
        self.setMinimumWidth(880)
        self.setMinimumHeight(620)
        self._init_ui()
        self._settings_registry.setting_changed.connect(self._on_setting_changed)
        self.apply_theme()
        QTimer.singleShot(0, self._refresh_scan)

    # ------------------------------------------------------------------ UI setup
    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(8)

        header = QHBoxLayout()
        self.title_label = QLabel(self.tr("Assisted Multi-Forge Setup"), self)
        self.title_label.setStyleSheet("font-size: 15pt; font-weight: bold;")
        header.addWidget(self.title_label)
        header.addStretch()
        self.settings_btn = QToolButton(self)
        self.settings_btn.setToolTip(self.tr("Configure Assisted Setup in Settings..."))
        self.settings_btn.clicked.connect(self._on_open_settings_clicked)
        header.addWidget(self.settings_btn)
        self.close_btn = QPushButton(self.tr("Close"), self)
        self.close_btn.clicked.connect(self.reject)
        header.addWidget(self.close_btn)
        root.addLayout(header)

        self.stack = QStackedWidget(self)
        root.addWidget(self.stack, 1)

        group_page = QWidget(self)
        group_layout = QVBoxLayout(group_page)
        self.groups_tree = QTreeWidget(group_page)
        self.groups_tree.setColumnCount(2)
        self.groups_tree.setHeaderLabels([self.tr("Repository / Forge"), self.tr("Remote")])
        self.groups_tree.itemSelectionChanged.connect(self._on_tree_selection_changed)
        group_layout.addWidget(self.groups_tree, 1)
        self.empty_state_label = QLabel(
            self.tr("No unlinked repository remotes detected."), group_page
        )
        self.empty_state_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        group_layout.addWidget(self.empty_state_label)

        self.auto_link_account_combo = QComboBox(group_page)
        self.auto_link_account_combo.setVisible(False)
        group_layout.addWidget(self.auto_link_account_combo)
        self.auto_link_btn = QPushButton(self.tr("Auto-Link Repositories"), group_page)
        self.auto_link_btn.clicked.connect(self._on_auto_link_clicked)
        group_layout.addWidget(self.auto_link_btn)

        group_buttons = QHBoxLayout()
        self.refresh_scan_btn = QPushButton(self.tr("Refresh"), group_page)
        self.refresh_scan_btn.clicked.connect(self._refresh_scan)
        group_buttons.addWidget(self.refresh_scan_btn)
        self.status_label = QLabel("", group_page)
        self.status_label.setWordWrap(True)
        group_buttons.addWidget(self.status_label, 1)
        self.next_btn = QPushButton(self.tr("Next: Connect Forge"), group_page)
        self.next_btn.clicked.connect(self._on_next_clicked)
        group_buttons.addWidget(self.next_btn)
        group_layout.addLayout(group_buttons)
        self.stack.addWidget(group_page)

        self.auth_panel = QWidget(self)
        auth_layout = QVBoxLayout(self.auth_panel)
        self.provider_header_label = QLabel("", self.auth_panel)
        self.provider_header_label.setStyleSheet("font-size: 12pt; font-weight: bold;")
        auth_layout.addWidget(self.provider_header_label)
        self.adapter_warning_label = QLabel("", self.auth_panel)
        self.adapter_warning_label.setWordWrap(True)
        self.adapter_warning_label.setVisible(False)
        auth_layout.addWidget(self.adapter_warning_label)

        self.username_label = QLabel(self.tr("Username / Email:"), self.auth_panel)
        auth_layout.addWidget(self.username_label)
        self.username_input = QLineEdit(self.auth_panel)
        self.username_input.setPlaceholderText(
            self.tr("Username / email (required for Bitbucket and Gerrit)")
        )
        auth_layout.addWidget(self.username_input)

        self.device_flow_btn = QPushButton(
            self.tr("Sign in with Browser (OAuth Device Flow)"), self.auth_panel
        )
        self.device_flow_btn.clicked.connect(self._start_device_flow)
        auth_layout.addWidget(self.device_flow_btn)
        self.device_uri_label = QLabel("", self.auth_panel)
        self.device_code_label = QLabel("", self.auth_panel)
        self.device_uri_label.setVisible(False)
        self.device_code_label.setVisible(False)
        auth_layout.addWidget(self.device_uri_label)
        auth_layout.addWidget(self.device_code_label)
        self.cancel_device_flow_btn = QPushButton(self.tr("Cancel Sign In"), self.auth_panel)
        self.cancel_device_flow_btn.setVisible(False)
        self.cancel_device_flow_btn.clicked.connect(self._cancel_device_flow)
        auth_layout.addWidget(self.cancel_device_flow_btn)

        self.open_token_page_btn = QPushButton(
            self.tr("Open Pre-Filled Token Page"), self.auth_panel
        )
        self.open_token_page_btn.clicked.connect(self._on_open_token_page_clicked)
        auth_layout.addWidget(self.open_token_page_btn)
        self.scopes_label = QLabel("", self.auth_panel)
        self.scopes_label.setWordWrap(True)
        auth_layout.addWidget(self.scopes_label)
        self.token_input = QLineEdit(self.auth_panel)
        self.token_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.token_input.setPlaceholderText(self.tr("Paste Personal Access Token / App Password"))
        auth_layout.addWidget(self.token_input)
        token_buttons = QHBoxLayout()
        self.paste_token_btn = QPushButton(
            self.tr("Paste & Verify Token from Clipboard"), self.auth_panel
        )
        self.paste_token_btn.clicked.connect(self._on_paste_token_clicked)
        token_buttons.addWidget(self.paste_token_btn)
        self.verify_btn = QPushButton(self.tr("Verify & Connect"), self.auth_panel)
        self.verify_btn.clicked.connect(self._on_verify_clicked)
        token_buttons.addWidget(self.verify_btn)
        auth_layout.addLayout(token_buttons)
        self.verify_status_label = QLabel("", self.auth_panel)
        self.verify_status_label.setWordWrap(True)
        auth_layout.addWidget(self.verify_status_label)
        auth_layout.addStretch()
        self.stack.addWidget(self.auth_panel)

        self.ssh_panel = QWidget(self)
        ssh_layout = QVBoxLayout(self.ssh_panel)
        self.ssh_key_checkbox = QCheckBox(
            self.tr("Bind SSH public key to these repositories in AccountRouter"),
            self.ssh_panel,
        )
        ssh_layout.addWidget(self.ssh_key_checkbox)
        self.ssh_key_combo = QComboBox(self.ssh_panel)
        self.ssh_key_combo.currentIndexChanged.connect(self._update_ssh_summary)
        ssh_layout.addWidget(self.ssh_key_combo)
        self.ssh_summary_label = QLabel("", self.ssh_panel)
        self.ssh_summary_label.setWordWrap(True)
        ssh_layout.addWidget(self.ssh_summary_label)
        ssh_buttons = QHBoxLayout()
        self.apply_ssh_btn = QPushButton(self.tr("Apply & Finish"), self.ssh_panel)
        self.apply_ssh_btn.clicked.connect(self._on_apply_ssh_clicked)
        ssh_buttons.addWidget(self.apply_ssh_btn)
        self.skip_ssh_btn = QPushButton(self.tr("Skip"), self.ssh_panel)
        self.skip_ssh_btn.clicked.connect(self.accept)
        ssh_buttons.addWidget(self.skip_ssh_btn)
        ssh_layout.addLayout(ssh_buttons)
        self.ssh_status_label = QLabel("", self.ssh_panel)
        self.ssh_status_label.setWordWrap(True)
        ssh_layout.addWidget(self.ssh_status_label)
        ssh_layout.addStretch()
        self.stack.addWidget(self.ssh_panel)

        footer = QHBoxLayout()
        self.back_btn = QPushButton(self.tr("Back"), self)
        self.back_btn.clicked.connect(self._on_back_clicked)
        footer.addWidget(self.back_btn)
        footer.addStretch()
        root.addLayout(footer)
        self.empty_state_label.setVisible(False)
        self._update_ssh_panel()

    # ------------------------------------------------------------------ scanning
    def _refresh_scan(self) -> None:
        if not shiboken6.isValid(self):
            return
        self._scan_request_id += 1
        rid = self._scan_request_id
        self.refresh_scan_btn.setEnabled(False)
        self.next_btn.setEnabled(False)
        self.status_label.setText(self.tr("Scanning repositories..."))
        repo_paths = list(self._repo_paths) if self._repo_paths is not None else None

        def _scan() -> tuple[int, list[Any]]:
            return (
                rid,
                forge_registry.scan_unlinked_repositories(self._conn, repo_paths=repo_paths),
            )

        run_in_background(
            _scan,
            op_name="Scan unlinked remotes",
            on_finished=self._on_scan_finished,
            on_failed=self._on_scan_failed,
        )

    def _on_scan_finished(self, result: Any) -> None:
        if not shiboken6.isValid(self):
            return
        if isinstance(result, tuple) and len(result) == 2 and isinstance(result[0], int):
            rid, candidates = result
            if rid != self._scan_request_id:
                return
        else:
            candidates = result
        self._candidates = list(candidates or [])
        self._groups = forge_registry.group_unlinked_candidates(self._candidates)
        self.refresh_scan_btn.setEnabled(True)
        self._populate_groups()
        self.next_btn.setEnabled(bool(self._groups))
        if self._groups:
            self.status_label.setText(
                self.tr("Detected ")
                + str(len(self._candidates))
                + self.tr(" unlinked remotes across ")
                + str(len(self._groups))
                + self.tr(" forge groups.")
            )
        else:
            self.status_label.setText("")

    def _on_scan_failed(self, exc: Exception) -> None:
        if not shiboken6.isValid(self):
            return
        logger.warning("Assisted forge scan failed: %s", exc)
        self.refresh_scan_btn.setEnabled(True)
        self.next_btn.setEnabled(bool(self._groups))
        self.status_label.setText(self.tr("Scan failed: ") + _redact(str(exc)))

    def _populate_groups(self) -> None:
        self.groups_tree.clear()
        active_key = self._active_group
        selected_item: QTreeWidgetItem | None = None
        for key, candidates in self._groups.items():
            provider, host = key
            guide = self._guide_map.get(provider)
            display_name = getattr(guide, "display_name", provider) if guide else provider
            top = QTreeWidgetItem(
                [
                    f"{display_name} ({host}) — {len(candidates)} unlinked repositories",
                    "",
                ]
            )
            top.setData(0, Qt.ItemDataRole.UserRole, key)
            for candidate in candidates:
                child = QTreeWidgetItem(
                    [
                        f"{candidate.repo_display_name} — {candidate.repo_path}",
                        f"{candidate.remote_name}: {candidate.remote_url}",
                    ]
                )
                child.setFlags(child.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                child.setCheckState(0, Qt.CheckState.Checked)
                child.setData(0, Qt.ItemDataRole.UserRole, candidate)
                top.addChild(child)
            self.groups_tree.addTopLevelItem(top)
            if active_key == key:
                selected_item = top
        self.empty_state_label.setVisible(not bool(self._groups))
        if selected_item is None and self.groups_tree.topLevelItemCount() > 0:
            selected_item = self.groups_tree.topLevelItem(0)
        if selected_item is not None:
            self.groups_tree.setCurrentItem(selected_item)
            self._active_group = selected_item.data(0, Qt.ItemDataRole.UserRole)
            self._update_auto_link_controls()
        else:
            self._active_group = None
            self._matching_accounts = []
            self.auto_link_btn.setVisible(False)
            self.auto_link_account_combo.setVisible(False)

    def _on_auto_link_clicked(self, *_args: Any) -> None:
        if self._active_group is None:
            self.verify_status_label.setText(self.tr("Select a forge group first."))
            return
        provider, host = self._active_group
        self._auto_link_group(provider, host)

    def _checked_candidates_for_group(self, provider: str, host: str) -> list[Any]:
        key = (provider, host)
        checked: list[Any] = []
        for index in range(self.groups_tree.topLevelItemCount()):
            top = self.groups_tree.topLevelItem(index)
            if top.data(0, Qt.ItemDataRole.UserRole) != key:
                continue
            for child_index in range(top.childCount()):
                child = top.child(child_index)
                if child.checkState(0) == Qt.CheckState.Checked:
                    candidate = child.data(0, Qt.ItemDataRole.UserRole)
                    if candidate is not None:
                        checked.append(candidate)
            break
        return checked

    def _all_checked_candidates(self) -> list[Any]:
        checked: list[Any] = []
        for index in range(self.groups_tree.topLevelItemCount()):
            top = self.groups_tree.topLevelItem(index)
            for child_index in range(top.childCount()):
                child = top.child(child_index)
                if child.checkState(0) == Qt.CheckState.Checked:
                    candidate = child.data(0, Qt.ItemDataRole.UserRole)
                    if candidate is not None:
                        checked.append(candidate)
        return checked

    def _auto_link_group(self, provider: str, host: str) -> None:
        accounts = forge_registry.matching_accounts_for_host(self._conn, host)
        if not accounts:
            self.status_label.setText(self.tr("No matching forge account for ") + host + ".")
            return
        account_id: int | None = None
        if len(accounts) > 1:
            if self._active_group == (provider, host):
                raw = self.auto_link_account_combo.currentData()
                if raw is not None:
                    try:
                        account_id = int(raw)
                    except (TypeError, ValueError):
                        account_id = None
            if account_id is None:
                self.status_label.setText(self.tr("Select an account to auto-link."))
                return
        else:
            account_id = int(accounts[0].id)
        candidates = self._checked_candidates_for_group(provider, host)
        if not candidates:
            self.status_label.setText(self.tr("Select at least one repository."))
            return
        try:
            linked = forge_registry.batch_link_unlinked_candidates(
                self._conn, account_id, candidates
            )
        except Exception as exc:  # noqa: BLE001 - user-facing failure, no secrets
            logger.warning("Auto-link failed for %s/%s: %s", provider, host, exc)
            self.status_label.setText(self.tr("Auto-link failed: ") + _redact(str(exc)))
            return
        linked_paths = {(c.repo_id, c.remote_name) for c in candidates}
        self._candidates = [
            c for c in self._candidates if (c.repo_id, c.remote_name) not in linked_paths
        ]
        self._groups = forge_registry.group_unlinked_candidates(self._candidates)
        self._active_group = None
        self._populate_groups()
        self.next_btn.setEnabled(bool(self._groups))
        self.status_label.setText(self.tr("Linked ") + str(linked) + self.tr(" repositories."))
        self.links_changed.emit()

    def _on_tree_selection_changed(self) -> None:
        item = self.groups_tree.currentItem()
        while item is not None and item.parent() is not None:
            item = item.parent()
        if item is None:
            return
        key = item.data(0, Qt.ItemDataRole.UserRole)
        if isinstance(key, tuple) and len(key) == 2:
            normalized_key = (str(key[0]), str(key[1]))
            # tree.clear() can still leave a stale currentItem hanging around; if its key is gone
            # from _groups, ignore it before it overwrites the auth panel.
            # I don't let a ghost selection pull him back to a forge he already finished with.
            # If the group isn't mine to show anymore, I stay quiet until he picks a real one.
            if normalized_key not in self._groups:
                return
            self._active_group = normalized_key
            self._update_auth_panel(self._active_group)
            self._update_auto_link_controls()

    def _update_auto_link_controls(self) -> None:
        if self._active_group is None:
            self.auto_link_account_combo.setVisible(False)
            self.auto_link_btn.setVisible(False)
            return
        provider, host = self._active_group
        candidates = self._groups.get((provider, host), [])
        try:
            accounts = forge_registry.matching_accounts_for_host(self._conn, host)
        except Exception as exc:  # noqa: BLE001 - best effort account lookup
            logger.warning("Matching accounts lookup failed for %s: %s", host, exc)
            accounts = []
        self._matching_accounts = accounts
        self.auto_link_btn.setVisible(bool(candidates))
        if len(accounts) > 1:
            self.auto_link_account_combo.blockSignals(True)
            self.auto_link_account_combo.clear()
            for acc in accounts:
                label = f"{acc.label} ({acc.username or acc.provider})"
                self.auto_link_account_combo.addItem(label, str(acc.id))
            self.auto_link_account_combo.setVisible(True)
            self.auto_link_account_combo.blockSignals(False)
            self.auto_link_btn.setText(self.tr("Auto-Link Selected Repos"))
            self.auto_link_btn.setEnabled(True)
        elif len(accounts) == 1:
            self.auto_link_account_combo.setVisible(False)
            label = accounts[0].username or accounts[0].label
            self.auto_link_btn.setText(
                self.tr("Auto-Link All ")
                + str(len(candidates))
                + self.tr(" Repos to @")
                + str(label)
            )
            self.auto_link_btn.setEnabled(True)
        else:
            self.auto_link_account_combo.setVisible(False)
            self.auto_link_btn.setText(self.tr("No matching account - connect in next step"))
            self.auto_link_btn.setEnabled(False)

    # ------------------------------------------------------------------ auth panel
    def _on_next_clicked(self, *_args: Any) -> None:
        if self._active_group is None and self._groups:
            first = next(iter(self._groups))
            self._active_group = first
        if self._active_group is None:
            self.verify_status_label.setText(self.tr("No unlinked repository selected."))
            return
        self._update_auth_panel(self._active_group)
        self.stack.setCurrentIndex(1)

    def _guide_for(self, provider: str) -> Any:
        return self._guide_map.get(provider)

    def _update_auth_panel(self, key: tuple[str, str]) -> None:
        provider, host = key
        guide = self._guide_for(provider)
        display = getattr(guide, "display_name", provider) if guide else provider
        self.provider_header_label.setText(f"{display} ({host})")
        available = forge_registry.provider_adapter_available(provider)
        warning = ""
        if provider == "radicle":
            warning = self.tr(
                "Radicle uses rad auth and SSH keys; no API token. "
                "Bind an SSH key in the next step."
            )
        elif provider == "tangled":
            warning = self.tr(
                "Tangled uses an ATProto handle and app password for experimental "
                "verification; full adapter support is planned for a later phase."
            )
        elif not available:
            warning = self.tr("Adapter not installed yet.")
        self.adapter_warning_label.setText(warning)
        self.adapter_warning_label.setVisible(bool(warning))
        self.verify_btn.setEnabled(bool(available) and provider != "radicle")
        self.username_input.setVisible(provider in ("bitbucket", "gerrit", "tangled"))
        self.username_label.setVisible(provider in ("bitbucket", "gerrit", "tangled"))
        supports_device = bool(
            guide is not None and getattr(guide, "supports_oauth_device_flow", False)
        )
        self.device_flow_btn.setVisible(supports_device and provider == "github")
        self.device_uri_label.setVisible(False)
        self.device_code_label.setVisible(False)
        self.cancel_device_flow_btn.setVisible(False)
        self._current_token_url = ""
        template = getattr(guide, "token_creation_url_template", "") if guide else ""
        candidates = self._groups.get(key, [])
        first = candidates[0] if candidates else None
        org = getattr(first, "owner_slug", None) if first is not None else None
        owner = org
        if template:
            try:
                url = template.format(host=host, org=org or "", owner=owner or "")
            except (KeyError, IndexError, ValueError):
                url = (
                    template.replace("{host}", host)
                    .replace("{org}", org or "")
                    .replace("{owner}", owner or "")
                )
            if "{org}" in url and not org:
                url = ""
            elif "{host}" in url:
                url = url.replace("{host}", host)
            self._current_token_url = url
        if self._current_token_url:
            self.open_token_page_btn.setEnabled(True)
            self.open_token_page_btn.setText(self.tr("Open Pre-Filled Token Page on ") + host)
        else:
            self.open_token_page_btn.setEnabled(False)
            self.open_token_page_btn.setText(self.tr("No token page available"))
        scopes = getattr(guide, "required_scopes_summary", "") if guide else ""
        self.scopes_label.setText((self.tr("Required scopes: ") + scopes) if scopes else "")
        self.token_input.clear()
        self.verify_status_label.setText("")
        self.device_flow_btn.setEnabled(True)

    def _on_open_token_page_clicked(self, *_args: Any) -> None:
        if not self._current_token_url:
            return
        QDesktopServices.openUrl(QUrl(self._current_token_url))

    def _on_paste_token_clicked(self, *_args: Any) -> None:
        clipboard = QApplication.clipboard()
        text = clipboard.text().strip() if clipboard is not None else ""
        if not text:
            self.verify_status_label.setText(self.tr("Clipboard is empty."))
            return
        self.token_input.setText(text)
        self._on_verify_clicked()

    def _on_verify_clicked(self, *_args: Any) -> None:
        if self._active_group is None:
            self.verify_status_label.setText(self.tr("Select a forge group first."))
            return
        provider, host = self._active_group
        self._start_verify(provider, host, self.token_input.text().strip())

    def _verify_and_connect(self, provider: str, host: str, token: str) -> None:
        self._start_verify(provider, host, token.strip())

    def _start_verify(self, provider: str, host: str, token: str) -> None:
        if not token:
            self.verify_status_label.setText(self.tr("Enter a token first."))
            return
        if not forge_registry.provider_adapter_available(provider):
            self.verify_status_label.setText(self.tr("Adapter not installed yet."))
            return
        username = self.username_input.text().strip() or None
        if provider in ("bitbucket", "gerrit", "tangled") and not username:
            self.verify_status_label.setText(
                self.tr("Username / email is required for ") + provider + "."
            )
            return
        candidates = self._checked_candidates_for_group(provider, host)
        first = candidates[0] if candidates else None
        owner_slug = getattr(first, "owner_slug", None) if first is not None else None
        repo_slug = getattr(first, "repo_slug", None) if first is not None else None
        org = owner_slug if provider == "azure_repos" else None
        instance_url = f"https://{host}"
        self._verify_request_id += 1
        rid = self._verify_request_id
        self.verify_btn.setEnabled(False)
        self.paste_token_btn.setEnabled(False)
        self.verify_status_label.setText(self.tr("Verifying..."))

        def _verify() -> tuple[int, str, str, str, str | None, dict[str, Any]]:
            result = forge_registry.verify_forge_token(
                provider,
                instance_url,
                token,
                username,
                org=org,
                owner_slug=owner_slug,
                repo_slug=repo_slug,
            )
            return (rid, provider, host, token, username, result)

        run_in_background(
            _verify,
            op_name="Verify forge credentials",
            on_finished=self._on_verify_success,
            on_failed=self._on_verify_failed,
        )

    def _on_verify_success(self, payload: Any) -> None:
        if not shiboken6.isValid(self):
            return
        if not (isinstance(payload, tuple) and len(payload) == 6):
            return
        rid, provider, host, token, username, result = payload
        if rid != self._verify_request_id:
            return
        guide = self._guide_for(provider)
        display = getattr(guide, "display_name", provider) if guide else provider
        inferred = result.get("inferred_user") if isinstance(result, dict) else None
        resolved_user = inferred or username
        label = f"{display} ({resolved_user or host})"
        try:
            account_id = forge_registry.save_forge_account(
                self._conn,
                provider=provider,
                host=host,
                label=label,
                username=resolved_user,
                token=token,
            )
            candidates = self._checked_candidates_for_group(provider, host)
            linked = forge_registry.batch_link_unlinked_candidates(
                self._conn, account_id, candidates
            )
        except Exception as exc:  # noqa: BLE001 - show redacted failure, never token
            logger.warning("Could not save forge account: %s", exc)
            self.verify_status_label.setText(
                self.tr("Could not save account: ") + _redact(str(exc))
            )
            self._re_enable_verify_controls()
            return
        # I wipe his token field the moment it's saved. I don't leave it sitting in a widget for
        # anyone walking past his screen to find—it lives in the keyring where I can keep it safe.
        # Also do this only after the panel repopulates, or the stale tree selection callback
        # clears the success message and leaves him thinking the connect failed. F***ing Qt.
        self.token_input.setText("")
        message = (
            self.tr("Connected as ")
            + str(resolved_user or host)
            + self.tr("; linked ")
            + str(linked)
            + self.tr(" repositories")
        )
        self._pending_ssh_candidates = list(candidates)
        linked_paths = {(c.repo_id, c.remote_name) for c in candidates}
        self._candidates = [
            c for c in self._candidates if (c.repo_id, c.remote_name) not in linked_paths
        ]
        self._groups = forge_registry.group_unlinked_candidates(self._candidates)
        self._active_group = None
        self._populate_groups()
        self.next_btn.setEnabled(bool(self._groups))
        self.verify_status_label.setText(message)
        self.status_label.setText(message)
        self.links_changed.emit()
        self._re_enable_verify_controls()
        if any(getattr(c, "is_ssh_remote", False) for c in candidates):
            self._update_ssh_panel()
            self.stack.setCurrentIndex(2)
        else:
            self.stack.setCurrentIndex(0)

    def _on_verify_failed(self, exc: Exception) -> None:
        if not shiboken6.isValid(self):
            return
        logger.warning("Forge verification failed: %s", exc)
        message = self.tr("Verification failed: ") + _redact(str(exc))
        self.verify_status_label.setText(message)
        self.status_label.setText(message)
        self._re_enable_verify_controls()

    def _re_enable_verify_controls(self) -> None:
        if not shiboken6.isValid(self):
            return
        if self._active_group is None:
            self.verify_btn.setEnabled(False)
        else:
            provider, _host = self._active_group
            self.verify_btn.setEnabled(
                forge_registry.provider_adapter_available(provider) and provider != "radicle"
            )
        self.paste_token_btn.setEnabled(True)
        self.device_flow_btn.setEnabled(True)

    # ------------------------------------------------------------------ device flow
    def _start_device_flow(self, *_args: Any) -> None:
        if self._active_group is None or self._active_group[0] != "github":
            return
        host = self._active_group[1]
        client_id = forge_registry.get_github_device_client_id()
        self._device_flow_context = ("github", host, client_id)
        self.device_flow_btn.setEnabled(False)
        self.verify_status_label.setText(self.tr("Requesting device code..."))
        self._device_flow_cancel = threading.Event()
        instance_url = f"https://{host}"

        def _request() -> Any:
            return forge_registry.request_github_device_code(
                client_id, "repo read:org workflow", instance_url
            )

        run_in_background(
            _request,
            op_name="Request GitHub device code",
            on_finished=self._on_device_code_received,
            on_failed=self._on_verify_failed,
        )

    def _on_device_code_received(self, codes: Any) -> None:
        if not shiboken6.isValid(self) or self._device_flow_context is None:
            return
        provider, host, client_id = self._device_flow_context
        _ = provider
        device_code = getattr(codes, "device_code", "")
        user_code = getattr(codes, "user_code", "")
        verification_uri = getattr(codes, "verification_uri", "")
        interval = int(getattr(codes, "interval", 5) or 5)
        expires_in = int(getattr(codes, "expires_in", 900) or 900)
        self.device_uri_label.setText(str(verification_uri))
        self.device_code_label.setText(str(user_code))
        self.device_uri_label.setVisible(True)
        self.device_code_label.setVisible(True)
        self.cancel_device_flow_btn.setVisible(True)
        cancel_event = self._device_flow_cancel or threading.Event()
        self._device_flow_cancel = cancel_event
        instance_url = f"https://{host}"
        self.verify_status_label.setText(self.tr("Waiting for browser authorization..."))

        def _poll() -> str:
            return forge_registry.poll_github_device_token(
                client_id,
                device_code,
                interval,
                expires_in,
                cancel_event,
                instance_url,
            )

        run_in_background(
            _poll,
            op_name="Poll GitHub device token",
            on_finished=self._on_device_token_received,
            on_failed=self._on_verify_failed,
        )

    def _cancel_device_flow(self, *_args: Any) -> None:
        if self._device_flow_cancel is not None:
            self._device_flow_cancel.set()
        self.verify_status_label.setText(self.tr("Sign in cancelled."))
        self.cancel_device_flow_btn.setVisible(False)
        self.device_flow_btn.setEnabled(True)

    def _on_device_token_received(self, token: Any) -> None:
        if not shiboken6.isValid(self) or self._device_flow_context is None:
            return
        provider, host, _client_id = self._device_flow_context
        if not isinstance(token, str) or not token.strip():
            self.verify_status_label.setText(self.tr("No token returned by device flow."))
            self._re_enable_verify_controls()
            return
        self._device_flow_context = None
        self.device_uri_label.setVisible(False)
        self.device_code_label.setVisible(False)
        self.cancel_device_flow_btn.setVisible(False)
        self._verify_and_connect(provider, host, token)

    # ------------------------------------------------------------------ SSH panel
    def _selected_ssh_repo_paths(self) -> list[str]:
        candidates = self._pending_ssh_candidates or self._all_checked_candidates()
        paths: list[str] = []
        seen: set[str] = set()
        for candidate in candidates:
            path = str(getattr(candidate, "repo_path", "") or "")
            if path and path not in seen:
                seen.add(path)
                paths.append(path)
        return paths

    def _update_ssh_panel(self) -> None:
        try:
            keys = forge_registry.discover_ssh_public_keys()
        except Exception as exc:  # noqa: BLE001 - show empty state if discovery fails
            logger.warning("Could not discover local SSH public keys: %s", exc)
            keys = []
        self.ssh_key_combo.blockSignals(True)
        self.ssh_key_combo.clear()
        for key_path, _pubkey in keys:
            self.ssh_key_combo.addItem(key_path)
        self.ssh_key_combo.blockSignals(False)
        candidates = self._pending_ssh_candidates or self._all_checked_candidates()
        has_ssh = any(getattr(c, "is_ssh_remote", False) for c in candidates)
        show = bool(keys) and has_ssh
        self.ssh_key_checkbox.setVisible(show)
        self.ssh_key_combo.setVisible(bool(keys))
        if show:
            self.ssh_key_checkbox.setChecked(True)
            self.ssh_key_checkbox.setEnabled(True)
        if not keys:
            self.ssh_summary_label.setText(
                self.tr(
                    "No SSH public keys found in ~/.ssh "
                    "(looked for id_ed25519.pub, id_ecdsa.pub, id_rsa.pub)."
                )
            )
        elif not has_ssh:
            self.ssh_summary_label.setText(
                self.tr("No SSH remotes selected; token setup is enough.")
            )
        else:
            self._update_ssh_summary()
        self.apply_ssh_btn.setEnabled(show)
        self.ssh_status_label.setText("")

    def _update_ssh_summary(self, *_args: Any) -> None:
        if self.ssh_key_combo.count() == 0:
            return
        key_path = self.ssh_key_combo.currentText()
        preview = ""
        try:
            keys = forge_registry.discover_ssh_public_keys()
            for path, content in keys:
                if path == key_path:
                    preview = content.splitlines()[0] if content else ""
                    break
        except Exception as exc:  # noqa: BLE001 - summary is best effort
            logger.debug("Could not preview SSH public key: %s", exc)
        self.ssh_summary_label.setText(f"{key_path}\n{preview[:120]}")

    def _on_apply_ssh_clicked(self, *_args: Any) -> None:
        if self.ssh_key_checkbox.isHidden() or not self.ssh_key_checkbox.isChecked():
            self.accept()
            return
        paths = self._selected_ssh_repo_paths()
        key_path = self.ssh_key_combo.currentText().strip()
        if not paths or not key_path:
            self.ssh_status_label.setText(self.tr("Select repositories and an SSH key."))
            return
        try:
            bound = forge_registry.apply_ssh_key_bindings(self._conn, paths, key_path)
        except Exception as exc:  # noqa: BLE001 - show safe failure
            logger.warning("Could not bind SSH key: %s", exc)
            self.ssh_status_label.setText(self.tr("Could not bind SSH key: ") + _redact(str(exc)))
            return
        self.ssh_status_label.setText(self.tr("Bound ") + str(bound) + self.tr(" repositories."))
        self.links_changed.emit()
        self.accept()

    # ------------------------------------------------------------------ misc
    def _on_back_clicked(self, *_args: Any) -> None:
        index = self.stack.currentIndex()
        if index > 0:
            self.stack.setCurrentIndex(index - 1)
            if index - 1 == 0:
                self._update_auto_link_controls()
        else:
            self.close()

    def _on_open_settings_clicked(self, *_args: Any) -> None:
        parent = self.parent()
        op = getattr(parent, "open_settings_at_category", None)
        if callable(op):
            op("Forges & CI", highlight_key="forge.assisted_setup.enabled")

    def _on_setting_changed(self, key: str, _value: Any, _repo_path: Any) -> None:
        if not shiboken6.isValid(self):
            return
        if key == "forge.assisted_setup.enabled":
            enabled = self._settings_registry.is_enabled(key)
            if not enabled:
                self.reject()

    def apply_theme(self) -> None:
        if self._applying_theme:
            return
        self._applying_theme = True
        try:
            is_dark = is_dark_theme(self)
            t = get_repo_launchpad_tokens(is_dark)
            self.setStyleSheet(
                f"QDialog {{ background-color: {t['mantle']}; color: {t['text']}; }} "
                f"QLabel {{ color: {t['text']}; }} "
                f"QTreeWidget {{ background-color: {t['base']}; "
                f"alternate-background-color: {t['mantle']}; color: {t['text']}; "
                f"border: 1px solid {t['surface0']}; }} "
                f"QLineEdit, QComboBox {{ background-color: {t['base']}; "
                f"color: {t['text']}; border: 1px solid {t['surface1']}; "
                f"border-radius: 4px; padding: 4px; }} " + get_toolbar_button_qss(is_dark)
            )
            self.status_label.setStyleSheet(f"color: {t['subtext0']};")
            self.verify_status_label.setStyleSheet(f"color: {t['yellow']};")
            self.adapter_warning_label.setStyleSheet(f"color: {t['yellow']};")
            self.settings_btn.setIcon(get_icon("sliders", color=t["text"], size=14))
        finally:
            self._applying_theme = False

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            self.apply_theme()

    def closeEvent(self, event: Any) -> None:
        if self._device_flow_cancel is not None:
            self._device_flow_cancel.set()
        try:
            self._settings_registry.setting_changed.disconnect(self._on_setting_changed)
        except (TypeError, RuntimeError) as exc:
            logger.debug("AssistedForgeSetupWizard signal disconnect skipped: %s", exc)
        super().closeEvent(event)
