import sys, os, shutil, sqlite3, subprocess, threading
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlparse
from PySide6.QtCore import QObject, Signal, Qt, QStandardPaths
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QComboBox, QFileDialog, QProgressBar, QPlainTextEdit, QMessageBox, QFrame, QScrollArea, QListWidget, QStackedWidget, QInputDialog, QDoubleSpinBox)

from studio_history import StudioHistory
from studio_tools import AUDIO, VIDEO, IMAGE, AudioOverlay, Tool, export_tool, has_audio, overlay_audio

APP_NAME = 'Catpops Media Studio Pro'


def bundled_engine(name):
    if not getattr(sys, 'frozen', False):
        return None
    executable = Path(sys.executable).parent / 'engines' / f'{name}.exe'
    return str(executable) if executable.is_file() else None

MEDIA_EXTENSIONS = ('.mp4', '.mkv', '.mov', '.webm', '.avi', '.m4v',
                    '.wav', '.mp3', '.m4a', '.aac', '.flac', '.ogg', '.opus', '.png', '.jpg', '.jpeg', '.webp', '.tiff', '.bmp', '.gif')


STYLESHEET = """
QWidget { color: #20242d; font-family: Inter, "Segoe UI"; font-size: 13px; }
QWidget#window { background: transparent; }
QFrame#shell { background: #ffffff; border: 1px solid #e1e4e9; border-radius: 5px; }
QLabel#brand { font-size: 17px; font-weight: 500; }
QListWidget#navigation { background: #f8f9fb; border: 1px solid #e1e4e9; border-radius: 5px; outline: 0; padding: 6px; }
QListWidget#navigation::item { padding: 8px; }
QListWidget#navigation::item:selected { background: #ffe5eb; color: #9c0021; border-radius: 4px; }
QLabel#section { font-size: 18px; font-weight: 500; }
QLabel#fieldLabel, QLabel#source { color: #535b68; }
QFrame#divider { background: #e7e9ee; }
QScrollArea#linkQueue { border: 0; background: transparent; }
QWidget#linkList { background: #ffffff; }
QFrame#linkBadge { background: #f3f4f7; border: 1px solid #e1e4e9; border-radius: 5px; }
QPushButton#removeLink { background: transparent; border-color: transparent; padding: 0; }
QPushButton#removeLink:hover, QPushButton#removeLink:focus { background: #e8ebf0; border-color: #b5bdca; }
QLineEdit, QComboBox, QPlainTextEdit {
    background: #f8f9fb; border: 1px solid #e1e4e9; border-radius: 5px; padding: 8px 10px;
    selection-background-color: #be0028; selection-color: white;
}
QComboBox QAbstractItemView { background: #ffffff; selection-background-color: #dcece3; selection-color: #20242d; }
QPushButton {
    background: #f8f9fb; border: 1px solid #e1e4e9; border-radius: 5px;
    padding: 8px 13px; font-weight: 500;
}
QPushButton:hover, QPushButton:checked { background: #f0f2f6; border-color: #b5bdca; }
QPushButton[primary="true"] { background: #d5002b; border-color: #d5002b; color: white; }
QPushButton[primary="true"]:hover { background: #b10024; }
QPushButton:disabled { background: #f0f1f4; border-color: #e6e8ec; color: #626b79; }
QPushButton:focus, QLineEdit:focus, QComboBox:focus { border: 1px solid #727d91; }
QPushButton[primary="true"]:focus { border-color: #ff91a7; }
QPushButton[windowControl="true"] { background: transparent; border-color: transparent; padding: 0; font-family: "Segoe UI Symbol"; font-size: 15px; font-weight: 400; }
QPushButton[windowControl="true"]:hover { background: #f0f2f6; }
QPushButton[windowControl="true"]:focus { border-color: #727d91; }
QPushButton#closeWindow:hover { background: #f9e4e4; color: #9d2e36; }
QProgressBar { border: 0; background: #eceef2; border-radius: 3px; }
QProgressBar::chunk { background: #ff0033; border-radius: 3px; }
"""


class Events(QObject):
    log = Signal(str)
    progress = Signal(int)
    done = Signal(str, object)

