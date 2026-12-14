"""
CurocX Warp (CurocX Shell) — PySide6 Desktop Application
=======================================================
Zero-login, 100% local, modern block-based Windows Terminal & MCP Command Workbench.
Backed by `core.py` (real PowerShell / pwsh / CMD / Git Bash / WSL execution,
ANSI rendering, SQLite history & parameterized workflows, live psutil telemetry).

Usage:
  python main.py
  python main.py --screenshot shots/now.png
"""

from __future__ import annotations

import argparse
import html
import os
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from PySide6.QtCore import QEvent, QObject, QPoint, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QKeyEvent,
    QKeySequence,
    QPalette,
    QShortcut,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

if __package__:
    from .core import (
    APP_NAME,
    APP_SUBTITLE,
    APP_VERSION,
    THEME_ACCENTS,
    CommandBlock,
    RunningCommandHandle,
    ShellInfo,
    ShellSession,
    WarpEngine,
    WorkflowTemplate,
    ansi_to_html,
    extract_workflow_params,
    format_duration_ms,
    local_time_short,
    render_workflow,
    shorten_path,
    strip_ansi,
)
else:
    from core import (
    APP_NAME,
    APP_SUBTITLE,
    APP_VERSION,
    THEME_ACCENTS,
    CommandBlock,
    RunningCommandHandle,
    ShellInfo,
    ShellSession,
    WarpEngine,
    WorkflowTemplate,
    ansi_to_html,
    extract_workflow_params,
    format_duration_ms,
    local_time_short,
    render_workflow,
    shorten_path,
    strip_ansi,
)

# =============================================================================
# Dynamic Dark Theme QSS Builder
# =============================================================================


def build_stylesheet(accent_key: str, font_family: str = "Cascadia Code", font_size: int = 11) -> str:
    t = THEME_ACCENTS.get(accent_key, THEME_ACCENTS["obsidian"])
    return f"""
    QMainWindow, QDialog {{
        background-color: {t["canvas"]};
        color: {t["text"]};
        font-family: "Segoe UI", "Inter", sans-serif;
        font-size: 13px;
    }}
    QWidget {{
        color: {t["text"]};
        selection-background-color: {t["accent_soft"]};
        selection-color: {t["text"]};
    }}
    QFrame#TopBar {{
        background-color: {t["surface"]};
        border-bottom: 1px solid {t["border"]};
    }}
    QFrame#BrandBadge {{
        background-color: {t["accent_soft"]};
        border: 1px solid {t["accent"]};
        border-radius: 7px;
    }}
    QLabel#BrandTitle {{
        color: {t["text"]};
        font-size: 14px;
        font-weight: 700;
        letter-spacing: 0.2px;
    }}
    QLabel#LocalPill {{
        background-color: #132A20;
        color: #34D399;
        border: 1px solid #1E4D38;
        border-radius: 9px;
        padding: 1px 7px;
        font-size: 10px;
        font-weight: 700;
    }}
    QPushButton#PaletteTrigger {{
        background-color: {t["card"]};
        color: {t["text_muted"]};
        border: 1px solid {t["border"]};
        border-radius: 8px;
        padding: 5px 14px;
        text-align: left;
        font-size: 12px;
    }}
    QPushButton#PaletteTrigger:hover {{
        border-color: {t["accent"]};
        color: {t["text"]};
        background-color: {t["card_alt"]};
    }}
    QPushButton, QToolButton {{
        background-color: {t["card"]};
        color: {t["text"]};
        border: 1px solid {t["border"]};
        border-radius: 6px;
        padding: 5px 10px;
        font-size: 12px;
        font-weight: 500;
    }}
    QPushButton:hover, QToolButton:hover {{
        background-color: {t["card_alt"]};
        border-color: {t["accent"]};
    }}
    QPushButton:pressed, QToolButton:pressed {{
        background-color: {t["accent_soft"]};
    }}
    QPushButton:disabled, QToolButton:disabled {{
        color: #4B5568;
        border-color: #1C222E;
        background-color: #10141C;
    }}
    QPushButton#AccentBtn {{
        background-color: {t["accent"]};
        color: #06090F;
        border: 1px solid {t["accent"]};
        font-weight: 700;
        padding: 6px 14px;
    }}
    QPushButton#AccentBtn:hover {{
        background-color: {t["accent_hover"]};
        border-color: {t["accent_hover"]};
    }}
    QPushButton#DangerBtn {{
        background-color: #3A161A;
        color: #FCA5A5;
        border: 1px solid #7F1D1D;
        font-weight: 600;
        padding: 6px 12px;
    }}
    QPushButton#DangerBtn:hover {{
        background-color: #5C1D24;
        border-color: #EF4444;
    }}
    QPushButton#DangerBtn:disabled {{
        background-color: #141821;
        color: #4A5568;
        border-color: #1E2430;
    }}
    QPushButton#SegBtn {{
        border-radius: 6px;
        padding: 4px 10px;
        font-size: 12px;
        background-color: transparent;
        border: 1px solid transparent;
        color: {t["text_muted"]};
    }}
    QPushButton#SegBtn:hover {{
        color: {t["text"]};
        background-color: {t["card_alt"]};
    }}
    QPushButton#SegBtn[active="true"] {{
        background-color: {t["accent_soft"]};
        border: 1px solid {t["accent"]};
        color: {t["text"]};
        font-weight: 600;
    }}
    QFrame#TabPill {{
        background-color: transparent;
        border: 1px solid transparent;
        border-radius: 7px;
    }}
    QFrame#TabPill:hover {{
        background-color: {t["card"]};
        border-color: {t["border"]};
    }}
    QFrame#TabPill[active="true"] {{
        background-color: {t["card_alt"]};
        border: 1px solid {t["accent"]};
    }}
    QFrame#PaneHeader {{
        background-color: {t["surface"]};
        border-bottom: 1px solid {t["border"]};
    }}
    QFrame#TerminalPaneFrame {{
        background-color: {t["canvas"]};
        border: 1px solid {t["border"]};
        border-radius: 8px;
    }}
    QFrame#TerminalPaneFrame[active="true"] {{
        border: 1px solid {t["accent"]};
    }}
    QFrame#InputDock {{
        background-color: {t["card"]};
        border: 1px solid {t["border"]};
        border-top: 2px solid {t["accent"]};
        border-radius: 10px;
    }}
    QPlainTextEdit#CommandInput {{
        background-color: transparent;
        color: {t["text"]};
        border: none;
        font-family: "{font_family}", "Consolas", monospace;
        font-size: {font_size + 1}pt;
        padding: 2px 4px;
    }}
    QFrame#BlockCard {{
        background-color: {t["card"]};
        border: 1px solid {t["border"]};
        border-radius: 10px;
    }}
    QFrame#BlockCard:hover {{
        border-color: #334056;
    }}
    QFrame#BlockHeader {{
        background-color: {t["surface"]};
        border-top-left-radius: 9px;
        border-top-right-radius: 9px;
        border-bottom: 1px solid {t["border"]};
    }}
    QTextEdit#BlockOutput {{
        background-color: transparent;
        border: none;
        color: #DCE4F0;
        font-family: "{font_family}", "Consolas", monospace;
        font-size: {font_size}pt;
    }}
    QFrame#SideDrawer {{
        background-color: {t["surface"]};
        border-left: 1px solid {t["border"]};
    }}
    QFrame#InfoCard {{
        background-color: {t["card"]};
        border: 1px solid {t["border"]};
        border-radius: 8px;
    }}
    QLineEdit, QComboBox, QSpinBox, QPlainTextEdit {{
        background-color: {t["canvas"]};
        color: {t["text"]};
        border: 1px solid {t["border"]};
        border-radius: 6px;
        padding: 5px 8px;
        font-size: 12px;
    }}
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit:focus {{
        border-color: {t["accent"]};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 20px;
    }}
    QComboBox QAbstractItemView {{
        background-color: {t["card"]};
        color: {t["text"]};
        border: 1px solid {t["border"]};
        selection-background-color: {t["accent_soft"]};
    }}
    QListWidget {{
        background-color: {t["canvas"]};
        border: 1px solid {t["border"]};
        border-radius: 8px;
        outline: none;
        padding: 4px;
    }}
    QListWidget::item {{
        padding: 7px 9px;
        border-radius: 6px;
        margin-bottom: 2px;
    }}
    QListWidget::item:selected {{
        background-color: {t["accent_soft"]};
        border: 1px solid {t["accent"]};
        color: {t["text"]};
    }}
    QListWidget::item:hover {{
        background-color: {t["card_alt"]};
    }}
    QScrollArea {{
        background: transparent;
        border: none;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 8px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: #2A3346;
        border-radius: 4px;
        min-height: 28px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: #3B4963;
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    QScrollBar:horizontal {{
        background: transparent;
        height: 8px;
        margin: 2px;
    }}
    QScrollBar::handle:horizontal {{
        background: #2A3346;
        border-radius: 4px;
        min-width: 28px;
    }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
        width: 0px;
    }}
    QProgressBar {{
        background-color: {t["canvas"]};
        border: 1px solid {t["border"]};
        border-radius: 5px;
        height: 8px;
        text-align: center;
    }}
    QProgressBar::chunk {{
        background-color: {t["accent"]};
        border-radius: 4px;
    }}
    QCheckBox {{
        spacing: 8px;
        font-size: 12px;
    }}
    QCheckBox::indicator {{
        width: 16px;
        height: 16px;
        border-radius: 4px;
        border: 1px solid {t["border"]};
        background-color: {t["canvas"]};
    }}
    QCheckBox::indicator:checked {{
        background-color: {t["accent"]};
        border-color: {t["accent"]};
    }}
    QMenu {{
        background-color: {t["card"]};
        color: {t["text"]};
        border: 1px solid {t["border"]};
        border-radius: 8px;
        padding: 4px;
    }}
    QMenu::item {{
        padding: 6px 14px;
        border-radius: 5px;
    }}
    QMenu::item:selected {{
        background-color: {t["accent_soft"]};
    }}
    """


# =============================================================================
# Async Command Execution Worker (QThread)
# =============================================================================


class CommandWorker(QObject):
    chunk_received = Signal(str)
    finished_block = Signal(object, str)  # CommandBlock, new_cwd

    def __init__(
        self,
        session: ShellSession,
        command: str,
        handle: RunningCommandHandle,
    ) -> None:
        super().__init__()
        self.session = session
        self.command = command
        self.handle = handle

    def run(self) -> None:
        block = self.session.run(
            command=self.command,
            on_chunk=lambda txt: self.chunk_received.emit(txt),
            handle=self.handle,
            record_history=True,
        )
        self.finished_block.emit(block, self.session.cwd)


# =============================================================================
# Command Block Card Widget (Warp-Style)
# =============================================================================


