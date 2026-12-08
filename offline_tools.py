# SPDX-License-Identifier: GPL-3.0-or-later

"""FFmpeg filters and lightweight reference project exports."""
from pathlib import Path
from tempfile import TemporaryDirectory
import html
import shutil

from PySide6.QtCore import Qt, QRect, QSize
from PySide6.QtGui import QColor, QImage, QPainter, QPdfWriter

# Contrast, saturation, brightness, warmth, gamma.
GRADES = {
    'Natural': (1, 1, 0, 0, 1), 'Cinematic': (1.12, .83, -.025, -.08, .94),
    'Teal and Orange': (1.14, 1.16, -.015, .15, .95),
    'Luxury Gold': (1.13, .86, -.03, .17, 1), 'Luxury Dark': (1.23, .72, -.09, .025, .89),
    'Vintage Film': (.91, .72, .04, .11, 1.04), 'Retro': (1.08, 1.26, .018, .095, .96),
    'Commercial': (1.12, 1.15, .018, .025, 1.06),
    'Product Photography': (1.08, 1.02, .055, 0, 1.07),
    'Food Commercial': (1.13, 1.27, .02, .09, 1.04),
    'Automotive': (1.27, .75, -.018, -.075, .96),
    'Wedding Cinematic': (1.04, .84, .038, .09, 1.09),
    'Warm Wedding': (1.02, .96, .045, .16, 1.10), 'Cool Wedding': (1, .91, .055, -.11, 1.07),
    'Documentary': (1.05, .92, 0, 0, 1.01), 'Black and White': (1.12, 0, 0, 0, 1),
    'High Contrast': (1.31, 1.05, 0, 0, 1), 'Matte Film': (.83, .84, .035, .04, 1.04),
    'Dark and Moody': (1.17, .72, -.12, -.045, .90),
    'Golden Hour': (1.06, 1.14, .023, .18, 1.11),
    'Sunset': (1.15, 1.25, -.035, .2, 1.02), 'Cool Blue': (1.07, .97, -.01, -.18, 1.03),
    'Warm Amber': (1.07, 1.07, .008, .13, 1.03), 'Pastel': (.91, .71, .06, .03, 1.13),
    'Clean Studio': (1.07, .99, .036, -.02, 1.07),
}


def number(value, low, high):
    return round(min(high, max(low, value)), 5)


def grade_filters(settings, stats=None, reference=None, lut_file=None):
    contrast, saturation, light, warmth, gamma = GRADES[settings['preset']]
    contrast *= settings['contrast']
    saturation *= settings['saturation']
    gamma *= settings['gamma']
    light += settings['brightness'] + .12 * settings['exposure']
    warmth += settings['temperature']
    green = settings['tint']
    if stats:
        contrast *= number(54 / max(15, stats['contrast']), .82, 1.24)
        light += number((120 - stats['brightness']) / 255, -.18, .18)
        red, middle, blue = stats['rgb_means']
        warmth += number((blue - red) / 510, -.10, .10)
        green += number(((red + blue) / 2 - middle) / 510, -.10, .10)
        if reference:
            light += number((reference['brightness'] - stats['brightness']) / 255, -.22, .22)
            saturation *= number(reference['saturation'] / max(.04, stats['saturation']), .65, 1.45)
            ref_red, _, ref_blue = reference['rgb_means']
            warmth += number(((ref_red - ref_blue) - (red - blue)) / 510, -.18, .18)
    contrast *= 1 - settings['fade']
    light += settings['fade'] * .15
    interval = ''
    if settings['range_end'] > settings['range_start']:
        interval = f":enable='between(t,{settings['range_start']},{settings['range_end']})'"
    filters = [
        f'eq=brightness={number(light,-1,1)}:contrast={number(contrast,0,3)}:'
        f'saturation={number(saturation,0,3)}:gamma={number(gamma,.1,3)}{interval}',
        f'colorbalance=rm={number(warmth,-1,1)}:bm={number(-warmth,-1,1)}:'
        f'gm={number(green,-1,1)}{interval}',
    ]
    if any(settings[k] for k in ('highlights', 'shadows', 'whites', 'blacks')):
        points = [number(settings['blacks'] * .15, 0, .19),
                  number(.25 + settings['shadows'] * .16, .20, .47),
                  number(.75 + settings['highlights'] * .16, .53, .79),
                  number(1 + settings['whites'] * .15, .80, 1)]
        filters.append("curves=all='0/%s .25/%s .75/%s 1/%s'" % tuple(points) + interval)
    if settings['sharpness']:
        filters.append(f"unsharp=5:5:{settings['sharpness']}{interval}")
    if settings['vignette']:
        filters.append(f"vignette=angle={settings['vignette']}{interval}")
    if settings['grain']:
        filters.append(f"noise=alls={int(settings['grain'])}:allf=t+u{interval}")
    if lut_file and settings['lut_intensity']:
        # A relative path in the subprocess working directory avoids filter escaping issues.
        mix = settings['lut_intensity']
        return (','.join(filters) + ',format=gbrp,split[base][copy];'
                f"[copy]lut3d=file='{lut_file}'[lut];[base][lut]blend=all_mode=normal:all_opacity={mix}{interval}")
    return ','.join(filters)


