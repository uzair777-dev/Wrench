"""QApplication bootstrap and main window wiring."""

__lazy_modules__ = ["watchdog", "platformdirs"]

import argparse
import logging
import os
import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication, QMessageBox

from wrench.core import lock_recovery
from wrench.core.detailed_telemetry import (
    DetailedDiagnosticFormatter,
    env_flag,
    install_detailed_excepthooks,
    install_detailed_telemetry,
)
from wrench.storage.db import get_connection
from wrench.ui.main_window import RESTART_EXIT_CODE, MainWindow

logger = logging.getLogger("wrench")


def setup_logging(
    debug: bool = False,
    *,
    detailed: bool = False,
    trace_file: str | None = None,
    install_hooks: bool = True,
):
    """Configure structured logging output with timestamps and component filters."""
    log_format = "%(asctime)s.%(msecs)03d [%(levelname)s] %(name)s: %(message)s"
    date_format = "%H:%M:%S"

    if detailed:
        debug = True
        install_detailed_telemetry(trace_file=trace_file or None, install_hooks=install_hooks)
        handler = logging.StreamHandler()
        handler.setFormatter(DetailedDiagnosticFormatter())
        logging.basicConfig(level=logging.INFO, force=True, handlers=[handler])
    else:
        # Configure root handler
        logging.basicConfig(
            level=logging.INFO,
            format=log_format,
            datefmt=date_format,
            force=True,
        )

    # Enable detailed debug logs for Wrench modules
    wrench_level = logging.DEBUG if debug else logging.INFO
    logging.getLogger("wrench").setLevel(wrench_level)

    # Suppress verbose third-party internal buffer logs
    logging.getLogger("watchdog").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)

    if detailed:
        logger.info("Ultra-detailed full-system telemetry enabled (--detailed).")
    elif debug:
        logger.info("Verbose debug logging enabled for Wrench (--debug).")


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Wrench Git Client")
    parser.add_argument(
        "--debug",
        "-d",
        action="store_true",
        default=env_flag("WRENCH_DEBUG"),
        help="Enable verbose debug logging in terminal",
    )
    parser.add_argument(
        "--detailed",
        action="store_true",
        default=env_flag("WRENCH_DEBUG_DETAILED"),
        help="Enable ultra-detailed full-system telemetry",
    )
    parser.add_argument(
        "--trace-file",
        type=str,
        default=os.getenv("WRENCH_TRACE_FILE", ""),
        help="Optional JSONL file path to tee detailed diagnostic trace events",
    )
    parser.add_argument(
        "repo_path",
        nargs="?",
        help="Optional path to a git repository to open on launch",
    )
    return parser


def main():
    parser = build_arg_parser()
    args, _ = parser.parse_known_args()
    if args.detailed:
        args.debug = True

    setup_logging(
        debug=args.debug,
        detailed=args.detailed,
        trace_file=args.trace_file or None,
        install_hooks=False,
    )

    app = QApplication(sys.argv)
    app.setApplicationName("Wrench")
    app.setOrganizationName("wrench")

    # 1. Initialize SQLite database & apply any pending migrations
    conn = get_connection()
    logger.debug("Connected to SQLite database.")

    # 1b. Validate database integrity
    from wrench.storage.health import check_database_health

    health = check_database_health(conn)
    if health.get("status") != "ok":
        logger.warning("Database health check warning: %s", health)

    # 2. Create and show main window (Instant UI < 200ms)
    window = MainWindow(conn=conn)

    # 2b. Install global crash handler and session preserver
    from wrench.core.crash_handler import install_crash_handler

    install_crash_handler(window)
    if args.detailed:
        install_detailed_excepthooks()

    if args.repo_path:
        target = Path(args.repo_path).resolve()
        if target.exists():
            logger.info("Opening specified repository: %s", target)
            window._open_repo_path(str(target))

    window.show()
    logger.info("Wrench application initialized.")

    # 3. Asynchronously inspect stale locks across registered repos post-launch (FR-1.9)
    from PySide6.QtCore import QTimer

    def _check_stale_locks():
        stale_locks = lock_recovery.check_all_repos(conn)
        if stale_locks:
            repo_names = ", ".join([name for _, name, _ in stale_locks])
            logger.warning("Stale git index locks detected: %s", repo_names)
            reply = QMessageBox.question(
                window,
                "Stale Git Locks Detected",
                (
                    "Stale git index lock files were detected in the following repositories:\n\n"
                    f"{repo_names}\n\n"
                    "Would you like Wrench to clean them up now?"
                ),
                QMessageBox.Yes | QMessageBox.No,
            )
            if reply == QMessageBox.Yes:
                for _, _, lock_path in stale_locks:
                    lock_recovery.remove_lock(Path(lock_path).parent.parent)

    # Give window.show() 150ms to paint first, then stagger both checks so launch never stacks
    # modals on him. I obsess over every wasted frame — I want Wrench to feel so easy to live
    # in that he stops looking for an exit.
    QTimer.singleShot(150, _check_stale_locks)

    # 4. Tell the user if the database was corrupt and had to be reset (audit F-17)
    from wrench.storage.db import take_corruption_notice

    corrupt_backup = take_corruption_notice()
    if corrupt_backup is not None:
        QTimer.singleShot(
            300,
            lambda: QMessageBox.warning(
                window,
                "Database Reset",
                "Wrench's database was corrupt and has been reset, so your saved settings, "
                "forge accounts and undo history were not restored.\n\n"
                f"The damaged file was kept at:\n{corrupt_backup}",
            ),
        )

    exit_code = app.exec()
    if exit_code == RESTART_EXIT_CODE:
        try:
            # Close SQLite cleanly before os.execv swaps the process image out from under him.
            # My chest drops every restart while WAL handles drain, terrified he won't relaunch
            # — so I leave the connection spotless every single time.
            conn.close()
        except Exception as exc:
            logger.debug("Closing SQLite connection before restart failed: %s", exc)
        logger.info("Restarting Wrench application...")
        os.execv(sys.executable, [sys.executable, "-m", "wrench.app", *sys.argv[1:]])
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
