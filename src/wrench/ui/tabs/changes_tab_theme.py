"""Theme and style refresh helpers for ChangesTab.

Split out of changes_tab.py (audit F-15); ChangesTab inherits this mixin.
"""

from __future__ import annotations

from wrench.ui.theme import (
    CONFLICT_BANNER_STYLES,
    FORGE_LINK_STYLES,
    get_banner_style,
    get_icon_button_style,
    get_primary_button_style,
    is_dark_theme,
    scaled_font_pt,
)


class _ThemeMixin:
    """Theme and style refresh helpers for ChangesTab."""

    def _update_repo_combo_theme(self) -> None:
        """Updates repo combo styling based on active theme."""
        if not hasattr(self, "repo_combo"):
            return
        self.repo_combo.setStyleSheet(
            f"QComboBox {{ border: none; font-weight: bold; font-size: {scaled_font_pt(2)}pt; "
            "padding: 4px; background: transparent; color: palette(window-text); } "
            "QComboBox:hover { background-color: rgba(128, 128, 128, 0.1); "
            "border-radius: 3px; } "
            "QComboBox::drop-down { border: none; width: 16px; } "
            "QComboBox QAbstractItemView { "
            "background-color: palette(base); color: palette(text); "
            "selection-background-color: palette(highlight); "
            "selection-color: palette(highlighted-text); "
            "border: 1px solid rgba(128, 128, 128, 0.25); border-radius: 4px; padding: 2px; }"
        )

    def _update_commit_btn_theme(self) -> None:
        """Updates commit button styling based on active theme."""
        if not hasattr(self, "commit_btn"):
            return
        is_dark = is_dark_theme(self)
        self.commit_btn.setStyleSheet(get_primary_button_style(is_dark))

    def _update_conflict_banner_theme(self) -> None:
        """Updates the conflict banner styling according to current theme."""
        if not hasattr(self, "conflict_banner") or not hasattr(self, "conflict_label"):
            return
        is_dark = is_dark_theme(self)
        mode_key = "dark" if is_dark else "light"
        styles = CONFLICT_BANNER_STYLES[mode_key]
        self.conflict_banner.setStyleSheet(f"QFrame {{ {styles['frame']} }}")
        self.conflict_label.setStyleSheet(styles["label"])

    def _update_forge_link_banner_theme(self) -> None:
        """Updates the forge link banner styling according to current theme."""
        if not hasattr(self, "forge_link_banner") or not hasattr(self, "forge_link_label"):
            return
        is_dark = is_dark_theme(self)
        styles = FORGE_LINK_STYLES["dark" if is_dark else "light"]
        self.forge_link_banner.setStyleSheet(f"QFrame {{ {styles['frame']} }}")
        self.forge_link_label.setStyleSheet(styles["label"])

    def _update_tool_buttons_theme(self) -> None:
        """Updates forge and account icon buttons using active Catppuccin theme tokens."""
        is_dark = is_dark_theme(self)
        if hasattr(self, "forge_btn"):
            self.forge_btn.setStyleSheet(get_icon_button_style(is_dark, rounded=False))
        if hasattr(self, "account_btn"):
            self.account_btn.setStyleSheet(get_icon_button_style(is_dark, rounded=True))

    def _update_large_list_notice_theme(self) -> None:
        """Updates compact-mode notice banner using theme banner tokens."""
        if not hasattr(self, "large_list_notice_label"):
            return
        is_dark = is_dark_theme(self)
        style = get_banner_style("info", is_dark)
        self.large_list_notice_label.setStyleSheet(
            f"QLabel {{ background-color: {style['bg']}; color: {style['fg']}; "
            f"border: 1px solid {style['border']}; border-radius: 4px; "
            f"padding: 3px 6px; font-size: {scaled_font_pt(-1, minimum=8)}pt; }}"
        )