def export_cube(ffmpeg, target, settings, capture):
    size = 17
    values = [round(255 * index / (size - 1)) for index in range(size)]
    data = bytes(channel for blue in values for green in values for red in values
                 for channel in (red, green, blue))
    settings = {**settings, **dict.fromkeys(
        ('vignette', 'grain', 'sharpness', 'range_start', 'range_end'), 0)}
    with TemporaryDirectory() as directory:
        source = Path(directory) / 'cube.rgb'
        source.write_bytes(data)
        result = capture([ffmpeg, '-v', 'error', '-nostdin', '-filter_threads', '1', '-f', 'rawvideo',
                          '-pixel_format', 'rgb24', '-video_size', f'{size**2}x{size}', '-i', str(source),
                          '-vf', 'scale=in_range=full:out_range=full,format=yuv444p,' + grade_filters(settings),
                          '-frames:v', '1', '-threads', '1', '-pix_fmt', 'rgb24', '-f', 'rawvideo', 'pipe:1'])
    if len(result) != len(data):
        raise RuntimeError('Could not sample a complete color cube.')
    rows = zip(result[::3], result[1::3], result[2::3])
    target.write_text(f'TITLE "Catpops grade, sampled in 8-bit RGB"\nLUT_3D_SIZE {size}\n' +
                      ''.join(f'{r/255:.6f} {g/255:.6f} {b/255:.6f}\n' for r, g, b in rows), encoding='ascii')
    return target


def encode_video(ffmpeg, source, target, video_filter, threads, command, cwd=None):
    args = [ffmpeg, '-v', 'error', '-nostdin', '-n', '-threads', str(threads),
            '-filter_threads', str(threads), '-filter_complex_threads', str(threads),
            '-i', str(source.resolve())]
    if ';' in video_filter:
        args.extend(('-filter_complex', f'[0:v:0]{video_filter}[graded]', '-map', '[graded]'))
    else:
        args.extend(('-map', '0:v:0', '-vf', video_filter))
    args.extend(('-map', '0:a:0?', '-c:v', 'libx264', '-threads', str(threads),
                 '-preset', 'veryfast', '-crf', '19', '-pix_fmt', 'yuv420p',
                 '-c:a', 'aac', '-movflags', '+faststart', str(target.resolve())))
    command(args, cwd=cwd)


def extract_frame(ffmpeg, source, seconds, destination, command, small=False):
    args = [ffmpeg, '-v', 'error', '-nostdin', '-n', '-ss', f'{max(0, seconds):.5f}',
            '-i', str(source), '-map', '0:v:0', '-frames:v', '1']
    if small:
        args.extend(('-vf', 'scale=512:-2:flags=fast_bilinear'))
    args.extend(('-threads', '1', str(destination)))
    command(args)
    if not destination.is_file():
        raise RuntimeError(f'No frame at {seconds:.3f} s.')
    return destination


def clip_scene(ffmpeg, source, scene, destination, threads, command):
    command([ffmpeg, '-v', 'error', '-nostdin', '-n', '-ss', str(scene['start']),
             '-i', str(source), '-t', str(scene['duration']), '-map', '0:v:0', '-map', '0:a:0?',
             '-c:v', 'libx264', '-threads', str(threads), '-preset', 'veryfast', '-crf', '20',
             '-c:a', 'aac', str(destination)])
    return destination


