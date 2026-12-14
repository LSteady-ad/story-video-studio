# -*- coding: utf-8 -*-
"""初始化项目目录：建立标准结构，并从 assets/ 复制 config 与分镜模板。"""
import sys, json, shutil
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent


def main():
    if len(sys.argv) < 2:
        print('用法: python init_project.py <项目目录>')
        sys.exit(1)
    root = Path(sys.argv[1]).resolve()
    root.mkdir(parents=True, exist_ok=True)
    for d in ['roles', 'frames', 'clips', 'audio', 'subtitles', 'output']:
        (root / d).mkdir(exist_ok=True)

    cfg_src = SKILL / 'assets' / 'config.example.json'
    cfg_dst = root / 'config.json'
    if not cfg_dst.exists():
        shutil.copyfile(cfg_src, cfg_dst)
        print('已生成 config.json（请把三家 API 和画风填进去）')
    else:
        print('config.json 已存在，保留')

    sb_src = SKILL / 'assets' / 'storyboard.example.json'
    sb_dst = root / 'storyboard.json'
    if not sb_dst.exists():
        shutil.copyfile(sb_src, sb_dst)
        print('已生成 storyboard.json 模板（AI 扩写故事后替换它）')
    else:
        print('storyboard.json 已存在，保留')

    print('项目目录:', root)


if __name__ == '__main__':
    main()
