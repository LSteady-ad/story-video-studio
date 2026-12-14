# -*- coding: utf-8 -*-
"""按每段配音的实际发音时长生成 ASS 字幕并烧录。字幕关闭时直接退出。"""
import sys, json, re, subprocess
from pathlib import Path
from api_client import load_config


def ffmpeg():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def duration(path):
    r = subprocess.run([ffmpeg(), '-i', str(path)], capture_output=True, text=True)
    m = re.search(r'Duration: (\d+):(\d+):(\d+\.\d+)', r.stderr)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0


def a_time(t):
    t = float(t)
    h = int(t // 3600)
    m = int(t % 3600 // 60)
    s = t % 60
    return '%d:%02d:%05.2f' % (h, m, s)


def main():
    if len(sys.argv) < 2:
        print('用法: python gen_subtitles.py <项目目录>')
        sys.exit(1)
    root = Path(sys.argv[1]).resolve()
    cfg = load_config(root)
    if not cfg.get('subtitle', True):
        print('config.subtitle=false，跳过字幕')
        return
    sb = json.loads((root / 'storyboard.json').read_text(encoding='utf-8'))
    shots = sb['shots']
    seg = cfg.get('segment_seconds', 4.0)
    ff = ffmpeg()
    W, H = (1280, 720) if cfg.get('ratio_visual', '16:9') == '16:9' else (720, 1280)

    lines = []
    for i, s in enumerate(shots):
        text = s.get('narration', '').strip()
        if not text:
            continue
        mp3 = root / 'audio' / ('%02d_%s.mp3' % (i, s['name']))
        d = duration(mp3) if mp3.exists() else seg - 0.5
        start = i * seg + 0.05
        end = min(i * seg + d + 0.15, (i + 1) * seg - 0.05)
        lines.append((start, end, text))

    ass = """[Script Info]
ScriptType: v4.00+
PlayResX: %d
PlayResY: %d
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Microsoft YaHei,34,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,2,2,2,40,40,20,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" % (W, H)
    for st, en, text in lines:
        ass += 'Dialogue: 0,%s,%s,Default,,0,0,0,,%s\n' % (a_time(st), a_time(en), text)
    ass_path = root / 'subtitles' / 'zh.ass'
    ass_path.parent.mkdir(exist_ok=True)
    ass_path.write_text(ass, encoding='utf-8-sig')
    print('字幕已生成:', ass_path, len(lines), '条', flush=True)

    src = root / 'output' / ('02_配音版.mp4' if cfg.get('narration', True) else '00_纯视频.mp4')
    if not src.exists():
        print('找不到待烧录视频:', src)
        return
    vf = "ass='%s'" % ass_path.as_posix().replace(':', '\\:')
    out = root / 'output' / '03_字幕版.mp4'
    subprocess.run([ff, '-y', '-i', str(src), '-vf', vf,
                    '-c:v', 'libx264', '-crf', '19', '-pix_fmt', 'yuv420p',
                    '-c:a', 'copy', str(out)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print('字幕版:', out, flush=True)


if __name__ == '__main__':
    main()
