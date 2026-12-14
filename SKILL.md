---
name: story-video-studio
description: 把一句话主题或现成故事做成完整动画短片+宣传片的端到端工作流：AI 独立扩写故事与分镜、文生图出首帧、图生视频逐镜生成、TTS 旁白配音、按发音时长烧中文字幕、拼接混音输出 MP4。工作流支持多种画风（国风动画/写实电影/日漫/3D/水彩等），由用户提供文生图、图生视频、TTS 三套模型的 API 与密钥，字幕与配音可开关。当用户提出"做个动画短片/故事视频/宣传片""把故事做成视频""生成带配音字幕的 MP4"等需求时使用本技能。
agent_created: true
---

# Story Video Studio

## Overview

把文字变成一部能直接交作业的动画短片：从一句话主题开始，由 AI 独立扩写故事、拆镜、写画面提示词和旁白，再调用用户自己的三家 API 逐镜出图、出视频、配音，最后本地生成字幕并混音成片。整条链路已经在一部 34 镜、2 分 36 秒的成片上完整跑通，脚本是可复用的沉淀。

一条关键事实先说在前面：**字幕不需要任何 API**，是按每段配音的实际发音时长在本地用 ffmpeg 生成的；用户需要提供的只有三套接口——文生图、图生视频、TTS 配音。

另一条关于画面连贯的机制要单独记住：**镜头尾帧接力**。同一场戏里相邻的镜，可以把上一镜视频的最后一帧抽出来当下一镜的首帧，这样动作接得上、不会跳。但**大分段（换场景/换时间/换地点）之间绝不接力**——段首镜一律用文生图生成全新首帧，否则上个场景的尾帧硬接过来会画面错乱。这个边界由每镜的 `segment` 字段控制，脚本自动判断，见第 1、3 步和 `scripts/frame_source.py`。

## When to Use

- 用户要做动画短片、故事视频、宣传片，且需要配音和字幕
- 用户只有一句主题/一个想法，希望 AI 独立完成从故事到成片的全过程
- 用户已有分镜脚本，只想把它批量变成带声画字同步的 MP4
- 用户要"中国风动画""写实电影感""日漫""3D 卡通""水彩"等任意画风的视频

## 开工前必须问用户的事（用选项问，别自行拍板）

在写任何提示词或调 API 之前，先一次性问清下面几项。用户给的每一条都会写进 `config.json`，后面所有脚本读它。

1. **API 配置**（三家，必填；从 `references/api-setup.md` 里按其提供商的对应格式填）
   - 文生图：base_url、api_key、model（如 `agnes-image-2.5-flash`）
   - 图生视频：base_url、api_key、model（如 `agnes-video-2.5-flash`）
   - TTS 配音：base_url、api_key、model（如 `mimo-v2.5-tts`）、音色名
   - 提醒用户：密钥只写在本地 `config.json`，不要贴进聊天/代码注释
2. **画风**：给出选项——国风三维动画 / 写实电影 / 日漫 / 皮克斯式 3D / 水彩插画 / 赛博朋克 / 用户自定义；选定后写进 `config.json` 的 `style`，提示词模板会引用它（见 `references/prompt-guide.md`）
3. **故事来源**：一句话主题（AI 全权扩写）／ 用户提供的现成故事／ 现成分镜表
4. **要不要字幕**：默认要；用户说不要就把 `config.subtitle` 设 false，脚本会跳过烧字幕那一步
5. **要不要配音**：默认要；关掉就只出画面+字幕
6. **输出规格**：每段时长（默认 4 秒）、段数（默认按故事自动定，1—3 分钟成片）、分辨率（默认 1280×720）、是否另出宣传片（默认出 30—60 秒）
7. **素材一致性**：有没有角色定妆图/参考图；有就放进 `project/roles/`，后面每一镜都带上做图生图参考，角色才不会崩

如果用户只想先试个 20 秒样片，就先跑 3—5 段，不要一上来全片。

## 目录与文件约定

