# SPDX-License-Identifier: GPL-3.0-or-later

"""Editable text captions and ASS-based animations rendered by FFmpeg/libass."""
from dataclasses import dataclass, replace
import re


PRESETS = ('Word highlighting', 'Karaoke highlighting', 'Pop-up', 'Bounce', 'Fade in and out',
           'Slide up', 'Slide down', 'Typewriter', 'Scale reveal', 'Cinematic text',
           'Bold creator captions', 'Podcast captions', 'Luxury typography', 'Single-word emphasis',
           'Staggered text reveal', 'Letter-by-letter animation', 'News-style captions',
           'Minimal captions', 'Commercial captions', 'Masked text reveal')


@dataclass(frozen=True)
class Caption:
    start: float
    end: float
    text: str


def seconds(value):
    parts = value.replace(',', '.').strip().split(':')
    if len(parts) not in (2, 3):
        raise ValueError(f'Invalid subtitle time {value}.')
    return sum(float(part) * 60**i for i, part in enumerate(reversed(parts)))


def parse_captions(text):
    text = text.lstrip('\ufeff').replace('\r\n', '\n').strip()
    if re.search(r'^Dialogue:', text, re.M):
        entries = []
        keys = ['layer', 'start', 'end', 'style', 'name', 'marginl', 'marginr', 'marginv', 'effect', 'text']
        events = False
        for line in text.splitlines():
            if line.startswith('['):
                events = line.lower() == '[events]'
            if events and line.startswith('Format:'):
                keys = [key.strip().lower() for key in line.split(':', 1)[1].split(',')]
            if line.startswith('Dialogue:'):
                data = dict(zip(keys, line.split(':', 1)[1].strip().split(',', len(keys) - 1)))
                body = re.sub(r'\{[^}]*\}', '', data['text']).replace(r'\N', '\n').replace(r'\n', '\n')
                entries.append(Caption(seconds(data['start']), seconds(data['end']), body))
    elif '-->' in text:
        entries = []
        for block in re.split(r'\n\s*\n', text):
            lines = block.splitlines()
            for index, line in enumerate(lines):
                if '-->' in line:
                    start, end = (part.strip().split()[0] for part in line.split('-->', 1))
                    body = '\n'.join(lines[index + 1:]).strip()
                    if body:
                        entries.append(Caption(seconds(start), seconds(end), body))
                    break
    else:
        entries = [Caption(i * 3, (i + 1) * 3, line)
                   for i, line in enumerate(line.strip() for line in text.splitlines() if line.strip())]
    if any(c.start < 0 or c.end <= c.start for c in entries):
        raise ValueError('Each caption needs an end time after its start time.')
    return entries


def timestamp(time, sep=',', digits=3):
    scale = 10**digits
    units = max(0, round(time * scale))
    minutes, rest = divmod(units, 60 * scale)
    hours, minutes = divmod(minutes, 60)
    second, frac = divmod(rest, scale)
    return f'{hours:02}:{minutes:02}:{second:02}{sep}{frac:0{digits}}'


def subtitle_text(entries, kind='srt'):
    separator = '.' if kind == 'vtt' else ','
    body = '\n\n'.join(f'{i}\n{timestamp(c.start, separator)} --> {timestamp(c.end, separator)}\n{c.text}'
                       for i, c in enumerate(entries, 1))
    return ('WEBVTT\n\n' if kind == 'vtt' else '') + body + '\n'


def word_steps(caption):
    words = caption.text.split()
    total = max(1, sum(map(len, words)))
    elapsed = caption.start
    for word in words:
        stop = elapsed + (caption.end - caption.start) * len(word) / total
        yield word, elapsed, stop
        elapsed = stop


def ass_color(hex_color, opacity=100):
    color = hex_color.strip().lstrip('#')
    if not re.fullmatch(r'[0-9a-fA-F]{6}', color):
        raise ValueError('Use a six-digit HEX color, such as #FFFFFF.')
    alpha = round((100 - opacity) * 255 / 100)
    return f'&H{alpha:02X}{color[4:6]}{color[2:4]}{color[:2]}'.upper()


def safe_ass(text):
    return text.replace('\\', '＼').replace('{', '｛').replace('}', '｝').replace('\n', r'\N')


