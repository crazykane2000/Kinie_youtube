# SPDX-License-Identifier: GPL-3.0-or-later

"""Streaming, CPU-only reference analysis. All inferred events are estimates."""
import csv
import html
import json
import math
import statistics
import subprocess
from bisect import bisect_left
from array import array
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryFile


@dataclass(frozen=True)
class Performance:
    height: int
    fps: int
    threads: int


MODES = {
    'Lite': Performance(240, 4, 1),
    'Balanced': Performance(480, 8, 2),
    'Professional': Performance(720, 12, 4),
}


def json_file(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    return path


def csv_file(path, columns, rows):
    with path.open('w', encoding='utf-8-sig', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)
    return path


def probe(ffprobe, source, capture):
    data = json.loads(capture([ffprobe, '-v', 'error', '-show_streams', '-show_format',
                               '-of', 'json', str(source)]))
    video = next((s for s in data.get('streams', []) if s.get('codec_type') == 'video'
                  and not s.get('disposition', {}).get('attached_pic')), None)
    if video is None:
        raise ValueError('Choose a file containing a video stream.')
    audio = next((s for s in data['streams'] if s.get('codec_type') == 'audio'), {})
    container = data.get('format', {})
    width, height = video['width'], video['height']
    aspect = Fraction(width, height)
    dar = video.get('display_aspect_ratio', '')
    if ':' in dar and all(part.isdigit() and int(part) for part in dar.split(':')):
        aspect = Fraction(*map(int, dar.split(':')))
    rate = video.get('avg_frame_rate', '0/0')
    if rate == '0/0':
        rate = video.get('r_frame_rate', '0/1')
    fps = float(Fraction(rate)) if rate != '0/0' else 0
    duration = next((float(d) for d in (video.get('duration'), container.get('duration'))
                     if d not in (None, 'N/A')), 0)
    frames = video.get('nb_frames', '')
    return {
        'filename': source.name, 'width': width, 'height': height,
        'aspect_ratio': f'{aspect.numerator}:{aspect.denominator}',
        'duration': duration, 'fps': round(fps, 4),
        'frames': int(frames) if frames.isdigit() else round(duration * fps) or None,
        'frame_count_estimated': not frames.isdigit(),
        'codec': video.get('codec_name'), 'bitrate': container.get('bit_rate'),
        'file_bytes': source.stat().st_size, 'video_index': video['index'],
        'audio': {key: audio.get(key) for key in ('codec_name', 'sample_rate', 'channels', 'bit_rate')} if audio else None,
        'color_metadata': {key: video.get(key) for key in
                           ('color_space', 'color_primaries', 'color_transfer', 'color_range', 'pix_fmt')},
    }


def stream_blocks(args, size, check_cancel):
    with TemporaryFile() as errors:
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=errors, creationflags=flags) as decoder:
            try:
                while block := decoder.stdout.read(size):
                    check_cancel()
                    yield block
                check_cancel()
                if decoder.wait():
                    errors.seek(0)
                    raise RuntimeError(errors.read()[-2500:].decode(errors='replace'))
            finally:
                if decoder.poll() is None:
                    decoder.kill()


def palette(counter, count=10):
    colors = []
    for (red, green, blue), frequency in counter.most_common(count):
        rgb = tuple(min(255, value * 16 + 8) for value in (red, green, blue))
        colors.append({'hex': '#%02X%02X%02X' % rgb, 'rgb': rgb, 'samples': frequency})
    return colors


