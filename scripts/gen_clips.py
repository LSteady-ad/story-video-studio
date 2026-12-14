# -*- coding: utf-8 -*-
"""逐镜图生视频：首帧 -> 视频，reuse_prev 镜抽上一段尾帧接力，多 key 轮换，断点续跑，最后无损拼接。"""
import sys, json, subprocess, time
from pathlib import Path
from api_client import load_config, submit_video, poll_video, download
from frame_source import use_reuse_prev


def ffmpeg():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def last_frame(clip, out):
    """抽视频最后一帧当下一镜首帧。

    用 -sseof -0.35 取结尾附近而不是精确最后一帧：末帧有时是编码补齐的黑帧/
    重复帧，往前一点点更稳。抽到后统一缩放裁切由 gen_frames 的流程保证比例，
    这里先出一帧高质量 jpg（q:v 2）。失败时返回 None，调用方回退到静态首帧。
    """
    ff = ffmpeg()
    r = subprocess.run([ff, '-y', '-sseof', '-0.35', '-i', str(clip), '-frames:v', '1',
                        '-q:v', '2', str(out)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if r.returncode != 0 or not out.exists() or out.stat().st_size < 2000:
        return None
    return out


def duration(path):
    import re
    r = subprocess.run([ffmpeg(), '-i', str(path)], capture_output=True, text=True)
    m = re.search(r'Duration: (\d+):(\d+):(\d+\.\d+)', r.stderr)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0


def main():
    if len(sys.argv) < 2:
        print('用法: python gen_clips.py <项目目录>')
        sys.exit(1)
    root = Path(sys.argv[1]).resolve()
    cfg = load_config(root)
    sb = json.loads((root / 'storyboard.json').read_text(encoding='utf-8'))
    shots = sb['shots']
    frames, clips = root / 'frames', root / 'clips'
    clips.mkdir(exist_ok=True)
    keys = cfg['video'].get('keys') or [cfg['video']['api_key']]
    ki = 0

    for idx, s in enumerate(shots):
        out = clips / (s['name'] + '.mp4')
        if out.exists() and out.stat().st_size > 100000:
            print('已存在，跳过:', s['name'], flush=True)
            continue
        frame = frames / (s['name'] + '.jpg')
        if use_reuse_prev(shots, idx):
            # 段内接力：只找同 segment 的上一段，绝不跨大分段抽尾帧
            cur_seg = s.get('segment') or '__default__'
            prev = None
            for j in range(idx - 1, -1, -1):
                pj = shots[j]
                if (pj.get('segment') or '__default__') != cur_seg:
                    break  # 到本段开头了，不再往前跨段
                p = clips / (pj['name'] + '.mp4')
                if p.exists() and p.stat().st_size > 100000:
                    prev = p
                    break
            if prev:
                tail = frames / (s['name'] + '_frame.jpg')
                if last_frame(prev, tail):
                    frame = tail
                    print('  段内尾帧接力 <-', prev.stem, flush=True)
                else:
                    print('  尾帧抽取失败，回退静态首帧:', s['name'], flush=True)
            else:
                print('  段内上一段视频缺失，回退静态首帧:', s['name'], flush=True)
        if not frame.exists():
            print('  首帧缺失，跳过:', s['name'], flush=True)
            continue

        key = keys[ki % len(keys)]
        ki += 1
        print('生成视频:', s['name'], '(key #%d)' % ((ki - 1) % len(keys) + 1), flush=True)
        try:
            vid = submit_video(cfg, frame, s['motion_prompt'], key=key)
            url = poll_video(cfg, vid, key=key)
            download(url, out, cfg['video'])
            print('  完成 %.1fs' % duration(out), flush=True)
        except Exception as e:
            print('  失败:', str(e)[:200], flush=True)
            continue

    # 无损拼接所有已完成的段
    done = [clips / (s['name'] + '.mp4') for s in shots
            if (clips / (s['name'] + '.mp4')).exists() and (clips / (s['name'] + '.mp4')).stat().st_size > 100000]
    if done:
        lst = root / 'clips' / '_concat.txt'
        lst.write_text('\n'.join("file '%s'" % p.as_posix() for p in done), encoding='utf-8')
        merged = root / 'output' / '00_纯视频.mp4'
        merged.parent.mkdir(exist_ok=True)
        subprocess.run([ffmpeg(), '-y', '-f', 'concat', '-safe', '0', '-i', str(lst),
                        '-c', 'copy', str(merged)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print('拼接完成:', merged, '%.1fs' % duration(merged), flush=True)


if __name__ == '__main__':
    main()