class CommandBlockCard(QFrame):
    rerun_requested = Signal(str)
    bookmark_toggled = Signal(str, bool)

    def __init__(
        self,
        block: CommandBlock,
        show_timestamp: bool = True,
        compact: bool = False,
        font_family: str = "Cascadia Code",
        font_size: int = 11,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("BlockCard")
        self.block = block
        self._raw_chunks: List[str] = [block.output] if block.output else []
        self._collapsed = False
        self._show_timestamp = show_timestamp
        self._compact = compact
        self._font_family = font_family
        self._font_size = font_size

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Left status stripe
        self.status_stripe = QFrame()
        self.status_stripe.setFixedWidth(4)
        outer.addWidget(self.status_stripe)

        body = QVBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        outer.addLayout(body, 1)

        # Header row
        self.header = QFrame()
        self.header.setObjectName("BlockHeader")
        h_lay = QHBoxLayout(self.header)
        pad_v = 4 if compact else 7
        h_lay.setContentsMargins(10, pad_v, 10, pad_v)
        h_lay.setSpacing(7)

        self.cwd_lbl = QLabel(shorten_path(block.cwd, 44))
        self.cwd_lbl.setToolTip(block.cwd)
        self.cwd_lbl.setStyleSheet(
            "background:#1B2332; color:#93C5FD; border:1px solid #26334A; "
            "border-radius:5px; padding:1px 7px; font-size:11px; font-weight:600;"
        )
        h_lay.addWidget(self.cwd_lbl)

        self.git_lbl = QLabel(f"⎇ {block.git_branch}" if block.git_branch else "")
        self.git_lbl.setStyleSheet(
            "background:#1E1A36; color:#C4B5FD; border:1px solid #352E5E; "
            "border-radius:5px; padding:1px 7px; font-size:11px; font-weight:600;"
        )
        self.git_lbl.setVisible(bool(block.git_branch))
        h_lay.addWidget(self.git_lbl)

        self.shell_lbl = QLabel(block.shell.upper())
        self.shell_lbl.setStyleSheet(
            "background:#19202B; color:#94A3B8; border:1px solid #293345; "
            "border-radius:5px; padding:1px 6px; font-size:10px; font-weight:700;"
        )
        h_lay.addWidget(self.shell_lbl)

        self.time_lbl = QLabel(local_time_short(block.started_at))
        self.time_lbl.setStyleSheet("color:#6B778D; font-size:11px;")
        self.time_lbl.setVisible(show_timestamp)
        h_lay.addWidget(self.time_lbl)

        h_lay.addStretch(1)

        self.duration_lbl = QLabel("running..." if block.status == "running" else format_duration_ms(block.duration_ms))
        self.duration_lbl.setStyleSheet("color:#8B97AB; font-size:11px;")
        h_lay.addWidget(self.duration_lbl)

        self.exit_pill = QLabel()
        h_lay.addWidget(self.exit_pill)

        # Action buttons
        btn_style = (
            "QPushButton { padding:2px 7px; font-size:11px; border-radius:5px; "
            "background:#161C27; border:1px solid #263042; color:#A3B1C6; }"
            "QPushButton:hover { background:#222B3B; color:#F1F5F9; border-color:#3B82F6; }"
        )

        self.copy_cmd_btn = QPushButton("Copy Cmd")
        self.copy_cmd_btn.setStyleSheet(btn_style)
        self.copy_cmd_btn.clicked.connect(self._copy_command)
        h_lay.addWidget(self.copy_cmd_btn)

        self.copy_out_btn = QPushButton("Copy Out")
        self.copy_out_btn.setStyleSheet(btn_style)
        self.copy_out_btn.clicked.connect(self._copy_output)
        h_lay.addWidget(self.copy_out_btn)

        self.rerun_btn = QPushButton("Re-run")
        self.rerun_btn.setStyleSheet(btn_style)
        self.rerun_btn.clicked.connect(lambda: self.rerun_requested.emit(self.block.command))
        h_lay.addWidget(self.rerun_btn)

        self.bookmark_btn = QPushButton("★" if block.bookmarked else "☆")
        self.bookmark_btn.setToolTip("Bookmark block")
        self.bookmark_btn.setFixedWidth(28)
        self.bookmark_btn.clicked.connect(self._toggle_bookmark)
        h_lay.addWidget(self.bookmark_btn)

        self.collapse_btn = QPushButton("▾")
        self.collapse_btn.setToolTip("Collapse / Expand output")
        self.collapse_btn.setFixedWidth(28)
        self.collapse_btn.setStyleSheet(btn_style)
        self.collapse_btn.clicked.connect(self._toggle_collapse)
        h_lay.addWidget(self.collapse_btn)

        body.addWidget(self.header)

        # Command row
        cmd_wrap = QWidget()
        cmd_lay = QHBoxLayout(cmd_wrap)
        cmd_lay.setContentsMargins(12, 6 if compact else 9, 12, 5 if compact else 7)
        cmd_lay.setSpacing(8)

        prompt_lbl = QLabel("❯")
        prompt_lbl.setStyleSheet("color:#38BDF8; font-weight:800; font-size:13px;")
        cmd_lay.addWidget(prompt_lbl, 0, Qt.AlignmentFlag.AlignTop)

        self.cmd_lbl = QLabel(block.command)
        self.cmd_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.cmd_lbl.setWordWrap(True)
        self.cmd_lbl.setStyleSheet(
            f'font-family:"{font_family}", "Consolas", monospace; '
            f"font-size:{font_size + 1}pt; font-weight:600; color:#F1F5F9;"
        )
        cmd_lay.addWidget(self.cmd_lbl, 1)
        body.addWidget(cmd_wrap)

        # ANSI Output container
        self.output_view = QTextEdit()
        self.output_view.setObjectName("BlockOutput")
        self.output_view.setReadOnly(True)
        self.output_view.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        self.output_view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.output_view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.output_view.setContentsMargins(12, 0, 12, 8)
        self.output_view.setStyleSheet(
            f'QTextEdit#BlockOutput {{ padding: 4px 12px 10px 26px; '
            f'font-family:"{font_family}", "Consolas", monospace; font-size:{font_size}pt; }}'
        )
        body.addWidget(self.output_view)

        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.setInterval(45)
        self._render_timer.timeout.connect(self._flush_render)

        self._update_status_visuals()
        self._update_bookmark_style()
        self._flush_render()

    def append_chunk(self, chunk: str) -> None:
        self._raw_chunks.append(chunk)
        if not self._render_timer.isActive():
            self._render_timer.start()

    def finalize_block(self, block: CommandBlock) -> None:
        self.block = block
        self._raw_chunks = [block.output] if block.output else []
        self._render_timer.stop()
        self._flush_render()
        self._update_status_visuals()
        self.duration_lbl.setText(format_duration_ms(block.duration_ms))

    def set_display_options(
        self,
        show_timestamp: bool,
        font_family: str,
        font_size: int,
    ) -> None:
        self._show_timestamp = show_timestamp
        self._font_family = font_family
        self._font_size = font_size
        self.time_lbl.setVisible(show_timestamp)
        self.cmd_lbl.setStyleSheet(
            f'font-family:"{font_family}", "Consolas", monospace; '
            f"font-size:{font_size + 1}pt; font-weight:600; color:#F1F5F9;"
        )
        self.output_view.setStyleSheet(
            f'QTextEdit#BlockOutput {{ padding: 4px 12px 10px 26px; '
            f'font-family:"{font_family}", "Consolas", monospace; font-size:{font_size}pt; }}'
        )
        self._adjust_output_height()

    def _flush_render(self) -> None:
        raw = "".join(self._raw_chunks)
        if not raw.strip():
            self.output_view.setVisible(False)
            return
        self.output_view.setVisible(not self._collapsed)
        self.output_view.setHtml(ansi_to_html(raw))
        self._adjust_output_height()

    def _adjust_output_height(self) -> None:
        if not self.output_view.isVisible():
            return
        doc = self.output_view.document()
        width = max(320, self.output_view.viewport().width() or 720)
        doc.setTextWidth(width)
        doc_h = int(doc.size().height()) + 20
        clamped = max(32, min(360, doc_h))
        self.output_view.setFixedHeight(clamped)

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        self._adjust_output_height()

    def _update_status_visuals(self) -> None:
        st = self.block.status
        ec = self.block.exit_code
        if st == "running":
            stripe = "#0EA5E9"
            self.exit_pill.setText("● Running")
            self.exit_pill.setStyleSheet(
                "background:#0C2A3D; color:#38BDF8; border:1px solid #0284C7; "
                "border-radius:10px; padding:1px 9px; font-size:11px; font-weight:700;"
            )
        elif st == "cancelled":
            stripe = "#F59E0B"
            self.exit_pill.setText("■ Cancelled")
            self.exit_pill.setStyleSheet(
                "background:#3B270B; color:#FCD34D; border:1px solid #B45309; "
                "border-radius:10px; padding:1px 9px; font-size:11px; font-weight:700;"
            )
        elif ec == 0:
            stripe = "#10B981"
            self.exit_pill.setText("✓ 0")
            self.exit_pill.setStyleSheet(
                "background:#0D2E22; color:#34D399; border:1px solid #059669; "
                "border-radius:10px; padding:1px 9px; font-size:11px; font-weight:700;"
            )
        else:
            stripe = "#EF4444"
            code_txt = str(ec) if ec is not None else "ERR"
            self.exit_pill.setText(f"✕ {code_txt}")
            self.exit_pill.setStyleSheet(
                "background:#3B1419; color:#FCA5A5; border:1px solid #DC2626; "
                "border-radius:10px; padding:1px 9px; font-size:11px; font-weight:700;"
            )
        self.status_stripe.setStyleSheet(
            f"background-color:{stripe}; border-top-left-radius:9px; border-bottom-left-radius:9px;"
        )

    def _update_bookmark_style(self) -> None:
        if self.block.bookmarked:
            self.bookmark_btn.setText("★")
            self.bookmark_btn.setStyleSheet(
                "QPushButton { padding:2px 4px; font-size:12px; border-radius:5px; "
                "background:#3B280D; border:1px solid #D97706; color:#FBBF24; }"
            )
        else:
            self.bookmark_btn.setText("☆")
            self.bookmark_btn.setStyleSheet(
                "QPushButton { padding:2px 4px; font-size:12px; border-radius:5px; "
                "background:#161C27; border:1px solid #263042; color:#8B97AB; }"
                "QPushButton:hover { color:#FBBF24; border-color:#D97706; }"
            )

    def _toggle_bookmark(self) -> None:
        self.block.bookmarked = not self.block.bookmarked
        self._update_bookmark_style()
        self.bookmark_toggled.emit(self.block.id, self.block.bookmarked)

    def _toggle_collapse(self) -> None:
        self._collapsed = not self._collapsed
        self.collapse_btn.setText("▸" if self._collapsed else "▾")
        has_out = bool("".join(self._raw_chunks).strip())
        self.output_view.setVisible(has_out and not self._collapsed)
        if self.output_view.isVisible():
            self._adjust_output_height()

    def _copy_command(self) -> None:
        QApplication.clipboard().setText(self.block.command)

    def _copy_output(self) -> None:
        QApplication.clipboard().setText(strip_ansi("".join(self._raw_chunks)))


# =============================================================================
# Modern Multi-line Command Input Editor (Warp-Style)
# =============================================================================


class CommandInputEdit(QPlainTextEdit):
    submit_requested = Signal()
    history_up = Signal()
    history_down = Signal()
    tab_complete = Signal()
    cancel_requested = Signal()
    search_history_requested = Signal()
    palette_requested = Signal()
    clear_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("CommandInput")
        self.setPlaceholderText("Type a command... (Enter run, Tab complete)")
        self.setTabChangesFocus(False)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setMinimumHeight(38)
        self.setMaximumHeight(120)
        self.textChanged.connect(self._auto_resize)
        self._auto_resize()

    def _auto_resize(self) -> None:
        lines = max(1, min(5, self.document().blockCount()))
        fm = self.fontMetrics()
        h = lines * (fm.lineSpacing() + 3) + 16
        self.setFixedHeight(max(38, min(120, h)))

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        mods = event.modifiers()

        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if mods & Qt.KeyboardModifier.ShiftModifier:
                super().keyPressEvent(event)
            else:
                self.submit_requested.emit()
            return

        if key == Qt.Key.Key_Tab and not (mods & Qt.KeyboardModifier.ControlModifier):
            self.tab_complete.emit()
            return

        if key == Qt.Key.Key_Up and not (mods & Qt.KeyboardModifier.ShiftModifier):
            if self.textCursor().blockNumber() == 0:
                self.history_up.emit()
                return

        if key == Qt.Key.Key_Down and not (mods & Qt.KeyboardModifier.ShiftModifier):
            if self.textCursor().blockNumber() == self.document().blockCount() - 1:
                self.history_down.emit()
                return

        if (mods & Qt.KeyboardModifier.ControlModifier) and key == Qt.Key.Key_R:
            self.search_history_requested.emit()
            return

        if (mods & Qt.KeyboardModifier.ControlModifier) and key == Qt.Key.Key_P:
            self.palette_requested.emit()
            return

        if (mods & Qt.KeyboardModifier.ControlModifier) and key == Qt.Key.Key_L:
            self.clear_requested.emit()
            return

        if (mods & Qt.KeyboardModifier.ControlModifier) and key == Qt.Key.Key_C:
            if not self.textCursor().hasSelection():
                self.cancel_requested.emit()
                return

        super().keyPressEvent(event)


# =============================================================================
# Dialogs (Command Palette, Fuzzy History Search, Workflow Editor & Params)
# =============================================================================


class CommandPaletteDialog(QDialog):
    def __init__(self, engine: WarpEngine, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.engine = engine
        self.selected_item: Optional[Dict[str, Any]] = None
        self.setWindowTitle("Command Palette")
        self.setModal(True)
        self.resize(640, 440)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)

        hdr = QLabel("Command Palette  •  Actions, Saved Workflows & Real History")
        hdr.setStyleSheet("font-size:12px; font-weight:700; color:#94A3B8;")
        lay.addWidget(hdr)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search actions, workflows, or past commands...")
        self.search_edit.textChanged.connect(self._refresh)
        self.search_edit.installEventFilter(self)
        lay.addWidget(self.search_edit)

        self.list_widget = QListWidget()
        self.list_widget.itemActivated.connect(self._accept_item)
        lay.addWidget(self.list_widget, 1)

        hint = QLabel("↑↓ Navigate   •   Enter Select   •   Esc Close")
        hint.setStyleSheet("color:#6B778D; font-size:11px;")
        lay.addWidget(hint)

        self._refresh("")
        self.search_edit.setFocus()

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if obj is self.search_edit and event.type() == QEvent.Type.KeyPress:
            ke = event
            if ke.key() == Qt.Key.Key_Down:
                row = min(self.list_widget.count() - 1, self.list_widget.currentRow() + 1)
                self.list_widget.setCurrentRow(row)
                return True
            if ke.key() == Qt.Key.Key_Up:
                row = max(0, self.list_widget.currentRow() - 1)
                self.list_widget.setCurrentRow(row)
                return True
            if ke.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                cur = self.list_widget.currentItem()
                if cur:
                    self._accept_item(cur)
                return True
        return super().eventFilter(obj, event)

    def _refresh(self, query: str) -> None:
        self.list_widget.clear()
        results = self.engine.completion.search_palette(query)
        badge_map = {"action": "ACTION", "workflow": "WORKFLOW", "history": "HISTORY"}
        for item_data in results:
            kind = item_data["kind"]
            title = item_data["title"]
            sub = item_data.get("subtitle", "")
            text = f"[{badge_map.get(kind, kind.upper())}]  {title}"
            if sub and sub != title:
                text += f"\n    {sub}"
            li = QListWidgetItem(text)
            li.setData(Qt.ItemDataRole.UserRole, item_data)
            self.list_widget.addItem(li)
        if self.list_widget.count() > 0:
            self.list_widget.setCurrentRow(0)

    def _accept_item(self, item: QListWidgetItem) -> None:
        self.selected_item = item.data(Qt.ItemDataRole.UserRole)
        self.accept()


class HistorySearchDialog(QDialog):
    def __init__(self, engine: WarpEngine, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.engine = engine
        self.chosen_command: str = ""
        self.run_immediately: bool = False
        self.setWindowTitle("History Search (Ctrl+R)")
        self.setModal(True)
        self.resize(620, 400)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Filter real command history...")
        self.search_edit.textChanged.connect(self._refresh)
        self.search_edit.installEventFilter(self)
        lay.addWidget(self.search_edit)

        self.list_widget = QListWidget()
        self.list_widget.itemDoubleClicked.connect(lambda it: self._choose(it, run_now=False))
        lay.addWidget(self.list_widget, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        insert_btn = QPushButton("Insert to Input")
        insert_btn.clicked.connect(lambda: self._choose_current(run_now=False))
        run_btn = QPushButton("Run Now")
        run_btn.setObjectName("AccentBtn")
        run_btn.clicked.connect(lambda: self._choose_current(run_now=True))
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(insert_btn)
        btn_row.addWidget(run_btn)
        lay.addLayout(btn_row)

        self._refresh("")
        self.search_edit.setFocus()

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if obj is self.search_edit and event.type() == QEvent.Type.KeyPress:
            if event.key() == Qt.Key.Key_Down:
                self.list_widget.setCurrentRow(min(self.list_widget.count() - 1, self.list_widget.currentRow() + 1))
                return True
            if event.key() == Qt.Key.Key_Up:
                self.list_widget.setCurrentRow(max(0, self.list_widget.currentRow() - 1))
                return True
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._choose_current(run_now=False)
                return True
        return super().eventFilter(obj, event)

    def _refresh(self, query: str) -> None:
        self.list_widget.clear()
        cmds = self.engine.completion.search_history_prefix(query, limit=60)
        if not cmds:
            empty = QListWidgetItem("No matching executed commands in history yet.")
            empty.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list_widget.addItem(empty)
            return
        for c in cmds:
            li = QListWidgetItem(c)
            li.setData(Qt.ItemDataRole.UserRole, c)
            self.list_widget.addItem(li)
        self.list_widget.setCurrentRow(0)

    def _choose_current(self, run_now: bool) -> None:
        cur = self.list_widget.currentItem()
        if cur:
            self._choose(cur, run_now)

    def _choose(self, item: QListWidgetItem, run_now: bool) -> None:
        cmd = item.data(Qt.ItemDataRole.UserRole)
        if not cmd:
            return
        self.chosen_command = str(cmd)
        self.run_immediately = run_now
        self.accept()


class WorkflowEditorDialog(QDialog):
    def __init__(
        self,
        shells: List[ShellInfo],
        workflow: Optional[WorkflowTemplate] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit Workflow" if workflow else "New Workflow Template")
        self.setModal(True)
        self.resize(520, 340)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(10)

        self.name_edit = QLineEdit(workflow.name if workflow else "")
        self.name_edit.setPlaceholderText("e.g. Ping Host")
        form.addRow("Name:", self.name_edit)

        self.cmd_edit = QPlainTextEdit(workflow.command if workflow else "")
        self.cmd_edit.setPlaceholderText("e.g. ping -n {{count}} {{host}}")
        self.cmd_edit.setFixedHeight(78)
        self.cmd_edit.textChanged.connect(self._update_params_preview)
        form.addRow("Command:", self.cmd_edit)

        self.params_lbl = QLabel("Parameters: none")
        self.params_lbl.setStyleSheet("color:#38BDF8; font-size:11px;")
        form.addRow("", self.params_lbl)

        self.desc_edit = QLineEdit(workflow.description if workflow else "")
        self.desc_edit.setPlaceholderText("Short description of what this template does")
        form.addRow("Description:", self.desc_edit)

        self.tags_edit = QLineEdit(workflow.tags if workflow else "")
        self.tags_edit.setPlaceholderText("network, git, system")
        form.addRow("Tags:", self.tags_edit)

        self.shell_combo = QComboBox()
        self.shell_combo.addItem("Any Shell", "any")
        for s in shells:
            self.shell_combo.addItem(s.name, s.id)
        if workflow:
            idx = self.shell_combo.findData(workflow.shell)
            if idx >= 0:
                self.shell_combo.setCurrentIndex(idx)
        form.addRow("Preferred Shell:", self.shell_combo)

        lay.addLayout(form)
        lay.addStretch(1)

        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Save
        )
        btns.accepted.connect(self._validate_and_accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

        self._update_params_preview()

    def _update_params_preview(self) -> None:
        params = extract_workflow_params(self.cmd_edit.toPlainText())
        if params:
            self.params_lbl.setText("Detected parameters: " + ", ".join(f"{{{{{p}}}}}" for p in params))
        else:
            self.params_lbl.setText("Tip: use {{param}} placeholders for reusable inputs.")

    def _validate_and_accept(self) -> None:
        if not self.name_edit.text().strip():
            QMessageBox.warning(self, "Validation", "Workflow name is required.")
            return
        if not self.cmd_edit.toPlainText().strip():
            QMessageBox.warning(self, "Validation", "Command template is required.")
            return
        self.accept()

    def values(self) -> Dict[str, str]:
        return {
            "name": self.name_edit.text().strip(),
            "command": self.cmd_edit.toPlainText().strip(),
            "description": self.desc_edit.text().strip(),
            "tags": self.tags_edit.text().strip(),
            "shell": str(self.shell_combo.currentData()),
        }


class WorkflowParamsDialog(QDialog):
    def __init__(self, workflow: WorkflowTemplate, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.workflow = workflow
        self.run_now = True
        self.rendered_command = workflow.command
        self.setWindowTitle(f"Run Workflow — {workflow.name}")
        self.setModal(True)
        self.resize(500, 260)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)

        if workflow.description:
            desc = QLabel(workflow.description)
            desc.setWordWrap(True)
            desc.setStyleSheet("color:#8B97AB; font-size:12px;")
            lay.addWidget(desc)

        self._inputs: Dict[str, QLineEdit] = {}
        form = QFormLayout()
        form.setSpacing(8)
        for p in extract_workflow_params(workflow.command):
            le = QLineEdit()
            le.setPlaceholderText(f"Value for {p}")
            le.textChanged.connect(self._update_preview)
            form.addRow(f"{p}:", le)
            self._inputs[p] = le
        lay.addLayout(form)

        prev_hdr = QLabel("Rendered Command Preview:")
        prev_hdr.setStyleSheet("color:#94A3B8; font-size:11px; font-weight:600;")
        lay.addWidget(prev_hdr)

        self.preview_lbl = QLabel(workflow.command)
        self.preview_lbl.setWordWrap(True)
        self.preview_lbl.setStyleSheet(
            'background:#0B0E13; border:1px solid #232C3C; border-radius:6px; '
            'padding:8px; font-family:"Cascadia Code", Consolas, monospace; color:#38BDF8;'
        )
        lay.addWidget(self.preview_lbl)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        ins_btn = QPushButton("Insert to Input")
        ins_btn.clicked.connect(lambda: self._finish(run_now=False))
        run_btn = QPushButton("Run Now")
        run_btn.setObjectName("AccentBtn")
        run_btn.clicked.connect(lambda: self._finish(run_now=True))
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(ins_btn)
        btn_row.addWidget(run_btn)
        lay.addLayout(btn_row)

        if self._inputs:
            next(iter(self._inputs.values())).setFocus()

    def _update_preview(self) -> None:
        vals = {k: le.text() for k, le in self._inputs.items()}
        self.rendered_command = render_workflow(self.workflow.command, vals)
        self.preview_lbl.setText(self.rendered_command)

    def _finish(self, run_now: bool) -> None:
        self._update_preview()
        self.run_now = run_now
        self.accept()


# =============================================================================
# Terminal Pane Widget (Block Stream + Bottom Warp Input Editor)
# =============================================================================


class TerminalPane(QFrame):
    activated = Signal(object)       # TerminalPane
    history_updated = Signal()
    title_changed = Signal(str, str)  # cwd_short, shell_id
    palette_requested = Signal()

    def __init__(
        self,
        engine: WarpEngine,
        shell_id: Optional[str] = None,
        cwd: Optional[str] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("TerminalPaneFrame")
        self.engine = engine
        self.session: ShellSession = engine.create_session(shell_id=shell_id, cwd=cwd)
        self._cards: List[CommandBlockCard] = []
        self._active_handle: Optional[RunningCommandHandle] = None
        self._active_thread: Optional[QThread] = None
        self._active_worker: Optional[CommandWorker] = None
        self._active_card: Optional[CommandBlockCard] = None
        self._history_cache: List[str] = []
        self._history_idx: int = -1
        self._draft_input: str = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Pane Header Bar
        header = QFrame()
        header.setObjectName("PaneHeader")
        h_lay = QHBoxLayout(header)
        h_lay.setContentsMargins(10, 6, 10, 6)
        h_lay.setSpacing(8)

        self.shell_combo = QComboBox()
        self.shell_combo.setMinimumWidth(145)
        for sh in self.engine.list_shells():
            self.shell_combo.addItem(sh.name, sh.id)
        idx = self.shell_combo.findData(self.session.shell_id)
        if idx >= 0:
            self.shell_combo.setCurrentIndex(idx)
        self.shell_combo.currentIndexChanged.connect(self._on_shell_changed)
        h_lay.addWidget(self.shell_combo)

        self.cwd_btn = QPushButton(shorten_path(self.session.cwd, 52))
        self.cwd_btn.setToolTip(f"Click to change working directory\n{self.session.cwd}")
        self.cwd_btn.setStyleSheet(
            "QPushButton { background:#151C28; border:1px solid #26334A; color:#93C5FD; "
            "padding:3px 10px; font-size:11px; font-weight:600; border-radius:6px; }"
            "QPushButton:hover { border-color:#38BDF8; }"
        )
        self.cwd_btn.clicked.connect(self._browse_cwd)
        h_lay.addWidget(self.cwd_btn)

        self.git_badge = QLabel()
        self.git_badge.setStyleSheet(
            "background:#1E1A36; color:#C4B5FD; border:1px solid #352E5E; "
            "border-radius:6px; padding:2px 8px; font-size:11px; font-weight:600;"
        )
        h_lay.addWidget(self.git_badge)

        h_lay.addStretch(1)

        self.block_count_lbl = QLabel("0 blocks")
        self.block_count_lbl.setStyleSheet("color:#6B778D; font-size:11px;")
        h_lay.addWidget(self.block_count_lbl)

        clear_btn = QPushButton("Clear")
        clear_btn.setToolTip("Clear blocks in this pane (Ctrl+L)")
        clear_btn.setStyleSheet("padding:3px 9px; font-size:11px;")
        clear_btn.clicked.connect(self.clear_blocks)
        h_lay.addWidget(clear_btn)

        root.addWidget(header)

        # Scrollable Block Stream
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)

        self.stream_host = QWidget()
        self.stream_layout = QVBoxLayout(self.stream_host)
        self.stream_layout.setContentsMargins(14, 14, 14, 14)
        self.stream_layout.setSpacing(10)

        # Clean, zero-fake-data Ready Card (shown until first real command runs)
        self.empty_card = self._build_ready_card()
        self.stream_layout.addWidget(self.empty_card)
        self.stream_layout.addStretch(1)

        self.scroll_area.setWidget(self.stream_host)
        root.addWidget(self.scroll_area, 1)

        # Bottom Pinned Warp-Style Block Input Editor
        dock_wrap = QWidget()
        dock_outer = QVBoxLayout(dock_wrap)
        dock_outer.setContentsMargins(12, 6, 12, 12)
        dock_outer.setSpacing(0)

        self.input_dock = QFrame()
        self.input_dock.setObjectName("InputDock")
        dock_lay = QVBoxLayout(self.input_dock)
        dock_lay.setContentsMargins(12, 8, 12, 9)
        dock_lay.setSpacing(6)

        # Prompt Context Bar
        prompt_row = QHBoxLayout()
        prompt_row.setSpacing(8)

        self.prompt_cwd_lbl = QLabel()
        self.prompt_cwd_lbl.setStyleSheet("color:#38BDF8; font-size:11px; font-weight:700;")
        prompt_row.addWidget(self.prompt_cwd_lbl)

        self.prompt_git_lbl = QLabel()
        self.prompt_git_lbl.setStyleSheet("color:#C4B5FD; font-size:11px; font-weight:600;")
        prompt_row.addWidget(self.prompt_git_lbl)

        self.prompt_shell_lbl = QLabel()
        self.prompt_shell_lbl.setStyleSheet(
            "background:#1A2230; color:#94A3B8; border-radius:4px; padding:1px 6px; font-size:10px; font-weight:700;"
        )
        prompt_row.addWidget(self.prompt_shell_lbl)

        prompt_row.addStretch(1)

        self.status_lbl = QLabel("Ready")
        self.status_lbl.setStyleSheet("color:#34D399; font-size:11px; font-weight:600;")
        prompt_row.addWidget(self.status_lbl)
        dock_lay.addLayout(prompt_row)

        # Editor + Run/Stop row
        ed_row = QHBoxLayout()
        ed_row.setSpacing(8)

        chevron = QLabel("❯")
        chevron.setStyleSheet("color:#0EA5E9; font-size:15px; font-weight:800; padding-top:4px;")
        ed_row.addWidget(chevron, 0, Qt.AlignmentFlag.AlignTop)

        self.input_edit = CommandInputEdit()
        self.input_edit.submit_requested.connect(self.run_current_input)
        self.input_edit.history_up.connect(self._nav_history_up)
        self.input_edit.history_down.connect(self._nav_history_down)
        self.input_edit.tab_complete.connect(self._trigger_tab_complete)
        self.input_edit.cancel_requested.connect(self.cancel_running)
        self.input_edit.search_history_requested.connect(self._open_history_search)
        self.input_edit.palette_requested.connect(self.palette_requested.emit)
        self.input_edit.clear_requested.connect(self.clear_blocks)
        self.input_edit.installEventFilter(self)
        ed_row.addWidget(self.input_edit, 1)

        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setObjectName("DangerBtn")
        self.stop_btn.setToolTip("Cancel running command (Ctrl+C)")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.cancel_running)
        ed_row.addWidget(self.stop_btn, 0, Qt.AlignmentFlag.AlignBottom)

        self.run_btn = QPushButton("Run ↵")
        self.run_btn.setObjectName("AccentBtn")
        self.run_btn.setToolTip("Execute command (Enter)")
        self.run_btn.clicked.connect(self.run_current_input)
        ed_row.addWidget(self.run_btn, 0, Qt.AlignmentFlag.AlignBottom)

        dock_lay.addLayout(ed_row)

        # Subtle shortcut hint bar
        hint_row = QHBoxLayout()
        hint_lbl = QLabel("Enter Run  •  Shift+Enter Newline  •  Tab Path Complete  •  ↑↓ History  •  Ctrl+R Search  •  Ctrl+P Palette")
        hint_lbl.setStyleSheet("color:#5E6B80; font-size:10px;")
        hint_row.addWidget(hint_lbl)
        hint_row.addStretch(1)
        dock_lay.addLayout(hint_row)

        dock_outer.addWidget(self.input_dock)
        root.addWidget(dock_wrap)

        self._sync_prompt_context()

    def _build_ready_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("InfoCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)

        top = QHBoxLayout()
        icon = QLabel(">_")
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon.setFixedSize(36, 36)
        icon.setStyleSheet(
            "background:#0C2A3D; color:#38BDF8; border:1px solid #0284C7; "
            "border-radius:8px; font-family:Consolas, monospace; font-size:15px; font-weight:800;"
        )
        top.addWidget(icon)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        t_lbl = QLabel(f"{APP_NAME} — Ready for Real Command Execution")
        t_lbl.setStyleSheet("font-size:15px; font-weight:700; color:#F1F5F9;")
        s_lbl = QLabel("100% local, zero-login block terminal. Every command executes natively on your Windows shells with real exit codes, persistent CWD, and ANSI output.")
        s_lbl.setWordWrap(True)
        s_lbl.setStyleSheet("color:#8B97AB; font-size:12px;")
        title_col.addWidget(t_lbl)
        title_col.addWidget(s_lbl)
        top.addLayout(title_col, 1)
        lay.addLayout(top)

        # Detected shells real pills
        sh_row = QHBoxLayout()
        sh_row.setSpacing(6)
        sh_prefix = QLabel("Detected Local Shells:")
        sh_prefix.setStyleSheet("color:#7D899E; font-size:11px; font-weight:600;")
        sh_row.addWidget(sh_prefix)
        for sh in self.engine.list_shells():
            pill = QLabel(sh.name)
            pill.setToolTip(sh.executable)
            pill.setStyleSheet(
                f"background:#18202D; color:{sh.badge_color}; border:1px solid #283347; "
                "border-radius:5px; padding:2px 8px; font-size:11px; font-weight:600;"
            )
            sh_row.addWidget(pill)
        sh_row.addStretch(1)
        lay.addLayout(sh_row)

        # Quick keyboard tips (responsive, never clips in split panes)
        tips = [
            ("Enter / Shift+Enter", "Execute block / Insert multi-line command"),
            ("Tab", "Real filesystem path autocomplete relative to CWD"),
            ("Ctrl+R / ↑ ↓", "Fuzzy search & navigate real SQLite command history"),
            ("Ctrl+P", "Open Command Palette (actions, workflows, history)"),
        ]
        for keys, desc in tips:
            cell = QFrame()
            cell.setObjectName("TipCell")
            cell.setStyleSheet("QFrame#TipCell { background:#10151E; border:1px solid #1E2736; border-radius:6px; }")
            cl = QHBoxLayout(cell)
            cl.setContentsMargins(10, 5, 10, 5)
            cl.setSpacing(10)
            k_lbl = QLabel(keys)
            k_lbl.setFixedWidth(134)
            k_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            k_lbl.setStyleSheet(
                "background:#192231; color:#E2E8F0; border:1px solid #2B384F; "
                "border-radius:4px; padding:2px 6px; font-size:11px; font-weight:700;"
            )
            d_lbl = QLabel(desc)
            d_lbl.setWordWrap(True)
            d_lbl.setStyleSheet("background:transparent; border:none; color:#8B97AB; font-size:11px;")
            cl.addWidget(k_lbl)
            cl.addWidget(d_lbl, 1)
            lay.addWidget(cell)
        return card

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.FocusIn:
            self.activated.emit(self)
        return super().eventFilter(obj, event)

    def mousePressEvent(self, event: Any) -> None:
        self.activated.emit(self)
        super().mousePressEvent(event)

    def set_active_visual(self, active: bool) -> None:
        self.setProperty("active", "true" if active else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def _sync_prompt_context(self) -> None:
        short = shorten_path(self.session.cwd, 52)
        self.cwd_btn.setText(short)
        self.cwd_btn.setToolTip(f"Click to change working directory\n{self.session.cwd}")
        self.prompt_cwd_lbl.setText(f"📁 {short}")
        self.prompt_cwd_lbl.setToolTip(self.session.cwd)

        branch = self.session.git_branch
        self.git_badge.setText(f"⎇ {branch}" if branch else "")
        self.git_badge.setVisible(bool(branch))
        self.prompt_git_lbl.setText(f"⎇ {branch}" if branch else "")
        self.prompt_git_lbl.setVisible(bool(branch))

        self.prompt_shell_lbl.setText(self.session.shell_id.upper())
        self.title_changed.emit(Path(self.session.cwd).name or self.session.cwd, self.session.shell_id)

    def _on_shell_changed(self) -> None:
        sh_id = str(self.shell_combo.currentData() or "powershell")
        self.session.shell_id = sh_id
        self._sync_prompt_context()

    def _browse_cwd(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Select Working Directory", self.session.cwd)
        if chosen:
            self.session.set_cwd(chosen)
            self._sync_prompt_context()

    def set_command_text(self, text: str, focus: bool = True) -> None:
        self.input_edit.setPlainText(text)
        cur = self.input_edit.textCursor()
        cur.movePosition(QTextCursor.MoveOperation.End)
        self.input_edit.setTextCursor(cur)
        if focus:
            self.input_edit.setFocus()

    def run_current_input(self) -> None:
        cmd = self.input_edit.toPlainText().strip()
        if not cmd:
            return
        self.input_edit.clear()
        self.execute_command(cmd)

    def execute_command(self, command: str) -> None:
        cmd = (command or "").strip()
        if not cmd:
            return
        if self._active_thread is not None:
            self.status_lbl.setText("Wait for current command or Stop (Ctrl+C)")
            self.status_lbl.setStyleSheet("color:#FBBF24; font-size:11px; font-weight:600;")
            return

        self.activated.emit(self)
        self._history_idx = -1
        self._draft_input = ""
        self.empty_card.setVisible(False)

        self.session.refresh_git()
        pending_block = CommandBlock(
            id="pending",
            session_id=self.session.session_id,
            shell=self.session.shell_id,
            cwd=self.session.cwd,
            git_branch=self.session.git_branch,
            command=cmd,
            output="",
            exit_code=None,
            started_at="",
            status="running",
        )
        card = CommandBlockCard(
            pending_block,
            show_timestamp=bool(self.engine.settings.get("show_timestamps", True)),
            compact=bool(self.engine.settings.get("compact_blocks", False)),
            font_family=str(self.engine.settings.get("font_family", "Cascadia Code")),
            font_size=int(self.engine.settings.get("font_size", 11)),
        )
        card.rerun_requested.connect(self.execute_command)
        card.bookmark_toggled.connect(self._on_block_bookmark)

        # Insert before trailing stretch
        insert_pos = max(0, self.stream_layout.count() - 1)
        self.stream_layout.insertWidget(insert_pos, card)
        self._cards.append(card)
        self._active_card = card
        self._update_block_count()
        self._scroll_to_bottom()

        handle = RunningCommandHandle()
        self._active_handle = handle
        self.stop_btn.setEnabled(True)
        self.run_btn.setEnabled(False)
        self.status_lbl.setText(f"Running ({self.session.shell_id})...")
        self.status_lbl.setStyleSheet("color:#38BDF8; font-size:11px; font-weight:700;")

        thread = QThread(self)
        worker = CommandWorker(self.session, cmd, handle)
        worker.moveToThread(thread)

        thread.started.connect(worker.run)
        worker.chunk_received.connect(self._on_chunk)
        worker.finished_block.connect(self._on_finished)
        worker.finished_block.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(self._cleanup_thread)

        self._active_thread = thread
        self._active_worker = worker
        thread.start()

    def _on_chunk(self, chunk: str) -> None:
        if self._active_card is not None:
            self._active_card.append_chunk(chunk)
            self._scroll_to_bottom()

    def _on_finished(self, block: CommandBlock, new_cwd: str) -> None:
        if self._active_card is not None:
            self._active_card.finalize_block(block)
        self._sync_prompt_context()
        self.stop_btn.setEnabled(False)
        self.run_btn.setEnabled(True)

        if block.status == "cancelled":
            self.status_lbl.setText("Cancelled")
            self.status_lbl.setStyleSheet("color:#FBBF24; font-size:11px; font-weight:600;")
        elif block.exit_code == 0:
            self.status_lbl.setText(f"Done ({format_duration_ms(block.duration_ms)})")
            self.status_lbl.setStyleSheet("color:#34D399; font-size:11px; font-weight:600;")
        else:
            self.status_lbl.setText(f"Exit {block.exit_code} ({format_duration_ms(block.duration_ms)})")
            self.status_lbl.setStyleSheet("color:#FCA5A5; font-size:11px; font-weight:600;")

        self._scroll_to_bottom()
        self.history_updated.emit()

    def _cleanup_thread(self) -> None:
        self._active_handle = None
        self._active_worker = None
        self._active_card = None
        if self._active_thread is not None:
            self._active_thread.deleteLater()
            self._active_thread = None

    def cancel_running(self) -> None:
        if self._active_handle is not None:
            self._active_handle.cancel()
            self.status_lbl.setText("Stopping...")
            self.status_lbl.setStyleSheet("color:#F59E0B; font-size:11px; font-weight:700;")

    def _on_block_bookmark(self, block_id: str, bookmarked: bool) -> None:
        if block_id and block_id != "pending":
            self.engine.db.set_bookmark(block_id, bookmarked)
            self.history_updated.emit()

    def clear_blocks(self) -> None:
        for card in self._cards:
            card.setParent(None)
            card.deleteLater()
        self._cards.clear()
        self.empty_card.setVisible(True)
        self._update_block_count()

    def apply_settings_to_blocks(self) -> None:
        show_ts = bool(self.engine.settings.get("show_timestamps", True))
        font_family = str(self.engine.settings.get("font_family", "Cascadia Code"))
        font_size = int(self.engine.settings.get("font_size", 11))
        for card in self._cards:
            card.set_display_options(show_ts, font_family, font_size)

    def _update_block_count(self) -> None:
        n = len(self._cards)
        self.block_count_lbl.setText(f"{n} block" if n == 1 else f"{n} blocks")

    def _scroll_to_bottom(self) -> None:
        QTimer.singleShot(
            15,
            lambda: self.scroll_area.verticalScrollBar().setValue(
                self.scroll_area.verticalScrollBar().maximum()
            ),
        )

    def _nav_history_up(self) -> None:
        if self._history_idx == -1:
            self._history_cache = self.engine.db.get_recent_commands(limit=150)
            self._draft_input = self.input_edit.toPlainText()
        if not self._history_cache:
            return
        if self._history_idx + 1 < len(self._history_cache):
            self._history_idx += 1
            self.set_command_text(self._history_cache[self._history_idx], focus=True)

    def _nav_history_down(self) -> None:
        if self._history_idx <= -1:
            return
        self._history_idx -= 1
        if self._history_idx == -1:
            self.set_command_text(self._draft_input, focus=True)
        else:
            self.set_command_text(self._history_cache[self._history_idx], focus=True)

    def _trigger_tab_complete(self) -> None:
        raw = self.input_edit.toPlainText()
        matches = self.engine.completion.complete_path(raw, self.session.cwd, limit=18)
        if not matches:
            return
        if len(matches) == 1:
            self.set_command_text(matches[0]["insert_text"], focus=True)
            return
        menu = QMenu(self)
        for m in matches:
            icon = "📁" if m["kind"] == "dir" else "📄"
            act = menu.addAction(f"{icon}  {m['label']}")
            insert_val = m["insert_text"]
            act.triggered.connect(lambda _checked=False, txt=insert_val: self.set_command_text(txt, focus=True))
        global_pos = self.input_edit.mapToGlobal(QPoint(12, -min(260, len(matches) * 26 + 12)))
        menu.exec(global_pos)

    def _open_history_search(self) -> None:
        dlg = HistorySearchDialog(self.engine, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.chosen_command:
            if dlg.run_immediately:
                self.execute_command(dlg.chosen_command)
            else:
                self.set_command_text(dlg.chosen_command, focus=True)


# =============================================================================
# Workspace Tab (Supports Single, Horizontal Split, Vertical Split)
# =============================================================================


class WorkspaceTab(QWidget):
    active_pane_changed = Signal(object)
    history_updated = Signal()
    title_updated = Signal(object, str, str)
    palette_requested = Signal()

    def __init__(
        self,
        engine: WarpEngine,
        shell_id: Optional[str] = None,
        cwd: Optional[str] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.engine = engine
        self.split_mode = "single"  # single | horizontal | vertical

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(0)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(6)
        lay.addWidget(self.splitter, 1)

        self.primary_pane = self._make_pane(shell_id=shell_id, cwd=cwd)
        self.secondary_pane: Optional[TerminalPane] = None
        self.splitter.addWidget(self.primary_pane)
        self.active_pane: TerminalPane = self.primary_pane
        self.primary_pane.set_active_visual(True)

    def _make_pane(self, shell_id: Optional[str] = None, cwd: Optional[str] = None) -> TerminalPane:
        pane = TerminalPane(self.engine, shell_id=shell_id, cwd=cwd, parent=self)
        pane.activated.connect(self._on_pane_activated)
        pane.history_updated.connect(self.history_updated.emit)
        pane.palette_requested.connect(self.palette_requested.emit)
        pane.title_changed.connect(
            lambda folder, sh, p=pane: self._on_pane_title(p, folder, sh)
        )
        return pane

    def _on_pane_activated(self, pane: TerminalPane) -> None:
        self.active_pane = pane
        self.primary_pane.set_active_visual(pane is self.primary_pane)
        if self.secondary_pane is not None:
            self.secondary_pane.set_active_visual(pane is self.secondary_pane)
        self.active_pane_changed.emit(pane)

    def _on_pane_title(self, pane: TerminalPane, folder: str, sh: str) -> None:
        if pane is self.primary_pane:
            self.title_updated.emit(self, folder, sh)

    def set_split_mode(self, mode: str) -> None:
        if mode == self.split_mode:
            return
        self.split_mode = mode
        if mode == "single":
            if self.secondary_pane is not None:
                self.secondary_pane.cancel_running()
                self.secondary_pane.setParent(None)
                self.secondary_pane.deleteLater()
                self.secondary_pane = None
            self._on_pane_activated(self.primary_pane)
            return

        orientation = (
            Qt.Orientation.Horizontal if mode == "horizontal" else Qt.Orientation.Vertical
        )
        self.splitter.setOrientation(orientation)
        if self.secondary_pane is None:
            self.secondary_pane = self._make_pane(
                shell_id=self.primary_pane.session.shell_id,
                cwd=self.primary_pane.session.cwd,
            )
            self.splitter.addWidget(self.secondary_pane)
        self.splitter.setSizes([1000, 1000])
        self._on_pane_activated(self.primary_pane)

    def all_panes(self) -> List[TerminalPane]:
        panes = [self.primary_pane]
        if self.secondary_pane is not None:
            panes.append(self.secondary_pane)
        return panes

    def cancel_all(self) -> None:
        for p in self.all_panes():
            p.cancel_running()


# =============================================================================
# Right Collapsible Side Panel (Workflows, History & Bookmarks, System, Settings)
# =============================================================================


class SidePanel(QFrame):
    run_command_requested = Signal(str, str)     # command, preferred_shell
    insert_command_requested = Signal(str)
    open_shell_tab_requested = Signal(str)       # shell_id
    settings_applied = Signal()

    def __init__(self, engine: WarpEngine, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("SideDrawer")
        self.engine = engine
        self.setFixedWidth(372)
        self._history_bookmarked_only = False

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 12)
        root.setSpacing(10)

        # Drawer Segmented Navigation
        nav_row = QHBoxLayout()
        nav_row.setSpacing(4)
        self._nav_buttons: Dict[str, QPushButton] = {}
        for key, label in [
            ("workflows", "Workflows"),
            ("history", "History"),
            ("system", "System"),
            ("settings", "Settings"),
        ]:
            btn = QPushButton(label)
            btn.setObjectName("SegBtn")
            btn.clicked.connect(lambda _c=False, k=key: self.select_section(k))
            nav_row.addWidget(btn, 1)
            self._nav_buttons[key] = btn
        root.addLayout(nav_row)

        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

        self._workflows_page = self._build_workflows_page()
        self._history_page = self._build_history_page()
        self._system_page = self._build_system_page()
        self._settings_page = self._build_settings_page()

        self.stack.addWidget(self._workflows_page)
        self.stack.addWidget(self._history_page)
        self.stack.addWidget(self._system_page)
        self.stack.addWidget(self._settings_page)

        self._section_index = {
            "workflows": 0,
            "history": 1,
            "system": 2,
            "settings": 3,
        }

        self.select_section("workflows")
        self.refresh_workflows()
        self.refresh_history()
        self.refresh_system()

        # Live psutil telemetry timer
        self._sys_timer = QTimer(self)
        self._sys_timer.setInterval(2500)
        self._sys_timer.timeout.connect(self.refresh_system)
        self._sys_timer.start()

    def select_section(self, key: str) -> None:
        idx = self._section_index.get(key, 0)
        self.stack.setCurrentIndex(idx)
        for k, btn in self._nav_buttons.items():
            btn.setProperty("active", "true" if k == key else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if key == "history":
            self.refresh_history()
        elif key == "system":
            self.refresh_system()
        elif key == "workflows":
            self.refresh_workflows()

    # -- Workflows Page --------------------------------------------------------

    def _build_workflows_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        hdr = QHBoxLayout()
        title = QLabel("Saved Workflows")
        title.setStyleSheet("font-size:13px; font-weight:700;")
        hdr.addWidget(title)
        hdr.addStretch(1)
        new_btn = QPushButton("+ New")
        new_btn.setObjectName("AccentBtn")
        new_btn.setStyleSheet("padding:4px 10px; font-size:11px;")
        new_btn.clicked.connect(self._create_workflow)
        hdr.addWidget(new_btn)
        lay.addLayout(hdr)

        sub = QLabel("Reusable local command templates with {{parameter}} prompts.")
        sub.setWordWrap(True)
        sub.setStyleSheet("color:#7D899E; font-size:11px;")
        lay.addWidget(sub)

        self.wf_search = QLineEdit()
        self.wf_search.setPlaceholderText("Filter workflows by name, tag, or command...")
        self.wf_search.textChanged.connect(lambda _t: self.refresh_workflows())
        lay.addWidget(self.wf_search)

        self.wf_scroll = QScrollArea()
        self.wf_scroll.setWidgetResizable(True)
        self.wf_host = QWidget()
        self.wf_list_lay = QVBoxLayout(self.wf_host)
        self.wf_list_lay.setContentsMargins(0, 0, 2, 0)
        self.wf_list_lay.setSpacing(8)
        self.wf_list_lay.addStretch(1)
        self.wf_scroll.setWidget(self.wf_host)
        lay.addWidget(self.wf_scroll, 1)
        return page

    def refresh_workflows(self) -> None:
        while self.wf_list_lay.count() > 1:
            item = self.wf_list_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        wfs = self.engine.db.list_workflows(search=self.wf_search.text())
        if not wfs:
            lbl = QLabel("No workflows found. Click '+ New' to save a command template.")
            lbl.setWordWrap(True)
            lbl.setStyleSheet("color:#6B778D; padding:14px 4px; font-size:12px;")
            self.wf_list_lay.insertWidget(0, lbl)
            return

        for wf in wfs:
            card = QFrame()
            card.setObjectName("InfoCard")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(10, 9, 10, 9)
            cl.setSpacing(6)

            top = QHBoxLayout()
            name_lbl = QLabel(wf.name)
            name_lbl.setStyleSheet("font-size:12px; font-weight:700; color:#F1F5F9;")
            top.addWidget(name_lbl, 1)

            sh_badge = QLabel(wf.shell.upper())
            sh_badge.setStyleSheet(
                "background:#192231; color:#94A3B8; border-radius:4px; "
                "padding:1px 6px; font-size:10px; font-weight:700;"
            )
            top.addWidget(sh_badge)
            cl.addLayout(top)

            cmd_lbl = QLabel(wf.command)
            cmd_lbl.setWordWrap(True)
            cmd_lbl.setStyleSheet(
                'background:#0B0E13; color:#38BDF8; border:1px solid #1E2736; border-radius:5px; '
                'padding:5px 7px; font-family:"Cascadia Code", Consolas, monospace; font-size:11px;'
            )
            cl.addWidget(cmd_lbl)

            if wf.description:
                desc_lbl = QLabel(wf.description)
                desc_lbl.setWordWrap(True)
                desc_lbl.setStyleSheet("color:#8B97AB; font-size:11px;")
                cl.addWidget(desc_lbl)

            params = extract_workflow_params(wf.command)
            if params:
                p_lbl = QLabel("Params: " + ", ".join(f"{{{{{p}}}}}" for p in params))
                p_lbl.setStyleSheet("color:#C4B5FD; font-size:10px; font-weight:600;")
                cl.addWidget(p_lbl)

            btn_row = QHBoxLayout()
            btn_row.setSpacing(5)
            run_btn = QPushButton("Run")
            run_btn.setStyleSheet("padding:3px 9px; font-size:11px; color:#34D399; border-color:#1E4D38;")
            run_btn.clicked.connect(lambda _c=False, w=wf: self.trigger_workflow(w))
            ins_btn = QPushButton("Insert")
            ins_btn.setStyleSheet("padding:3px 8px; font-size:11px;")
            ins_btn.clicked.connect(lambda _c=False, w=wf: self.insert_command_requested.emit(w.command))
            edit_btn = QPushButton("Edit")
            edit_btn.setStyleSheet("padding:3px 8px; font-size:11px;")
            edit_btn.clicked.connect(lambda _c=False, w=wf: self._edit_workflow(w))
            del_btn = QPushButton("✕")
            del_btn.setFixedWidth(26)
            del_btn.setToolTip("Delete workflow")
            del_btn.setStyleSheet("padding:3px; font-size:11px; color:#FCA5A5;")
            del_btn.clicked.connect(lambda _c=False, wid=wf.id: self._delete_workflow(wid))

            btn_row.addWidget(run_btn)
            btn_row.addWidget(ins_btn)
            btn_row.addStretch(1)
            btn_row.addWidget(edit_btn)
            btn_row.addWidget(del_btn)
            cl.addLayout(btn_row)

            self.wf_list_lay.insertWidget(self.wf_list_lay.count() - 1, card)

    def trigger_workflow(self, wf: WorkflowTemplate) -> None:
        params = extract_workflow_params(wf.command)
        if params:
            dlg = WorkflowParamsDialog(wf, parent=self)
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return
            if dlg.run_now:
                self.run_command_requested.emit(dlg.rendered_command, wf.shell)
            else:
                self.insert_command_requested.emit(dlg.rendered_command)
        else:
            self.run_command_requested.emit(wf.command, wf.shell)

    def _create_workflow(self) -> None:
        dlg = WorkflowEditorDialog(self.engine.list_shells(), parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            v = dlg.values()
            self.engine.db.save_workflow(**v)
            self.refresh_workflows()

    def _edit_workflow(self, wf: WorkflowTemplate) -> None:
        dlg = WorkflowEditorDialog(self.engine.list_shells(), workflow=wf, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            v = dlg.values()
            self.engine.db.save_workflow(workflow_id=wf.id, **v)
            self.refresh_workflows()

    def _delete_workflow(self, wf_id: str) -> None:
        self.engine.db.delete_workflow(wf_id)
        self.refresh_workflows()

    # -- History & Bookmarks Page ----------------------------------------------

    def _build_history_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        hdr = QHBoxLayout()
        title = QLabel("History & Bookmarks")
        title.setStyleSheet("font-size:13px; font-weight:700;")
        hdr.addWidget(title)
        hdr.addStretch(1)
        clr_btn = QPushButton("Clear")
        clr_btn.setToolTip("Clear non-bookmarked command history")
        clr_btn.setStyleSheet("padding:3px 9px; font-size:11px;")
        clr_btn.clicked.connect(self._clear_history)
        hdr.addWidget(clr_btn)
        lay.addLayout(hdr)

        filt_row = QHBoxLayout()
        filt_row.setSpacing(6)
        self.hist_all_btn = QPushButton("All Commands")
        self.hist_all_btn.setObjectName("SegBtn")
        self.hist_all_btn.setProperty("active", "true")
        self.hist_all_btn.clicked.connect(lambda: self._set_history_filter(False))

        self.hist_bm_btn = QPushButton("★ Bookmarked")
        self.hist_bm_btn.setObjectName("SegBtn")
        self.hist_bm_btn.clicked.connect(lambda: self._set_history_filter(True))

        filt_row.addWidget(self.hist_all_btn, 1)
        filt_row.addWidget(self.hist_bm_btn, 1)
        lay.addLayout(filt_row)

        self.hist_search = QLineEdit()
        self.hist_search.setPlaceholderText("Search real executed commands...")
        self.hist_search.textChanged.connect(lambda _t: self.refresh_history())
        lay.addWidget(self.hist_search)

        self.hist_scroll = QScrollArea()
        self.hist_scroll.setWidgetResizable(True)
        self.hist_host = QWidget()
        self.hist_list_lay = QVBoxLayout(self.hist_host)
        self.hist_list_lay.setContentsMargins(0, 0, 2, 0)
        self.hist_list_lay.setSpacing(7)
        self.hist_list_lay.addStretch(1)
        self.hist_scroll.setWidget(self.hist_host)
        lay.addWidget(self.hist_scroll, 1)
        return page

    def _set_history_filter(self, bookmarked_only: bool) -> None:
        self._history_bookmarked_only = bookmarked_only
        self.hist_all_btn.setProperty("active", "false" if bookmarked_only else "true")
        self.hist_bm_btn.setProperty("active", "true" if bookmarked_only else "false")
        for b in (self.hist_all_btn, self.hist_bm_btn):
            b.style().unpolish(b)
            b.style().polish(b)
        self.refresh_history()

    def refresh_history(self) -> None:
        while self.hist_list_lay.count() > 1:
            item = self.hist_list_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        blocks = self.engine.db.get_history(
            search=self.hist_search.text(),
            bookmarked_only=self._history_bookmarked_only,
            limit=80,
        )
        if not blocks:
            msg = (
                "No bookmarked blocks yet. Click ★ on any executed command block to pin it here."
                if self._history_bookmarked_only
                else "No commands executed yet. Run a real command in the terminal to build your searchable local log."
            )
            lbl = QLabel(msg)
            lbl.setWordWrap(True)
            lbl.setStyleSheet("color:#6B778D; padding:16px 6px; font-size:12px;")
            self.hist_list_lay.insertWidget(0, lbl)
            return

        for b in blocks:
            card = QFrame()
            card.setObjectName("InfoCard")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(9, 8, 9, 8)
            cl.setSpacing(5)

            meta = QHBoxLayout()
            ec_ok = b.exit_code == 0
            dot_color = "#34D399" if ec_ok else "#F87171"
            ec_lbl = QLabel(f"● {b.exit_code if b.exit_code is not None else '?'}")
            ec_lbl.setStyleSheet(f"color:{dot_color}; font-size:10px; font-weight:700;")
            meta.addWidget(ec_lbl)

            sh_lbl = QLabel(b.shell.upper())
            sh_lbl.setStyleSheet("color:#94A3B8; font-size:10px; font-weight:700;")
            meta.addWidget(sh_lbl)

            meta.addStretch(1)
            ts_lbl = QLabel(f"{local_time_short(b.started_at)} • {format_duration_ms(b.duration_ms)}")
            ts_lbl.setStyleSheet("color:#6B778D; font-size:10px;")
            meta.addWidget(ts_lbl)
            cl.addLayout(meta)

            cmd_lbl = QLabel(b.command)
            cmd_lbl.setWordWrap(True)
            cmd_lbl.setStyleSheet(
                'font-family:"Cascadia Code", Consolas, monospace; font-size:11px; color:#E6EDF7;'
            )
            cl.addWidget(cmd_lbl)

            cwd_lbl = QLabel(shorten_path(b.cwd, 42))
            cwd_lbl.setStyleSheet("color:#6B778D; font-size:10px;")
            cl.addWidget(cwd_lbl)

            actions = QHBoxLayout()
            actions.setSpacing(5)
            rerun_b = QPushButton("Re-run")
            rerun_b.setStyleSheet("padding:2px 8px; font-size:11px;")
            rerun_b.clicked.connect(lambda _c=False, cmd=b.command, sh=b.shell: self.run_command_requested.emit(cmd, sh))
            ins_b = QPushButton("Insert")
            ins_b.setStyleSheet("padding:2px 8px; font-size:11px;")
            ins_b.clicked.connect(lambda _c=False, cmd=b.command: self.insert_command_requested.emit(cmd))
            star_b = QPushButton("★" if b.bookmarked else "☆")
            star_b.setFixedWidth(26)
            star_b.setStyleSheet(
                f"padding:2px; font-size:11px; color:{'#FBBF24' if b.bookmarked else '#8B97AB'};"
            )
            star_b.clicked.connect(lambda _c=False, bid=b.id: self._toggle_hist_bm(bid))
            actions.addWidget(rerun_b)
            actions.addWidget(ins_b)
            actions.addStretch(1)
            actions.addWidget(star_b)
            cl.addLayout(actions)

            self.hist_list_lay.insertWidget(self.hist_list_lay.count() - 1, card)

    def _toggle_hist_bm(self, block_id: str) -> None:
        self.engine.db.toggle_bookmark(block_id)
        self.refresh_history()

    def _clear_history(self) -> None:
        self.engine.db.clear_history(keep_bookmarked=True)
        self.refresh_history()

    # -- System & Shells Page --------------------------------------------------

    def _build_system_page(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(0, 0, 2, 0)
        lay.setSpacing(10)

        # Live telemetry card
        tel_card = QFrame()
        tel_card.setObjectName("InfoCard")
        tl = QVBoxLayout(tel_card)
        tl.setContentsMargins(12, 10, 12, 12)
        tl.setSpacing(8)

        t_hdr = QLabel("Live Host Telemetry (psutil)")
        t_hdr.setStyleSheet("font-size:12px; font-weight:700;")
        tl.addWidget(t_hdr)

        self.cpu_lbl = QLabel("CPU: --%")
        self.cpu_lbl.setStyleSheet("font-size:11px; color:#94A3B8;")
        self.cpu_bar = QProgressBar()
        self.cpu_bar.setRange(0, 100)
        self.cpu_bar.setTextVisible(False)
        tl.addWidget(self.cpu_lbl)
        tl.addWidget(self.cpu_bar)

        self.ram_lbl = QLabel("Memory: -- / -- GB")
        self.ram_lbl.setStyleSheet("font-size:11px; color:#94A3B8;")
        self.ram_bar = QProgressBar()
        self.ram_bar.setRange(0, 100)
        self.ram_bar.setTextVisible(False)
        tl.addWidget(self.ram_lbl)
        tl.addWidget(self.ram_bar)

        self.disk_lbl = QLabel("System Drive: --%")
        self.disk_lbl.setStyleSheet("font-size:11px; color:#94A3B8;")
        self.disk_bar = QProgressBar()
        self.disk_bar.setRange(0, 100)
        self.disk_bar.setTextVisible(False)
        tl.addWidget(self.disk_lbl)
        tl.addWidget(self.disk_bar)

        self.host_meta_lbl = QLabel()
        self.host_meta_lbl.setWordWrap(True)
        self.host_meta_lbl.setStyleSheet("color:#7D899E; font-size:11px; padding-top:4px;")
        tl.addWidget(self.host_meta_lbl)

        lay.addWidget(tel_card)

        # Detected Shells card
        sh_card = QFrame()
        sh_card.setObjectName("InfoCard")
        sl = QVBoxLayout(sh_card)
        sl.setContentsMargins(12, 10, 12, 12)
        sl.setSpacing(8)

        sh_hdr = QLabel("Detected Windows Shells")
        sh_hdr.setStyleSheet("font-size:12px; font-weight:700;")
        sl.addWidget(sh_hdr)

        for sh in self.engine.list_shells():
            row_frame = QFrame()
            row_frame.setObjectName("ShellRow")
            row_frame.setStyleSheet("QFrame#ShellRow { background:#0D1118; border:1px solid #1E2736; border-radius:6px; }")
            rl = QHBoxLayout(row_frame)
            rl.setContentsMargins(9, 7, 9, 7)
            rl.setSpacing(8)

            info_col = QVBoxLayout()
            info_col.setSpacing(2)
            n_lbl = QLabel(f"● {sh.name}")
            n_lbl.setStyleSheet(f"background:transparent; border:none; color:{sh.badge_color}; font-size:12px; font-weight:700;")
            p_lbl = QLabel(shorten_path(sh.executable, 36))
            p_lbl.setToolTip(sh.executable)
            p_lbl.setStyleSheet("background:transparent; border:none; color:#7D899E; font-size:10px;")
            info_col.addWidget(n_lbl)
            info_col.addWidget(p_lbl)
            rl.addLayout(info_col, 1)

            open_btn = QPushButton("+ Tab")
            open_btn.setFixedWidth(54)
            open_btn.setStyleSheet("padding:3px 6px; font-size:11px;")
            open_btn.clicked.connect(lambda _c=False, sid=sh.id: self.open_shell_tab_requested.emit(sid))
            rl.addWidget(open_btn)
            sl.addWidget(row_frame)

        lay.addWidget(sh_card)

        # Local MCP Server card
        mcp_card = QFrame()
        mcp_card.setObjectName("InfoCard")
        ml = QVBoxLayout(mcp_card)
        ml.setContentsMargins(12, 10, 12, 12)
        ml.setSpacing(6)

        m_hdr = QLabel("Local MCP Server (JSON-RPC 2.0 Stdio)")
        m_hdr.setStyleSheet("font-size:12px; font-weight:700;")
        ml.addWidget(m_hdr)

        cli_path = str(Path(__file__).resolve().parent / "cli.py")
        m_cmd = QLabel(f'python "{cli_path}" --mcp')
        m_cmd.setWordWrap(True)
        m_cmd.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        m_cmd.setStyleSheet(
            'background:#0B0E13; color:#34D399; border:1px solid #1E2736; border-radius:5px; '
            'padding:6px; font-family:Consolas, monospace; font-size:10px;'
        )
        ml.addWidget(m_cmd)

        m_tools = QLabel("Tools: list_shells • search_history • list_workflows • save_workflow • run_command (approval-gated)")
        m_tools.setWordWrap(True)
        m_tools.setStyleSheet("color:#8B97AB; font-size:11px;")
        ml.addWidget(m_tools)
        lay.addWidget(mcp_card)

        lay.addStretch(1)
        scroll.setWidget(host)
        return scroll

    def refresh_system(self) -> None:
        snap = self.engine.get_system_snapshot()
        self.cpu_lbl.setText(f"CPU Usage:  {snap.cpu_percent:.1f}%")
        self.cpu_bar.setValue(int(round(snap.cpu_percent)))
        self.ram_lbl.setText(f"Memory:  {snap.ram_used_gb:.2f} / {snap.ram_total_gb:.2f} GB ({snap.ram_percent:.1f}%)")
        self.ram_bar.setValue(int(round(snap.ram_percent)))
        self.disk_lbl.setText(f"System Drive:  {snap.disk_used_gb:.1f} / {snap.disk_total_gb:.1f} GB ({snap.disk_percent:.1f}%)")
        self.disk_bar.setValue(int(round(snap.disk_percent)))

        hrs = snap.uptime_sec // 3600
        mins = (snap.uptime_sec % 3600) // 60
        self.host_meta_lbl.setText(
            f"Host: {snap.hostname}  •  User: {snap.username}\n"
            f"OS: {snap.os_info}  •  Uptime: {hrs}h {mins}m"
        )

    # -- Settings Page ---------------------------------------------------------

    def _build_settings_page(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(0, 0, 2, 0)
        lay.setSpacing(10)

        hdr = QLabel("Settings & Appearance")
        hdr.setStyleSheet("font-size:13px; font-weight:700;")
        lay.addWidget(hdr)

        # Shell & Typography card
        card1 = QFrame()
        card1.setObjectName("InfoCard")
        f1 = QFormLayout(card1)
        f1.setContentsMargins(12, 12, 12, 12)
        f1.setSpacing(10)

        self.set_shell_combo = QComboBox()
        for sh in self.engine.list_shells():
            self.set_shell_combo.addItem(sh.name, sh.id)
        f1.addRow("Default Shell:", self.set_shell_combo)

        self.set_font_combo = QComboBox()
        for fam in ["Cascadia Code", "Consolas", "JetBrains Mono", "Fira Code", "Courier New"]:
            self.set_font_combo.addItem(fam, fam)
        f1.addRow("Font Family:", self.set_font_combo)

        self.set_font_size = QSpinBox()
        self.set_font_size.setRange(8, 20)
        self.set_font_size.setSuffix(" pt")
        f1.addRow("Font Size:", self.set_font_size)

        self.set_scrollback = QSpinBox()
        self.set_scrollback.setRange(200, 50000)
        self.set_scrollback.setSingleStep(500)
        self.set_scrollback.setSuffix(" lines")
        f1.addRow("Scrollback:", self.set_scrollback)

        lay.addWidget(card1)

        # Dark Theme Accent Palette card
        card2 = QFrame()
        card2.setObjectName("InfoCard")
        c2l = QVBoxLayout(card2)
        c2l.setContentsMargins(12, 10, 12, 12)
        c2l.setSpacing(8)
        c2_hdr = QLabel("Dark Theme Accent Palette")
        c2_hdr.setStyleSheet("font-size:12px; font-weight:700;")
        c2l.addWidget(c2_hdr)

        self._accent_btns: Dict[str, QPushButton] = {}
        self._selected_accent = str(self.engine.settings.get("theme_accent", "obsidian"))
        grid = QGridLayout()
        grid.setSpacing(6)
        for i, (key, meta) in enumerate(THEME_ACCENTS.items()):
            btn = QPushButton(f"●  {meta['label']}")
            btn.setStyleSheet(
                f"QPushButton {{ text-align:left; padding:7px 10px; background:{meta['canvas']}; "
                f"color:{meta['accent']}; border:1px solid {meta['border']}; border-radius:6px; font-weight:700; }}"
                f"QPushButton:hover {{ border-color:{meta['accent']}; }}"
            )
            btn.clicked.connect(lambda _c=False, k=key: self._pick_accent(k))
            self._accent_btns[key] = btn
            grid.addWidget(btn, i // 2, i % 2)
        c2l.addLayout(grid)
        lay.addWidget(card2)

        # Behavior toggles
        card3 = QFrame()
        card3.setObjectName("InfoCard")
        c3l = QVBoxLayout(card3)
        c3l.setContentsMargins(12, 10, 12, 12)
        c3l.setSpacing(8)

        c3_hdr = QLabel("Terminal Behavior")
        c3_hdr.setStyleSheet("font-size:12px; font-weight:700;")
        c3l.addWidget(c3_hdr)

        self.chk_timestamps = QCheckBox("Show timestamps on command blocks")
        self.chk_compact = QCheckBox("Compact block header spacing")
        self.chk_side_panel = QCheckBox("Open side panel on startup")
        c3l.addWidget(self.chk_timestamps)
        c3l.addWidget(self.chk_compact)
        c3l.addWidget(self.chk_side_panel)
        lay.addWidget(card3)

        # Save / Reset row
        btn_row = QHBoxLayout()
        reset_btn = QPushButton("Reset Defaults")
        reset_btn.clicked.connect(self._reset_settings)
        save_btn = QPushButton("Apply && Save")
        save_btn.setObjectName("AccentBtn")
        save_btn.clicked.connect(self._save_settings)
        btn_row.addWidget(reset_btn)
        btn_row.addStretch(1)
        btn_row.addWidget(save_btn)
        lay.addLayout(btn_row)

        self.settings_status_lbl = QLabel("")
        self.settings_status_lbl.setStyleSheet("color:#34D399; font-size:11px;")
        lay.addWidget(self.settings_status_lbl)

        lay.addStretch(1)
        scroll.setWidget(host)
        self._load_settings_into_form()
        return scroll

    def _load_settings_into_form(self) -> None:
        cfg = self.engine.settings.all()
        idx = self.set_shell_combo.findData(cfg.get("default_shell"))
        if idx >= 0:
            self.set_shell_combo.setCurrentIndex(idx)
        fidx = self.set_font_combo.findData(cfg.get("font_family"))
        if fidx >= 0:
            self.set_font_combo.setCurrentIndex(fidx)
        self.set_font_size.setValue(int(cfg.get("font_size", 11)))
        self.set_scrollback.setValue(int(cfg.get("scrollback_limit", 4000)))
        self.chk_timestamps.setChecked(bool(cfg.get("show_timestamps", True)))
        self.chk_compact.setChecked(bool(cfg.get("compact_blocks", False)))
        self.chk_side_panel.setChecked(bool(cfg.get("show_side_panel", True)))
        self._selected_accent = str(cfg.get("theme_accent", "obsidian"))
        self._highlight_accent_buttons()

    def _pick_accent(self, accent_key: str) -> None:
        self._selected_accent = accent_key
        self._highlight_accent_buttons()
        self._save_settings()

    def _highlight_accent_buttons(self) -> None:
        for key, btn in self._accent_btns.items():
            meta = THEME_ACCENTS[key]
            border = meta["accent"] if key == self._selected_accent else meta["border"]
            bw = "2px" if key == self._selected_accent else "1px"
            btn.setStyleSheet(
                f"QPushButton {{ text-align:left; padding:7px 10px; background:{meta['canvas']}; "
                f"color:{meta['accent']}; border:{bw} solid {border}; border-radius:6px; font-weight:700; }}"
            )

    def _save_settings(self) -> None:
        self.engine.settings.save(
            {
                "default_shell": str(self.set_shell_combo.currentData()),
                "font_family": str(self.set_font_combo.currentData()),
                "font_size": int(self.set_font_size.value()),
                "scrollback_limit": int(self.set_scrollback.value()),
                "theme_accent": self._selected_accent,
                "show_timestamps": self.chk_timestamps.isChecked(),
                "compact_blocks": self.chk_compact.isChecked(),
                "show_side_panel": self.chk_side_panel.isChecked(),
            }
        )
        self.settings_status_lbl.setText("Settings saved to data/settings.json")
        self.settings_applied.emit()

    def _reset_settings(self) -> None:
        self.engine.settings.reset()
        self._load_settings_into_form()
        self.settings_status_lbl.setText("Defaults restored.")
        self.settings_applied.emit()

    def stop_timers(self) -> None:
        self._sys_timer.stop()


# =============================================================================
# Main Window (1440x880)
# =============================================================================


class MainWindow(QMainWindow):
    def __init__(
        self,
        db_path: Optional[Path] = None,
        settings_path: Optional[Path] = None,
    ) -> None:
        super().__init__()
        self.engine = WarpEngine(db_path=db_path, settings_path=settings_path)
        self.setWindowTitle(f"{APP_NAME} — {APP_SUBTITLE}")
        self.resize(1440, 880)
        self.setMinimumSize(1040, 640)

        self._tabs: List[WorkspaceTab] = []
        self._tab_pills: List[QFrame] = []
        self._current_tab_idx: int = -1

        central = QWidget()
        self.setCentralWidget(central)
        main_lay = QVBoxLayout(central)
        main_lay.setContentsMargins(0, 0, 0, 0)
        main_lay.setSpacing(0)

        # Top Bar
        self.top_bar = self._build_top_bar()
        main_lay.addWidget(self.top_bar)

        # Body (Tabs Workspace + Collapsible Side Panel)
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        self.tab_stack = QStackedWidget()
        body.addWidget(self.tab_stack, 1)

        self.side_panel = SidePanel(self.engine, parent=self)
        self.side_panel.run_command_requested.connect(self._run_from_drawer)
        self.side_panel.insert_command_requested.connect(self._insert_from_drawer)
        self.side_panel.open_shell_tab_requested.connect(lambda sid: self.add_tab(shell_id=sid))
        self.side_panel.settings_applied.connect(self._apply_theme_and_settings)
        self.side_panel.setVisible(bool(self.engine.settings.get("show_side_panel", True)))
        body.addWidget(self.side_panel)

        main_lay.addLayout(body, 1)

        # Global Shortcuts
        QShortcut(QKeySequence("Ctrl+P"), self, activated=self.open_command_palette)
        QShortcut(QKeySequence("Ctrl+T"), self, activated=lambda: self.add_tab())
        QShortcut(QKeySequence("Ctrl+Shift+B"), self, activated=self.toggle_side_panel)

        # Apply initial theme & create first tab
        self._apply_theme_and_settings()
        self.add_tab(shell_id=self.engine.settings.get("default_shell"), cwd=os.getcwd())

    def _build_top_bar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("TopBar")
        bar.setFixedHeight(48)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(12, 6, 12, 6)
        lay.setSpacing(8)

        # Brand mark
        brand_box = QFrame()
        brand_box.setObjectName("BrandBadge")
        bl = QHBoxLayout(brand_box)
        bl.setContentsMargins(8, 3, 8, 3)
        bl.setSpacing(6)
        b_ico = QLabel(">_")
        b_ico.setStyleSheet("font-family:Consolas, monospace; font-weight:800; color:#38BDF8; font-size:13px;")
        b_txt = QLabel(APP_NAME)
        b_txt.setObjectName("BrandTitle")
        bl.addWidget(b_ico)
        bl.addWidget(b_txt)
        lay.addWidget(brand_box)

        local_pill = QLabel("LOCAL")
        local_pill.setObjectName("LocalPill")
        local_pill.setToolTip("100% local execution — zero cloud login required")
        lay.addWidget(local_pill)

        # Tab strip container
        self.tab_strip_lay = QHBoxLayout()
        self.tab_strip_lay.setSpacing(5)
        lay.addLayout(self.tab_strip_lay)

        new_tab_btn = QPushButton("+ New Tab")
        new_tab_btn.setToolTip("Open new terminal tab (Ctrl+T)")
        new_tab_btn.setStyleSheet("padding:4px 10px; font-size:12px;")
        new_tab_btn.clicked.connect(lambda: self.add_tab())
        lay.addWidget(new_tab_btn)

        # Shell menu for quick new tab with chosen shell
        shell_menu_btn = QToolButton()
        shell_menu_btn.setText("▾")
        shell_menu_btn.setToolTip("Open tab with specific shell")
        shell_menu_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        sh_menu = QMenu(shell_menu_btn)
        for sh in self.engine.list_shells():
            act = sh_menu.addAction(f"{sh.name}  ({sh.id})")
            act.triggered.connect(lambda _c=False, sid=sh.id: self.add_tab(shell_id=sid))
        shell_menu_btn.setMenu(sh_menu)
        lay.addWidget(shell_menu_btn)

        lay.addStretch(1)

        # Centered Command Palette trigger
        self.palette_btn = QPushButton("🔍  Search commands, workflows, history...      Ctrl+P")
        self.palette_btn.setObjectName("PaletteTrigger")
        self.palette_btn.setMinimumWidth(330)
        self.palette_btn.clicked.connect(self.open_command_palette)
        lay.addWidget(self.palette_btn)

        lay.addStretch(1)

        # Split pane segmented controls
        self.split_btns: Dict[str, QPushButton] = {}
        for mode, label, tip in [
            ("single", "Single", "Single pane layout"),
            ("horizontal", "Split H", "Split tab horizontally (left/right)"),
            ("vertical", "Split V", "Split tab vertically (top/bottom)"),
        ]:
            b = QPushButton(label)
            b.setObjectName("SegBtn")
            b.setToolTip(tip)
            b.clicked.connect(lambda _c=False, m=mode: self.set_split_mode(m))
            lay.addWidget(b)
            self.split_btns[mode] = b

        # Side panel toggle
        self.drawer_btn = QPushButton("Panel")
        self.drawer_btn.setObjectName("SegBtn")
        self.drawer_btn.setToolTip("Toggle side panel (Ctrl+Shift+B)")
        self.drawer_btn.clicked.connect(self.toggle_side_panel)
        lay.addWidget(self.drawer_btn)

        return bar

    def add_tab(self, shell_id: Optional[str] = None, cwd: Optional[str] = None) -> WorkspaceTab:
        target_cwd = cwd
        if target_cwd is None and self._current_tab() is not None:
            target_cwd = self._current_tab().active_pane.session.cwd
        tab = WorkspaceTab(self.engine, shell_id=shell_id, cwd=target_cwd, parent=self)
        tab.history_updated.connect(self.side_panel.refresh_history)
        tab.palette_requested.connect(self.open_command_palette)
        tab.title_updated.connect(self._on_tab_title_updated)

        idx = len(self._tabs)
        self._tabs.append(tab)
        self.tab_stack.addWidget(tab)

        pill = self._create_tab_pill(tab)
        self._tab_pills.append(pill)
        self.tab_strip_lay.addWidget(pill)

        self.select_tab(idx)
        return tab

    def _create_tab_pill(self, tab: WorkspaceTab) -> QFrame:
        pill = QFrame()
        pill.setObjectName("TabPill")
        pl = QHBoxLayout(pill)
        pl.setContentsMargins(8, 3, 6, 3)
        pl.setSpacing(6)

        folder = Path(tab.primary_pane.session.cwd).name or tab.primary_pane.session.cwd
        sh = tab.primary_pane.session.shell_id
        btn = QPushButton(f"{folder}  [{sh}]")
        btn.setStyleSheet("QPushButton { background:transparent; border:none; padding:1px 2px; font-size:12px; }")
        btn.clicked.connect(lambda _c=False, t=tab: self._select_tab_widget(t))
        pl.addWidget(btn)
        pill._title_btn = btn  # type: ignore[attr-defined]

        close_btn = QPushButton("×")
        close_btn.setFixedSize(18, 18)
        close_btn.setStyleSheet(
            "QPushButton { background:transparent; border:none; color:#7D899E; font-weight:700; padding:0; }"
            "QPushButton:hover { color:#FCA5A5; background:#2B1920; border-radius:4px; }"
        )
        close_btn.clicked.connect(lambda _c=False, t=tab: self._close_tab_widget(t))
        pl.addWidget(close_btn)
        return pill

    def _on_tab_title_updated(self, tab: WorkspaceTab, folder: str, sh: str) -> None:
        if tab in self._tabs:
            idx = self._tabs.index(tab)
            pill = self._tab_pills[idx]
            pill._title_btn.setText(f"{folder}  [{sh}]")  # type: ignore[attr-defined]

    def _select_tab_widget(self, tab: WorkspaceTab) -> None:
        if tab in self._tabs:
            self.select_tab(self._tabs.index(tab))

    def select_tab(self, index: int) -> None:
        if index < 0 or index >= len(self._tabs):
            return
        self._current_tab_idx = index
        self.tab_stack.setCurrentIndex(index)
        for i, pill in enumerate(self._tab_pills):
            pill.setProperty("active", "true" if i == index else "false")
            pill.style().unpolish(pill)
            pill.style().polish(pill)
        self._sync_split_buttons()
        self._tabs[index].active_pane.input_edit.setFocus()

    def _close_tab_widget(self, tab: WorkspaceTab) -> None:
        if len(self._tabs) <= 1 or tab not in self._tabs:
            return
        idx = self._tabs.index(tab)
        tab.cancel_all()
        self._tabs.pop(idx)
        pill = self._tab_pills.pop(idx)
        pill.setParent(None)
        pill.deleteLater()
        self.tab_stack.removeWidget(tab)
        tab.deleteLater()
        self.select_tab(max(0, min(idx, len(self._tabs) - 1)))

    def _current_tab(self) -> Optional[WorkspaceTab]:
        if 0 <= self._current_tab_idx < len(self._tabs):
            return self._tabs[self._current_tab_idx]
        return None

    def set_split_mode(self, mode: str) -> None:
        tab = self._current_tab()
        if tab:
            tab.set_split_mode(mode)
            self._sync_split_buttons()

    def _sync_split_buttons(self) -> None:
        tab = self._current_tab()
        active_mode = tab.split_mode if tab else "single"
        for mode, btn in self.split_btns.items():
            btn.setProperty("active", "true" if mode == active_mode else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        self.drawer_btn.setProperty("active", "true" if not self.side_panel.isHidden() else "false")
        self.drawer_btn.style().unpolish(self.drawer_btn)
        self.drawer_btn.style().polish(self.drawer_btn)

    def toggle_side_panel(self) -> None:
        self.side_panel.setVisible(self.side_panel.isHidden())
        self._sync_split_buttons()

    def _run_from_drawer(self, command: str, preferred_shell: str) -> None:
        tab = self._current_tab()
        if not tab:
            return
        pane = tab.active_pane
        if preferred_shell and preferred_shell != "any":
            idx = pane.shell_combo.findData(preferred_shell)
            if idx >= 0:
                pane.shell_combo.setCurrentIndex(idx)
        pane.execute_command(command)

    def _insert_from_drawer(self, command: str) -> None:
        tab = self._current_tab()
        if tab:
            tab.active_pane.set_command_text(command, focus=True)

    def open_command_palette(self) -> None:
        dlg = CommandPaletteDialog(self.engine, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted or not dlg.selected_item:
            return
        item = dlg.selected_item
        kind = item["kind"]
        if kind == "action":
            act = item["id"]
            if act == "new_tab":
                self.add_tab()
            elif act == "split_h":
                self.set_split_mode("horizontal")
            elif act == "split_v":
                self.set_split_mode("vertical")
            elif act == "single_pane":
                self.set_split_mode("single")
            elif act == "clear_blocks" and self._current_tab():
                self._current_tab().active_pane.clear_blocks()
            elif act == "toggle_drawer":
                self.toggle_side_panel()
            elif act in ("open_workflows", "open_history", "open_system", "open_settings"):
                section = act.replace("open_", "")
                self.side_panel.setVisible(True)
                self.side_panel.select_section(section)
                self._sync_split_buttons()
        elif kind == "workflow":
            wf = self.engine.db.get_workflow(item["id"])
            if wf:
                self.side_panel.trigger_workflow(wf)
        elif kind == "history":
            self._insert_from_drawer(item["title"])

    def _apply_theme_and_settings(self) -> None:
        accent = str(self.engine.settings.get("theme_accent", "obsidian"))
        font_family = str(self.engine.settings.get("font_family", "Cascadia Code"))
        font_size = int(self.engine.settings.get("font_size", 11))
        app = QApplication.instance()
        if app is not None:
            self.setStyleSheet(build_stylesheet(accent, font_family, font_size))
        for tab in self._tabs:
            for pane in tab.all_panes():
                pane.apply_settings_to_blocks()
        self._sync_split_buttons()

    def closeEvent(self, event: Any) -> None:
        self.side_panel.stop_timers()
        for tab in self._tabs:
            tab.cancel_all()
        super().closeEvent(event)


# =============================================================================
# Entrypoint (with Non-Activating --screenshot Support)
# =============================================================================


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="CurocX Warp (CurocX Shell) Desktop Application")
    p.add_argument("--db", default=None, help="Custom SQLite database path")
    p.add_argument("--settings", default=None, help="Custom settings JSON path")
    p.add_argument("--screenshot", default=None, help="Save non-activating window screenshot PNG and exit 0")
    p.add_argument(
        "--drawer",
        default=None,
        choices=["workflows", "history", "system", "settings"],
        help="Optional side drawer tab to select on launch",
    )
    p.add_argument(
        "--split",
        default=None,
        choices=["single", "horizontal", "vertical"],
        help="Optional initial split mode",
    )
    return p.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")

    pal = app.palette()
    pal.setColor(QPalette.ColorRole.Window, QColor("#0B0E13"))
    pal.setColor(QPalette.ColorRole.Base, QColor("#11161F"))
    pal.setColor(QPalette.ColorRole.Text, QColor("#E6EDF7"))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor("#64748B"))
    app.setPalette(pal)

    window = MainWindow(
        db_path=Path(args.db) if args.db else None,
        settings_path=Path(args.settings) if args.settings else None,
    )

    if args.drawer:
        window.side_panel.setVisible(True)
        window.side_panel.select_section(args.drawer)
        window._sync_split_buttons()
    if args.split:
        window.set_split_mode(args.split)

    if args.screenshot:
        out_path = Path(args.screenshot)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        window.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        window.show()

        def _capture_and_quit() -> None:
            QApplication.processEvents()
            pix = window.grab()
            pix.save(str(out_path))
            window.close()
            app.quit()

        QTimer.singleShot(450, _capture_and_quit)
        return app.exec()

    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
