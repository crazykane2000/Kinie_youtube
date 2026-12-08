# SPDX-License-Identifier: GPL-3.0-or-later

import sys, os, shutil, sqlite3, subprocess, threading
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlparse
from PySide6.QtCore import QObject, Signal, Qt, QStandardPaths, QSize, QByteArray, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QCheckBox, QComboBox, QDialog, QFileDialog, QProgressBar, QPlainTextEdit, QMessageBox, QFrame, QScrollArea, QListWidget, QListWidgetItem, QStackedWidget, QInputDialog, QDoubleSpinBox, QSizePolicy)

from studio_history import StudioHistory
from studio_tools import AUDIO, VIDEO, IMAGE, AudioOverlay, Tool, export_tool, has_audio, overlay_audio
from offline_analysis import MODES, analyze
from offline_jobs import OfflineJob, Cancelled, run_job
from offline_ui import OfflineWorkspaces

APP_NAME = 'Catpops Media Studio Pro'
LINK_MODES = ('download', 'audio_download', 'transcript_download')
TRANSCRIBE_SCRIPT = r"""
import sys
import wave
from pathlib import Path

try:
    from faster_whisper import WhisperModel
except ModuleNotFoundError as error:
    if error.name != 'faster_whisper':
        raise
    raise SystemExit('Install the transcription engine with: python -m pip install faster-whisper')

import numpy as np

with wave.open(sys.argv[1], 'rb') as pcm:
    samples = np.frombuffer(pcm.readframes(pcm.getnframes()), dtype='<i2')
audio = samples.astype(np.float32) / 32768.0
model = WhisperModel('small', device='cpu', compute_type='int8')
segments, _ = model.transcribe(audio, vad_filter=True)
lines = [text for segment in segments if (text := segment.text.strip())]
if not lines:
    raise SystemExit('No speech detected. The MP3 was saved.')
Path(sys.argv[2]).write_text('\n'.join(lines) + '\n', encoding='utf-8')
"""


def bundled_engine(name):
    if not getattr(sys, 'frozen', False):
        return None
    executable = Path(sys.executable).parent / 'engines' / f'{name}.exe'
    return str(executable) if executable.is_file() else None

MEDIA_EXTENSIONS = ('.mp4', '.mkv', '.mov', '.webm', '.avi', '.m4v',
                    '.wav', '.mp3', '.m4a', '.aac', '.flac', '.ogg', '.opus', '.png', '.jpg', '.jpeg', '.webp', '.tiff', '.bmp', '.gif')
VIDEO_FILTER = 'Video (*.mp4 *.mkv *.mov *.webm *.avi *.m4v)'
AUDIO_FILTER = 'Audio (*.wav *.mp3 *.m4a *.aac *.flac *.ogg *.opus *.wma)'
WORKSPACE_ICONS = {
    'Dashboard': 'M3 10 12 3l9 7v10H3z M9 20v-6h6v6',
    'Add audio to video': 'M3 6h11v12H3z M7 12h3 M16 10l5-3v10l-5-3z',
    'Downloads & batch': 'M12 3v12m-4-4 4 4 4-4 M4 16v5h16v-5',
    'Video Studio': 'M3 5h18v14H3z M10 9l5 3-5 3z',
    'Audio Studio': 'M3 11v2m4-5v8m5-12v16m5-11v6m4-4v2',
    'Image Studio': 'M3 4h18v16H3z M3 17l5-5 4 4 3-3 6 6 M16 8h.01',
    'History': 'M12 7v5l3 2 M12 3a9 9 0 1 0 .01 0z',
    'Settings': 'M4 6h16M4 12h16M4 18h16 M8 4v4m8 2v4m-6 2v4',
    'Video Analyzer': 'M3 3v18h18 M7 17v-5m5 5V7m5 10v-7',
    'Color Studio': 'M12 3C9 8 5 11 5 15a7 7 0 0 0 14 0c0-4-4-7-7-12z M8 15a4 4 0 0 0 4 4',
    'Storyboard Studio': 'M3 4h18v16H3z M3 12h18 M12 4v16',
    'Caption Studio': 'M3 5h18v14H3z M6 13h4m-4 3h4m4-3h4m-4 3h4',
    'Prompt Builder': 'M5 3h10l4 4v14H5z M8 11h8m-8 4h8m-8 3h5',
    'Media Toolbox': 'M3 8h18v12H3z M8 8V4h8v4 M3 13h18 M10 12v3h4v-3',
}


STYLESHEET = """
QWidget { color: #20242d; font-family: "Segoe UI"; font-size: 13px; font-weight: 400; }
QWidget#window { background: transparent; }
QFrame#shell { background: #edf0ef; border: 1px solid #d3dbd7; border-radius: 3px; }
QLabel#brand { font-size: 15px; font-weight: 500; }
QListWidget#navigation { background: #ffffff; border: 1px solid #e1e4e9; border-radius: 3px; outline: 0; padding: 5px; }
QListWidget#navigation::item { padding: 0 10px; border-radius: 3px; }
QListWidget#navigation::item:hover { background: #f0f2f6; }
QListWidget#navigation::item:selected { background: #dcfa78; }
QListWidget#navigation:focus { border: 1px solid #727d91; }
QListWidget#navigation QScrollBar:vertical { width: 5px; background: transparent; }
QListWidget#navigation QScrollBar::handle:vertical { background: #b5bdca; border-radius: 2px; min-height: 24px; }
QListWidget#navigation QScrollBar::add-line:vertical, QListWidget#navigation QScrollBar::sub-line:vertical { height: 0; }
QFrame#surface { background: #ffffff; border: 1px solid #e1e4e9; border-radius: 3px; }
QFrame#feature { background: qlineargradient(x1:0, y1:1, x2:1, y2:0, stop:0 #f8fcff, stop:0.56 #e5f4fc, stop:1 #a7d7f6); border-radius: 3px; }
QLabel#pageTitle { font-size: 25px; font-weight: 500; }
QLabel#section { font-size: 16px; font-weight: 500; }
QLabel#fieldLabel, QLabel#source { color: #535b68; }
QFrame#divider { background: #e7e9ee; }
QScrollArea#linkQueue { border: 0; background: transparent; }
QScrollArea#workspaceScroll, QWidget#workspaceContent { border: 0; background: transparent; }
QWidget#linkList { background: #ffffff; }
QFrame#linkBadge { background: #f3f4f7; border: 1px solid #e1e4e9; border-radius: 3px; }
QLabel#fileCount { background: #dcfa78; color: #25332e; border-radius: 3px; padding: 4px 8px; }
QLabel#emptyQueue { background: #f8f9fb; border: 1px dashed #b5bdca; border-radius: 3px; padding: 12px; }
QListWidget#fileQueue { background: #f8f9fb; border: 1px solid #e1e4e9; border-radius: 3px; }
QFrame#fileRow { border-bottom: 1px solid #e1e4e9; }
QPushButton#removeLink { background: transparent; border-color: transparent; padding: 0; }
QPushButton#removeLink:hover, QPushButton#removeLink:focus { background: #e8ebf0; border-color: #b5bdca; }
QLineEdit, QComboBox, QPlainTextEdit, QDoubleSpinBox {
    background: #f8f9fb; border: 1px solid #e1e4e9; border-radius: 3px; padding: 8px 10px;
    selection-background-color: #25332e; selection-color: white;
}
QComboBox QAbstractItemView { background: #ffffff; selection-background-color: #dcece3; selection-color: #20242d; }
QPushButton {
    background: #f8f9fb; border: 1px solid #e1e4e9; border-radius: 3px;
    padding: 8px 13px;
}
QPushButton:hover, QPushButton:checked { background: #f0f2f6; border-color: #b5bdca; }
QPushButton[primary="true"] { background: #dcfa78; border-color: #dcfa78; color: #25332e; }
QPushButton[primary="true"]:hover { background: #c8eb58; }
QPushButton:disabled, QPushButton[primary="true"]:disabled { background: #f0f1f4; border-color: #e6e8ec; color: #626b79; }
QPushButton:focus, QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus { border: 1px solid #727d91; }
QPushButton[primary="true"]:focus { border-color: #43572d; }
QPushButton[windowControl="true"] { background: transparent; border-color: transparent; padding: 0; font-family: "Segoe UI Symbol"; font-size: 15px; font-weight: 400; }
QPushButton[windowControl="true"]:hover { background: #f0f2f6; }
QPushButton[windowControl="true"]:focus { border-color: #727d91; }
QPushButton#closeWindow:hover { background: #f9e4e4; color: #9d2e36; }
QProgressBar { border: 0; background: #eceef2; border-radius: 3px; }
QProgressBar::chunk { background: #9ab948; border-radius: 3px; }
"""


