# -*- coding: utf-8 -*-
"""统一 API 客户端：文生图 / 图生视频 / TTS。
所有服务都用 OpenAI 兼容风格，差异集中在 config.json 的三个段落里；
鉴权头、请求路径、响应字段解析器可按提供商切换（见 references/api-setup.md）。
密钥只从 config.json 读取，绝不写死在代码里。
"""
import json, ssl, time, base64, mimetypes, urllib.request, urllib.error, urllib.parse
from pathlib import Path

CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE

TRANSIENT = (408, 429, 500, 502, 503, 504)


class ApiError(RuntimeError):
    pass


def load_config(root):
    p = Path(root) / 'config.json'
    if not p.exists():
        raise ApiError('缺少 config.json，请先运行 init_project.py')
    return json.loads(p.read_text(encoding='utf-8'))


def data_uri(path):
    p = Path(path)
    mime = mimetypes.guess_type(str(p))[0] or 'image/png'
    return 'data:%s;base64,%s' % (mime, base64.b64encode(p.read_bytes()).decode('ascii'))


def _post(url, payload, headers, timeout=180, retries=6, key_hint=''):
    body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    last = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, data=body, headers=headers, method='POST')
            with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
                return json.loads(r.read().decode('utf-8', 'ignore'))
        except urllib.error.HTTPError as e:
            last = e.read().decode('utf-8', 'ignore')[:400]
            if e.code in TRANSIENT and attempt < retries:
                wait = min(12 * attempt, 75)
                print('  [%s] HTTP %s，第%d次重试，等%ds' % (key_hint or 'api', e.code, attempt, wait), flush=True)
                time.sleep(wait)
                continue
            raise ApiError('HTTP %s: %s' % (e.code, last))
        except Exception as e:
            last = '%s: %s' % (type(e).__name__, str(e)[:200])
            if attempt < retries:
                time.sleep(10)
                continue
            raise ApiError(last)
    raise ApiError(last or '未知错误')


# ---------- 文生图 / 图生图 ----------
def generate_image(cfg, prompt, out, refs=None, size=None, ratio=None):
    c = cfg['image']
    url = c['base_url'].rstrip('/') + c.get('path', '/images/generations')
    size = size or c.get('size', '2K')
    ratio = ratio or c.get('ratio', '16:9')
    payload = {'model': c['model'], 'prompt': prompt, 'n': 1, 'size': size, 'ratio': ratio}
    extra = {'response_format': c.get('response_format', 'url')}
    if refs:
        extra['image'] = [data_uri(r) for r in refs]
    payload['extra_body'] = extra
    headers = {'Content-Type': 'application/json'}
    headers.update(c.get('headers', {'Authorization': 'Bearer ' + c['api_key']}))
    d = _post(url, payload, headers, timeout=c.get('timeout', 300), key_hint='image')
    item = (d.get('data') or [{}])[0]
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if item.get('b64_json'):
        out.write_bytes(base64.b64decode(item['b64_json']))
    elif item.get('url'):
        req = urllib.request.Request(item['url'], headers=headers if 'api_key' in item['url'] else {})
        with urllib.request.urlopen(req, timeout=300, context=CTX) as r:
            out.write_bytes(r.read())
    else:
        raise ApiError('文生图响应里没有图片: ' + json.dumps(d, ensure_ascii=False)[:300])
    return str(out)


# ---------- 图生视频（异步：提交 + 轮询）----------
def _video_headers(cfg, key):
    h = {'Content-Type': 'application/json'}
    h.update(cfg.get('headers', {'Authorization': 'Bearer ' + key}))
    return h


