import base64
import ctypes
import ctypes.wintypes
import html as html_lib
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QRect, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtGui import (
    QAction,
    QColor,
    QFont,
    QIcon,
    QKeySequence,
    QPainter,
    QPixmap,
    QShortcut,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QSystemTrayIcon,
    QTabWidget,
    QTextBrowser,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from agent_core import (
    CREATE_NO_WINDOW,
    DEFAULT_WORKSPACE,
    MAX_TOOL_STEPS,
    RUN_CMD_TOOL,
    SKIP_DIRS,
    TOOLS,
    UNDO_STORE,
    ChatStore,
    ModelManager,
    VoiceRecorder,
    build_system_prompt,
    collect_sysinfo,
    display_rel,
    execute_tool,
    global_search,
    is_binary_file,
    needs_approval,
    stream_llm,
)

APP_DIR = Path(__file__).resolve().parent
ICON_PATH = APP_DIR / "qwen4_pixel.ico"
HANDS_BG = APP_DIR / "assets" / "hands-bg.png"
PIXEL_AVATAR = APP_DIR / "assets" / "pixel-coder.png"
SETTINGS_FILE = APP_DIR / "settings.json"
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


def apply_windows_dark_titlebar(hwnd: int):
    if os.name != "nt":
        return
    try:
        dwm = ctypes.windll.dwmapi
        val = ctypes.c_int(1)
        for attr in (20, 19):
            dwm.DwmSetWindowAttribute(ctypes.wintypes.HWND(hwnd), ctypes.c_uint(attr), ctypes.byref(val), ctypes.sizeof(val))
    except Exception:
        pass


def set_windows_app_id():
    if os.name != "nt":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Qwen4.Studio.Desktop.1")
    except Exception:
        pass


QSS = """
QMainWindow, QDialog { background: #050507; }
QWidget { color: #f2f2f6; font-family: "Segoe UI", "Inter", sans-serif; font-size: 13px; }
QSplitter::handle { background: rgba(255,255,255,14); width: 1px; height: 1px; }

QFrame#Sidebar {
    background: rgba(11, 11, 15, 232);
    border-right: 1px solid rgba(255,255,255,18);
}
QFrame#CenterWrap {
    background: rgba(8, 8, 12, 130);
    border-right: 1px solid rgba(255,255,255,18);
}
QFrame#AgentPane { background: rgba(11, 11, 15, 228); }
QFrame#Card {
    background: rgba(20, 20, 27, 230);
    border: 1px solid rgba(255,255,255,20);
    border-radius: 12px;
}
QFrame#HeroCard {
    background: rgba(13, 13, 18, 205);
    border: 1px solid rgba(255,255,255,28);
    border-radius: 16px;
}
QFrame#ApprovalBar {
    background: rgba(38, 26, 12, 240);
    border: 1px solid #d97706;
    border-radius: 10px;
}
QFrame#FindBar {
    background: rgba(16, 16, 23, 240);
    border-bottom: 1px solid rgba(99, 102, 241, 70);
}
QFrame#TerminalBox {
    background: #08080c;
    border-top: 1px solid rgba(255,255,255,22);
}

QLineEdit, QComboBox {
    background: rgba(18, 18, 25, 235);
    color: #f2f2f6;
    border: 1px solid rgba(255,255,255,22);
    border-radius: 8px;
    padding: 5px 9px;
    font-size: 12.5px;
}
QLineEdit:focus, QComboBox:focus { border: 1px solid #6366f1; }
QComboBox::drop-down { border: none; width: 20px; }
QComboBox QAbstractItemView {
    background: #14141c; color: #f2f2f6; selection-background-color: #4f46e5;
    border: 1px solid rgba(255,255,255,25);
}

QMenu {
    background: #14141c; color: #f2f2f6;
    border: 1px solid rgba(255,255,255,28); border-radius: 8px; padding: 4px;
}
QMenu::item { padding: 6px 18px; border-radius: 6px; }
QMenu::item:selected { background: #4f46e5; color: #ffffff; }

QPushButton {
    background: rgba(28, 28, 38, 230);
    color: #f2f2f6;
    border: 1px solid rgba(255,255,255,22);
    border-radius: 8px;
    padding: 5px 10px;
    font-size: 12px;
    font-weight: 500;
}
QPushButton:hover {
    background: rgba(42, 42, 56, 245);
    border-color: rgba(255,255,255,40);
}
QPushButton#PrimaryBtn {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #6366f1, stop:1 #4338ca);
    border: 1px solid rgba(165, 180, 252, 90);
    color: #ffffff; font-weight: 600;
}
QPushButton#PrimaryBtn:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #818cf8, stop:1 #4f46e5);
}
QPushButton#DangerBtn {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ef4444, stop:1 #b91c1c);
    border: 1px solid rgba(252, 165, 165, 70);
    color: #ffffff; font-weight: 600;
}
QPushButton#SuccessBtn {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #22c55e, stop:1 #15803d);
    border: 1px solid rgba(134, 239, 172, 70);
    color: #ffffff; font-weight: 600;
}

QTreeWidget, QListWidget {
    background: transparent; border: none; outline: none;
    font-size: 12.5px; color: #b4b4c2;
}
QTreeWidget::item, QListWidget::item { padding: 5px 8px; border-radius: 8px; margin: 1px 2px; }
QTreeWidget::item:hover, QListWidget::item:hover { background: rgba(255,255,255,14); color: #ffffff; }
QTreeWidget::item:selected, QListWidget::item:selected {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(99,102,241,30), stop:1 rgba(99,102,241,110));
    color: #ffffff; border-right: 3px solid #818cf8;
}

QTabWidget::pane { border: none; background: #0b0b0f; }
QTabBar::tab {
    background: rgba(16, 16, 22, 220); color: #8b8b97;
    padding: 7px 14px; border-top-left-radius: 8px; border-top-right-radius: 8px;
    margin-right: 2px; border: 1px solid rgba(255,255,255,14); border-bottom: none;
}
QTabBar::tab:selected {
    background: #0b0b0f; color: #ffffff; border-color: rgba(129, 140, 248, 90);
}

QTextBrowser#ChatView { background: transparent; border: none; padding: 6px; }
QPlainTextEdit#ChatInput {
    background: rgba(18, 18, 25, 240); border: 1px solid rgba(255,255,255,22);
    border-radius: 10px; padding: 8px 10px; font-size: 13px;
}
QPlainTextEdit#ChatInput:focus { border: 1px solid #6366f1; }

QCheckBox { color: #a1a1b0; font-size: 12px; spacing: 5px; }
QCheckBox::indicator { width: 15px; height: 15px; border-radius: 4px; border: 1px solid rgba(255,255,255,40); background: #14141c; }
QCheckBox::indicator:checked { background: #6366f1; border-color: #818cf8; }

QScrollBar:vertical { background: transparent; width: 7px; margin: 0; }
QScrollBar::handle:vertical { background: rgba(255,255,255,28); border-radius: 3px; min-height: 24px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
"""


class ChatInputBox(QPlainTextEdit):
    send_requested = Signal()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                super().keyPressEvent(event)
            else:
                self.send_requested.emit()
            return
        super().keyPressEvent(event)


class CodeHighlighter(QSyntaxHighlighter):
    def __init__(self, doc):
        super().__init__(doc)
        self.rules = []

        def fmt(color, bold=False, italic=False):
            f = QTextCharFormat()
            f.setForeground(QColor(color))
            if bold:
                f.setFontWeight(QFont.Weight.Bold)
            if italic:
                f.setFontItalic(True)
            return f

        keywords = (
            "def|class|return|if|elif|else|for|while|try|except|finally|with|as|import|from|pass|break|continue|"
            "yield|lambda|async|await|True|False|None|and|or|not|in|is|function|const|let|var|new|export|default|"
            "switch|case|struct|public|private|static|void|int|float|string|bool|null|undefined|echo|fi|then|done"
        )
        self.rules.append((re.compile(rf"\b({keywords})\b"), fmt("#a5b4fc", bold=True)))
        self.rules.append((re.compile(r"\b[0-9]+(\.[0-9]+)?\b"), fmt("#fbbf24")))
        self.rules.append((re.compile(r'"[^"\\]*(\\.[^"\\]*)*"'), fmt("#86efac")))
        self.rules.append((re.compile(r"'[^'\\]*(\\.[^'\\]*)*'"), fmt("#86efac")))
        self.rules.append((re.compile(r"(#|//)[^\n]*"), fmt("#64748b", italic=True)))
        self.rules.append((re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*(?=\()"), fmt("#93c5fd")))

    def highlightBlock(self, text: str):
        for pat, f in self.rules:
            for m in pat.finditer(text):
                self.setFormat(m.start(), m.end() - m.start(), f)


class LineNumberArea(QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self):
        return QSize(self.editor.line_number_area_width(), 0)

    def paintEvent(self, event):
        self.editor.line_number_area_paint(event)


class CodeEditor(QPlainTextEdit):
    dirty_changed = Signal(bool)
    ai_action_requested = Signal(str, str, int, int, str)

    def __init__(self, path: str, content: str):
        super().__init__()
        self.file_path = path
        self.dirty = False
        self._suppress = True
        self._font_size = 10
        self.setFont(QFont("Consolas", self._font_size))
        self.setStyleSheet("QPlainTextEdit { background: #0b0b0f; color: #e4e4f0; border: none; selection-background-color: #312e81; }")
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.highlighter = CodeHighlighter(self.document())

        self.line_area = LineNumberArea(self)
        self.blockCountChanged.connect(self.update_line_width)
        self.updateRequest.connect(self.update_line_area)
        self.update_line_width(0)

        self.setPlainText(content)
        self._suppress = False
        self.textChanged.connect(self._mark_dirty)

    def wheelEvent(self, event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            delta = 1 if event.angleDelta().y() > 0 else -1
            self._font_size = max(7, min(24, self._font_size + delta))
            self.setFont(QFont("Consolas", self._font_size))
            self.update_line_width(0)
            event.accept()
            return
        super().wheelEvent(event)

    def goto_line(self, line_num: int):
        block = self.document().findBlockByLineNumber(max(0, line_num - 1))
        if block.isValid():
            cur = QTextCursor(block)
            self.setTextCursor(cur)
            self.centerCursor()
            self.setFocus()

    def get_selected_or_context_snippet(self) -> tuple[int, int, str, bool]:
        cur = self.textCursor()
        doc = self.document()
        if cur.hasSelection():
            s_pos = cur.selectionStart()
            e_pos = cur.selectionEnd()
            s_line = doc.findBlock(s_pos).blockNumber() + 1
            e_block = doc.findBlock(max(s_pos, e_pos - 1))
            e_line = e_block.blockNumber() + 1
            text = cur.selectedText().replace("\u2029", "\n")
            return s_line, e_line, text, True
        lines = self.toPlainText().splitlines()
        total = max(1, len(lines))
        if total <= 120:
            return 1, total, "\n".join(lines), False
        cur_line = cur.blockNumber() + 1
        s_line = max(1, cur_line - 20)
        e_line = min(total, cur_line + 20)
        return s_line, e_line, "\n".join(lines[s_line - 1:e_line]), False

    def contextMenuEvent(self, event):
        menu = self.createStandardContextMenu()
        s_line, e_line, snippet, has_sel = self.get_selected_or_context_snippet()
        rng = f"L{s_line}" if s_line == e_line else f"L{s_line}–L{e_line}"
        lbl_ask = f"✦ Спросить Qwen4 о выделенном ({rng})   Ctrl+L" if has_sel else f"✦ Добавить код в чат ({rng})   Ctrl+L"
        lbl_fix = f"🛠 Исправить / улучшить ({rng})" if has_sel else f"🛠 Улучшить код ({rng})"
        lbl_exp = f"💡 Объяснить этот код ({rng})"

        a_ask = QAction(lbl_ask, menu)
        a_fix = QAction(lbl_fix, menu)
        a_exp = QAction(lbl_exp, menu)
        a_ask.triggered.connect(lambda: self.ai_action_requested.emit("ask", self.file_path, s_line, e_line, snippet))
        a_fix.triggered.connect(lambda: self.ai_action_requested.emit("fix", self.file_path, s_line, e_line, snippet))
        a_exp.triggered.connect(lambda: self.ai_action_requested.emit("explain", self.file_path, s_line, e_line, snippet))

        first = menu.actions()[0] if menu.actions() else None
        if first is not None:
            menu.insertAction(first, a_ask)
            menu.insertAction(first, a_fix)
            menu.insertAction(first, a_exp)
            menu.insertSeparator(first)
        else:
            menu.addAction(a_ask)
            menu.addAction(a_fix)
            menu.addAction(a_exp)
        menu.exec(event.globalPos())

    def reload_content(self, content: str):
        self._suppress = True
        self.setPlainText(content)
        self._suppress = False
        self.set_dirty(False)

    def set_dirty(self, state: bool):
        if self.dirty != state:
            self.dirty = state
            self.dirty_changed.emit(state)

    def _mark_dirty(self):
        if not self._suppress:
            self.set_dirty(True)

    def line_number_area_width(self):
        digits = max(2, len(str(max(1, self.blockCount()))))
        return 14 + self.fontMetrics().horizontalAdvance("9") * digits

    def update_line_width(self, _):
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)

    def update_line_area(self, rect, dy):
        if dy:
            self.line_area.scroll(0, dy)
        else:
            self.line_area.update(0, rect.y(), self.line_area.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self.update_line_width(0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        cr = self.contentsRect()
        self.line_area.setGeometry(QRect(cr.left(), cr.top(), self.line_number_area_width(), cr.height()))

    def line_number_area_paint(self, event):
        painter = QPainter(self.line_area)
        painter.fillRect(event.rect(), QColor("#0d0d13"))
        block = self.firstVisibleBlock()
        block_num = block.blockNumber()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())
        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                painter.setPen(QColor("#525266"))
                painter.drawText(0, top, self.line_area.width() - 6, self.fontMetrics().height(), Qt.AlignmentFlag.AlignRight, str(block_num + 1))
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            block_num += 1


class GlobalSearchDialog(QDialog):
    jump_requested = Signal(str, int)

    def __init__(self, parent, workspace: str):
        super().__init__(parent)
        self.workspace = workspace
        self.setWindowTitle("Глобальный поиск по проекту (Ctrl+Shift+F)")
        self.resize(680, 440)
        self.setStyleSheet(QSS)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)

        top = QHBoxLayout()
        self.q_in = QLineEdit()
        self.q_in.setPlaceholderText("Введите текст, функцию или переменную для поиска по всем файлам...")
        self.q_in.returnPressed.connect(self.do_search)
        btn = QPushButton("Найти")
        btn.setObjectName("PrimaryBtn")
        btn.clicked.connect(self.do_search)
        top.addWidget(self.q_in, 1)
        top.addWidget(btn)
        lay.addLayout(top)

        self.info_lbl = QLabel(f"Папка: {workspace}")
        self.info_lbl.setStyleSheet("font-size: 11.5px; color: #8b8b97;")
        lay.addWidget(self.info_lbl)

        self.results_list = QListWidget()
        self.results_list.setStyleSheet("QListWidget { background: #0d0d13; border: 1px solid rgba(255,255,255,18); border-radius: 8px; font-family: Consolas; font-size: 12px; }")
        self.results_list.itemDoubleClicked.connect(self._on_pick)
        lay.addWidget(self.results_list, 1)

    def showEvent(self, event):
        super().showEvent(event)
        apply_windows_dark_titlebar(int(self.winId()))
        self.q_in.setFocus()

    def do_search(self):
        q = self.q_in.text().strip()
        self.results_list.clear()
        if not q:
            return
        hits = global_search(self.workspace, q)
        self.info_lbl.setText(f"Найдено совпадений: {len(hits)}")
        for h in hits:
            it = QListWidgetItem(f"{h['rel']}:{h['line']}  |  {h['text']}")
            it.setData(Qt.ItemDataRole.UserRole, (h["path"], h["line"]))
            self.results_list.addItem(it)

    def _on_pick(self, item: QListWidgetItem):
        path, line = item.data(Qt.ItemDataRole.UserRole)
        self.jump_requested.emit(path, line)
        self.accept()


class BackdropWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.bg_pix = QPixmap(str(HANDS_BG)) if HANDS_BG.exists() else QPixmap()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#050507"))
        if not self.bg_pix.isNull():
            scaled = self.bg_pix.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
            x = (self.width() - scaled.width()) // 2
            y = (self.height() - scaled.height()) // 2
            p.setOpacity(0.55)
            p.drawPixmap(x, y, scaled)
            p.setOpacity(1.0)
            p.fillRect(self.rect(), QColor(5, 5, 8, 120))


class TelemetryWorker(QThread):
    updated = Signal(dict, dict)

    def __init__(self, mgr: ModelManager, get_ws):
        super().__init__()
        self.mgr = mgr
        self.get_ws = get_ws
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        while not self._stop:
            try:
                st = self.mgr.status()
                si = collect_sysinfo(self.get_ws())
                self.updated.emit(st, si)
            except Exception:
                pass
            for _ in range(30):
                if self._stop:
                    return
                time.sleep(0.1)


class TerminalCommandWorker(QThread):
    output_ready = Signal(str, int)

    def __init__(self, cmd: str, cwd: str):
        super().__init__()
        self.cmd = cmd
        self.cwd = cwd

    def run(self):
        try:
            ps_cmd = (
                "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
                "$OutputEncoding = [System.Text.Encoding]::UTF8; "
                + self.cmd
            )
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                cwd=self.cwd if Path(self.cwd).is_dir() else None,
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=60, creationflags=CREATE_NO_WINDOW,
            )
            out = (proc.stdout or "") + (("\n" + proc.stderr) if proc.stderr else "")
            self.output_ready.emit(out.strip(), proc.returncode)
        except Exception as e:
            self.output_ready.emit(f"Ошибка: {e}", 1)


class VoiceTranscribeWorker(QThread):
    transcribed = Signal(str)
    failed = Signal(str)

    def __init__(self, recorder: VoiceRecorder):
        super().__init__()
        self.recorder = recorder

    def run(self):
        try:
            text = self.recorder.stop_and_transcribe()
            self.transcribed.emit(text)
        except Exception as e:
            self.failed.emit(str(e))


class AgentWorker(QThread):
    chunk_reasoning = Signal(str)
    chunk_content = Signal(str)
    tool_started = Signal(str, str)
    tool_finished = Signal(str, str, str, object)
    approval_needed = Signal(str, str)
    finished_ok = Signal(list, float, int)
    failed = Signal(str)

    def __init__(self, chat_id, history, workspace, profile, agent_mode, allow_shell, full_pc, effort, temp):
        super().__init__()
        self.chat_id = chat_id
        self.history = list(history)
        self.workspace = workspace
        self.profile = profile
        self.agent_mode = agent_mode
        self.allow_shell = allow_shell
        self.full_pc = full_pc
        self.effort = effort
        self.temp = temp
        self.stop_flag = threading.Event()
        self._appr_ev = threading.Event()
        self._appr_val = False
        self._active_resp: list = []

    def resolve_approval(self, approved: bool):
        self._appr_val = approved
        self._appr_ev.set()

    def abort(self):
        self.stop_flag.set()
        self._appr_val = False
        self._appr_ev.set()
        for r in list(self._active_resp):
            try:
                r.close()
            except Exception:
                pass

    def run(self):
        t0 = time.perf_counter()
        chunks = 0
        try:
            convo = []
            sp = build_system_prompt(self.profile, self.workspace, self.agent_mode, self.allow_shell, self.full_pc)
            if sp:
                convo.append({"role": "system", "content": sp})
            convo.extend(self.history)
            tools = (list(TOOLS) + ([RUN_CMD_TOOL] if self.allow_shell else [])) if self.agent_mode else None

            def on_ev(kind, txt):
                nonlocal chunks
                chunks += 1
                if kind == "reasoning":
                    self.chunk_reasoning.emit(txt)
                else:
                    self.chunk_content.emit(txt)

            max_tok = 16384 if self.effort == "high" else 8192
            for step in range(MAX_TOOL_STEPS):
                if self.stop_flag.is_set():
                    break
                msg, tool_calls = stream_llm(
                    convo, tools, self.temp, max_tok, self.effort, on_ev, self.stop_flag, self._active_resp
                )
                convo.append(msg)
                if not tool_calls or self.stop_flag.is_set():
                    break
                for idx, tc in enumerate(tool_calls):
                    tc_id = tc.get("id") or f"call_{step}_{idx}"
                    fn = tc.get("function", {})
                    name = fn.get("name", "")
                    raw_args = fn.get("arguments", "{}")
                    try:
                        parsed = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                    except Exception:
                        parsed = {}
                    self.tool_started.emit(name, json.dumps(parsed, ensure_ascii=False))

                    ask, detail = needs_approval(name, parsed, self.workspace, self.full_pc)
                    if ask:
                        self._appr_ev.clear()
                        self.approval_needed.emit(name, detail)
                        self._appr_ev.wait()
                        if self.stop_flag.is_set() or not self._appr_val:
                            res = "Отклонено пользователем."
                            self.tool_finished.emit(name, res, "", None)
                            convo.append({"role": "tool", "tool_call_id": tc_id, "content": res})
                            continue

                    res, touched, diff_info = execute_tool(name, parsed, self.workspace, self.allow_shell, self.full_pc)
                    self.tool_finished.emit(name, res, touched or "", diff_info)
                    convo.append({"role": "tool", "tool_call_id": tc_id, "content": res})

            saved = convo[1:] if (convo and convo[0].get("role") == "system") else convo
            self.finished_ok.emit(saved, time.perf_counter() - t0, chunks)
        except Exception as e:
            if self.stop_flag.is_set():
                self.finished_ok.emit(self.history, time.perf_counter() - t0, chunks)
            else:
                self.failed.emit(str(e))


class Qwen4StudioWindow(QMainWindow):
    def __init__(self, autostart_model: bool = True):
        super().__init__()
        self.setWindowTitle("Qwen4 Studio")
        if ICON_PATH.exists():
            self.setWindowIcon(QIcon(str(ICON_PATH)))
        self.setMinimumSize(1120, 700)

        self.settings = self._load_settings()
        self.resize(self.settings.get("width", 1480), self.settings.get("height", 920))

        self.mgr = ModelManager()
        self.chat_store = ChatStore()
        self.voice_rec = VoiceRecorder()
        self.model_state = "stopped"
        self._force_quit = False
        self._was_maximized = False
        saved_ws = self.settings.get("workspace", DEFAULT_WORKSPACE)
        self.workspace = saved_ws if Path(saved_ws).is_dir() else (DEFAULT_WORKSPACE if Path(DEFAULT_WORKSPACE).is_dir() else str(Path.home()))
        self.open_editors: dict[str, CodeEditor] = {}
        self.pending_attachments: list[dict] = []  # {kind: 'image'|'text', name, data}

        self.current_chat: dict = {}
        self.chat_history: list[dict] = []
        self.chat_html_blocks: list[str] = []
        self.code_snippets: list[str] = []
        self.cur_reasoning = ""
        self.cur_content = ""
        self.cur_tools_html = ""
        self.worker: AgentWorker | None = None
        self.term_worker: TerminalCommandWorker | None = None
        self.voice_worker: VoiceTranscribeWorker | None = None
        self._render_dirty = False

        self._render_timer = QTimer(self)
        self._render_timer.setInterval(60)
        self._render_timer.timeout.connect(self._flush_live_render)

        self._build_ui()
        self._setup_tray()
        self.setStyleSheet(QSS)
        self._apply_saved_ui_settings()
        self._load_or_init_chats()
        self.refresh_tree()

        if autostart_model:
            threading.Thread(target=self.mgr.start, daemon=True).start()

        self.telemetry = TelemetryWorker(self.mgr, lambda: self.workspace)
        self.telemetry.updated.connect(self._on_telemetry)
        self.telemetry.start()

        QShortcut(QKeySequence("Ctrl+S"), self, self.save_current_file)
        QShortcut(QKeySequence("Ctrl+K"), self, lambda: self.filter_edit.setFocus())
        QShortcut(QKeySequence("Ctrl+F"), self, self.open_find_bar)
        QShortcut(QKeySequence("Ctrl+H"), self, self.open_find_bar)
        QShortcut(QKeySequence("Ctrl+Shift+F"), self, self.open_global_search)
        QShortcut(QKeySequence("Ctrl+L"), self, self.send_selection_to_chat)
        QShortcut(QKeySequence("Ctrl+`"), self, self.toggle_terminal)
        QShortcut(QKeySequence("Escape"), self.find_bar, lambda: self.find_bar.setVisible(False))

    def showEvent(self, event):
        super().showEvent(event)
        apply_windows_dark_titlebar(int(self.winId()))

    def _setup_tray(self):
        self.tray = QSystemTrayIcon(self)
        if ICON_PATH.exists():
            self.tray.setIcon(QIcon(str(ICON_PATH)))
        self.tray.setToolTip("Qwen4 Studio — Локальный ИИ-агент")
        menu = QMenu()
        a_open = QAction("Открыть Qwen4 Studio", self)
        a_open.triggered.connect(self._restore_from_tray)
        a_mod = QAction("Старт / Стоп модели", self)
        a_mod.triggered.connect(self.toggle_model)
        a_quit = QAction("✕ Полный выход (выгрузить модель)", self)
        a_quit.triggered.connect(self._quit_completely)
        menu.addAction(a_open)
        menu.addAction(a_mod)
        menu.addSeparator()
        menu.addAction(a_quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda reason: self._restore_from_tray() if reason == QSystemTrayIcon.ActivationReason.DoubleClick else None)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()

    def _restore_from_tray(self):
        if self._was_maximized:
            self.showMaximized()
        else:
            self.showNormal()
        self.raise_()
        self.activateWindow()

    def _quit_completely(self):
        self._force_quit = True
        self.close()

    def _load_settings(self) -> dict:
        try:
            if SETTINGS_FILE.is_file():
                return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
        return {}

    def _save_settings(self):
        try:
            data = {
                "workspace": self.workspace,
                "profile_idx": self.profile_cb.currentIndex(),
                "effort_idx": self.effort_cb.currentIndex(),
                "full_pc": self.full_pc_chk.isChecked(),
                "agent_mode": self.agent_chk.isChecked(),
                "allow_shell": self.shell_chk.isChecked(),
                "minimize_to_tray": self.tray_chk.isChecked(),
                "last_chat_id": self.current_chat.get("id", ""),
                "width": self.width(),
                "height": self.height(),
            }
            SETTINGS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _apply_saved_ui_settings(self):
        self.profile_cb.blockSignals(True)
        self.profile_cb.setCurrentIndex(int(self.settings.get("profile_idx", 0)))
        self.profile_cb.blockSignals(False)
        self.effort_cb.setCurrentIndex(int(self.settings.get("effort_idx", 0)))
        self.full_pc_chk.setChecked(bool(self.settings.get("full_pc", False)))
        self.agent_chk.setChecked(bool(self.settings.get("agent_mode", True)))
        self.shell_chk.setChecked(bool(self.settings.get("allow_shell", True)))
        self.tray_chk.setChecked(bool(self.settings.get("minimize_to_tray", True)))

    def _build_ui(self):
        root = BackdropWidget()
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        outer.addWidget(splitter)

        # === LEFT SIDEBAR ===
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setMinimumWidth(250)
        sidebar.setMaximumWidth(370)
        sb_lay = QVBoxLayout(sidebar)
        sb_lay.setContentsMargins(12, 14, 12, 12)
        sb_lay.setSpacing(8)

        brand_row = QHBoxLayout()
        av = QLabel()
        if PIXEL_AVATAR.exists():
            av.setPixmap(QPixmap(str(PIXEL_AVATAR)).scaled(32, 32, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation))
        brand_row.addWidget(av)
        b_txt = QVBoxLayout()
        b_txt.setSpacing(0)
        lbl_title = QLabel("Qwen4 Studio")
        lbl_title.setStyleSheet("font-size: 15px; font-weight: 700; color: #ffffff;")
        lbl_sub = QLabel("Desktop IDE · Vision · Voice")
        lbl_sub.setStyleSheet("font-size: 10.5px; color: #8b8b97;")
        b_txt.addWidget(lbl_title)
        b_txt.addWidget(lbl_sub)
        brand_row.addLayout(b_txt)
        brand_row.addStretch()
        btn_new = QPushButton("+")
        btn_new.setFixedSize(28, 28)
        btn_new.setToolTip("Новый файл")
        btn_new.clicked.connect(self.new_file_prompt)
        btn_ref = QPushButton("↻")
        btn_ref.setFixedSize(28, 28)
        btn_ref.setToolTip("Обновить проводник")
        btn_ref.clicked.connect(self.refresh_tree)
        brand_row.addWidget(btn_new)
        brand_row.addWidget(btn_ref)
        sb_lay.addLayout(brand_row)

        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("⌕  Фильтр файлов... (Ctrl+K)")
        self.filter_edit.textChanged.connect(self.filter_tree)
        sb_lay.addWidget(self.filter_edit)

        ws_row = QHBoxLayout()
        self.ws_edit = QLineEdit(self.workspace)
        self.ws_edit.returnPressed.connect(self._on_ws_typed)
        btn_folder = QPushButton("📂")
        btn_folder.setFixedSize(32, 30)
        btn_folder.setToolTip("Выбрать папку Windows")
        btn_folder.clicked.connect(self.pick_folder)
        ws_row.addWidget(self.ws_edit)
        ws_row.addWidget(btn_folder)
        sb_lay.addLayout(ws_row)

        lbl_exp = QLabel("ПРОВОДНИК (ПКМ — меню)")
        lbl_exp.setStyleSheet("font-size: 10.5px; font-weight: 600; color: #5d5d69; padding-left: 4px;")
        sb_lay.addWidget(lbl_exp)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._show_tree_menu)
        self.tree.itemClicked.connect(self._on_tree_click)
        self.tree.itemExpanded.connect(self._on_tree_expand)
        sb_lay.addWidget(self.tree, 1)

        ai_card = QFrame()
        ai_card.setObjectName("Card")
        ac_lay = QVBoxLayout(ai_card)
        ac_lay.setContentsMargins(11, 10, 11, 10)
        ac_lay.setSpacing(6)
        ac_top = QHBoxLayout()
        self.dot_lbl = QLabel("●")
        self.dot_lbl.setStyleSheet("color: #f59e0b; font-size: 12px;")
        ac_name = QLabel("Qwen4-35B-A3B")
        ac_name.setStyleSheet("font-weight: 600; color: #ffffff;")
        self.ctx_lbl = QLabel("32K·VL")
        self.ctx_lbl.setStyleSheet("background: rgba(99,102,241,45); color: #a5b4fc; border-radius: 6px; padding: 1px 6px; font-size: 10px; font-weight: 600;")
        ac_top.addWidget(self.dot_lbl)
        ac_top.addWidget(ac_name)
        ac_top.addStretch()
        ac_top.addWidget(self.ctx_lbl)
        ac_lay.addLayout(ac_top)
        self.status_lbl = QLabel("Запуск PolyStrata...")
        self.status_lbl.setStyleSheet("font-size: 11.5px; color: #8b8b97;")
        ac_lay.addWidget(self.status_lbl)
        self.model_btn = QPushButton("▶ Старт модели")
        self.model_btn.setObjectName("PrimaryBtn")
        self.model_btn.clicked.connect(self.toggle_model)
        ac_lay.addWidget(self.model_btn)
        self.tray_chk = QCheckBox("Сворачивать в трей при ×")
        self.tray_chk.setChecked(True)
        ac_lay.addWidget(self.tray_chk)
        sb_lay.addWidget(ai_card)

        pc_card = QFrame()
        pc_card.setObjectName("Card")
        pc_lay = QVBoxLayout(pc_card)
        pc_lay.setContentsMargins(10, 8, 10, 8)
        pc_lay.setSpacing(3)
        self.lbl_cpu = QLabel("CPU: —")
        self.lbl_ram = QLabel("RAM: —")
        self.lbl_gpu = QLabel("GPU: —")
        self.lbl_disk = QLabel("SSD C: —")
        for l in (self.lbl_cpu, self.lbl_ram, self.lbl_gpu, self.lbl_disk):
            l.setStyleSheet("font-family: Consolas; font-size: 11px; color: #b4b4c2;")
            pc_lay.addWidget(l)
        sb_lay.addWidget(pc_card)

        # === CENTER PANE ===
        center = QFrame()
        center.setObjectName("CenterWrap")
        c_lay = QVBoxLayout(center)
        c_lay.setContentsMargins(0, 0, 0, 0)
        c_lay.setSpacing(0)

        c_bar = QFrame()
        c_bar.setStyleSheet("background: rgba(12,12,17,225); border-bottom: 1px solid rgba(255,255,255,18);")
        cb_lay = QHBoxLayout(c_bar)
        cb_lay.setContentsMargins(12, 7, 12, 7)
        cb_lay.setSpacing(6)
        self.active_file_lbl = QLabel("Нет открытых файлов")
        self.active_file_lbl.setStyleSheet("color: #8b8b97; font-size: 12px;")
        cb_lay.addWidget(self.active_file_lbl, 1)
        self.full_pc_chk = QCheckBox("Весь ПК")
        self.full_pc_chk.setToolTip("Полный доступ агента ко всем дискам и папкам ПК")
        cb_lay.addWidget(self.full_pc_chk)
        self.ask_sel_btn = QPushButton("✦ Ctrl+L")
        self.ask_sel_btn.setToolTip("Отправить выделенный код агенту Qwen4 (Ctrl+L)")
        self.ask_sel_btn.setVisible(False)
        self.ask_sel_btn.clicked.connect(self.send_selection_to_chat)
        cb_lay.addWidget(self.ask_sel_btn)
        btn_gsearch = QPushButton("⌕ Поиск")
        btn_gsearch.setToolTip("Глобальный поиск по всему проекту (Ctrl+Shift+F)")
        btn_gsearch.clicked.connect(self.open_global_search)
        cb_lay.addWidget(btn_gsearch)
        self.term_btn = QPushButton(">_ Терминал")
        self.term_btn.setToolTip("Встроенный PowerShell (Ctrl+`)")
        self.term_btn.clicked.connect(self.toggle_terminal)
        cb_lay.addWidget(self.term_btn)
        self.save_btn = QPushButton("Сохранить")
        self.save_btn.setObjectName("PrimaryBtn")
        self.save_btn.setVisible(False)
        self.save_btn.clicked.connect(self.save_current_file)
        cb_lay.addWidget(self.save_btn)
        c_lay.addWidget(c_bar)

        # Inline Find & Replace bar (Ctrl+F / Ctrl+H)
        self.find_bar = QFrame()
        self.find_bar.setObjectName("FindBar")
        self.find_bar.setVisible(False)
        fb_lay = QHBoxLayout(self.find_bar)
        fb_lay.setContentsMargins(10, 6, 10, 6)
        fb_lay.setSpacing(6)
        self.find_in = QLineEdit()
        self.find_in.setPlaceholderText("Найти в файле...")
        self.find_in.returnPressed.connect(self.find_next)
        self.replace_in = QLineEdit()
        self.replace_in.setPlaceholderText("Заменить на...")
        b_fn = QPushButton("Далее")
        b_fn.clicked.connect(self.find_next)
        b_rp = QPushButton("Заменить")
        b_rp.clicked.connect(self.replace_one)
        b_ra = QPushButton("Все")
        b_ra.clicked.connect(self.replace_all)
        b_fx = QPushButton("✕")
        b_fx.setFixedSize(26, 26)
        b_fx.clicked.connect(lambda: self.find_bar.setVisible(False))
        fb_lay.addWidget(self.find_in, 1)
        fb_lay.addWidget(self.replace_in, 1)
        fb_lay.addWidget(b_fn)
        fb_lay.addWidget(b_rp)
        fb_lay.addWidget(b_ra)
        fb_lay.addWidget(b_fx)
        c_lay.addWidget(self.find_bar)

        self.center_vsplit = QSplitter(Qt.Orientation.Vertical)
        self.center_stack = QStackedWidget()

        hero = QWidget()
        h_lay = QVBoxLayout(hero)
        h_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        h_card = QFrame()
        h_card.setObjectName("HeroCard")
        h_card.setFixedWidth(420)
        hc_lay = QVBoxLayout(h_card)
        hc_lay.setContentsMargins(26, 24, 26, 24)
        hc_lay.setSpacing(10)
        hc_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hav = QLabel()
        hav.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if PIXEL_AVATAR.exists():
            hav.setPixmap(QPixmap(str(PIXEL_AVATAR)).scaled(56, 56, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation))
        htitle = QLabel("Qwen4 Studio")
        htitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        htitle.setStyleSheet("font-size: 20px; font-weight: 700; color: #ffffff;")
        hsub = QLabel("Нативная IDE с локальной Qwen4-35B-A3B, зрением (скриншоты), голосовым вводом, Diff/Откатом и мульти-чатами.")
        hsub.setWordWrap(True)
        hsub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hsub.setStyleSheet("font-size: 12.5px; color: #9a9aa8;")
        hbtns = QHBoxLayout()
        hb1 = QPushButton("📂 Выбрать папку")
        hb1.setObjectName("PrimaryBtn")
        hb1.clicked.connect(self.pick_folder)
        hb2 = QPushButton("+ Новый файл")
        hb2.clicked.connect(self.new_file_prompt)
        hbtns.addWidget(hb1)
        hbtns.addWidget(hb2)
        hc_lay.addWidget(hav)
        hc_lay.addWidget(htitle)
        hc_lay.addWidget(hsub)
        hc_lay.addLayout(hbtns)
        h_lay.addWidget(h_card)
        self.center_stack.addWidget(hero)

        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.tabCloseRequested.connect(self._close_tab)
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.center_stack.addWidget(self.tabs)
        self.center_vsplit.addWidget(self.center_stack)

        self.term_box = QFrame()
        self.term_box.setObjectName("TerminalBox")
        self.term_box.setVisible(False)
        t_lay = QVBoxLayout(self.term_box)
        t_lay.setContentsMargins(10, 6, 10, 8)
        t_lay.setSpacing(6)
        t_head = QHBoxLayout()
        t_lbl = QLabel("POWERSHELL ТЕРМИНАЛ")
        t_lbl.setStyleSheet("font-size: 10.5px; font-weight: 700; color: #818cf8;")
        t_clr = QPushButton("Очистить")
        t_clr.setFixedHeight(22)
        t_clr.clicked.connect(lambda: self.term_out.clear())
        t_x = QPushButton("✕")
        t_x.setFixedSize(24, 22)
        t_x.clicked.connect(self.toggle_terminal)
        t_head.addWidget(t_lbl)
        t_head.addStretch()
        t_head.addWidget(t_clr)
        t_head.addWidget(t_x)
        t_lay.addLayout(t_head)
        self.term_out = QPlainTextEdit()
        self.term_out.setReadOnly(True)
        self.term_out.setFont(QFont("Consolas", 9))
        self.term_out.setStyleSheet("QPlainTextEdit { background: #06060a; color: #d4d4e0; border: 1px solid rgba(255,255,255,14); border-radius: 6px; padding: 6px; }")
        t_lay.addWidget(self.term_out, 1)
        t_inp_row = QHBoxLayout()
        self.term_in = QLineEdit()
        self.term_in.setPlaceholderText("Команда PowerShell (python, git, ls...) и Enter")
        self.term_in.setFont(QFont("Consolas", 9))
        self.term_in.returnPressed.connect(self._run_terminal_cmd)
        t_run = QPushButton("Выполнить")
        t_run.setObjectName("PrimaryBtn")
        t_run.clicked.connect(self._run_terminal_cmd)
        t_inp_row.addWidget(self.term_in, 1)
        t_inp_row.addWidget(t_run)
        t_lay.addLayout(t_inp_row)
        self.center_vsplit.addWidget(self.term_box)
        self.center_vsplit.setSizes([640, 220])
        c_lay.addWidget(self.center_vsplit, 1)

        # === RIGHT PANE: MULTI-CHAT AI AGENT ===
        agent = QFrame()
        agent.setObjectName("AgentPane")
        agent.setMinimumWidth(380)
        ag_lay = QVBoxLayout(agent)
        ag_lay.setContentsMargins(12, 10, 12, 12)
        ag_lay.setSpacing(7)

        # Multi-chat switcher bar
        chat_row = QHBoxLayout()
        self.chat_cb = QComboBox()
        self.chat_cb.currentIndexChanged.connect(self._on_chat_selected)
        btn_new_chat = QPushButton("+")
        btn_new_chat.setFixedSize(28, 28)
        btn_new_chat.setToolTip("Новый диалог")
        btn_new_chat.clicked.connect(self.create_new_chat)
        btn_del_chat = QPushButton("🗑")
        btn_del_chat.setFixedSize(28, 28)
        btn_del_chat.setToolTip("Удалить текущий диалог")
        btn_del_chat.clicked.connect(self.delete_current_chat)
        chat_row.addWidget(self.chat_cb, 1)
        chat_row.addWidget(btn_new_chat)
        chat_row.addWidget(btn_del_chat)
        ag_lay.addLayout(chat_row)

        ctrl_row = QHBoxLayout()
        self.profile_cb = QComboBox()
        self.profile_cb.addItems(["Кодинг-агент", "Системный (ПК)", "Kali Linux", "Обычный чат"])
        self.profile_cb.currentIndexChanged.connect(self._on_profile_changed)
        self.effort_cb = QComboBox()
        self.effort_cb.addItems(["Мышление: Компакт", "Мышление: Глубокое (16K)", "Мышление: Выкл"])
        self.effort_cb.setToolTip("Компакт (8K) — быстрые задачи; Глубокое (16K) — максимум интеллекта для сложного кода и Kali; Выкл — мгновенный прямой ответ")
        ctrl_row.addWidget(self.profile_cb, 1)
        ctrl_row.addWidget(self.effort_cb, 1)
        ag_lay.addLayout(ctrl_row)

        self.chat_view = QTextBrowser()
        self.chat_view.setObjectName("ChatView")
        self.chat_view.setOpenLinks(False)
        self.chat_view.anchorClicked.connect(self._on_chat_link)
        ag_lay.addWidget(self.chat_view, 1)

        self.appr_bar = QFrame()
        self.appr_bar.setObjectName("ApprovalBar")
        self.appr_bar.setVisible(False)
        ap_lay = QVBoxLayout(self.appr_bar)
        ap_lay.setContentsMargins(10, 9, 10, 9)
        ap_lay.setSpacing(6)
        self.appr_title = QLabel("⚠ Требуется подтверждение")
        self.appr_title.setStyleSheet("color: #fbbf24; font-weight: 700; font-size: 12.5px;")
        self.appr_detail = QLabel("")
        self.appr_detail.setWordWrap(True)
        self.appr_detail.setStyleSheet("font-family: Consolas; font-size: 11.5px; color: #fef3c7;")
        ap_btns = QHBoxLayout()
        b_ok = QPushButton("✓ Разрешить")
        b_ok.setObjectName("SuccessBtn")
        b_ok.clicked.connect(lambda: self._resolve_approval(True))
        b_no = QPushButton("✕ Отклонить")
        b_no.setObjectName("DangerBtn")
        b_no.clicked.connect(lambda: self._resolve_approval(False))
        ap_btns.addWidget(b_ok)
        ap_btns.addWidget(b_no)
        ap_lay.addWidget(self.appr_title)
        ap_lay.addWidget(self.appr_detail)
        ap_lay.addLayout(ap_btns)
        ag_lay.addWidget(self.appr_bar)

        # Attachments strip
        self.att_lbl = QLabel("")
        self.att_lbl.setVisible(False)
        self.att_lbl.setStyleSheet("background: rgba(99,102,241,35); color: #c7d2fe; border: 1px solid rgba(129,140,248,60); border-radius: 7px; padding: 4px 8px; font-size: 11.5px;")
        ag_lay.addWidget(self.att_lbl)

        opts_row = QHBoxLayout()
        self.agent_chk = QCheckBox("Файлы и ПК")
        self.agent_chk.setChecked(True)
        self.shell_chk = QCheckBox("PowerShell")
        self.shell_chk.setChecked(True)
        self.meta_lbl = QLabel("")
        self.meta_lbl.setStyleSheet("font-size: 11px; color: #6b6b7a;")
        opts_row.addWidget(self.agent_chk)
        opts_row.addWidget(self.shell_chk)
        opts_row.addStretch()
        opts_row.addWidget(self.meta_lbl)
        ag_lay.addLayout(opts_row)

        # Action toolbar above input: Attach file, Screenshot, Voice Mic, Clear attachments
        media_row = QHBoxLayout()
        btn_att = QPushButton("📎 Файл")
        btn_att.setToolTip("Прикрепить файл кода или картинку")
        btn_att.clicked.connect(self.attach_file_dialog)
        btn_scr = QPushButton("📸 Экран")
        btn_scr.setToolTip("Сделать скриншот экрана и показать модели")
        btn_scr.clicked.connect(self.capture_screen)
        self.mic_btn = QPushButton("🎤 Голос")
        self.mic_btn.setToolTip("Надиктовать задачу голосом (локальный Whisper)")
        self.mic_btn.clicked.connect(self.toggle_voice)
        self.clr_att_btn = QPushButton("✕ Вложения")
        self.clr_att_btn.setVisible(False)
        self.clr_att_btn.clicked.connect(self.clear_attachments)
        media_row.addWidget(btn_att)
        media_row.addWidget(btn_scr)
        media_row.addWidget(self.mic_btn)
        media_row.addStretch()
        media_row.addWidget(self.clr_att_btn)
        ag_lay.addLayout(media_row)

        inp_row = QHBoxLayout()
        self.chat_input = ChatInputBox()
        self.chat_input.setObjectName("ChatInput")
        self.chat_input.setPlaceholderText("Задача... (Enter — отправить, Shift+Enter — перенос)")
        self.chat_input.setFixedHeight(62)
        self.chat_input.send_requested.connect(self.on_send_or_stop)
        self.send_btn = QPushButton("Отправить")
        self.send_btn.setObjectName("PrimaryBtn")
        self.send_btn.setFixedHeight(62)
        self.send_btn.clicked.connect(self.on_send_or_stop)
        inp_row.addWidget(self.chat_input, 1)
        inp_row.addWidget(self.send_btn)
        ag_lay.addLayout(inp_row)

        splitter.addWidget(sidebar)
        splitter.addWidget(center)
        splitter.addWidget(agent)
        splitter.setSizes([270, 740, 470])

    # === Multi-Chat Persistence ===
    def _load_or_init_chats(self):
        chats = self.chat_store.list_chats()
        if not chats:
            c = self.chat_store.create("Новый чат")
            chats = [{"id": c["id"], "title": c["title"]}]
        last_id = self.settings.get("last_chat_id", "")
        target_id = last_id if any(x["id"] == last_id for x in chats) else chats[0]["id"]
        self._refresh_chat_dropdown(target_id)
        self._load_chat_by_id(target_id)

    def _refresh_chat_dropdown(self, select_id: str | None = None):
        chats = self.chat_store.list_chats()
        self.chat_cb.blockSignals(True)
        self.chat_cb.clear()
        sel_idx = 0
        for i, c in enumerate(chats):
            self.chat_cb.addItem(c["title"], c["id"])
            if c["id"] == select_id:
                sel_idx = i
        self.chat_cb.setCurrentIndex(sel_idx)
        self.chat_cb.blockSignals(False)

    def _stop_active_worker_for_switch(self):
        self._render_timer.stop()
        self._render_dirty = False
        if self.worker:
            w = self.worker
            self.worker = None
            try:
                w.disconnect()
            except Exception:
                pass
            if w.isRunning():
                w.abort()
                w.wait(1500)
        self._reset_send_btn()

    def _load_chat_by_id(self, cid: str):
        c = self.chat_store.load(cid)
        if not c:
            c = self.chat_store.create("Новый чат")
        self.current_chat = c
        self.chat_history = list(c.get("history", []))
        self.chat_html_blocks = list(c.get("html_blocks", []))
        self.code_snippets = list(c.get("code_snippets", []))
        self.cur_reasoning = ""
        self.cur_content = ""
        self.cur_tools_html = ""
        self._render_chat(live_assistant=False)

    def _save_current_chat(self):
        if not self.current_chat:
            return
        self.current_chat["history"] = self.chat_history
        self.current_chat["html_blocks"] = self.chat_html_blocks
        self.current_chat["code_snippets"] = self.code_snippets
        self.chat_store.save(self.current_chat)
        self._refresh_chat_dropdown(self.current_chat["id"])

    def _on_chat_selected(self, idx: int):
        if idx < 0:
            return
        self._stop_active_worker_for_switch()
        cid = self.chat_cb.itemData(idx)
        if cid:
            self._load_chat_by_id(cid)
            self._save_settings()

    def create_new_chat(self):
        self._stop_active_worker_for_switch()
        c = self.chat_store.create("Новый чат")
        self._refresh_chat_dropdown(c["id"])
        self._load_chat_by_id(c["id"])
        self.meta_lbl.setText("")
        self._save_settings()

    def delete_current_chat(self):
        if not self.current_chat:
            return
        self._stop_active_worker_for_switch()
        cid = self.current_chat["id"]
        self.chat_store.delete(cid)
        chats = self.chat_store.list_chats()
        if not chats:
            c = self.chat_store.create("Новый чат")
            self._refresh_chat_dropdown(c["id"])
            self._load_chat_by_id(c["id"])
        else:
            self._refresh_chat_dropdown(chats[0]["id"])
            self._load_chat_by_id(chats[0]["id"])
        self._save_settings()

    # === Attachments, Code Snippets (Ctrl+L), Screenshot, and Voice ===
    def _att_icon(self, kind: str) -> str:
        if kind == "image":
            return "🖼"
        if kind == "snippet":
            return "✂"
        return "📄"

    def _update_att_ui(self):
        if not self.pending_attachments:
            self.att_lbl.setVisible(False)
            self.clr_att_btn.setVisible(False)
            return
        names = [f"{self._att_icon(a['kind'])} {a['name']}" for a in self.pending_attachments]
        self.att_lbl.setText("Прикреплено: " + "  |  ".join(names))
        self.att_lbl.setVisible(True)
        self.clr_att_btn.setVisible(True)

    def send_selection_to_chat(self):
        ed = self.tabs.currentWidget()
        if not isinstance(ed, CodeEditor):
            self.meta_lbl.setText("Откройте файл в редакторе, чтобы отправить код (Ctrl+L)")
            return
        s_line, e_line, snippet, _has_sel = ed.get_selected_or_context_snippet()
        self._on_editor_ai_action("ask", ed.file_path, s_line, e_line, snippet)

    def _on_editor_ai_action(self, action: str, fpath: str, start_line: int, end_line: int, snippet: str):
        p = Path(fpath)
        rel = display_rel(p, self.workspace)
        rng = f"L{start_line}" if start_line == end_line else f"L{start_line}-{end_line}"
        badge_name = f"{p.name}:{rng}"
        # Avoid duplicate attachment for identical snippet
        self.pending_attachments = [
            a for a in self.pending_attachments
            if not (a.get("kind") == "snippet" and a.get("name") == badge_name and a.get("data") == snippet[:16000])
        ]
        self.pending_attachments.append({
            "kind": "snippet",
            "name": badge_name,
            "rel": rel,
            "path": str(p),
            "start_line": start_line,
            "end_line": end_line,
            "data": snippet[:16000],
        })
        self._update_att_ui()

        if action == "ask":
            self.chat_input.setFocus()
            self.meta_lbl.setText(f"Добавлен фрагмент {badge_name} — введите задачу и Enter")
            return

        if action == "fix":
            prompt = (
                f"Проверь, исправь возможные ошибки и улучши этот фрагмент кода в файле `{rel}` "
                f"(строки {start_line}-{end_line}). Если нужны правки — сразу примени их через edit_file."
            )
        else:
            prompt = f"Кратко и понятно объясни, как работает этот фрагмент кода в файле `{rel}` (строки {start_line}-{end_line})."

        self.chat_input.setPlainText(prompt)
        if self.model_state == "running" and not (self.worker and self.worker.isRunning()):
            self.on_send_or_stop()
        else:
            self.chat_input.setFocus()
            self.meta_lbl.setText(f"Готово ({badge_name}) — запустите модель и нажмите Enter")

    def clear_attachments(self):
        self.pending_attachments.clear()
        self._update_att_ui()

    def attach_file_dialog(self):
        fpath, _ = QFileDialog.getOpenFileName(
            self, "Прикрепить файл или изображение", self.workspace,
            "Все файлы (*.*);;Изображения (*.png *.jpg *.jpeg *.webp);;Код (*.py *.js *.ts *.html *.css *.json *.md *.sh *.ps1)"
        )
        if not fpath:
            return
        p = Path(fpath)
        if p.suffix.lower() in IMAGE_EXTS:
            pix = QPixmap(str(p))
            if pix.isNull():
                return
            b64 = self._pixmap_to_b64_jpeg(pix)
            self.pending_attachments.append({"kind": "image", "name": p.name, "data": b64})
        else:
            if is_binary_file(p):
                QMessageBox.information(self, "Бинарный файл", f"Файл {p.name} является бинарным. К чату можно прикреплять текстовые файлы кода или изображения.")
                return
            try:
                txt = p.read_text(encoding="utf-8", errors="replace")[:16000]
                self.pending_attachments.append({"kind": "text", "name": p.name, "data": txt})
            except Exception as e:
                QMessageBox.warning(self, "Ошибка чтения", str(e))
                return
        self._update_att_ui()

    def _pixmap_to_b64_jpeg(self, pix: QPixmap) -> str:
        if pix.width() > 1280:
            pix = pix.scaledToWidth(1280, Qt.TransformationMode.SmoothTransformation)
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        pix.save(buf, "JPEG", 82)
        return base64.b64encode(bytes(buf.data())).decode("ascii")

    def capture_screen(self):
        self._was_maximized = self.isMaximized()
        self.hide()
        QTimer.singleShot(420, self._do_screen_grab)

    def _do_screen_grab(self):
        try:
            scr = QApplication.primaryScreen()
            if scr:
                pix = scr.grabWindow(0)
                if not pix.isNull():
                    b64 = self._pixmap_to_b64_jpeg(pix)
                    self.pending_attachments.append({"kind": "image", "name": f"Скриншот ({pix.width()}x{pix.height()})", "data": b64})
                    self._update_att_ui()
        finally:
            self._restore_from_tray()

    def toggle_voice(self):
        if self.voice_worker and self.voice_worker.isRunning():
            return
        if not self.voice_rec.recording:
            try:
                self.voice_rec.start()
                self.mic_btn.setText("■ Стоп (запись...)")
                self.mic_btn.setObjectName("DangerBtn")
                self.mic_btn.style().unpolish(self.mic_btn)
                self.mic_btn.style().polish(self.mic_btn)
                self.meta_lbl.setText("Говорите в микрофон...")
            except Exception as e:
                QMessageBox.warning(self, "Микрофон недоступен", str(e))
        else:
            self.mic_btn.setEnabled(False)
            self.mic_btn.setText("⏳ Распознаю...")
            self.meta_lbl.setText("Whisper распознаёт речь...")
            self.voice_worker = VoiceTranscribeWorker(self.voice_rec)
            self.voice_worker.transcribed.connect(self._on_voice_done)
            self.voice_worker.failed.connect(self._on_voice_err)
            self.voice_worker.start()

    def _reset_mic_btn(self):
        self.mic_btn.setEnabled(True)
        self.mic_btn.setText("🎤 Голос")
        self.mic_btn.setObjectName("")
        self.mic_btn.style().unpolish(self.mic_btn)
        self.mic_btn.style().polish(self.mic_btn)

    def _on_voice_done(self, text: str):
        self._reset_mic_btn()
        if text:
            cur = self.chat_input.toPlainText().strip()
            self.chat_input.setPlainText((cur + " " + text).strip() if cur else text)
            self.chat_input.setFocus()
            self.meta_lbl.setText("Голос распознан!")
        else:
            self.meta_lbl.setText("Речь не распознана")

    def _on_voice_err(self, err: str):
        self._reset_mic_btn()
        self.meta_lbl.setText(f"Ошибка голоса: {err[:60]}")

    # === Find & Replace / Global Search ===
    def open_find_bar(self):
        if not isinstance(self.tabs.currentWidget(), CodeEditor):
            return
        self.find_bar.setVisible(True)
        self.find_in.setFocus()
        self.find_in.selectAll()

    def find_next(self):
        ed = self.tabs.currentWidget()
        q = self.find_in.text()
        if not isinstance(ed, CodeEditor) or not q:
            return
        if not ed.find(q):
            cur = ed.textCursor()
            cur.movePosition(QTextCursor.MoveOperation.Start)
            ed.setTextCursor(cur)
            ed.find(q)

    def replace_one(self):
        ed = self.tabs.currentWidget()
        q = self.find_in.text()
        rep = self.replace_in.text()
        if not isinstance(ed, CodeEditor) or not q:
            return
        cur = ed.textCursor()
        if cur.hasSelection() and cur.selectedText().lower() == q.lower():
            cur.insertText(rep)
        self.find_next()

    def replace_all(self):
        ed = self.tabs.currentWidget()
        q = self.find_in.text()
        rep = self.replace_in.text()
        if not isinstance(ed, CodeEditor) or not q:
            return
        cur = ed.textCursor()
        cur.movePosition(QTextCursor.MoveOperation.Start)
        ed.setTextCursor(cur)
        cnt = 0
        edit_cur = ed.textCursor()
        edit_cur.beginEditBlock()
        try:
            while ed.find(q):
                c = ed.textCursor()
                c.insertText(rep)
                cnt += 1
        finally:
            edit_cur.endEditBlock()
        if cnt:
            self.active_file_lbl.setText(f"Заменено вхождений: {cnt}")
        else:
            self.active_file_lbl.setText("Совпадений не найдено")

    def open_global_search(self):
        dlg = GlobalSearchDialog(self, self.workspace)
        dlg.jump_requested.connect(self._jump_to_file_line)
        dlg.exec()

    def _jump_to_file_line(self, fpath: str, line: int):
        self.open_file(fpath)
        ed = self.open_editors.get(str(Path(fpath).resolve()))
        if ed:
            ed.goto_line(line)

    # === Built-in Terminal ===
    def toggle_terminal(self):
        vis = not self.term_box.isVisible()
        self.term_box.setVisible(vis)
        if vis:
            self.term_in.setFocus()

    def _run_terminal_cmd(self):
        cmd = self.term_in.text().strip()
        if not cmd or (self.term_worker and self.term_worker.isRunning()):
            return
        self.term_in.clear()
        self.term_out.appendPlainText(f"PS {self.workspace}> {cmd}")
        self.term_worker = TerminalCommandWorker(cmd, self.workspace)
        self.term_worker.output_ready.connect(self._on_term_output)
        self.term_worker.start()

    def _on_term_output(self, out: str, rc: int):
        if out:
            self.term_out.appendPlainText(out)
        if rc != 0:
            self.term_out.appendPlainText(f"[exit code {rc}]")
        self.term_out.appendPlainText("")
        self.refresh_tree()

    # === Model & Telemetry ===
    def _on_telemetry(self, st: dict, si: dict):
        self.model_state = st.get("state", "stopped")
        gpu = si.get("gpu")
        if self.model_state == "running":
            has_img = bool((st.get("health") or {}).get("images"))
            gpu_short = gpu["name"].replace("NVIDIA GeForce ", "").replace("NVIDIA ", "")[:18] if gpu else "GPU"
            self.dot_lbl.setStyleSheet("color: #22c55e; font-size: 12px;")
            self.status_lbl.setText(f"Активна · {gpu_short}" + (" · Vision ✓" if has_img else ""))
            self.model_btn.setText("■ Стоп модели")
            self.model_btn.setObjectName("DangerBtn")
        elif self.model_state == "starting":
            self.dot_lbl.setStyleSheet("color: #f59e0b; font-size: 12px;")
            self.status_lbl.setText("Загрузка весов в VRAM и ОЗУ...")
            self.model_btn.setText("■ Отменить")
            self.model_btn.setObjectName("")
        else:
            self.dot_lbl.setStyleSheet("color: #52525b; font-size: 12px;")
            self.status_lbl.setText("Остановлена · память свободна")
            self.model_btn.setText("▶ Старт модели")
            self.model_btn.setObjectName("PrimaryBtn")
        self.model_btn.style().unpolish(self.model_btn)
        self.model_btn.style().polish(self.model_btn)

        self.lbl_cpu.setText(f"CPU: {si['cpu_pct']:.0f}% ({si['cpu_cores']}C/{si['cpu_threads']}T)")
        self.lbl_ram.setText(f"RAM: {si['ram_used_gb']} / {si['ram_total_gb']} GB")
        gpu = si.get("gpu")
        if gpu:
            self.lbl_gpu.setText(f"GPU: {gpu['util_pct']}% · {gpu['vram_used_mb']/1024:.1f}/{gpu['vram_total_mb']/1024:.0f}G · {gpu['temp_c']}°C")
        disks = si.get("disks") or []
        c_disk = next((d for d in disks if d["mount"].upper().startswith("C")), disks[0] if disks else None)
        if c_disk:
            self.lbl_disk.setText(f"SSD C: своб. {c_disk['free_gb']} / {c_disk['total_gb']} GB")

    def toggle_model(self):
        if self.model_state in ("running", "starting"):
            self.status_lbl.setText("Остановка движка...")
            threading.Thread(target=self.mgr.stop, daemon=True).start()
        else:
            self.status_lbl.setText("Запуск модели...")
            threading.Thread(target=self.mgr.start, daemon=True).start()

    # === File Explorer & Context Menu ===
    def pick_folder(self):
        chosen = QFileDialog.getExistingDirectory(self, "Выберите рабочую папку", self.workspace)
        if chosen:
            self.workspace = chosen
            self.ws_edit.setText(chosen)
            self.refresh_tree()
            self._save_settings()

    def _on_ws_typed(self):
        p = self.ws_edit.text().strip()
        if p and Path(p).is_dir():
            self.workspace = p
            self.refresh_tree()
            self._save_settings()

    def refresh_tree(self):
        self.tree.clear()
        root_p = Path(self.workspace)
        if not root_p.is_dir():
            return
        self._populate_node(self.tree.invisibleRootItem(), root_p)
        if self.filter_edit.text().strip():
            self.filter_tree(self.filter_edit.text())

    def _populate_node(self, parent_item, folder: Path):
        try:
            entries = sorted(folder.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))
        except Exception:
            return
        for e in entries[:250]:
            if e.name in SKIP_DIRS:
                continue
            icon = "▸ " if e.is_dir() else "◇ "
            item = QTreeWidgetItem(parent_item, [icon + e.name])
            item.setData(0, Qt.ItemDataRole.UserRole, str(e))
            item.setData(0, Qt.ItemDataRole.UserRole + 1, e.is_dir())
            if e.is_dir():
                QTreeWidgetItem(item, ["..."])

    def _on_tree_expand(self, item: QTreeWidgetItem):
        if item.childCount() == 1 and item.child(0).text(0) == "...":
            item.takeChildren()
            self._populate_node(item, Path(item.data(0, Qt.ItemDataRole.UserRole)))

    def _on_tree_click(self, item: QTreeWidgetItem, _col: int):
        is_dir = item.data(0, Qt.ItemDataRole.UserRole + 1)
        path = item.data(0, Qt.ItemDataRole.UserRole)
        if not path:
            return
        if is_dir:
            item.setExpanded(not item.isExpanded())
        else:
            self.open_file(path)

    def _filter_recursive(self, item: QTreeWidgetItem, q: str) -> bool:
        own_match = (not q) or (q in item.text(0).lower())
        child_match = False
        for i in range(item.childCount()):
            ch = item.child(i)
            if ch.text(0) == "...":
                continue
            if self._filter_recursive(ch, q):
                child_match = True
        visible = own_match or child_match
        item.setHidden(not visible)
        if q and child_match:
            item.setExpanded(True)
        return visible

    def filter_tree(self, text: str):
        q = text.strip().lower()
        for i in range(self.tree.topLevelItemCount()):
            self._filter_recursive(self.tree.topLevelItem(i), q)

    def _show_tree_menu(self, pos):
        item = self.tree.itemAt(pos)
        menu = QMenu(self)
        target_dir = Path(self.workspace)
        item_path = None
        is_dir = True
        if item:
            item_path = Path(item.data(0, Qt.ItemDataRole.UserRole))
            is_dir = bool(item.data(0, Qt.ItemDataRole.UserRole + 1))
            target_dir = item_path if is_dir else item_path.parent

        act_new_f = QAction("+ Новый файл здесь", self)
        act_new_f.triggered.connect(lambda: self._create_in_dir(target_dir, is_folder=False))
        act_new_d = QAction("+ Новая папка здесь", self)
        act_new_d.triggered.connect(lambda: self._create_in_dir(target_dir, is_folder=True))
        menu.addAction(act_new_f)
        menu.addAction(act_new_d)

        if item_path:
            menu.addSeparator()
            if not is_dir:
                act_att = QAction("📎 Прикрепить к чату", self)
                act_att.triggered.connect(lambda: self._attach_path(item_path))
                menu.addAction(act_att)
            act_copy = QAction("Копировать путь", self)
            act_copy.triggered.connect(lambda: QApplication.clipboard().setText(str(item_path)))
            act_exp = QAction("Показать в Проводнике Windows", self)
            act_exp.triggered.connect(lambda: subprocess.Popen(["explorer", f"/select,{item_path}"], creationflags=CREATE_NO_WINDOW))
            menu.addAction(act_copy)
            menu.addAction(act_exp)
            if not is_dir:
                act_del = QAction("Удалить файл", self)
                act_del.triggered.connect(lambda: self._delete_file_ui(item_path))
                menu.addSeparator()
                menu.addAction(act_del)

        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _attach_path(self, p: Path):
        if p.suffix.lower() in IMAGE_EXTS:
            pix = QPixmap(str(p))
            if not pix.isNull():
                self.pending_attachments.append({"kind": "image", "name": p.name, "data": self._pixmap_to_b64_jpeg(pix)})
        else:
            if is_binary_file(p):
                QMessageBox.information(self, "Бинарный файл", f"Файл {p.name} является бинарным и не может быть прикреплён как текст.")
                return
            self.pending_attachments.append({"kind": "text", "name": p.name, "data": p.read_text(encoding="utf-8", errors="replace")[:16000]})
        self._update_att_ui()

    def _create_in_dir(self, base_dir: Path, is_folder: bool):
        title = "Новая папка" if is_folder else "Новый файл"
        name, ok = QInputDialog.getText(self, title, f"Имя в {base_dir.name}:")
        if ok and name.strip():
            full = base_dir / name.strip()
            if is_folder:
                full.mkdir(parents=True, exist_ok=True)
            else:
                full.parent.mkdir(parents=True, exist_ok=True)
                if not full.exists():
                    full.write_text("", encoding="utf-8")
                self.open_file(str(full), force_reload=True)
            self.refresh_tree()

    def _delete_file_ui(self, path: Path):
        reply = QMessageBox.question(self, "Удаление файла", f"Удалить файл {path.name}?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            try:
                key = str(path.resolve())
                if key in self.open_editors:
                    idx = self.tabs.indexOf(self.open_editors[key])
                    if idx >= 0:
                        self.open_editors[key].set_dirty(False)
                        self._close_tab(idx)
                path.unlink(missing_ok=True)
                self.refresh_tree()
            except Exception as e:
                QMessageBox.warning(self, "Ошибка", str(e))

    # === Editor ===
    def _update_tab_title(self, ed: CodeEditor):
        idx = self.tabs.indexOf(ed)
        if idx >= 0:
            name = Path(ed.file_path).name
            self.tabs.setTabText(idx, f"{name} •" if ed.dirty else name)

    def open_file(self, fpath: str, force_reload: bool = False):
        p = Path(fpath).resolve()
        key = str(p)
        if not p.is_file():
            return
        if key in self.open_editors:
            ed = self.open_editors[key]
            if force_reload:
                ed.reload_content(p.read_text(encoding="utf-8", errors="replace"))
            self.tabs.setCurrentWidget(ed)
            self.center_stack.setCurrentIndex(1)
            self.save_btn.setVisible(True)
            self.ask_sel_btn.setVisible(True)
            self.active_file_lbl.setText(key)
            return
        if p.stat().st_size > 2_000_000:
            QMessageBox.warning(self, "Файл слишком большой", "Редактор открывает файлы до 2 МБ.")
            return
        if p.suffix.lower() in IMAGE_EXTS:
            ans = QMessageBox.question(
                self, "Изображение",
                f"Прикрепить изображение «{p.name}» к чату, чтобы модель увидела его через Vision?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if ans == QMessageBox.StandardButton.Yes:
                self._attach_path(p)
            return
        if is_binary_file(p):
            QMessageBox.information(self, "Бинарный файл", f"Файл «{p.name}» является бинарным и не открывается в текстовом редакторе.")
            return
        ed = CodeEditor(key, p.read_text(encoding="utf-8", errors="replace"))
        ed.dirty_changed.connect(lambda _d, e=ed: self._update_tab_title(e))
        ed.ai_action_requested.connect(self._on_editor_ai_action)
        self.open_editors[key] = ed
        idx = self.tabs.addTab(ed, p.name)
        self.tabs.setCurrentIndex(idx)
        self.center_stack.setCurrentIndex(1)
        self.save_btn.setVisible(True)
        self.ask_sel_btn.setVisible(True)
        self.active_file_lbl.setText(key)

    def _close_tab(self, index: int):
        w = self.tabs.widget(index)
        if isinstance(w, CodeEditor):
            if w.dirty:
                ans = QMessageBox.question(
                    self, "Несохранённые изменения",
                    f"Сохранить изменения в {Path(w.file_path).name} перед закрытием?",
                    QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
                )
                if ans == QMessageBox.StandardButton.Cancel:
                    return
                if ans == QMessageBox.StandardButton.Save:
                    Path(w.file_path).write_text(w.toPlainText(), encoding="utf-8")
                    w.set_dirty(False)
            self.open_editors.pop(w.file_path, None)
        self.tabs.removeTab(index)
        if self.tabs.count() == 0:
            self.center_stack.setCurrentIndex(0)
            self.save_btn.setVisible(False)
            self.ask_sel_btn.setVisible(False)
            self.find_bar.setVisible(False)
            self.active_file_lbl.setText("Нет открытых файлов")

    def _on_tab_changed(self, index: int):
        w = self.tabs.widget(index)
        if isinstance(w, CodeEditor):
            self.active_file_lbl.setText(w.file_path)
            self.save_btn.setVisible(True)
            self.ask_sel_btn.setVisible(True)

    def save_current_file(self):
        w = self.tabs.currentWidget()
        if isinstance(w, CodeEditor):
            Path(w.file_path).write_text(w.toPlainText(), encoding="utf-8")
            w.set_dirty(False)
            self.active_file_lbl.setText(f"Сохранено: {w.file_path}")

    def new_file_prompt(self):
        self._create_in_dir(Path(self.workspace), is_folder=False)

    # === Agent Chat + Diff/Undo ===
    def _on_profile_changed(self, idx: int):
        if idx == 2:
            self.effort_cb.setCurrentIndex(1)
        elif idx == 1:
            self.full_pc_chk.setChecked(True)
            self.effort_cb.setCurrentIndex(0)
        elif idx == 0:
            self.effort_cb.setCurrentIndex(0)
        else:
            self.effort_cb.setCurrentIndex(2)
        self._save_settings()

    def _close_tab_for_path(self, fpath: str):
        try:
            key = str(Path(fpath).resolve())
        except Exception:
            key = fpath
        if key in self.open_editors:
            ed = self.open_editors[key]
            idx = self.tabs.indexOf(ed)
            if idx >= 0:
                ed.set_dirty(False)
                self._close_tab(idx)

    def _handle_touched_file(self, touched: str):
        if not touched:
            return
        self.refresh_tree()
        if touched.startswith("__DELETED__:"):
            self._close_tab_for_path(touched[len("__DELETED__:"):])
        elif touched != "__DELETED__":
            self.open_file(touched, force_reload=True)

    def _on_chat_link(self, url: QUrl):
        u = url.toString()
        if u.startswith("copy:"):
            try:
                idx = int(u[len("copy:"):].lstrip("/"))
                if 0 <= idx < len(self.code_snippets):
                    QApplication.clipboard().setText(self.code_snippets[idx])
                    self.meta_lbl.setText("Код скопирован в буфер обмена!")
            except Exception:
                pass
        elif u.startswith("undo:"):
            uid = u[len("undo:"):].lstrip("/")
            ok, msg, touched = UNDO_STORE.revert(uid)
            self.meta_lbl.setText(msg)
            color = "#4ade80" if ok else "#fbbf24"
            self.chat_html_blocks.append(f"<div style='color:{color};font-size:12px;margin:4px 0;'>↩ {html_lib.escape(msg)}</div>")
            self._render_chat(live_assistant=False)
            self._save_current_chat()
            if ok and touched:
                self._handle_touched_file(touched)

    def _format_diff_html(self, diff_info: dict) -> str:
        uid = diff_info["undo_id"]
        diff_txt = diff_info.get("diff", "")
        fname = diff_info.get("file", "")
        rows = []
        for ln in diff_txt.splitlines():
            esc_ln = html_lib.escape(ln)
            if ln.startswith("+") and not ln.startswith("+++"):
                rows.append(f"<span style='color:#4ade80;background:#052e16;'>{esc_ln}</span>")
            elif ln.startswith("-") and not ln.startswith("---"):
                rows.append(f"<span style='color:#f87171;background:#3b0a0a;'>{esc_ln}</span>")
            elif ln.startswith("@@"):
                rows.append(f"<span style='color:#818cf8;'>{esc_ln}</span>")
            else:
                rows.append(f"<span style='color:#94a3b8;'>{esc_ln}</span>")
        diff_body = "<br>".join(rows) if rows else "<span style='color:#8b8b97;'>(без текстовых изменений)</span>"
        return (
            f"<div style='background:#08080c;border:1px solid #272738;border-radius:8px;padding:6px 8px;margin:4px 0 8px 0;font-family:Consolas;font-size:11px;'>"
            f"<div style='margin-bottom:4px;color:#c7d2fe;'>Diff: <b>{html_lib.escape(fname)}</b> &nbsp; "
            f"<a href='undo:{uid}' style='color:#fbbf24;text-decoration:none;'>[↩ Откатить правку]</a></div>"
            f"{diff_body}</div>"
        )

    def _flush_live_render(self):
        if self._render_dirty:
            self._render_dirty = False
            self._render_chat(live_assistant=True)

    def _render_chat(self, live_assistant: bool = False):
        parts = list(self.chat_html_blocks)
        if live_assistant:
            body = ""
            if self.cur_reasoning:
                body += f"<div style='color:#8b8b9e;font-size:11.5px;border-left:2px solid #6366f1;padding-left:8px;margin-bottom:6px;'>{html_lib.escape(self.cur_reasoning[-1200:]).replace(chr(10), '<br>')}</div>"
            if self.cur_tools_html:
                body += self.cur_tools_html
            if self.cur_content:
                body += self._md_to_html(self.cur_content, register_copy=False)
            elif not body:
                body = "<span style='color:#8b8b97;'>Агент думает...</span>"
            parts.append(f"<div style='background:#14141c;border:1px solid #262634;border-radius:10px;padding:10px 12px;margin:6px 0;'>{body}</div>")
        self.chat_view.setHtml("<html><body style='color:#f2f2f6;font-family:Segoe UI;font-size:13px;'>" + "".join(parts) + "</body></html>")
        sb = self.chat_view.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _md_to_html(self, text: str, register_copy: bool = True) -> str:
        segs = text.split("```")
        out = []
        for i, s in enumerate(segs):
            if i % 2 == 0:
                t = html_lib.escape(s)
                t = re.sub(r"`([^`\n]+)`", r"<code style='background:#09090d;color:#a5b4fc;padding:1px 4px;border-radius:4px;font-family:Consolas;'>\1</code>", t)
                t = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", t)
                out.append(t.replace("\n", "<br>"))
            else:
                nl = s.find("\n")
                lang = s[:nl].strip() if nl >= 0 else "code"
                code = s[nl + 1:] if nl >= 0 else s
                copy_link = ""
                if register_copy:
                    snip_idx = len(self.code_snippets)
                    self.code_snippets.append(code)
                    copy_link = f" &nbsp; <a href='copy:{snip_idx}' style='color:#818cf8;text-decoration:none;'>[Копировать]</a>"
                out.append(
                    f"<div style='background:#09090d;border:1px solid #262634;border-radius:8px;padding:6px 8px;margin:6px 0;'>"
                    f"<div style='font-size:10.5px;color:#8b8b97;margin-bottom:4px;font-family:Consolas;'>{html_lib.escape(lang or 'code')}{copy_link}</div>"
                    f"<pre style='margin:0;font-family:Consolas;font-size:12px;color:#dbeafe;white-space:pre-wrap;'>{html_lib.escape(code)}</pre></div>"
                )
        return "".join(out)

    def on_send_or_stop(self):
        if self.worker and self.worker.isRunning():
            self.worker.abort()
            self.appr_bar.setVisible(False)
            self.send_btn.setEnabled(False)
            self.send_btn.setText("Остановка...")
            return

        text = self.chat_input.toPlainText().strip()
        if not text and not self.pending_attachments:
            return
        if self.model_state != "running":
            QMessageBox.information(self, "Модель ещё не готова", "Дождитесь зелёного статуса модели в левой панели (или нажмите «▶ Старт модели»).")
            return

        self.chat_input.clear()
        atts = list(self.pending_attachments)
        self.clear_attachments()

        # Build message content (plain text or multimodal with attached files/images)
        text_parts = []
        if text:
            text_parts.append(text)
        for a in atts:
            if a["kind"] == "text":
                text_parts.append(f"\n\n--- Прикреплённый файл: {a['name']} ---\n{a['data']}")
            elif a["kind"] == "snippet":
                text_parts.append(
                    f"\n\n--- Выделенный код из файла `{a.get('rel', a['name'])}` "
                    f"(строки {a.get('start_line', 1)}-{a.get('end_line', 1)}) ---\n"
                    f"```\n{a['data']}\n```"
                )
        combined_text = "\n".join(text_parts) if text_parts else "Проанализируй прикреплённое изображение."

        img_atts = [a for a in atts if a["kind"] == "image"]
        if img_atts:
            msg_content = [{"type": "text", "text": combined_text}]
            for im in img_atts:
                msg_content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{im['data']}"}})
            self.chat_history.append({"role": "user", "content": msg_content})
        else:
            self.chat_history.append({"role": "user", "content": combined_text})

        # Auto-title new chat from first user prompt or attachment
        if self.current_chat.get("title") == "Новый чат":
            seed = text or (atts[0]["name"] if atts else "")
            if seed:
                self.current_chat["title"] = seed[:34] + ("…" if len(seed) > 34 else "")

        att_badge = ""
        if atts:
            att_badge = "<div style='font-size:11px;color:#a5b4fc;margin-bottom:4px;'>" + " · ".join(
                f"{self._att_icon(a['kind'])} {html_lib.escape(a['name'])}" for a in atts
            ) + "</div>"
        self.chat_html_blocks.append(
            f"<div style='background:#222146;border:1px solid #4338ca;border-radius:10px;padding:9px 12px;margin:6px 0 6px 24px;'>"
            f"<b>Вы:</b><br>{att_badge}{html_lib.escape(text or '(вложение)').replace(chr(10), '<br>')}</div>"
        )
        self.cur_reasoning = ""
        self.cur_content = ""
        self.cur_tools_html = ""
        self._render_chat(live_assistant=True)
        self._render_timer.start()

        prof_map = {0: "coding", 1: "system", 2: "kali", 3: "chat"}
        eff_map = {0: "low", 1: "high", 2: "none"}

        self.send_btn.setText("Стоп")
        self.send_btn.setObjectName("DangerBtn")
        self.send_btn.style().unpolish(self.send_btn)
        self.send_btn.style().polish(self.send_btn)

        self.worker = AgentWorker(
            self.current_chat.get("id", ""),
            self.chat_history,
            self.workspace,
            prof_map[self.profile_cb.currentIndex()],
            self.agent_chk.isChecked(),
            self.shell_chk.isChecked(),
            self.full_pc_chk.isChecked(),
            eff_map[self.effort_cb.currentIndex()],
            1.0,
        )
        self.worker.chunk_reasoning.connect(self._on_reasoning)
        self.worker.chunk_content.connect(self._on_content)
        self.worker.tool_started.connect(self._on_tool_start)
        self.worker.tool_finished.connect(self._on_tool_done)
        self.worker.approval_needed.connect(self._on_approval_needed)
        self.worker.finished_ok.connect(self._on_agent_done)
        self.worker.failed.connect(self._on_agent_error)
        self.worker.start()

    def _is_active_worker_signal(self) -> bool:
        s = self.sender()
        if s is None:
            return True
        return s is self.worker and getattr(s, "chat_id", None) == self.current_chat.get("id")

    def _on_reasoning(self, txt: str):
        if not self._is_active_worker_signal():
            return
        self.cur_reasoning += txt
        self._render_dirty = True

    def _on_content(self, txt: str):
        if not self._is_active_worker_signal():
            return
        self.cur_content += txt
        self._render_dirty = True

    def _on_tool_start(self, name: str, args_str: str):
        if not self._is_active_worker_signal():
            return
        short = args_str[:120] + ("…" if len(args_str) > 120 else "")
        self.cur_tools_html += f"<div style='background:#0d0d14;border:1px solid #3730a3;border-radius:7px;padding:6px 8px;margin:4px 0;font-family:Consolas;font-size:11.5px;color:#a5b4fc;'>⚙ {html_lib.escape(name)}({html_lib.escape(short)})</div>"
        self._render_chat(live_assistant=True)

    def _on_tool_done(self, name: str, result: str, touched: str, diff_info):
        if not self._is_active_worker_signal():
            return
        short_res = html_lib.escape(result[:350]).replace("\n", "<br>")
        self.cur_tools_html += f"<div style='color:#86efac;font-family:Consolas;font-size:11px;margin:0 0 4px 8px;'>↳ {short_res}</div>"
        if isinstance(diff_info, dict):
            self.cur_tools_html += self._format_diff_html(diff_info)
        self._render_chat(live_assistant=True)
        self._handle_touched_file(touched)

    def _on_approval_needed(self, name: str, detail: str):
        if not self._is_active_worker_signal():
            return
        self.appr_title.setText(f"⚠ Требуется подтверждение ({name})")
        self.appr_detail.setText(detail)
        self.appr_bar.setVisible(True)

    def _resolve_approval(self, ok: bool):
        self.appr_bar.setVisible(False)
        if self.worker:
            self.worker.resolve_approval(ok)

    def _on_agent_done(self, history: list, dt: float, chunks: int):
        if not self._is_active_worker_signal():
            return
        self._render_timer.stop()
        self._render_dirty = False
        self.chat_history = history
        body = ""
        if self.cur_tools_html:
            body += self.cur_tools_html
        if self.cur_content:
            body += self._md_to_html(self.cur_content, register_copy=True)
        if body:
            self.chat_html_blocks.append(
                f"<div style='background:#14141c;border:1px solid #262634;border-radius:10px;padding:10px 12px;margin:6px 0;'>{body}</div>"
            )
        self._render_chat(live_assistant=False)
        self._save_current_chat()
        self.meta_lbl.setText(f"{chunks} ток. · {chunks/max(dt,0.1):.1f} tok/s ({dt:.1f} с)")
        self._reset_send_btn()

    def _on_agent_error(self, err: str):
        if not self._is_active_worker_signal():
            return
        self._render_timer.stop()
        self._render_dirty = False
        self.chat_html_blocks.append(f"<div style='color:#f87171;margin:6px 0;'>Ошибка: {html_lib.escape(err)}</div>")
        self._render_chat(live_assistant=False)
        self._save_current_chat()
        self._reset_send_btn()

    def _reset_send_btn(self):
        self.appr_bar.setVisible(False)
        self.send_btn.setEnabled(True)
        self.send_btn.setText("Отправить")
        self.send_btn.setObjectName("PrimaryBtn")
        self.send_btn.style().unpolish(self.send_btn)
        self.send_btn.style().polish(self.send_btn)

    def closeEvent(self, event):
        # Minimize to tray if enabled and not forced quit
        if not self._force_quit and self.tray_chk.isChecked() and QSystemTrayIcon.isSystemTrayAvailable():
            self._was_maximized = self.isMaximized()
            self._save_settings()
            self.hide()
            self.tray.showMessage("Qwen4 Studio", "Свёрнуто в трей — модель остаётся активной в фоне. Двойной клик по иконке откроет окно.", QSystemTrayIcon.MessageIcon.Information, 2500)
            event.ignore()
            return

        dirty_files = [Path(e.file_path).name for e in self.open_editors.values() if e.dirty]
        if dirty_files:
            ans = QMessageBox.question(
                self, "Несохранённые файлы",
                f"Есть несохранённые файлы ({', '.join(dirty_files)}). Выйти без сохранения?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if ans == QMessageBox.StandardButton.No:
                self._force_quit = False
                event.ignore()
                return

        self._save_settings()
        self._save_current_chat()
        self._render_timer.stop()
        self.voice_rec.cancel()
        self.telemetry.stop()
        if self.worker and self.worker.isRunning():
            self.worker.abort()
            self.worker.wait(2500)
        if self.term_worker and self.term_worker.isRunning():
            self.term_worker.wait(1500)
        if self.voice_worker and self.voice_worker.isRunning():
            self.voice_worker.wait(2000)
        self.telemetry.wait(2500)
        self.mgr.stop()
        self.tray.hide()
        event.accept()
        QApplication.quit()


SINGLE_INSTANCE_KEY = "Qwen4StudioSingleInstance_v1"


def main():
    set_windows_app_id()
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    if ICON_PATH.exists():
        app.setWindowIcon(QIcon(str(ICON_PATH)))

    ipc_server = None
    if "--allow-multi" not in sys.argv:
        probe = QLocalSocket()
        probe.connectToServer(SINGLE_INSTANCE_KEY)
        if probe.waitForConnected(250):
            probe.write(b"SHOW")
            probe.flush()
            probe.waitForBytesWritten(250)
            probe.disconnectFromServer()
            sys.exit(0)
        QLocalServer.removeServer(SINGLE_INSTANCE_KEY)
        ipc_server = QLocalServer()
        ipc_server.listen(SINGLE_INSTANCE_KEY)

    win = Qwen4StudioWindow(autostart_model=True)
    if ipc_server is not None:
        def _on_ipc_conn():
            sock = ipc_server.nextPendingConnection()
            if sock:
                sock.waitForReadyRead(100)
                sock.disconnectFromServer()
                sock.deleteLater()
            win._restore_from_tray()
        ipc_server.newConnection.connect(_on_ipc_conn)

    win.showNormal()
    win.raise_()
    win.activateWindow()
    rc = app.exec()
    if ipc_server is not None:
        ipc_server.close()
    sys.exit(rc)


if __name__ == "__main__":
    main()
