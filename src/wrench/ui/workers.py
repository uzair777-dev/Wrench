"""Background worker for long-running git operations (§4.8).

All blocking git and network operations initiated by the UI run in a background daemon thread.
Callbacks are dispatched to the Qt main GUI thread via a queued QObject dispatcher to ensure
complete thread safety with GUI widgets without secondary Qt event loops or Shiboken deadlocks.
"""

import inspect
import itertools
import logging
import threading
import time
from collections.abc import Callable
from typing import Any

import shiboken6
from PySide6.QtCore import QCoreApplication, QObject, Qt, Signal, Slot

from wrench.core.detailed_telemetry import emit_telemetry, is_detailed_telemetry_active
from wrench.core.models import ProgressEvent
from wrench.core.security_sanitizer import redact_secrets

logger = logging.getLogger(__name__)

_activity_log: Any = None
_WORKER_ID_COUNTER = itertools.count(1)


def _caller_location() -> str:
    try:
        frame = inspect.currentframe()
        if frame is None:
            return "?"
        caller = frame.f_back.f_back if frame.f_back else frame
        if caller is None:
            return "?"
        return f"{caller.f_code.co_filename}:{caller.f_lineno}"
    except Exception as exc:
        logger.debug("Could not inspect telemetry caller location: %s", exc)
        return "?"


def set_activity_log(log: Any) -> None:
    """Register the global activity log model for background workers."""
    global _activity_log
    _activity_log = log


def clear_activity_log(expected_log: Any = None) -> None:
    """Clear the global activity log reference if it matches expected_log (or unconditionally)."""
    global _activity_log
    if expected_log is None or _activity_log is expected_log:
        _activity_log = None


def _post_activity(text: str, level: str = "info") -> None:
    """Post an activity message safely to the activity log via the Qt dispatcher."""
    if _activity_log is not None:
        dispatcher = _get_dispatcher()
        dispatcher.dispatch_activity.emit(text, level)


class _Dispatcher(QObject):
    """Dispatches worker results to the GUI main thread."""

    dispatch_finished = Signal(object, object)
    dispatch_failed = Signal(object, object)
    dispatch_progress = Signal(object, object)
    dispatch_activity = Signal(str, str)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.dispatch_finished.connect(self._handle_finished, Qt.ConnectionType.QueuedConnection)
        self.dispatch_failed.connect(self._handle_failed, Qt.ConnectionType.QueuedConnection)
        self.dispatch_progress.connect(self._handle_progress, Qt.ConnectionType.QueuedConnection)
        self.dispatch_activity.connect(self._handle_activity, Qt.ConnectionType.QueuedConnection)

    @Slot(object, object)
    def _handle_finished(self, callback: Callable[[Any], None] | None, result: Any) -> None:
        if callback:
            try:
                callback(result)
            except Exception as e:
                logger.exception("Error in background worker on_finished callback: %s", e)

    @Slot(object, object)
    def _handle_failed(self, callback: Callable[[Exception], None] | None, exc: Exception) -> None:
        if callback:
            try:
                callback(exc)
            except Exception as e:
                logger.exception("Error in background worker on_failed callback: %s", e)

    @Slot(object, object)
    def _handle_progress(self, callback: Callable[..., None] | None, payload: object) -> None:
        if not callback:
            return
        try:
            accepts_event = getattr(callback, "_accepts_progress_event", False)
            if accepts_event:
                callback(payload)
                return
            if isinstance(payload, ProgressEvent):
                if payload.overall_percent >= 0:
                    callback(payload.overall_percent)
            elif isinstance(payload, (int, float)):
                callback(int(payload))
        except Exception as e:
            logger.exception("Error in background worker on_progress callback: %s", e)

    @Slot(str, str)
    def _handle_activity(self, text: str, level: str) -> None:
        if _activity_log is not None:
            if isinstance(_activity_log, QObject) and not shiboken6.isValid(_activity_log):
                return
            try:
                _activity_log.post(text, level)
            except Exception as e:
                logger.exception("Error posting to activity log: %s", e)


_dispatcher: _Dispatcher | None = None


def _get_dispatcher() -> _Dispatcher:
    global _dispatcher
    # Parent to QCoreApplication on his GUI thread; spawning this on a worker binds Qt
    # affinity there and silently strands every widget callback off the main loop.
    if _dispatcher is None or not shiboken6.isValid(_dispatcher):
        app = QCoreApplication.instance()
        _dispatcher = _Dispatcher(parent=app)
    return _dispatcher


