"""Application-level tests for file actions and settings."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("STABLEBOARD_CONFIG_DIR", str(Path(tempfile.gettempdir()) / "stableboard-app-config"))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog  # noqa: E402

from stableboard import model, storage  # noqa: E402
from stableboard.app import MainWindow  # noqa: E402
from stableboard.config import AppSettings  # noqa: E402
from stableboard.widgets import SettingsDialog  # noqa: E402


class AppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.tempdir = Path(tempfile.mkdtemp(prefix="stableboard-app-"))
        self.addCleanup(shutil.rmtree, self.tempdir, True)
        self.win = MainWindow()
        self.win.resize(1200, 800)

    def tearDown(self) -> None:
        self.win.document.dirty = False
        self.win.close()
        self.app.processEvents()

    def test_uses_borderless_window_without_internal_titlebar(self) -> None:
        self.assertTrue(bool(self.win.windowFlags() & Qt.WindowType.FramelessWindowHint))
        self.assertFalse(hasattr(self.win, "titlebar"))

    def test_save_as_and_open(self) -> None:
        self.win.document.page.objects.append(
            model.Stroke(model.PEN, [(100, 100), (300, 200)], "#8fe9df", 5)
        )
        self.win.document.dirty = True
        target = self.tempdir / "板书.sboard"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(target), "StableBoard 白板 (*.sboard)")):
            self.assertTrue(self.win._save_as())
        self.assertTrue(target.exists())
        self.assertFalse(self.win.document.dirty)
        self.assertEqual(self.win.document.path, str(target))

        self.win._set_document(model.Document())
        self.assertEqual(len(self.win.document.pages[0].objects), 0)
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(target), "StableBoard 白板 (*.sboard)")):
            self.win._open()
        self.assertEqual(len(self.win.document.page.objects), 1)
        self.assertEqual(self.win.document.page.objects[0].color, "#8fe9df")
        self.assertFalse(self.win.document.dirty)
        self.assertFalse(self.win.windowTitle().endswith("*"))

    def test_export_png(self) -> None:
        self.win.document.page.objects.append(
            model.Stroke(model.PEN, [(100, 100), (300, 200)], "#ffffff", 5)
        )
        target = self.tempdir / "页面.png"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(target), "PNG 图片 (*.png)")):
            self.win._export_png()
        self.assertTrue(target.exists())
        self.assertGreater(target.stat().st_size, 1000)

    def test_settings_dialog_accepts_values(self) -> None:
        settings = AppSettings(pen_color="#8fe9df", pen_width=6, eraser_width=40, snow_enabled=True)
        dialog = SettingsDialog(self.win, settings)
        dialog._choose_color("#ff9e7a")
        dialog.pen_slider.setValue(11)
        dialog.eraser_slider.setValue(55)
        dialog.snow_toggle.setChecked(False)
        dialog.snow_speed_slider.setValue(160)
        dialog.snow_size_slider.setValue(80)
        dialog._save()
        values = dialog.values()
        self.assertEqual(values.pen_color, "#ff9e7a")
        self.assertEqual(values.pen_width, 11)
        self.assertEqual(values.eraser_width, 55)
        self.assertFalse(values.snow_enabled)
        self.assertAlmostEqual(values.snow_speed, 1.6)
        self.assertAlmostEqual(values.snow_size, 0.8)

    def test_document_replacement_resets_history(self) -> None:
        self.win.document.page.objects.append(
            model.Stroke(model.PEN, [(100, 100)], "#ffffff", 4)
        )
        self.win.document.dirty = True
        self.win.document.history.push(model.Command("test", lambda: None, lambda: None))
        self.win._set_document(model.Document())
        self.assertFalse(self.win.document.history.can_undo)
        self.assertEqual(len(self.win.document.pages), 1)

    def test_saved_file_delete_does_not_break_window(self) -> None:
        path = self.tempdir / "x.sboard"
        storage.save_document(self.win.document, path)
        self.win._update_title()
        path.unlink()
        self.win._new_document()
        self.assertFalse(self.win.document.dirty)

    def test_title_placeholder_and_state(self) -> None:
        self.assertTrue(self.win.windowTitle().endswith("— StableBoard"))
        self.assertNotIn("*", self.win.windowTitle())
        self.win.document.dirty = True
        self.win._update_title()
        self.assertTrue(self.win.windowTitle().startswith("未命名画布 *"))


if __name__ == "__main__":
    unittest.main()
