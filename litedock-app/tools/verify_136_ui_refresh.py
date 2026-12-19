#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Web 1.0.40 专项：顶栏「可更新 N」+ 「全部检查」明确闭环。

覆盖：
 A. renderSummary 第 4 项改为「可更新」，数据取 updateSummary.available，
    不再显示宿主机名/Docker 版本（那两项在「关于」页已有）
 B. 可更新数 >0 用橙色 dot(pause)，=0 用灰色 dot(gray)
 C. btnCheckAll：检查中提示 → 明确「检查完成：发现 N 个 / 全部已是最新」
    → load(true) 立即刷新，不再只丢「稍后」
 D. 后端 /api/updates/refresh 同步等扫描完成，回传 available/checkedAt，
    且等待 busy 期间不会白扫（_update_busy 保护）
 E. 版本号与缓存版本号：APP_VERSION=1.0.40 / Dockerfile label / ?v=1041
 F. 「关于」页仍展示宿主机与 Docker API（信息未丢失）
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
APP_JS = os.path.join(ROOT, 'litedock', 'app', 'web', 'assets', 'app.js')
APP_CSS = os.path.join(ROOT, 'litedock', 'app', 'web', 'assets', 'app.css')
INDEX = os.path.join(ROOT, 'litedock', 'app', 'web', 'index.html')
SERVER = os.path.join(ROOT, 'litedock', 'app', 'server.py')
DOCKERFILE = os.path.join(ROOT, 'litedock', 'Dockerfile')

PASS = FAIL = 0


def ok(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  \u2713 ' + name + (('  [' + str(detail) + ']') if detail else ''))
    else:
        FAIL += 1
        print('  \u2718 ' + name + '  << ' + str(detail))


def main():
    global PASS, FAIL
    js = open(APP_JS, encoding='utf-8').read()
    css = open(APP_CSS, encoding='utf-8').read()
    html = open(INDEX, encoding='utf-8').read()
    srv = open(SERVER, encoding='utf-8').read()
    df = open(DOCKERFILE, encoding='utf-8').read()

    print('=== LiteDock 1.0.40 顶栏 + 检查闭环专项 ===\n')

    print('[A] 顶栏第 4 项 = 可更新 N')
    ok('A1 renderSummary 用 updateSummary 取 available',
       'var us = (state.data && state.data.updateSummary) || {}' in js and 'us.available' in js)
    ok('A2 第 4 项标签为「可更新」（1.0.40 改为可点击 stat）',
       '<span>可更新</span>' in js and 'id="statUpdate"' in js)
    ok('A3 顶栏不再显示宿主机名+版本',
       'esc(i.name || "Docker")' not in js and 'esc(i.version || "")' not in js)
    ok('A4 四项 stat 结构完整（运行中/已停止/镜像/可更新）',
       all(('label: "' + L + '"') in js for L in ('运行中', '已停止', '镜像')) and '<span>可更新</span>' in js)

    print('\n[B] 可更新数配色')
    ok('B1 有更新用 pause(橙) dot', 'var updCls = (us.available > 0) ? "pause" : "gray";' in js)
    ok('B2 CSS 定义 .stat .dot.pause',
       '.stat .dot.pause{background:var(--st-pause)}' in css)
    ok('B3 壁纸顶栏下 pause dot 有覆盖色',
       '.topbar.has-bg .stat .dot.pause{background:' in css)

    print('\n[C] btnCheckAll 明确闭环')
    ok('C1 点击先提示「正在检查」', '正在检查全部容器更新…' in js)
    ok('C2 检查完成按数量提示',
       '个可更新' in js and '全部已是最新' in js and '检查完成' in js)
    ok('C3 结果回来立即 load(true) 刷新',
       'return load(true);' in js and '刷新顶栏' in js)
    ok('C4 不再有「稍后显示结果」旧文案', '稍后显示结果' not in js)
    ok('C5 防重复点击（disabled 保护）', 'if (!b || b.disabled) return;' in js)

    print('\n[D] 后端 refresh 同步等扫描')
    ok('D1 refresh 端点等待 busy 结束',
       'if p == "/api/updates/refresh":' in srv and 'while time.time() < deadline:' in srv)
    ok('D2 用 _update_snapshot 读 busy',
       '_, _, busy = _update_snapshot()' in srv)
    ok('D3 返回 available 与 checkedAt',
       '"available": available' in srv and '"checkedAt": ts' in srv)
    ok('D4 完成后再 force 扫描一次',
       'scan_all_updates(force=True)' in srv)

    print('\n[E] 版本号一致性')
    ok('E1 APP_VERSION=1.0.42', 'APP_VERSION = "1.0.42"' in srv)
    ok('E2 Dockerfile label=1.0.42', 'org.opencontainers.image.version="1.0.42"' in df)
    ok('E3 前端资源版本号 ?v=1043',
       html.count('?v=1043') == 3 and '?v=1037' not in html, html.count('?v=1043'))

    print('\n[F] 关于页信息未丢失')
    ok('F1 关于页保留宿主机', '<span>宿主机</span>' in js and 'i.name' in js)
    ok('F2 关于页保留 Docker API', '<span>Docker API</span>' in js)

    print('\n' + '=' * 56)
    print('PASS=%d  FAIL=%d' % (PASS, FAIL))
    print('=' * 56)
    return 0 if FAIL == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
