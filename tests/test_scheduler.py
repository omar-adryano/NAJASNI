"""Scheduler timing, handshake, pause/resume and non-overlap tests."""

from __future__ import annotations

import random
import time
import unittest

from tests.support import get_app, wait, wait_until
from spidy.core.scheduler import (
    DEFAULT_MAX_INTERVAL_SECONDS,
    DEFAULT_MIN_INTERVAL_SECONDS,
    MAX_INTERVAL_SECONDS,
    MIN_INTERVAL_SECONDS,
    NotificationScheduler,
)


class SchedulerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_app()

    def _make(self, messages=None, *, rng=None, low=0.06, high=0.25):
        pool = list(messages or [{"id": "m1", "text": "One"}, {"id": "m2", "text": "Two"}])
        requested: list[tuple[int, str]] = []
        calls: list[object] = []

        def provider(exclude_id):
            calls.append(exclude_id)
            choices = [m for m in pool if m["id"] != exclude_id] or pool
            return choices[len(calls) % len(choices)]

        scheduler = NotificationScheduler(
            provider,
            allowed_min_seconds=low,
            allowed_max_seconds=high,
            rng=rng or random.Random(42),
        )
        scheduler.notificationRequested.connect(
            lambda token, message: requested.append((token, message["id"]))
        )
        return scheduler, requested, calls

    def test_defaults_and_builtin_bounds(self) -> None:
        scheduler, requested, _calls = self._make(low=MIN_INTERVAL_SECONDS, high=MAX_INTERVAL_SECONDS)
        self.assertEqual(MIN_INTERVAL_SECONDS, 300)
        self.assertEqual(MAX_INTERVAL_SECONDS, 7200)
        self.assertEqual(scheduler.min_interval_seconds, DEFAULT_MIN_INTERVAL_SECONDS)
        self.assertEqual(scheduler.max_interval_seconds, DEFAULT_MAX_INTERVAL_SECONDS)
        self.assertFalse(scheduler.random_enabled)
        self.assertFalse(scheduler.is_enabled)
        self.assertTrue(scheduler.is_paused)
        self.assertFalse(scheduler.is_delivering)
        self.assertIsNone(scheduler.pending_token)
        self.assertIsNone(scheduler.seconds_remaining())
        self.assertIsNone(scheduler.next_notification_at())
        self.assertFalse(scheduler.timer_is_active)

        scheduler.configure(1, 99999, False)
        self.assertEqual(scheduler.min_interval_seconds, 300)
        self.assertEqual(scheduler.max_interval_seconds, 7200)
        scheduler.configure(120 * 60, 5 * 60, False)
        self.assertEqual(scheduler.min_interval_seconds, 7200)
        self.assertEqual(scheduler.max_interval_seconds, 7200)
        self.assertEqual(requested, [])

    def test_choose_delay_fixed_and_random_range(self) -> None:
        scheduler, _requested, _calls = self._make(rng=random.Random(11), low=300, high=7200)
        scheduler.configure(600, 1200, False)
        self.assertEqual(scheduler.choose_delay_seconds(), 600)
        scheduler.configure(600, 1200, True)
        samples = [scheduler.choose_delay_seconds() for _ in range(500)]
        self.assertTrue(all(600 <= value <= 1200 for value in samples))
        self.assertLess(min(samples), 680)
        self.assertGreater(max(samples), 1120)
        self.assertGreater(len(set(samples)), 100)
        # A degenerate range behaves like a fixed interval.
        scheduler.configure(900, 900, True)
        self.assertEqual(scheduler.choose_delay_seconds(), 900)

    def test_timer_is_single_shot_and_only_one_exists(self) -> None:
        scheduler, _requested, _calls = self._make(low=300, high=7200)
        from PySide6.QtCore import QTimer

        timers = scheduler.findChildren(QTimer)
        self.assertEqual(len(timers), 1)
        self.assertTrue(timers[0].isSingleShot())

    def test_minimum_five_minute_default_run_arms_expected_deadline(self) -> None:
        scheduler, _requested, _calls = self._make(low=MIN_INTERVAL_SECONDS, high=MAX_INTERVAL_SECONDS)
        scheduler.configure(300, 600, True)
        scheduler.resume()
        remaining = scheduler.seconds_remaining()
        self.assertIsNotNone(remaining)
        self.assertGreater(remaining, 295)
        self.assertLessEqual(remaining, 600)
        self.assertTrue(scheduler.timer_is_active)
        next_at = scheduler.next_notification_at()
        self.assertIsNotNone(next_at)
        self.assertGreater(next_at.timestamp(), time.time() + 250)
        scheduler.shutdown()
        self.assertFalse(scheduler.timer_is_active)

    def test_delivery_handshake_prevents_overlap_and_rearms_after_finish(self) -> None:
        scheduler, requested, _calls = self._make(low=0.08, high=0.08)
        scheduler.configure(0.08, 0.08, False)
        scheduler.resume()
        self.assertTrue(wait_until(lambda: len(requested) == 1, 1500))
        token, first_id = requested[0]
        self.assertEqual(scheduler.pending_token, token)
        self.assertTrue(scheduler.is_delivering)
        self.assertIsNone(scheduler.seconds_remaining())
        # While the widget is still on screen, no timer and no second notification.
        self.assertFalse(scheduler.timer_is_active)
        wait(180)
        self.assertEqual(len(requested), 1)
        self.assertEqual(scheduler.pending_token, token)

        # Finishing with an unknown token must not re-arm the timer.
        scheduler.notification_finished(token + 99)
        scheduler.notification_finished(None)
        self.assertEqual(scheduler.pending_token, token)
        self.assertFalse(scheduler.timer_is_active)

        scheduler.notification_finished(token)
        self.assertIsNone(scheduler.pending_token)
        self.assertTrue(scheduler.timer_is_active)
        self.assertTrue(wait_until(lambda: len(requested) == 2, 1500))
        second_token, second_id = requested[1]
        self.assertNotEqual(second_token, token)
        self.assertNotEqual(second_id, first_id)  # provider excludes previous id
        scheduler.shutdown()

    def test_delayed_finish_keeps_schedule_and_never_doubles(self) -> None:
        scheduler, requested, _calls = self._make(low=0.07, high=0.07)
        scheduler.configure(0.07, 0.07, False)
        scheduler.resume()
        self.assertTrue(wait_until(lambda: len(requested) == 1, 1500))
        wait(220)  # longer than several intervals
        self.assertEqual(len(requested), 1)
        self.assertFalse(scheduler.timer_is_active)
        scheduler.notification_finished(requested[0][0])
        # The next timer starts only after finish, so it has not fired immediately.
        wait(25)
        self.assertEqual(len(requested), 1)
        self.assertTrue(wait_until(lambda: len(requested) == 2, 1500))
        scheduler.shutdown()

    def test_pause_cancels_inflight_delivery_and_clears_timer(self) -> None:
        scheduler, requested, _calls = self._make(low=0.07, high=0.07)
        states: list[bool] = []
        scheduler.stateChanged.connect(states.append)
        scheduler.configure(0.07, 0.07, False)
        scheduler.resume()
        self.assertEqual(states, [True])
        self.assertTrue(wait_until(lambda: len(requested) == 1, 1500))
        token = requested[0][0]

        scheduler.pause()
        self.assertEqual(states, [True, False])
        self.assertTrue(scheduler.is_paused)
        self.assertIsNone(scheduler.pending_token)
        self.assertIsNone(scheduler.seconds_remaining())
        self.assertFalse(scheduler.timer_is_active)
        # Late widget-finished notification is ignored; nothing fires while paused.
        scheduler.notification_finished(token)
        wait(180)
        self.assertEqual(len(requested), 1)
        self.assertFalse(scheduler.timer_is_active)
        # Pausing again is a no-op.
        scheduler.pause()
        self.assertEqual(states, [True, False])

        scheduler.resume()
        self.assertEqual(states, [True, False, True])
        self.assertTrue(scheduler.timer_is_active)
        self.assertTrue(wait_until(lambda: len(requested) == 2, 1500))
        self.assertNotEqual(requested[1][0], token)
        scheduler.shutdown()

    def test_configure_while_delivering_applies_to_the_next_interval(self) -> None:
        scheduler, requested, _calls = self._make(low=0.05, high=0.5)
        scheduler.configure(0.06, 0.06, False)
        scheduler.resume()
        self.assertTrue(wait_until(lambda: len(requested) == 1, 1500))
        token = requested[0][0]
        scheduler.configure(0.2, 0.2, False)
        self.assertTrue(scheduler.is_delivering)
        self.assertEqual(scheduler.pending_token, token)
        self.assertFalse(scheduler.timer_is_active)
        scheduler.notification_finished(token)
        self.assertGreater(scheduler.seconds_remaining(), 0.12)
        self.assertLessEqual(scheduler.seconds_remaining(), 0.2)
        self.assertTrue(scheduler.timer_is_active)
        scheduler.shutdown()

    def test_configure_while_running_restarts_countdown(self) -> None:
        scheduler, _requested, _calls = self._make(low=1.0, high=10.0)
        scheduler.configure(5.0, 5.0, False)
        scheduler.resume()
        first_deadline = scheduler.seconds_remaining()
        scheduler.configure(3.0, 3.0, False)
        second_deadline = scheduler.seconds_remaining()
        self.assertLessEqual(first_deadline, 5.0)
        self.assertLessEqual(second_deadline, 3.0)
        self.assertGreater(second_deadline, 2.5)
        # Unchanged configuration does not restart the countdown.
        wait(80)
        before = scheduler.seconds_remaining()
        scheduler.configure(3.0, 3.0, False)
        after = scheduler.seconds_remaining()
        self.assertLessEqual(after, before + 0.001)
        scheduler.shutdown()

    def test_resume_is_idempotent(self) -> None:
        scheduler, _requested, _calls = self._make(low=5.0, high=5.0)
        states: list[bool] = []
        scheduler.stateChanged.connect(states.append)
        scheduler.resume()
        deadline = scheduler.seconds_remaining()
        wait(60)
        scheduler.resume()
        self.assertEqual(states, [True])
        self.assertLessEqual(scheduler.seconds_remaining(), deadline)
        scheduler.shutdown()

    def test_unusable_message_provider_retries_without_crashing(self) -> None:
        outcomes = iter([None, {}, {"id": ""}, {"id": "ok", "text": "Finally"}])
        calls: list[int] = []

        def provider(exclude_id):
            calls.append(1)
            return next(outcomes, {"id": "ok", "text": "Finally"})

        scheduler = NotificationScheduler(provider, allowed_min_seconds=0.05, allowed_max_seconds=0.05)
        requested: list[tuple[int, str]] = []
        scheduler.notificationRequested.connect(lambda token, m: requested.append((token, m["id"])))
        scheduler.resume()
        self.assertTrue(wait_until(lambda: len(requested) >= 1, 2000))
        self.assertEqual(len(calls), 4)
        self.assertEqual(requested[0][1], "ok")
        self.assertEqual(scheduler.last_message_id, "ok")
        scheduler.shutdown()

    def test_provider_exception_is_contained(self) -> None:
        calls = {"count": 0}

        def provider(exclude_id):
            calls["count"] += 1
            if calls["count"] == 1:
                raise RuntimeError("boom")
            return {"id": "ok", "text": "Recovered"}

        scheduler = NotificationScheduler(provider, allowed_min_seconds=0.05, allowed_max_seconds=0.05)
        requested: list[tuple[int, str]] = []
        scheduler.notificationRequested.connect(lambda token, m: requested.append((token, m["id"])))
        scheduler.resume()
        self.assertTrue(wait_until(lambda: len(requested) == 1, 1500))
        self.assertEqual(calls["count"], 2)
        self.assertEqual(requested[0][1], "ok")
        scheduler.shutdown()

    def test_shutdown_stops_everything_silently(self) -> None:
        scheduler, requested, _calls = self._make(low=0.05, high=0.05)
        states: list[bool] = []
        scheduler.stateChanged.connect(states.append)
        scheduler.configure(0.05, 0.05, False)
        scheduler.resume()
        self.assertTrue(wait_until(lambda: len(requested) == 1, 1500))
        scheduler.shutdown()
        self.assertFalse(scheduler.is_enabled)
        self.assertIsNone(scheduler.pending_token)
        self.assertFalse(scheduler.timer_is_active)
        self.assertIsNone(scheduler.seconds_remaining())
        self.assertEqual(states, [True])
        wait(130)
        self.assertEqual(len(requested), 1)


if __name__ == "__main__":
    unittest.main()