class TitleBar(QWidget):
    def __init__(self, window, icon):
        super().__init__(window)
        self.studio = window
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 0, 2, 0)
        mark = QLabel()
        mark.setPixmap(icon.pixmap(34, 34))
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
        self.resize(1050, 650)
        self.events = Events()
        self.events.log.connect(self.add_log)
        self.events.progress.connect(self.set_progress)
        self.events.done.connect(self.finished)
        self.busy = False
        self.sources = ()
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
        content.setContentsMargins(14, 12, 14, 14)
        content.setSpacing(14)

        self.title_bar = TitleBar(self, icon)
        content.addWidget(self.title_bar)

        main = QHBoxLayout()
        main.setSpacing(18)
        content.addLayout(main, 1)

        self.navigation = QListWidget()
        self.navigation.setObjectName('navigation')
        self.navigation.setFixedWidth(172)
        main.addWidget(self.navigation)
        self.pages = QStackedWidget()
        main.addWidget(self.pages, 1)
        self.navigation.currentRowChanged.connect(self.pages.setCurrentIndex)
        self.home_page()
        self.add_audio_page()
        tools = self.new_page('Downloads & batch')
        tools.setContentsMargins(3, 8, 5, 4)
        tools.setSpacing(9)
        tools.addStretch()
        tools.addWidget(self.label('Smart Downloader', 'section'))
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
        self.button(actions, 'Download video', lambda: self.start('download'), True)
        self.button(actions, 'Download audio', lambda: self.start('audio_download'))
        tools.addLayout(actions)
        tools.addSpacing(5)
        tools.addWidget(self.divider())
        tools.addSpacing(5)
        tools.addWidget(self.label('Local media', 'section'))
        imported = QHBoxLayout()
        self.selected = self.label('Drop media here', 'source')
        self.selected.setMinimumWidth(0)
        self.selected.setWordWrap(True)
        imported.addWidget(self.selected, 1)
        self.button(imported, 'Add files', self.choose_files)
        self.button(imported, 'Add folder', self.choose_media_folder)
        self.button(imported, 'Clear', lambda: self.set_sources(()))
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
        tools.addStretch()

        self.editor_page('Video Studio', VIDEO)
        self.editor_page('Audio Studio', AUDIO)
        self.editor_page('Image Studio', IMAGE)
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
        toggle_navigation = QPushButton('Toggle sidebar')
        toggle_navigation.clicked.connect(lambda: self.navigation.setVisible(not self.navigation.isVisible()))
        settings.addWidget(toggle_navigation)
        settings.addStretch()
        self.navigation.setCurrentRow(0)
        command_palette = QShortcut(QKeySequence('Ctrl+K'), self)
        command_palette.activated.connect(self.choose_page)

        content.addWidget(self.divider())
        output = QHBoxLayout()
        output.addWidget(self.label('Save to', 'fieldLabel'))
        self.out = QLineEdit(self.history.get('output', str(Path.home() / 'Downloads' / APP_NAME)))
        self.out.editingFinished.connect(lambda: self.save_preference('output', self.out.text()))
        self.out.setAccessibleName('Output folder')
        output.addWidget(self.out, 1)
        self.button(output, 'Browse', self.choose_folder)
        self.button(output, 'Open folder', self.open_output)
        self.activity = QPushButton('Activity')
        self.activity.setCheckable(True)
        output.addWidget(self.activity)
        content.addLayout(output)

        status = QHBoxLayout()
        self.status = self.label('Ready', 'fieldLabel')
        self.status.setMinimumWidth(84)
        status.addWidget(self.status)
        self.bar = QProgressBar()
        self.bar.setFixedHeight(6)
        self.bar.setTextVisible(False)
        status.addWidget(self.bar, 1)
        content.addLayout(status)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setPlaceholderText('Processing details appear here.')
        self.log.setFixedHeight(84)
        self.log.hide()
        self.activity.toggled.connect(self.log.setVisible)
        content.addWidget(self.log)
        self.set_progress(0)
        self.apply_theme(self.theme.currentText())

    def new_page(self, title):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(12)
        self.pages.addWidget(page)
        self.navigation.addItem(title)
        return layout

    def open_page(self, title):
        match = self.navigation.findItems(title, Qt.MatchFlag.MatchExactly)
        if match:
            self.navigation.setCurrentItem(match[0])

    def home_page(self):
        page = self.new_page('Dashboard')
        page.addWidget(self.label('What would you like to do?', 'section'))
        page.addWidget(self.label('Add music or a voiceover to a video', 'fieldLabel'))
        audio_actions = QHBoxLayout()
        self.button(audio_actions, 'Add audio to a video', lambda: self.open_page('Add audio to video'), True)
        self.button(audio_actions, 'Try with sample files', self.open_audio_sample)
        audio_actions.addStretch()
        page.addLayout(audio_actions)
        page.addWidget(self.divider())
        page.addWidget(self.label('Save an online video or extract audio from local files', 'fieldLabel'))
        download_actions = QHBoxLayout()
        self.button(download_actions, 'Downloads & batch', lambda: self.open_page('Downloads & batch'))
        download_actions.addStretch()
        page.addLayout(download_actions)
        page.addStretch()

    def editor_page(self, title, tools):
        page = self.new_page(title)
        page.addWidget(self.label(title, 'section'))
        source = self.label('Drop media here', 'source', wrap=True)
        self.editor_selections = getattr(self, 'editor_selections', [])
        self.editor_selections.append(source)
        page.addWidget(source)
        import_row = QHBoxLayout()
        self.button(import_row, 'Add files', self.choose_files)
        self.button(import_row, 'Add folder', self.choose_media_folder)
        self.button(import_row, 'Clear queue', lambda: self.set_sources(()))
        page.addLayout(import_row)
        actions = QHBoxLayout()
        picker = QComboBox()
        picker.setAccessibleName(f'{title} export preset')
        for tool in tools:
            picker.addItem(tool.label, tool)
        actions.addWidget(picker, 1)
        if tools is not IMAGE:
            timing = QHBoxLayout()
            start = self.timing_control(timing, 'Start')
            duration = self.timing_control(timing, 'Duration')
            duration.setSpecialValueText('Full length')
            page.addLayout(timing)
            self.button(actions, 'Run preset', lambda: self.start(self.trimmed_tool(picker.currentData(), start.value(), duration.value())), True)
        else:
            self.button(actions, 'Run preset', lambda: self.start(picker.currentData()), True)
        page.addLayout(actions)
        if tools is VIDEO:
            audio_actions = QHBoxLayout()
            self.button(audio_actions, 'Add or replace audio', self.open_audio_from_queue)
            audio_actions.addStretch()
            page.addLayout(audio_actions)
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
        names = [self.navigation.item(index).text() for index in range(self.navigation.count())]
        name, chosen = QInputDialog.getItem(self, 'Command palette', 'Open workspace', names,
                                           self.pages.currentIndex(), False)
        if chosen:
            self.navigation.setCurrentRow(names.index(name))

    def refresh_history(self):
        self.history_list.clear()
        try:
            for time, operation, result in self.history.recent():
                self.history_list.addItem(f'{time}   |   {operation}   |   {result}')
        except sqlite3.Error as error:
            self.history_list.addItem(f'History unavailable: {error}')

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
                '#ffe5eb': '#532335', '#9c0021': '#ffb4c3', '#f0f2f6': '#303743',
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
        patterns = ' '.join(f'*{extension}' for extension in MEDIA_EXTENSIONS)
        paths, _ = QFileDialog.getOpenFileNames(
            self, 'Select media', '', f'Media ({patterns});;All files (*)',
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
        count = len(self.sources)
        if count == 0:
            text = 'Drop media here'
        elif count == 1:
            text = self.sources[0].name
        else:
            text = f'{count} files queued'
        for label in [self.selected, *self.editor_selections]:
            label.setText(text)
            label.setToolTip('\n'.join(str(source) for source in self.sources))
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
        if mode in ('download', 'audio_download') and not urls:
            return QMessageBox.warning(self, 'Links required', 'Paste one or more YouTube links.')
        sources = self.sources if sources is None else sources
        if mode not in ('download','audio_download') and not sources:return QMessageBox.warning(self,'Media required','Choose one or more media files first.')
        self.busy=True
        self.url.setEnabled(False)
        self.link_queue.setEnabled(False)
        for b in self.buttons:b.setEnabled(False)
        self.current_operation = mode.label if isinstance(mode, (Tool, AudioOverlay)) else mode.replace('_', ' ').title()
        self.set_progress(-1)
        self.add_log(f'Starting {self.current_operation}')
        args=(mode,urls,Path(self.out.text()).expanduser(),self.quality.currentText(),self.audio.currentText().lower(),sources)
        threading.Thread(target=self.work,args=args,daemon=True).start()
    def finished(self, error, downloaded):
        self.busy=False
        self.url.setEnabled(True)
        self.link_queue.setEnabled(True)
        for b in self.buttons:b.setEnabled(True)
        self.set_progress(0 if error else 100)
        try:
            result = 'Needs attention' if error else 'Completed'
            self.history.record(self.current_operation, result)
            self.refresh_history()
        except sqlite3.Error as storage_error:
            self.add_log(f'Could not save history: {storage_error}')
        if downloaded:
            self.add_sources(downloaded)
        if error:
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
    def command(self,args):
        proc=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,errors='replace',creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if proc.returncode:raise RuntimeError(proc.stderr[-2500:] or proc.stdout[-2500:])
    def work(self, mode, urls, out, quality, audio, sources):
        downloaded = []
        try:
            out.mkdir(parents=True, exist_ok=True)
            ffmpeg = self.ffmpeg()
            is_download = mode in ('download', 'audio_download')
            items = urls if is_download else sources
            failures = 0
            for index, item in enumerate(items):
                try:
                    if is_download:
                        def progress(fraction):
                            self.events.progress.emit(int((index + fraction) * 100 / len(items)))

                        video = self.download_link(ffmpeg, mode, item, out, quality, audio, progress)
                        if video:
                            downloaded.append(video)
                    elif isinstance(mode, Tool):
                        output = export_tool(ffmpeg, mode, item, out, self.command, self.unique)
                        self.events.log.emit(str(output))
                    elif isinstance(mode, AudioOverlay):
                        output = overlay_audio(ffmpeg, mode, item, out, self.command, self.unique)
                        self.events.log.emit(str(output))
                    else:
                        self.export_file(ffmpeg, mode, out, audio, item)
                except Exception as error:
                    failures += 1
                    name = item if is_download else item.name
                    self.events.log.emit(f'{name}: {error}')
                self.events.progress.emit((index + 1) * 100 // len(items))
            summary = ''
            if failures:
                kind = 'links downloaded' if is_download else 'files fully exported'
                summary = f'{len(items) - failures} of {len(items)} {kind}. See Activity for details.'
            self.events.done.emit(summary, downloaded)
        except Exception as error:
            self.events.done.emit(str(error), downloaded)

    def download_link(self, ffmpeg, mode, url, out, quality, audio, progress):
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
        if mode == 'audio_download':
            options['format'] = 'bestaudio/best'
            options['postprocessors'] = [{
                'key': 'FFmpegExtractAudio',
                'preferredcodec': audio,
                'preferredquality': '320' if audio == 'mp3' else '0',
            }]
        else:
            cap = '' if quality == 'Best available' else f'[height<={quality}]'
            options['format'] = f'bestvideo{cap}[ext=mp4]+bestaudio[ext=m4a]/best{cap}[ext=mp4]/best{cap}'
        with YoutubeDL(options) as downloader:
            downloader.extract_info(url, download=True)

        files = [file for file in target.iterdir()
                 if file.is_file() and file.suffix.lower() in MEDIA_EXTENSIONS]
        if not files:
            raise RuntimeError('No completed media file found.')
        self.events.log.emit(str(target))
        if mode == 'download':
            return max(files, key=lambda file: file.stat().st_size)
        return None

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
            self.events.log.emit(str(target))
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
            if mode in ('audio', 'both'):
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
                self.events.log.emit(str(destination))
    def closeEvent(self,event):
        if self.busy:event.ignore(); QMessageBox.information(self,'Processing','Please finish the current operation before closing.')
        else:event.accept()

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

    try:
        check([deno, '--version'])
        with TemporaryDirectory() as directory:
            out = Path(directory)
            video = samples / 'Sample video.mp4'
            task = AudioOverlay(samples / 'Sample music.wav', True)
            result = overlay_audio(ffmpeg, task, video, out, check, lambda path: path)
            return 0 if has_audio(ffmpeg, result) else 1
    except (OSError, RuntimeError, subprocess.SubprocessError):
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
