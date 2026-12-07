import os
import shutil
import math
from array import array
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QMimeData
from PySide6.QtWidgets import QApplication
from app import Studio
from studio_history import StudioHistory
from studio_tools import AUDIO, IMAGE, VIDEO, AudioOverlay, export_tool, overlay_audio


class StudioChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name)

    def test_preferences_and_history_persist(self):
        path = self.root / "settings.sqlite3"
        history = StudioHistory(path)
        history.record("Export", "Completed")
        history.set("theme", "Dark")
        reopened = StudioHistory(path)
        self.assertEqual(reopened.get("theme", "Light"), "Dark")
        self.assertEqual(reopened.recent()[0][1:], ("Export", "Completed"))

    def test_dashboard_preserves_link_badges_and_workspaces(self):
        window = Studio(self.root)
        mime = QMimeData()
        mime.setText("https://youtu.be/first\nhttps://vimeo.com/2\nhttps://youtu.be/first")
        window.url.insertFromMimeData(mime)
        self.assertEqual(list(window.link_badges), ["https://youtu.be/first", "https://vimeo.com/2"])
        window.remove_link("https://youtu.be/first")
        self.assertEqual(list(window.link_badges), ["https://vimeo.com/2"])
        window.navigation.setCurrentRow(2)
        self.assertEqual(window.pages.currentIndex(), 2)
        window.change_theme("Dark")
        self.assertEqual(window.history.get("theme", "Light"), "Dark")
        window.close()

    def test_download_validation_uses_exact_platform_domains(self):
        window = Studio(self.root)
        with patch("yt_dlp.YoutubeDL") as downloader:
            for url in ("https://vimeo.com.bad.example/12", "https://name@vimeo.com/12"):
                with self.assertRaises(ValueError):
                    window.download_link("ffmpeg", "download", url, self.root, "Best available", "wav", lambda _: None)
            downloader.assert_not_called()
        window.close()

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg and FFprobe are required")
    def test_real_audio_video_and_image_exports(self):
        window = Studio(self.root)
        ffmpeg = window.ffmpeg()
        source = self.root / "source.mp4"
        window.command([ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                        "-i", "testsrc2=size=160x90:rate=24", "-f", "lavfi",
                        "-i", "sine=frequency=440", "-t", "2", "-c:v", "libx264",
                        "-c:a", "aac", str(source)])
        cases = [(Studio.trimmed_tool(AUDIO[0], 0.25, 0.5), "audio"),
                 (AUDIO[2], "audio"), (VIDEO[0], "video"), (VIDEO[3], "video"),
                 (VIDEO[5], "video"), (VIDEO[6], "video"), (IMAGE[2], "video")]
        for tool, stream in cases:
            with self.subTest(preset=tool.label):
                output = export_tool(ffmpeg, tool, source, self.root, window.command, window.unique)
                info = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                                                "stream=codec_type", "-of", "csv=p=0", str(output)], text=True)
                self.assertIn(stream, info.splitlines())
        window.close()


    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg and FFprobe are required')
    def test_audio_overlay_preserves_duration_and_optionally_mixes_original(self):
        window = Studio(self.root)
        ffmpeg = window.ffmpeg()
        video = self.root / 'clip.mp4'
        track = self.root / 'track.wav'
        window.command([ffmpeg, '-f', 'lavfi', '-i', 'color=size=160x90:rate=25',
                        '-f', 'lavfi', '-i', 'sine=frequency=440', '-t', '2',
                        '-c:v', 'libx264', '-c:a', 'aac', str(video)])
        window.command([ffmpeg, '-f', 'lavfi', '-i', 'sine=frequency=880', '-t', '0.7', str(track)])
        for mute in (True, False):
            output = overlay_audio(ffmpeg, AudioOverlay(track, mute), video, self.root,
                                   window.command, window.unique)
            duration = subprocess.check_output([
                'ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                '-of', 'csv=p=0', str(output),
            ], text=True)
            self.assertAlmostEqual(float(duration.strip()), 2.0, delta=0.08)
            pcm = subprocess.check_output([
                ffmpeg, '-v', 'error', '-ss', '0.15', '-i', str(output), '-t', '0.4',
                '-vn', '-ac', '1', '-ar', '8000', '-f', 's16le', '-',
            ])
            samples = array('h', pcm)
            new_tone = self.tone_strength(samples, 880)
            original_tone = self.tone_strength(samples, 440)
            self.assertGreater(new_tone, 500)
            if mute:
                self.assertLess(original_tone, new_tone / 50)
            else:
                self.assertGreater(original_tone, 500)
        window.close()

    @staticmethod
    def tone_strength(samples, frequency):
        phase = math.tau * frequency / 8000
        real = sum(value * math.cos(index * phase) for index, value in enumerate(samples))
        imaginary = sum(value * math.sin(index * phase) for index, value in enumerate(samples))
        return 2 * math.hypot(real, imaginary) / len(samples)


if __name__ == "__main__":
    unittest.main()
