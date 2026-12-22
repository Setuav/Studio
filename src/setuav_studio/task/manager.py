"""Centralized background task manager with thread pool, progress, cancellation, priority and history."""

from __future__ import annotations

import itertools
import logging
import os
import queue
import threading
import time
import uuid
import weakref
from collections import deque
from collections.abc import Callable
from functools import partial
from typing import TYPE_CHECKING, Any, Generic, TypeVar

from ..api.events import StudioEvents
from ..signal import Signal
from .types import (
    CancellationToken,
    TaskCancelledError,
    TaskPriority,
    TaskProgress,
    TaskStatus,
)

if TYPE_CHECKING:
    from ..api.api import StudioAPI

logger = logging.getLogger(__name__)

T = TypeVar("T")


class _TaskCancellationToken(CancellationToken):
    """Concrete thread-safe cancellation token passed to running tasks."""

    def __init__(self, task_id: str, manager: TaskManager) -> None:
        self._task_id = task_id
        self._manager = manager
        self._cancel_event = threading.Event()

    @property
    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    def check_cancelled(self) -> None:
        if self.is_cancelled:
            raise TaskCancelledError(f"Task {self._task_id} cancelled.")

    def cancel(self) -> None:
        self._cancel_event.set()

    def report_progress(self, current: int, total: int, message: str = "") -> None:
        self._manager._report_task_progress(self._task_id, current, total, message)


Dispatcher = Callable[[Callable[[], None]], None]

# The statuses of a task that has ended.
_ENDED = (TaskStatus.SUCCESS, TaskStatus.CANCELLED, TaskStatus.ERROR, TaskStatus.SKIPPED)


class _WorkerPool:
    """Daemon worker threads running queued jobs, the highest priority first.

    A finished job is released through ``release``: the job holds the task's
    target and what it refers to, widgets included, which must not be
    deleted on a worker thread.
    """

    def __init__(self, max_workers: int, release: Dispatcher) -> None:
        self.max_workers = max_workers
        self._release = release
        self._queue: queue.PriorityQueue[tuple[int, int, Callable[[], None]]] = (
            queue.PriorityQueue()
        )
        self._order = itertools.count()
        self._workers = 0
        self._idle = 0
        self._unfinished = 0
        self._lock = threading.Condition()

    def start(self, job: Callable[[], None], priority: int) -> None:
        with self._lock:
            self._unfinished += 1
            self._queue.put((-priority, next(self._order), job))
            if self._queue.qsize() > self._idle and self._workers < self.max_workers:
                self._workers += 1
                threading.Thread(
                    target=self._work, name=f"setuav-task-{self._workers}", daemon=True
                ).start()

    def wait_for_done(
        self, timeout_s: float | None = None, or_until: Callable[[], bool] = lambda: False
    ) -> bool:
        """Wait until every started job has run, or until ``or_until()``, asked again at
        each :meth:`wake`; False when ``timeout_s`` passes first."""
        with self._lock:
            return self._lock.wait_for(lambda: self._unfinished == 0 or or_until(), timeout_s)

    def wake(self) -> None:
        """Have those in :meth:`wait_for_done` look again."""
        with self._lock:
            self._lock.notify_all()

    def _work(self) -> None:
        while True:
            with self._lock:
                self._idle += 1
            _, _, job = self._queue.get()
            with self._lock:
                self._idle -= 1
            try:
                job()
            finally:
                # Hand the last reference to the job over, so that whatever it
                # held is freed on the release thread rather than here.
                held = [job]
                del job
                self._release(held.clear)
                del held
                with self._lock:
                    self._unfinished -= 1
                    self._lock.notify_all()


class TaskHandleImpl(Generic[T]):
    """Concrete implementation of TaskHandle."""

    def __init__(
        self,
        task_id: str,
        name: str,
        manager: TaskManager,
        token: _TaskCancellationToken,
        priority: TaskPriority = TaskPriority.NORMAL,
    ) -> None:
        self._id = task_id
        self._name = name
        self._manager = manager
        self._token = token
        self._priority = priority
        self._status = TaskStatus.PENDING
        self._created_at = time.time()
        self._started_at: float | None = None
        self._completed_at: float | None = None
        self._progress: TaskProgress | None = None
        self._result: T | None = None
        self._error: Exception | None = None

    @property
    def id(self) -> str:
        return self._id

    @property
    def name(self) -> str:
        return self._name

    @property
    def priority(self) -> TaskPriority:
        return self._priority

    @property
    def status(self) -> TaskStatus:
        return self._status

    @property
    def is_cancelled(self) -> bool:
        return self._token.is_cancelled

    @property
    def created_at(self) -> float:
        return self._created_at

    @property
    def started_at(self) -> float | None:
        return self._started_at

    @property
    def completed_at(self) -> float | None:
        return self._completed_at

    @property
    def duration_seconds(self) -> float:
        if self._started_at is None:
            return 0.0
        end_time = self._completed_at if self._completed_at is not None else time.time()
        return max(0.0, end_time - self._started_at)

    @property
    def progress(self) -> TaskProgress | None:
        return self._progress

    @property
    def result(self) -> T | None:
        return self._result

    @property
    def error(self) -> Exception | None:
        return self._error

    def cancel(self) -> bool:
        return self._manager.cancel(self._id)


