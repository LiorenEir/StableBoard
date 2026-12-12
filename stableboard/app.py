"""The StableBoard window: floating tools, pages, files and settings."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QRectF, QTimer, Qt, QUrl
from PySide6.QtGui import QAction, QColor, QCloseEvent, QDesktopServices, QIcon, QPalette, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFileDialog,
    QMenu,
    QMessageBox,
    QWidget,
)

from . import __version__, model, storage, theme
from .canvas import Canvas
from .config import AppSettings
from .singleinstance import (
    acquire_instance_lock,
    bring_existing_window,
    clear_stale_request,
    send_open_request,
    take_open_request,
)
from .updater import (
    PROJECT_URL,
    ReleaseInfo,
    UpdateCheckThread,
    is_newer,
    parse_version,
)
from .widgets import (
    ActionBar,
    Dock,
    EraserPalette,
    IconButton,
    PageIndicator,
    PageIndexOverlay,
    PenPalette,
    SettingsDialog,
    Toast,
)


class MainWindow(QWidget):
    APP_NAME = "StableBoard"

    def __init__(self) -> None:
        super().__init__()
        # A borderless fullscreen board: no OS title bar and no in-app title
        # bar. The canvas starts at the very top edge.
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.setWindowTitle(self.APP_NAME)
        self.setMinimumSize(1080, 680)
        self.resize(1440, 880)
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor(theme.BACKGROUND))
        self.setPalette(palette)
        self.setAutoFillBackground(True)

        self.settings = AppSettings.load()
        self.document = model.Document()
        self.setWindowIcon(create_application_icon())
        self._update_thread: UpdateCheckThread | None = None

        self.canvas = Canvas(self.document, self.settings, self)
        self.canvas.setGeometry(self.rect())
        self.canvas.set_pen_style(self.settings.pen_color, self.settings.pen_width)

        self._build_chrome()
        self._build_actions()
        self._connect()
        self._sync_all()

    # ------------------------------------------------------------------ chrome
    def _build_chrome(self) -> None:
        self.left_dock = Dock(self)
        self.min_btn = IconButton("minimize", "最小化", self.left_dock, tooltip="最小化窗口")
        self.menu_btn = IconButton("menu", "目录", self.left_dock, tooltip="保存、打开与设置")
        self.lock_btn = IconButton("lock", "锁定", self.left_dock, checkable=True, tooltip="锁定画布，防止误画")
        for button in (self.min_btn, self.menu_btn, self.lock_btn):
            self.left_dock.add_button(button)

        self.center_dock = Dock(self)
        self.tool_group = QButtonGroup(self)
        self.tool_group.setExclusive(True)
        self.select_btn = IconButton("select", "选择", self.center_dock, checkable=True, tooltip="选择笔画")
        self.pen_btn = IconButton("pen", "笔", self.center_dock, checkable=True, tooltip="硬笔书写 · 再次点击可调颜色与粗细")
        self.pen_btn.set_active_color(self.settings.pen_color)
        self.eraser_btn = IconButton("eraser", "橡皮", self.center_dock, checkable=True, tooltip="像素擦除 · 再次点击可调直径")
        self.roam_btn = IconButton("roam", "漫游", self.center_dock, checkable=True, icon_size=24, tooltip="移动画布")
        for index, button in enumerate((self.select_btn, self.pen_btn, self.eraser_btn, self.roam_btn)):
            self.center_dock.add_button(button)
            self.tool_group.addButton(button, index)
        self.undo_btn = IconButton("undo", "撤销", self.center_dock, tooltip="撤销上一步")
        self.redo_btn = IconButton("redo", "恢复", self.center_dock, tooltip="恢复上一步")
        self.more_btn = IconButton("more", "更多", self.center_dock, tooltip="更多操作")
        for button in (self.undo_btn, self.redo_btn, self.more_btn):
            self.center_dock.add_button(button)

        self.right_dock = Dock(self)
        self.new_btn = IconButton("plus", "新建", self.right_dock, tooltip="在当前页后新建画布")
        self.prev_btn = IconButton("chevron-left", "上一页", self.right_dock, tooltip="上一页")
        self.page_indicator = PageIndicator(self.right_dock)
        self.next_btn = IconButton("chevron-right", "下一页", self.right_dock, tooltip="下一页")
        for button in (self.new_btn, self.prev_btn, self.page_indicator, self.next_btn):
            self.right_dock.add_button(button)

        self.pen_palette = PenPalette(self)
        self.pen_palette.set_color(self.settings.pen_color)
        self.pen_palette.set_width(self.settings.pen_width)
        self.eraser_palette = EraserPalette(self)
        self.eraser_palette.set_width(self.settings.eraser_width)
        self.eraser_palette.set_snow(self.settings.snow_enabled)
        self.eraser_palette.hide()
        self.pen_palette.hide()

        self.action_bar = ActionBar(self)
        self.action_bar.hide()
        self.toast = Toast(self)
        self.overlay = PageIndexOverlay(self, self.canvas)
        self.pen_btn.setChecked(True)

    def _build_actions(self) -> None:
        self.save_action = self._make_action("save", "保存", self._save)
        self.save_as_action = self._make_action("save", "另存为…", self._save_as)
        self.open_action = self._make_action("open", "打开…", self._open)
        self.new_board_action = self._make_action("plus", "新建白板", self._new_document)
        self.new_page_action = self._make_action("plus", "新建画布", self._new_page)
        self.export_action = self._make_action("export", "导出当前页 PNG…", self._export_png)
        self.settings_action = self._make_action("settings", "设置…", self._open_settings)

        self._menu = QMenu(self)
        self._style_menu(self._menu)
        self._menu.addAction(self.new_board_action)
        self._menu.addAction(self.new_page_action)
        self._menu.addSeparator()
        self._menu.addAction(self.open_action)
        self._menu.addAction(self.save_action)
        self._menu.addAction(self.save_as_action)
        self._menu.addSeparator()
        self._menu.addAction(self.export_action)
        self._menu.addAction(self.settings_action)
        self._menu.addSeparator()
        self._menu.addAction(self._make_action("export", "检查更新…", self._check_updates))
        self._menu.addAction(self._make_action("info", "项目主页", self._open_project))
        self._menu.addAction(self._make_action("info", "关于 StableBoard", self._about))
        self._menu.addAction(self._make_action("close", "退出", self.close))

        self._more_menu = QMenu(self)
        self._style_menu(self._more_menu)
        self._more_menu.addAction(self._make_action("select", "全部选中", self._select_all))
        self._more_menu.addAction(self._make_action("fit", "回到画布中心", self._fit))
        self._more_menu.addAction(self._make_action("trash", "清空当前画布", self._clear_page))
        self._more_menu.addAction(self._make_action("index", "页面索引", self._show_index))
        self._more_menu.addSeparator()
        self._more_menu.addAction(self._make_action("lock", "锁定/解锁画布", self._toggle_lock_from_menu))
        self._more_menu.addAction(self._make_action("info", "操作说明与关于", self._about))

    def _make_action(self, icon_name: str, text: str, slot, shortcut: str | None = None) -> QAction:
        action = QAction(theme.icon(icon_name, 18, "#1c1c20", 2.0), text, self)
        action.triggered.connect(slot)
        # Touch-first UI: menu actions are not wired to keyboard shortcuts.
        return action

    @staticmethod
    def _style_menu(menu: QMenu) -> None:
        menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        menu.setWindowFlags(menu.windowFlags() | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
        menu.setStyleSheet(
            """
            QMenu {
                background: #fbfbfc;
                border: 1px solid #dedee4;
                border-radius: 12px;
                padding: 7px;
                color: #202026;
                font-family: "Microsoft YaHei UI";
                font-size: 10pt;
            }
            QMenu::item {
                background: transparent;
                border-radius: 7px;
                padding: 8px 30px 8px 10px;
                margin: 1px 2px;
            }
            QMenu::item:selected { background: #edf3ff; color: #1b5fd0; }
            QMenu::item:disabled { color: #9b9ba5; }
            QMenu::separator { height: 1px; background: #e8e8ed; margin: 5px 10px; }
            QMenu::icon { padding-left: 7px; }
            """
        )

    def _connect(self) -> None:
        self.min_btn.clicked.connect(self.showMinimized)
        self.menu_btn.clicked.connect(self._show_menu)
        self.lock_btn.clicked.connect(self._set_locked)
        self.tool_group.idClicked.connect(self._tool_clicked)
        self.undo_btn.clicked.connect(self._undo)
        self.redo_btn.clicked.connect(self._redo)
        self.more_btn.clicked.connect(self._show_more)
        self.new_btn.clicked.connect(self._new_page)
        self.prev_btn.clicked.connect(lambda: self._step_page(-1))
        self.next_btn.clicked.connect(lambda: self._step_page(1))
        self.page_indicator.clicked.connect(self._show_index)

        self.pen_palette.color_changed.connect(self._pen_color_changed)
        self.pen_palette.width_changed.connect(self._pen_width_changed)
        self.eraser_palette.width_changed.connect(self._eraser_width_changed)
        self.eraser_palette.snow_toggled.connect(self._snow_toggled)
        self.eraser_palette.clear_requested.connect(self._clear_page_quick)

        self.action_bar.copy_btn.clicked.connect(self._copy_selection)
        self.action_bar.front_btn.clicked.connect(self._front_selection)
        self.action_bar.lock_btn.clicked.connect(self._lock_selection)
        self.action_bar.delete_btn.clicked.connect(self._delete_selection)

        self.canvas.document_changed.connect(self._document_changed)
        self.canvas.selection_changed.connect(self._selection_changed)
        self.canvas.selection_geometry_changed.connect(self._position_action_bar)
        self.canvas.view_changed.connect(self._view_changed)
        self.canvas.page_changed.connect(self._page_changed)
        self.canvas.canvas_pressed.connect(self._hide_palettes)
        self.canvas.status_message.connect(lambda text: self.toast.show_message(text))

        self.overlay.page_selected.connect(self._select_page)
        self.overlay.new_page_requested.connect(self._new_page)
        self.overlay.closed.connect(self._overlay_closed)

    # ----------------------------------------------------------------- layout
    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.canvas.setGeometry(self.rect())
        self._layout_chrome()
        if self.overlay.isVisible():
            self.overlay.setGeometry(self.rect())
            self.overlay._layout_panel()

    def _layout_chrome(self) -> None:
        if not hasattr(self, "left_dock"):
            return
        self.left_dock.adjustSize()
        self.center_dock.adjustSize()
        self.right_dock.adjustSize()
        bottom = self.height() - 6
        self.left_dock.move(8, bottom - self.left_dock.height())
        self.center_dock.move((self.width() - self.center_dock.width()) // 2, bottom - self.center_dock.height())
        self.right_dock.move(self.width() - self.right_dock.width() - 8, bottom - self.right_dock.height())
        self.left_dock.raise_()
        self.center_dock.raise_()
        self.right_dock.raise_()

        self.pen_palette.move(
            (self.width() - self.pen_palette.width()) // 2,
            self.center_dock.y() - self.pen_palette.height() + 10,
        )
        self.eraser_palette.move(
            (self.width() - self.eraser_palette.width()) // 2,
            self.center_dock.y() - self.eraser_palette.height() + 10,
        )
        if self.pen_palette.isVisible():
            self.pen_palette.raise_()
        if self.eraser_palette.isVisible():
            self.eraser_palette.raise_()

        self._position_action_bar()
        self.toast.reposition()
        self.toast.raise_()

    def _position_action_bar(self) -> None:
        if not self.action_bar.isVisible():
            return
        rect = self.canvas.selection_screen_rect()
        if rect is None or rect.isEmpty():
            self.action_bar.hide()
            return
        self.action_bar.adjustSize()
        x = int(rect.center().x() - self.action_bar.width() / 2)
        above = int(rect.top() - self.action_bar.height() - 6)
        below = int(rect.bottom() + 8)
        if above >= 52:
            y = above
        elif below <= self.height() - 106:
            y = below
        else:
            y = 52
        x = max(12, min(self.width() - self.action_bar.width() - 12, x))
        y = max(50, min(self.height() - 106, y))
        self.action_bar.move(x, y)
        self.action_bar.raise_()

    # --------------------------------------------------------------- documents
    def _set_document(self, document: model.Document) -> None:
        self.document = document
        # Loading or creating a board is never an unsaved edit.  Some platforms
        # emit a canvas change while the new document is being bound; clear the
        # flag before the first title/page refresh so the title starts clean.
        self.document.dirty = False
        self.canvas.set_document(document)
        self._sync_all()

    def _sync_all(self) -> None:
        self.pen_palette.set_color(self.canvas.pen_color)
        self.pen_palette.set_width(int(self.canvas.pen_width))
        self.eraser_palette.set_width(int(self.settings.eraser_width))
        self.eraser_palette.set_snow(bool(self.settings.snow_enabled))
        self._sync_history()
        self._sync_page_ui()
        self._update_title()
        self._selection_changed()

    def _sync_history(self) -> None:
        can_edit = not self.canvas.read_only
        self.undo_btn.setEnabled(can_edit and self.document.history.can_undo)
        self.redo_btn.setEnabled(can_edit and self.document.history.can_redo)

    def _sync_page_ui(self) -> None:
        total = len(self.document.pages)
        current = max(1, min(total, self.document.current + 1))
        self.page_indicator.set_page(current, total)
        self.prev_btn.setEnabled(current > 1)
        self.next_btn.setEnabled(current < total)
        self.canvas.setFocus()

    def _update_title(self) -> None:
        name = Path(self.document.path).name if self.document.path else "未命名画布"
        dirty = bool(self.document.dirty)
        star = " *" if dirty else ""
        self.setWindowTitle(f"{name}{star} — {self.APP_NAME}")

    def _document_changed(self) -> None:
        self._sync_history()
        self._sync_page_ui()
        self._update_title()
        self._selection_changed()

    def _view_changed(self) -> None:
        self._position_action_bar()

    def _page_changed(self, index: int) -> None:
        if 0 <= index < len(self.document.pages):
            self.document.current = index
        self._sync_page_ui()
        self._update_title()
        self.action_bar.hide()

    def _selection_changed(self) -> None:
        if self.canvas.tool != "select" or not self.canvas.selection:
            self.action_bar.hide()
            return
        locked = all(stroke.locked for stroke in self.canvas.selection)
        self.action_bar.set_selection(len(self.canvas.selection), locked)
        self._position_action_bar()
        self.action_bar.show()
        self.action_bar.raise_()

    # ------------------------------------------------------------------- tools
    def _tool_clicked(self, index: int) -> None:
        tool = ("select", "pen", "eraser", "roam")[max(0, min(3, index))]
        # First click only selects the tool. A second click, while that tool is
        # already active, opens its options above the dock.
        open_options = tool in ("pen", "eraser") and self.canvas.tool == tool
        self._activate_tool(tool, sync_button=False, show_palette=open_options)

    def _activate_tool(
        self, tool: str, *, sync_button: bool = True, show_palette: bool = True
    ) -> None:
        self.canvas.set_tool(tool)
        if sync_button:
            button = {
                "select": self.select_btn,
                "pen": self.pen_btn,
                "eraser": self.eraser_btn,
                "roam": self.roam_btn,
            }[tool]
            button.setChecked(True)
        self.pen_palette.setVisible(show_palette and tool == "pen")
        self.eraser_palette.setVisible(show_palette and tool == "eraser")
        if show_palette and tool == "pen":
            self.pen_palette.raise_()
        elif show_palette and tool == "eraser":
            self.eraser_palette.raise_()
        if tool != "select":
            self.action_bar.hide()
        self.canvas.setFocus()

    def _hide_palettes(self) -> None:
        """A press on the canvas dismisses the pen/eraser option card."""
        self.pen_palette.hide()
        self.eraser_palette.hide()

    def _pen_color_changed(self, color: str) -> None:
        self.canvas.set_pen_style(color, int(self.canvas.pen_width))
        self.pen_btn.set_active_color(color)
        self.canvas.setFocus()

    def _pen_width_changed(self, width: int) -> None:
        self.canvas.set_pen_style(self.canvas.pen_color, width)
        self.canvas.setFocus()

    def _eraser_width_changed(self, width: int) -> None:
        self.canvas.set_eraser_width(width)
        self.settings.eraser_width = int(width)
        self.canvas.setFocus()

    def _snow_toggled(self, enabled: bool) -> None:
        self.settings.snow_enabled = bool(enabled)
        self.canvas.set_snow_enabled(bool(enabled))
        self.canvas.setFocus()

    # -------------------------------------------------------------------- files
    def _save(self) -> bool:
        if not self.document.path:
            return self._save_as()
        return self._write_document(self.document.path)

    def _save_as(self) -> bool:
        suggested = self.document.path
        if not suggested:
            directory = self.settings.last_dir or str(Path.home())
            suggested = str(Path(directory) / "未命名画布.sboard")
        path, _ = QFileDialog.getSaveFileName(
            self,
            "保存白板",
            suggested,
            "StableBoard 白板 (*.sboard);;所有文件 (*.*)",
        )
        if not path:
            return False
        if not path.lower().endswith(".sboard"):
            path += ".sboard"
        return self._write_document(path)

    def _write_document(self, path: str) -> bool:
        try:
            saved = storage.save_document(self.document, path)
        except Exception as exc:  # noqa: BLE001 - surface the real reason to the user
            QMessageBox.critical(self, "保存失败", f"无法保存这个白板：\n{exc}")
            return False
        self.settings.remember_dir(str(saved.parent))
        try:
            self.settings.save()
        except OSError:
            pass
        self._update_title()
        self._sync_history()
        self.toast.show_message(f"已保存到 {saved.name}")
        return True

    def _open(self) -> None:
        if not self._confirm_discard():
            return
        start = self.settings.last_dir or str(Path.home())
        path, _ = QFileDialog.getOpenFileName(
            self,
            "打开白板",
            start,
            "StableBoard 白板 (*.sboard);;所有文件 (*.*)",
        )
        if path:
            self.open_path(path, confirm=False)

    def open_path(self, path: str, announce: bool = True, confirm: bool = True) -> bool:
        """Load a .sboard file (also used for a path passed on the command line)."""

        if confirm and not self._confirm_discard():
            return False
        try:
            document = storage.load_document(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "打开失败", f"无法打开这个白板：\n{exc}")
            return False
        self.settings.remember_dir(str(Path(path).parent))
        try:
            self.settings.save()
        except OSError:
            pass
        self._set_document(document)
        self.document.dirty = False
        self._update_title()
        if announce:
            self.toast.show_message(f"已打开 {Path(path).name}")
        return True

    def activate_external(self, path: str | None = None) -> None:
        """Bring this window forward for a second launch / file association."""
        self.showFullScreen()
        self.raise_()
        self.activateWindow()
        try:
            import ctypes

            ctypes.windll.user32.SetForegroundWindow(int(self.winId()))
        except Exception:
            pass
        if path:
            self.open_path(path, announce=True, confirm=True)

    def _export_png(self) -> None:
        suggested = self.document.path
        if suggested:
            suggested = str(Path(suggested).with_suffix(".png"))
        else:
            directory = self.settings.last_dir or str(Path.home())
            suggested = str(Path(directory) / "未命名画布.png")
        path, _ = QFileDialog.getSaveFileName(
            self,
            "导出当前页",
            suggested,
            "PNG 图片 (*.png);;所有文件 (*.*)",
        )
        if not path:
            return
        if not path.lower().endswith(".png"):
            path += ".png"
        try:
            image = self.canvas.render_page_image(self.document.page)
            if not image.save(path, "PNG"):
                raise OSError("图片编码失败")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "导出失败", f"无法导出图片：\n{exc}")
            return
        self.toast.show_message(f"已导出 {Path(path).name}")

    def _new_document(self) -> None:
        if not self._confirm_discard():
            return
        self._set_document(model.Document())
        self.toast.show_message("已新建空白白板")

    def _confirm_discard(self) -> bool:
        if not self.document.dirty:
            return True
        box = QMessageBox(self)
        box.setWindowTitle("未保存的更改")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText("当前白板还有未保存的更改。")
        box.setInformativeText("要先保存，还是放弃这些更改？")
        save_button = box.addButton("保存", QMessageBox.ButtonRole.AcceptRole)
        discard_button = box.addButton("不保存", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(save_button)
        box.exec()
        if box.clickedButton() is save_button:
            return self._save()
        return box.clickedButton() is discard_button

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if not self._confirm_discard():
            event.ignore()
            return
        try:
            self.settings.save()
        except OSError:
            pass
        event.accept()

    # ------------------------------------------------------------------- pages
    def _new_page(self) -> None:
        if self.canvas.read_only:
            self.toast.show_message("画布已锁定，请先在左下角解锁")
            return
        page = self.document.add_page(self.document.current + 1)
        self.canvas.set_page(page)
        self._sync_page_ui()
        self._update_title()
        self._sync_history()
        self.toast.show_message(f"已新建 {page.name}")

    def _step_page(self, delta: int) -> None:
        total = len(self.document.pages)
        target = max(0, min(total - 1, self.document.current + delta))
        if target == self.document.current:
            self.toast.show_message("已经是第一页" if delta < 0 else "已经是最后一页")
            return
        self._select_page(target)

    def _select_page(self, index: int) -> None:
        if not (0 <= index < len(self.document.pages)):
            return
        self.document.set_current(index)
        self.canvas.set_page(self.document.page)
        self._sync_page_ui()
        self._update_title()
        self.canvas.setFocus()

    def _show_index(self) -> None:
        if self.overlay.isVisible():
            self.overlay.hide_overlay()
            return
        self.pen_palette.hide()
        self.eraser_palette.hide()
        self.action_bar.hide()
        self.overlay.show_overlay(self.document, self.document.current)

    def _overlay_closed(self) -> None:
        tool = self.canvas.tool
        self._hide_palettes()
        if tool == "select" and self.canvas.selection:
            self._selection_changed()

    # --------------------------------------------------------------- actions
    def _undo(self) -> None:
        description = self.canvas.undo()
        if description is None:
            self.toast.show_message("没有可撤销的操作")
        self._sync_history()

    def _redo(self) -> None:
        description = self.canvas.redo()
        if description is None:
            self.toast.show_message("没有可恢复的操作")
        self._sync_history()

    def _select_all(self) -> None:
        self._activate_tool("select")
        self.canvas.select_all()
        self.canvas.setFocus()

    def _fit(self) -> None:
        self.canvas.fill_screen()
        self.toast.show_message("已回到画布中心")

    def _clear_page(self) -> None:
        if not self.document.page.objects:
            self.toast.show_message("当前画布已经是空的")
            return
        box = QMessageBox(self)
        box.setWindowTitle("清空当前画布")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText("要清空当前画布上的全部内容吗？")
        box.setInformativeText("清空后仍可以用「撤销」找回。")
        clear_button = box.addButton("清空", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is clear_button and self.canvas.clear_page():
            self.toast.show_message("已清空当前画布")

    def _clear_page_quick(self) -> None:
        """Clear from the eraser palette, then return to a clean pen state."""
        empty = not self.document.page.objects
        cleared = self.canvas.clear_page() if not empty else False
        self._hide_palettes()
        self._activate_tool("pen", show_palette=False)
        if cleared:
            self.toast.show_message("已清空当前画布，可用撤销恢复")
        elif empty:
            self.toast.show_message("当前画布已经是空的")
        self.canvas.setFocus()

    def _copy_selection(self) -> None:
        count = len(self.canvas.selection)
        if self.canvas.copy_selection():
            self.toast.show_message(f"已复制 {count} 笔到附近")
        self.canvas.setFocus()

    def _front_selection(self) -> None:
        if self.canvas.bring_selection_front():
            self.toast.show_message("已置顶所选笔画")
        self.canvas.setFocus()

    def _lock_selection(self) -> None:
        self.canvas.toggle_selection_lock()
        self.canvas.setFocus()

    def _delete_selection(self) -> None:
        count = len(self.canvas.selection)
        if self.canvas.delete_selection():
            self.toast.show_message(f"已删除 {count} 笔")
        self.canvas.setFocus()

    def _set_locked(self, locked: bool) -> None:
        locked = bool(locked)
        self.canvas.set_read_only(locked)
        self.lock_btn.setChecked(locked)
        self.lock_btn.set_icon_name("unlock" if locked else "lock")
        self.lock_btn.set_text("已锁定" if locked else "锁定")
        self._sync_history()
        self.toast.show_message("画布已锁定，只能漫游" if locked else "画布已解锁")
        self.canvas.setFocus()

    def _toggle_lock_from_menu(self) -> None:
        self._set_locked(not self.canvas.read_only)

    def _show_menu(self) -> None:
        self._show_popup(self._menu, self.menu_btn)

    def _show_more(self) -> None:
        self._show_popup(self._more_menu, self.more_btn)

    def _show_popup(self, menu: QMenu, anchor: QWidget) -> None:
        menu.adjustSize()
        point = anchor.mapTo(self, QPoint(0, 0))
        x = point.x() + anchor.width() - menu.width()
        x = max(10, min(self.width() - menu.width() - 10, x))
        y = point.y() - menu.height() - 10
        if y < 48:
            y = point.y() + anchor.height() + 10
        menu.exec(self.mapToGlobal(QPoint(x, y)))

    def _open_settings(self) -> None:
        dialog = SettingsDialog(self, self.settings)
        if dialog.exec() != SettingsDialog.DialogCode.Accepted:
            return
        values = dialog.values()
        self.settings.pen_color = values.pen_color
        self.settings.pen_width = values.pen_width
        self.settings.eraser_width = values.eraser_width
        self.settings.snow_enabled = values.snow_enabled
        self.settings.snow_speed = values.snow_speed
        self.settings.snow_size = values.snow_size
        try:
            self.settings.save()
        except OSError as exc:
            self.toast.show_message(f"设置已应用，但未能保存：{exc}")
        self.canvas.set_pen_style(values.pen_color, values.pen_width)
        self.canvas.set_eraser_width(values.eraser_width)
        self.canvas.set_snow_enabled(values.snow_enabled)
        self.canvas.set_snow_speed(values.snow_speed)
        self.canvas.set_snow_size(values.snow_size)
        self.pen_btn.set_active_color(values.pen_color)
        self.pen_palette.set_color(values.pen_color)
        self.pen_palette.set_width(values.pen_width)
        self.eraser_palette.set_width(values.eraser_width)
        self.eraser_palette.set_snow(values.snow_enabled)
        self.canvas.setFocus()
        self.toast.show_message("设置已保存")

    def _check_updates(self) -> None:
        """Manual-only update check; never called by a timer or at startup."""
        if self._update_thread is not None and self._update_thread.isRunning():
            self.toast.show_message("正在检查更新，请稍候…")
            return
        self._update_thread = UpdateCheckThread(self)
        self._update_thread.found.connect(self._on_update_found)
        self._update_thread.failed.connect(self._on_update_failed)
        self._update_thread.start()
        self.toast.show_message("正在从 GitHub 检查更新…")

    def _on_update_found(self, release: ReleaseInfo) -> None:
        current = parse_version(__version__)
        if not is_newer(release.version, current):
            QMessageBox.information(
                self,
                "检查更新",
                f"当前已是最新版本（{__version__}）。",
            )
            return
        box = QMessageBox(self)
        box.setWindowTitle("发现新版本")
        box.setIcon(QMessageBox.Icon.Information)
        box.setText(f"StableBoard {release.tag} 已发布")
        notes = release.notes.strip()
        if len(notes) > 900:
            notes = notes[:900] + "…"
        box.setInformativeText(notes or "打开 GitHub 发布页查看更新内容与安装包。")
        open_button = box.addButton("打开发布页", QMessageBox.ButtonRole.ActionRole)
        box.addButton("稍后", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is open_button:
            QDesktopServices.openUrl(QUrl(release.page_url))

    def _on_update_failed(self, message: str) -> None:
        QMessageBox.warning(self, "检查更新失败", message)

    def _open_project(self) -> None:
        QDesktopServices.openUrl(QUrl(PROJECT_URL))

    def _about(self) -> None:
        QMessageBox.about(
            self,
            "关于 StableBoard",
            f"<b>StableBoard {__version__}</b><br><br>"
            "一块专注于稳定书写的本地白板。<br>"
            "专有格式 <code>.sboard</code>：zlib 压缩 + CRC32 校验，可离线保存与打开。<br><br>"
            "触屏：单指书写 · 双指不误触 · 触控笔优先<br>"
            "画布固定 1:1 显示，不缩放，板书更清晰。<br><br>"
            f"项目主页：<a href='{PROJECT_URL}'>{PROJECT_URL}</a><br>"
            "更新：目录 → 检查更新（仅手动检查，不会自动提醒）。<br><br>"
            "<span style='color:#777'>不依赖浏览器内核与网络，全部内容留在本机。</span>",
        )


def create_application_icon() -> QIcon:
    asset = Path(__file__).resolve().parent.parent / "assets" / "StableBoard.png"
    if asset.exists():
        return QIcon(str(asset))
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    from PySide6.QtGui import QPainter

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#0c0c10"))
    painter.drawRoundedRect(QRectF(2, 2, 60, 60), 15, 15)
    painter.setPen(QColor(255, 255, 255, 40))
    painter.drawRoundedRect(QRectF(2.5, 2.5, 59, 59), 15, 15)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#ffffff"))
    painter.drawRoundedRect(QRectF(14, 14, 36, 36), 9, 9)
    painter.setPen(QColor("#0c0c10"))
    from PySide6.QtGui import QFont

    font = QFont("Microsoft YaHei UI")
    font.setPixelSize(25)
    font.setWeight(QFont.Weight.Bold)
    painter.setFont(font)
    painter.drawText(QRectF(14, 12, 36, 36), Qt.AlignmentFlag.AlignCenter, "S")
    painter.end()
    return QIcon(pixmap)


def install_exception_hook() -> None:
    """Keep a small local log instead of silently vanishing on an error."""

    import sys
    import traceback

    from .config import log_path

    def hook(exc_type, exc_value, exc_tb) -> None:
        try:
            log_path().write_text(
                "".join(traceback.format_exception(exc_type, exc_value, exc_tb)),
                encoding="utf-8",
            )
        except OSError:
            pass
        sys.__excepthook__(exc_type, exc_value, exc_tb)

    sys.excepthook = hook


def run(path: str | None = None) -> int:
    app = QApplication.instance() or QApplication([])
    app.setApplicationName("StableBoard")
    app.setOrganizationName("StableBoard")
    app.setApplicationDisplayName("StableBoard")
    app.setWindowIcon(create_application_icon())
    install_exception_hook()

    # Keep exactly one taskbar window. A second launch (including double-clicking
    # a .sboard file) is forwarded to the existing window instead of producing
    # a "StableBoard (2)" taskbar group.
    if not acquire_instance_lock():
        send_open_request(path)
        bring_existing_window()
        return 0
    clear_stale_request()

    window = MainWindow()
    window.showFullScreen()

    def check_handoff() -> None:
        request = take_open_request()
        if request is not None:
            window.activate_external(request or None)

    handoff_timer = QTimer(window)
    handoff_timer.setInterval(250)
    handoff_timer.timeout.connect(check_handoff)
    handoff_timer.start()

    if path:
        # Let the window appear before a possible error dialog or toast.
        QTimer.singleShot(0, lambda: window.open_path(path))
    return app.exec()
