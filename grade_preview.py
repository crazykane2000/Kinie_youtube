# SPDX-License-Identifier: GPL-3.0-or-later

"""In-app color comparison with a bounded, CPU-only FFmpeg preview stream."""
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from PySide6.QtCore import QProcess, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QImageReader, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout, QWidget

from offline_analysis import frame_features
from offline_tools import grade_filters


WIDTH, HEIGHT, FPS = 384, 216, 10
FRAME_BYTES = 2 * WIDTH * HEIGHT * 3
SAMPLE_BYTES = 96 * 54 * 3


class Comparison(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(190)
        self.setAccessibleName('Original and graded video comparison')
        self.frame = QImage()
        self.split = .5

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor('#182024'))
        if self.frame.isNull():
            painter.setPen(QColor('#f7fbf9'))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, 'Add a video to preview the grade')
            return
        width = min(self.width(), round(self.height() * WIDTH / HEIGHT))
        height = round(width * HEIGHT / WIDTH)
        area = QRect((self.width() - width) // 2, (self.height() - height) // 2, width, height)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(area, self.frame, QRect(WIDTH, 0, WIDTH, HEIGHT))
        cut = area.x() + round(width * self.split)
        if self.split:
            painter.save()
            painter.setClipRect(QRect(area.x(), area.y(), cut - area.x(), area.height()))
            painter.drawImage(area, self.frame, QRect(0, 0, WIDTH, HEIGHT))
            painter.restore()
        if 0 < self.split < 1:
            painter.setPen(QColor('#ffffff'))
            painter.drawLine(cut, area.top(), cut, area.bottom())
        for text, side_start, side_end, align in (
            ('Before', area.x(), cut, Qt.AlignmentFlag.AlignLeft),
            ('After', cut, area.right() + 1, Qt.AlignmentFlag.AlignRight),
        ):
            if side_end - side_start >= 58:
                x = side_start + 8 if align == Qt.AlignmentFlag.AlignLeft else side_end - 56
                badge = QRect(x, area.y() + 8, 48, 21)
                painter.fillRect(badge, QColor(24, 32, 36, 193))
                painter.setPen(QColor('#ffffff'))
                painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, text)


