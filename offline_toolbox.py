# SPDX-License-Identifier: GPL-3.0-or-later

"""Additional batch and streaming FFmpeg tools."""
import json
import math
import re
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from offline_analysis import probe
from offline_tools import encode_video

GROUP_TOOLS = {'Merge videos', 'Merge audio', 'Image sequence to video', 'Copy files with numbered names'}


def join_parts(common, parts, root, target, command):
    if not parts:
        raise RuntimeError('No clips were produced.')
    playlist = root / 'concat.txt'
    playlist.write_text(''.join(f"file '{part}'\n" for part in parts), encoding='ascii')
    staged = root / target.name
    command([*common, '-f', 'concat', '-safe', '1', '-i', str(playlist), '-c', 'copy', str(staged)])
    staged.rename(target)


def toolbox(studio, ffmpeg, source, out, options, mode):
    tool = options['tool']
    threads = str(mode.threads)
    common = [ffmpeg, '-v', 'error', '-nostdin', '-n', '-threads', threads,
              '-filter_threads', threads, '-filter_complex_threads', threads]
    command = studio.command
    report = studio.report_output
    unique = studio.unique
    name = source.stem
    if tool == 'Black / freeze / blur diagnostics':
        logs = studio.capture([ffmpeg, '-v', 'info', '-nostdin', '-threads', threads, '-i', str(source),
                               '-an', '-vf', 'scale=320:-2,blackdetect=d=0.1,freezedetect=n=-50dB:d=0.5,blurdetect',
                               '-f', 'null', '-'], diagnostic=True).decode(errors='replace')
        selected = [line for line in logs.splitlines() if any(token in line for token in (
            'black_start:', 'freeze_start:', 'freeze_end:', 'blur mean:'))]
        target = unique(out / f'{name}_diagnostics.txt')
        target.write_text('Frame diagnostics (downscaled)\n' + '\n'.join(selected) + '\n', encoding='utf-8')
        report(target)
        return
    if tool == 'Metadata viewer':
        data = studio.capture([studio.ffprobe(), '-v', 'error', '-show_streams', '-show_format',
                               '-of', 'json', str(source)])
        target = unique(out / f'{name}_metadata.json')
        target.write_bytes(data)
        report(target)
        return
    if tool in ('Export image sequence', 'Split video into equal clips'):
        folder = unique(out / f'{name}_{"frames" if tool.startswith("Export") else "clips"}')
        with TemporaryDirectory(dir=out) as temporary:
            staged = Path(temporary) / 'results'
            staged.mkdir()
            if tool.startswith('Export'):
                command([*common, '-i', str(source), '-map', '0:v:0', '-fps_mode', 'passthrough',
                         '-threads', '1', str(staged / 'frame_%07d.png')])
            else:
                segment = options['seconds']
                command([*common, '-i', str(source), '-map', '0:v:0', '-map', '0:a:0?',
                         '-c:v', 'libx264', '-threads', threads, '-preset', 'veryfast', '-c:a', 'aac',
                         '-force_key_frames', f'expr:gte(t,n_forced*{segment})',
                         '-f', 'segment', '-segment_time', str(segment), '-reset_timestamps', '1',
                         str(staged / 'clip_%04d.mp4')])
            staged.rename(folder)
        report(folder)
        return
    if tool in GROUP_TOOLS:
        sources = options['inputs']
        if len(sources) < 2:
            raise ValueError('Queue two or more files in the order you want them processed.')
        if tool == 'Copy files with numbered names':
            folder = unique(out / 'Numbered copies')
            folder.mkdir()
            for index, path in enumerate(sources, 1):
                studio.check_cancel()
                shutil.copy2(path, folder / f'{index:04}_{path.name}')
            report(folder)
            return
        audio = tool == 'Merge audio'
        stills = tool == 'Image sequence to video'
        target = unique(out / f'{name}_{"sequence" if stills else "merged"}.{"wav" if audio else "mp4"}')
        normalized_video = ['-vf', 'scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1',
                            '-r', '24', '-c:v', 'libx264', '-preset', 'veryfast', '-threads', threads, '-pix_fmt', 'yuv420p']
        with TemporaryDirectory(dir=out) as temporary:
            root = Path(temporary)
            parts = []
            for index, path in enumerate(sources):
                studio.check_cancel()
                part = root / f'part{index:04}.{"wav" if audio else "mp4"}'
                parts.append(part.name)
                if audio:
                    command([*common, '-i', str(path), '-map', '0:a:0', '-ar', '48000', '-ac', '2',
                             '-c:a', 'pcm_s16le', str(part)])
                elif stills:
                    command([*common, '-loop', '1', '-framerate', '24', '-i', str(path), '-t', str(options['seconds']),
                             '-an', *normalized_video, str(part)])
                else:
                    info = probe(studio.ffprobe(), path, studio.capture)
                    extra = [] if info['audio'] else ['-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo']
                    command([*common, '-i', str(path), *extra, '-map', '0:v:0',
                             '-map', '0:a:0' if info['audio'] else '1:a:0', '-shortest', *normalized_video,
                             '-c:a', 'aac', '-ar', '48000', '-ac', '2', str(part)])
            join_parts(common, parts, root, target, command)
        report(target)
        return
    if tool == 'Reverse video':
        meta = probe(studio.ffprobe(), source, studio.capture)
        if not meta['duration']:
            raise ValueError('A known video duration is required for bounded-memory reverse.')
        frame_bytes = meta['width'] * meta['height'] * 4
        window = min(3., max(1, (70 * 1024**2) // frame_bytes) / (meta['fps'] or 25))
        target = unique(out / f'{name}_reverse.mp4')
        with TemporaryDirectory(dir=out) as directory:
            root = Path(directory)
            parts = []
            for index in reversed(range(math.ceil(meta['duration'] / window))):
                studio.check_cancel()
                start = index * window
                part = root / f'part{index:06}.mp4'
                command([*common, '-ss', f'{start:.8f}', '-t', f'{min(window, meta["duration"] - start):.8f}',
                         '-i', str(source), '-map', '0:v:0', '-map', '0:a:0?',
                         '-vf', 'reverse', '-af', 'areverse', '-c:v', 'libx264', '-preset', 'veryfast',
                         '-threads', threads, '-pix_fmt', 'yuv420p', '-c:a', 'aac', str(part)])
                if part.stat().st_size > 1024:
                    parts.append(part.name)
            join_parts(common, parts, root, target, command)
        report(target)
        return

    video_codec = ['-c:v', 'libx264', '-threads', threads, '-preset', 'veryfast', '-pix_fmt', 'yuv420p', '-c:a', 'aac']
    extension = 'mp4'
    if tool == 'Social resize':
        w, h = options['width'], options['height']
        color = options['background'].strip().lstrip('#')
        if not re.fullmatch(r'[0-9A-Fa-f]{6}', color):
            raise ValueError('Enter a six-digit background color.')
        if options['framing'] == 'Fill / crop':
            filters = f'scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1'
        elif options['framing'] == 'Fit on blurred background':
            filters = (f'split[bg][fg];[bg]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},'
                       f'boxblur=20:4[base];[fg]scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2'
                       '[fit];[base][fit]overlay=(W-w)/2:(H-h)/2,setsar=1')
        else:
            filters = (f'scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,'
                       f'pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=0x{color},setsar=1')
        target = unique(out / f'{name}_{w}x{h}.mp4')
        with TemporaryDirectory(dir=out) as temporary:
            staged = Path(temporary) / target.name
            encode_video(ffmpeg, source, staged, filters, mode.threads, command)
            staged.rename(target)
        report(target)
        return
    if tool == 'Speed change':
        speed = options['speed']
        args = ['-vf', f'setpts=PTS/{speed}', '-af', f'atempo={speed}', *video_codec]
    elif tool == 'Strip metadata':
        extension = source.suffix.lstrip('.')
        args = ['-map', '0', '-map_metadata', '-1', '-map_chapters', '-1', '-c', 'copy']
    elif tool in ('Silence removal', 'Audio equalizer', 'Audio fades'):
        extension = 'wav'
        filters = {
            'Silence removal': 'silenceremove=start_periods=1:start_duration=0.2:start_threshold=-45dB:stop_periods=-1:stop_duration=0.35:stop_threshold=-45dB',
            'Audio equalizer': f"equalizer=f=120:t=q:w=1:g={options['amount']}",
        }
        if tool == 'Audio fades':
            info = json.loads(studio.capture([studio.ffprobe(), '-v', 'error', '-show_format', '-of', 'json', str(source)]))
            length = float(info['format']['duration'])
            seconds = min(1, length / 2)
            filters[tool] = f'afade=t=in:d={seconds},afade=t=out:st={max(0,length-seconds)}:d={seconds}'
        args = ['-vn', '-af', filters[tool], '-c:a', 'pcm_s16le']
    elif tool == 'GIF to video':
        args = ['-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2', *video_codec]
    else:
        raise ValueError(f'Unsupported toolbox operation: {tool}')
    suffix = re.sub('[^a-z0-9]+', '_', tool.lower()).strip('_')
    target = unique(out / f'{name}_{suffix}.{extension}')
    with TemporaryDirectory(dir=out) as root:
        staged = Path(root) / target.name
        command([*common, '-i', str(source), *args, str(staged)])
        staged.rename(target)
    report(target)
