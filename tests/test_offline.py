# SPDX-License-Identifier: GPL-3.0-or-later

"""Real-media smoke checks for the offline workspaces."""
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtCore import QProcess
from PySide6.QtWidgets import QApplication, QComboBox

from app import Studio
from offline_analysis import MODES, analyze, probe
from offline_captions import PRESETS, ass_script, parse_captions, subtitle_text
from offline_jobs import Cancelled, OfflineJob, run_job
from offline_tools import GRADES


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg and FFprobe are required')
class OfflineChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.sample = Path(__file__).resolve().parent.parent / 'assets' / 'samples' / 'Sample video.mp4'
        cls.root = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.window = Studio(cls.root / 'settings')
        cls.ffmpeg = cls.window.ffmpeg()
        cls.cut_sample = cls.root / 'cut.mp4'
        cls.window.command([
            cls.ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', 'color=c=red:s=160x90:r=24:d=1',
            '-f', 'lavfi', '-i', 'color=c=blue:s=160x90:r=24:d=1',
            '-f', 'lavfi', '-i', 'sine=frequency=440:duration=2', '-filter_complex',
            '[0:v][1:v]concat=n=2:v=1:a=0[v]', '-map', '[v]', '-map', '2:a', '-c:v', 'libx264',
            '-threads', '1', '-c:a', 'aac', str(cls.cut_sample),
        ])

    def run_job(self, operation, options, source=None):
        folder = Path(self.enterContext(TemporaryDirectory(dir=self.root)))
        run_job(self.window, self.ffmpeg, source if source is not None else self.sample, folder,
                OfflineJob(operation, operation, options), MODES['Lite'])
        return folder

    def test_analysis_finds_known_cut_and_exports_reports(self):
        report = analyze(self.ffmpeg, self.window.ffprobe(), self.cut_sample, MODES['Lite'], .24,
                         self.window.capture, self.window.check_cancel, lambda _: None)
        self.assertEqual(report['metadata']['frames'], 48)
        self.assertEqual(len(report['scenes']), 2)
        self.assertAlmostEqual(report['scenes'][1]['start'], 1, delta=.25)
        self.assertGreater(report['audio_analysis']['peak'], 0)
        self.assertEqual(len(report['palette']), 2)
        output = self.run_job('analyze', {'write': ['json', 'tables', 'html', 'story', 'prompts', 'frames', 'clips']}, self.cut_sample)
        for name in ('analysis.json', 'scenes.csv', 'camera_motion.json', 'transitions.json',
                     'color_palette.json', 'beat_markers.csv', 'analysis_report.html', 'storyboard.pdf',
                     'video_prompts.txt', 'Scene_001.mp4', 'Scene_001.png'):
            self.assertTrue(next(output.rglob(name)).is_file())

    def test_storyboards_and_prompt_export(self):
        for extension in ('png', 'jpg', 'pdf', 'html'):
            with self.subTest(extension=extension):
                result = self.run_job('storyboard', {'grid': (2, 2), 'extension': extension, 'position': 'Middle',
                                      'captions': True, 'scene_based': False})
                self.assertGreater(next(result.rglob(f'storyboard.{extension}')).stat().st_size, 100)
        result = self.run_job('prompt', {'platform': 'Kling', 'extension': 'md', 'notes': {'Subject': 'A red bag'}})
        text = next(result.glob('*.md')).read_text(encoding='utf-8')
        self.assertIn('A red bag', text)
        self.assertIn('Reference camera estimate', text)

    def test_captions_save_unicode_and_render(self):
        text = '1\n00:00:00,100 --> 00:00:02,000\nनमस्ते Catpops, नमस्कार।'
        cues = parse_captions(text)
        self.assertEqual(parse_captions(subtitle_text(cues, 'vtt')), cues)
        style = {'preset': 'Karaoke highlighting', 'font': 'Nirmala UI', 'size': 44, 'text': '#FFFFFF',
                 'highlight': '#DCFA78', 'background': '#171C20', 'opacity': 100, 'margin': 45,
                 'alignment': 2, 'stroke': 2, 'shadow': 1, 'duration': .35, 'speed': 1, 'words': 7}
        for preset in PRESETS:
            self.assertIn('Dialogue:', ass_script(cues, {**style, 'preset': preset}))
        for operation in ('caption_burn', 'caption_preview'):
            result = self.run_job(operation, {'text': text, 'style': style})
            media = next(result.glob('*.mp4'))
            self.assertGreater(probe(self.window.ffprobe(), media, self.window.capture)['duration'], 1)

    def test_color_preview_and_grade_preserve_resolution(self):
        settings = {'preset': 'Cinematic', 'exposure': 0, 'brightness': 0, 'contrast': 1, 'saturation': 1,
                    'temperature': 0, 'tint': 0, 'gamma': 1, 'highlights': .2, 'shadows': .1,
                    'whites': -.1, 'blacks': .1, 'sharpness': .1, 'vignette': .2, 'grain': 1,
                    'fade': .06, 'lut_intensity': .5, 'range_start': .2, 'range_end': 1.5}
        self.assertEqual(len(GRADES), 25)
        folder = Path(self.enterContext(TemporaryDirectory(dir=self.root)))
        lut = folder / 'test.cube'
        lut.write_text('LUT_3D_SIZE 2\n' + '\n'.join(
            f'{r} {g} {b}' for b in (0, 1) for g in (0, 1) for r in (0, 1)) + '\n', encoding='ascii')
        options = {'settings': settings, 'lut': str(lut), 'auto': False, 'preview': True, 'time': .4}
        preview = self.run_job('grade', options)
        self.assertTrue(next(preview.glob('*.png')).is_file())
        result = self.run_job('grade', {**options, 'preview': False})
        before = probe(self.window.ffprobe(), self.sample, self.window.capture)
        after = probe(self.window.ffprobe(), next(result.glob('*.mp4')), self.window.capture)
        self.assertEqual((before['width'], before['height']), (after['width'], after['height']))
        exported = self.run_job('grade_lut', {'settings': settings})
        self.assertIn('LUT_3D_SIZE 17', next(exported.glob('*.cube')).read_text(encoding='ascii'))

    def test_toolbox_resizes_and_respects_cancellation(self):
        result = self.run_job('toolbox', {'tool': 'Social resize', 'width': 320, 'height': 320,
                                         'background': '#000000', 'framing': 'Fit on blurred background'})
        meta = probe(self.window.ffprobe(), next(result.glob('*.mp4')), self.window.capture)
        self.assertEqual((meta['width'], meta['height']), (320, 320))
        self.window.cancel_requested.set()
        try:
            with self.assertRaises(Cancelled):
                self.window.capture([self.ffmpeg, '-version'])
        finally:
            self.window.cancel_requested.clear()

    def test_live_grade_updates_and_plays_without_export(self):
        root = Path(self.enterContext(TemporaryDirectory(dir=self.root)))
        window = Studio(root / 'settings')
        self.addCleanup(window.close)
        window.out.setText(str(root / 'exports'))
        window.open_page('Color Studio')
        window.show()
        window.set_sources((self.sample,))
        preview = window.offline.grade_preview

        def wait_until(condition):
            deadline = monotonic() + 8
            while monotonic() < deadline:
                self.app.processEvents()
                if condition():
                    return
                sleep(.015)
            self.fail(preview.status.text())

        wait_until(lambda: not preview.canvas.frame.isNull())
        initial = preview.canvas.frame.constBits().tobytes()
        page = window.pages.currentWidget()
        preset = next(box for box in page.findChildren(QComboBox) if box.findText('Black and White') >= 0)
        preset.setCurrentText('Black and White')
        wait_until(lambda: preview.canvas.frame.constBits().tobytes() != initial)
        preview.wipe.setValue(80)
        self.assertEqual(preview.canvas.split, .8)
        preview.scrub.setValue(100)
        wait_until(lambda: preview.frames == 1 and abs(preview.started_at - 1) < .01)
        preview.play.click()
        wait_until(lambda: preview.time.value() > 1.2)
        window.open_page('Dashboard')
        wait_until(lambda: preview.process.state() == QProcess.ProcessState.NotRunning)
        self.assertFalse(preview.playing)
        self.assertFalse((root / 'exports').exists())