class TaskManager:
    """Central manager for executing, monitoring, and cancelling background jobs.

    Tasks run on worker threads; their callbacks, events and signals never do, so
    they may change the project. The Qt shell sets a dispatcher that runs them on
    the UI thread; without one they are kept for the thread that waits for the
    tasks, which runs them in :meth:`wait_for_done`.
    """

    def __init__(self, api: StudioAPI | None = None) -> None:
        self._api_ref = weakref.ref(api) if api is not None else None
        self._pool = _WorkerPool(os.cpu_count() or 4, lambda call: self._dispatch(call))
        self._dispatcher: Dispatcher | None = None
        # What came without a dispatcher, for wait_for_done to run.
        self._deferred: deque[Callable[[], None]] = deque()
        self.task_started = Signal()  # (task_id, name)
        self.task_progress = Signal()  # (task_id, current, total, message)
        self.task_finished = Signal()  # (task_id, result)
        self.task_cancelled = Signal()  # (task_id)
        self.task_error = Signal()  # (task_id, exception)
        self.tasks_count_changed = Signal()  # (active_task_count)
        self._handles: dict[str, TaskHandleImpl[Any]] = {}
        self._tokens: dict[str, _TaskCancellationToken] = {}
        self._callbacks: dict[str, dict[str, Any]] = {}
        self._history_order: list[str] = []
        # The tasks waiting for each task to end, with how to start each.
        self._waiting: dict[str, list[tuple[str, Callable[[], None]]]] = {}
        self._lock = threading.Lock()

    @property
    def _api(self) -> StudioAPI | None:
        return self._api_ref() if self._api_ref is not None else None

    def set_dispatcher(self, dispatch: Dispatcher) -> None:
        """Deliver task callbacks, events and signals through ``dispatch``, also those
        still kept for :meth:`wait_for_done`."""
        with self._lock:
            self._dispatcher = dispatch
            kept = list(self._deferred)
            self._deferred.clear()
        for call in kept:
            dispatch(call)

    def _dispatch(self, call: Callable[[], None]) -> None:
        with self._lock:
            dispatcher = self._dispatcher
            if dispatcher is None:
                self._deferred.append(call)
        if dispatcher is None:
            self._pool.wake()
        else:
            dispatcher(call)

    def _next_deferred(self) -> Callable[[], None] | None:
        with self._lock:
            return self._deferred.popleft() if self._deferred else None

    @property
    def max_workers(self) -> int:
        """How many tasks run at once; a change applies to the workers started after it."""
        return self._pool.max_workers

    @max_workers.setter
    def max_workers(self, count: int) -> None:
        if count > 0:
            self._pool.max_workers = count

    def wait_for_done(self, timeout_s: float | None = None) -> bool:
        """Wait until every submitted task has run; False when ``timeout_s`` passes first.

        Without a dispatcher the tasks' callbacks run here, on the calling thread, all
        of them before it returns True; the error of one is raised from here. Callbacks
        a dispatcher defers, as the Qt shell's does, may still be pending.
        """
        deadline = None if timeout_s is None else time.monotonic() + timeout_s
        while True:
            call = self._next_deferred()
            if call is not None:
                call()
            left = None if deadline is None else max(0.0, deadline - time.monotonic())
            if not self._pool.wait_for_done(left, or_until=lambda: bool(self._deferred)):
                return False
            if not self._deferred and self._pool.wait_for_done(0):
                return True
            if left == 0.0:
                return False

    @property
    def active_tasks(self) -> tuple[TaskHandleImpl[Any], ...]:
        with self._lock:
            return tuple(
                h
                for h in self._handles.values()
                if h.status in (TaskStatus.PENDING, TaskStatus.RUNNING)
            )

    def get_task(self, task_id: str) -> TaskHandleImpl[Any] | None:
        with self._lock:
            return self._handles.get(task_id)

    def recent_tasks(self, limit: int = 50) -> tuple[TaskHandleImpl[Any], ...]:
        """Return recently submitted tasks, newest first."""
        with self._lock:
            ordered_ids = list(reversed(self._history_order))
            tasks: list[TaskHandleImpl[Any]] = []
            for tid in ordered_ids:
                h = self._handles.get(tid)
                if h is not None:
                    tasks.append(h)
                if len(tasks) >= limit:
                    break
            return tuple(tasks)

    def clear_history(self) -> None:
        """Remove completed, cancelled, and errored tasks from storage."""
        with self._lock:
            removable_ids = [tid for tid, h in self._handles.items() if h.status in _ENDED]
            for tid in removable_ids:
                self._handles.pop(tid, None)
                self._tokens.pop(tid, None)
                self._callbacks.pop(tid, None)
                if tid in self._history_order:
                    self._history_order.remove(tid)

    def submit(
        self,
        name: str,
        target: Callable[[CancellationToken], T],
        *,
        priority: TaskPriority = TaskPriority.NORMAL,
        on_finished: Callable[[T], None] | None = None,
        on_error: Callable[[Exception], None] | None = None,
        on_progress: Callable[[TaskProgress], None] | None = None,
        on_cancelled: Callable[[], None] | None = None,
        on_skipped: Callable[[], None] | None = None,
        after: TaskHandleImpl[Any] | None = None,
    ) -> TaskHandleImpl[T]:
        """Submit a background callable to the centralized thread pool.

        With ``after`` it waits, pending, until that task ends: it runs when that
        one succeeded, is cancelled when that one was, and is skipped, never
        running, when that one failed or was skipped. A skipped task calls
        ``on_skipped`` when given, else ``on_cancelled``.
        """
        task_id = str(uuid.uuid4())[:8]
        token = _TaskCancellationToken(task_id, self)
        handle = TaskHandleImpl[T](task_id, name, self, token, priority)

        with self._lock:
            self._handles[task_id] = handle
            self._tokens[task_id] = token
            self._callbacks[task_id] = {
                "finished": on_finished,
                "error": on_error,
                "progress": on_progress,
                "cancelled": on_cancelled,
                "skipped": on_skipped,
            }
            self._history_order.append(task_id)

        def start() -> None:
            self._pool.start(lambda: self._run(task_id, name, target, token), priority.value)

        with self._lock:
            after_status = after.status if after is not None else None
            if after_status is None or after_status == TaskStatus.SUCCESS:
                action = "start"
                ended = None
            elif after_status not in _ENDED:
                assert after is not None
                self._waiting.setdefault(after.id, []).append((task_id, start))
                action = "wait"
                ended = None
            else:
                action = "end"
                ended = (
                    TaskStatus.CANCELLED
                    if after_status == TaskStatus.CANCELLED
                    else TaskStatus.SKIPPED
                )
        if action == "start":
            start()
        elif action == "end" and ended is not None:
            self._dispatch(lambda: self._end_unstarted(task_id, ended))
        self.tasks_count_changed.emit(len(self.active_tasks))
        return handle

    def _run(
        self,
        task_id: str,
        name: str,
        target: Callable[[CancellationToken], Any],
        token: _TaskCancellationToken,
    ) -> None:
        """Run a task on a worker thread and dispatch how it ended."""
        if token.is_cancelled:
            self._dispatch(lambda: self._on_task_cancelled(task_id))
            return
        self._dispatch(lambda: self._on_task_started(task_id))
        try:
            result = target(token)
        except TaskCancelledError:
            self._dispatch(lambda: self._on_task_cancelled(task_id))
            return
        except Exception as exc:
            if token.is_cancelled:
                self._dispatch(lambda: self._on_task_cancelled(task_id))
            else:
                logger.exception("Task '%s' (%s) failed: %s", name, task_id, exc)
                self._dispatch(partial(self._on_task_error, task_id, exc))
            return
        if token.is_cancelled:
            self._dispatch(lambda: self._on_task_cancelled(task_id))
        else:
            self._dispatch(lambda: self._on_task_finished(task_id, result))

    def cancel(self, task_id: str) -> bool:
        """Request cancellation for a task by ID; one waiting for another ends at once."""
        with self._lock:
            token = self._tokens.get(task_id)
            handle = self._handles.get(task_id)
            if token is None or handle is None:
                return False
            if handle.status in _ENDED:
                return False
            token.cancel()
            waiting = False
            for pred_id in list(self._waiting):
                waiters = self._waiting[pred_id]
                kept = [(tid, start) for tid, start in waiters if tid != task_id]
                if len(kept) != len(waiters):
                    waiting = True
                    if kept:
                        self._waiting[pred_id] = kept
                    else:
                        del self._waiting[pred_id]
        if waiting:
            self._dispatch(lambda: self._end_unstarted(task_id, TaskStatus.CANCELLED))
        return True

    def _end_unstarted(self, task_id: str, status: TaskStatus) -> None:
        """End a task that never started: cancelled or skipped."""
        with self._lock:
            for pred_id in list(self._waiting):
                waiters = self._waiting[pred_id]
                kept = [(tid, start) for tid, start in waiters if tid != task_id]
                if kept:
                    self._waiting[pred_id] = kept
                else:
                    del self._waiting[pred_id]
            handle = self._handles.get(task_id)
            cancel = status == TaskStatus.CANCELLED or (
                handle is not None and handle.status not in _ENDED and handle.is_cancelled
            )
            if cancel:
                waiters_to_release: list[tuple[str, Callable[[], None]]] = []
                cb = None
            elif handle is not None and handle.status not in _ENDED:
                handle._completed_at = time.time()
                handle._status = TaskStatus.SKIPPED
                callbacks = self._callbacks.get(task_id, {})
                cb = callbacks.get("skipped") or callbacks.get("cancelled")
                waiters_to_release = self._waiting.pop(task_id, [])
            else:
                waiters_to_release = []
                cb = None
                handle = None
        if cancel:
            self._on_task_cancelled(task_id)
            return
        if handle is None:
            self._cleanup_task(task_id)
            return
        try:
            self.task_cancelled.emit(task_id)
            self._publish_event(
                StudioEvents.TASK_CANCELLED,
                {"task_id": task_id, "name": handle.name, "skipped": True},
            )
            self.tasks_count_changed.emit(len(self.active_tasks))
            if cb is not None:
                cb()
        finally:
            try:
                self._dispatch_waiters(waiters_to_release, TaskStatus.SKIPPED)
            finally:
                self._cleanup_task(task_id)

    def _release_waiting(self, task_id: str, status: TaskStatus) -> None:
        """Start, cancel or skip the tasks waiting for ``task_id``, which ended with ``status``."""
        with self._lock:
            waiters = self._waiting.pop(task_id, [])
        self._dispatch_waiters(waiters, status)

    def _dispatch_waiters(
        self, waiters: list[tuple[str, Callable[[], None]]], status: TaskStatus
    ) -> None:
        first_error: Exception | None = None
        for waiter_id, start in waiters:
            try:
                if status == TaskStatus.SUCCESS:
                    start()
                elif status == TaskStatus.CANCELLED:
                    self._end_unstarted(waiter_id, TaskStatus.CANCELLED)
                else:
                    self._end_unstarted(waiter_id, TaskStatus.SKIPPED)
            except Exception as exc:
                if first_error is None:
                    first_error = exc
                else:
                    logger.exception("Error releasing waiting task %s", waiter_id)
        if first_error is not None:
            raise first_error

    def cancel_all(self) -> None:
        """Cancel all pending and running tasks."""
        with self._lock:
            active_ids = [
                tid
                for tid, h in self._handles.items()
                if h.status in (TaskStatus.PENDING, TaskStatus.RUNNING)
            ]
        for tid in active_ids:
            self.cancel(tid)

    def _report_task_progress(self, task_id: str, current: int, total: int, message: str) -> None:
        with self._lock:
            token = self._tokens.get(task_id)
        if token is not None and not token.is_cancelled:
            self._dispatch(lambda: self._on_task_progress(task_id, current, total, message))

    def _on_task_started(self, task_id: str) -> None:
        with self._lock:
            handle = self._handles.get(task_id)
            if handle is None or handle.status != TaskStatus.PENDING:
                return
            handle._started_at = time.time()
            handle._status = TaskStatus.RUNNING
            cancelled = handle.is_cancelled
        if cancelled:
            return
        self.task_started.emit(task_id, handle.name)
        self._publish_event(
            StudioEvents.TASK_STARTED,
            {"task_id": task_id, "name": handle.name},
        )
        self.tasks_count_changed.emit(len(self.active_tasks))

    def _on_task_progress(
        self,
        task_id: str,
        current: int,
        total: int,
        message: str,
    ) -> None:
        handle = self._handles.get(task_id)
        if handle is None or handle.status != TaskStatus.RUNNING or handle.is_cancelled:
            return
        prog = TaskProgress(current=current, total=total, message=message)
        handle._progress = prog
        self.task_progress.emit(task_id, current, total, message)
        self._publish_event(
            StudioEvents.TASK_PROGRESS,
            {
                "task_id": task_id,
                "name": handle.name,
                "current": current,
                "total": total,
                "message": message,
                "percent": prog.percentage,
            },
        )
        cb = self._callbacks.get(task_id, {}).get("progress")
        if cb is not None:
            cb(prog)

    def _on_task_finished(
        self,
        task_id: str,
        result: Any,
    ) -> None:
        with self._lock:
            handle = self._handles.get(task_id)
            if handle is None or handle.status in _ENDED:
                self._callbacks.pop(task_id, None)
                self._tokens.pop(task_id, None)
                return
            if handle.is_cancelled:
                cancel = True
                waiters: list[tuple[str, Callable[[], None]]] = []
                cb = None
            else:
                cancel = False
                handle._completed_at = time.time()
                handle._result = result
                handle._status = TaskStatus.SUCCESS
                cb = self._callbacks.get(task_id, {}).get("finished")
                waiters = self._waiting.pop(task_id, [])
        if cancel:
            self._on_task_cancelled(task_id)
            return
        try:
            self.task_finished.emit(task_id, result)
            self._publish_event(
                StudioEvents.TASK_FINISHED,
                {"task_id": task_id, "name": handle.name, "result": result},
            )
            self.tasks_count_changed.emit(len(self.active_tasks))
            if cb is not None:
                cb(result)
        finally:
            try:
                self._dispatch_waiters(waiters, TaskStatus.SUCCESS)
            finally:
                self._cleanup_task(task_id)

    def _on_task_error(
        self,
        task_id: str,
        exc: Exception,
    ) -> None:
        with self._lock:
            handle = self._handles.get(task_id)
            if handle is None or handle.status in _ENDED:
                self._callbacks.pop(task_id, None)
                self._tokens.pop(task_id, None)
                return
            if handle.is_cancelled:
                cancel = True
                waiters: list[tuple[str, Callable[[], None]]] = []
                cb = None
            else:
                cancel = False
                handle._completed_at = time.time()
                handle._error = exc
                handle._status = TaskStatus.ERROR
                cb = self._callbacks.get(task_id, {}).get("error")
                waiters = self._waiting.pop(task_id, [])
        if cancel:
            self._on_task_cancelled(task_id)
            return
        try:
            self.task_error.emit(task_id, exc)
            self._publish_event(
                StudioEvents.TASK_ERROR,
                {"task_id": task_id, "name": handle.name, "error": str(exc)},
            )
            self.tasks_count_changed.emit(len(self.active_tasks))
            if cb is not None:
                cb(exc)
        finally:
            try:
                self._dispatch_waiters(waiters, TaskStatus.ERROR)
            finally:
                self._cleanup_task(task_id)

    def _on_task_cancelled(
        self,
        task_id: str,
    ) -> None:
        with self._lock:
            handle = self._handles.get(task_id)
            if handle is None or handle.status in _ENDED:
                self._callbacks.pop(task_id, None)
                self._tokens.pop(task_id, None)
                return
            handle._completed_at = time.time()
            handle._status = TaskStatus.CANCELLED
            cb = self._callbacks.get(task_id, {}).get("cancelled")
            waiters = self._waiting.pop(task_id, [])
        try:
            self.task_cancelled.emit(task_id)
            self._publish_event(
                StudioEvents.TASK_CANCELLED,
                {"task_id": task_id, "name": handle.name},
            )
            self.tasks_count_changed.emit(len(self.active_tasks))
            if cb is not None:
                cb()
        finally:
            try:
                self._dispatch_waiters(waiters, TaskStatus.CANCELLED)
            finally:
                self._cleanup_task(task_id)

    def _cleanup_task(self, task_id: str) -> None:
        # Retain handle in history, release transient callbacks and tokens
        with self._lock:
            self._callbacks.pop(task_id, None)
            self._tokens.pop(task_id, None)

    def _publish_event(self, topic: str | StudioEvents, payload: Any) -> None:
        if self._api is not None:
            self._api.publish(str(topic), payload)


__all__ = [
    "CancellationToken",
    "TaskCancelledError",
    "TaskHandleImpl",
    "TaskManager",
    "TaskPriority",
    "TaskProgress",
    "TaskStatus",
]
