"""Forge account button, avatar and menu handling for ChangesTab.

Split out of changes_tab.py (audit F-15); ChangesTab inherits this mixin.
"""

from __future__ import annotations

import logging
from typing import Any

import shiboken6
from PySide6.QtCore import QPoint, QSize
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QMenu

from wrench.core import engine
from wrench.storage import forge_accounts, settings
from wrench.ui.theme import is_dark_theme
from wrench.ui.widgets.avatar import get_avatar_loader
from wrench.ui.workers import run_in_background

logger = logging.getLogger("wrench.ui.tabs.changes_tab")


class _AccountMixin:
    """Forge account button, avatar and menu handling for ChangesTab."""

    def _disconnect_avatar_loader(self, *_) -> None:
        if not getattr(self, "_avatar_loader_connected", False):
            return
        self._avatar_loader_connected = False
        try:
            get_avatar_loader().avatar_ready.disconnect(self._on_avatar_ready)
        except (RuntimeError, TypeError):
            pass

    def _update_account_btn(self) -> None:
        """Updates commit-box account button with linked forge avatar icon or fallback."""
        if not self._repo:
            self.account_btn.setIcon(QIcon())
            self.account_btn.setText("👤")
            self.account_btn.setToolTip(self.tr("Forge Account: Local / Unlinked"))
            return

        repo_path = str(self._repo.path)
        try:
            row = self._conn.execute("SELECT id FROM repos WHERE path = ?", (repo_path,)).fetchone()
            if row:
                links = forge_accounts.list_links_for_repo(self._conn, row[0])
                if links:
                    link = links[0]
                    acc = forge_accounts.get_account_full(self._conn, link.forge_account_id)
                    label = acc.label if acc else "Account"
                    avatar_url = settings.get_setting(
                        self._conn, f"account.{link.forge_account_id}.avatar_url"
                    )
                    if not avatar_url and acc:
                        self._maybe_fetch_account_avatar(acc)
                    is_dark = is_dark_theme(self)
                    pm = get_avatar_loader().get_avatar(avatar_url, label, size=24, is_dark=is_dark)
                    self.account_btn.setText("")
                    self.account_btn.setIcon(QIcon(pm))
                    self.account_btn.setIconSize(QSize(20, 20))
                    self.account_btn.setToolTip(
                        self.tr(f"Forge Account: {label} ({link.remote_name})")
                    )
                    return
        except Exception as e:
            logger.debug("Failed updating account button avatar: %s", e)

        # Unlinked fallback: resolve local Git committer identity
        committer_name, committer_email = "", ""
        if self._repo:
            try:
                from wrench.core.identity import check_identity

                committer_name, committer_email = check_identity(self._repo.path)
            except Exception as e:
                logger.debug("Failed checking committer identity: %s", e)

        if committer_name or committer_email:
            remote_urls = None
            if self._repo:
                try:
                    remote_urls = [
                        r.url
                        for r in engine.list_remotes(self._repo, db_conn=self._conn)
                        if hasattr(r, "url") and isinstance(r.url, str)
                    ]
                except Exception as exc:
                    logger.debug("Could not list remotes for avatar URLs: %s", exc)
                    remote_urls = None

            from wrench.ui.widgets.avatar import resolve_author_avatar_url

            url = resolve_author_avatar_url(
                committer_name,
                committer_email,
                remote_urls=remote_urls,
                db_conn=self._conn,
            )
            is_dark = is_dark_theme(self)
            pm = get_avatar_loader().get_avatar(
                url, committer_name or committer_email, size=24, is_dark=is_dark
            )
            self.account_btn.setText("")
            self.account_btn.setIcon(QIcon(pm))
            self.account_btn.setIconSize(QSize(20, 20))
            self.account_btn.setToolTip(
                self.tr(f"Committer: {committer_name} <{committer_email}> (Local / Unlinked)")
            )
            return

        self.account_btn.setIcon(QIcon())
        self.account_btn.setText("👤")
        self.account_btn.setToolTip(self.tr("Forge Account: Local / Unlinked"))

    def _maybe_fetch_account_avatar(self, acc: Any) -> None:
        if acc.id in self._avatar_fetch_in_progress:
            return
        self._avatar_fetch_in_progress.add(acc.id)

        def _fetch() -> str | None:
            from wrench.forge.registry import create_adapter

            adapter = create_adapter(acc)
            try:
                user = adapter.get_authenticated_user()
                return user.avatar_url
            except Exception as exc:
                logger.debug("Could not fetch authenticated forge user: %s", exc)
                return None
            finally:
                adapter.close()

        def _on_done(fetched_avatar_url: str | None) -> None:
            if not shiboken6.isValid(self):
                return
            self._avatar_fetch_in_progress.discard(acc.id)
            if fetched_avatar_url:
                try:
                    settings.set_setting(
                        self._conn, f"account.{acc.id}.avatar_url", fetched_avatar_url
                    )
                    get_avatar_loader().get_avatar(
                        fetched_avatar_url, name_or_email=acc.label, size=24
                    )
                    self._update_account_btn()
                except Exception as e:
                    logger.debug("Failed saving account avatar in changes tab: %s", e)

        run_in_background(fn=_fetch, on_finished=_on_done)

    def _build_account_menu(self) -> QMenu:
        menu = QMenu(self)

        # Check if currently linked
        link = None
        acc = None
        if self._repo:
            try:
                row = self._conn.execute(
                    "SELECT id FROM repos WHERE path = ?", (str(self._repo.path),)
                ).fetchone()
                if row:
                    links = forge_accounts.list_links_for_repo(self._conn, row[0])
                    if links:
                        link = links[0]
                        acc = forge_accounts.get_account_full(self._conn, link.forge_account_id)
            except Exception as e:
                logger.debug("Failed checking repo forge link: %s", e)

        if link and acc:
            header_text = f"{acc.label} ({acc.username or acc.provider})"
            menu.addAction(header_text).setEnabled(False)
            switch_act = menu.addAction(self.tr("Switch Forge Link…"))
            switch_act.triggered.connect(
                lambda: self.link_repo_requested.emit(str(self._repo.path))
            )
        else:
            committer_name, committer_email = "", ""
            if self._repo:
                try:
                    from wrench.core.identity import check_identity

                    committer_name, committer_email = check_identity(self._repo.path)
                except Exception as e:
                    logger.debug("Failed checking committer identity for menu: %s", e)
            if committer_name or committer_email:
                header_text = f"Committer: {committer_name} <{committer_email}>"
            else:
                header_text = self.tr("No linked forge account")
            menu.addAction(header_text).setEnabled(False)
            link_act = menu.addAction(self.tr("Link Repository to Forge Account…"))
            if self._repo:
                link_act.triggered.connect(
                    lambda: self.link_repo_requested.emit(str(self._repo.path))
                )
            else:
                link_act.setEnabled(False)

        menu.addSeparator()
        manage_act = menu.addAction(self.tr("Manage Forge Accounts…"))
        manage_act.triggered.connect(self.forge_accounts_requested.emit)
        from wrench.storage.settings_registry import get_settings_registry

        if get_settings_registry().is_enabled("credentials.multi_account_rules.enabled"):
            rules_act = menu.addAction(self.tr("Multi-Account Routing Rules…"))
            rules_act.triggered.connect(self.account_rules_requested.emit)
        return menu

    def _show_account_menu(self) -> None:
        menu = self._build_account_menu()
        menu.exec(self.account_btn.mapToGlobal(QPoint(0, self.account_btn.height())))
