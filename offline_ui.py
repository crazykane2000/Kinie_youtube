# SPDX-License-Identifier: GPL-3.0-or-later

"""Compact Qt controls for the offline processing workspaces."""
from dataclasses import replace
import json
from pathlib import Path

from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtGui import QFontDatabase, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QGridLayout, QHBoxLayout,
    QInputDialog, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QRubberBand, QSpinBox,
    QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from offline_captions import Caption, PRESETS, parse_captions, subtitle_text
from grade_preview import GradePreview
from offline_jobs import OfflineJob
from offline_toolbox import GROUP_TOOLS
from offline_tools import GRADES, PROMPT_FORMATS


class RegionLabel(QLabel):
    def __init__(self, image):
        super().__init__()
        self.setPixmap(image)
        self.setFixedSize(image.size())
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setAccessibleName('Reference frame for selecting a tracking region')
        self.selection = QRubberBand(QRubberBand.Shape.Rectangle, self)
        self.origin = None

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.origin = event.position().toPoint()
            self.selection.setGeometry(QRect(self.origin, self.origin))
            self.selection.show()

    def mouseMoveEvent(self, event):
        if self.origin is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.selection.setGeometry(QRect(self.origin, event.position().toPoint()).normalized().intersected(self.rect()))

    def selected_box(self):
        box = self.selection.geometry()
        if not self.selection.isVisible() or min(box.width(), box.height()) < 20:
            return None
        return (box.x()/self.width(), box.y()/self.height(), box.width()/self.width(), box.height()/self.height())


