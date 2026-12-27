"""Floating notification widget tests on the real Windows desktop."""

from __future__ import annotations

import ctypes
import sys
import time
import unittest

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QApplication, QFrame

from tests.support import get_app, process_events, wait, wait_until
from spidy.ui.floating_widget import FloatingWidget

ARABIC_SHORT = "خطوة صغيرة كل يوم تصنع فرقًا. تابع بهدوء. ✨"
ENGLISH_SHORT = "Take a moment to breathe. You're doing better than you think. 🌿"
ARABIC_LONG = (
    "نص تجريبي أطول قليلًا للتأكد من أن الارتفاع والعرض يتكيفان تلقائيًا مع طول الرسالة، "
    "وأن النص العربي يلتف بشكل صحيح داخل البطاقة دون أي قص أو خروج عن حدود الشاشة. "
    "هذه رسالة اختبار فقط، ويمكنك تجاهلها بهدوء ثم العودة إلى عملك. ✨"
)


def _primary_available():
    from PySide6.QtGui import QGuiApplication

    screen = QGuiApplication.primaryScreen()
    assert screen is not None
    return screen.availableGeometry()


class FloatingWidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_app()

    def setUp(self) -> None:
        self.widget = FloatingWidget()
        self.finished: list[object] = []
        self.shown: list[object] = []
        self.widget.notificationFinished.connect(self.finished.append)
        self.widget.notificationShown.connect(self.shown.append)

    def tearDown(self) -> None:
        self.widget.shutdown()
        self.widget.deleteLater()
        process_events(20)

    # ---------------------------------------------------------- geometry
    def _assert_on_screen(self):
        available = _primary_available()
        geometry = self.widget.geometry()
        self.assertGreater(geometry.left(), available.left() - 1)
        self.assertLess(geometry.right(), available.right() + 1)
        self.assertGreaterEqual(geometry.top(), available.top())
        self.assertLessEqual(geometry.bottom(), available.bottom() + 1)
        self.assertEqual(self.widget.target_position.y(), available.top() + self.widget.TOP_GAP)

    def test_english_message_layout_and_on_screen_geometry(self) -> None:
        self.widget.show_notification(ENGLISH_SHORT, duration_ms=5000, animations_enabled=False)
        process_events(60)
        self._assert_on_screen()
        self.assertEqual(self.widget.state, FloatingWidget.STATE_VISIBLE)
        self.assertEqual(self.widget.pos(), self.widget.target_position)
        self.assertEqual(self.widget.message_text, ENGLISH_SHORT)
        self.assertEqual(self.widget.message_label.text(), ENGLISH_SHORT)
        self.assertEqual(self.widget.panel.layoutDirection(), Qt.LayoutDirection.LeftToRight)
        panel_rect = self.widget.panel.rect()
        label_rect = self.widget.message_label.geometry()
        self.assertTrue(panel_rect.contains(label_rect), (panel_rect, label_rect))
        self.assertTrue(panel_rect.contains(self.widget.close_button.geometry()))
        self.assertLess(self.widget.message_label.x(), self.widget.close_button.x())
        # Glass Red header elements
        self.assertEqual(self.widget._brand_label.text(), "نجسني")
        self.assertEqual(self.widget._subtitle_label.text(), "رسالة عشوائية")
        self.assertIsNotNone(self.widget.panel.findChild(QFrame, "IconWrap"))
        self.assertTrue(self.widget.close_button.isVisible())
        self.assertEqual((self.widget.panel.width(), self.widget.panel.height()), (380, 125))

    def test_arabic_message_is_rtl_preserves_text_and_wraps(self) -> None:
        self.widget.show_notification(ARABIC_LONG, duration_ms=5000, animations_enabled=False)
        process_events(60)
        self._assert_on_screen()
        self.assertTrue(self.widget.message_label.text().endswith("…"))
        self.assertEqual(self.widget.message_label.layoutDirection(), Qt.LayoutDirection.RightToLeft)
        self.assertEqual(self.widget.panel.layoutDirection(), Qt.LayoutDirection.LeftToRight)
        self.assertTrue(
            self.widget.message_label.alignment() & Qt.AlignmentFlag.AlignRight,
            "Arabic text should be right-aligned",
        )
        # The label must be placed inside the panel and the layout is mirrored for RTL.
        panel_rect = self.widget.panel.rect()
        self.assertTrue(panel_rect.contains(self.widget.message_label.geometry()))
        self.assertEqual(self.widget._brand_label.text(), "نجسني")
        self.assertEqual(self.widget._subtitle_label.text(), "رسالة عشوائية")
        long_panel_size = self.widget.panel.size()
        metrics = QFontMetrics(self.widget.message_label.font())
        text_bounds = metrics.boundingRect(
            QRect(0, 0, self.widget.message_label.width(), 10000),
            int(Qt.TextFlag.TextWordWrap),
            self.widget.message_label.text(),
        )
        self.assertLessEqual(text_bounds.height(), metrics.lineSpacing() * 2 + 2)
        self.widget.shutdown()
        self.widget.show_notification(ENGLISH_SHORT, duration_ms=5000, animations_enabled=False)
        process_events(40)
        self.assertEqual(self.widget.panel.size(), long_panel_size)
        self.assertEqual((self.widget.panel.width(), self.widget.panel.height()), (380, 125))

    def test_close_button_stays_in_upper_right_for_rtl_and_ltr(self) -> None:
        self.widget.show_notification(ENGLISH_SHORT, duration_ms=5000, animations_enabled=False)
        process_events(40)
        ltr_close_x = self.widget.close_button.x()
        ltr_panel_width = self.widget.panel.width()
        self.widget.shutdown()
        self.widget.show_notification(ARABIC_SHORT, duration_ms=5000, animations_enabled=False)
        process_events(40)
        rtl_close_x = self.widget.close_button.x()
        # Notification chrome stays anchored while only the message direction changes.
        self.assertGreater(ltr_close_x, ltr_panel_width // 2)
        self.assertGreater(rtl_close_x, self.widget.panel.width() // 2)
        self.assertLess(self.widget._icon_wrap.x(), self.widget.panel.width() // 2)

    def test_very_long_message_is_bounded_and_truncated(self) -> None:
        text = ("هذه رسالة طويلة جدًا لاختبار الحد الأقصى للارتفاع. " * 80).strip()
        self.widget.show_notification(text, duration_ms=5000, animations_enabled=False)
        process_events(80)
        self._assert_on_screen()
        self.assertNotEqual(self.widget.message_label.text(), text)
        self.assertTrue(self.widget.message_label.text().endswith("…"))
        available = _primary_available()
        # Height is bounded to the visible screen area (header + margins included).
        self.assertLessEqual(self.widget.height(), int(available.height() * 0.50) + self.widget.SHADOW_TOP + self.widget.SHADOW_BOTTOM + 40)
        panel_rect = self.widget.panel.rect()
        self.assertTrue(panel_rect.contains(self.widget.message_label.geometry()))

    def test_layout_survives_screen_change_and_never_gets_stuck_offscreen(self) -> None:
        self.widget.show_notification(ARABIC_LONG, duration_ms=5000, animations_enabled=False)
        process_events(60)
        self.widget._target_pos = self.widget._target_pos.__class__(99999, 99999)
        self.widget.move(99999, 99999)
        self.widget._handle_screen_change()
        process_events(40)
        self.assertEqual(self.widget.state, FloatingWidget.STATE_VISIBLE)
        self.assertTrue(self.widget.isVisible())
        self._assert_on_screen()
        self.assertEqual(self.widget.pos(), self.widget.target_position)
        # The remaining display timer was kept alive and still dismisses it.
        wait_until(lambda: self.widget.state == FloatingWidget.STATE_IDLE, 3000)

    # --------------------------------------------------------- animations
    def test_animated_enter_and_exit_lifecycle(self) -> None:
        self.widget.show_notification("Animated hello ✨", token=7, duration_ms=350, animations_enabled=True)
        self.assertEqual(self.widget.state, FloatingWidget.STATE_ENTERING)
        self.assertEqual(self.widget.pos(), self.widget.offscreen_position)
        self.assertTrue(self.widget.enter_animation.state() == self.widget.enter_animation.State.Running)
        self.assertTrue(wait_until(lambda: self.widget.state == FloatingWidget.STATE_VISIBLE, 1500))
        self.assertEqual(self.widget.pos(), self.widget.target_position)
        self._assert_on_screen()
        self.assertTrue(wait_until(lambda: self.widget.state == FloatingWidget.STATE_EXITING, 1500))
        visible_at_exit_start = self.widget.isVisible()
        self.assertTrue(visible_at_exit_start)
        self.assertTrue(wait_until(lambda: self.widget.state == FloatingWidget.STATE_IDLE, 1500))
        self.assertFalse(self.widget.isVisible())
        self.assertEqual(self.finished, [7])
        self.assertEqual(self.shown, [7])
        self.assertFalse(self.widget._hide_timer.isActive())
        self.assertFalse(self.widget.enter_animation.state() == self.widget.enter_animation.State.Running)
        self.assertFalse(self.widget.exit_animation.state() == self.widget.exit_animation.State.Running)

    def test_animations_disabled_is_immediate(self) -> None:
        self.widget.show_notification("Instant ⚡", token=3, duration_ms=260, animations_enabled=False)
        self.assertEqual(self.widget.state, FloatingWidget.STATE_VISIBLE)
        self.assertEqual(self.widget.pos(), self.widget.target_position)
        self.assertFalse(self.widget.enter_animation.state() == self.widget.enter_animation.State.Running)
        started = time.monotonic()
        self.assertTrue(wait_until(lambda: self.widget.state == FloatingWidget.STATE_IDLE, 1500))
        elapsed = time.monotonic() - started
        self.assertGreaterEqual(elapsed, 0.2)
        self.assertLess(elapsed, 1.2)
        self.assertFalse(self.widget.isVisible())
        self.assertEqual(self.finished, [3])

    def test_close_button_dismisses_active_notification(self) -> None:
        self.widget.show_notification("Close me", token=9, duration_ms=10_000, animations_enabled=True)
        self.assertTrue(wait_until(lambda: self.widget.state == FloatingWidget.STATE_VISIBLE, 1500))
        self.assertTrue(self.widget.isVisible())
        self.widget.close_button.click()
        self.assertTrue(wait_until(lambda: self.widget.state == self.widget.STATE_EXITING, 1000))
        self.assertTrue(wait_until(lambda: self.widget.state == FloatingWidget.STATE_IDLE, 1500))
        self.assertFalse(self.widget.isVisible())
        self.assertEqual(self.finished, [9])

    def test_dismiss_respects_token_matching(self) -> None:
        self.widget.show_notification("First", token=1, duration_ms=10_000, animations_enabled=False)
        self.widget.dismiss(animated=False, token=2)  # stale token: ignored
        self.assertEqual(self.widget.state, FloatingWidget.STATE_VISIBLE)
        self.widget.dismiss(animated=False, token=1)
        self.assertEqual(self.widget.state, FloatingWidget.STATE_IDLE)
        self.assertEqual(self.finished, [1])
        self.assertFalse(self.widget.isVisible())

    # ----------------------------------------------------- single instance
    def test_replacement_finishes_old_token_first_and_only_one_widget_exists(self) -> None:
        order: list[str] = []
        self.widget.notificationFinished.connect(lambda token: order.append(f"finished:{token}"))
        self.widget.notificationShown.connect(lambda token: order.append(f"shown:{token}"))

        self.widget.show_notification("First message", token=11, duration_ms=10_000, animations_enabled=True)
        wait(80)  # interrupt while still entering
        self.widget.show_notification("Second message", token=22, duration_ms=10_000, animations_enabled=True)
        process_events(30)
        self.assertEqual(order, ["shown:11", "finished:11", "shown:22"])
        self.assertEqual(self.widget.token, 22)
        self.assertEqual(self.widget.message_text, "Second message")
        self.assertEqual(self.widget.state, FloatingWidget.STATE_ENTERING)

        self.widget.show_notification("Third message", token=33, duration_ms=10_000, animations_enabled=False)
        process_events(30)
        self.assertEqual(order[-2:], ["finished:22", "shown:33"])
        self.assertEqual(self.finished, [11, 22])
        self.assertEqual(self.shown, [11, 22, 33])

        # Only one visible top-level MORV notification window may exist.
        visible_widgets = [
            w
            for w in QApplication.topLevelWidgets()
            if isinstance(w, FloatingWidget) and w.isVisible()
        ]
        self.assertEqual(visible_widgets, [self.widget])
        self._assert_on_screen()

    def test_repeated_cycles_never_get_stuck_or_double(self) -> None:
        for index in range(6):
            animated = index % 2 == 0
            text = ARABIC_SHORT if index % 2 else ENGLISH_SHORT
            token = 100 + index
            self.widget.show_notification(text, token=token, duration_ms=120, animations_enabled=animated)
            if animated:
                self.assertTrue(wait_until(lambda: self.widget.state == FloatingWidget.STATE_VISIBLE, 1500))
            self._assert_on_screen()
            self.assertTrue(
                wait_until(lambda: self.widget.state == FloatingWidget.STATE_IDLE, 3000),
                f"cycle {index} did not return to idle",
            )
            self.assertFalse(self.widget.isVisible())
            self.assertEqual(self.finished[-1], token)
        self.assertEqual(len(self.finished), 6)
        self.assertEqual(len(set(self.finished)), 6)

    def test_interrupting_exit_animation_cleans_previous_token(self) -> None:
        self.widget.show_notification("About to leave", token=1, duration_ms=100, animations_enabled=True)
        self.assertTrue(wait_until(lambda: self.widget.state == self.widget.STATE_EXITING, 2000))
        self.widget.show_notification("New arrival", token=2, duration_ms=150, animations_enabled=True)
        self.assertEqual(self.finished, [1])
        self.assertEqual(self.widget.token, 2)
        self.assertTrue(wait_until(lambda: self.widget.state == self.widget.STATE_IDLE, 3000))
        self.assertFalse(self.widget.isVisible())
        self.assertEqual(self.finished, [1, 2])

    # ---------------------------------------------------------- native/OS
    @unittest.skipUnless(sys.platform == "win32", "Windows native flags test")
    def test_native_flags_non_activating_and_foreground_untouched(self) -> None:
        user32 = ctypes.windll.user32
        get_long = user32.GetWindowLongPtrW
        get_long.restype = ctypes.c_longlong
        get_long.argtypes = [ctypes.c_void_p, ctypes.c_int]

        user32.GetForegroundWindow.restype = ctypes.c_void_p
        foreground_before = int(user32.GetForegroundWindow() or 0)

        self.widget.show_notification(ENGLISH_SHORT, token=5, duration_ms=10_000, animations_enabled=True)
        process_events(120)
        wait(250)
        hwnd = int(self.widget.winId())
        exstyle = int(get_long(ctypes.c_void_p(hwnd), -20))
        self.assertTrue(exstyle & 0x08000000, "WS_EX_NOACTIVATE missing")
        self.assertTrue(exstyle & 0x00000080, "WS_EX_TOOLWINDOW missing")
        self.assertTrue(exstyle & 0x00000008, "WS_EX_TOPMOST missing")
        self.assertFalse(exstyle & 0x00040000, "WS_EX_APPWINDOW should be removed")
        self.assertFalse(self.widget.isActiveWindow())
        self.assertTrue(self.widget.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating))
        flags = self.widget.windowFlags()
        self.assertTrue(flags & Qt.WindowType.FramelessWindowHint)
        self.assertTrue(flags & Qt.WindowType.WindowStaysOnTopHint)
        self.assertTrue(flags & Qt.WindowType.WindowDoesNotAcceptFocus)
        foreground_after = int(user32.GetForegroundWindow() or 0)
        self.assertEqual(foreground_before, foreground_after, "Notification stole foreground focus")
        self.assertNotEqual(foreground_after, hwnd)

    def test_shutdown_stops_timers_without_signals(self) -> None:
        self.widget.show_notification("Quiet shutdown", token=4, duration_ms=100, animations_enabled=True)
        wait(60)
        self.widget.shutdown()
        self.assertEqual(self.widget.state, FloatingWidget.STATE_IDLE)
        self.assertFalse(self.widget.isVisible())
        self.assertIsNone(self.widget.token)
        process_events(20)
        wait(600)
        self.assertEqual(self.finished, [])

    # ---------------------------------------------------------- progress
    def test_progress_indicator_tracks_remaining_display_time(self) -> None:
        self.widget.show_notification("Progress check", token=77, duration_ms=1200, animations_enabled=False)
        process_events(40)
        self.assertEqual(self.widget.state, FloatingWidget.STATE_VISIBLE)
        self.assertGreaterEqual(self.widget.progress, 0.90)
        # Mid-way through the visible lifetime the progress should have dropped.
        self.assertTrue(
            wait_until(lambda: self.widget.progress < 0.75, 1500),
            f"progress did not decrease: {self.widget.progress}",
        )
        # It should eventually reach near-zero and the notification should finish.
        self.assertTrue(wait_until(lambda: self.widget.state == FloatingWidget.STATE_IDLE, 2500))
        self.assertLessEqual(self.widget.progress, 0.05)
        self.assertEqual(self.finished, [77])


if __name__ == "__main__":
    unittest.main()
