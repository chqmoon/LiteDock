#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Web 1.0.41 专项：更新检测"秒级摘要比对没生效 / 慢 / 扫描进行中"三 Fix。

背景（用户极空间 1.0.40 截图）：
  ① 配了代理、检测显示"代理可用 3.3 秒"，但扫描模式是"摘要模式（直连）"
     —— registry_reachable 默认超时 2s < 代理 3.3s，被误判不可达。
  ② "秒级摘要比对"没生效、十几个容器一分多钟无结果 —— 旧摘要预筛很难命中，
     落空后 91 个镜像全部走 pull 拉层（180s 超时），分钟级卡顿。
  ③ "检查失败：扫描进行中" —— refresh 等 busy 清零后再 scan，后台线程抢锁竞态。

修复：
  A. registry_reachable 超时 2s → 5s（与代理检测按钮一致）。
  B. probe_image_once 主路径改读远端 manifest.config.digest（内容 ID，不拉层）；
     Docker Hub token 整轮共享（_hub_token）；并发 8→16；多架构按本机平台选中。
  C. /api/updates/refresh 遇"扫描进行中"重试等待，不再把竞态暴露成失败。
  D. /api/state updateSummary 带 scanning/progress/lastError。

本机无 Docker daemon，mock 注入后调真实函数验证。
"""
import os
import json
import importlib.util
import inspect

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
SERVER = os.path.join(ROOT, 'litedock', 'app', 'server.py')
JS = os.path.join(ROOT, 'litedock', 'app', 'web', 'assets', 'app.js')
HTML = os.path.join(ROOT, 'litedock', 'app', 'web', 'index.html')

PASS = 0
FAIL = 0


def ok(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  \u2713 ' + name + (('  [' + str(detail) + ']') if detail else ''))
    else:
        FAIL += 1
        print('  \u2718 ' + name + '  << ' + str(detail))


def load_server():
    spec = importlib.util.spec_from_file_location('ld_server_141', SERVER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def section(t):
    print('\n' + t)


def read(p):
    with open(p, 'r', encoding='utf-8') as f:
        return f.read()


# ---------- A. 版本与超时 ----------
def test_version_and_timeout(mod):
    section('A. 版本 / 快探超时 / 资源版本')
    ok('APP_VERSION=1.0.43', mod.APP_VERSION == '1.0.43', mod.APP_VERSION)
    sig = inspect.signature(mod.registry_reachable)
    default = sig.parameters['timeout'].default
    ok('registry_reachable 默认超时=5s（>代理3.3s）', default == 5.0, default)
    html = read(HTML)
    ok('index.html 资源 ?v=1044', html.count('v=1044') >= 3, html.count('v=1044'))


# ---------- B. _registry_target 口径一致 ----------
def test_registry_target(mod):
    section('B. _registry_target registry 解析')
    ok('裸名 → Docker Hub + library/', mod._registry_target('nginx:1.25') ==
       ('registry-1.docker.io', 'library/nginx', '1.25'), mod._registry_target('nginx:1.25'))
    ok('ghcr.io → 第三方', mod._registry_target('ghcr.io/foo/bar:v1') ==
       ('ghcr.io', 'foo/bar', 'v1'), mod._registry_target('ghcr.io/foo/bar:v1'))
    ok('无 tag 补 latest', mod._registry_target('alpine')[2] == 'latest')
    ok('带端口私有仓库', mod._registry_target('reg.local:5000/x/y:2') ==
       ('reg.local:5000', 'x/y', '2'), mod._registry_target('reg.local:5000/x/y:2'))


# ---------- C. registry_remote_content_id 多架构 / 单架构 ----------
def test_content_id(mod):
    section('C. registry_remote_content_id 读远端内容 ID（不拉层）')
    import urllib.error

    class Opener:
        def __init__(self, seq):
            self.seq = seq
            self.i = 0
            self.urls = []
        def open(self, req, timeout=None):
            url = req.full_url if hasattr(req, 'full_url') else req
            self.urls.append(url)
            body = self.seq[self.i] if self.i < len(self.seq) else b'{}'
            self.i += 1
            return _Resp(body)

    class _Resp:
        def __init__(self, body):
            self._b = body if isinstance(body, bytes) else json.dumps(body).encode()
        def read(self):
            return self._b
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    orig = mod._registry_opener
    try:
        # 单架构 manifest：config.digest 直接就是内容 ID
        single = {"schemaVersion": 2, "config": {"digest": "sha256:abc123"}}
        op = Opener([single])
        mod._registry_opener = lambda proxy: op
        cid, err = mod.registry_remote_content_id('nginx:1.25', '', hub_token='tok',
                                                  platform={'os': 'linux', 'architecture': 'amd64'})
        ok('单架构取到内容 ID', cid == 'sha256:abc123' and err == '', (cid, err))
        ok('单架构只 1 次 manifest 请求', len(op.urls) == 1, len(op.urls))

        # 多架构 index：按本机 amd64 选子 manifest，再读子 manifest 的 config
        idx = {"schemaVersion": 2, "manifests": [
            {"digest": "sha256:arm", "platform": {"os": "linux", "architecture": "arm64"}},
            {"digest": "sha256:amd", "platform": {"os": "linux", "architecture": "amd64"}},
        ]}
        amd = {"schemaVersion": 2, "config": {"digest": "sha256:amdcfg"}}
        op2 = Opener([idx, amd])
        mod._registry_opener = lambda proxy: op2
        cid2, err2 = mod.registry_remote_content_id('nginx:1.25', '', hub_token='tok',
                                                    platform={'os': 'linux', 'architecture': 'amd64'})
        ok('多架构选中 amd64 子 manifest', cid2 == 'sha256:amdcfg' and err2 == '', (cid2, err2))
        ok('多架构走 2 次请求（index+子manifest）', len(op2.urls) == 2, op2.urls)
        ok('选中 digest 是 amd 而非 arm', op2.urls[1].endswith('sha256:amd'), op2.urls[1])

        # 非 sha256: 前缀补齐
        op3 = Opener([{"config": {"digest": "deadbeef"}}])
        mod._registry_opener = lambda proxy: op3
        cid3, _ = mod.registry_remote_content_id('x:y', '', 'tok', {'os': 'linux', 'architecture': 'amd64'})
        ok('config digest 补 sha256: 前缀', cid3 == 'sha256:deadbeef', cid3)

        # 读不到 config → 返回空，交给上层回退 pull
        op4 = Opener([{"schemaVersion": 2}])
        mod._registry_opener = lambda proxy: op4
        cid4, err4 = mod.registry_remote_content_id('x:y', '', 'tok', {'os': 'linux', 'architecture': 'amd64'})
        ok('无 config → 空 ID + 错误', cid4 == '' and err4 == 'no config digest', (cid4, err4))
    finally:
        mod._registry_opener = orig


# ---------- D. probe_image_once 主路径免 pull ----------
def test_probe_fast(mod):
    section('D. probe_image_once 内容 ID 主路径（免 pull、免 token 重复）')
    import urllib.error

    orig_cid = mod.registry_remote_content_id
    orig_pull = mod.pull_if_possible
    orig_lid = mod.local_image_id
    pull_calls = []
    try:
        # 内容 ID 拿到 → 直接用，绝不 pull
        mod.registry_remote_content_id = lambda *a, **k: ('sha256:REMOTE_LATEST', '')
        mod.pull_if_possible = lambda im: (pull_calls.append(im) or (True, ''))
        r = mod.probe_image_once('nginx:1.25', 'http://p:7897', True, hub_token='T',
                                 platform={'os': 'linux', 'architecture': 'amd64'})
        ok('内容 ID 主路径 latestId=远端内容 ID', r['latestId'] == 'sha256:REMOTE_LATEST', r['latestId'])
        ok('内容 ID 主路径 0 次 pull', len(pull_calls) == 0, pull_calls)
        ok('内容 ID 主路径 mode=digest', r['mode'] == 'digest', r['mode'])

        # 内容 ID 读不到 + 摘要一致 → 免 pull
        pull_calls.clear()
        mod.registry_remote_content_id = lambda *a, **k: ('', 'no config')
        # 远端带 sha256: 前缀、本地裸摘要 —— 验证归一化比对能命中（旧版这里恒不等）
        mod.registry_remote_digest = lambda im, px, ht='': ('sha256:same', '')
        mod.local_image_digest = lambda im: 'same'
        mod.local_image_id = lambda im: 'sha256:LOCAL'
        r2 = mod.probe_image_once('nginx:1.25', '', True, hub_token='', platform=None)
        ok('摘要一致兜底 latestId=本地 tag 镜像 ID', r2['latestId'] == 'sha256:LOCAL', r2['latestId'])
        ok('摘要一致兜底 0 次 pull', len(pull_calls) == 0, pull_calls)

        # 内容 ID + 摘要都读不到 → 才 pull 复核
        pull_calls.clear()
        mod.registry_remote_content_id = lambda *a, **k: ('', 'fail')
        mod.registry_remote_digest = lambda im, px, ht='': ('', 'fail')
        mod.local_image_digest = lambda im: ''
        mod.local_image_id = lambda im: 'sha256:AFTER'
        mod.pull_if_possible = lambda im: (pull_calls.append(im) or (True, ''))
        r3 = mod.probe_image_once('nginx:1.25', '', True, hub_token='', platform=None)
        ok('全失败才 pull 复核', len(pull_calls) == 1, pull_calls)
        ok('pull 复核 latestId=本地新 ID', r3['latestId'] == 'sha256:AFTER', r3['latestId'])
        ok('pull 复核 mode=pull', r3['mode'] == 'pull', r3['mode'])
    finally:
        mod.registry_remote_content_id = orig_cid
        mod.pull_if_possible = orig_pull
        mod.local_image_id = orig_lid


# ---------- E. token 整轮共享 ----------
def test_hub_token(mod):
    section('E. Docker Hub token 整轮共享')
    import urllib.error

    orig = mod._registry_opener
    calls = []

    class Resp:
        def read(self):
            return json.dumps({'token': 'SHARED_TOKEN'}).encode()
    class Opener:
        def open(self, url, timeout=None):
            calls.append(url)
            return Resp()
    try:
        mod._registry_opener = lambda proxy: Opener()
        mod._HUB_TOKEN.update({'ts': 0, 'proxy': None, 'token': '', 'scopes': []})
        t1 = mod._hub_token('http://p:7897', ['library/nginx', 'library/alpine'])
        ok('首次取到共享 token', t1 == 'SHARED_TOKEN', t1)
        ok('首次只 1 次握手', len(calls) == 1, len(calls))
        ok('URL 带多个 scope', calls[0].count('scope=') == 2, calls[0])
        calls.clear()
        t2 = mod._hub_token('http://p:7897', ['library/nginx'])
        ok('缓存命中不再握手', t2 == 'SHARED_TOKEN' and len(calls) == 0, (t2, len(calls)))
    finally:
        mod._registry_opener = orig


# ---------- F. 竞态：refresh 遇"扫描进行中"重试 ----------
def test_refresh_race(mod):
    section('F. /api/updates/refresh 竞态修复（不暴露"扫描进行中"）')
    src = read(SERVER)
    # 静态契约：refresh 分支内有重试逻辑 + 遇到"扫描进行中" continue
    i = src.index('if p == "/api/updates/refresh":')
    seg = src[i:i + 1200]
    ok('refresh 用 deadline 循环', 'while time.time() < deadline' in seg)
    ok('遇到扫描进行中重试', '扫描进行中' in seg and 'continue' in seg)
    ok('ok 由 ts 决定不再透传 busy err', 'ok = bool(ts)' in seg)
    ok('失败信息兜底超时提示', '检查超时' in seg)


# ---------- G. state 暴露进度 ----------
def test_state_fields(mod):
    section('G. /api/state updateSummary 暴露 scanning/progress/lastError')
    src = read(SERVER)
    i = src.index('"updateSummary":')
    seg = src[i:i + 600]
    for k in ['"scanning"', '"progress"', '"lastError"']:
        ok('updateSummary 含 ' + k, k in seg)
    ok('_progress_snapshot 函数存在', hasattr(mod, '_progress_snapshot'))
    ok('_daemon_platform_info 函数存在', hasattr(mod, '_daemon_platform_info'))


# ---------- H. 并发 16 + 进度上报 ----------
def test_concurrency(mod):
    section('H. 并发 16 / 进度上报')
    src = read(SERVER)
    i = src.index('def scan_all_updates(')
    j = src.index('def start_update_scanner', i)
    seg = src[i:j]
    ok('探针并发 min(16, n)', 'min(16, len(uniq))' in seg, 'min(16' in seg)
    ok('inspect 补取并发 16', 'min(16, len(missing))' in seg)
    ok('进度 done 上报', '_scan_progress["done"]' in seg)
    ok('hub_token 整轮传入 probe', 'hub_token' in seg and 'hub_scopes' in seg)


def main():
    mod = load_server()
    test_version_and_timeout(mod)
    test_registry_target(mod)
    test_content_id(mod)
    test_probe_fast(mod)
    test_hub_token(mod)
    test_refresh_race(mod)
    test_state_fields(mod)
    test_concurrency(mod)
    print('\n' + '=' * 50)
    print('结果：%d 通过 / %d 失败' % (PASS, FAIL))
    print('=' * 50)
    return 1 if FAIL else 0


if __name__ == '__main__':
    raise SystemExit(main())