class OfflineWorkspaces:
    def __init__(self, studio):
        self.studio = studio
        self.analysis = {}
        self.latest_source = None
        studio.events.region.connect(self.select_region)
        self.analyzer()
        self.color()
        self.storyboards()
        self.captions()
        self.prompt_builder()
        self.toolbox()

    def page(self, name):
        studio = self.studio
        page = studio.new_page(name, scrollable=True)
        page.addWidget(studio.label(name, 'pageTitle'))
        inputs = studio.card(page)
        studio.add_file_queue(inputs)
        row = QHBoxLayout()
        studio.button(row, 'Choose files', studio.choose_files)
        studio.button(row, 'Clear queue', lambda: studio.set_sources(()))
        row.addStretch()
        inputs.addLayout(row)
        return page

    @staticmethod
    def combo(values):
        box = QComboBox()
        box.addItems(values)
        return box

    @staticmethod
    def number(name, low, high, initial, step=.1):
        spin = QDoubleSpinBox()
        spin.setAccessibleName(name)
        spin.setRange(low, high)
        spin.setSingleStep(step)
        spin.setValue(initial)
        return spin

    def field(self, grid, index, name, widget, columns=2):
        row, column = divmod(index, columns)
        grid.addWidget(self.studio.label(name, 'fieldLabel'), row * 2, column)
        grid.addWidget(widget, row * 2 + 1, column)

    def start(self, label, action, options, sources=None):
        self.studio.start(OfflineJob(label, action, options), sources)

    def file_path(self, caption, filters):
        path, _ = QFileDialog.getOpenFileName(self.studio, caption, '', filters)
        return path

    def analyzer(self):
        studio = self.studio
        page = self.page('Video Analyzer')
        controls = studio.card(page)
        row = QHBoxLayout()
        sensitivity = self.number('Cut threshold', .05, .95, .24, .02)
        sensitivity.setToolTip('Lower threshold detects more possible scene changes.')
        row.addWidget(studio.label('Cut threshold', 'fieldLabel'))
        row.addWidget(sensitivity)
        sampling = QSpinBox()
        sampling.setRange(0, 24)
        sampling.setSpecialValueText('Mode default')
        sampling.setAccessibleName('Analysis sampling FPS')
        row.addWidget(studio.label('Sampling FPS', 'fieldLabel'))
        row.addWidget(sampling)
        row.addStretch()
        choices = QGridLayout()
        exports = {key: QCheckBox(label) for key, label in (
            ('json', 'Analysis JSON'), ('tables', 'CSV and JSON tables'), ('html', 'HTML report'),
            ('story', 'Storyboard PDF'), ('prompts', 'Prompt templates'),
            ('frames', 'First and last frames'), ('clips', 'Scene clips'), ('large', 'Copy original video'),
        )}
        for index, (key, widget) in enumerate(exports.items()):
            choices.addWidget(widget, index // 4, index % 4)
            widget.setChecked(key == 'json')
        studio.button(row, 'Analyze', lambda: self.start('Analyze video', 'analyze', {
            'sensitivity': sensitivity.value(),
            'sampling': sampling.value(),
            'write': [key for key, widget in exports.items() if widget.isChecked()],
        }), True)
        controls.addLayout(row)
        controls.addLayout(choices)

        results = studio.card(page)
        self.analysis_summary = studio.label('Analyze a reference video to see scenes and measured properties.', 'fieldLabel', wrap=True)
        self.analysis_summary.setTextFormat(Qt.TextFormat.PlainText)
        results.addWidget(self.analysis_summary)
        self.scenes = QTableWidget(0, 7)
        self.scenes.setHorizontalHeaderLabels(('Scene', 'Start (s)', 'End (s)', 'Camera estimate', 'Confidence', 'Entry transition', 'Colors'))
        self.scenes.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.scenes.setFixedHeight(172)
        self.scenes.horizontalHeader().setStretchLastSection(True)
        results.addWidget(self.scenes)
        self.waveform = studio.label('', 'fieldLabel')
        self.waveform.setAccessibleName('Coarse audio waveform')
        results.addWidget(self.waveform)
        self.waveform.hide()
        actions = QHBoxLayout()
        self.frame_position = self.combo(('First', 'Middle', 'Last'))
        actions.addWidget(self.frame_position)
        studio.button(actions, 'Export selected frame', lambda: self.scene_action('scene_frame'))
        studio.button(actions, 'Export selected scene', lambda: self.scene_action('scene_clip'))
        studio.button(actions, 'Copy selected palette', self.copy_palette)
        studio.button(actions, 'Track a region', self.preview_region)
        actions.addStretch()
        results.addLayout(actions)
        page.addStretch()

    def display_analysis(self, source, report):
        self.analysis[source] = report
        self.latest_source = source
        meta = report['metadata']
        audio = report['audio_analysis']
        bpm = audio['bpm_estimate'] if audio else None
        color_stats = report['image_statistics']
        text = (f"{source.name}\n{meta['width']} × {meta['height']}   |   {meta['fps']:.2f} FPS   |   "
                f"{meta['duration']:.2f} s   |   {meta['codec']}   |   {len(report['scenes'])} scenes\n"
                f"Sampled at {report['sampling_fps']} FPS. Motion and transitions are estimates. "
                f"Brightness {color_stats['brightness']:.1f}, contrast {color_stats['contrast']:.1f}.")
        if bpm:
            text += f' Estimated tempo {bpm:g} BPM.'
        self.analysis_summary.setText(text)
        self.waveform.setVisible(bool(audio))
        if audio:
            values = audio['waveform']
            stride = max(1, (len(values) + 63) // 64)
            blocks = '▁▂▃▄▅▆▇█'
            self.waveform.setText('Audio   ' + ''.join(blocks[min(7, round(max(values[i:i+stride])*7))]
                                                       for i in range(0, len(values), stride)))
        entries = {t['time']: t['type'] for t in report['transitions']}
        self.scenes.setRowCount(len(report['scenes']))
        for row, scene in enumerate(report['scenes']):
            values = (scene['scene'], scene['start'], scene['end'], scene['camera_estimate'],
                      scene['motion_confidence'], entries.get(scene['start'], '—'),
                      ' '.join(c['hex'] for c in scene['colors']))
            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if column not in (1, 2):
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.scenes.setItem(row, column, item)
        if self.scenes.rowCount():
            self.scenes.selectRow(0)
        self.scenes.resizeColumnsToContents()

    def scene_action(self, action):
        row = self.scenes.currentRow()
        if row < 0 or self.latest_source is None:
            QMessageBox.information(self.studio, 'Select a scene', 'Analyze a video and select a scene first.')
            return
        report = self.analysis[self.latest_source]
        scene = dict(report['scenes'][row])
        try:
            start = float(self.scenes.item(row, 1).text())
            end = float(self.scenes.item(row, 2).text())
            if not 0 <= start < end <= (report['metadata']['duration'] or scene['end']) + .001:
                raise ValueError
        except ValueError:
            QMessageBox.warning(self.studio, 'Invalid scene range', 'Use start and end times within the video.')
            return
        scene.update(start=start, end=end, duration=end-start)
        self.start('Export scene', action, {'scene': scene, 'position': self.frame_position.currentText(),
                   'fps': report['metadata']['fps']}, (self.latest_source,))

    def copy_palette(self):
        row = self.scenes.currentRow()
        if row >= 0:
            QApplication.clipboard().setText(self.scenes.item(row, 6).text())

    def preview_region(self):
        row = self.scenes.currentRow()
        if row < 0 or self.latest_source is None:
            QMessageBox.information(self.studio, 'Select a scene', 'Analyze a video and select its starting scene.')
            return
        try:
            start = float(self.scenes.item(row, 1).text())
            end = float(self.scenes.item(row, 2).text())
            if not 0 <= start < end:
                raise ValueError
        except ValueError:
            QMessageBox.warning(self.studio, 'Invalid scene range', 'Use a valid start and end time.')
            return
        self.start('Prepare region selector', 'region_frame', {'time': start, 'duration': min(20., end-start)},
                   (self.latest_source,))

    def select_region(self, source, options, data):
        image = QPixmap()
        if not image.loadFromData(data):
            QMessageBox.warning(self.studio, 'Cannot display frame', 'The reference image could not be opened.')
            return
        image = image.scaled(520, 420, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        dialog = QDialog(self.studio)
        dialog.setWindowTitle('Select a region to track')
        layout = QVBoxLayout(dialog)
        layout.addWidget(self.studio.label('Drag a box around a graphic with visible detail.', 'fieldLabel'))
        preview = RegionLabel(image)
        layout.addWidget(preview)
        actions = QHBoxLayout()
        result = {}

        def confirm():
            box = preview.selected_box()
            if box:
                result['box'] = box
                dialog.accept()
            else:
                QMessageBox.information(dialog, 'Select a region', 'Draw a larger rectangle on the frame.')

        track = QPushButton('Track region')
        track.clicked.connect(confirm)
        actions.addStretch()
        actions.addWidget(track)
        layout.addLayout(actions)
        if dialog.exec():
            QTimer.singleShot(0, lambda: self.start('Track selected region', 'track_region',
                                                   {**options, **result}, (source,)))

    def color(self):
        studio = self.studio
        page = self.page('Color Studio')
        columns = QHBoxLayout()
        columns.setSpacing(12)
        page.addLayout(columns)
        viewer = studio.card(columns)
        viewer.addWidget(studio.label('Live preview', 'section'))
        panel = studio.card(columns)
        columns.setAlignment(viewer.parentWidget(), Qt.AlignmentFlag.AlignTop)
        columns.setStretch(0, 4)
        columns.setStretch(1, 5)
        grid = QGridLayout()
        controls = {'preset': self.combo(GRADES)}
        specs = (
            ('exposure', -3, 3, 0), ('brightness', -.5, .5, 0), ('contrast', .2, 3, 1),
            ('saturation', 0, 3, 1), ('temperature', -.6, .6, 0), ('tint', -.5, .5, 0),
            ('gamma', .1, 3, 1), ('highlights', -1, 1, 0), ('shadows', -1, 1, 0),
            ('whites', -1, 1, 0), ('blacks', -1, 1, 0), ('sharpness', -1, 2, 0),
            ('vignette', 0, 1.55, 0), ('grain', 0, 30, 0), ('fade', 0, .75, 0),
            ('lut_intensity', 0, 1, 1), ('range_start', 0, 86400, 0), ('range_end', 0, 86400, 0),
        )
        for key, low, high, initial in specs:
            controls[key] = self.number(key, low, high, initial, .04 if high < 3 else .1)
        for index, (key, widget) in enumerate(controls.items()):
            self.field(grid, index, key.replace('_', ' ').title(), widget, 4)
        panel.addLayout(grid)
        lut, reference = QLineEdit(), QLineEdit()
        auto = QCheckBox('Automatic tone and white balance')
        time = self.number('Preview time (seconds)', 0, 86400, 0)
        for label, field, filters in (('Choose .cube LUT', lut, 'LUT (*.cube)'),
                                      ('Choose reference image', reference, 'Images (*.jpg *.jpeg *.png *.webp)')):
            row = QHBoxLayout()
            field.setPlaceholderText(label)
            field.setAccessibleName(label)
            row.addWidget(field, 1)
            studio.button(row, 'Browse', lambda _checked=False, text=label, target=field, f=filters:
                          self.set_path(target, text, f))
            panel.addLayout(row)
        panel.addWidget(auto)

        def settings():
            return {key: widget.currentText() if key == 'preset' else widget.value()
                    for key, widget in controls.items()}

        preview = GradePreview(studio, lambda: (settings(), auto.isChecked(), reference.text().strip(),
                                                lut.text().strip()), time)
        self.grade_preview = preview
        viewer.addWidget(preview, 1)
        studio.events.sources_changed.connect(preview.set_source)
        studio.events.busy_changed.connect(preview.set_blocked)
        for key, control in controls.items():
            signal = control.currentTextChanged if key == 'preset' else control.valueChanged
            signal.connect(lambda _: preview.request())
        for field in (lut, reference):
            field.textChanged.connect(lambda _: preview.request(350))
        auto.toggled.connect(lambda _: preview.request())

        def run(preview):
            self.start('Preview grade' if preview else 'Grade video', 'grade', {
                'settings': settings(), 'auto': auto.isChecked() or bool(reference.text().strip()),
                'reference': reference.text().strip(), 'lut': lut.text().strip(),
                'preview': preview, 'time': time.value(),
            }, self.studio.sources[:1] if preview else None)

        def reset():
            controls['preset'].setCurrentText('Natural')
            for key, _, _, value in specs:
                controls[key].setValue(value)
            auto.setChecked(False)
            lut.clear()
            reference.clear()

        def load_grade():
            path = self.file_path('Load grading settings', 'Grade settings (*.json)')
            if not path:
                return
            try:
                values = json.loads(Path(path).read_text(encoding='utf-8'))
                if values['preset'] not in GRADES:
                    raise ValueError('Unknown color preset.')
                numeric = {key: float(values[key]) for key, *_ in specs}
                if not all(controls[key].minimum() <= value <= controls[key].maximum() for key, value in numeric.items()):
                    raise ValueError('A grading control is outside its allowed range.')
                controls['preset'].setCurrentText(values['preset'])
                for key, value in numeric.items():
                    controls[key].setValue(value)
            except (OSError, KeyError, TypeError, ValueError) as error:
                QMessageBox.warning(studio, 'Cannot load grade', str(error))

        row = QHBoxLayout()
        row.addWidget(studio.label('Position (s)', 'fieldLabel'))
        row.addWidget(time)
        row.addStretch()
        viewer.addLayout(row)
        row = QHBoxLayout()
        studio.button(row, 'Save comparison', lambda: run(True))
        studio.button(row, 'Save preview clip', lambda: run('proxy'))
        viewer.addLayout(row)
        row = QHBoxLayout()
        studio.button(row, 'Reset', reset)
        studio.button(row, 'Export graded video', lambda: run(False), True)
        panel.addLayout(row)
        row = QHBoxLayout()
        studio.button(row, 'Load grade', load_grade)
        studio.button(row, 'Save grade', lambda: self.start('Save grade', 'grade_settings', {'settings': settings()}, (None,)))
        studio.button(row, 'Export color-only LUT', lambda: self.start('Export color LUT', 'grade_lut',
                                                                     {'settings': settings()}, (None,)))
        row.addStretch()
        panel.addLayout(row)
        page.addStretch()

    def set_path(self, target, caption, filters):
        path = self.file_path(caption, filters)
        if path:
            target.setText(path)

    def storyboards(self):
        studio = self.studio
        page = self.page('Storyboard Studio')
        panel = studio.card(page)
        grid = QGridLayout()
        rows, columns = QSpinBox(), QSpinBox()
        for widget in (rows, columns):
            widget.setRange(2, 6)
            widget.setValue(3)
        kind = self.combo(('png', 'jpg', 'pdf', 'html'))
        position = self.combo(('Middle', 'First', 'Last', 'First + last'))
        for index, (label, widget) in enumerate((('Rows', rows), ('Columns', columns), ('Format', kind),
                                                 ('Scene frame', position))):
            self.field(grid, index, label, widget, 4)
        panel.addLayout(grid)
        based = QCheckBox('Use scene boundaries')
        text = QCheckBox('Show scene labels and timestamps')
        text.setChecked(True)
        panel.addWidget(based)
        panel.addWidget(text)
        actions = QHBoxLayout()

        def run():
            source = studio.sources[:1]
            report = self.analysis.get(source[0]) if source and based.isChecked() else None
            self.start('Export storyboard', 'storyboard', {
                'grid': (rows.value(), columns.value()), 'extension': kind.currentText(),
                'position': position.currentText(), 'captions': text.isChecked(),
                'scene_based': based.isChecked(), 'report': report,
            }, source)

        studio.button(actions, 'Export storyboard', run, True)
        panel.addLayout(actions)
        frame = studio.card(page)
        row = QHBoxLayout()
        time = self.number('Frame timestamp', 0, 86400, 0, .1)
        row.addWidget(studio.label('Original-resolution frame at (s)', 'fieldLabel'))
        row.addWidget(time)
        studio.button(row, 'Extract frame', lambda: self.start('Extract original frame', 'frame', {'time': time.value()}))
        frame.addLayout(row)
        page.addStretch()

    def captions(self):
        studio = self.studio
        page = self.page('Caption Studio')
        panel = studio.card(page)
        editor = QPlainTextEdit()
        editor.setAccessibleName('Editable timed captions')
        editor.setPlaceholderText('Paste SRT, VTT, ASS, or one line per caption. For plain text, review the initial 3-second timings.')
        editor.setFixedHeight(150)
        panel.addWidget(editor)
        studio.events.caption.connect(editor.setPlainText)

        def read():
            return parse_captions(editor.toPlainText())

        def write(captions):
            editor.setPlainText(subtitle_text(captions))

        def modify(transform):
            try:
                captions = read()
                if not captions:
                    raise ValueError('Add at least one caption first.')
                write(transform(captions))
            except (ValueError, KeyError, IndexError) as error:
                QMessageBox.warning(studio, 'Caption edit', str(error))

        def load():
            path = self.file_path('Import captions', 'Captions (*.srt *.vtt *.ass *.txt)')
            if path:
                try:
                    captions = parse_captions(Path(path).read_text(encoding='utf-8-sig'))
                    write(captions)
                except (ValueError, KeyError, OSError) as error:
                    QMessageBox.warning(studio, 'Cannot import captions', str(error))

        def search_replace():
            search, ok = QInputDialog.getText(studio, 'Replace caption text', 'Find')
            if not ok or not search:
                return
            replacement, ok = QInputDialog.getText(studio, 'Replace caption text', 'Replace with')
            if ok:
                modify(lambda items: [replace(c, text=c.text.replace(search, replacement)) for c in items])

        def split(items, index):
            cue = items[index]
            words = cue.text.split()
            if len(words) < 2:
                raise ValueError('Choose a caption with at least two words to split.')
            half = len(words) // 2
            middle = cue.start + (cue.end - cue.start) * half / len(words)
            return [*items[:index], Caption(cue.start, middle, ' '.join(words[:half])),
                    Caption(middle, cue.end, ' '.join(words[half:])), *items[index+1:]]

        def merge(items, index):
            first, last = items[index:index+2] if index + 1 < len(items) else (None, None)
            if first is None:
                raise ValueError('Choose a caption followed by another caption.')
            return [*items[:index], Caption(first.start, max(first.end, last.end), f'{first.text} {last.text}'),
                    *items[index+2:]]

        def edit_index(transform):
            index, chosen = QInputDialog.getInt(studio, 'Choose caption', 'Caption number', 1, 1)
            if chosen:
                modify(lambda entries: transform(entries, index - 1))

        row = QHBoxLayout()
        studio.button(row, 'Import captions', load)
        studio.button(row, 'Read embedded subtitles', lambda: self.start(
            'Read embedded subtitles', 'caption_extract', {}, studio.sources[:1]))
        studio.button(row, 'Search and replace', search_replace)
        studio.button(row, 'Split', lambda: edit_index(split))
        studio.button(row, 'Merge', lambda: edit_index(merge))
        shift = self.number('Timing offset', -86400, 86400, 0)
        shift.setSuffix(' s')
        row.addWidget(shift)
        studio.button(row, 'Shift all', lambda: modify(lambda entries: [
            Caption(max(0, c.start + shift.value()), c.end + shift.value(), c.text)
            for c in entries if c.end + shift.value() > 0]))
        panel.addLayout(row)
        panel.addWidget(studio.label('Karaoke and reveal timing is estimated from the entered text and cue duration.', 'fieldLabel', wrap=True))

        styles = studio.card(page)
        grid = QGridLayout()
        fonts = QFontDatabase.families()
        controls = {
            'preset': self.combo(PRESETS), 'font': self.combo(fonts), 'size': self.number('Font size', 12, 160, 44, 2),
            'text': QLineEdit('#FFFFFF'), 'highlight': QLineEdit('#DCFA78'), 'background': QLineEdit('#171C20'),
            'stroke': self.number('Stroke', 0, 10, 2), 'shadow': self.number('Shadow', 0, 10, 1),
            'margin': self.number('Safe margin', 0, 200, 45),
            'duration': self.number('Animation duration (s)', .05, 5, .35),
            'speed': self.number('Animation speed', .1, 3, 1),
            'words': self.number('Maximum words per line', 1, 40, 7, 1),
            'opacity': self.number('Opacity (%)', 0, 100, 100, 5),
            'alignment': self.combo(('Bottom center', 'Bottom left', 'Bottom right', 'Center', 'Top center')),
        }
        controls['font'].setEditable(True)
        controls['font'].setCurrentText('Nirmala UI')
        for index, (key, widget) in enumerate(controls.items()):
            self.field(grid, index, key.title(), widget, 4)
        styles.addLayout(grid)
        controls['words'].setDecimals(0)

        def run(action, source_required):
            style = {name: widget.currentText() if isinstance(widget, QComboBox) else
                     widget.text() if isinstance(widget, QLineEdit) else widget.value()
                     for name, widget in controls.items()}
            style['alignment'] = {'Bottom center': 2, 'Bottom left': 1, 'Bottom right': 3,
                                  'Center': 5, 'Top center': 8}[style['alignment']]
            style['words'] = int(style['words'])
            sources = studio.sources
            if not source_required:
                sources = (sources[0] if sources else None,)
            elif action == 'caption_preview':
                sources = sources[:1]
            self.start('Caption export', action, {'text': editor.toPlainText(), 'style': style}, sources)

        row = QHBoxLayout()
        for label, action, source_required in (('Save SRT', 'caption_srt', False), ('Save VTT', 'caption_vtt', False),
                                               ('Save ASS', 'caption_ass', False), ('Save style JSON', 'caption_style', False),
                                               ('Preview animation', 'caption_preview', True), ('Burn into video', 'caption_burn', True)):
            studio.button(row, label, lambda _checked=False, a=action, required=source_required: run(a, required),
                          action == 'caption_burn')
        styles.addLayout(row)
        page.addStretch()

    def prompt_builder(self):
        studio = self.studio
        page = self.page('Prompt Builder')
        panel = studio.card(page)
        grid = QGridLayout()
        fields = {}
        for index, label in enumerate(('Subject', 'Character', 'Location', 'Product details', 'Clothing', 'Lighting',
                                       'Environment', 'Subject movement', 'Visual style', 'Negative instructions')):
            fields[label] = QLineEdit()
            self.field(grid, index, label, fields[label], 2)
        panel.addLayout(grid)
        row = QHBoxLayout()
        platform = self.combo(PROMPT_FORMATS)
        kind = self.combo(('txt', 'md', 'json'))
        row.addWidget(platform)
        row.addWidget(kind)

        def run():
            sources = studio.sources[:1]
            report = self.analysis.get(sources[0]) if sources else None
            self.start('Generate video prompts', 'prompt', {'platform': platform.currentText(),
                       'extension': kind.currentText(), 'report': report,
                       'notes': {key: control.text() for key, control in fields.items()}}, sources)

        studio.button(row, 'Generate and export', run, True)
        panel.addLayout(row)
        results = studio.card(page)
        selector = QSpinBox()
        selector.setMinimum(1)
        selector.setPrefix('Scene ')
        text = QPlainTextEdit()
        text.setReadOnly(True)
        text.setFixedHeight(132)
        prompts = []

        def select(scene):
            text.setPlainText(prompts[scene - 1]['prompt'] if prompts else '')

        def show(items):
            prompts[:] = items
            selector.setMaximum(max(1, len(items)))
            selector.setValue(1)
            select(1)

        studio.events.prompt.connect(show)
        selector.valueChanged.connect(select)
        results.addWidget(text)
        row = QHBoxLayout()
        row.addWidget(selector)
        studio.button(row, 'Copy scene', lambda: QApplication.clipboard().setText(text.toPlainText()))
        studio.button(row, 'Copy all', lambda: QApplication.clipboard().setText('\n\n'.join(p['prompt'] for p in prompts)))
        row.addStretch()
        results.addLayout(row)
        page.addStretch()

    def toolbox(self):
        studio = self.studio
        page = self.page('Media Toolbox')
        panel = studio.card(page)
        options = QGridLayout()
        preset = self.combo(('Social resize', 'Speed change', 'Reverse video', 'Strip metadata',
                             'Silence removal', 'Audio equalizer', 'Audio fades', 'GIF to video',
                             'Black / freeze / blur diagnostics', 'Metadata viewer', 'Split video into equal clips',
                             'Export image sequence', 'Merge videos', 'Merge audio', 'Image sequence to video',
                             'Copy files with numbered names'))
        shape = self.combo(('9:16', '16:9', '4:5', '1:1', 'Custom'))
        layout = self.combo(('Fit on solid background', 'Fill / crop', 'Fit on blurred background'))
        width, height = QSpinBox(), QSpinBox()
        for widget in (width, height):
            widget.setRange(16, 7680)
            widget.setSingleStep(2)
        width.setValue(1080)
        height.setValue(1920)
        speed = self.number('Speed multiplier', .5, 2, 1)
        amount = self.number('Equalizer bass gain', -20, 20, 3, .5)
        seconds = self.number('Split segment length', .5, 3600, 10, 1)
        background = QLineEdit('#000000')
        for index, (label, widget) in enumerate((
            ('Operation', preset), ('Aspect ratio', shape), ('Framing', layout),
            ('Custom width', width), ('Custom height', height), ('Fit background (HEX)', background),
            ('Speed', speed), ('Bass gain (dB)', amount), ('Segment length (s)', seconds),
        )):
            self.field(options, index, label, widget, 3)
        panel.addLayout(options)

        def run():
            w, h = {'9:16': (1080, 1920), '16:9': (1920, 1080), '4:5': (1080, 1350),
                    '1:1': (1080, 1080), 'Custom': (width.value(), height.value())}[shape.currentText()]
            w, h = w // 2 * 2, h // 2 * 2
            tool = preset.currentText()
            self.start(tool, 'toolbox', {
                'tool': tool, 'width': w, 'height': h, 'framing': layout.currentText(),
                'speed': speed.value(), 'amount': amount.value(), 'seconds': seconds.value(),
                'background': background.text(), 'inputs': studio.sources,
            }, studio.sources[:1] if tool in GROUP_TOOLS else None)

        studio.button(panel, 'Run selected tool', run, True)
        page.addStretch()
