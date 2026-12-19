#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Web 1.0.40 专项：后台更新检测兼容老 Docker API（极空间场景）。

现象：极空间 1.0.37-testfix「可更新」一直 0，但点卡片「升级」能真的升级。
根因：scan_all_updates 取容器旧镜像 ID 用 list 接口的 ImageID 字段，
      该字段仅 Docker API >= v1.41 返回；negotiate_api() 在老 daemon 协商到
      低版本 API → ImageID 全空 → bound="" → hasUpdate 恒 False。
      而 upgrade() 用 inspect 的 Image 字段（所有版本都有），所以升级正常。
修复：bound 取不到 ImageID 时，并发 inspect 补取（与 upgrade 同口径）。

本机无 Docker daemon，mock 注入后调真实 scan_all_updates 验证。
覆盖：
 A. list 无 ImageID + inspect 有 Image → 正确判出「有更新」（极空间复现并修复）
 B. 多容器各自 inspect 返回不同 Image → 独立判定，不串味
 C. inspect 也拿不到 → 保持无更新（不误报），不崩
 D. list 有 ImageID → 快路径，不发 inspect（老行为零回归）
 E. 静态契约：兜底函数存在且被 scan 调用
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
    spec = importlib.util.spec_from_file_location('ld_server_138', SERVER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def install_mocks(mod, *, containers, inspect_map, latest_id='sha256:NEWLATEST',
                  remote_dg='', local_dg=''):
    """containers: list 接口返回（可故意不带 ImageID）。
       inspect_map: cid -> {'Image': <绑定镜像ID>} 或 None（拿不到）。"""
    state = {'calls': [], 'inspected': []}

    def dkr_json(method, path, timeout=None, versioned=True, body=None, headers=None):
        state['calls'].append((method, path))
        if path.startswith('/containers/json'):
            return 200, containers
        if '/containers/' in path and path.endswith('/json'):
            cid = path.split('/containers/', 1)[1].rsplit('/json', 1)[0]
            state['inspected'].append(cid)
            v = inspect_map.get(cid)
            return (200, v) if v is not None else (500, {})
        return 200, {}

    def registry_remote_digest(image, proxy, hub_token=""):
        return remote_dg, ''

    def local_image_digest(image):
        return local_dg

    def local_image_id(image):
        # 摘要拿不到→pull 分支：pull 后本地 tag 的镜像 ID 即 latest
        return latest_id

    def pull_if_possible(image):
        state['calls'].append(('pull', image))
        return True, ''

    mod.dkr_json = dkr_json
    mod.registry_remote_digest = registry_remote_digest
    mod.local_image_digest = local_image_digest
    mod.local_image_id = local_image_id
    mod.pull_if_possible = pull_if_possible
    mod.load_config = lambda: {'registryProxy': '', 'updateCheckEnabled': True, 'updateCheckHours': 6}
    mod.is_self = lambda cid, name: False
    mod.backup_base = lambda name: False
    mod.resolve_image_ref = lambda x: x
    # 1.0.41：本专项只测绑定 ID 兜底，强制走 pull 路径（避免 content_id 真联网）
    mod.registry_reachable = lambda proxy, images=None, timeout=5.0: False
    mod.registry_remote_content_id = lambda *a, **k: ('', 'mock: force pull path')
    return state


def ctr_no_id(cid, image, name):
    """极空间老 API：list 接口不返回 ImageID 字段。"""
    return {'Id': cid, 'Names': ['/' + name], 'Image': image}


def ctr_with_id(cid, image, image_id, name):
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
    print('=== LiteDock 1.0.40 老 Docker API 更新检测兼容专项（极空间场景） ===\n')
    mod = load_server()

    # ---------- A. 极空间复现：list 无 ImageID ----------
    print('[场景 A] list 无 ImageID + inspect 有绑定 ID → 判出有更新')
    reset_cache(mod)
    st = install_mocks(
        mod,
        containers=[ctr_no_id('c1', 'jellyfin/jellyfin:10.11', 'jellyfin')],
        inspect_map={'c1': {'Image': 'sha256:OLDBOUND'}},
        latest_id='sha256:NEWLATEST',
    )
    snap = run_scan(mod)
    ok('A1 inspect 兜底被调用', 'c1' in st['inspected'], st['inspected'])
    ok('A2 判出有更新', snap['c1']['hasUpdate'] is True, snap['c1'])
    ok('A3 oldId=绑定旧 ID', snap['c1']['oldId'] == 'sha256:OLDBOUND', snap['c1']['oldId'])
    ok('A4 newId=最新 ID', snap['c1']['newId'] == 'sha256:NEWLATEST', snap['c1']['newId'])

    # ---------- B. 多容器各自 inspect ----------
    print('\n[场景 B] 3 容器各自 inspect 返回不同绑定 ID → 独立判定')
    reset_cache(mod)
    st = install_mocks(
        mod,
        containers=[
            ctr_no_id('c1', 'img/a:1', 'a'),
            ctr_no_id('c2', 'img/b:1', 'b'),
            ctr_no_id('c3', 'img/c:1', 'c'),
        ],
        inspect_map={
            'c1': {'Image': 'sha256:NEWLATEST'},   # 已最新 → 无更新
            'c2': {'Image': 'sha256:OLD2'},        # 旧 → 有更新
            'c3': {'Image': 'sha256:OLD3'},        # 旧 → 有更新
        },
        latest_id='sha256:NEWLATEST',
    )
    snap = run_scan(mod)
    ok('B1 三个容器都 inspect 了', set(st['inspected']) == {'c1', 'c2', 'c3'}, st['inspected'])
    ok('B2 c1 已最新→无更新', snap['c1']['hasUpdate'] is False, snap['c1']['hasUpdate'])
    ok('B3 c2 旧→有更新', snap['c2']['hasUpdate'] is True, snap['c2']['hasUpdate'])
    ok('B4 c3 旧→有更新', snap['c3']['hasUpdate'] is True, snap['c3']['hasUpdate'])

    # ---------- C. inspect 也拿不到 → 不误报不崩 ----------
    print('\n[场景 C] inspect 也拿不到绑定 ID → 保持无更新，不崩')
    reset_cache(mod)
    st = install_mocks(
        mod,
        containers=[ctr_no_id('c1', 'img/a:1', 'a')],
        inspect_map={'c1': None},
        latest_id='sha256:NEWLATEST',
    )
    snap = run_scan(mod)
    ok('C1 未误报（bound 空则无更新）', snap['c1']['hasUpdate'] is False, snap['c1'])
    ok('C2 扫描不崩，仍产出结果', 'c1' in snap, list(snap.keys()))

    # ---------- D. list 有 ImageID → 快路径，不发 inspect ----------
    print('\n[场景 D] list 带 ImageID → 走快路径不 inspect（老行为零回归）')
    reset_cache(mod)
    st = install_mocks(
        mod,
        containers=[ctr_with_id('c1', 'img/a:1', 'sha256:OLDBOUND', 'a')],
        inspect_map={},
        latest_id='sha256:NEWLATEST',
    )
    snap = run_scan(mod)
    ok('D1 未发 inspect', 'c1' not in st['inspected'], st['inspected'])
    ok('D2 仍判出有更新', snap['c1']['hasUpdate'] is True, snap['c1'])

    # ---------- E. 静态契约 ----------
    print('\n[场景 E] 静态契约')
    src = open(SERVER, encoding='utf-8').read()
    ok('E1 兜底函数存在', 'def _bound_image_id(cid, list_id):' in src)
    ok('E2 scan 调用兜底', 'fixmap.get(cid, "")) for cid, img, b in pairs' in src)
    ok('E3 兜底走 inspect Image', 'ins.get("Image")' in src)

    print('\n=== 结果：%d PASS / %d FAIL ===' % (PASS, FAIL))
    raise SystemExit(1 if FAIL else 0)


if __name__ == '__main__':
    main()