class GradePreview(QWidget):
    def __init__(self, studio, settings, time):
        super().__init__()
        self.studio = studio
        self.settings = settings
        self.time = time
        self.source = None
        self.duration = None
        self.stats = None
        self.sample_failed = False
        self.reference_cache = None
        self.playing = False
        self.seeking = False
        self.blocked = False
        self.phase = ''
        self.buffer = bytearray()
        self.stderr = bytearray()
        self.started_at = 0.
        self.frames = 0
        self.temp = None
        self.restart = QTimer(self)
        self.restart.setSingleShot(True)
        self.restart.timeout.connect(self.render)
        self.process = QProcess(self)
        self.process.readyReadStandardOutput.connect(self.read_output)
        self.process.readyReadStandardError.connect(self.read_error)
        self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.process_error)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.canvas = Comparison()
        layout.addWidget(self.canvas, 1)
        playback = QHBoxLayout()
        self.play = QPushButton('Play')
        self.play.clicked.connect(self.toggle_play)
        self.scrub = QSlider(Qt.Orientation.Horizontal)
        self.scrub.setAccessibleName('Video preview position')
        self.scrub.setRange(0, 0)
        self.scrub.sliderPressed.connect(self.begin_seek)
        self.scrub.sliderReleased.connect(self.end_seek)
        self.scrub.valueChanged.connect(self.scrub_changed)
        self.clock = QLabel('0:00 / 0:00')
        playback.addWidget(self.play)
        playback.addWidget(self.scrub, 1)
        playback.addWidget(self.clock)
        layout.addLayout(playback)
        compare = QHBoxLayout()
        compare.addWidget(QLabel('All graded'))
        self.wipe = QSlider(Qt.Orientation.Horizontal)
        self.wipe.setAccessibleName('Before and after split. Left shows all graded, right shows all original.')
        self.wipe.setRange(0, 100)
        self.wipe.setValue(50)
        self.wipe.valueChanged.connect(self.change_wipe)
        compare.addWidget(self.wipe, 1)
        compare.addWidget(QLabel('All original'))
        layout.addLayout(compare)
        self.status = QLabel('Silent preview')
        self.status.setObjectName('fieldLabel')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.play.setEnabled(False)
        time.valueChanged.connect(self.time_changed)

    def set_source(self, sources):
        source = sources[0] if sources else None
        if source == self.source:
            return
        self.stop()
        self.source = source
        self.duration = self.stats = None
        self.sample_failed = False
        self.canvas.frame = QImage()
        self.canvas.update()
        self.play.setEnabled(bool(source))
        self.scrub.setMaximum(0)
        self.set_playing(False)
        self.update_time(0.)
        self.request()

    def set_blocked(self, blocked):
        self.blocked = blocked
        if blocked:
            self.set_playing(False)
            self.stop()
        else:
            self.request()
        self.play.setEnabled(bool(self.source) and not blocked)

    def active(self):
        return self.source and self.isVisible() and not self.blocked and not self.seeking

    def request(self, delay=210):
        if self.active():
            self.restart.start(delay)
        else:
            self.stop()
            if not self.source:
                self.status.setText('Silent preview')

    def showEvent(self, event):
        super().showEvent(event)
        self.fit_canvas()
        self.request(0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_canvas()

    def fit_canvas(self):
        height = min(350, max(175, self.window().height() - 495), max(175, self.width() * 9 // 16))
        self.canvas.setFixedHeight(height)

    def hideEvent(self, event):
        self.set_playing(False)
        self.stop()
        super().hideEvent(event)

    def set_playing(self, playing):
        self.playing = playing
        self.play.setText('Pause' if playing else 'Play')

    def toggle_play(self):
        if not self.active():
            return
        self.set_playing(not self.playing)
        if self.playing and self.duration and self.time.value() >= self.duration - 1 / FPS:
            self.update_time(0.)
        self.request(0)

    def begin_seek(self):
        self.seeking = True
        self.stop()

    def end_seek(self):
        self.seeking = False
        self.request(0)

    def scrub_changed(self, value):
        self.time.setValue(value / 100)

    def time_changed(self, value):
        self.sync_position(value)
        if not self.seeking:
            if self.playing:
                self.stop()
            self.request(100)

    def change_wipe(self, value):
        self.canvas.split = value / 100
        self.canvas.update()

    def update_time(self, seconds):
        previous = self.time.blockSignals(True)
        self.time.setValue(seconds)
        self.time.blockSignals(previous)
        self.sync_position(self.time.value())

    def sync_position(self, seconds):
        previous = self.scrub.blockSignals(True)
        self.scrub.setValue(round(seconds * 100))
        self.scrub.blockSignals(previous)

        def label(value):
            minutes, rest = divmod(int(value), 60)
            return f'{minutes}:{rest:02}'

        self.clock.setText(f'{label(seconds)} / {label(self.duration or 0)}')

    def stop(self):
        self.restart.stop()
        self.phase = ''
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.kill()

    def shutdown(self):
        self.stop()
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.waitForFinished(500)
        self.dispose_temp()

    def render(self):
        if not self.active():
            return
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.kill()
            self.phase = ''
            self.restart.start(45)
            return
        try:
            if self.duration is None:
                self.launch('probe', self.studio.ffprobe(), ['-v', 'error', '-show_entries', 'format=duration',
                            '-of', 'json', str(self.source)])
                return
            settings, automatic, reference_file, lut_path = self.settings()
            if (automatic or reference_file) and self.stats is None and not self.sample_failed:
                self.launch('sample', self.studio.ffmpeg(), [
                    '-v', 'error', '-nostdin', '-threads', '1', '-filter_threads', '1', '-i', str(self.source),
                    '-an', '-t', '12', '-vf', 'fps=1/2:start_time=0:round=up,scale=96:54:flags=fast_bilinear',
                    '-frames:v', '6',
                    '-pix_fmt', 'rgb24', '-threads', '1', '-f', 'rawvideo', 'pipe:1',
                ])
                return
            reference = self.read_reference(reference_file) if reference_file else None
            if lut_path:
                path = Path(lut_path)
                if path.suffix.lower() != '.cube' or path.stat().st_size > 16 * 1024 * 1024:
                    raise ValueError('Choose a .cube LUT no larger than 16 MB.')
                self.temp = TemporaryDirectory()
                shutil.copyfile(path, Path(self.temp.name) / 'preview.cube')
            stats = self.stats if automatic or reference_file else None
            filters = grade_filters(settings, stats, reference, 'preview.cube' if lut_path else None)
            self.frames = 0
            self.started_at = min(self.time.value(), max(0., self.duration - 1 / FPS)) if self.duration else self.time.value()
            graph = (f'[0:v:0]fps={FPS}:round=up,scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease:flags=fast_bilinear,'
                     f'pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2,setsar=1,setpts=PTS+{self.started_at:.4f}/TB,split[before][input];'
                     f'[input]{filters}[after];[before][after]hstack,format=rgb24,setpts=PTS-STARTPTS[out]')
            pacing = ['-readrate', '1'] if self.playing else []
            frames = [] if self.playing else ['-frames:v', '1']
            self.launch('render', self.studio.ffmpeg(), [
                '-v', 'error', '-nostdin', '-filter_complex_threads', '1', '-threads', '1', *pacing,
                '-ss', str(self.started_at), '-i', str(self.source), '-filter_complex', graph,
                '-map', '[out]', *frames, '-threads', '1', '-f', 'rawvideo', 'pipe:1',
            ])
        except (OSError, ValueError, RuntimeError) as error:
            self.dispose_temp()
            self.set_playing(False)
            self.status.setText(str(error))

    def read_reference(self, filename):
        path = Path(filename)
        signature = (path, path.stat().st_mtime_ns)
        if self.reference_cache and self.reference_cache[0] == signature:
            return self.reference_cache[1]
        reader = QImageReader(str(path))
        reader.setScaledSize(QSize(96, 54))
        image = reader.read()
        if image.isNull():
            raise ValueError('Could not open the reference image.')
        image = image.convertToFormat(QImage.Format.Format_RGB888)
        stats = frame_features(bytes(image.constBits()))
        stats['rgb_means'] = stats['channels']
        self.reference_cache = signature, stats
        return stats

    def launch(self, phase, program, args):
        self.phase = phase
        self.buffer.clear()
        self.stderr.clear()
        self.process.setWorkingDirectory(self.temp.name if self.temp else '')
        if phase in ('probe', 'sample') or self.canvas.frame.isNull():
            self.status.setText('Preparing preview…')
        self.process.start(program, args)

    def read_output(self):
        data = self.process.readAllStandardOutput().data()
        if not self.phase:
            return
        self.buffer.extend(data)
        if self.phase != 'render':
            return
        count = len(self.buffer) // FRAME_BYTES
        if not count:
            return
        end = count * FRAME_BYTES
        frame = bytes(self.buffer[end - FRAME_BYTES:end])
        del self.buffer[:end]
        self.frames += count
        self.canvas.frame = QImage(frame, WIDTH * 2, HEIGHT, WIDTH * 6, QImage.Format.Format_RGB888).copy()
        self.canvas.update()
        if self.playing:
            self.update_time(self.started_at + (self.frames - 1) / FPS)
        _, automatic, reference, _ = self.settings()
        if (automatic or reference) and self.sample_failed:
            self.status.setText('Silent preview · automatic correction could not sample this video')
        elif automatic or reference:
            self.status.setText('Silent preview · automatic correction uses a short sample')
        else:
            self.status.setText('Silent preview')

    def read_error(self):
        self.stderr.extend(self.process.readAllStandardError().data())
        del self.stderr[:-1500]

    def dispose_temp(self):
        if self.temp:
            self.temp.cleanup()
            self.temp = None

    def finished(self, code, state):
        self.read_output()
        self.read_error()
        phase, self.phase = self.phase, ''
        self.dispose_temp()
        if not phase:
            return
        if code or state != QProcess.ExitStatus.NormalExit:
            self.set_playing(False)
            message = self.stderr.decode(errors='replace').strip().splitlines()
            self.status.setText(message[-1] if message else 'Preview could not be decoded.')
            return
        if phase == 'probe':
            try:
                self.duration = float(json.loads(self.buffer)['format']['duration'])
                if not 0 < self.duration < 86400 * 365:
                    raise ValueError
            except (KeyError, ValueError, TypeError):
                self.duration = 0.
            self.scrub.setMaximum(min(8_640_000, round(self.duration * 100)))
            self.update_time(self.time.value())
            self.request(0)
        elif phase == 'sample':
            samples = [frame_features(self.buffer[i:i+SAMPLE_BYTES])
                       for i in range(0, len(self.buffer) - SAMPLE_BYTES + 1, SAMPLE_BYTES)]
            self.sample_failed = not samples
            if samples:
                self.stats = {key: sum(item[key] for item in samples) / len(samples)
                              for key in ('brightness', 'contrast', 'saturation')}
                self.stats['rgb_means'] = [sum(item['channels'][i] for item in samples) / len(samples)
                                           for i in range(3)]
            self.request(0)
        elif self.playing and not self.restart.isActive():
            self.set_playing(False)
            if self.duration:
                self.update_time(self.duration)
        if phase == 'render' and not self.frames:
            self.status.setText('No preview frame at this position. Seek earlier in the video.')

    def process_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.phase = ''
            self.dispose_temp()
            self.set_playing(False)
            self.status.setText('Could not start the preview engine.')
