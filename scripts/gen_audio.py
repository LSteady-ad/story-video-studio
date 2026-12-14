# -*- coding: utf-8 -*-
"""TTS 逐镜旁白 + 时间轴对齐 + 混音。配音关闭时直接退出。
按每段镜长补静音，保证每镜音频等长，拼接后与纯视频严格同步。
"""
import sys, json, re, subprocess
from pathlib import Path
from api_client import load_config, generate_speech


def ffmpeg():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def duration(path):
    r = subprocess.run([ffmpeg(), '-i', str(path)], capture_output=True, text=True)
    m = re.search(r'Duration: (\d+):(\d+):(\d+\.\d+)', r.stderr)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0


def main():
    if len(sys.argv) < 2:
        print('用法: python gen_audio.py <项目目录>')
        sys.exit(1)
    root = Path(sys.argv[1]).resolve()
    cfg = load_config(root)
    if not cfg.get('narration', True):
        print('config.narration=false，跳过配音')
        return
    sb = json.loads((root / 'storyboard.json').read_text(encoding='utf-8'))
    shots = sb['shots']
    audio_dir = root / 'audio'
    audio_dir.mkdir(exist_ok=True)
    seg_dur = cfg.get('segment_seconds', 4.0)
    ff = ffmpeg()

    paths = []
    for i, s in enumerate(shots):
        text = s.get('narration', '').strip()
        if not text:
            paths.append(None)
            continue
        out = audio_dir / ('%02d_%s.mp3' % (i, s['name']))
        if not (out.exists() and duration(out) > 0.5):
            print('配音 %d/%d: %s' % (i + 1, len(shots), text[:30]), flush=True)
            generate_speech(cfg, text, out, style=cfg['tts'].get('style'))
        d = duration(out)
        if d > seg_dur - 0.1:
            print('  警告：%.1fs 超过镜长 %.2fs，可能串到下一镜: %s' % (d, seg_dur, text[:24]), flush=True)
        paths.append(out)

    # 每段补静音到镜长，拼完整旁白音轨
    aligned = []
    for i, p in enumerate(paths):
        if p is None:
            continue
        w = audio_dir / ('al_%02d.wav' % i)
        subprocess.run([ff, '-y', '-i', str(p), '-af',
                        'apad=whole_dur=%.3f,atrim=0:%.3f' % (seg_dur, seg_dur),
                        '-ar', '44100', '-ac', '2', str(w)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        aligned.append(w)
    if not aligned:
        print('没有可对齐的旁白')
        return
    lst = audio_dir / '_aligned.txt'
    lst.write_text('\n'.join("file '%s'" % p.as_posix() for p in aligned), encoding='utf-8')
    voice = root / 'output' / '01_旁白音轨.mp3'
    voice.parent.mkdir(exist_ok=True)
    subprocess.run([ff, '-y', '-f', 'concat', '-safe', '0', '-i', str(lst),
                    '-c:a', 'libmp3lame', '-b:a', '192k', str(voice)],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print('旁白音轨: %s %.1fs' % (voice, duration(voice)), flush=True)

    # 混音：原声压到 18% 做底 + 旁白在上
    pure = root / 'output' / '00_纯视频.mp4'
    if pure.exists():
        final = root / 'output' / '02_配音版.mp4'
        subprocess.run([ff, '-y', '-i', str(pure), '-i', str(voice),
                        '-filter_complex',
                        '[0:a]volume=0.18[amb];[1:a]volume=1.0[nar];'
                        '[amb][nar]amix=inputs=2:duration=longest:dropout_transition=0[mix]',
                        '-map', '0:v:0', '-map', '[mix]', '-c:v', 'copy', '-c:a', 'aac',
                        '-b:a', '192k', '-shortest', str(final)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print('配音版: %s' % final, flush=True)


if __name__ == '__main__':
    main()
