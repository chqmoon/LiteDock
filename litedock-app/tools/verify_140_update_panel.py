#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Web 1.0.40 专项：独立更新板块 + 代理检测按钮 + 去横幅 + 第三方 registry 快探。

覆盖：
 A. _registry_host 解析（Docker Hub / ghcr.io / quay.io / 私有仓库:5000）
 B. registry_reachable 按实际镜像探测对应 registry（不再写死 Docker Hub）
 C. 代理测试端点 handler 逻辑（reachable/message/不保存配置）
 D. 前端：独立「更新」tab 位置在图标与备份之间、旧小节已移出
 E. 前端：横幅已移除、顶栏可更新项可点击定位
 F. 静态契约
"""
import os
import importlib.util

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
SERVER = os.path.join(ROOT, 'litedock', 'app', 'server.py')
APPJS = os.path.join(ROOT, 'litedock', 'app', 'web', 'assets', 'app.js')
APPCSS = os.path.join(ROOT, 'litedock', 'app', 'web', 'assets', 'app.css')
INDEX = os.path.join(ROOT, 'litedock', 'app', 'web', 'index.html')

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


def section(t):
    print('\n' + t)


def load_server():
    spec = importlib.util.spec_from_file_location('ld_server_140', SERVER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeResp:
    def read(self, n):
        return b'x'


def main():
    mod = load_server()

    section('A. _registry_host 解析')
    host = mod._registry_host
    ok('A1 Docker Hub 裸名', host('nginx:latest') == 'registry-1.docker.io', host('nginx:latest'))
    ok('A2 Docker Hub 带命名空间', host('stark324/litedock:1.0.40') == 'registry-1.docker.io', host('stark324/litedock:1.0.40'))
    ok('A3 ghcr.io', host('ghcr.io/user/img:v1') == 'ghcr.io', host('ghcr.io/user/img:v1'))
    ok('A4 quay.io', host('quay.io/org/img:tag') == 'quay.io', host('quay.io/org/img:tag'))
    ok('A5 私有仓库带端口', host('reg.local:5000/team/app:1') == 'reg.local:5000', host('reg.local:5000/team/app:1'))
    ok('A6 localhost', host('localhost:5000/app') == 'localhost:5000', host('localhost:5000/app'))

    section('B. registry_reachable 按实际镜像探测')
    import urllib.error
    seen_urls = []

    class OpenerSpy:
        def open(self, url, timeout=None):
            seen_urls.append(url)
            if 'ghcr.io' in url:
                raise OSError('unreachable')
            return FakeResp()

    mod._registry_opener = lambda proxy: OpenerSpy()
    # 只有 ghcr.io 镜像 → 探 ghcr.io/v2/，不通 → False
    r = mod.registry_reachable('', ['ghcr.io/user/img:v1'])
    ok('B1 ghcr 不通返回 False', r is False, r)
    ok('B2 探测 URL 是 ghcr.io/v2/', any('ghcr.io/v2/' in u for u in seen_urls), seen_urls)
    ok('B3 未探测 Docker Hub', not any('auth.docker.io' in u for u in seen_urls), seen_urls)

    # 混合：ghcr 不通 + docker hub 通 → 任一可达即 True
    seen_urls.clear()
    r = mod.registry_reachable('', ['ghcr.io/user/img:v1', 'nginx:latest'])
    ok('B4 混合任一可达返回 True', r is True, r)
    ok('B5 探了 Docker Hub token', any('auth.docker.io' in u for u in seen_urls), seen_urls)

    section('C. 代理测试端点静态契约')
    src = open(SERVER, encoding='utf-8').read()
    ok('C1 端点存在', 'if p == "/api/proxy/test":' in src)
    ok('C2 读输入框当前值', 'get("proxy")' in src)
    ok('C3 不写配置（测试端点无 save）', src.count('/api/proxy/test') == 1)
    ok('C4 返回 reachable/elapsed', '"reachable": reachable' in src and '"elapsed"' in src)
    ok('C5 测试超时 5s', 'registry_reachable(test_proxy, images, timeout=5.0)' in src)

    section('D. 前端：独立更新 tab')
    idx = open(INDEX, encoding='utf-8').read()
    js = open(APPJS, encoding='utf-8').read()
    css = open(APPCSS, encoding='utf-8').read()
    i_icon = idx.find('data-tab="icon"')
    i_update = idx.find('data-tab="update"')
    i_backup = idx.find('data-tab="backup"')
    ok('D1 更新 tab 存在', i_update > 0)
    ok('D2 位于图标与备份之间', i_icon < i_update < i_backup, (i_icon, i_update, i_backup))
    ok('D3 更新 tab 渲染分支存在', 'state.tab === "update"' in js)
    ok('D4 旧外观小节已移出', '外观' in js and js.count('<h3>更新检测</h3>') == 0, js.count('<h3>更新检测</h3>'))
    ok('D5 检测状态含模式/时间/数量', '当前模式' in js and '上次检测' in js and '可更新' in js)
    ok('D6 代理检测按钮存在', 'id="btnTestProxy"' in js)
    ok('D7 立即检查按钮存在', 'id="btnCheckAllDrawer"' in js)

    section('E. 前端：去横幅 + 顶栏可点')
    ok('E1 renderUpdateBanner 已移除', 'function renderUpdateBanner' not in js)
    ok('E2 update-banner CSS 已移除', '.update-banner' not in css)
    ok('E3 顶栏可更新项可点击', 'id="statUpdate"' in js and 'stat-clickable' in js)
    ok('E4 点击定位函数存在', 'function scrollToFirstUpdate' in js)
    ok('E5 点击事件绑定', 'closest("#statUpdate")' in js)
    ok('E6 顶栏 has-upd 高亮样式', '.stat-clickable.has-upd b' in css)

    section('F. 版本与资源')
    ok('F1 APP_VERSION 1.0.43', 'APP_VERSION = "1.0.43"' in src)
    ok('F2 资源 1044', '?v=1044' in idx)

    print('\n=== 结果: %d PASS / %d FAIL ===' % (PASS, FAIL))
    raise SystemExit(1 if FAIL else 0)


if __name__ == '__main__':
    main()