class GitOperationWorker(QObject):
    """Worker object maintaining backward compatibility for direct callers/tests."""

    finished = Signal(object)
    failed = Signal(Exception)
    progress = Signal(int)

    def __init__(
        self,
        fn: Callable[..., Any],
        *args: Any,
        cancel_event: threading.Event | None = None,
        **kwargs: Any,
    ):
        super().__init__()
        self._fn = fn
        self._args = args
        self._kwargs = kwargs
        self.cancel_event = cancel_event

    def run(self) -> None:
        try:
            kw = dict(self._kwargs)
            if hasattr(self._fn, "__code__"):
                varnames = self._fn.__code__.co_varnames
                if "progress_cb" in varnames and "progress_cb" not in kw:

                    def _adapt(*args: Any) -> None:
                        if args and isinstance(args[0], ProgressEvent):
                            ev = args[0]
                            self.progress.emit(max(0, ev.overall_percent))
                        elif args:
                            self.progress.emit(int(args[0]))

                    kw["progress_cb"] = _adapt
                if (
                    "cancel_event" in varnames
                    and "cancel_event" not in kw
                    and self.cancel_event is not None
                ):
                    kw["cancel_event"] = self.cancel_event
            result = self._fn(*self._args, **kw)
            self.finished.emit(result)
        except Exception as e:
            self.failed.emit(e)


class WorkerThread(threading.Thread):
    """Background worker thread providing QThread compatibility methods."""

    # Plain Python threading.Thread instead of QThread — secondary Qt event loops and
    # Shiboken exit deadlocks have broken too many nights to mess with QThread here.

    def __init__(
        self,
        fn: Callable[..., Any],
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        op_name: str = "",
        on_finished: Callable[[Any], None] | None = None,
        on_failed: Callable[[Exception], None] | None = None,
        on_progress: Callable[[int], None] | None = None,
        cancel_event: threading.Event | None = None,
        worker_id: int | None = None,
        scheduled_at: float | None = None,
    ):
        super().__init__(daemon=True)
        self._fn = fn
        self._args = args
        self._kwargs = kwargs
        self._op_name = op_name
        self.on_finished = on_finished
        self.on_failed = on_failed
        self.on_progress = on_progress
        self.cancel_event = cancel_event
        self.worker: GitOperationWorker | None = None
        self.worker_id = worker_id if worker_id is not None else next(_WORKER_ID_COUNTER)
        self._scheduled_at = scheduled_at if scheduled_at is not None else time.monotonic()

    def run(self) -> None:
        dispatcher = _get_dispatcher()
        start_time = time.time()
        started_mono = time.monotonic()
        if is_detailed_telemetry_active():
            emit_telemetry(
                "WORKER",
                "STARTED",
                f"Worker {self.worker_id} started: {self._op_name}",
                worker_id=self.worker_id,
                op_name=self._op_name,
                queue_wait_ms=(started_mono - self._scheduled_at) * 1000,
            )
        if self._op_name:
            _post_activity(f"Started: {self._op_name}", level="info")
        try:
            kw = dict(self._kwargs)
            if hasattr(self._fn, "__code__"):
                varnames = self._fn.__code__.co_varnames
                if "progress_cb" in varnames and "progress_cb" not in kw:

                    def _progress_cb(
                        pct_or_event: Any = None, stage: Any = None, raw_line: str = ""
                    ) -> None:
                        # Legacy callers throw bare (pct, stage) ints while new parsers send the
                        # whole ProgressEvent. Normalize both here before I lose my mind chasing
                        # which side of the wire dropped a field.
                        if isinstance(pct_or_event, ProgressEvent):
                            event = pct_or_event
                        elif isinstance(pct_or_event, (int, float)):
                            pct_val = int(pct_or_event)
                            event = ProgressEvent(
                                overall_percent=pct_val,
                                phase_percent=max(0, min(100, pct_val)),
                                phase_name=str(stage or ""),
                                raw_line=str(raw_line or ""),
                                is_determinate=pct_val > 0,
                            )
                        else:
                            logger.debug("Ignoring progress payload of type %s", type(pct_or_event))
                            return
                        if is_detailed_telemetry_active():
                            emit_telemetry(
                                "WORKER",
                                "PROGRESS",
                                f"Worker {self.worker_id} progress",
                                worker_id=self.worker_id,
                                overall_percent=event.overall_percent,
                                phase_name=event.phase_name,
                            )
                        if self.on_progress:
                            dispatcher.dispatch_progress.emit(self.on_progress, event)

                    _progress_cb._accepts_progress_event = True
                    kw["progress_cb"] = _progress_cb
                if (
                    "cancel_event" in varnames
                    and "cancel_event" not in kw
                    and self.cancel_event is not None
                ):
                    kw["cancel_event"] = self.cancel_event

            result = self._fn(*self._args, **kw)
            elapsed = time.time() - start_time
            if is_detailed_telemetry_active():
                emit_telemetry(
                    "WORKER",
                    "COMPLETED",
                    f"Worker {self.worker_id} completed: {self._op_name}",
                    worker_id=self.worker_id,
                    op_name=self._op_name,
                    elapsed_ms=elapsed * 1000,
                )
            if self._op_name:
                _post_activity(f"Finished: {self._op_name} ({elapsed:.1f}s)", level="ok")
            if self.on_finished:
                dispatcher.dispatch_finished.emit(self.on_finished, result)
        except Exception as e:
            cancelled = bool(self.cancel_event and self.cancel_event.is_set())
            if is_detailed_telemetry_active():
                emit_telemetry(
                    "WORKER",
                    "CANCELLED" if cancelled else "FAILED",
                    f"Worker {self.worker_id}: {self._op_name}",
                    worker_id=self.worker_id,
                    op_name=self._op_name,
                    exc_type=type(e).__name__,
                    exc_msg=str(e),
                )
            if self._op_name:
                _post_activity(
                    redact_secrets(f"Failed: {self._op_name} ({type(e).__name__})"),
                    level="error",
                )
            if self.on_failed:
                dispatcher.dispatch_failed.emit(self.on_failed, e)
            else:
                logger.exception("Unhandled error in background worker: %s", e)
        finally:
            _active_workers.discard(self)

    # QThread API compatibility methods
    def isRunning(self) -> bool:
        return self.is_alive()

    def wait(self, timeout: float | None = None) -> bool:
        self.join(timeout=timeout)
        return not self.is_alive()

    def quit(self) -> None:
        pass


