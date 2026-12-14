# -*- coding: utf-8 -*-
"""逐镜文生图首帧：拼画风前缀与负面提示词，带角色参考图，统一裁到目标比例，断点续跑。"""
import sys, json
from pathlib import Path
from PIL import Image
from api_client import load_config, generate_image
from frame_source import use_reuse_prev


def resize_crop(src, dst, ratio):
    im = Image.open(src).convert('RGB')
    w, h = im.size
    target = eval(ratio) if isinstance(ratio, str) and ':' in ratio else 16 / 9
    target = float(ratio) if isinstance(ratio, (int, float)) else target
    if abs(w / h - target) > 0.02:
        if w / h > target:
            nw = int(h * target)
            x = (w - nw) // 2
            im = im.crop((x, 0, x + nw, h))
        else:
            nh = int(w / target)
            y = (h - nh) // 2
            im = im.crop((0, y, w, y + nh))
    W, H = (1280, 720) if abs(target - 16 / 9) < 0.01 else (1080, int(1080 / target))
    im = im.resize((W, H), Image.LANCZOS)
    im.save(dst, 'JPEG', quality=90)
    return dst


def main():
    if len(sys.argv) < 2:
        print('用法: python gen_frames.py <项目目录>')
        sys.exit(1)
    root = Path(sys.argv[1]).resolve()
    cfg = load_config(root)
    sb = json.loads((root / 'storyboard.json').read_text(encoding='utf-8'))
    shots = sb['shots']
    style_prefix = cfg.get('style_prefix', '')
    negative = cfg.get('negative', '')
    frames = root / 'frames'
    roles = root / 'roles'
    made = 0

    for idx, s in enumerate(shots):
        if use_reuse_prev(shots, idx):
            print('跳过（段内接上一段尾帧）:', s['name'], flush=True)
            continue
        # 段首镜：即使误标了 reuse_prev 也强制生成新首帧（大分段必须断开）
        if s.get('frame_source') == 'reuse_prev':
            print('  段首镜按新场景生成首帧（忽略 reuse_prev）:', s['name'], flush=True)
        out = frames / (s['name'] + '.jpg')
        if out.exists() and out.stat().st_size > 20000:
            print('已存在，跳过:', s['name'], flush=True)
            continue
        prompt = style_prefix + s['image_prompt'] + ' ' + negative
        refs = []
        for r in s.get('refs', []):
            p = roles / r
            if p.exists():
                refs.append(str(p))
            else:
                print('  警告：角色参考图不存在:', p, flush=True)
        print('生成首帧:', s['name'], flush=True)
        raw = frames / (s['name'] + '_raw.png')
        generate_image(cfg, prompt, raw, refs or None)
        resize_crop(raw, out, cfg.get('ratio_visual', '16:9'))
        made += 1
    print('本次生成 %d 张首帧' % made, flush=True)


if __name__ == '__main__':
    main()