class Events(QObject):
    log = Signal(str)
    progress = Signal(int)
    output = Signal(object)
    analysis = Signal(object, object)
    prompt = Signal(object)
    caption = Signal(str)
    region = Signal(object, object, bytes)
    sources_changed = Signal(object)
    busy_changed = Signal(bool)
    done = Signal(str, object)

def workspace_icon(path):
    icon = QIcon()
    for mode, color in ((QIcon.Mode.Normal, '#75848b'), (QIcon.Mode.Selected, '#25332e')):
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
               f'<path d="{path}" fill="none" stroke="{color}" stroke-width="1.7"'
               ' stroke-linejoin="round" stroke-linecap="round"/></svg>')
        pixmap = QPixmap(44, 44)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        QSvgRenderer(QByteArray(svg.encode())).render(painter)
        painter.end()
        pixmap.setDevicePixelRatio(2)
        icon.addPixmap(pixmap, mode)
    return icon


class TitleBar(QWidget):
    def __init__(self, window):
        super().__init__(window)
        self.studio = window
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 0, 2, 0)
        mark = QLabel()
        mark.setPixmap(window.windowIcon().pixmap(34, 34))
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        mark.setFixedSize(34, 34)
        layout.addWidget(mark)
        layout.addWidget(window.label(APP_NAME, 'brand'))
        layout.addStretch()
        self.add_control(layout, '\u2212', 'Minimize', window.showMinimized)
        self.maximize = self.add_control(layout, '\u25a1', 'Maximize', self.toggle_maximized)
        close = self.add_control(layout, '\u00d7', 'Close', window.close)
        close.setObjectName('closeWindow')

    def add_control(self, layout, glyph, name, action):
        button = QPushButton(glyph)
        button.setProperty('windowControl', True)
        button.setAccessibleName(name)
        button.setToolTip(name)
        button.setFixedSize(32, 32)
        button.clicked.connect(action)
        layout.addWidget(button)
        return button

    def toggle_maximized(self):
        if self.studio.isMaximized():
            self.studio.showNormal()
        else:
            self.studio.showMaximized()

    def sync_maximize_button(self):
        maximized = self.studio.isMaximized()
        name = 'Restore' if maximized else 'Maximize'
        self.maximize.setText('\u2750' if maximized else '\u25a1')
        self.maximize.setAccessibleName(name)
        self.maximize.setToolTip(name)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.studio.windowHandle().startSystemMove()
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.toggle_maximized()
        super().mouseDoubleClickEvent(event)


class LinkInput(QPlainTextEdit):
    submitted = Signal(str)

    def insertFromMimeData(self, data):
        if data.hasText():
            self.submitted.emit(data.text())
        else:
            super().insertFromMimeData(data)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.commit()
            event.accept()
        else:
            super().keyPressEvent(event)

    def commit(self):
        text = self.toPlainText().strip()
        if text:
            self.clear()
            self.submitted.emit(text)


class FileNameLabel(QLabel):
    def __init__(self, path):
        super().__init__(path.name)
        self.name = path.name
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setAccessibleName(path.name)
        self.setToolTip(str(path))
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.setText(self.fontMetrics().elidedText(self.name, Qt.TextElideMode.ElideMiddle, self.width()))


class FileQueue(QWidget):
    def __init__(self, remove):
        super().__init__()
        self.remove = remove
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(7)
        self.count = QLabel()
        self.count.setObjectName('fileCount')
        layout.addWidget(self.count, alignment=Qt.AlignmentFlag.AlignLeft)
        self.empty = QLabel('No files added. Drop files here or choose files below.')
        self.empty.setObjectName('emptyQueue')
        self.empty.setWordWrap(True)
        layout.addWidget(self.empty)
        self.files = QListWidget()
        self.files.setObjectName('fileQueue')
        self.files.setAccessibleName('Files ready for export')
        self.files.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        layout.addWidget(self.files)
        self.set_files(())

    def set_files(self, paths):
        self.files.clear()
        count = len(paths)
        self.count.setText('1 file added' if count == 1 else f'{count} files added')
        self.count.setVisible(bool(count))
        self.files.setVisible(bool(count))
        self.empty.setVisible(not count)
        if not count:
            return
        self.files.setFixedHeight(38 * min(count, 3) + 2)
        for path in paths:
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.AccessibleTextRole, path.name)
            item.setSizeHint(QSize(0, 38))
            self.files.addItem(item)
            row = QFrame()
            row.setObjectName('fileRow')
            layout = QHBoxLayout(row)
            layout.setContentsMargins(10, 3, 6, 3)
            layout.addWidget(FileNameLabel(path), 1)
            remove = QPushButton('Remove')
            remove.setAccessibleName(f'Remove {path.name}')
            remove.setToolTip(f'Remove {path.name} from the queue')
            remove.setFixedHeight(29)
            remove.clicked.connect(lambda _checked=False, file=path: self.remove(file))
            layout.addWidget(remove)
            self.files.setItemWidget(item, row)