_active_workers: set[WorkerThread] = set()


def wait_for_active_workers(timeout: float = 2.0) -> bool:
    """Wait up to ``timeout`` seconds for active background WorkerThreads to finish."""
    deadline = time.monotonic() + max(0.0, timeout)
    # Snapshot _active_workers into a list; finishing threads call discard(self) mid-loop.
    for thread in list(_active_workers):
        remaining = max(0.0, deadline - time.monotonic())
        if thread.is_alive():
            thread.join(timeout=remaining)
    return all(not t.is_alive() for t in list(_active_workers))


def run_in_background(
    fn: Callable[..., Any],
    *args: Any,
    op_name: str = "",
    on_finished: Callable[[Any], None] | None = None,
    on_failed: Callable[[Exception], None] | None = None,
    on_progress: Callable[[int], None] | None = None,
    cancel_event: threading.Event | None = None,
    **kwargs: Any,
) -> WorkerThread:
    _get_dispatcher()  # Ensure dispatcher is initialized on main thread
    worker_id = next(_WORKER_ID_COUNTER)
    scheduled_at = time.monotonic()
    if is_detailed_telemetry_active():
        fn_name = getattr(fn, "__qualname__", getattr(fn, "__name__", repr(fn)))
        emit_telemetry(
            "WORKER",
            "SCHEDULED",
            f"Worker {worker_id} scheduled: {op_name or fn_name}",
            worker_id=worker_id,
            op_name=op_name,
            fn_name=fn_name,
            caller=_caller_location(),
        )
    thread = WorkerThread(
        fn,
        args,
        kwargs,
        op_name=op_name,
        on_finished=on_finished,
        on_failed=on_failed,
        on_progress=on_progress,
        cancel_event=cancel_event,
        worker_id=worker_id,
        scheduled_at=scheduled_at,
    )
    _active_workers.add(thread)
    thread.start()
    return thread
