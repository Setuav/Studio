"""Unit tests for Centralized Background Task Manager."""

from __future__ import annotations

import time
import unittest
from typing import Any

import pytest
from PySide6.QtCore import QCoreApplication

from setuav_studio.api import StudioEvents
from setuav_studio.api.api import StudioAPI
from setuav_studio.task.manager import (
    CancellationToken,
    TaskCancelledError,
    TaskHandleImpl,
    TaskManager,
    TaskPriority,
    TaskStatus,
)
from setuav_studio.ui.dialog.task_manager import TaskManagerDialog
from setuav_studio.ui.dispatch import UiThreadDispatcher
from tests._common import get_qapp


def _wait_for_task(handle: TaskHandleImpl, timeout_s: float = 3.0) -> None:
    start = time.time()
    while handle.status in (TaskStatus.PENDING, TaskStatus.RUNNING) and (
        time.time() - start < timeout_s
    ):
        QCoreApplication.processEvents()
        time.sleep(0.005)
    QCoreApplication.processEvents()


def _process_events(duration_s: float) -> None:
    end = time.time() + duration_s
    while time.time() < end:
        QCoreApplication.processEvents()
        time.sleep(0.005)
    QCoreApplication.processEvents()


class TestTaskManager(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()

    def setUp(self) -> None:
        self.api = StudioAPI()
        self.tm = self.api.tasks
        self.tm.set_dispatcher(UiThreadDispatcher())

    def tearDown(self) -> None:
        self.tm.cancel_all()
        _process_events(0.05)

    def test_task_success_execution(self) -> None:
        results = []
        progress_events = []

        def work(token: CancellationToken) -> int:
            token.report_progress(1, 2, "Step 1")
            token.report_progress(2, 2, "Step 2")
            return 42

        handle = self.tm.submit(
            name="Test Success",
            target=work,
            on_finished=lambda res: results.append(res),
            on_progress=lambda p: progress_events.append(p),
        )

        _wait_for_task(handle)

        self.assertEqual(handle.status, TaskStatus.SUCCESS)
        self.assertEqual(results, [42])
        self.assertEqual(handle.result, 42)
        self.assertGreaterEqual(len(progress_events), 2)
        self.assertEqual(progress_events[-1].current, 2)
        self.assertEqual(progress_events[-1].percentage, 100.0)
        self.assertIsNotNone(handle.started_at)
        self.assertIsNotNone(handle.completed_at)
        self.assertGreaterEqual(handle.duration_seconds, 0.0)

    def test_task_error_handling(self) -> None:
        errors = []

        def failing_work(token: CancellationToken) -> None:
            raise ValueError("Computation blew up")

        handle = self.tm.submit(
            name="Test Failure",
            target=failing_work,
            on_error=lambda err: errors.append(err),
        )

        _wait_for_task(handle)

        self.assertEqual(handle.status, TaskStatus.ERROR)
        self.assertEqual(len(errors), 1)
        self.assertIsInstance(errors[0], ValueError)
        self.assertEqual(str(errors[0]), "Computation blew up")
        self.assertIsInstance(handle.error, ValueError)

    def test_task_cancellation_during_run(self) -> None:
        cancelled_called = []

        def long_loop(token: CancellationToken) -> int:
            count = 0
            for _ in range(500):
                if token.is_cancelled:
                    raise TaskCancelledError("Aborted")
                time.sleep(0.005)
                count += 1
            return count

        handle = self.tm.submit(
            name="Long Task",
            target=long_loop,
            on_cancelled=lambda: cancelled_called.append(True),
        )

        # Give it a couple ms to start, then cancel
        time.sleep(0.02)
        handle.cancel()
        _wait_for_task(handle)

        self.assertEqual(handle.status, TaskStatus.CANCELLED)
        self.assertEqual(cancelled_called, [True])

    def test_task_priority_and_timestamps(self) -> None:
        handle = self.tm.submit(
            name="High Priority Task",
            target=lambda token: "done",
            priority=TaskPriority.HIGH,
        )
        self.assertEqual(handle.priority, TaskPriority.HIGH)
        self.assertGreater(handle.created_at, 0)
        _wait_for_task(handle)
        self.assertEqual(handle.status, TaskStatus.SUCCESS)

    def test_task_history_and_cleanup(self) -> None:
        self.tm.clear_history()
        h1 = self.tm.submit(name="Task 1", target=lambda token: 1)
        h2 = self.tm.submit(name="Task 2", target=lambda token: 2)

        _wait_for_task(h1)
        _wait_for_task(h2)

        recent = self.tm.recent_tasks()
        self.assertGreaterEqual(len(recent), 2)
        self.assertEqual(recent[0].id, h2.id)
        self.assertEqual(recent[1].id, h1.id)

        self.tm.clear_history()
        self.assertEqual(len(self.tm.recent_tasks()), 0)

    def test_max_workers_property(self) -> None:
        original = self.tm.max_workers
        self.tm.max_workers = 8
        self.assertEqual(self.tm.max_workers, 8)
        self.tm.max_workers = original

    def test_task_manager_dialog(self) -> None:
        dlg = TaskManagerDialog(self.api)
        self.assertIsNotNone(dlg)
        self.assertEqual(dlg.windowTitle(), "Task Manager")

        handle = self.tm.submit(name="Dialog Test Task", target=lambda token: 100)
        _wait_for_task(handle)
        dlg._refresh_all()

        recent = self.tm.recent_tasks()
        self.assertIn(handle.id, [h.id for h in recent])
        dlg.close()

    def test_task_manager_dialog_cancel_button_tracks_shifted_rows(self) -> None:
        import threading

        from PySide6.QtWidgets import QToolButton

        gate_first = threading.Event()
        gate_second = threading.Event()

        def wait_second(token: CancellationToken) -> None:
            while not gate_second.wait(0.02):
                token.check_cancelled()

        try:
            first = self.tm.submit(name="First Task", target=lambda _t: gate_first.wait(5.0))
            second = self.tm.submit(name="Second Task", target=wait_second)
            dlg = TaskManagerDialog(self.api)
            dlg._refresh_all()
            self.assertEqual(dlg._active_table.rowCount(), 2)

            # Finish first task so second task shifts into row 0.
            gate_first.set()
            _wait_for_task(first)
            dlg._refresh_all()
            self.assertEqual(dlg._active_table.rowCount(), 1)

            btn = dlg._active_table.cellWidget(0, 5)
            assert isinstance(btn, QToolButton)
            btn.click()
            self.assertTrue(second.is_cancelled)
            dlg.close()
        finally:
            gate_first.set()
            gate_second.set()

    def test_task_events_published_to_bus(self) -> None:
        events = []
        self.api.subscribe(
            StudioEvents.TASK_STARTED,
            lambda p: events.append(("started", p)),
        )
        self.api.subscribe(
            StudioEvents.TASK_FINISHED,
            lambda p: events.append(("finished", p)),
        )

        def simple_work(token: CancellationToken) -> str:
            return "done"

        handle = self.tm.submit(name="Event Task", target=simple_work)
        _wait_for_task(handle)

        event_names = [e[0] for e in events]
        self.assertIn("started", event_names)
        self.assertIn("finished", event_names)

    def test_completed_task_releases_callbacks(self) -> None:
        import gc
        import weakref

        class _Owner:
            def on_done(self, _res: object) -> None:
                pass

        owner = _Owner()
        ref = weakref.ref(owner)
        handle = self.tm.submit(
            name="Cleanup Test",
            target=lambda _token: 1,
            on_finished=owner.on_done,
        )
        _wait_for_task(handle)
        del owner
        gc.collect()
        self.assertIsNone(ref())

    def test_cancel_before_queued_finished_signal_transitions_to_cancelled(self) -> None:
        import threading

        finished: list[object] = []
        cancelled: list[bool] = []
        done = threading.Event()

        def fast_work(_token: CancellationToken) -> int:
            done.set()
            return 99

        handle = self.tm.submit(
            name="Cancel Race Task",
            target=fast_work,
            on_finished=finished.append,
            on_cancelled=lambda: cancelled.append(True),
        )
        # Wait until worker finishes and queues finished signal, without pumping Qt events.
        self.assertTrue(done.wait(5.0))
        self.assertTrue(self.tm.wait_for_done(5))
        # Cancel on UI thread before queued finished slot executes.
        self.assertTrue(handle.cancel())
        _wait_for_task(handle)

        self.assertEqual(handle.status, TaskStatus.CANCELLED)
        self.assertEqual(finished, [])
        self.assertEqual(cancelled, [True])

    def test_task_manager_dialog_disconnects_signals_on_delete(self) -> None:
        from PySide6.QtCore import QEvent

        dlg = TaskManagerDialog(self.api)
        dlg.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QCoreApplication.processEvents()

        handle = self.tm.submit(name="After Dialog Deleted", target=lambda _t: "ok")
        _wait_for_task(handle)
        self.assertEqual(handle.status, TaskStatus.SUCCESS)


if __name__ == "__main__":
    unittest.main()


def test_without_a_dispatcher_a_task_has_ended_when_wait_for_done_returns() -> None:
    from setuav_studio.task import TaskManager

    tm = TaskManager()
    finished: list[int] = []
    started: list[str] = []
    tm.task_started.connect(lambda task_id, _name: started.append(task_id))
    handle = tm.submit("Headless", lambda _token: 7, on_finished=finished.append)

    assert tm.wait_for_done(5)
    assert started == [handle.id]
    assert handle.status == TaskStatus.SUCCESS
    assert finished == [7]


def test_without_a_dispatcher_callbacks_run_on_the_thread_that_waits() -> None:
    """A callback may change the project, which the script's own thread works on."""
    import threading

    from setuav_studio.task import TaskManager

    tm = TaskManager()
    ran_on: list[tuple[str, int]] = []

    def note(name: str) -> None:
        ran_on.append((name, threading.get_ident()))

    first = tm.submit("first", lambda _token: 1, on_finished=lambda _result: note("first"))
    tm.submit("second", lambda _token: 2, on_finished=lambda _result: note("second"), after=first)
    assert tm._pool.wait_for_done(5)
    assert ran_on == []

    # The second starts in a callback of the first; one wait sees both through.
    assert tm.wait_for_done(5)
    assert ran_on == [("first", threading.get_ident()), ("second", threading.get_ident())]


def test_without_a_dispatcher_waiting_raises_a_callbacks_error_and_goes_on_after_it() -> None:
    from setuav_studio.task import TaskManager

    def fail(_result: object) -> None:
        raise RuntimeError("callback boom")

    tm = TaskManager()
    tm.submit("bad", lambda _token: None, on_finished=fail)
    with pytest.raises(RuntimeError, match="callback boom"):
        tm.wait_for_done(5)
    finished: list[int] = []
    tm.submit("good", lambda _token: 3, on_finished=finished.append)
    assert tm.wait_for_done(5)
    assert finished == [3]


def test_a_dispatcher_set_later_takes_the_callbacks_kept_until_then() -> None:
    from setuav_studio.task import TaskManager

    tm = TaskManager()
    finished: list[int] = []
    tm.submit("Early", lambda _token: 7, on_finished=finished.append)
    assert tm._pool.wait_for_done(5)
    calls: list[Any] = []
    tm.set_dispatcher(calls.append)
    assert finished == []
    for call in calls:
        call()
    assert finished == [7]


def test_what_a_finished_task_held_is_freed_on_the_dispatcher_thread() -> None:
    """A task's target may hold widgets, which Qt must not delete on a worker thread."""
    import gc
    import threading

    freed_on: list[int] = []

    class _Held:
        def __del__(self) -> None:
            freed_on.append(threading.get_ident())

    queued: list[object] = []
    api = StudioAPI()
    api.tasks.set_dispatcher(queued.append)
    held = _Held()
    api.tasks.submit("Holds an object", lambda _token, held=held: None)
    del held
    gc.collect()
    assert api.tasks.wait_for_done(5)

    assert freed_on == [], "the worker thread keeps nothing and frees nothing"
    while queued:
        queued.pop(0)()  # type: ignore[operator]
    assert freed_on == [threading.get_ident()]


class _Queued:
    """A dispatcher that keeps the calls until :meth:`settle` runs them here."""

    def __init__(self, api: StudioAPI) -> None:
        self.api = api
        self.calls: list[Any] = []
        api.tasks.set_dispatcher(self.calls.append)

    def settle(self) -> None:
        for _ in range(50):
            self.api.tasks.wait_for_done(5)
            while self.calls:
                self.calls.pop(0)()
            if not self.api.tasks.active_tasks:
                return


def _chain_studio() -> tuple[StudioAPI, list[str], _Queued]:
    get_qapp()
    api = StudioAPI()
    return api, [], _Queued(api)


def test_a_task_started_right_after_another_runs_beside_it() -> None:
    import threading

    for _ in range(100):
        manager = TaskManager()
        second_ran = threading.Event()
        first = manager.submit("First", lambda _token, ran=second_ran: ran.wait(5))
        manager.submit("Second", lambda _token, ran=second_ran: ran.set())
        assert manager.wait_for_done(10)
        assert first.result is True


def test_a_task_runs_after_the_one_it_waits_for() -> None:
    import threading

    api, ran, queue = _chain_studio()
    gate = threading.Event()
    first = api.tasks.submit("first", lambda _t: (gate.wait(5), ran.append("first")))
    second = api.tasks.submit("second", lambda _t: ran.append("second"), after=first)

    assert second.status == TaskStatus.PENDING
    gate.set()
    queue.settle()

    assert ran == ["first", "second"]
    assert second.status == TaskStatus.SUCCESS


def test_what_waits_for_a_failed_task_is_skipped_and_for_a_cancelled_one_cancelled() -> None:
    api, ran, queue = _chain_studio()
    called: list[str] = []

    def fail(_token: object) -> None:
        raise RuntimeError("no engine")

    failed = api.tasks.submit("build", fail)
    split = api.tasks.submit(
        "split",
        lambda _t: ran.append("split"),
        after=failed,
        on_cancelled=lambda: called.append("split"),
    )
    slice_ = api.tasks.submit("slice", lambda _t: ran.append("slice"), after=split)
    queue.settle()

    assert (failed.status, split.status, slice_.status) == (
        TaskStatus.ERROR,
        TaskStatus.SKIPPED,
        TaskStatus.SKIPPED,
    )
    assert ran == [] and called == ["split"]

    import threading

    gate = threading.Event()
    build = api.tasks.submit("build", lambda t: gate.wait(5) or t.check_cancelled())
    after = api.tasks.submit("split", lambda _t: ran.append("split"), after=build)
    api.tasks.cancel(build.id)
    gate.set()
    queue.settle()
    assert (build.status, after.status) == (TaskStatus.CANCELLED, TaskStatus.CANCELLED)

    done = api.tasks.submit("done", lambda _t: None)
    queue.settle()
    waiting = api.tasks.submit("waits", lambda _t: ran.append("ran"), after=done)
    queue.settle()
    assert waiting.status == TaskStatus.SUCCESS and ran == ["ran"], "after an ended task it runs"


def test_a_waiting_task_is_cancelled_alone_with_what_waits_for_it() -> None:
    import threading

    api, ran, queue = _chain_studio()
    gate = threading.Event()
    build = api.tasks.submit("build", lambda _t: gate.wait(5))
    split = api.tasks.submit("split", lambda _t: ran.append("split"), after=build)
    slice_ = api.tasks.submit("slice", lambda _t: ran.append("slice"), after=split)

    api.tasks.cancel(split.id)
    gate.set()
    queue.settle()

    assert (build.status, split.status, slice_.status) == (
        TaskStatus.SUCCESS,
        TaskStatus.CANCELLED,
        TaskStatus.CANCELLED,
    )
    assert ran == []


def test_submit_after_reads_predecessor_status_once_under_lock() -> None:
    """K1: submit(after=...) must not double-start when predecessor ends after releasing lock."""
    from setuav_studio.task import TaskManager

    tm = TaskManager()
    runs: list[str] = []
    reads = 0

    class _FlippingHandle:
        id = "pred"

        @property
        def status(self) -> TaskStatus:
            nonlocal reads
            reads += 1
            if reads == 1:
                return TaskStatus.RUNNING
            # Simulate predecessor finishing right after submit releases _lock.
            tm._release_waiting(self.id, TaskStatus.SUCCESS)
            return TaskStatus.SUCCESS

    pred: Any = _FlippingHandle()
    handle = tm.submit("successor", lambda _t: runs.append("ran"), after=pred)
    tm._release_waiting(pred.id, TaskStatus.SUCCESS)
    assert tm.wait_for_done(5)
    # If submit re-read status outside the lock, it would start the task twice.
    assert handle.status == TaskStatus.SUCCESS
    assert runs == ["ran"]
    assert reads == 1


def test_task_result_and_error_are_visible_before_terminal_status() -> None:
    """K1: _result / _error / _completed_at must be set before status transitions to ended."""
    from setuav_studio.task import TaskManager

    tm = TaskManager()
    observed: list[tuple[TaskStatus, Any, Any, Any]] = []

    class _WatchingHandle(TaskHandleImpl[Any]):
        @property
        def status(self) -> TaskStatus:
            return super().status

        def __setattr__(self, name: str, value: Any) -> None:
            if name == "_status" and value in (TaskStatus.SUCCESS, TaskStatus.ERROR):
                observed.append((value, self._result, self._error, self._completed_at))
            super().__setattr__(name, value)

    from setuav_studio.task.manager import _TaskCancellationToken

    ok_handle = _WatchingHandle("ok1", "ok", tm, _TaskCancellationToken("ok1", tm))
    ok_handle._status = TaskStatus.RUNNING
    tm._handles["ok1"] = ok_handle
    tm._on_task_finished("ok1", 42)

    err_handle = _WatchingHandle("err1", "err", tm, _TaskCancellationToken("err1", tm))
    err_handle._status = TaskStatus.RUNNING
    tm._handles["err1"] = err_handle
    boom = RuntimeError("boom")
    tm._on_task_error("err1", boom)

    assert observed[0][0] == TaskStatus.SUCCESS
    assert observed[0][1] == 42
    assert observed[0][3] is not None
    assert observed[1][0] == TaskStatus.ERROR
    assert observed[1][2] is boom
    assert observed[1][3] is not None


def test_callback_exception_still_releases_waiting_tasks_and_cleans_up() -> None:
    """Ö7: an exception in a task callback must not leave waiters stuck PENDING."""
    api, _ran, queue = _chain_studio()

    def bad_on_error(_exc: Exception) -> None:
        raise RuntimeError("callback boom")

    def fail(_token: CancellationToken) -> None:
        raise ValueError("work boom")

    a = api.tasks.submit("a", fail, on_error=bad_on_error)
    b = api.tasks.submit("b", lambda _t: None, after=a)
    c = api.tasks.submit(
        "c",
        lambda _t: None,
        after=a,
        on_cancelled=lambda: (_ for _ in ()).throw(RuntimeError("w1")),
    )
    d = api.tasks.submit("d", lambda _t: None, after=a)

    api.tasks.wait_for_done(5)
    errors: list[Exception] = []
    while queue.calls:
        call = queue.calls.pop(0)
        try:
            call()
        except RuntimeError as exc:
            errors.append(exc)

    assert a.status == TaskStatus.ERROR
    assert b.status == TaskStatus.SKIPPED
    assert c.status == TaskStatus.SKIPPED
    assert d.status == TaskStatus.SKIPPED
    assert api.tasks.active_tasks == ()
    assert a.id not in api.tasks._callbacks
    assert errors


def test_cancelling_waiting_task_ahead_of_queued_error_ends_as_cancelled() -> None:
    """Ö7: explicit cancel on a waiting task must end as CANCELLED even if predecessor error runs first."""
    api, ran, queue = _chain_studio()

    def fail(_token: CancellationToken) -> None:
        raise RuntimeError("upstream failed")

    a = api.tasks.submit("a", fail)
    b = api.tasks.submit("b", lambda _t: ran.append("b"), after=a)
    # Wait for A's worker to fail and enqueue _on_task_error(A) BEFORE cancelling B.
    api.tasks.wait_for_done(5)
    assert api.tasks.cancel(b.id) is True
    # B must already be removed from _waiting.
    assert all(tid != b.id for waiters in api.tasks._waiting.values() for tid, _ in waiters)
    queue.settle()

    assert a.status == TaskStatus.ERROR
    assert b.status == TaskStatus.CANCELLED
    assert ran == []


def test_task_manager_dialog_shows_waiting_and_skipped_details() -> None:
    api, _ran, queue = _chain_studio()
    dlg = TaskManagerDialog(api)

    def fail(_token: CancellationToken) -> None:
        raise RuntimeError("boom")

    a = api.tasks.submit("a", fail)
    b = api.tasks.submit("b", lambda _t: None, after=a)
    dlg._refresh_all()
    active_steps: dict[str, str] = {}
    for row in range(dlg._active_table.rowCount()):
        name_item = dlg._active_table.item(row, 0)
        step_item = dlg._active_table.item(row, 2)
        if name_item is not None and step_item is not None:
            active_steps[name_item.text()] = step_item.text()
    assert active_steps["b"] == "Waiting…"

    queue.settle()
    assert b.status == TaskStatus.SKIPPED
    dlg._refresh_all()
    history_details: dict[str, str] = {}
    for row in range(dlg._history_table.rowCount()):
        name_item = dlg._history_table.item(row, 1)
        detail_item = dlg._history_table.item(row, 4)
        if name_item is not None and detail_item is not None:
            history_details[name_item.text()] = detail_item.text()
    assert history_details["b"] == "Skipped"
    dlg.deleteLater()
