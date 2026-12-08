# SPDX-License-Identifier: GPL-3.0-or-later

"""Worker-side execution for the offline workspaces."""
from dataclasses import dataclass, replace
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil

from offline_analysis import analyze, json_file, probe, save_analysis, track_region
from offline_captions import ass_script, parse_captions, subtitle_text
from offline_tools import clip_scene, encode_video, export_cube, extract_frame, grade_filters, prompts, storyboard
from offline_toolbox import toolbox


@dataclass(frozen=True)
class OfflineJob:
    label: str
    operation: str
    options: dict


class Cancelled(RuntimeError):
    pass


def run_job(studio, ffmpeg, source, out, job, mode):
    options = job.options
    action = job.operation
    command = studio.command
    report_output = studio.report_output
    unique = studio.unique
    ffprobe = studio.ffprobe
    check = studio.check_cancel
    # Keep batch progress in the main worker. Each single-file analysis can report
    # progress separately.
    progress = studio.events.progress.emit

    def inspect(include_audio=True):
        sampling = options.get('sampling') or mode.fps
        return analyze(ffmpeg, ffprobe(), source, replace(mode, fps=sampling), options.get('sensitivity', .24),
                       studio.capture, check, progress, include_audio)

    if action == 'analyze':
        report = inspect()
        studio.events.analysis.emit(source, report)
        if options['write']:
            folder = unique(out / f'{source.stem}_Reference_Project')
            selection = options['write']
            for output in save_analysis(folder / 'Analysis_Report', report, selection, folder):
                report_output(output)
            if 'large' in selection:
                (folder / 'Original_Video').mkdir()
                # Copy in chunks so cancellation can stop large project exports.
                original = folder / 'Original_Video' / source.name
                staged = original.with_suffix(original.suffix + '.part')
                try:
                    with source.open('rb') as incoming, staged.open('wb') as outgoing:
                        while block := incoming.read(1024 * 1024):
                            check()
                            outgoing.write(block)
                    staged.rename(original)
                finally:
                    staged.unlink(missing_ok=True)
            if 'clips' in selection or 'frames' in selection:
                for scene in report['scenes']:
                    check()
                    index = scene['scene']
                    if 'clips' in selection:
                        clips = folder / 'Scene_Clips'
                        clips.mkdir(exist_ok=True)
                        clip_scene(ffmpeg, source, scene, clips / f'Scene_{index:03}.mp4', mode.threads, command)
                    if 'frames' in selection:
                        first, last = folder / 'First_Frames', folder / 'Last_Frames'
                        first.mkdir(exist_ok=True)
                        last.mkdir(exist_ok=True)
                        latest = max(scene['start'], scene['end'] - 1 / (report['metadata']['fps'] or 25))
                        extract_frame(ffmpeg, source, scene['start'], first / f'Scene_{index:03}.png', command)
                        extract_frame(ffmpeg, source, latest, last / f'Scene_{index:03}.png', command)
            if 'story' in selection:
                section = folder / 'Storyboard'
                section.mkdir()
                points = [(s['start'], f'Scene {s["scene"]}  {s["start"]:.2f}s') for s in report['scenes']]
                for result in storyboard(ffmpeg, source, points, (3, 3), True, 'pdf',
                                         section / 'storyboard.pdf', command, check):
                    report_output(result)
            if 'prompts' in selection:
                section = folder / 'Video_Prompts'
                section.mkdir()
                output = section / 'video_prompts.txt'
                output.write_text('\n\n'.join(item['prompt'] for item in prompts(report, 'General', {})), encoding='utf-8')
                report_output(output)
            if any(key in selection for key in ('large', 'frames', 'clips')):
                report_output(folder)
        return

    if action in ('scene_clip', 'scene_frame', 'frame'):
        scene = options.get('scene')
        if action == 'scene_clip':
            name = f"{source.stem}_scene_{scene['scene']:03}.mp4"
            report_output(clip_scene(ffmpeg, source, scene, unique(out / name), mode.threads, command))
        else:
            time = options.get('time', 0.)
            if scene:
                if options['position'] == 'Middle':
                    time = (scene['start'] + scene['end']) / 2
                elif options['position'] == 'Last':
                    fps = options.get('fps') or 25
                    time = max(scene['start'], scene['end'] - 1 / fps)
                else:
                    time = scene['start']
            name = f'{source.stem}_{time:.3f}s.png'
            report_output(extract_frame(ffmpeg, source, time, unique(out / name), command))
        return

    if action == 'region_frame':
        with TemporaryDirectory(dir=out) as directory:
            preview = extract_frame(ffmpeg, source, options['time'], Path(directory) / 'region.jpg', command, small=True)
            studio.events.region.emit(source, options, preview.read_bytes())
        return

    if action == 'track_region':
        result = track_region(ffmpeg, source, options, mode, check)
        report_output(json_file(unique(out / f'{source.stem}_region_motion.json'), result))
        return

    if action in ('grade_settings', 'grade_lut'):
        if action == 'grade_settings':
            report_output(json_file(unique(out / 'color_grade.json'), options['settings']))
        else:
            report_output(export_cube(ffmpeg, unique(out / 'color_grade.cube'), options['settings'], studio.capture))
        return

    if action == 'grade':
        settings = options['settings']
        stats = inspect(False)['image_statistics'] if options['auto'] else None
        reference = None
        with TemporaryDirectory() as directory:
            temporary = Path(directory)
            lut = None
            if options['lut']:
                path = Path(options['lut'])
                if path.suffix.lower() != '.cube' or path.stat().st_size > 16 * 1024 * 1024:
                    raise ValueError('Choose a .cube LUT no larger than 16 MB.')
                shutil.copyfile(path, temporary / 'grade.cube')
                lut = 'grade.cube'
            if options.get('reference'):
                reference_image = studio.capture([
                    ffmpeg, '-v', 'error', '-nostdin', '-i', options['reference'], '-vf', 'scale=96:54',
                    '-frames:v', '1', '-pix_fmt', 'rgb24', '-f', 'rawvideo', 'pipe:1',
                ])
                from offline_analysis import frame_features
                if not reference_image:
                    raise ValueError('Could not decode the reference image.')
                reference = frame_features(reference_image)
                reference['rgb_means'] = reference['channels']
            if options['preview'] == 'proxy':
                proxy = unique(out / f'{source.stem}_grade_preview.mp4')
                seconds = options['time']
                input_path = temporary / 'proxy_input.mp4'
                command([ffmpeg, '-v', 'error', '-nostdin', '-n', '-threads', '1', '-ss', str(seconds),
                         '-i', str(source), '-t', '8', '-vf', 'scale=-2:360', '-c:v', 'libx264',
                         '-threads', '1', '-preset', 'ultrafast', '-c:a', 'aac', str(input_path)])
                proxy_settings = {**settings, 'range_start': 0, 'range_end': 0}
                preview_path = temporary / 'proxy_graded.mp4'
                encode_video(ffmpeg, input_path, preview_path, grade_filters(proxy_settings, stats, reference, lut),
                             mode.threads, command, cwd=temporary)
                # The system temporary directory may be on a different drive.
                with TemporaryDirectory(dir=out) as staging:
                    staged = Path(staging) / proxy.name
                    shutil.copyfile(preview_path, staged)
                    staged.rename(proxy)
                output = proxy
            elif options['preview']:
                seconds = options['time']
                preview = extract_frame(ffmpeg, source, seconds, temporary / 'original.jpg', command, small=True)
                preview_settings = {**settings, 'range_start': 0, 'range_end': 0}
                filters = grade_filters(preview_settings, stats, reference, lut)
                output = unique(out / f'{source.stem}_grade_comparison.png')
                graph = f'[0:v]split[before][input];[input]{filters}[after];[before][after]hstack[out]'
                command([ffmpeg, '-v', 'error', '-nostdin', '-n', '-i', str(preview),
                         '-filter_complex_threads', '1', '-filter_complex', graph, '-map', '[out]',
                         '-frames:v', '1', '-threads', '1', str(output.resolve())], cwd=temporary)
            else:
                filters = grade_filters(settings, stats, reference, lut)
                output = unique(out / f'{source.stem}_graded.mp4')
                with TemporaryDirectory(dir=out) as staging:
                    staged = Path(staging) / output.name
                    encode_video(ffmpeg, source, staged, filters, mode.threads, command, cwd=temporary)
                    staged.rename(output)
            report_output(output)
        return

    if action == 'storyboard':
        report = options.get('report') or (inspect(False) if options['scene_based'] else None)
        metadata = report['metadata'] if report else probe(ffprobe(), source, studio.capture)
        extension = options['extension']
        rows, columns = options['grid']
        if report:
            frames = []
            for scene in report['scenes']:
                start, end = scene['start'], scene['end']
                last = max(start, end - 1 / (metadata['fps'] or 25))
                points = {'First': [start], 'Middle': [(start + end) / 2], 'Last': [last],
                          'First + last': [start, last]}[options['position']]
                for point in points:
                    frames.append((point, f"Scene {scene['scene']}  {point:.2f}s  {scene['camera_estimate']}"))
        else:
            duration = metadata['duration']
            frames = [(duration * (i + .5) / (rows * columns), f'{duration * (i + .5) / (rows * columns):.2f}s')
                      for i in range(rows * columns)]
        folder = unique(out / f'{source.stem}_storyboard')
        folder.mkdir()
        for result in storyboard(ffmpeg, source, frames, options['grid'], options['captions'],
                                 extension, folder / f'storyboard.{extension}', command, check):
            report_output(result)
        return

    if action == 'prompt':
        report = options.get('report') or inspect(False)
        result = prompts(report, options['platform'], options['notes'])
        stem = f'{source.stem}_prompts'
        extension = options['extension']
        destination = unique(out / f'{stem}.{extension}')
        if extension == 'json':
            json_file(destination, result)
        else:
            heading = '## ' if extension == 'md' else ''
            destination.write_text('\n\n'.join(
                f"{heading}Scene {item['scene']}\n{item['prompt']}" for item in result), encoding='utf-8')
        studio.events.prompt.emit(result)
        report_output(destination)
        return

    if action == 'caption_extract':
        with TemporaryDirectory(dir=out) as directory:
            target = Path(directory) / 'embedded.srt'
            command([ffmpeg, '-v', 'error', '-nostdin', '-i', str(source), '-map', '0:s:0', str(target)])
            studio.events.caption.emit(target.read_text(encoding='utf-8-sig'))
        return

    if action.startswith('caption_'):
        captions = parse_captions(options['text'])
        if not captions:
            raise ValueError('Add at least one caption.')
        style = options['style']
        formats = {'caption_srt': 'srt', 'caption_vtt': 'vtt', 'caption_ass': 'ass', 'caption_style': 'json'}
        if action in formats:
            extension = formats[action]
            stem = source.stem if source else 'captions'
            destination = unique(out / f'{stem}.{extension}')
            if extension == 'json':
                json_file(destination, style)
            else:
                content = ass_script(captions, style) if extension == 'ass' else subtitle_text(captions, extension)
                destination.write_text(content, encoding='utf-8')
            report_output(destination)
            return
        metadata = probe(ffprobe(), source, studio.capture)
        ratio = metadata['width'] / metadata['height']
        canvas = (round(720 * ratio), 720)
        with TemporaryDirectory(dir=out) as directory:
            root = Path(directory)
            (root / 'captions.ass').write_text(ass_script(captions, style, *canvas), encoding='utf-8')
            preview = action == 'caption_preview'
            destination = unique(out / f'{source.stem}_{"caption_preview" if preview else "captioned"}.mp4')
            video_filter = "ass=filename='captions.ass':shaping=complex"
            staged = root / 'captioned.mp4'
            if preview:
                # Seek first, and offset the filter clock to retain original cue timestamps.
                start = captions[0].start
                command([ffmpeg, '-v', 'error', '-nostdin', '-n', '-threads', str(mode.threads),
                         '-filter_threads', str(mode.threads), '-ss', str(start), '-i', str(source.resolve()),
                         '-vf', f'scale=-2:360,setpts=PTS+{start}/TB,{video_filter},setpts=PTS-STARTPTS',
                         '-t', '8', '-c:v', 'libx264', '-preset', 'veryfast', '-threads', str(mode.threads),
                         '-pix_fmt', 'yuv420p', '-c:a', 'aac', str(staged.resolve())], cwd=root)
            else:
                encode_video(ffmpeg, source, staged, video_filter, mode.threads, command, cwd=root)
            staged.rename(destination)
        report_output(destination)
        return

    if action == 'toolbox':
        toolbox(studio, ffmpeg, source, out, options, mode)
        return
    raise ValueError(f'Unsupported offline operation: {action}')