def ass_script(entries, options, width=1280, height=720):
    preset = options['preset']
    font = options['font'].replace(',', ' ').replace('\n', ' ')
    primary = ass_color(options['text'], options['opacity'])
    highlight = ass_color(options['highlight'], options['opacity'])
    background = ass_color(options['background'], 65)
    margin = options['margin']
    alignment = options['alignment']
    bold = -1 if preset in ('Bold creator captions', 'News-style captions', 'Commercial captions') else 0
    spacing = 2 if preset in ('Cinematic text', 'Luxury typography') else 0
    boxed = 3 if preset in ('Podcast captions', 'News-style captions', 'Commercial captions') else 1
    header = (
        f'[Script Info]\nScriptType: v4.00+\nPlayResX: {width}\nPlayResY: {height}\n'
        'WrapStyle: 0\nScaledBorderAndShadow: yes\n\n[V4+ Styles]\n'
        'Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, '
        'Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, '
        'Alignment, MarginL, MarginR, MarginV, Encoding\n'
        f"Style: Caption,{font},{options['size']},{primary},{highlight},{background},{background},"
        f"{bold},0,0,0,100,100,{spacing},0,{boxed},{options['stroke']},{options['shadow']},"
        f'{alignment},{margin},{margin},{margin},1\n\n'
        '[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n'
    )
    output = []

    def event(start, end, body):
        if end - start >= .01:
            output.append(f'Dialogue: 0,{timestamp(start,".",2)},{timestamp(end,".",2)},Caption,,0,0,0,,{body}')

    for caption in entries:
        span = caption.end - caption.start
        duration = max(1, round(min(span / 2, options['duration'] / options['speed']) * 1000))
        lines = []
        for line in caption.text.splitlines():
            words = line.split()
            limit = options['words']
            lines.extend(' '.join(words[i:i + limit]) for i in range(0, len(words), limit))
        if not lines:
            continue
        text = safe_ass('\n'.join(lines))
        body = text
        if preset == 'Karaoke highlighting':
            body = ' '.join(r'{\kf%d}%s' % (max(1, round((end - start) * 100)), safe_ass(word))
                            for word, start, end in word_steps(caption))
            body = r'{\1c%s\2c%s}' % (highlight, primary) + body
        elif preset in ('Word highlighting', 'Single-word emphasis', 'Staggered text reveal'):
            steps = list(word_steps(caption))
            all_words = [safe_ass(step[0]) for step in steps]
            for i, (word, start, end) in enumerate(steps):
                if preset == 'Single-word emphasis':
                    visible = r'{\c%s\b1}%s' % (highlight, safe_ass(word))
                elif preset == 'Staggered text reveal':
                    visible = ' '.join(all_words[:i + 1])
                else:
                    visible = ' '.join(value if index != i else r'{\c%s}%s{\r}' % (highlight, value)
                                       for index, value in enumerate(all_words))
                event(start, end, visible)
            continue
        elif preset in ('Typewriter', 'Letter-by-letter animation'):
            # Keep combining marks and viramas attached instead of rendering broken glyphs.
            import unicodedata
            glyphs = []
            for character in caption.text:
                if glyphs and (unicodedata.category(character).startswith('M')
                               or glyphs[-1].endswith(('्', '\u200d', '\u200c'))
                               or character in ('\u200d', '\u200c')):
                    glyphs[-1] += character
                else:
                    glyphs.append(character)
            steps = min(len(glyphs), max(1, round(span * 40)))
            reveal = min(span, duration / 1000 * (2 if preset == 'Typewriter' else 1))
            for i in range(steps):
                start = caption.start + i * reveal / steps
                end = caption.end if i == steps - 1 else caption.start + (i + 1) * reveal / steps
                visible = safe_ass(''.join(glyphs[:round((i + 1) * len(glyphs) / steps)]))
                event(start, end, visible)
            continue
        elif preset in ('Slide up', 'Slide down'):
            x = width // 2 if alignment % 3 == 2 else margin if alignment % 3 == 1 else width - margin
            y = height - margin if alignment < 4 else height // 2 if alignment < 7 else margin
            offset = options['size'] if preset == 'Slide up' else -options['size']
            body = r'{\move(%d,%d,%d,%d,0,%d)}%s' % (x, y + offset, x, y, duration, text)
        elif preset in ('Pop-up', 'Bounce', 'Scale reveal'):
            initial, overshoot = {'Pop-up': (76, 107), 'Bounce': (75, 116), 'Scale reveal': (45, 100)}[preset]
            body = r'{\fscx%d\fscy%d\t(0,%d,0.65,\fscx%d\fscy%d)\t(%d,%d,\fscx100\fscy100)}%s' % (
                initial, initial, duration, overshoot, overshoot, duration, duration * 2, text)
        elif preset == 'Masked text reveal':
            body = r'{\clip(0,0,1,%d)\t(0,%d,\clip(0,0,%d,%d))}%s' % (height, duration, width, height, text)
        elif preset in ('Fade in and out', 'Cinematic text', 'Luxury typography', 'Podcast captions'):
            body = r'{\fad(%d,%d)}%s' % (duration, duration, text)
        event(caption.start, caption.end, body)
    return header + '\n'.join(output) + '\n'