class Studio(QWidget):
    def __init__(self, data_directory=None):
        super().__init__()
        self.setObjectName('window')
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle(APP_NAME)
        data_directory = data_directory or Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation))
        self.history = StudioHistory(Path(data_directory) / 'studio.sqlite3')
        self.setAcceptDrops(True)
        icon = QIcon(str(Path(__file__).with_name('assets') / 'kinie-yt.png'))
        self.setWindowIcon(icon)
        self.resize(1120, 685)
        self.events = Events()
        self.events.log.connect(self.add_log)
        self.events.progress.connect(self.set_progress)
        self.events.output.connect(self.show_artifact)
        self.events.done.connect(self.finished)
        self.busy = False
        self.cancel_requested = threading.Event()
        self.sources = ()
        self.file_queues = []
        self.overlay_videos = ()
        self.overlay_audio = None
        self.link_badges = {}
        self.buttons = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        shell = QFrame()
        shell.setObjectName('shell')
        layout.addWidget(shell)
        content = QVBoxLayout(shell)
        content.setContentsMargins(21, 16, 21, 17)
        content.setSpacing(10)

        self.title_bar = TitleBar(self)
        content.addWidget(self.title_bar)

        workspace = QHBoxLayout()
        workspace.setSpacing(16)
        content.addLayout(workspace, 1)
        self.navigation = QListWidget()
        self.navigation.setObjectName('navigation')
        self.navigation.setAccessibleName('Workspaces')
        self.navigation.setIconSize(QSize(22, 22))
        self.navigation.setMouseTracking(True)
        self.navigation.setSpacing(2)
        self.navigation.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.navigation.setFixedWidth(63)
        workspace.addWidget(self.navigation)
        self.pages = QStackedWidget()
        workspace.addWidget(self.pages, 1)
        self.navigation.currentRowChanged.connect(self.pages.setCurrentIndex)
        self.home_page()
        self.add_audio_page()
        downloads = self.new_page('Downloads & batch', scrollable=True)
        downloads.setContentsMargins(0, 8, 0, 4)
        downloads.addWidget(self.label('Downloads & batch', 'pageTitle'))
        tools = self.card(downloads)
        tools.addWidget(self.label('Online links', 'section'))
        self.url = LinkInput()
        self.url.setPlaceholderText('Paste media links')
        self.url.setAccessibleName('Media links')
        self.url.setTabChangesFocus(True)
        self.url.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.url.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.url.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.url.setFixedHeight(36)
        self.url.submitted.connect(self.add_links)
        tools.addWidget(self.url)
        tools.addWidget(self.label('Download only media you are authorized to obtain.', 'fieldLabel'))
        self.link_queue = QScrollArea()
        self.link_queue.setObjectName('linkQueue')
        self.link_queue.setAccessibleName('Queued media links')
        self.link_queue.setWidgetResizable(True)
        self.link_queue.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        link_list = QWidget()
        link_list.setObjectName('linkList')
        self.link_layout = QVBoxLayout(link_list)
        self.link_layout.setContentsMargins(0, 0, 5, 0)
        self.link_layout.setSpacing(4)
        self.link_layout.addStretch()
        self.link_queue.setWidget(link_list)
        self.link_queue.hide()
        tools.addWidget(self.link_queue)
        formats = QHBoxLayout()
        formats.setSpacing(10)
        self.quality = self.add_format(formats, 'Maximum video resolution', ['Best available', '4320', '2160', '1440', '1080', '720', '480', '360'])
        self.audio = self.add_format(formats, 'Audio file format', ['WAV', 'MP3', 'FLAC', 'AAC'])
        tools.addLayout(formats)

        actions = QHBoxLayout()
        self.button(actions, 'Download video', lambda: self.start('download'))
        self.button(actions, 'Download audio', lambda: self.start('audio_download'))
        self.button(actions, 'MP3 + transcript', lambda: self.start('transcript_download'), True)
        tools.addLayout(actions)
        self.keep_subtitles = QCheckBox('Download available subtitle tracks with video')
        tools.addWidget(self.keep_subtitles)
        tools = self.card(downloads)
        tools.addWidget(self.label('Local media', 'section'))
        imported = QHBoxLayout()
        self.add_file_queue(tools)
        self.button(imported, 'Choose files', self.choose_files)
        self.button(imported, 'Add folder', self.choose_media_folder)
        self.button(imported, 'Clear queue', lambda: self.set_sources(()))
        imported.addStretch()
        tools.addLayout(imported)
        actions = QHBoxLayout()
        self.export_mode = QComboBox()
        self.export_mode.setAccessibleName('Export type')
        for label, mode in [('MP4 video', 'video'), ('Silent video', 'silent'),
                            ('Audio + silent video', 'both'), ('AI vocal separation', 'vocals')]:
            self.export_mode.addItem(label, mode)
        actions.addWidget(self.export_mode, 1)
        self.button(actions, 'Extract audio', lambda: self.start('audio'))
        self.button(actions, 'Export', lambda: self.start(self.export_mode.currentData()), True)
        tools.addLayout(actions)
        transcript_actions = QHBoxLayout()
        self.button(transcript_actions, 'MP3 + transcript', lambda: self.start('transcript'), True)
        transcript_actions.addStretch()
        tools.addLayout(transcript_actions)
        downloads.addStretch()

        self.editor_page('Video Studio', VIDEO)
        self.editor_page('Audio Studio', AUDIO)
        self.editor_page('Image Studio', IMAGE)
        self.offline = OfflineWorkspaces(self)
        self.events.analysis.connect(self.offline.display_analysis)
        history_page = self.new_page('History')
        history_page.addWidget(self.label('Processing history', 'section'))
        self.history_list = QListWidget()
        self.history_list.setAccessibleName('Processing history')
        history_page.addWidget(self.history_list, 1)
        self.refresh_history()
        settings = self.new_page('Settings')
        settings.addWidget(self.label('Appearance', 'section'))
        self.theme = QComboBox()
        self.theme.addItems(['Light', 'Dark'])
        self.theme.setCurrentText(self.history.get('theme', 'Light'))
        self.theme.currentTextChanged.connect(self.change_theme)
        settings.addWidget(self.theme)
        settings.addWidget(self.label('Offline processing mode', 'section'))
        self.performance = QComboBox()
        self.performance.addItems(MODES)
        self.performance.setCurrentText(self.history.get('performance', 'Lite'))
        self.performance.currentTextChanged.connect(lambda mode: self.save_preference('performance', mode))
        settings.addWidget(self.performance)
        settings.addWidget(self.label('Lite uses one CPU thread and fewer samples. Balanced and Professional increase analysis sampling and encoding threads.', 'fieldLabel', wrap=True))
        toggle_navigation = QPushButton('Toggle sidebar')
        toggle_navigation.clicked.connect(lambda: self.navigation.setVisible(not self.navigation.isVisible()))
        settings.addWidget(toggle_navigation)
        settings.addStretch()
        self.navigation.setCurrentRow(0)
        command_palette = QShortcut(QKeySequence('Ctrl+K'), self)
        command_palette.activated.connect(self.choose_page)

        output_panel = self.card(content)
        output_panel.setContentsMargins(12, 9, 12, 9)
        output_panel.setSpacing(7)
        output = QHBoxLayout()
        output.addWidget(self.label('Save to', 'fieldLabel'))
        self.out = QLineEdit(self.history.get('output', str(Path.home() / 'Downloads' / APP_NAME)))
        self.out.editingFinished.connect(lambda: self.save_preference('output', self.out.text()))
        self.out.setAccessibleName('Output folder')
        output.addWidget(self.out, 1)
        self.button(output, 'Browse', self.choose_folder)
        self.button(output, 'Open folder', self.open_output)
        self.view_exports = QPushButton('View exports')
        self.view_exports.clicked.connect(self.open_dashboard_exports)
        self.view_exports.hide()
        output.addWidget(self.view_exports)
        self.activity = QPushButton('Activity')
        self.activity.setCheckable(True)
        output.addWidget(self.activity)
        output_panel.addLayout(output)

        status = QHBoxLayout()
        self.status = self.label('Ready', 'fieldLabel')
        self.status.setMinimumWidth(84)
        status.addWidget(self.status)
        self.bar = QProgressBar()
        self.bar.setFixedHeight(6)
        self.bar.setTextVisible(False)
        status.addWidget(self.bar, 1)
        self.cancel_button = QPushButton('Cancel job')
        self.cancel_button.clicked.connect(self.cancel_job)
        self.cancel_button.hide()
        status.addWidget(self.cancel_button)
        output_panel.addLayout(status)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setPlaceholderText('Processing details appear here.')
        self.log.setFixedHeight(84)
        self.log.hide()
        self.activity.toggled.connect(self.log.setVisible)
        output_panel.addWidget(self.log)
        self.set_progress(0)
        self.apply_theme(self.theme.currentText())

    def new_page(self, title, scrollable=False):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(12)
        if scrollable:
            page.setObjectName('workspaceContent')
            scroll = QScrollArea()
            scroll.setObjectName('workspaceScroll')
            scroll.setWidgetResizable(True)
            scroll.setWidget(page)
            self.pages.addWidget(scroll)
        else:
            self.pages.addWidget(page)
        item = QListWidgetItem()
        item.setIcon(workspace_icon(WORKSPACE_ICONS[title]))
        item.setToolTip(title)
        item.setData(Qt.ItemDataRole.AccessibleTextRole, title)
        item.setSizeHint(QSize(41, 42))
        self.navigation.addItem(item)
        return layout

    def open_page(self, title):
        for row in range(self.navigation.count()):
            item = self.navigation.item(row)
            if item.toolTip() == title:
                self.navigation.setCurrentItem(item)
                break

    def home_page(self):
        page = self.new_page('Dashboard', scrollable=True)
        page.setContentsMargins(0, 8, 0, 4)
        page.addWidget(self.label('Export media', 'pageTitle'))

        local = self.card(page)
        local.addWidget(self.label('1. Add video or audio', 'section'))
        self.add_file_queue(local)
        actions = QHBoxLayout()
        self.button(actions, 'Add local files', self.choose_files)
        self.button(actions, 'Clear queue', lambda: self.set_sources(()))
        self.button(actions, 'Paste a video link', self.open_link_workspace)
        actions.addStretch()
        local.addLayout(actions)

        actions_panel = self.card(page, 'feature')
        actions_panel.addWidget(self.label('2. Choose an action', 'section'))
        actions = QHBoxLayout()
        self.dashboard_action = QComboBox()
        self.dashboard_action.setAccessibleName('Export action')
        for label, operation in (
            ('MP3 + transcript', 'transcript'), ('Export MP3', AUDIO[1]),
            ('Export WAV', AUDIO[0]), ('Compress video to MP4', VIDEO[0]),
            ('Mute video', 'silent'),
        ):
            self.dashboard_action.addItem(label, operation)
        actions.addWidget(self.dashboard_action, 1)
        self.button(actions, 'Export', lambda: self.start(self.dashboard_action.currentData()), True)
        actions_panel.addLayout(actions)

        results = self.card(page)
        self.results_panel = results.parentWidget()
        results.addWidget(self.label('Exported files', 'section'))
        self.results_empty = self.label('Your exports will appear here when they’re ready.', 'fieldLabel')
        results.addWidget(self.results_empty)
        self.results_list = QListWidget()
        self.results_list.setObjectName('fileQueue')
        self.results_list.setAccessibleName('Exported files')
        self.results_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.results_list.hide()
        results.addWidget(self.results_list)
        page.addStretch()

    def show_artifact(self, path):
        item = QListWidgetItem()
        item.setSizeHint(QSize(0, 38))
        item.setData(Qt.ItemDataRole.AccessibleTextRole, path.name)
        self.results_list.insertItem(0, item)
        row = QFrame()
        row.setObjectName('fileRow')
        layout = QHBoxLayout(row)
        layout.setContentsMargins(10, 3, 6, 3)
        layout.addWidget(FileNameLabel(path), 1)
        action = 'Read transcript' if path.suffix.lower() == '.txt' else 'Open'
        button = QPushButton(action)
        button.setAccessibleName(f'{action}: {path.name}')
        button.setFixedHeight(29)
        button.clicked.connect(lambda: self.open_artifact(path))
        layout.addWidget(button)
        self.results_list.setItemWidget(item, row)
        self.results_list.setFixedHeight(38 * min(self.results_list.count(), 3) + 2)
        self.results_list.scrollToTop()
        self.results_empty.hide()
        self.results_list.show()
        self.view_exports.show()
        if self.pages.currentIndex() == 0:
            self.open_dashboard_exports()

    def open_dashboard_exports(self):
        self.open_page('Dashboard')
        self.pages.currentWidget().ensureWidgetVisible(self.results_panel, 0, 12)

    def open_artifact(self, path):
        if path.suffix.lower() == '.txt':
            try:
                contents = path.read_text(encoding='utf-8')
            except (OSError, UnicodeError) as error:
                QMessageBox.warning(self, 'Cannot read transcript', str(error))
                return
            dialog = QDialog(self)
            dialog.setWindowTitle(path.name)
            dialog.resize(680, 450)
            layout = QVBoxLayout(dialog)
            text = QPlainTextEdit(contents)
            text.setAccessibleName('Transcript text')
            text.setReadOnly(True)
            layout.addWidget(text)
            close = QPushButton('Close')
            close.clicked.connect(dialog.accept)
            layout.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)
            dialog.exec()
            return
        if not path.exists() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.resolve()))):
            QMessageBox.warning(self, 'Cannot open export', f'Could not open {path.name}.')

    @staticmethod
    def card(parent, role='surface'):
        panel = QFrame()
        panel.setObjectName(role)
        parent.addWidget(panel)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(15, 13, 15, 13)
        layout.setSpacing(7)
        return layout

    def open_link_workspace(self):
        self.open_page('Downloads & batch')
        self.pages.currentWidget().verticalScrollBar().setValue(0)
        self.url.setFocus()

    def editor_page(self, title, tools):
        page = self.new_page(title, scrollable=True)
        page.addWidget(self.label(title, 'pageTitle'))
        panel = self.card(page)
        panel.addWidget(self.label('1. Add files', 'section'))
        self.add_file_queue(panel)
        import_row = QHBoxLayout()
        file_filter = {'Video Studio': VIDEO_FILTER, 'Audio Studio': AUDIO_FILTER}.get(title)
        self.button(import_row, 'Choose files', lambda: self.choose_media_files(file_filter))
        self.button(import_row, 'Add folder', self.choose_media_folder)
        self.button(import_row, 'Clear queue', lambda: self.set_sources(()))
        import_row.addStretch()
        panel.addLayout(import_row)
        panel = self.card(page)
        panel.addWidget(self.label('2. Choose an operation', 'section'))
        actions = QHBoxLayout()
        picker = QComboBox()
        picker.setAccessibleName(f'{title} export preset')
        for tool in tools:
            picker.addItem(tool.label, tool)
        panel.addWidget(picker)
        if tools is not IMAGE:
            timing = QHBoxLayout()
            start = self.timing_control(timing, 'Start')
            duration = self.timing_control(timing, 'Duration')
            duration.setSpecialValueText('Full length')
            panel.addLayout(timing)
            self.button(actions, 'Export files', lambda: self.start(self.trimmed_tool(picker.currentData(), start.value(), duration.value())), True)
        else:
            self.button(actions, 'Export files', lambda: self.start(picker.currentData()), True)
        if tools is VIDEO:
            self.button(actions, 'Add or replace audio', self.open_audio_from_queue)
        actions.addStretch()
        panel.addLayout(actions)
        page.addStretch()

    def add_audio_page(self):
        page = self.new_page('Add audio to video')
        heading = QHBoxLayout()
        heading.addWidget(self.label('Add audio to video', 'section'), 1)
        self.button(heading, 'Load sample files', self.load_audio_sample)
        page.addLayout(heading)
        page.addWidget(self.label('1. Choose a video', 'fieldLabel'))
        video_row = QHBoxLayout()
        self.overlay_video_field = QLineEdit()
        self.overlay_video_field.setReadOnly(True)
        self.overlay_video_field.setAccessibleName('Videos to edit')
        self.overlay_video_field.setPlaceholderText('No video selected')
        video_row.addWidget(self.overlay_video_field, 1)
        self.button(video_row, 'Choose video', self.choose_overlay_videos)
        page.addLayout(video_row)
        page.addWidget(self.label('2. Choose music or a voiceover', 'fieldLabel'))
        audio_row = QHBoxLayout()
        self.overlay_file = QLineEdit()
        self.overlay_file.setReadOnly(True)
        self.overlay_file.setAccessibleName('Audio to add')
        self.overlay_file.setPlaceholderText('Choose an audio file')
        audio_row.addWidget(self.overlay_file, 1)
        self.button(audio_row, 'Choose audio', self.choose_overlay_audio)
        page.addLayout(audio_row)
        page.addWidget(self.label('3. Choose what happens to the original sound', 'fieldLabel'))
        options = QHBoxLayout()
        self.original_sound = QComboBox()
        self.original_sound.setAccessibleName('Original video sound')
        self.original_sound.addItem('Replace original sound', True)
        self.original_sound.addItem('Keep original sound and mix both', False)
        options.addWidget(self.original_sound, 1)
        self.button(options, 'Save new video', self.start_audio_overlay, True)
        page.addLayout(options)
        page.addWidget(self.label('Saves a new MP4 in the folder below. Your original files stay untouched.', 'fieldLabel', wrap=True))
        page.addStretch()

    def choose_overlay_videos(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, 'Choose video', '', 'Video (*.mp4 *.mov *.mkv *.webm *.avi *.m4v *.mpeg *.mpg);;All files (*)',
        )
        if paths:
            self.set_overlay_videos(Path(path) for path in paths)

    def set_overlay_videos(self, videos):
        self.overlay_videos = tuple(dict.fromkeys(videos))
        count = len(self.overlay_videos)
        name = self.overlay_videos[0].name if count == 1 else f'{count} videos selected' if count else ''
        self.overlay_video_field.setText(name)
        self.overlay_video_field.setToolTip('\n'.join(str(video) for video in self.overlay_videos))

    def open_audio_from_queue(self):
        if self.sources:
            self.set_overlay_videos(self.sources)
        self.open_page('Add audio to video')

    def open_audio_sample(self):
        self.open_page('Add audio to video')
        self.load_audio_sample()

    def load_audio_sample(self):
        samples = Path(__file__).with_name('assets') / 'samples'
        video = samples / 'Sample video.mp4'
        audio = samples / 'Sample music.wav'
        if not video.is_file() or not audio.is_file():
            QMessageBox.warning(self, 'Samples unavailable', 'Choose your own video and audio files to continue.')
            return
        self.set_overlay_videos([video])
        self.set_overlay_audio(audio)
        self.original_sound.setCurrentIndex(0)

    def choose_overlay_audio(self):
        path, _ = QFileDialog.getOpenFileName(
            self, 'Choose audio to add', '', 'Audio (*.wav *.mp3 *.m4a *.aac *.flac *.ogg *.opus *.wma);;All files (*)',
        )
        if path:
            self.set_overlay_audio(Path(path))

    def set_overlay_audio(self, audio):
        self.overlay_audio = audio
        self.overlay_file.setText(audio.name)
        self.overlay_file.setToolTip(str(audio))

    def start_audio_overlay(self):
        if not self.overlay_videos:
            QMessageBox.warning(self, 'Video required', 'Choose the video you want to edit.')
            return
        if not self.overlay_audio or not self.overlay_audio.is_file():
            QMessageBox.warning(self, 'Audio required', 'Choose the audio file you want to add.')
            return
        self.start(AudioOverlay(self.overlay_audio, self.original_sound.currentData()), self.overlay_videos)

    def timing_control(self, row, name):
        row.addWidget(self.label(name, 'fieldLabel'))
        control = QDoubleSpinBox()
        control.setAccessibleName(name)
        control.setRange(0, 86400)
        control.setSuffix(' s')
        row.addWidget(control, 1)
        return control

    @staticmethod
    def trimmed_tool(tool, start, duration):
        input_args = ('-ss', str(start)) if start else ()
        options = tool.options
        if duration:
            if '-t' in options:
                position = options.index('-t') + 1
                duration = min(duration, float(options[position]))
                options = (*options[:position], str(duration), *options[position + 1:])
            else:
                options = ('-t', str(duration), *options)
        return replace(tool, input_options=(*tool.input_options, *input_args), options=options)

    def choose_page(self):
        names = [self.navigation.item(index).toolTip() for index in range(self.navigation.count())]
        name, chosen = QInputDialog.getItem(self, 'Command palette', 'Open workspace', names,
                                           self.pages.currentIndex(), False)
        if chosen:
            self.navigation.setCurrentRow(names.index(name))

    def refresh_history(self):
        self.history_list.clear()
        try:
            entries = self.history.recent()
        except sqlite3.Error as error:
            self.history_list.addItem(f'History unavailable: {error}')
            return
        for time, operation, result in entries:
            self.history_list.addItem(f'{time}   |   {operation}   |   {result}')

    def save_preference(self, name, value):
        try:
            self.history.set(name, value)
        except sqlite3.Error as error:
            self.add_log(f'Could not save {name}: {error}')

    def change_theme(self, theme):
        self.apply_theme(theme)
        self.save_preference('theme', theme)

    def apply_theme(self, theme):
        stylesheet = STYLESHEET
        if theme == 'Dark':
            for light, dark in {
                '#ffffff': '#1c2027', '#20242d': '#eef0f5', '#f8f9fb': '#222731',
                '#e1e4e9': '#353b47', '#535b68': '#bbc2ce', '#e7e9ee': '#353b48',
                '#f3f4f7': '#282e38', '#e8ebf0': '#37404e', '#b5bdca': '#626d80',
                '#edf0ef': '#14181d', '#d3dbd7': '#414954', '#f0f2f6': '#303743',
                '#f8fcff': '#202a36', '#e5f4fc': '#243b4d', '#a7d7f6': '#305470',
                '#eceef2': '#303543', '#f0f1f4': '#292f38', '#e6e8ec': '#353b47',
                '#626b79': '#aab2bf',
            }.items():
                stylesheet = stylesheet.replace(light, dark)
        self.setStyleSheet(stylesheet)

    def changeEvent(self, event):
        if event.type() == event.Type.WindowStateChange and hasattr(self, 'title_bar'):
            self.title_bar.sync_maximize_button()
        super().changeEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and not self.isMaximized():
            point = event.position()
            edges = Qt.Edge(0)
            if point.x() < 8:
                edges |= Qt.Edge.LeftEdge
            elif point.x() >= self.width() - 8:
                edges |= Qt.Edge.RightEdge
            if point.y() < 8:
                edges |= Qt.Edge.TopEdge
            elif point.y() >= self.height() - 8:
                edges |= Qt.Edge.BottomEdge
            if edges and self.windowHandle().startSystemResize(edges):
                event.accept()
                return
        super().mousePressEvent(event)

    @staticmethod
    def label(text, role, wrap=False):
        label = QLabel(text)
        label.setObjectName(role)
        label.setWordWrap(wrap)
        return label

    @staticmethod
    def divider():
        line = QFrame()
        line.setObjectName('divider')
        line.setFixedHeight(1)
        return line

    def add_format(self, row, name, values):
        column = QVBoxLayout()
        column.setSpacing(4)
        column.addWidget(self.label(name, 'fieldLabel'))
        combo = QComboBox()
        combo.addItems(values)
        combo.setAccessibleName(name)
        column.addWidget(combo)
        row.addLayout(column, 1)
        return combo

    def button(self, row, label, fn, primary=False):
        button = QPushButton(label)
        button.setProperty('primary', primary)
        button.clicked.connect(fn)
        row.addWidget(button)
        self.buttons.append(button)

    def add_links(self, text):
        if self.busy:
            return
        for url in text.split():
            if url in self.link_badges:
                continue
            try:
                parsed = urlparse(url)
                video_id = parse_qs(parsed.query).get('v', [''])[0] or parsed.path.strip('/').split('/')[-1]
                short_label = f'{parsed.hostname} / {video_id}' if parsed.hostname and video_id else url
            except ValueError:
                short_label = url
            badge = QFrame()
            badge.setObjectName('linkBadge')
            badge.setFixedHeight(28)
            badge.setToolTip(url)
            layout = QHBoxLayout(badge)
            layout.setContentsMargins(10, 0, 4, 0)
            label = QLabel(short_label[:52] + ('\u2026' if len(short_label) > 52 else ''))
            label.setTextFormat(Qt.TextFormat.PlainText)
            layout.addWidget(label, 1)
            remove = QPushButton('\u00d7')
            remove.setObjectName('removeLink')
            remove.setAccessibleName(f'Remove {url}')
            remove.setToolTip('Remove link')
            remove.setFixedSize(22, 22)
            remove.clicked.connect(lambda checked=False, link=url: self.remove_link(link))
            layout.addWidget(remove)
            self.link_layout.insertWidget(self.link_layout.count() - 1, badge)
            self.link_badges[url] = badge
        self.update_link_queue()

    def remove_link(self, url):
        badge = self.link_badges.pop(url)
        self.link_layout.removeWidget(badge)
        badge.hide()
        badge.deleteLater()
        self.update_link_queue()

    def update_link_queue(self):
        count = len(self.link_badges)
        self.link_queue.setFixedHeight(32 * min(count, 3))
        self.link_queue.setVisible(bool(count))

    def choose_folder(self):
        p=QFileDialog.getExistingDirectory(self,'Output folder',self.out.text());
        if p:
            self.out.setText(p)
            self.save_preference('output', p)
    def choose_files(self):
        self.choose_media_files()

    def choose_media_files(self, file_filter=None):
        if not file_filter:
            patterns = ' '.join(f'*{extension}' for extension in MEDIA_EXTENSIONS)
            file_filter = f'Media ({patterns})'
        paths, _ = QFileDialog.getOpenFileNames(
            self, 'Select media', '', f'{file_filter};;All files (*)',
        )
        if paths:
            self.add_sources(paths)

    def choose_media_folder(self):
        folder = QFileDialog.getExistingDirectory(self, 'Add media folder')
        if folder:
            self.add_sources([folder])

    def add_sources(self, paths):
        incoming = []
        for entry in paths:
            path = Path(entry)
            if path.is_dir():
                try:
                    files = sorted(path.iterdir(), key=lambda file: file.name.casefold())
                except OSError as error:
                    QMessageBox.warning(self, 'Cannot open folder', str(error))
                    continue
                incoming.extend(file for file in files if file.is_file() and file.suffix.lower() in MEDIA_EXTENSIONS)
            elif path.is_file():
                incoming.append(path)
        if incoming:
            self.set_sources((*self.sources, *incoming))
        else:
            self.status.setText('No media added')

    def dragEnterEvent(self, event):
        if not self.busy and any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        if not self.busy:
            self.add_sources(url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile())
            event.acceptProposedAction()

    def set_sources(self, sources):
        self.sources = tuple(dict.fromkeys(sources))
        for queue in self.file_queues:
            queue.set_files(self.sources)
        self.events.sources_changed.emit(self.sources)

    def add_file_queue(self, layout):
        queue = FileQueue(self.remove_source)
        self.file_queues.append(queue)
        layout.addWidget(queue)

    def remove_source(self, path):
        if not self.busy:
            self.set_sources(source for source in self.sources if source != path)

    def open_output(self):
        try:
            p=Path(self.out.text()).expanduser(); p.mkdir(parents=True,exist_ok=True)
            if sys.platform=='win32':os.startfile(str(p))
            else:subprocess.Popen(['open' if sys.platform=='darwin' else 'xdg-open',str(p)])
        except Exception as e: QMessageBox.warning(self,'Error',str(e))
    def add_log(self,s):self.log.appendPlainText(s)
    def set_progress(self,n):
        state = 'Processing' if self.busy else 'Ready'
        if n > 0: state = f'{n}%' if self.busy else 'Completed'
        self.status.setText(state)
        if n<0:self.bar.setRange(0,0)
        else:self.bar.setRange(0,100); self.bar.setValue(n)
    def start(self, mode, sources=None):
        if self.busy:return
        self.url.commit()
        urls = tuple(self.link_badges)
        if mode in LINK_MODES and not urls:
            return QMessageBox.warning(self, 'Links required', 'Paste one or more supported video links.')
        sources = self.sources if sources is None else sources
        if mode not in LINK_MODES and not sources:return QMessageBox.warning(self,'Media required','Choose one or more media files first.')
        self.busy=True
        self.events.busy_changed.emit(True)
        self.cancel_requested.clear()
        self.cancel_button.setEnabled(mode not in LINK_MODES)
        self.cancel_button.setVisible(mode not in LINK_MODES)
        self.url.setEnabled(False)
        self.link_queue.setEnabled(False)
        for queue in self.file_queues:
            queue.setEnabled(False)
        for b in self.buttons:b.setEnabled(False)
        if isinstance(mode, (Tool, AudioOverlay, OfflineJob)):
            self.current_operation = mode.label
        elif mode in ('transcript', 'transcript_download'):
            self.current_operation = 'MP3 + transcript'
        else:
            self.current_operation = mode.replace('_', ' ').title()
        self.set_progress(-1)
        self.add_log(f'Starting {self.current_operation}')
        args = (mode, urls, Path(self.out.text()).expanduser().resolve(), self.quality.currentText(),
                self.audio.currentText().lower(), sources, MODES[self.performance.currentText()],
                self.keep_subtitles.isChecked())
        threading.Thread(target=self.work,args=args,daemon=True).start()
    def finished(self, error, downloaded):
        self.busy=False
        self.events.busy_changed.emit(False)
        cancelled = self.cancel_requested.is_set() and error == 'Cancelled.'
        self.cancel_button.hide()
        self.url.setEnabled(True)
        self.link_queue.setEnabled(True)
        for queue in self.file_queues:
            queue.setEnabled(True)
        for b in self.buttons:b.setEnabled(True)
        self.set_progress(0 if error else 100)
        try:
            result = 'Cancelled' if cancelled else 'Needs attention' if error else 'Completed'
            self.history.record(self.current_operation, result)
            self.refresh_history()
        except sqlite3.Error as storage_error:
            self.add_log(f'Could not save history: {storage_error}')
        if downloaded:
            self.add_sources(downloaded)
        if cancelled:
            self.status.setText('Cancelled')
            self.add_log('Cancelled. Any completed files are still available.')
        elif error:
            self.status.setText('Check activity')
            self.activity.setChecked(True)
            self.add_log(error)
            QMessageBox.warning(self, 'Processing error', error)
        else:
            self.add_log('Completed. Files saved in output folder.')
    def unique(self,p):
        n=1; q=p
        while q.exists():q=p.with_name(f'{p.stem}_{n}{p.suffix}'); n+=1
        return q
    def ffmpeg(self):
        bundled = bundled_engine('ffmpeg')
        if bundled:
            return bundled
        for p in [Path(sys.executable).parent/'ffmpeg.exe',Path(getattr(sys,'_MEIPASS',Path(__file__).parent))/'ffmpeg.exe']:
            if p.exists():return str(p)
        p=shutil.which('ffmpeg')
        if not p:raise RuntimeError('Install FFmpeg using setup.bat, then reopen the application.')
        return p

    def ffprobe(self):
        path = bundled_engine('ffprobe') or shutil.which('ffprobe')
        if not path:
            executable = Path(self.ffmpeg()).with_name('ffprobe.exe')
            if executable.is_file():
                return str(executable)
            raise RuntimeError('FFprobe is required for offline video analysis.')
        return path

    def cancel_job(self):
        self.cancel_requested.set()
        self.cancel_button.setEnabled(False)
        self.status.setText('Cancelling')

    def check_cancel(self):
        if self.cancel_requested.is_set():
            raise Cancelled('Cancelled.')

    def capture(self, args, cwd=None, diagnostic=False):
        self.check_cancel()
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              stdin=subprocess.DEVNULL, cwd=cwd, creationflags=flags) as process:
            try:
                while True:
                    try:
                        stdout, stderr = process.communicate(timeout=.2)
                        break
                    except subprocess.TimeoutExpired:
                        self.check_cancel()
            finally:
                if process.poll() is None:
                    process.kill()
                    process.communicate()
        self.check_cancel()
        if process.returncode:
            raise RuntimeError((stderr[-2500:] or stdout[-2500:]).decode(errors='replace'))
        return stderr if diagnostic else stdout

    def command(self, args, cwd=None):
        self.capture(args, cwd)

    def report_output(self, path):
        self.events.log.emit(str(path))
        self.events.output.emit(path)

    def work(self, mode, urls, out, quality, audio, sources, performance=None, keep_subtitles=False):
        downloaded = []
        try:
            out.mkdir(parents=True, exist_ok=True)
            if shutil.disk_usage(out).free < 64 * 1024 * 1024:
                raise RuntimeError('Free at least 64 MB on the output drive before processing.')
            ffmpeg = self.ffmpeg()
            is_download = mode in LINK_MODES
            items = urls if is_download else sources
            failures = 0
            for index, item in enumerate(items):
                try:
                    self.check_cancel()
                    if is_download:
                        def progress(fraction):
                            self.events.progress.emit(int((index + fraction) * 100 / len(items)))

                        media = self.download_link(ffmpeg, mode, item, out, quality, audio, progress, keep_subtitles)
                        self.report_output(media)
                        if mode == 'transcript_download':
                            self.transcribe(ffmpeg, media)
                        elif mode == 'download':
                            downloaded.append(media)
                            if keep_subtitles:
                                for subtitle in sorted(media.parent.glob('*.vtt')):
                                    self.report_output(subtitle)
                    elif isinstance(mode, OfflineJob):
                        run_job(self, ffmpeg, item, out, mode, performance or MODES['Lite'])
                    elif isinstance(mode, Tool):
                        output = export_tool(ffmpeg, mode, item, out, self.command, self.unique)
                        self.report_output(output)
                    elif isinstance(mode, AudioOverlay):
                        output = overlay_audio(ffmpeg, mode, item, out, self.command, self.unique)
                        self.report_output(output)
                    else:
                        self.export_file(ffmpeg, mode, out, audio, item)
                except Cancelled:
                    raise
                except Exception as error:
                    failures += 1
                    name = item if is_download else item.name if item else 'Captions'
                    self.events.log.emit(f'{name}: {error}')
                self.events.progress.emit((index + 1) * 100 // len(items))
            summary = ''
            if failures:
                kind = ('MP3 and transcript exports completed' if mode in ('transcript', 'transcript_download')
                        else 'links downloaded' if is_download else 'files fully exported')
                summary = f'{len(items) - failures} of {len(items)} {kind}. See Activity for details.'
            self.events.done.emit(summary, downloaded)
        except Exception as error:
            self.events.done.emit(str(error), downloaded)

    def download_link(self, ffmpeg, mode, url, out, quality, audio, progress, keep_subtitles=False):
        from uuid import uuid4
        from yt_dlp import YoutubeDL

        parsed = urlparse(url)
        domains = ('youtube.com', 'youtu.be', 'instagram.com', 'facebook.com', 'fb.watch',
                   'vimeo.com', 'x.com', 'twitter.com', 'dailymotion.com', 'dai.ly')
        host = parsed.hostname or ''
        supported = any(host == domain or host.endswith('.' + domain) for domain in domains)
        if parsed.scheme not in ('https', 'http') or not supported or parsed.username or parsed.password:
            raise ValueError('Enter a valid URL for a supported media platform.')

        def hook(info):
            if info['status'] == 'downloading':
                total = info.get('total_bytes') or info.get('total_bytes_estimate')
                if total:
                    progress(min(0.99, info.get('downloaded_bytes', 0) / total))

        target = out / f'download_{uuid4().hex[:8]}'
        target.mkdir()
        options = {
            'outtmpl': str(target / '%(title).120s [%(id)s].%(ext)s'),
            'noplaylist': True,
            'ffmpeg_location': ffmpeg,
            'progress_hooks': [hook],
            'windowsfilenames': True,
            'merge_output_format': 'mp4',
        }
        deno = bundled_engine('deno')
        if deno:
            options['js_runtimes'] = {'deno': {'path': deno}}
        if mode == 'download' and keep_subtitles:
            options.update(writesubtitles=True, subtitleslangs=['all', '-live_chat'], subtitlesformat='vtt')
        if mode in ('audio_download', 'transcript_download'):
            codec = 'mp3' if mode == 'transcript_download' else audio
            options['format'] = 'bestaudio/best'
            options['postprocessors'] = [{
                'key': 'FFmpegExtractAudio',
                'preferredcodec': codec,
                'preferredquality': '320' if codec == 'mp3' else '0',
            }]
        else:
            cap = '' if quality == 'Best available' else f'[height<={quality}]'
            options['format'] = f'bestvideo{cap}[ext=mp4]+bestaudio[ext=m4a]/best{cap}[ext=mp4]/best{cap}'
        with YoutubeDL(options) as downloader:
            downloader.extract_info(url, download=True)

        files = [file for file in target.iterdir()
                 if file.is_file() and file.suffix.lower() in MEDIA_EXTENSIONS]
        if mode == 'transcript_download':
            files = [file for file in files if file.suffix.lower() == '.mp3']
        if not files:
            raise RuntimeError('No completed media file found.')
        return max(files, key=lambda file: file.stat().st_size)

    def transcribe(self, ffmpeg, audio):
        python = sys.executable
        if getattr(sys, 'frozen', False):
            python = shutil.which('python') or shutil.which('py')
        if not python:
            raise RuntimeError('Install Python and faster-whisper to generate transcripts. The MP3 was saved.')
        self.events.progress.emit(-1)
        self.events.log.emit(f'Generating transcript for {audio.name}. The first run may download the speech model.')
        with TemporaryDirectory(dir=audio.parent) as staging:
            pcm = Path(staging) / 'speech.wav'
            transcript = Path(staging) / f'{audio.stem}.txt'
            self.command([ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin',
                          '-i', str(audio), '-vn', '-ac', '1', '-ar', '16000',
                          '-c:a', 'pcm_s16le', str(pcm)])
            self.command([python, '-c', TRANSCRIBE_SCRIPT, str(pcm), str(transcript)])
            destination = self.unique(audio.with_suffix('.txt'))
            transcript.rename(destination)
        self.report_output(destination)

    def export_file(self, ffmpeg, mode, out, audio, source):
        if mode == 'vocals':
            python = sys.executable
            if getattr(sys, 'frozen', False):
                python = shutil.which('python') or shutil.which('py')
            if not python:
                raise RuntimeError('Install Python and Demucs for AI vocal separation.')
            stem_dir = out / 'AI stems'
            stem_dir.mkdir(exist_ok=True)
            target = self.unique(stem_dir / source.stem)
            self.command([python, '-m', 'demucs', '--two-stems', 'vocals', '-o', str(target), str(source)])
            for output in sorted(target.rglob('*.wav')):
                self.report_output(output)
            return

        base = [ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-n', '-i', str(source)]
        with TemporaryDirectory(dir=out) as staging:
            staging = Path(staging)
            outputs = []
            if mode == 'video':
                output = staging / f'{source.stem}_video.mp4'
                self.command([*base, '-map', '0:v:0', '-map', '0:a:0?', '-c:v', 'libx264',
                              '-preset', 'fast', '-crf', '18', '-pix_fmt', 'yuv420p',
                              '-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2', '-c:a', 'aac',
                              '-b:a', '192k', '-movflags', '+faststart', str(output)])
                outputs.append(output)
            if mode in ('audio', 'both', 'transcript'):
                if mode == 'transcript':
                    audio = 'mp3'
                codecs = {
                    'wav': ['-c:a', 'pcm_s24le', '-ar', '48000', '-ac', '2'],
                    'mp3': ['-c:a', 'libmp3lame', '-b:a', '320k'],
                    'flac': ['-c:a', 'flac'],
                    'aac': ['-c:a', 'aac', '-b:a', '256k'],
                }
                output = staging / f'{source.stem}_audio.{audio}'
                self.command([*base, '-map', '0:a:0', '-vn', *codecs[audio], str(output)])
                outputs.append(output)
            if mode in ('silent', 'both'):
                output = staging / f'{source.stem}_silent.mp4'
                video = [*base, '-map', '0:v:0', '-an']
                try:
                    self.command([*video, '-c:v', 'copy', str(output)])
                except RuntimeError:
                    output.unlink(missing_ok=True)
                    self.command([*video, '-c:v', 'libx264', '-preset', 'fast', '-crf', '18', '-pix_fmt', 'yuv420p', str(output)])
                outputs.append(output)
            for output in outputs:
                destination = self.unique(out / output.name)
                output.rename(destination)
                self.report_output(destination)
                if mode == 'transcript':
                    self.transcribe(ffmpeg, destination)
    def closeEvent(self,event):
        if self.busy:event.ignore(); QMessageBox.information(self,'Processing','Please finish the current operation before closing.')
        else:
            self.offline.grade_preview.shutdown()
            event.accept()

def verify_standalone_bundle():
    ffmpeg = bundled_engine('ffmpeg')
    ffprobe = bundled_engine('ffprobe')
    deno = bundled_engine('deno')
    if not all((ffmpeg, ffprobe, deno)):
        return 1
    samples = Path(__file__).with_name('assets') / 'samples'
    creation_flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)

    def check(args):
        subprocess.run(args, check=True, timeout=45, capture_output=True, creationflags=creation_flags)

    def capture(args):
        return subprocess.run(args, check=True, timeout=45, capture_output=True,
                              creationflags=creation_flags).stdout

    try:
        check([deno, '--version'])
        with TemporaryDirectory() as directory:
            out = Path(directory)
            video = samples / 'Sample video.mp4'
            task = AudioOverlay(samples / 'Sample music.wav', True)
            result = overlay_audio(ffmpeg, task, video, out, check, lambda path: path)
            analysis = analyze(ffmpeg, ffprobe, result, MODES['Lite'], .24, capture, lambda: None, lambda _: None)
            return 0 if analysis['sampled_frames'] and analysis['audio_analysis'] and has_audio(ffmpeg, result) else 1
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        return 1


if __name__=='__main__':
    if sys.argv[1:] == ['--verify-bundle']:
        sys.exit(verify_standalone_bundle())
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName('Catpops')
    window = Studio()
    window.show()
    sys.exit(app.exec())
