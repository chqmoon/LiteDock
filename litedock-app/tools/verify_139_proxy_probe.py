#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Web 1.0.40 专项：代理连通性快探 + 摘要/pull 自动切换。

背景：用户代理有时开有时关。旧版每个镜像都先试 registry 摘要（12s 超时），
      极空间 89 个镜像逐个超时 → "要很久"。配了代理但代理关着同样慢。
修复：每轮扫描前只快探一次（约 2s）决定整轮模式：
      通 → 摘要模式（秒级）；不通 → 跳过摘要直接 pull 复核（与升级同口径）。
      用户配一次代理地址即可，开关代理全自动适配，无需手改配置。

本机无 Docker daemon，mock 注入后调真实函数验证。覆盖：
 A. registry_reachable 真通/真不通/HTTP错误/异常 四种返回
 B. 快探通 → use_digest=True → 走摘要模式（不 pull）
 C. 快探不通 → use_digest=False → 直接 pull 复核（不调摘要）
 D. 代理关（配了地址但快探不通）→ 自动降级 pull，结果仍正确
 E. _net_mode 正确记录三种模式，API 字段带出
 F. 静态契约：函数/参数/调用齐全
"""
import os
import importlib.util

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
SERVER = os.path.join(ROOT, 'litedock', 'app', 'server.py')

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
    spec = importlib.util.spec_from_file_location('ld_server_139', SERVER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeResp:
    def read(self, n):
        return b'x'


def reset(mod):
    with mod._update_lock:
        mod._update_cache.clear()
        mod._update_ts = 0
        mod._update_busy = False
        mod._net_mode = 'unknown'


def section(title):
    print('\n' + title)


# ---------- A. registry_reachable 快探本身 ----------
def test_reachable(mod):
    section('A. registry_reachable 快探四种结果')
    import urllib.error

    # 真通：opener.open 返回对象
    class OpenerOK:
        def open(self, url, timeout=None):
            return FakeResp()
    mod._registry_opener = lambda proxy: OpenerOK()
    ok('A1 真通返回 True', mod.registry_reachable('') is True)

    # HTTP 错误（401/404）：也算网络通
    class OpenerHTTP:
        def open(self, url, timeout=None):
            raise urllib.error.HTTPError(url, 401, 'Unauthorized', {}, None)
    mod._registry_opener = lambda proxy: OpenerHTTP()
    ok('A2 HTTP401 视为通', mod.registry_reachable('') is True)

    # 连接异常：不通
    class OpenerFail:
        def open(self, url, timeout=None):
            raise OSError('connection refused')
    mod._registry_opener = lambda proxy: OpenerFail()
    ok('A3 连接失败返回 False', mod.registry_reachable('') is False)

    # 代理地址被传入 opener
    seen = []
    class OpenerSpy:
        def open(self, url, timeout=None):
            seen.append((url, timeout))
            return FakeResp()
    mod._registry_opener = lambda proxy: (seen.append(proxy) or OpenerSpy())
    mod.registry_reachable('http://1.2.3.4:7897')
    ok('A4 代理地址传入 opener', seen[0] == 'http://1.2.3.4:7897', seen[0])
    ok('A5 快探超时约 5s', seen[1][1] == 5.0, seen[1][1])


# ---------- 通用 mock：可控快探结果 ----------
def install_scan_mocks(mod, *, reachable, proxy='', remote_dg='', local_dg='',
                       latest='sha256:NEWLATEST', bound='sha256:OLDBOUND'):
    state = {'digest_calls': [], 'pull_calls': [], 'probe_args': []}

    def dkr_json(method, path, timeout=None, versioned=True, body=None, headers=None):
        if path.startswith('/containers/json'):
            return 200, [{'Id': 'c1', 'Names': ['/app1'], 'Image': 'nginx:latest', 'ImageID': bound}]
        return 200, {}

    def registry_remote_digest(image, prox, hub_token=""):
        state['digest_calls'].append((image, prox))
        return remote_dg, ''

    def local_image_digest(image):
        return local_dg

    def local_image_id(image):
        return latest

    def pull_if_possible(image):
        state['pull_calls'].append(image)
        return True, ''

    orig_probe = mod.probe_image_once

    def probe_spy(image, prox, use_digest=True, hub_token="", platform=None):
        state['probe_args'].append((image, prox, use_digest))
        # 1.0.41：新签名多两个参数；摘要模式下 content_id 会先读远端 manifest，
        # 这里用摘要mock模拟"内容ID读不到→走摘要兜底"，保持旧断言语义。
        mod.registry_remote_content_id = lambda *a, **k: ('', 'mock no cid')
        return orig_probe(image, prox, use_digest, hub_token, platform)

    mod.dkr_json = dkr_json
    mod.registry_remote_digest = registry_remote_digest
    mod.local_image_digest = local_image_digest
    mod.local_image_id = local_image_id
    mod.pull_if_possible = pull_if_possible
    mod.probe_image_once = probe_spy
    mod.registry_reachable = lambda p, imgs=None, timeout=2.0: reachable
    mod.load_config = lambda: {'registryProxy': proxy, 'updateCheckEnabled': True, 'updateCheckHours': 6}
    mod.is_self = lambda cid, name: False
    mod.backup_base = lambda name: False
    mod.resolve_image_ref = lambda x: x
    return state


def do_scan(mod):
    mod.scan_all_updates(force=True)
    snap, ts, _ = mod._update_snapshot()
    return snap


# ---------- B/C/D. 模式切换 ----------
def test_mode_switch(mod):
    section('B. 快探通 → 摘要模式（秒级，不 pull）')
    reset(mod)
    st = install_scan_mocks(mod, reachable=True, remote_dg='DIGEST_SAME', local_dg='DIGEST_SAME')
    snap = do_scan(mod)
    ok('B1 use_digest=True 传入', st['probe_args'][0][2] is True, st['probe_args'])
    ok('B2 调用了摘要探测', len(st['digest_calls']) == 1, st['digest_calls'])
    ok('B3 未调用 pull（摘要一致免拉）', len(st['pull_calls']) == 0, st['pull_calls'])
    ok('B4 netMode=digest-direct', mod._net_mode_snapshot() == 'digest-direct', mod._net_mode_snapshot())
    ok('B5 hasUpdate 判定仍工作', 'hasUpdate' in snap.get('c1', {}), snap.get('c1'))

    section('C. 快探不通 → 直接 pull 复核（跳过摘要超时）')
    reset(mod)
    st = install_scan_mocks(mod, reachable=False)
    snap = do_scan(mod)
    ok('C1 use_digest=False 传入', st['probe_args'][0][2] is False, st['probe_args'])
    ok('C2 未调用摘要探测（省 12s）', len(st['digest_calls']) == 0, st['digest_calls'])
    ok('C3 调用了 pull 复核', len(st['pull_calls']) == 1, st['pull_calls'])
    ok('C4 netMode=pull', mod._net_mode_snapshot() == 'pull', mod._net_mode_snapshot())
    ok('C5 有更新仍能判出', snap.get('c1', {}).get('hasUpdate') is True, snap.get('c1'))

    section('D. 配了代理但代理关着 → 自动降级 pull')
    reset(mod)
    st = install_scan_mocks(mod, reachable=False, proxy='http://192.168.1.5:7897')
    snap = do_scan(mod)
    ok('D1 代理关 → use_digest=False', st['probe_args'][0][2] is False, st['probe_args'])
    ok('D2 代理地址仍传入 probe', st['probe_args'][0][1] == 'http://192.168.1.5:7897', st['probe_args'])
    ok('D3 未调摘要', len(st['digest_calls']) == 0, st['digest_calls'])
    ok('D4 结果正确', snap.get('c1', {}).get('hasUpdate') is True, snap.get('c1'))
    ok('D5 netMode=pull', mod._net_mode_snapshot() == 'pull', mod._net_mode_snapshot())

    section('E. 代理开 → digest-proxy 模式')
    reset(mod)
    st = install_scan_mocks(mod, reachable=True, proxy='http://192.168.1.5:7897',
                            remote_dg='DIGEST_SAME', local_dg='DIGEST_SAME')
    do_scan(mod)
    ok('E1 netMode=digest-proxy', mod._net_mode_snapshot() == 'digest-proxy', mod._net_mode_snapshot())
    ok('E2 摘要探测带代理', st['digest_calls'][0][1] == 'http://192.168.1.5:7897', st['digest_calls'])


# ---------- F. 静态契约 ----------
def test_contract(mod):
    section('F. 静态契约')
    src = open(SERVER, encoding='utf-8').read()
    ok('F1 registry_reachable 函数存在', 'def registry_reachable(' in src)
    ok('F2 probe_image_once 保留 use_digest 参数', 'def probe_image_once(image, proxy, use_digest=True, hub_token' in src)
    ok('F3 scan 每轮调用快探', 'registry_reachable(proxy, uniq)' in src)
    ok('F4 快探结果传 probe', 'probe_image_once(im, proxy, use_digest' in src)
    ok('F5 _net_mode_snapshot 存在', hasattr(mod, '_net_mode_snapshot'))
    ok('F6 updateSummary 带 netMode', '"netMode": _net_mode_snapshot()' in src)
    ok('F7 快探默认超时 5s', 'timeout=5.0' in src)


def main():
    mod = load_server()
    test_reachable(mod)
    test_mode_switch(mod)
    test_contract(mod)
    print('\n=== 结果: %d PASS / %d FAIL ===' % (PASS, FAIL))
    raise SystemExit(1 if FAIL else 0)


if __name__ == '__main__':
    main()
