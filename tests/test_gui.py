"""Offscreen interaction tests for the main window and drawing canvas."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("STABLEBOARD_CONFIG_DIR", str(Path(tempfile.gettempdir()) / "stableboard-gui-config"))

from PySide6.QtCore import QPoint, QPointF, QSizeF, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from stableboard import model, storage  # noqa: E402
from stableboard.app import MainWindow  # noqa: E402
from stableboard.canvas import TOOL_ERASER, TOOL_PEN, TOOL_ROAM, TOOL_SELECT  # noqa: E402


def point(widget, x: float, y: float) -> QPoint:
    return widget.world_to_screen((x, y)).toPoint()


class GuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls.touch_device = QTest.createTouchDevice()

    def setUp(self) -> None:
        self.tempdir = Path(tempfile.mkdtemp(prefix="stableboard-gui-"))
        self.addCleanup(shutil.rmtree, self.tempdir, True)
        self.win = MainWindow()
        self.win.resize(1400, 900)
        self.win.show()
        self.app.processEvents()
        self.win.canvas.fill_screen()
        self.canvas = self.win.canvas
        self.page = self.win.document.page

    def tearDown(self) -> None:
        self.win.document.dirty = False
        self.win.close()
        self.app.processEvents()

    def draw(self, points: list[tuple[float, float]]) -> None:
        first = point(self.canvas, *points[0])
        QTest.mousePress(self.canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, first)
        for x, y in points[1:]:
            QTest.mouseMove(self.canvas, point(self.canvas, x, y), 4)
        QTest.mouseRelease(
            self.canvas,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            point(self.canvas, *points[-1]),
        )
        self.app.processEvents()

    def test_tool_click_first_switches_and_second_opens_options(self) -> None:
        self.win._activate_tool("select", show_palette=False)
        QTest.mouseClick(self.win.pen_btn, Qt.MouseButton.LeftButton)
        self.app.processEvents()
        self.assertEqual(self.canvas.tool, TOOL_PEN)
        self.assertFalse(self.win.pen_palette.isVisible())

        QTest.mouseClick(self.win.pen_btn, Qt.MouseButton.LeftButton)
        self.app.processEvents()
        self.assertTrue(self.win.pen_palette.isVisible())

        QTest.mousePress(
            self.canvas,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(120, 120),
        )
        QTest.mouseRelease(
            self.canvas,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(120, 120),
        )
        self.app.processEvents()
        self.assertFalse(self.win.pen_palette.isVisible())

    def test_clear_button_returns_to_pen_and_hides_menu(self) -> None:
        self.draw([(900, 700), (1000, 760)])
        self.win._activate_tool("eraser")
        self.assertTrue(self.win.eraser_palette.isVisible())
        QTest.mouseClick(self.win.eraser_palette.clear_btn, Qt.MouseButton.LeftButton)
        self.app.processEvents()
        self.assertEqual(len(self.page.objects), 0)
        self.assertEqual(self.canvas.tool, TOOL_PEN)
        self.assertFalse(self.win.eraser_palette.isVisible())
        self.assertFalse(self.win.pen_palette.isVisible())
        self.assertTrue(self.canvas.undo() is not None)
        self.assertEqual(len(self.page.objects), 1)

    def test_clear_page_only_current_and_undo_restores(self) -> None:
        self.draw([(900, 700), (1000, 760)])
        first_page = self.page
        first_count = len(first_page.objects)
        self.win._new_page()
        self.app.processEvents()
        second_page = self.win.document.page
        self.assertIsNot(second_page, first_page)
        self.draw([(900, 800), (1000, 860)])
        self.assertEqual(len(second_page.objects), 1)

        self.assertTrue(self.canvas.clear_page())
        self.assertEqual(len(second_page.objects), 0)
        self.assertEqual(len(first_page.objects), first_count)
        self.assertTrue(self.win.document.history.can_undo)

        self.canvas.undo()
        self.assertEqual(len(second_page.objects), 1)
        self.assertEqual(len(first_page.objects), first_count)

    def test_draw_undo_redo(self) -> None:
        self.draw([(900, 700), (1000, 760), (1100, 700), (1200, 820)])
        self.assertEqual(len(self.page.objects), 1)
        stroke = self.page.objects[0]
        self.assertEqual(stroke.kind, model.PEN)
        self.assertGreaterEqual(len(stroke.points), 3)
        self.assertTrue(self.win.document.dirty)
        self.canvas.undo()
        self.assertEqual(self.page.objects, [])
        self.canvas.redo()
        self.assertEqual(len(self.page.objects), 1)

    def test_select_copy_lock_front_delete(self) -> None:
        self.draw([(800, 650), (1000, 650), (1200, 650)])
        self.canvas.clear_selection()
        self.canvas.set_tool(TOOL_SELECT)
        QTest.mouseClick(
            self.canvas,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            point(self.canvas, 1000, 650),
        )
        self.app.processEvents()
        self.assertEqual(len(self.canvas.selection), 1)
        self.assertTrue(self.win.action_bar.isVisible())

        original = self.page.objects[0]
        self.canvas.copy_selection()
        self.assertEqual(len(self.page.objects), 2)
        duplicate = self.canvas.selection[0]
        self.assertIsNot(duplicate, original)
        self.assertNotEqual(duplicate.id, original.id)
        self.assertNotEqual(duplicate.points, original.points)
        self.assertEqual(len(duplicate.points), len(original.points))
        self.canvas.undo()
        self.assertEqual(self.page.objects, [original])
        self.canvas.redo()
        self.assertEqual(len(self.page.objects), 2)

        stroke = self.page.objects[0]
        self.canvas._set_selection([stroke])
        self.canvas.toggle_selection_lock()
        self.assertTrue(stroke.locked)
        self.canvas.toggle_selection_lock()
        self.assertFalse(stroke.locked)

        self.canvas._set_selection([stroke])
        self.canvas.bring_selection_front()
        self.assertIs(self.page.objects[-1], stroke)

        self.canvas._set_selection([stroke])
        self.canvas.delete_selection()
        self.assertEqual(len(self.page.objects), 1)
        self.canvas.undo()
        self.assertEqual(len(self.page.objects), 2)

    def test_eraser_without_ink_does_not_make_snow(self) -> None:
        self.canvas.set_tool(TOOL_ERASER)
        self.canvas._rng.random = lambda: 0.0  # type: ignore[method-assign]
        QTest.mousePress(
            self.canvas,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            point(self.canvas, 700, 600),
        )
        self.app.processEvents()
        QTest.mouseRelease(
            self.canvas,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            point(self.canvas, 700, 600),
        )
        self.app.processEvents()
        self.assertEqual(self.canvas.snow._flakes, [])

    def test_eraser_appends_eraser_and_spawns_snow(self) -> None:
        self.canvas.set_pen_style("#f2c14e", 10)
        self.draw([(800, 700), (1100, 700)])
        self.canvas.set_tool(TOOL_ERASER)
        # Make the probabilistic chalk snow deterministic for this test.
        self.canvas._rng.random = lambda: 0.0  # type: ignore[method-assign]
        QTest.mousePress(
            self.canvas,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            point(self.canvas, 900, 700),
        )
        for x in range(920, 1001, 20):
            QTest.mouseMove(self.canvas, point(self.canvas, x, 700), 5)
        QTest.mouseRelease(
            self.canvas,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            point(self.canvas, 1000, 700),
        )
        self.app.processEvents()
        self.assertEqual(len(self.page.objects), 2)
        self.assertEqual(self.page.objects[1].kind, model.ERASE)
        self.assertGreater(len(self.canvas.snow._flakes), 0)
        color = self.canvas.snow._flakes[0].color
        self.assertGreater(color[0], color[2])
        self.assertGreater(color[0], 100)
        self.canvas.set_pen_style("#ffffff", 4)

    def test_pen_cursor_is_a_small_dot(self) -> None:
        self.canvas.set_tool(TOOL_PEN)
        cursor = self.canvas.cursor()
        self.assertNotEqual(cursor.shape(), Qt.CursorShape.CrossCursor)
        self.assertLessEqual(cursor.pixmap().width(), 24)
        self.canvas.set_pen_style("#f2c14e", 4)
        image = self.canvas.cursor().pixmap().toImage()
        dot = image.pixelColor(image.width() // 2, image.height() // 2)
        self.assertGreater(dot.red(), 180)
        self.assertGreater(dot.green(), 120)
        self.assertLess(dot.blue(), 140)

    def test_pen_icon_follows_pen_color(self) -> None:
        self.win._activate_tool("pen", show_palette=False)
        self.win._pen_color_changed("#79d7c4")
        self.assertEqual(self.win.pen_btn._active_color, "#79d7c4")
        self.assertEqual(self.canvas.pen_color, "#79d7c4")

    def test_snow_falls_fast_and_vertically(self) -> None:
        self.canvas.resize(1200, 800)
        self.canvas.snow.spawn(QPointF(600, 120), 6)
        flakes = list(self.canvas.snow._flakes)
        self.assertGreaterEqual(min(f.vy for f in flakes), 400)
        self.assertLessEqual(max(abs(f.vx) for f in flakes), 4.1)
        self.assertGreaterEqual(min(f.size for f in flakes), 3.5)
        self.assertLessEqual(max(f.size for f in flakes), 7.1)
        for _ in range(90):
            self.canvas.snow._step()
        self.assertEqual(self.canvas.snow._flakes, [])
        self.assertFalse(self.canvas.snow._timer.isActive())

    def test_lock_blocks_drawing(self) -> None:
        self.win._set_locked(True)
        self.assertTrue(self.canvas.read_only)
        self.draw([(900, 700), (1000, 700)])
        self.assertEqual(self.page.objects, [])
        self.win._set_locked(False)
        self.assertFalse(self.canvas.read_only)
        self.draw([(900, 700), (1000, 700)])
        self.assertEqual(len(self.page.objects), 1)

    def test_pages_and_index(self) -> None:
        self.win._new_page()
        self.assertEqual(len(self.win.document.pages), 2)
        self.assertEqual(self.win.document.current, 1)
        self.canvas.set_tool(TOOL_PEN)
        self.draw([(850, 720), (1050, 720)])
        self.assertTrue(self.page is not self.win.document.page)
        self.win.overlay.show_overlay(self.win.document, self.win.document.current)
        self.app.processEvents()
        self.assertTrue(self.win.overlay.isVisible())
        self.assertEqual(len(self.win.overlay.panel.cards), 3)
        self.assertEqual(sum(1 for card in self.win.overlay.panel.cards if hasattr(card, "index")), 2)
        self.win.overlay.hide_overlay()
        self.win._step_page(-1)
        self.assertEqual(self.win.document.current, 0)
        self.win._step_page(1)
        self.assertEqual(self.win.document.current, 1)

    def test_save_open_and_export(self) -> None:
        self.draw([(800, 700), (1100, 800)])
        target = self.tempdir / "交互测试.sboard"
        storage.save_document(self.win.document, target)
        self.assertFalse(self.win.document.dirty)
        fresh = storage.load_document(target)
        self.assertEqual(len(fresh.page.objects), 1)

        png = self.tempdir / "export.png"
        image = self.canvas.render_page_image(fresh.page, QSizeF(800, 500))
        self.assertTrue(image.save(str(png), "PNG"))
        self.assertTrue(png.exists())
        self.assertGreater(png.stat().st_size, 1000)

    def test_roam_is_clamped_to_page_and_does_not_change_document(self) -> None:
        self.canvas.fill_screen()
        self.canvas.set_tool(TOOL_ROAM)
        before = self.win.document.page.objects[:]
        QTest.mousePress(
            self.canvas,
            Qt.MouseButton.MiddleButton,
            Qt.KeyboardModifier.NoModifier,
            point(self.canvas, 900, 700),
        )
        QTest.mouseMove(self.canvas, point(self.canvas, 100, 100), 20)
        QTest.mouseRelease(
            self.canvas,
            Qt.MouseButton.MiddleButton,
            Qt.KeyboardModifier.NoModifier,
            point(self.canvas, 100, 100),
        )
        rect = self.canvas._page_screen_rect()
        self.assertLessEqual(rect.left(), 0.0)
        self.assertLessEqual(rect.top(), 0.0)
        self.assertGreaterEqual(rect.right(), self.canvas.width())
        self.assertGreaterEqual(rect.bottom(), self.canvas.height())
        self.assertEqual(self.canvas.zoom, 1.0)
        self.assertEqual(before, self.win.document.page.objects)

    def test_fill_screen_has_no_margins_and_room_to_roam(self) -> None:
        self.canvas.fill_screen()
        rect = self.canvas._page_screen_rect()
        self.assertEqual(self.canvas.zoom, 1.0)
        self.assertLessEqual(rect.left(), 0.0)
        self.assertLessEqual(rect.top(), 0.0)
        self.assertGreaterEqual(rect.right(), self.canvas.width())
        self.assertGreaterEqual(rect.bottom(), self.canvas.height())
        self.assertGreater(self.canvas.document.width, self.canvas.width())
        self.assertGreater(self.canvas.document.height, self.canvas.height())

    def test_view_cache_avoids_redrawing_committed_strokes(self) -> None:
        for i in range(250):
            x = 120.0 + (i % 50) * 55.0
            y = 100.0 + (i // 50) * 70.0
            self.page.objects.append(
                model.Stroke(model.PEN, [(x, y), (x + 30, y + 12)], "#ffffff", 3.0)
            )
        self.canvas.fill_screen()
        self.app.processEvents()
        self.assertIsNotNone(self.canvas._ensure_view_cache())
        key = self.canvas._view_cache_key
        self.assertIsNotNone(key)
        self.canvas.set_page(self.page)
        self.canvas.fill_screen()
        self.assertIsNotNone(self.canvas._ensure_view_cache())

    def test_touch_draws_and_multi_touch_is_ignored(self) -> None:
        self.canvas.fill_screen()
        self.canvas.set_tool(TOOL_PEN)
        first = QPoint(700, 500)
        second = QPoint(800, 560)
        sequence = QTest.touchEvent(self.canvas, self.touch_device)
        sequence.press(0, first).commit()
        sequence.move(0, second).commit()
        sequence.release(0, second).commit()
        self.app.processEvents()
        self.assertEqual(len(self.page.objects), 1)

        count_before = len(self.page.objects)
        sequence = QTest.touchEvent(self.canvas, self.touch_device)
        sequence.press(0, QPoint(600, 500)).press(1, QPoint(900, 500)).commit()
        sequence.move(0, QPoint(560, 500)).move(1, QPoint(940, 500)).commit()
        sequence.release(0, QPoint(560, 500)).release(1, QPoint(940, 500)).commit()
        self.app.processEvents()
        self.assertEqual(self.canvas.zoom, 1.0)
        self.assertEqual(len(self.page.objects), count_before)


if __name__ == "__main__":
    unittest.main()