def frame_features(frame):
    # Keep Python work bounded independently of image dimensions. The odd
    # sample stride also avoids aligning repeatedly on common row widths.
    step = 3 * (max(1, len(frame) // (3 * 3072)) | 1)
    pixels = list(zip(frame[::step], frame[1::step], frame[2::step]))
    values = [(54 * r + 183 * g + 19 * b) >> 8 for r, g, b in pixels]
    histogram = Counter(v // 16 for v in values)
    count = len(values)
    channels = tuple(sum(channel) / count for channel in zip(*pixels))
    brightness = sum(values) / count
    return {
        'hist': histogram, 'count': count, 'brightness': brightness,
        'contrast': math.sqrt(max(0, sum(value * value for value in values) / count - brightness**2)),
        'saturation': sum((max(p) - min(p)) / max(1, max(p)) for p in pixels) / count,
        'black_fraction': sum(v < 16 for v in values) / count,
        'white_fraction': sum(v > 239 for v in values) / count,
        'channels': channels,
        'colors': Counter((r >> 4, g >> 4, b >> 4) for r, g, b in pixels),
    }


def motion(previous, current):
    """Coarse block matching on 48×27 grayscale images, not physical camera tracking."""
    width = 48
    vectors = []
    for x, y in ((12, 8), (35, 8), (12, 18), (35, 18), (24, 13)):
        indexes = [(y + row) * width + x + col for row in range(-2, 3) for col in range(-2, 3)]
        template = [previous[i] for i in indexes]
        if max(template) - min(template) < 16:
            continue
        scores = []
        for dy in range(-3, 4):
            for dx in range(-3, 4):
                shift = dy * width + dx
                score = sum(abs(value - current[index + shift]) for value, index in zip(template, indexes))
                scores.append((score, abs(dx) + abs(dy), dx, dy))
        scores.sort()
        error, _, dx, dy = scores[0]
        if error < 430 and scores[1][0] - error > 24:
            vectors.append((x, y, dx, dy))
    if len(vectors) < 2:
        return 'Unknown', 0, len(vectors) / 5
    dx = statistics.median(v[2] for v in vectors)
    dy = statistics.median(v[3] for v in vectors)
    strength = statistics.mean(math.hypot(v[2], v[3]) for v in vectors)
    agreement = sum(abs(v[2] - dx) + abs(v[3] - dy) <= 1 for v in vectors) / len(vectors)
    confidence = round(len(vectors) / 5 * agreement, 2)
    radial = statistics.mean(((x - 24) * u + (y - 13) * v) for x, y, u, v in vectors)
    angular = statistics.mean(((x - 24) * v - (y - 13) * u) for x, y, u, v in vectors)
    if strength < .45:
        label = 'Static'
    elif agreement >= .6 and max(abs(dx), abs(dy)) >= 1:
        label = ('Pan left' if dx > 0 else 'Pan right') if abs(dx) >= abs(dy) else ('Tilt up' if dy > 0 else 'Tilt down')
    elif len(vectors) >= 3 and abs(radial) > max(9, abs(angular) * 1.4):
        label, confidence = ('Zoom in' if radial > 0 else 'Zoom out'), len(vectors) / 10
    elif len(vectors) >= 3 and abs(angular) > max(9, abs(radial) * 1.4):
        label, confidence = 'Rotation', len(vectors) / 10
    else:
        label = 'Unknown'
    return label, round(strength, 2), confidence


def thumbnail_gray(frame, width, height):
    gray = bytearray()
    for y in range(27):
        for x in range(48):
            index = (y * height // 27 * width + x * width // 48) * 3
            r, g, b = frame[index:index + 3]
            gray.append((54 * r + 183 * g + 19 * b) >> 8)
    return gray


def track_region(ffmpeg, source, options, mode, check):
    width, height = 160, 90
    x, y, box_width, box_height = (round(value * size) for value, size in
                                 zip(options['box'], (width, height, width, height)))
    if box_width < 6 or box_height < 6 or x + box_width > width or y + box_height > height:
        raise ValueError('Select a larger region inside the frame.')
    fps = min(10, mode.fps)
    args = [ffmpeg, '-v', 'error', '-nostdin', '-threads', str(mode.threads), '-ss', str(options['time']),
            '-i', str(source), '-t', str(options['duration']), '-an',
            '-vf', f'fps={fps},scale={width}:{height}:flags=fast_bilinear',
            '-pix_fmt', 'gray', '-f', 'rawvideo', 'pipe:1']
    offsets = [(col, row) for row in range(1, box_height, max(1, box_height // 8))
               for col in range(1, box_width, max(1, box_width // 8))]
    template = None
    track = []
    for index, frame in enumerate(stream_blocks(args, width * height, check)):
        if template is None:
            template = [frame[(y + row) * width + x + col] for col, row in offsets]
            if statistics.pstdev(template) < 8:
                raise ValueError('Choose a region with more visible detail.')
        candidates = []
        for scale in (.9, 1., 1.1):
            w, h = round(box_width * scale), round(box_height * scale)
            points = [(min(w-1, round(col * scale)), min(h-1, round(row * scale))) for col, row in offsets]
            for ny in range(max(0, y-6), min(height-h, y+6) + 1, 2):
                for nx in range(max(0, x-6), min(width-w, x+6) + 1, 2):
                    error = sum(abs(value - frame[(ny + row) * width + nx + col])
                                for value, (col, row) in zip(template, points)) / len(template)
                    candidates.append((error, abs(ny-y)+abs(nx-x)+abs(scale-1), nx, ny, w, h, scale))
        error, _, nx, ny, w, h, scale = min(candidates)
        confidence = max(0., 1 - error / 35)
        if confidence >= .35:
            direction = ('left' if nx < x else 'right' if nx > x else 'static') if abs(nx-x) >= abs(ny-y) else (
                         'up' if ny < y else 'down')
            speed = math.hypot((nx-x)/width, (ny-y)/height) * fps
            x, y = nx, ny
            box = [round(x/width, 4), round(y/height, 4), round(w/width, 4), round(h/height, 4)]
        else:
            direction, speed, scale, box = 'Unknown', None, None, None
        track.append({'time': round(options['time'] + index / fps, 4), 'box': box, 'scale': scale,
                      'direction': direction, 'normalized_speed_per_second': speed,
                      'match_quality': round(confidence, 3)})
    return {'samples': track, 'sampling_fps': fps,
            'note': 'Approximate template tracking. Rotation, occlusion and large shifts can make the result unknown.'}


def audio_analysis(ffmpeg, source, mode, check_cancel):
    rate, window = 8000, 400
    args = [ffmpeg, '-v', 'error', '-nostdin', '-threads', str(mode.threads), '-i', str(source),
            '-map', '0:a:0', '-ac', '1', '-ar', str(rate), '-f', 's16le', 'pipe:1']
    energy, peak, bands = [], [], [0., 0., 0.]
    for index, block in enumerate(stream_blocks(args, window * 2, check_cancel)):
        samples = array('h', block)
        normalized = [value / 32768 for value in samples]
        energy.append(math.sqrt(sum(s * s for s in normalized) / len(samples)))
        peak.append(max(map(abs, normalized)))
        if index % 20 == 0:
            for band, hz in enumerate((100, 500, 2000)):
                coefficient = 2 * math.cos(2 * math.pi * hz / rate)
                a = b = 0.
                for value in normalized:
                    a, b = value + coefficient * a - b, a
                bands[band] += max(0, a * a + b * b - coefficient * a * b)
    threshold = max(.008, statistics.median(energy) * .4) if energy else .008
    silence, beats = [], []
    quiet_start = None
    for index, value in enumerate(energy):
        if value < .003 and quiet_start is None:
            quiet_start = index
        elif value >= .003 and quiet_start is not None:
            if index - quiet_start >= 7:
                silence.append([quiet_start / 20, index / 20])
            quiet_start = None
        if index < 3 or index >= len(energy) - 1:
            continue
        baseline = sum(energy[index - 3:index]) / 3
        if value > baseline + threshold and value >= energy[index + 1] and (not beats or index / 20 - beats[-1] >= .25):
            beats.append(index / 20)
    if quiet_start is not None and len(energy) - quiet_start >= 7:
        silence.append([quiet_start / 20, len(energy) / 20])
    intervals = [b - a for a, b in zip(beats, beats[1:]) if .3 <= b - a <= 1.2]
    bpm = round(60 / statistics.median(intervals), 1) if len(intervals) >= 3 else None
    stride = max(1, math.ceil(len(peak) / 1000))
    return {'waveform': [round(max(peak[i:i + stride]), 3) for i in range(0, len(peak), stride)],
            'waveform_step_seconds': stride / 20, 'peak': round(max(peak, default=0), 4),
            'average_rms': round(statistics.mean(energy), 4) if energy else 0,
            'silence': silence, 'beat_estimates': beats, 'bpm_estimate': bpm,
            'sampled_tone_energy': {str(hz): round(value, 2) for hz, value in zip((100, 500, 2000), bands)}}


def analyze(ffmpeg, ffprobe, source, mode, sensitivity, capture, check_cancel, progress, include_audio=True):
    metadata = probe(ffprobe, source, capture)
    height = min(mode.height, metadata['height'])
    width = min(metadata['width'], max(1, round(metadata['width'] * height / metadata['height'])))
    args = [ffmpeg, '-v', 'error', '-nostdin', '-threads', str(mode.threads),
            '-filter_threads', str(mode.threads), '-i', str(source), '-map', f"0:{metadata['video_index']}",
            '-vf', f'fps={mode.fps},scale={width}:{height}:flags=fast_bilinear',
            '-an', '-pix_fmt', 'rgb24', '-f', 'rawvideo', 'pipe:1']
    scenes, transitions = [], []
    total_colors, scene_colors, motions = Counter(), Counter(), Counter()
    total_brightness = total_contrast = total_saturation = total_black = total_white = 0.
    channel_totals = [0., 0., 0.]
    scene_start = 0.
    scene_strength = scene_confidence = scene_light = scene_contrast = 0.
    scene_frames = 0
    scene_motion_count = 0
    prior_features = prior_gray = None
    sampled = 0
    progress(5)

    def close_scene(end):
        scenes.append({'scene': len(scenes) + 1, 'start': scene_start, 'end': end,
                       'duration': round(end - scene_start, 4),
                       'camera_estimate': motions.most_common(1)[0][0] if motions else 'Unknown',
                       'motion_intensity': round(scene_strength / max(1, scene_motion_count), 2),
                       'motion_confidence': round(scene_confidence / max(1, scene_motion_count), 2),
                       'brightness': round(scene_light / max(1, scene_frames), 2),
                       'contrast': round(scene_contrast / max(1, scene_frames), 2),
                       'colors': palette(scene_colors, 5)})

    for index, frame in enumerate(stream_blocks(args, width * height * 3, check_cancel)):
        if len(frame) != width * height * 3:
            raise RuntimeError('Decoder returned an incomplete frame.')
        sampled += 1
        time = round(index / mode.fps, 4)
        stats = frame_features(frame)
        gray = thumbnail_gray(frame, width, height)
        if prior_features is not None:
            delta = sum(abs(stats['hist'][i] - prior_features['hist'][i]) for i in range(16)) / (2 * stats['count'])
            pixel_delta = sum(abs(a-b) for a, b in zip(gray, prior_gray)) / (255 * len(gray))
            score = .55 * delta + .45 * pixel_delta
            if score >= sensitivity and time - scene_start >= 1 / mode.fps:
                previous_light = prior_features['brightness']
                light = stats['brightness']
                if min(previous_light, light) < 20:
                    transition = 'To black' if light < previous_light else 'From black'
                elif max(previous_light, light) > 224:
                    transition = 'Flash-like'
                else:
                    transition = 'Hard cut candidate'
                close_scene(time)
                transitions.append({'time': time, 'type': transition, 'confidence': round(score, 3),
                                    'sampling_interval': 1 / mode.fps})
                scene_start = time
                scene_colors.clear()
                motions.clear()
                scene_strength = scene_confidence = scene_light = scene_contrast = 0.
                scene_motion_count = scene_frames = 0
            else:
                label, strength, confidence = motion(prior_gray, gray)
                motions[label] += 1
                scene_strength += strength
                scene_confidence += confidence
                scene_motion_count += 1
        scene_colors.update(stats['colors'])
        scene_frames += 1
        scene_light += stats['brightness']
        scene_contrast += stats['contrast']
        total_colors.update(stats['colors'])
        total_brightness += stats['brightness']
        total_contrast += stats['contrast']
        total_saturation += stats['saturation']
        total_black += stats['black_fraction']
        total_white += stats['white_fraction']
        for channel, value in enumerate(stats['channels']):
            channel_totals[channel] += value
        prior_features, prior_gray = stats, gray
        if index % mode.fps == 0 and metadata['duration']:
            progress(min(75, 5 + int(70 * time / metadata['duration'])))
    if not sampled:
        raise ValueError('No frames could be sampled.')
    close_scene(max(scene_start + .001, metadata['duration'] or sampled / mode.fps))
    progress(80)
    audio = audio_analysis(ffmpeg, source, mode, check_cancel) if include_audio and metadata['audio'] else None
    if audio:
        markers = audio['beat_estimates']
        for transition in transitions:
            index = bisect_left(markers, transition['time'])
            nearest = min(markers[max(0, index-1):index+1], key=lambda t: abs(t - transition['time']), default=None)
            transition['near_beat_seconds'] = nearest if nearest is not None and abs(nearest - transition['time']) <= .15 else None
    return {
        'metadata': metadata, 'sampling_fps': mode.fps, 'sampled_frames': sampled,
        'analysis_resolution': [width, height], 'scenes': scenes, 'transitions': transitions,
        'palette': palette(total_colors),
        'image_statistics': {
            'brightness': round(total_brightness / sampled, 2), 'contrast': round(total_contrast / sampled, 2),
            'saturation': round(total_saturation / sampled, 3),
            'shadows_near_clip': round(total_black / sampled, 3),
            'highlights_near_clip': round(total_white / sampled, 3),
            'rgb_means': [round(total / sampled, 2) for total in channel_totals],
        },
        'audio_analysis': audio,
        'limitations': 'Scene, motion and beat data are estimates from sampled media. Motion may originate from moving subjects.',
    }


def save_analysis(directory, report, outputs, project=None):
    directory.mkdir(parents=True, exist_ok=True)
    if 'json' in outputs or project is None:
        yield json_file(directory / 'analysis.json', report)
    if 'tables' in outputs:
        scenes = report['scenes']
        yield csv_file(directory / 'scenes.csv', ['scene', 'start', 'end', 'duration', 'camera_estimate',
                                                  'motion_intensity', 'motion_confidence'], scenes)
        yield json_file(directory / 'camera_motion.json', [
            {key: scene[key] for key in ('scene', 'camera_estimate', 'motion_intensity', 'motion_confidence')}
            for scene in scenes])
        yield json_file(directory / 'transitions.json', report['transitions'])
        palette_folder = project / 'Color_Palettes' if project else directory
        palette_folder.mkdir(exist_ok=True)
        yield json_file(palette_folder / 'color_palette.json', {'overall': report['palette'],
                        'scenes': [scene['colors'] for scene in scenes]})
        if report['audio_analysis']:
            audio_folder = project / 'Audio_Analysis' if project else directory
            audio_folder.mkdir(exist_ok=True)
            yield json_file(audio_folder / 'audio_analysis.json', report['audio_analysis'])
            yield csv_file(audio_folder / 'beat_markers.csv', ['seconds'], (
                {'seconds': beat} for beat in report['audio_analysis']['beat_estimates']))
    if 'html' in outputs:
        target = directory / 'analysis_report.html'
        escaped = html.escape(json.dumps(report, ensure_ascii=False, indent=2))
        target.write_text(f'<!doctype html><meta charset="utf-8"><title>Video analysis</title>'
                          f'<h1>Video analysis</h1><pre>{escaped}</pre>', encoding='utf-8')
        yield target