def submit_video(cfg, frame, motion_prompt, last_frame=None, key=None):
    c = cfg['video']
    key = key or c['api_key']
    url = c['base_url'].rstrip('/') + c.get('submit_path', '/videos')
    payload = {
        'model': c['model'],
        'mode': c.get('mode', 'keyframe'),
        'first_frame': data_uri(frame),
        'prompt': motion_prompt,
        'seconds': str(c.get('seconds', 4)),
        'size': c.get('size', '720P'),
        'n': 1,
    }
    if last_frame:
        payload['last_frame'] = data_uri(last_frame)
    d = _post(url, payload, _video_headers(cfg, key), timeout=180, key_hint='video')
    vid = d.get('video_id') or d.get('id')
    if not vid:
        raise ApiError('视频提交响应里没有 video_id: ' + json.dumps(d, ensure_ascii=False)[:300])
    return vid


def poll_video(cfg, video_id, key=None, timeout=None):
    c = cfg['video']
    key = key or c['api_key']
    base = c['base_url'].rstrip('/')
    query = urllib.parse.urlencode({'video_id': video_id, 'model_name': c['model']})
    path = c.get('poll_path', '/agnesapi')
    urls = [base.split('/v1')[0] + path, base + path] if '/v1' in base else [base + path]
    deadline = time.time() + (timeout or c.get('poll_timeout', 900))
    last_state = None
    while time.time() < deadline:
        d = None
        for u in urls:
            try:
                req = urllib.request.Request(u + '?' + query, headers=_video_headers(cfg, key))
                with urllib.request.urlopen(req, timeout=60, context=CTX) as r:
                    d = json.loads(r.read().decode('utf-8', 'ignore'))
                break
            except Exception:
                continue
        if d:
            data = d.get('data') if isinstance(d.get('data'), dict) else {}
            state = d.get('status') or data.get('status')
            if state != last_state:
                print('  视频状态: %s' % state, flush=True)
                last_state = state
            if isinstance(d.get('data'), list) and d['data']:
                data = d['data'][0]
            url = d.get('url') or data.get('url')
            if state in ('succeeded', 'completed', 'success', 'done') or url:
                return url
            if state in ('failed', 'error', 'cancelled'):
                raise ApiError('视频任务失败: ' + json.dumps(d, ensure_ascii=False)[:300])
        time.sleep(8)
    raise ApiError('视频轮询超时: ' + video_id)


def download(url, out, cfg=None):
    headers = {}
    if cfg and 'api_key' in cfg:
        headers = cfg.get('headers', {'Authorization': 'Bearer ' + cfg['api_key']})
    req = urllib.request.Request(url, headers=headers)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(req, timeout=300, context=CTX) as r:
        out.write_bytes(r.read())
    return str(out)


# ---------- TTS 配音 ----------
def generate_speech(cfg, text, out, style=None, voice=None):
    c = cfg['tts']
    url = c['base_url'].rstrip('/') + c.get('path', '/chat/completions')
    voice = voice or c.get('voice')
    audio_req = {'format': c.get('format', 'mp3')}
    if voice:
        audio_req['voice'] = voice
    payload = {
        'model': c['model'],
        'messages': [
            {'role': 'user', 'content': style or c.get('style', '自然、清晰地朗读下面的旁白。')},
            {'role': 'assistant', 'content': text},
        ],
        'audio': audio_req,
    }
    headers = {'Content-Type': 'application/json'}
    headers.update(c.get('headers', {'api-key': c['api_key']}))
    d = _post(url, payload, headers, timeout=c.get('timeout', 120), key_hint='tts')
    try:
        raw = base64.b64decode(d['choices'][0]['message']['audio']['data'])
    except Exception as e:
        raise ApiError('TTS 响应里没有音频: ' + json.dumps(d, ensure_ascii=False)[:300] + ' | ' + str(e))
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(raw)
    return str(out)


def probe_models(cfg, which):
    """探测某家服务可用模型列表，返回 id 列表。"""
    c = cfg[which]
    url = c['base_url'].rstrip('/') + '/models'
    h = {}
    h.update(c.get('headers', {'Authorization': 'Bearer ' + c['api_key'],
                               'api-key': c['api_key']}))
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=60, context=CTX) as r:
        d = json.loads(r.read().decode('utf-8', 'ignore'))
    return [m.get('id') for m in d.get('data', [])]
