# -*- coding: utf-8 -*-
"""从成片挑高潮镜做 30—60 秒宣传片：抽段 -> 语音 -> 字幕 -> 混音 -> 片尾卡 -> 成片。"""
import sys, json, subprocess
from pathlib import Path
from api_client import load_config, generate_speech


def ffmpeg():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def main():
    if len(sys.argv) < 2:
        print('用法: python make_promo.py <项目目录>')
        sys.exit(1)
    root = Path(sys.argv[1]).resolve()
    cfg = load_config(root)
    if not cfg.get('promo', True):
        print('config.promo=false，跳过宣传片')
        return
    sb = json.loads((root / 'storyboard.json').read_text(encoding='utf-8'))
    shots = sb['shots']
    # 取用户勾选的高潮镜，没勾就均匀取 8 镜
    picks = cfg.get('promo_shots') or []
    if not picks:
        step = max(1, len(shots) // 8)
        picks = [shots[i]['name'] for i in range(0, len(shots), step)][:8]
    chosen = [s for s in shots if s['name'] in picks]
    ff = ffmpeg()
    seg = cfg.get('segment_seconds', 4.0)
    temp = root / 'output' / '_promo_tmp'
    temp.mkdir(exist_ok=True)

    # 1) 剪出高潮段
    parts = []
    for i, s in enumerate(chosen):
        src = root / 'clips' / (s['name'] + '.mp4')
        if not src.exists():
            continue
        out = temp / ('p%02d.mp4' % i)
        subprocess.run([ff, '-y', '-i', str(src), '-c', 'copy', str(out)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        parts.append((out, s))
    if not parts:
        print('没有可用的高潮段')
        return

    # 2) 片尾卡
    tail_sec = cfg.get('promo_tail_seconds', 2.5)
    W, H = (1280, 720)
    tail = temp / 'tail.mp4'
    subprocess.run([ff, '-y', '-f', 'lavfi', '-i',
                    'color=c=0x1a1814:s=%dx%d:d=%.2f:r=24' % (W, H, tail_sec),
                    '-c:v', 'libx264', '-crf', '20', '-pix_fmt', 'yuv420p', str(tail)],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    clips = [p for p, _ in parts] + [tail]
    lst = temp / '_clips.txt'
    lst.write_text('\n'.join("file '%s'" % p.as_posix() for p in clips), encoding='utf-8')
    merged = temp / 'merged.mp4'
    subprocess.run([ff, '-y', '-f', 'concat', '-safe', '0', '-i', str(lst),
                    '-c', 'copy', str(merged)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # 3) 提炼宣传片旁白（用高潮镜的 narration， AI 可在 storyboard 里为 promo 单独写更完整的文案）
    total = len(parts) * seg + tail_sec
    inputs, filters, lines = [], [], []
    for i, (_, s) in enumerate(parts):
        text = s.get('promo_narration') or s.get('narration', '')
        if not text:
            continue
        mp3 = temp / ('line%02d.mp3' % i)
        generate_speech(cfg, text, mp3, style=cfg['tts'].get('style'))
        inputs += ['-i', str(mp3)]
        delay = int((i * seg + 0.1) * 1000)
        filters.append('[%d:a]adelay=%d|%d[a%d]' % (i, delay, delay, i))
        lines.append((i * seg + 0.1, text))
    voice = temp / 'voice.wav'
    if inputs:
        filters.append(''.join('[a%d]' % i for i in range(len(lines))) +
                       'amix=inputs=%d:duration=longest:dropout_transition=0[v]' % len(lines))
        subprocess.run([ff, '-y'] + inputs + ['-filter_complex', ';'.join(filters),
                        '-map', '[v]', '-ar', '44100', '-ac', '2', str(voice)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run([ff, '-y', '-i', str(voice),
                        '-af', 'apad=whole_dur=%.2f,atrim=0:%.2f' % (total, total),
                        '-ar', '44100', '-ac', '2', str(voice)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # 4) 字幕（可选）
    vf = []
    if cfg.get('subtitle', True) and lines:
        def a_time(t):
            h = int(t // 3600); m = int(t % 3600 // 60); s = t % 60
            return '%d:%02d:%05.2f' % (h, m, s)
        ass = """[Script Info]
ScriptType: v4.00+
PlayResX: 1280
PlayResY: 720
WrapStyle: 2
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Microsoft YaHei,34,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,2,2,2,40,40,20,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
        for st, text in lines:
            ass += 'Dialogue: 0,%s,%s,Default,,0,0,0,,%s\n' % (a_time(st), a_time(st + seg), text)
        ass_path = temp / 'promo.ass'
        ass_path.write_text(ass, encoding='utf-8-sig')
        vf = ['-vf', "ass='%s'" % ass_path.as_posix().replace(':', '\\:')]

    out = root / 'output' / '04_宣传片.mp4'
    cmd = [ff, '-y', '-i', str(merged)]
    if voice.exists():
        cmd += ['-i', str(voice), '-filter_complex', '[0:a]volume=0.1[amb];[1:a]volume=1.0[n];[amb][n]amix=inputs=2:duration=first[m]',
                '-map', '0:v:0', '-map', '[m]']
    cmd += vf + ['-c:v', 'libx264', '-crf', '19', '-pix_fmt', 'yuv420p',
                 '-af', 'volume=%s' % cfg.get('promo_gain', '10dB'),
                 '-c:a', 'aac', '-b:a', '192k', '-t', '%.2f' % total, str(out)]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print('宣传片:', out, flush=True)


if __name__ == '__main__':
    main()