工作目录由用户指定（下文用 `<项目目录>` 指代）。启动时用 `scripts/init_project.py` 建立：

```
<项目目录>/
├── config.json          # 所有配置（API、画风、字幕开关、时长等）
├── story.md             # AI 扩写的故事梗概
├── storyboard.json      # 分镜表：每镜 {id, name, image_prompt, motion_prompt, narration}
├── roles/               # 角色参考图（可选）
├── frames/              # 文生图出的首帧（1280x720 jpg）
├── clips/               # 图生视频出的每段 mp4
├── audio/               # 每段 TTS 音频 + 对齐后的音轨
├── subtitles/           # srt / ass
└── output/              # 成片 mp4 + 宣传片 mp4
```

`storyboard.json` 是整个工作流的中枢，格式见 `assets/storyboard.example.json`。AI 写它时遵守 `references/prompt-guide.md`：**画面提示词描述静态构图与角色外貌，运动提示词只写"发生什么动作"、不重写画面**，两者分开，视频才稳。

## 完整工作流（按顺序执行，每步都有对应脚本）

所有脚本都用 `python <skill>/scripts/xxx.py <项目目录>` 调用，配置从 `config.json` 读，不硬编码任何密钥或绝对路径。依赖：`pip install imageio-ffmpeg pillow`（ffmpeg 由 imageio-ffmpeg 自带）。

### 第 0 步 初始化
运行 `scripts/init_project.py <项目目录>`，生成标准目录和带占位符的 `config.json`。把上面问到的答案填进去。

### 第 1 步 故事与分镜（AI 直接写，不需要脚本）
- 一句话主题 → 按 `references/storytelling.md` 扩写成有起因—经过—转折—高潮—结局的故事，写进 `story.md`
- 拆成 6—10 场、每场若干镜，写进 `storyboard.json`；每镜含 `image_prompt`（画面）和 `motion_prompt`（动作），旁白写进 `narration`
- **每镜必须标 `segment`**（大段/场景编号，如 `sc1`、`sc2`）：同一连续场景用同一个值，换场景/换时间/换地点就换一个值。这是尾帧接力的边界，见第 3 步
- **同一 segment 内需要动作连贯的镜，标 `frame_source: "reuse_prev"`**（下一镜接上一镜尾帧）；段首镜不要标，标了也会被脚本强制忽略
- 关键约束：旁白全部写成**第三人称旁白**，不要写角色对白——AI 视频里角色不对嘴，一旦写成对话会非常违和
- 每镜旁白控制在能读完后仍有余量：按 4 秒镜长，中文旁白约 18—24 字

### 第 2 步 文生图首帧
运行 `scripts/gen_frames.py <项目目录>`：
- 读 `storyboard.json`，逐镜生成首帧；段内标 `reuse_prev` 的镜跳过（第 3 步会接上一段尾帧）
- **每个 segment 的第一镜一定生成新首帧**，哪怕误标了 `reuse_prev` 也强制忽略——大分段必须断开
- 有 `roles/` 参考图时出现角色一致性的镜会自动带上参考图做图生图
- 统一裁成 config 指定比例（默认 16:9）的 jpg
- 断点续跑：已生成的帧直接跳过
- 提示词的画风前缀、禁用文字前缀由 config 的 `style` / `negative` 自动拼接

### 第 3 步 图生视频逐镜生成
运行 `scripts/gen_clips.py <项目目录>`：
- 每镜把首帧作为 `first_frame`，配 `motion_prompt` 提交视频任务
- **尾帧接力（镜头连贯的关键）**：段内标 `frame_source: reuse_prev` 的镜，用 ffmpeg 从**同一 segment 的上一段视频**抽最后一帧（`−sseof −0.35`，避开编码黑帧）当本镜首帧，动作接得上
- **大分段不接力**：段首镜只找本段内的上一段，找不到就回退到文生图静态首帧，绝不跨 segment 抽尾帧；这样换场景/换时间时画面干净切换
- 尾帧抽取失败或上一段缺失时自动回退静态首帧，不会卡住流程
- 支持首尾帧模式（`mode: keyframe`）；提交与轮询都带指数退避重试（429/500/502/503 很常见）；支持多 key 轮换（在 config 里填 `video_keys` 数组）
- 每段落地成 `clips/<name>.mp4`，已完成的段自动跳过，随时可中断续跑
- 生成完自动把全部段无损拼成 `output/00_纯视频.mp4`（concat -c copy）

