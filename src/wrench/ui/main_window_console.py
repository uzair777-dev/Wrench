"""Activity dock, terminal drawer and console splitter handling for MainWindow.

Split out of main_window.py (audit F-15). MainWindow inherits this mixin, so every
method stays reachable as a MainWindow attribute.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import (
    Qt,
)

from wrench.core.security_sanitizer import redact_secrets

# Same logger name as main_window.py so log filtering and caplog behave identically.
logger = logging.getLogger("wrench.ui.main_window")


class _ConsoleMixin:
    """Activity dock, terminal drawer and console splitter handling for MainWindow."""

    def _on_toggle_activity_dock(self) -> None:
        """Toggle inline scrollback expansion of the activity log bar."""
        if hasattr(self, "_activity_dock"):
            self._activity_dock._toggle_expanded()

    def _sync_activity_dock_constraints(self) -> None:
        if not hasattr(self, "_activity_dock") or not hasattr(self, "console_outer_splitter"):
            return
        if self._activity_dock._expanded:
            chrome_h = self._activity_dock.expanded_chrome_height()
            self._activity_dock.setMinimumHeight(80 + chrome_h)
            self._activity_dock.setMaximumHeight(600 + chrome_h)
            self.console_outer_splitter.setHandleWidth(5)
            h = self.console_outer_splitter.handle(1)
            if h is not None:
                h.setCursor(Qt.CursorShape.SizeVerCursor)
                h.setAccessibleName(self.tr("Workspace and activity log splitter"))
        else:
            bar_h = self._activity_dock.collapsed_bar_height()
            self._activity_dock.setMinimumHeight(bar_h)
            self._activity_dock.setMaximumHeight(bar_h)
            self.console_outer_splitter.setHandleWidth(0)

    def _collapse_activity_dock_splitter(self) -> None:
        if not hasattr(self, "console_outer_splitter") or not hasattr(self, "_activity_dock"):
            return
        total_h = self.console_outer_splitter.height()
        if total_h <= 0:
            return
        bar_h = self._activity_dock.collapsed_bar_height()
        self.console_outer_splitter.setSizes([max(1, total_h - bar_h), bar_h])

    def _sync_restored_console_splitters(self) -> None:
        if not self._is_alive():
            return
        self._sync_activity_dock_constraints()
        if hasattr(self, "_activity_dock") and self._activity_dock._expanded:
            self._apply_activity_dock_splitter_height(
                self._settings_registry.get_int("ui.activity_log_height_px")
            )
        else:
            self._collapse_activity_dock_splitter()
        if hasattr(self, "terminal_drawer") and self.terminal_drawer.isVisible():
            self._apply_terminal_drawer_splitter_height(
                self._settings_registry.get_int("ui.terminal_drawer_height_px")
            )

    def _toggle_terminal_drawer(self) -> None:
        """Toggle visibility of the embedded git terminal drawer."""
        if hasattr(self, "terminal_drawer"):
            self.terminal_drawer.toggle()
            if self.terminal_drawer.isVisible():
                saved_term_h = self._settings_registry.get_int("ui.terminal_drawer_height_px")
                self._apply_terminal_drawer_splitter_height(saved_term_h)
            if hasattr(self, "context_header_bar"):
                self.context_header_bar.quick_actions.set_terminal_active(
                    self.terminal_drawer.isVisible()
                )
            self._schedule_auto_save()

    def _run_terminal_git_command(self, cmd_line: str | list[str]) -> tuple[int, str, str, float]:
        """Execute a git command in the embedded terminal drawer."""
        if not self._current_repo:
            return (1, "", self.tr("No repository open"), 0.0)
        if isinstance(cmd_line, (list, tuple)):
            args = list(cmd_line)
        else:
            args = cmd_line.strip().split()
        if not args:
            return (0, "", "", 0.0)
        code, out, err, dur = self._engine.run_git_terminal_command(
            args, repo=self._current_repo.path
        )
        if hasattr(self, "_activity_log") and self._activity_log is not None:
            cmd_summary = redact_secrets(" ".join(args[:4]))
            if len(args) > 4:
                cmd_summary = f"{cmd_summary} …"
            level = "ok" if code == 0 else "error"
            suffix = "" if code == 0 else f" (exit {code})"
            self._activity_log.post(f"git {cmd_summary}{suffix} ({dur:.0f}ms)", level=level)
        first_cmd = args[0].lower()
        if first_cmd in (
            "commit",
            "checkout",
            "switch",
            "branch",
            "merge",
            "rebase",
            "reset",
            "stash",
            "pull",
            "push",
            "cherry-pick",
            "revert",
        ):
            self._refresh_after_git_op()
        return (code, out, err, dur)