def storyboard(ffmpeg, source, frames, grid, label, extension, target, command, check_cancel):
    rows, columns = grid
    width, height = columns * 320, rows * (203 if label else 180)
    pages = [frames[i:i + rows * columns] for i in range(0, len(frames), rows * columns)]
    if extension == 'html':
        assets = target.with_name(target.stem + '_frames')
        assets.mkdir()
        fragments = []
        for index, (seconds, caption) in enumerate(frames):
            check_cancel()
            image = extract_frame(ffmpeg, source, seconds, assets / f'{index+1:04}.jpg', command, small=True)
            figure_text = f'<figcaption>{html.escape(caption)}</figcaption>' if label else ''
            fragments.append(f'<figure><img src="{html.escape(assets.name)}/{image.name}" alt="">{figure_text}</figure>')
        target.write_text('<!doctype html><meta charset="utf-8"><title>Storyboard</title>'
                          f'<style>main{{display:grid;grid-template-columns:repeat({columns},1fr)}}'
                          'figure{margin:6px}img{width:100%}</style><main>' + ''.join(fragments) + '</main>',
                          encoding='utf-8')
        yield target
        return
    pdf = QPdfWriter(str(target)) if extension == 'pdf' else None
    pdf_painter = QPainter(pdf) if pdf else None
    try:
        with TemporaryDirectory(dir=target.parent) as temporary:
            for page, items in enumerate(pages):
                canvas = QImage(width, height, QImage.Format.Format_RGB32)
                canvas.fill(QColor('#182024'))
                painter = QPainter(canvas)
                try:
                    painter.setPen(QColor('#ffffff'))
                    for position, (seconds, caption) in enumerate(items):
                        check_cancel()
                        frame = extract_frame(ffmpeg, source, seconds, Path(temporary) / 'frame.jpg', command, small=True)
                        image = QImage(str(frame)).scaled(QSize(316, 176), Qt.AspectRatioMode.KeepAspectRatio,
                                                          Qt.TransformationMode.SmoothTransformation)
                        frame.unlink()
                        x, y = position % columns * 320, position // columns * (203 if label else 180)
                        painter.drawImage(x + (320 - image.width()) // 2, y + (180 - image.height()) // 2, image)
                        if label:
                            painter.drawText(QRect(x + 8, y + 180, 304, 21), Qt.AlignmentFlag.AlignLeft, caption[:55])
                finally:
                    painter.end()
                if pdf:
                    if page:
                        pdf.newPage()
                    size = QSize(pdf.width(), pdf.height())
                    scaled = QSize(canvas.size())
                    scaled.scale(size, Qt.AspectRatioMode.KeepAspectRatio)
                    pdf_painter.drawImage(QRect(0, 0, scaled.width(), scaled.height()), canvas)
                else:
                    output = target if len(pages) == 1 else target.with_name(f'{target.stem}_{page+1}{target.suffix}')
                    if not canvas.save(str(output)):
                        raise RuntimeError(f'Could not save {output.name}.')
                    yield output
    finally:
        if pdf_painter:
            pdf_painter.end()
    if pdf:
        yield target


PROMPT_FORMATS = {
    'General': 'Create an original shot using the following brief.',
    'Gemini / Veo': 'Generate an original Veo video shot. Follow the camera and look notes where appropriate.',
    'Seedance': 'Generate a single original Seedance clip. Keep the subject and composition consistent through the shot.',
    'Kling': 'Generate an original Kling clip. Follow the subject motion and camera directions separately.',
    'Runway': 'Generate a single original Runway shot using the stated subject action and camera motion.',
}


def prompts(report, platform, notes):
    transitions = {round(t['time'], 3): t['type'] for t in report['transitions']}
    result = []
    for scene in report['scenes']:
        camera = scene['camera_estimate']
        palette = ', '.join(c['hex'] for c in scene['colors'])
        transition = transitions.get(round(scene['start'], 3), 'Unspecified')
        stats = report['image_statistics']
        lines = [PROMPT_FORMATS[platform], f"Duration: {scene['duration']:.2f}s. Aspect ratio: {report['metadata']['aspect_ratio']}.",
                 f"Reference camera estimate: {camera}. Motion intensity: {scene['motion_intensity']:.2f}.",
                 f"Reference palette: {palette}. Brightness and contrast: {scene.get('brightness', stats['brightness']):.1f} / "
                 f"{scene.get('contrast', stats['contrast']):.1f}.",
                 f"Entry transition estimate: {transition}.",
                 f"Reference timestamps: first {scene['start']:.3f}s, last near {scene['end']:.3f}s."]
        lines.extend(f'{key}: {text.strip()}' for key, text in notes.items() if text.strip())
        result.append({'scene': scene['scene'], 'prompt': '\n'.join(lines)})
    return result