### 第 4 步 TTS 旁白配音
运行 `scripts/gen_audio.py <项目目录>`（配音关闭时跳过）：
- 逐镜调 TTS，把 `narration` 变成语音；音色从 config 读
- **音色必须显式指定**：不传 voice 会走服务商默认音色，极易出现"想要男声出来女声"
- 检测每段时长，超过镜长的旁白会列出来告警（会串到下一镜），让用户改短文案或调长镜长
- 每段用 `apad=whole_dur=<镜长>,atrim=0:<镜长>` 补静音对齐到统一时间轴，再拼成 `output/01_旁白音轨.mp3`
- 原视频的环境音压到 18% 做底，旁白在上，amix 混音，画面 `-c:v copy` 不重编码

### 第 5 步 字幕
运行 `scripts/gen_subtitles.py <项目目录>`（字幕关闭时跳过）：
- 按每段旁白**实际发音时长**生成 SRT/ASS，不是平均分配——这是音画字同步的关键
- 中文字体默认 Microsoft YaHei、白字黑描边、底部居中；样式写在生成的 ASS 里
- 烧录用 `ass` 滤镜；输出 `output/02_带字幕成片.mp4`

### 第 6 步 宣传片（可选）
运行 `scripts/make_promo.py <项目目录>`：
- 从成片里挑 6—10 个高潮镜，按 `references/prompt-guide.md` 的写法配一段完整、讲得清因果的旁白（别太精简，观众看不懂）
- 复用第 3—5 步的音频/字幕逻辑，片尾留 2—3 秒金色大字
- 输出 30—60 秒的 `output/03_宣传片.mp4`

### 第 7 步 验收
- 抽查每镜首帧和视频尾帧，确认角色没崩、没有乱码文字
- 用 `ffprobe`/ffmpeg `volumedetect` 看响度：平均音量低于 -30 dB 就偏小，用 `volume=8dB~12dB` 提升
- 确认字幕与发音对齐、最后一镜没被截断
- 把三个交付文件（纯拼接视频、配音版、字幕版）交给用户

## Resources

### scripts/
- `init_project.py` — 建目录和 config 模板
- `frame_source.py` — **尾帧接力判定**：segment 段首强制断开、段内 reuse_prev 才接力（gen_frames/gen_clips 共用）
- `gen_frames.py` — 文生图/图生图首帧（段首必生成，段内接力镜跳过）
- `gen_clips.py` — 图生视频、抽尾帧接力、轮询、续跑、拼接
- `gen_audio.py` — TTS 配音、对齐、混音
- `gen_subtitles.py` — 按发音时长生成 SRT/ASS 并烧录
- `make_promo.py` — 宣传片剪辑
- `api_client.py` — 统一封装三家 API 的调用与重试，其他脚本都调它

### references/
- `api-setup.md` — 各家 API 的 base_url / 鉴权头 / 请求体 / 响应字段对照表，以及探测模型的方法
- `prompt-guide.md` — 文生图、图生视频的文字提示词要点，七种画风的风格前缀模板，避坑清单
- `storytelling.md` — 故事扩写与拆镜方法，旁白写法（含 segment 标注）
- `frame-continuity.md` — **尾帧接力与大分段边界**：两种首帧来源、segment 怎么标、接力判定表、motion_prompt 配合
- `pitfalls.md` — 实测踩过的坑（中文伪字、音色陷阱、队列拥堵、音画对齐等）

### assets/
- `storyboard.example.json` — 分镜表模板
- `config.example.json` — 配置模板
