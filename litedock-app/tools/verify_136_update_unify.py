#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Web 1.0.36 专项：更新提示判定口径统一（治本）。

背景：edock-jellyfin 卡片挂「新镜像」徽标，点升级却提示「镜像已是最新，无需重建」。
根因是徽标用 registry manifest 摘要比对，升级用「容器绑定镜像 ID vs pull 后本地
tag 镜像 ID」比对，两把尺子在「摘要变了但内容没变」（多架构重签/重排）时结论相反。

治本：徽标改为与升级同口径——hasUpdate = 容器 ImageID != probe 出的 latestId；
摘要退化为快速预筛（一致则免 pull）。

本机无 Docker daemon，采用 mock 注入模块级依赖后直接调用真实函数验证。
覆盖：
 A. 摘要变但内容没变 → 不误报（复现并修复截图场景）
 B. 真有更新 → 仍能识别
 C. 摘要一致但本地已 pull 新镜像、容器未重建 → 识别为有更新（不漏报）
 D. 摘要一致且容器已用最新 → 无更新
 E. 多容器共享镜像、绑定不同 ID → 各自独立判定
 F. upgrade changed=False 清掉缓存徽标；changed=True 不残留
 G. 静态契约：前端注入字段 / config 结构未变
"""
import os
import sys
import importlib.util

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
SERVER = os.path.join(ROOT, 'litedock', 'app', 'server.py')
APP_JS = os.path.join(ROOT, 'litedock', 'app', 'web', 'assets', 'app.js')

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
    spec = importlib.util.spec_from_file_location('ld_server_136', SERVER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def install_mocks(mod, *, containers, remote_dg, local_dg, id_before, id_after,
                  pull_ok=True, inspect=None):
    """把 server 模块级依赖替换为可控桩。"""
    state = {'calls': [], 'pulled': []}

    def dkr_json(method, path, timeout=None, versioned=True, body=None, headers=None):
        state['calls'].append((method, path))
        if path.startswith('/containers/json'):
            return 200, containers
        if path.startswith('/containers/') and path.endswith('/json') and isinstance(inspect, dict):
            return 200, inspect
        return 200, {}

    def registry_remote_digest(image, proxy, hub_token=''):
        state['calls'].append(('remote_digest', image))
        return remote_dg(image) if callable(remote_dg) else remote_dg, ''

    def local_image_digest(image):
        return local_dg(image) if callable(local_dg) else local_dg

    _ids = {'n': 0}

    def local_image_id(image):
        # 第一次调用是 pull 前的 old_id，pull 之后返回 id_after
        if state['pulled']:
            return id_after(image) if callable(id_after) else id_after
        return id_before(image) if callable(id_before) else id_before

    def pull_if_possible(image):
        state['pulled'].append(image)
        state['calls'].append(('pull', image))
        return (True, '') if pull_ok else (False, 'offline')

    mod.dkr_json = dkr_json
    mod.registry_remote_digest = registry_remote_digest
    mod.local_image_digest = local_image_digest
    mod.local_image_id = local_image_id
    mod.pull_if_possible = pull_if_possible
    mod.load_config = lambda: {'registryProxy': '', 'updateCheckEnabled': True, 'updateCheckHours': 6}
    mod.is_self = lambda cid, name: False
    mod.backup_base = lambda name: False
    mod.resolve_image_ref = lambda x: x
    # 1.0.41 起扫描先快探、再读远端 content ID；本专项只验证判定口径，
    # 强制走「摘要预筛」分支（content ID 读不到 → 摘要对比），避免真联网。
    mod.registry_reachable = lambda proxy, images=None, timeout=5.0: True
    mod.registry_remote_content_id = lambda *a, **k: ('', 'mock: force digest fallback')
    return state


def ctr(cid, image, image_id, name):
    return {'Id': cid, 'Names': ['/' + name], 'Image': image, 'ImageID': image_id}


def reset_cache(mod):
    with mod._update_lock:
        mod._update_cache.clear()
        mod._update_ts = 0
        mod._update_busy = False


def run_scan(mod):
    mod.scan_all_updates(force=True)
    snap, ts, busy = mod._update_snapshot()
    return snap


def main():
    global PASS, FAIL
    print('=== LiteDock 1.0.36 更新判定口径统一专项（本地 mock） ===\n')
    mod = load_server()

    # ---------- A. 截图场景：摘要变但内容没变 ----------
    print('[场景 A] 摘要变了但镜像内容没变 → 不应误报（jellyfin 复现）')
    reset_cache(mod)
    st = install_mocks(
        mod,
        containers=[ctr('cid-jelly', 'jellyfin/jellyfin:10.11.0', 'sha256:AAAA1111', 'edock-jellyfin')],
        remote_dg='sha256:NEWMANIFEST',
        local_dg='sha256:OLDMANIFEST',
        id_before='sha256:AAAA1111',
        id_after='sha256:AAAA1111',   # pull 后内容 ID 不变（关键）
    )
    snap = run_scan(mod)
    ok('A1 jellyfin 不再挂「新镜像」徽标', snap['cid-jelly']['hasUpdate'] is False,
       snap['cid-jelly'])
    ok('A2 仍走 pull 复核（摘要不同触发）', ('pull', 'jellyfin/jellyfin:10.11.0') in st['calls'])
    ok('A3 判定口径 oldId=newId', snap['cid-jelly']['oldId'] == snap['cid-jelly']['newId'])

    # ---------- B. 真有更新 ----------
    print('\n[场景 B] 远端真有新镜像 → 应能识别')
    reset_cache(mod)
    install_mocks(
        mod,
        containers=[ctr('cid-ng', 'nginx:1.27', 'sha256:OLD2222', 'web')],
        remote_dg='sha256:NEWMANIFEST2',
        local_dg='sha256:OLDMANIFEST2',
        id_before='sha256:OLD2222',
        id_after='sha256:NEW3333',   # pull 后内容 ID 变了
    )
    snap = run_scan(mod)
    ok('B1 真更新识别为有更新', snap['cid-ng']['hasUpdate'] is True, snap['cid-ng'])
    ok('B2 oldId/newId 不同', snap['cid-ng']['oldId'] != snap['cid-ng']['newId'])

    # ---------- C. 摘要一致，但本地已 pull 新镜像、容器未重建 ----------
    print('\n[场景 C] 摘要一致 + 本地已 pull 新镜像、容器未重建 → 不漏报')
    reset_cache(mod)
    st = install_mocks(
        mod,
        containers=[ctr('cid-c', 'repo:tag', 'sha256:BOUNDOLD', 'svc')],
        remote_dg='sha256:SAMEDIGEST',
        local_dg='sha256:SAMEDIGEST',   # 摘要一致 → 免 pull 预筛
        id_before='sha256:LOCALNEW',
        id_after='sha256:LOCALNEW',
    )
    snap = run_scan(mod)
    ok('C1 容器未重建仍识别为有更新', snap['cid-c']['hasUpdate'] is True, snap['cid-c'])
    ok('C2 摘要一致时免 pull', not any(x[0] == 'pull' for x in st['calls']), st['calls'])
    ok('C3 标记为 digest 快速预筛', snap['cid-c']['mode'] == 'digest')

    # ---------- D. 摘要一致且容器已用最新 ----------
    print('\n[场景 D] 摘要一致 + 容器已是最新镜像 → 无更新')
    reset_cache(mod)
    install_mocks(
        mod,
        containers=[ctr('cid-d', 'repo:tag', 'sha256:SAMEID', 'svc2')],
        remote_dg='sha256:SAMEDIGEST',
        local_dg='sha256:SAMEDIGEST',
        id_before='sha256:SAMEID',
        id_after='sha256:SAMEID',
    )
    snap = run_scan(mod)
    ok('D1 已是最新无徽标', snap['cid-d']['hasUpdate'] is False, snap['cid-d'])

    # ---------- E. 多容器共享镜像，绑定不同 ID ----------
    print('\n[场景 E] 同一镜像、两个容器绑定不同 ID → 各自独立判定')
    reset_cache(mod)
    install_mocks(
        mod,
        containers=[
            ctr('cid-e-old', 'shared:tag', 'sha256:OLDBOUND', 'a'),
            ctr('cid-e-new', 'shared:tag', 'sha256:NEWBOUND', 'b'),
        ],
        remote_dg='sha256:SAMEDIGEST',
        local_dg='sha256:SAMEDIGEST',
        id_before='sha256:NEWBOUND',
        id_after='sha256:NEWBOUND',
    )
    snap = run_scan(mod)
    ok('E1 绑旧 ID 的容器有更新', snap['cid-e-old']['hasUpdate'] is True, snap['cid-e-old'])
    ok('E2 绑新 ID 的容器无更新', snap['cid-e-new']['hasUpdate'] is False, snap['cid-e-new'])

    # ---------- F. upgrade 后缓存徽标清理 ----------
    print('\n[场景 F] upgrade changed=False 清徽标 / changed=True 不残留')
    reset_cache(mod)
    inspect = {
        'Id': 'cid-f', 'Name': '/svc-f',
        'Config': {'Image': 'img:tag'},
        'Image': 'sha256:SAMEID',
        'HostConfig': {}, 'NetworkSettings': {'Networks': {}}, 'State': {'Running': True},
    }
    st = install_mocks(
        mod,
        containers=[],
        remote_dg='', local_dg='',
        id_before='sha256:SAMEID', id_after='sha256:SAMEID',
        inspect=inspect,
    )
    with mod._update_lock:
        mod._update_cache['cid-f'] = {'hasUpdate': True, 'message': '发现新镜像'}
    res = mod.upgrade('cid-f')
    snap, _, _ = mod._update_snapshot()
    ok('F1 changed=False 返回 correct', res.get('changed') is False and res.get('ok') is True, res)
    ok('F2 缓存徽标被清除', snap['cid-f']['hasUpdate'] is False, snap['cid-f'])
    ok('F3 缓存文案归位', snap['cid-f']['message'] == '已是最新版本', snap['cid-f'])

    # ---------- G. 静态契约 ----------
    print('\n[场景 G] 静态契约：前端字段 / 源码结构未变')
    server_src = open(SERVER, encoding='utf-8').read()
    app_js = open(APP_JS, encoding='utf-8').read()
    ok('G1 build_containers 仍注入 hasUpdate/tag/mode/checkedAt',
       all(k in server_src for k in ['"hasUpdate": bool(u.get("hasUpdate"))',
                                     '"tag": u.get("tag", "")',
                                     '"mode": u.get("mode", "")',
                                     '"checkedAt": u.get("checkedAt", 0)']))
    ok('G2 scan 用 ImageID 作为容器绑定 ID',
       'c.get("ImageID") or ""' in server_src and 'pairs.append((c.get("Id", ""), img, bound))' in server_src)
    ok('G3 scan 判定为 bound != latest',
       'has = bool(bound and latest and bound != latest)' in server_src)
    ok('G4 probe 不再自带 hasUpdate 判定',
       '"hasUpdate": has, "image": image, "tag": tag,\n                "oldId": local_dg' not in server_src)
    ok('G5 前端仍读 c.update.hasUpdate', 'update' in app_js and 'hasUpdate' in app_js)
    ok('G6 changed=True 触发重扫',
       'threading.Thread(target=scan_all_updates, args=(True,), daemon=True).start()' in server_src)

    print('\n' + '=' * 56)
    print('PASS=%d  FAIL=%d' % (PASS, FAIL))
    print('=' * 56)
    return 0 if FAIL == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
