# API 配置对照表

三家服务都走 OpenAI 兼容风格，但鉴权头和响应字段有差异。用户把各家参数填进 `config.json`，脚本只读那一个文件。填之前先用下面的探测命令确认模型和连通性。

## 通用探测（确认 key 有效、模型名对不对）

把 `{base_url}` `{key}` 换成实际值。GET 请求，鉴权头按服务商要求选一个：

```bash
# Bearer 风格（大多数，如 Agnes）
curl -H "Authorization: Bearer {key}" {base_url}/models
# api-key 风格（如小米 MiMo）
curl -H "api-key: {key}" {base_url}/models
```

返回 `data[].id` 就是可用的模型名。TTS 模型挑名字含 `tts` / `audio` 的。

## 一、文生图 / 图生图

```json
"image": {
  "base_url": "https://api.agnes-ai.cn/v1",
  "api_key": "sk-...",
  "model": "agnes-image-2.5-flash",
  "path": "/images/generations",
  "size": "2K",
  "ratio": "16:9",
  "response_format": "url",
  "headers": {"Authorization": "Bearer sk-..."},
  "timeout": 300
}
```

请求体要点：
- `prompt`：完整提示词（脚本会自动拼画风前缀和负面词）
- `extra_body.response_format`：`url` 或 `b64_json`——**必须放 extra_body，不能放顶层**
- `extra_body.image`：图生图参考图数组，元素是 `data:image/...;base64,...` Data URI
- 响应：`data[0].url` 或 `data[0].b64_json`

尺寸用「档位+比例」（`size: 2K`、`ratio: 16:9`），别用精确像素，不支持的会被就近归一化。

## 二、图生视频（异步）

```json
"video": {
  "base_url": "https://api.agnes-ai.cn/v1",
  "api_key": "sk-...",
  "keys": ["sk-key1", "sk-key2"],
  "model": "agnes-video-2.5-flash",
  "submit_path": "/videos",
  "poll_path": "/agnesapi",
  "mode": "keyframe",
  "seconds": "4",
  "size": "720P",
  "poll_timeout": 900,
  "headers": {"Authorization": "Bearer sk-..."}
}
```

提交请求体：
- `model`、`mode: keyframe`、`first_frame`（Data URI）、`last_frame`（可选）、`prompt`（只写动作）、`seconds`、`size`、`n:1`
- 响应拿 `video_id`（或 `id`）

轮询：
- `GET {poll_path}?video_id=...&model_name=...`
- 状态 `succeeded/completed/success/done` 或返回 `url` 即完成；`failed/error/cancelled` 即失败
- **url 在顶层或 `data.url`，有些服务在 `data[0].url`**——脚本三种都兼容
- 轮询路径可能在 `/v1/agnesapi` 也可能在根域 `/agnesapi`，脚本两个都试

多 key：`keys` 数组里填多个，提交时轮换；某个限额了就靠下一个。

## 三、TTS 配音

```json
"tts": {
  "base_url": "https://api.xiaomimimo.com/v1",
  "api_key": "sk-...",
  "model": "mimo-v2.5-tts",
  "path": "/chat/completions",
  "voice": "白桦",
  "style": "自然、清晰地朗读下面的旁白，语气克制。",
  "format": "mp3",
  "headers": {"api-key": "sk-..."}
}
```

请求体要点：
- `messages[0]` role=user 放**风格指令**，`messages[1]` role=assistant 放**要读的正文**——顺序反了音色会不对
- `audio.voice` 必须显式指定：不传就走服务商默认音色，很容易「想要男声出来女声」
- 响应：`choices[0].message.audio.data` 是 base64 音频

预置音色名（白桦/冰糖/茉莉/苏打等）直接传字符串；若用「复刻音色」样本，要传 `data:audio/mpeg;base64,...` Data URI（脚本的 `voice_uri` 逻辑可按服务商扩展）。

## 密钥安全

- 密钥只写本地 `config.json`，不要贴进聊天、代码注释或提示词
- 分发 skill 时 `assets/config.example.json` 里必须是占位符，不能带真实 key
- 配置里 `headers` 字段可覆盖默认鉴权头，便于适配非标准服务商
