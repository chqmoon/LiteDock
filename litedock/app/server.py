#!/usr/bin/env python3
"""
LiteDock - 极简本地容器管理面板
零第三方依赖：Python 标准库直连 Docker Engine Unix Socket。

API:
  GET  /api/state                     容器列表 + Docker 概况 + 外观配置
  GET  /api/info                      Docker 概况
  POST /api/container/<id>/<action>  start | stop | restart | pause | unpause
  GET  /api/container/<id>/logs      最近日志
  POST /api/container/<id>/check     检查镜像更新（只 pull + 比对，不重建）
  POST /api/container/<id>/upgrade   升级镜像并重建容器（保留旧容器备份，失败回滚）
  POST /api/project/<proj>/<action>  批量启停 Compose 项目 start | stop | restart（依赖拓扑排序）
  GET  /api/backups                  列出升级备份容器（已从主列表隐藏）
  POST /api/backup/<id>/rollback     用备份回退（当前版本改名 newer 保留）
  POST /api/backup/<id>/delete       永久删除一个升级备份容器
  GET  /api/config                   读取外观配置
  POST /api/config                   保存外观配置
  POST /api/upload?kind=...          上传壁纸/图标/卡片背景图
  GET  /api/assets                   列出内置 + 已上传的图标与壁纸
  GET  /media/<kind>/<file>          上传的静态资源
  GET  /                             前端页面
"""
import base64
import hmac
import io
import json
import mimetypes
import os
import re
import socket
import http.client
import threading
import time
import traceback
import urllib.parse
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DOCKER_SOCK = os.environ.get("DOCKER_SOCK", "/var/run/docker.sock")
API = "/v1.41"
DATA_DIR = os.environ.get("DATA_DIR", "/app/data")
WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
PORT = int(os.environ.get("PORT", "8000"))
CONFIG_FILE = os.path.join(DATA_DIR, "config.json")
UPLOAD_DIR = os.path.join(DATA_DIR, "uploads")
APP_VERSION = "1.0.44"

# 访问密码（部署时通过环境变量设定）。留空 = 不启用门禁（兼容现状）。
# 启用后，所有 /api/* 请求必须带正确的 X-LiteDock-Token 头，否则返回 401。
ACCESS_PASSWORD = (os.environ.get("ACCESS_PASSWORD") or "").strip()
AUTH_HEADER = "X-LiteDock-Token"
# 1.0.27：可选的对外主机名，仅用于启动日志打印完整访问地址（http://<host>:<hostPort>）。
# 容器内无法可靠得知 NAS 局域网 IP，故允许部署者在 compose 里写死这个值；留空则显示占位提示。
PUBLIC_HOST = (os.environ.get("LITEDOCK_PUBLIC_HOST") or "").strip()

DEFAULT_CONFIG = {
    "title": "LiteDock",
    "subtitle": "NAS容器管理",
    "wallpaper": "/assets/wallpapers/aurora.jpg",
    "wallpaperBlur": 0,
    "wallpaperMask": 0.18,
    "wallpaperBrightness": 1.0,
    "cardOpacity": 0.68,
    "cardRadius": 20,
    "accent": "#7c8cff",
    "columns": 3,
    "compact": False,
    # 1.0.33：外观模式。custom=自定义（壁纸/分组背景/卡片/强调色全可调，现状行为）；
    # theme=主题模式（视觉由预设主题统一接管，锁定纯外观项，功能设置不受影响）。
    # 主题模式只在渲染层接管，不覆盖任何自定义配置 —— 切回 custom 原样恢复。
    "appearanceMode": "custom",
    "theme": "obsidian",   # 预设主题 key（1.0.34 六套：obsidian/mica/neon/citrus/graphite/ink；旧 key 兼容映射）
    # 1.0.35：后台更新检测。updateCheckEnabled=开启周期扫描；updateCheckHours=周期小时。
    # registryProxy=可选 HTTP 代理地址（如 http://192.168.1.5:7897），用于直连 registry
    # 被墙的环境查 manifest 摘要；留空则先直连、失败自动降级 docker pull 比对。通用版不写死地址。
    "updateCheckEnabled": True,
    "updateCheckHours": 6,
    "registryProxy": "",
    # 1.0.3：新部署默认把全部容器集中到「常用服务」；groupMode=project 恢复旧行为
    "groups": {"tools": {"label": "常用服务", "accent": "#7c8cff", "blur": 6,
                        "mask": 0.12, "image": "", "order": 0}},
    "groupMode": "single",     # single=集中 / project=按 Compose 项目自动分组
    "collapseProjects": True,  # 同一项目 >=2 容器时合并为一张卡片
    "expandedProjects": [],    # ["<groupKey>::<project>"]
    "collapsedGroups": [],     # 1.0.7 整组收起的分组 key（收起后只留标题栏）
    "containerGroups": {}, # containerName -> groupKey
    "icons": {},           # containerName -> url
    "hidden": [],          # 隐藏的容器名
    "cardBackgrounds": {}, # containerName -> {image, blur, mask}（1.0.1 单卡片背景）
    "topbar": {"image": "", "blur": 6, "mask": 0.3},  # 1.0.5 顶部状态栏背景
    "links": {},           # containerName -> 内网自定义快捷访问 URL（1.0.1）
    "linksWan": {},        # containerName -> 外网（反代）快捷访问 URL（1.0.14）
    # 1.0.15 起不再暴露到设置界面（对多数人无用且易填错），保留默认值兼容旧配置
    "httpsPorts": [443, 5001, 8443, 9443],  # 这些宿主端口自动用 https:// 打开
    "configVersion": 3,        # 配置结构版本，用于默认值迁移（非外观项）
}

for _d in (DATA_DIR, UPLOAD_DIR, os.path.join(UPLOAD_DIR, "wallpaper"),
           os.path.join(UPLOAD_DIR, "icon"), os.path.join(UPLOAD_DIR, "card")):
    os.makedirs(_d, exist_ok=True)

_config_lock = threading.Lock()


# ---------------------------------------------------------------- Docker API
class DockerHTTP(http.client.HTTPConnection):
    def __init__(self, sock_path, timeout=30):
        super().__init__("localhost", timeout=timeout)
        self.sock_path = sock_path

    def connect(self):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(self.timeout)
        s.connect(self.sock_path)
        self.sock = s


def dkr(method, path, body=None, timeout=30, headers=None, versioned=True):
    conn = DockerHTTP(DOCKER_SOCK, timeout)
    hdr = dict(headers or {})
    payload = None
    if body is not None:
        payload = json.dumps(body).encode("utf-8")
        hdr["Content-Type"] = "application/json"
    try:
        conn.request(method, (API if versioned else "") + path, body=payload, headers=hdr)
        resp = conn.getresponse()
        raw = resp.read()
        return resp.status, raw
    finally:
        conn.close()


def dkr_json(method, path, body=None, timeout=30, headers=None, versioned=True):
    st, raw = dkr(method, path, body, timeout, headers, versioned)
    try:
        return st, json.loads(raw.decode("utf-8", "replace")) if raw else None
    except Exception:
        return st, {"raw": raw.decode("utf-8", "replace")[:2000]}


def negotiate_api():
    """跨 NAS 兼容：新版 Docker 会提高最低 API 版本，固定 v1.41 可能被拒绝。

    先用 v1.41 探活；若被拒，则读不带版本前缀的 /version（所有 daemon 都支持），
    改用 daemon 自己声明的 ApiVersion。老设备/QTS 上 v1.41 可用 ⇒ 行为零变化。
    """
    global API
    try:
        st, _ = dkr_json("GET", "/version", timeout=5)
        if st == 200:
            return
        st2, info = dkr_json("GET", "/version", timeout=5, versioned=False)
        av = str((info or {}).get("ApiVersion", "")) if st2 == 200 else ""
        if re.match(r"^[0-9]+\.[0-9]+$", av):
            API = "/v" + av
            print("Docker API 版本协商：v1.41 不受支持，已切换到 %s" % API, flush=True)
    except Exception as e:
        print("Docker API 版本协商跳过：%s" % e, flush=True)


def split_image(image):
    """'ghcr.io/foo/bar:1.2' -> ('ghcr.io/foo/bar', '1.2')"""
    if "@sha256:" in image:
        return image.split("@sha256:", 1)[0], "latest"
    last = image.rsplit("/", 1)[-1]
    if ":" in last:
        repo, tag = image.rsplit(":", 1)
        return repo, tag
    return image, "latest"


def short_image(image):
    name = image.rsplit("/", 1)[-1]
    return name.split("@sha256:")[0]


_image_id_map_cache = {"ts": 0, "map": {}, "repo_map": {}}
_IMAGE_MAP_TTL = 15  # 秒；镜像列表不常变，容许短暂陈旧


def _image_id_map():
    """两组映射（带 TTL 缓存，容器列表只需一次 /images/json）：
    map:      镜像 ID -> 可读 repo:tag（RepoTags 只取非 <none> 的）
    repo_map: 镜像 ID -> repo 名（即使 tag 是 <none> 也记录，供反查兜底）"""
    import time as _t
    now = _t.time()
    if _image_id_map_cache["map"] and now - _image_id_map_cache["ts"] < _IMAGE_MAP_TTL:
        return _image_id_map_cache["map"], _image_id_map_cache["repo_map"]
    m, rm = {}, {}
    try:
        st, imgs = dkr_json("GET", "/images/json", timeout=10)
        if st == 200 and isinstance(imgs, list):
            for im in imgs:
                if not isinstance(im, dict):
                    continue
                iid = im.get("Id") or ""
                if not iid:
                    continue
                tags = [t for t in (im.get("RepoTags") or []) if t and "<none>" not in t]
                if tags:
                    m[iid] = tags[0]
                # <none> tag 的镜像：从 RepoDigests 取 repo 名（repo@sha256:...）
                if not tags:
                    for dg in (im.get("RepoDigests") or []):
                        if "@sha256:" in dg:
                            rm[iid] = dg.split("@sha256:", 1)[0]
                            break
    except Exception:
        pass
    if m or rm:
        _image_id_map_cache.update({"ts": now, "map": m, "repo_map": rm})
    return m, rm


def resolve_image_ref(image):
    """把容器引用的真实镜像名解析出来。

    Compose 部署的容器 Config.Image 常被 Docker 替换成 sha256: 摘要
    （重建容器后尤其常见），面板第二行与「检查更新」就会只显示一长串 hash。
    做法：拿引用去 ID->RepoTags 映射（TTL 缓存）反查；查不到带 tag 的，
    再从 RepoDigests 还原 repo 名（典型场景：本地已 pull 过同名新镜像，
    旧镜像 tag 变 <none> 悬空——此时容器恰恰是「有新镜像」状态，用
    repo 名 + 容器原 tag 才能给出可读引用）。都失败再原样返回。
    """
    if image and not image.startswith("sha256:"):
        return image
    ref = image or ""
    if not ref:
        return ref
    m, rm = _image_id_map()
    if ref in m:
        return m[ref]
    short = ref[7:19] if ref.startswith("sha256:") else ref[:12]
    for iid, tag in m.items():
        if iid and iid[7:].startswith(short):
            return tag
    # 悬空 tag：用 repo 名 + latest 兜底（Compose 容器原引用可从 labels 反查，
    # 但容器列表场景拿不到 labels 的 tag，latest 是保守可读的选择）
    for iid, repo in rm.items():
        if iid and iid[7:].startswith(short):
            return repo + ":latest"
    return ref


def get_stats(cid):
    try:
        st, d = dkr_json("GET", "/containers/%s/stats?stream=false" % cid, timeout=8)
        if st != 200 or not isinstance(d, dict):
            return None
        cpu = d.get("cpu_stats", {})
        pre = d.get("precpu_stats", {})
        cu = cpu.get("cpu_usage", {}).get("total_usage", 0)
        pu = pre.get("cpu_usage", {}).get("total_usage", 0)
        cs = cpu.get("system_cpu_usage", 0)
        ps = pre.get("system_cpu_usage", 0)
        ncpu = cpu.get("online_cpus") or len(cpu.get("percpu_usage") or [1]) or 1
        cpct = 0.0
        if cs and cs > ps and cu >= pu:
            cpct = round((cu - pu) / (cs - ps) * ncpu * 100, 1)
        mem = d.get("memory_stats", {})
        used = mem.get("usage", 0) or 0
        limit = mem.get("limit", 0) or 0
        # 减去 cache，更贴近实际占用
        cache = (mem.get("stats") or {}).get("cache", 0) or 0
        used = max(0, used - cache)
        return {
            "cpu": max(0.0, min(100.0, cpct)),
            "memUsed": used,
            "memLimit": limit,
            "mem": round(used / limit * 100, 1) if limit else 0,
        }
    except Exception:
        return None


def container_extra(cid):
    """取网络模式与镜像声明的暴露端口。

    host 网络容器没有 PortBindings / PublicPort，/containers/json 也拿不到
    NetworkMode 与 ExposedPorts，必须单独 inspect 才能给前端兜底显示端口。
    """
    try:
        st, ins = dkr_json("GET", "/containers/%s/json" % cid, timeout=8)
        if st != 200 or not isinstance(ins, dict):
            return "", []
        mode = (ins.get("HostConfig") or {}).get("NetworkMode") or ""
        exposed = []
        for key in ((ins.get("Config") or {}).get("ExposedPorts") or {}):
            m = re.match(r"^(\d+)/", str(key))
            if m:
                p = int(m.group(1))
                if p not in exposed:
                    exposed.append(p)
        return mode, sorted(exposed)
    except Exception:
        return "", []


# ---------------------------------------------------------------- stats 缓存（1.0.4）
# Docker 的 /containers/<id>/stats?stream=false 每次要等一个约 1 秒的采样周期，
# 11 个容器分两批并发会把 /api/state 拖到 4 秒。采样移到后台线程，请求只读缓存；
# 容器状态、端口、网络模式仍然每次实时查 Docker，功能完全不变。
STATS_TTL = 12.0
_stats_lock = threading.Lock()
_stats_cache = {}       # cid -> stats dict
_stats_ts = 0.0         # 上次刷新完成时间
_stats_busy = False
_stats_ready = False


def _stats_snapshot():
    with _stats_lock:
        return dict(_stats_cache), _stats_ts, _stats_busy


def refresh_stats(rows):
    """后台刷新运行中容器的 CPU / 内存。采样失败保留上一轮数值，避免闪成 0。"""
    global _stats_ts, _stats_busy, _stats_ready
    with _stats_lock:
        if _stats_busy:
            return False
        _stats_busy = True
    try:
        running = [r for r in rows if (r.get("State") or "").lower() == "running"]
        fresh = {}
        if running:
            with ThreadPoolExecutor(max_workers=min(16, len(running))) as ex:
                for r, v in zip(running, ex.map(lambda x: get_stats(x.get("Id", "")), running)):
                    if v is not None:
                        fresh[r.get("Id", "")] = v
        alive = set(r.get("Id", "") for r in rows)
        with _stats_lock:
            for k, v in fresh.items():
                _stats_cache[k] = v
            for k in list(_stats_cache):
                if k not in alive:
                    del _stats_cache[k]
            _stats_ts = time.time()
            _stats_ready = True
        return True
    finally:
        with _stats_lock:
            _stats_busy = False


def invalidate_stats():
    """容器启停 / 升级后让缓存立即过期，下一次请求触发后台刷新。"""
    global _stats_ts
    with _stats_lock:
        _stats_ts = 0.0


# ---------------------------------------------------------------- 后台更新检测（1.0.35）
# 目标：像 Copilot/Watchtower 那样主动提示"哪些容器有可用更新"，但升级决策权
# 仍在用户手里（升级仍走 /upgrade）。完全通用：不写死任何个人地址/代理。
# 双模式探测：
#   ① registry 摘要模式（推荐）：配了 registryProxy 或能直连时，直接查 registry
#      manifest digest 与本地镜像 RepoDigests 比对——秒级、不下载镜像层、不占磁盘。
#   ② pull 降级模式（无外网/无代理）：复用 docker pull + 本地镜像 ID 比对（与
#      现有 check_update 同口径），靠 daemon 的加速源，离线也能识别手动 pull 的新镜像。
# 去重：多个容器共享同一镜像只探测一次；并发：ThreadPoolExecutor 限制在 8 线程。
UPDATE_TTL = 6 * 3600.0        # 默认缓存有效期 6 小时（config 可覆盖小时数）
_update_lock = threading.Lock()
_update_cache = {}             # cid -> {hasUpdate, image, tag, ... checkedAt, message, mode}
_update_ts = 0.0
_update_busy = False
_net_mode = "unknown"          # 1.0.39：最近一轮扫描用的探测模式 digest/pull
# 1.0.41：扫描进度 + 最近错误，供前端显示「检测中 12/91」与失败原因，不再一片空白。
_scan_progress = {"done": 0, "total": 0}
_scan_last_error = ""
_daemon_platform = None        # 缓存 {"os","architecture"}，供多架构清单选子 manifest
# 1.0.44：升级操作状态表——upgrade 是同步阻塞几十秒的操作（pull+停+重建），
# 无锁时重复点击会并发触发多次重建而互相踩踏（「要点好几次才成功」）。
# 用 per-container 锁串行化，并把「进行中」状态暴露给前端，让按钮保持禁用。
_upgrade_lock = threading.Lock()
_upgrading = {}                 # cid -> {"name":..., "startedAt":..., "phase":...}
_upgrade_locks = {}             # cid -> threading.Lock()，per-container 串行锁
# 1.0.44：检查更新同样可能阻塞几十秒（摘要探测 / pull 回退），无锁时用户连点
# 会并发探测同一镜像、重复 pull、缓存互相覆盖。与升级同款 per-container 锁，
# 重复点击返回 BUSY，并把「检查中」暴露给前端锁住按钮。
_check_lock = threading.Lock()
_checking = {}                  # cid -> {"name":..., "startedAt":..., "phase":...}
_check_locks = {}               # cid -> threading.Lock()


def _update_snapshot():
    with _update_lock:
        return dict(_update_cache), _update_ts, _update_busy


def _net_mode_snapshot():
    """1.0.39：返回最近一轮扫描的探测模式（digest-proxy/digest-direct/pull）。"""
    with _update_lock:
        return _net_mode


def _progress_snapshot():
    with _update_lock:
        return dict(_scan_progress), _scan_last_error


def _daemon_platform_info():
    """取 daemon 的 os/architecture（带缓存），用于多架构 manifest 选中正确子镜像。

    1.0.44 治本：部分 NAS（极空间 QNAP）的 docker info 返回 Architecture='x86_64'，
    而 OCI manifest 里的架构名是 'amd64'。旧实现把 'x86_64' 直接拿去匹配必然
    失败，fallback 又取 manifest list 首位（常是 linux/386）→ 探测拿到 386 的
    内容 ID，与本地 amd64 镜像 ID 永远不等，出现「检测有更新、升级说最新」的
    自相矛盾（lucky v3.8.1）。这里把常见别名归一化到 OCI 架构名。
    """
    global _daemon_platform
    if _daemon_platform:
        return _daemon_platform
    plat = {"os": "linux", "architecture": "amd64"}
    # Docker info / uname 架构名 -> OCI manifest 架构名
    arch_alias = {
        "x86_64": "amd64", "x86-64": "amd64", "amd64": "amd64",
        "aarch64": "arm64", "arm64": "arm64",
        "armv7l": "arm", "armv6l": "arm", "armhf": "arm", "arm": "arm",
        "i386": "386", "i686": "386", "386": "386", "x86": "386",
    }
    try:
        st, info = dkr_json("GET", "/info", timeout=8)
        if st == 200 and isinstance(info, dict):
            if info.get("OSType"):
                plat["os"] = str(info["OSType"]).lower().strip()
            if info.get("Architecture"):
                raw = str(info["Architecture"]).lower().strip()
                plat["architecture"] = arch_alias.get(raw, raw)
    except Exception:
        pass
    _daemon_platform = plat
    return plat


def update_interval_seconds():
    """从配置读检测周期（小时），非法值回退默认 6h。"""
    try:
        h = float(load_config().get("updateCheckHours", 6) or 6)
    except Exception:
        h = 6.0
    return max(0.5, min(h, 168.0)) * 3600.0


def _registry_opener(proxy):
    """构造 urllib opener：配了 registryProxy 就走 HTTP 代理，否则直连。"""
    if proxy:
        ph = urllib.request.ProxyHandler({"http": proxy, "https": proxy})
        return urllib.request.build_opener(ph)
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _registry_host(image):
    """提取镜像所属 registry host；Docker Hub 返回 registry-1.docker.io。
    判定口径与 registry_remote_digest 完全一致（含 "." / localhost / 数字端口）。"""
    repo, _ = split_image(image)
    first = repo.split("/", 1)[0]
    looks_like_host = (first == "localhost" or "." in first or
                       (":" in first and first.rsplit(":", 1)[1].isdigit()))
    return first if (looks_like_host and "/" in repo) else "registry-1.docker.io"


def registry_reachable(proxy, images=None, timeout=5.0):
    """1.0.41 代理快探：约 5 秒判断 registry 摘要通道是否可用。

    1.0.40 曾把默认超时设成 2 秒，但实网 HTTP 代理（如 3.3 秒响应）会直接被判
    不可达 → 误降级 pull → 91 个镜像逐个拉层、分钟级卡顿。1.0.41 提到 5 秒，
    与「检测代理连通性」按钮一致，避免同一代理"检测可用、扫描却没走"的矛盾。

    1.0.40：不再写死 Docker Hub——按本轮实际镜像提取 registry host，逐个探测
    （最多 4 个），任一可达即启用摘要模式。这样 ghcr.io / quay.io / 私有仓库
    用户不会被 auth.docker.io 的连通性误判。不下载任何镜像层，成本极低。

    返回 True=摘要模式可用；False=不可用，本轮直接走 pull 复核（daemon 加速源，
    与升级同口径）。探测失败不致命，只是降级。
    """
    opener = _registry_opener(proxy)
    hosts = []
    for im in (images or []):
        h = _registry_host(im)
        if h not in hosts:
            hosts.append(h)
    if not hosts:
        hosts = ["registry-1.docker.io"]
    for host in hosts[:4]:
        if host == "registry-1.docker.io":
            url = ("https://auth.docker.io/token?service=registry.docker.io"
                   "&scope=repository:library/alpine:pull")
        else:
            url = "https://%s/v2/" % host
        try:
            r = opener.open(url, timeout=timeout)
            r.read(16)
            return True
        except urllib.error.HTTPError:
            # 4xx/5xx（含 401 Unauthorized）也算"网络通"——TLS 到得了 registry
            return True
        except Exception:
            continue
    return False


def _registry_target(image):
    """(registry, repo_full, tag) —— 与旧 registry_remote_digest 完全同口径。"""
    repo, tag = split_image(image)
    tag = tag or "latest"
    first = repo.split("/", 1)[0]
    looks_like_host = (first == "localhost" or "." in first or
                       (":" in first and first.rsplit(":", 1)[1].isdigit()))
    if looks_like_host and "/" in repo:
        return first, repo.split("/", 1)[1], tag
    return "registry-1.docker.io", ("library/" + repo if "/" not in repo else repo), tag


# 1.0.41：Docker Hub token 整轮共享。旧版每个镜像都单独换一次 token，91 个镜像
# 就是 91 次 auth.docker.io 握手（代理下每次 3 秒+），这是"摘要模式仍很慢"的主因。
# 这里一次性用多个 scope 换一个 token，整轮复用，把握手从 N 次降到 1 次。
_HUB_TOKEN = {"ts": 0.0, "proxy": None, "token": ""}


def _hub_token(proxy, scopes):
    """批量取 Docker Hub token（所有 repo 一次换一个），带 5 分钟缓存。"""
    now = time.time()
    if (_HUB_TOKEN["token"] and _HUB_TOKEN["proxy"] == proxy and
            now - _HUB_TOKEN["ts"] < 300 and set(scopes) <= set(_HUB_TOKEN.get("scopes", []))):
        return _HUB_TOKEN["token"]
    opener = _registry_opener(proxy)
    qs = "&".join("scope=" + urllib.parse.quote("repository:%s:pull" % s, safe="")
                  for s in sorted(set(scopes))[:200])
    url = "https://auth.docker.io/token?service=registry.docker.io&" + qs
    tok = ""
    try:
        tok = json.loads(opener.open(url, timeout=10).read().decode("utf-8")).get("token", "")
    except Exception:
        pass
    if tok:
        _HUB_TOKEN.update({"ts": now, "proxy": proxy, "token": tok, "scopes": list(set(scopes))})
    return tok


def _registry_auth(registry, repo_full, proxy, hub_token=""):
    """返回 (opener, auth_headers)。hub_token 为整轮共享的 Docker Hub token。"""
    opener = _registry_opener(proxy)
    if registry == "registry-1.docker.io":
        tok = hub_token
        if not tok:
            scope = "repository:%s:pull" % repo_full
            url = ("https://auth.docker.io/token?service=registry.docker.io&scope=%s"
                   % urllib.parse.quote(scope, safe=""))
            try:
                tok = json.loads(opener.open(url, timeout=8).read().decode("utf-8")).get("token", "")
            except Exception:
                tok = ""
        return opener, ({"Authorization": "Bearer " + tok} if tok else {})
    auth = {}
    try:
        opener.open("https://%s/v2/" % registry, timeout=8)
    except urllib.error.HTTPError as he:
        if he.code == 401:
            chal = he.headers.get("WWW-Authenticate", "")
            m = re.search(r'realm="([^"]+)".*service="([^"]+)"', chal)
            if m:
                realm, service = m.group(1), m.group(2)
                scope = "repository:%s:pull" % repo_full
                tu = "%s?service=%s&scope=%s" % (realm, urllib.parse.quote(service),
                                                 urllib.parse.quote(scope, safe=""))
                try:
                    tk = json.loads(opener.open(tu, timeout=8).read().decode()).get("token", "")
                    if tk:
                        auth = {"Authorization": "Bearer " + tk}
                except Exception:
                    pass
    except Exception:
        pass
    return opener, auth


_ACCEPT_MANIFEST = ("application/vnd.oci.image.index.v1+json, "
                    "application/vnd.docker.distribution.manifest.list.v2+json, "
                    "application/vnd.oci.image.manifest.v1+json, "
                    "application/vnd.docker.distribution.manifest.v2+json")


def registry_remote_digest(image, proxy, hub_token=""):
    """查 registry 的 manifest digest（HEAD）。返回 (digest, error)。"""
    registry, repo_full, tag = _registry_target(image)
    opener, auth = _registry_auth(registry, repo_full, proxy, hub_token)
    try:
        req = urllib.request.Request("https://%s/v2/%s/manifests/%s" % (registry, repo_full, tag),
                                     method="HEAD", headers={**auth, "Accept": _ACCEPT_MANIFEST})
        r = opener.open(req, timeout=10)
        return r.headers.get("Docker-Content-Digest", ""), ""
    except urllib.error.HTTPError as e:
        return "", "HTTP %d" % e.code
    except Exception as e:
        return "", str(e)[:120]


def registry_remote_content_id(image, proxy, hub_token="", platform=None):
    """1.0.41 秒级核心：读远端 manifest 的 config.digest（== 镜像内容 ID / 本地 Image ID）。

    只下载 manifest（KB 级），不拉任何镜像层 —— 因此即使 91 个镜像也能秒级完成。
    多架构清单按本机 os/architecture 选中对应子 manifest；取不到平台信息时回退 linux/amd64。
    返回 ("sha256:<config digest>", error)；任何失败返回空，由调用方回退 pull 复核。
    """
    registry, repo_full, tag = _registry_target(image)
    opener, auth = _registry_auth(registry, repo_full, proxy, hub_token)

    def _get(ref):
        req = urllib.request.Request("https://%s/v2/%s/manifests/%s" % (registry, repo_full, ref),
                                     method="GET", headers={**auth, "Accept": _ACCEPT_MANIFEST})
        with opener.open(req, timeout=10) as r:
            return json.loads(r.read().decode("utf-8"))

    try:
        man = _get(tag)
        if isinstance(man, dict) and isinstance(man.get("manifests"), list):
            plat = platform or {"os": "linux", "architecture": "amd64"}
            chosen = next((e for e in man["manifests"]
                           if (e.get("platform") or {}).get("os") == plat.get("os")
                           and (e.get("platform") or {}).get("architecture") == plat.get("architecture")), None)
            if not chosen:
                # 1.0.44 治本：精确匹配失败时不能直接取列表首位（多架构清单首位常是
                # 386），否则探测拿错架构的内容 ID → 误报有更新。按主流架构优先兜底。
                for pref in ("amd64", "arm64", "arm", "386"):
                    chosen = next((e for e in man["manifests"]
                                   if (e.get("platform") or {}).get("os") == plat.get("os")
                                   and (e.get("platform") or {}).get("architecture") == pref), None)
                    if chosen:
                        break
            if not chosen:
                chosen = next((e for e in man["manifests"]
                               if (e.get("platform") or {}).get("os") == "linux"), None)
            if not chosen:
                return "", "no platform manifest"
            man = _get(chosen.get("digest", ""))
        cfg = ((man or {}).get("config") or {}).get("digest", "")
        if not cfg:
            return "", "no config digest"
        return cfg if str(cfg).startswith("sha256:") else ("sha256:" + cfg), ""
    except urllib.error.HTTPError as e:
        return "", "HTTP %d" % e.code
    except Exception as e:
        return "", str(e)[:120]


def local_image_digest(image):
    """从本地镜像 RepoDigests 取 repo@sha256 摘要（精确匹配当前运行的镜像）。"""
    repo, tag = split_image(image)
    try:
        st, imgs = dkr_json("GET", "/images/json", timeout=10)
        if st != 200 or not isinstance(imgs, list):
            return ""
        # 优先精确 repo:tag 匹配
        for im in imgs:
            if image in (im.get("RepoTags") or []):
                for dg in (im.get("RepoDigests") or []):
                    if "@sha256:" in dg:
                        return dg.split("@sha256:", 1)[1]
        # 退化：repo 名匹配
        for im in imgs:
            for dg in (im.get("RepoDigests") or []):
                if dg.startswith(repo + "@sha256:"):
                    return dg.split("@sha256:", 1)[1]
    except Exception:
        pass
    return ""


def probe_image_once(image, proxy, use_digest=True, hub_token="", platform=None):
    """探测单个镜像的「远端最新内容镜像 ID」，供按容器统一判定（治本 1.0.36）。

    1.0.41 秒级治本：摘要模式下直接读远端 manifest 的 config.digest —— 它就是
    镜像内容 ID（== pull 后本地镜像 ID）。拿到即可与容器绑定 ID 比对，**完全不
    下载镜像层**，91 个镜像也能秒级出结果；token 整轮共享，握手从 N 次降到 1 次。
    只有远端 manifest 读不到（私有仓库鉴权失败/老 registry）才回退 pull 复核。

    返回 dict（恒成功，失败体现在字段里）；hasUpdate 判定权交给 scan_all_updates。
    """
    repo, tag = split_image(image)
    tag = tag or "latest"
    remote_dg, local_dg, cid = "", "", ""

    if use_digest:
        # ① 秒级主路径：远端内容 ID（不拉层）
        cid, cid_err = registry_remote_content_id(image, proxy, hub_token, platform)
        if cid:
            # latestId 直接用远端内容 ID —— 与容器绑定 ID（本地镜像 ID）同口径，
            # 且天然满足「本地已 pull 新镜像但容器没重建」也能判出 hasUpdate。
            return {
                "latestId": cid, "image": image, "tag": tag,
                "oldId": (cid or "")[:19], "newId": (cid or "")[:19],
                "online": True, "mode": "digest", "pullError": "", "remoteDg": "",
                "localDg": "", "remoteCid": cid,
                "checkedAt": time.time(), "message": "远端内容 ID 比对（免拉取）",
            }
        # ② 内容 ID 读不到时的兜底：manifest 摘要预筛
        remote_dg, _ = registry_remote_digest(image, proxy, hub_token)
        local_dg = local_image_digest(image)
        # 1.0.41：registry 头返回 "sha256:xxx"，local_image_digest 返回裸 "xxx"，
        # 旧版直接比字符串恒不相等 → 兜底路径形同虚设、永远落去 pull。这里统一去前缀再比。
        def _bare(d):
            return d.split(":", 1)[1] if d and ":" in d and d.split(":", 1)[0] in ("sha256", "sha512") else (d or "")
        if remote_dg and local_dg and _bare(remote_dg) == _bare(local_dg):
            lid = local_image_id(image)
            return {
                "latestId": lid, "image": image, "tag": tag,
                "oldId": (lid or "")[:19], "newId": (lid or "")[:19],
                "online": True, "mode": "digest", "pullError": "", "remoteDg": remote_dg,
                "localDg": local_dg, "checkedAt": time.time(), "message": "摘要一致，免拉取",
            }

    # ③ 兜底：pull 复核（与升级同口径，daemon 加速源离线也能用）
    old_id = local_image_id(image)
    online, pull_err = pull_if_possible(image)
    new_id = local_image_id(image)
    return {
        "latestId": (new_id or old_id), "image": image, "tag": tag,
        "oldId": (old_id or "")[:19], "newId": (new_id or "")[:19],
        "online": bool(online or remote_dg), "mode": "pull", "pullError": pull_err,
        "remoteDg": remote_dg, "localDg": local_dg,
        "checkedAt": time.time(), "message": "已复核远端镜像内容",
    }


def _bound_image_id(cid, list_id):
    """取容器实际绑定的镜像 ID（升级判定的「旧 ID」）。

    优先用 list 接口的 ImageID（仅 Docker API >= v1.41 返回）；老 daemon 经
    negotiate_api() 协商到低版本 API 时该字段缺失，此时 fallback 到 inspect
    的 Image 字段——所有 API 版本都有，且与 upgrade()/check_update() 完全同口径。

    极空间等老 NAS 曾因 list 无 ImageID → bound="" → hasUpdate 恒 False，
    出现「手动升级能升级、后台却一直显示 0 个可更新」的矛盾。
    """
    if list_id:
        return list_id
    try:
        st, ins = dkr_json("GET", "/containers/%s/json" % urllib.parse.quote(cid, safe=""), timeout=10)
        if st == 200 and isinstance(ins, dict):
            return (ins.get("Image") or "").strip()
    except Exception:
        pass
    return ""


def scan_all_updates(force=False):
    """后台扫描全部容器镜像更新状态。镜像去重+并发。返回 (uniq数, 容器数, err)。

    治本：每个容器用「自身绑定镜像 ID vs 该镜像 probe 出的 latestId」判定
    hasUpdate，口径与 upgrade/check_update 一致；镜像级只探测一次 latestId。

    1.0.41 提速：摘要模式下读远端 manifest 的 config.digest（内容 ID）直接与
    绑定 ID 比，**不下载镜像层**；Docker Hub token 整轮共享（N 次握手→1 次）；
    默认并发提到 16。全轮从"分钟级"压到"秒级"。
    """
    global _update_ts, _update_busy, _net_mode, _scan_progress, _scan_last_error
    with _update_lock:
        if _update_busy:
            return 0, 0, "扫描进行中"
        if not force and _update_ts and time.time() - _update_ts < update_interval_seconds():
            return 0, 0, "缓存未过期"
        _update_busy = True
        _scan_progress = {"done": 0, "total": 0}
        _scan_last_error = ""
    try:
        cfg = load_config()
        proxy = (cfg.get("registryProxy") or "").strip()
        st, ins_list = dkr_json("GET", "/containers/json?all=1", timeout=15)
        if st != 200 or not isinstance(ins_list, list):
            return 0, 0, "Docker API 不可用"
        # 容器摘要接口里 Image 字段已还原为可读 repo:tag；容器实际绑定的镜像 ID
        # 取 ImageID（Docker v1.41 list 接口提供），作为「旧 ID」参与比对。
        pairs = []   # (cid, img, bound_id)
        for c in ins_list:
            name = ((c.get("Names") or [""])[0] or "").lstrip("/")
            if backup_base(name):
                continue
            img = resolve_image_ref(c.get("Image", "")) or c.get("Image", "")
            if img and is_self(c.get("Id", ""), name):
                continue
            if img:
                bound = c.get("ImageID") or ""
                pairs.append((c.get("Id", ""), img, bound))
        # 1.0.38：老 daemon（极空间等）list 接口无 ImageID → 并发 inspect 补取绑定 ID，
        # 与 upgrade() 同口径。不补的话 bound="" 会让所有容器 hasUpdate 恒 False。
        missing = [p for p in pairs if not p[2]]
        if missing:
            with ThreadPoolExecutor(max_workers=min(16, len(missing))) as ex:
                fixed = list(ex.map(lambda p: _bound_image_id(p[0], p[2]), missing))
            fixmap = {p[0]: b for p, b in zip(missing, fixed) if b}
            if fixmap:
                pairs = [(cid, img, b or fixmap.get(cid, "")) for cid, img, b in pairs]
        uniq = sorted(set(img for _, img, _ in pairs))
        # 1.0.40：拿到实际镜像列表后再快探（默认 5s），按真实 registry 决定整轮模式——
        # 代理开着走秒级摘要，关着/不可达就跳过摘要探测、直接 pull，用户无需改配置。
        use_digest = registry_reachable(proxy, uniq)
        with _update_lock:
            _net_mode = ("digest-proxy" if use_digest and proxy else
                         "digest-direct" if use_digest else "pull")
        # 1.0.41：整轮只换一次 Docker Hub token；多架构按本机架构选子 manifest。
        hub_token = ""
        if use_digest:
            hub_scopes = [_registry_target(im)[1] for im in uniq
                          if _registry_target(im)[0] == "registry-1.docker.io"]
            if hub_scopes:
                hub_token = _hub_token(proxy, hub_scopes)
        platform = _daemon_platform_info() if use_digest else None
        results = {}
        if uniq:
            with _update_lock:
                _scan_progress = {"done": 0, "total": len(uniq)}
            workers = min(16, len(uniq))   # 1.0.41：镜像探测并发 8→16
            n_done = [0]

            def _probe(im):
                r = probe_image_once(im, proxy, use_digest, hub_token, platform)
                n_done[0] += 1
                with _update_lock:
                    _scan_progress["done"] = n_done[0]
                return r

            with ThreadPoolExecutor(max_workers=workers) as ex:
                for img, res in zip(uniq, ex.map(_probe, uniq)):
                    results[img] = res
        fresh = {}
        now = time.time()
        with _update_lock:
            for cid, img, bound in pairs:
                base = results.get(img)
                if not base:
                    continue
                latest = base.get("latestId") or ""
                # 与 upgrade 完全同口径：容器绑定 ID != 远端最新 ID → 有更新
                has = bool(bound and latest and bound != latest)
                entry = dict(base)
                entry["hasUpdate"] = has
                entry["oldId"] = bound[:19]
                entry["newId"] = latest[:19]
                entry["message"] = "发现新镜像" if has else "已是最新版本"
                entry["checkedAt"] = now
                fresh[cid] = entry
            _update_cache.clear()
            _update_cache.update(fresh)
            _update_ts = now
            _scan_progress = {"done": len(uniq), "total": len(uniq)}
        return len(uniq), len(pairs), ""
    except Exception as e:
        err = str(e)[:160]
        with _update_lock:
            _scan_last_error = err
        return 0, 0, err
    finally:
        with _update_lock:
            _update_busy = False


def start_update_scanner():
    """启动后台守护线程：先延迟首扫，之后按周期扫描。"""
    def loop():
        time.sleep(15)
        while True:
            try:
                if load_config().get("updateCheckEnabled", True):
                    scan_all_updates(force=True)
            except Exception:
                pass
            time.sleep(update_interval_seconds())
    threading.Thread(target=loop, daemon=True, name="litedock-update-scanner").start()


# ---------------------------------------------------------------- 内置图标库
ICON_DIR = os.path.join(WEB_DIR, "assets", "icons")
_icon_keys = None
_icon_keyset = None
_icon_lock = threading.Lock()


def _load_icon_keys():
    """扫描内置图标目录（assets/icons/*.png），文件名即关键字，长词优先。

    图标随镜像打包（来自 homarr-labs/dashboard-icons，MIT），运行时往目录里
    再放 xxx.png 也能被自动识别（需重启容器重建扫描缓存）。"""
    global _icon_keys, _icon_keyset
    with _icon_lock:
        if _icon_keys is None:
            keys = []
            try:
                for f in os.listdir(ICON_DIR):
                    if f.lower().endswith(".png") and not f.startswith("."):
                        keys.append(f[:-4])
            except Exception:
                keys = []
            keys.sort(key=lambda k: (-len(k), k))  # 长词优先，等长按字典序（结果确定性）
            _icon_keys = keys
            _icon_keyset = set(keys)
    return _icon_keys


def _image_basename(image):
    """ghcr.io/linuxserver/qbittorrent:5.0 -> qbittorrent"""
    base = str(image or "").split("@")[0].split(":")[0]
    return base.split("/")[-1].lower()


def icon_auto(name, image):
    """按镜像名 / 容器名在内置图标库里自动匹配，返回站内路径或空串。

    三级匹配：① 镜像 basename / 容器名精确命中文件名；② 文件名（去连字符）
    是镜像名的一部分（embyserver -> emby）；③ 镜像名是文件名的前缀
    （mongo -> mongodb）。都不中返回空，由前端回退到分类 SVG 图标。"""
    keys = _load_icon_keys()
    if not keys:
        return ""
    cands = []
    b = _image_basename(image)
    if b:
        cands.append(b)
    n = re.sub(r"[^a-z0-9]+", "-", str(name or "").lower()).strip("-")
    if n and n not in cands:
        cands.append(n)
    for src in cands:  # ① 精确
        if src in _icon_keyset:
            return "/assets/icons/" + src + ".png"
    for src in cands:  # ② 图标名是镜像名的边界子串（前缀，或紧跟在 -_. 之后）
        # 1.0.10：库扩到 3900+ 后裸子串会误命中（itch⊂proxy-switch、tor⊂vector），
        # 改为边界感知；去连字符形式只允许从头开始的前缀匹配（adguardhome -> adguard-home）。
        flat = src.replace("-", "")
        if len(flat) < 3:
            continue
        for k in keys:
            if len(k) < 3:
                continue
            i = src.find(k)
            if i == 0 or (i > 0 and src[i - 1] in "-_."):
                return "/assets/icons/" + k + ".png"
            kf = k.replace("-", "")
            if kf != k and len(kf) >= 3 and flat.startswith(kf):
                return "/assets/icons/" + k + ".png"
    for src in cands:  # ③ 镜像名是图标名前缀（mongo -> mongodb）
        # 1.0.10：取「最短」的匹配图标（mongo -> mongodb，而非 mongo-express），
        # 避免全量库下被同前缀的衍生应用抢走。
        flat = src.replace("-", "")
        if len(flat) < 4:
            continue
        best = ""
        for k in keys:
            if k.replace("-", "").startswith(flat) and (not best or len(k) < len(best)):
                best = k
        if best:
            return "/assets/icons/" + best + ".png"
    return ""


# ------------------------------------------------- 升级备份容器识别（1.0.24）
# upgrade() 把旧容器改名为 <name>-backup-<ts>，rollback 又把被替换的新容器改名为
# <name>-newer-<ts>。两者都保留了 Compose 标签，若不隐藏会被前端当成项目成员显示
# 成「停止的残留」。Docker 容器 label 创建后不可改、rename 只改名字，所以只能靠
# 名字正则识别；时间戳 10 位起，避免误伤普通容器。
BACKUP_NAME_RE = re.compile(r"^(.+)-(?:backup|newer)-(\d{10,})$")


def backup_base(name):
    """是升级备份容器则返回其原始容器名，否则返回空串。"""
    m = BACKUP_NAME_RE.match(name or "")
    return m.group(1) if m else ""


# ------------------------------------------------- 自我保护：识别面板自己（1.0.26）
# LiteDock 通过挂载 docker.sock 拥有宿主 Docker 的完全控制权；它也把自己当普通容器
# 列出来。若用户点「停止/重启/升级」自己，管理界面会立刻断开，而 restart:unless-stopped
# 在手动 stop 后不会自动拉起——面板失联且 SSH 才能救回。为此：
#   ① /api/state 给自己的容器打 isSelf=true（前端显示「本体」徽标 + 禁用危险操作）
#   ② 服务端兜底拦截 stop/restart/pause/upgrade，防止绕过前端直接调 API 自断。
# 识别手段（按健壮度取并集）：cgroup 完整 ID → /proc 挂载 ID → hostname 短 ID（Docker
# 默认把容器短 ID 设为 hostname）→ 容器名精确等于 SELF_NAME。全部失败时降级为不保护，
# 不影响既有功能。
SELF_NAME = (os.environ.get("LITEDOCK_SELF_NAME") or "litedock").strip()


def _detect_self_id():
    """尽力探测本容器的 Docker ID，返回 (完整ID, 短ID)；探测不到返回 ('','')。"""
    full = ""
    try:
        with open("/proc/self/cgroup", "r", encoding="utf-8", errors="replace") as f:
            txt = f.read()
        m = re.search(r"(?:docker[-/])([0-9a-f]{64})(?:\.scope)?", txt)
        if m:
            full = m.group(1)
    except Exception:
        pass
    if not full:
        try:
            with open("/proc/self/mountinfo", "r", encoding="utf-8", errors="replace") as f:
                txt = f.read()
            m = re.search(r"/containers/([0-9a-f]{64})", txt)
            if m:
                full = m.group(1)
        except Exception:
            pass
    short = full[:12] if full else ""
    if not short:
        try:
            h = socket.gethostname().strip()
            if re.fullmatch(r"[0-9a-f]{12,64}", h):
                short = h[:12]
                if not full:
                    full = h
        except Exception:
            pass
    return full, short


SELF_ID, SELF_SHORT = _detect_self_id()


def is_self(cid, name=""):
    """cid 为容器完整 ID，name 为容器名（无前导 /）。是否就是运行本面板的容器。"""
    if SELF_ID and cid == SELF_ID:
        return True
    if SELF_SHORT and cid and cid.startswith(SELF_SHORT):
        return True
    if SELF_NAME and name and name.lstrip("/") == SELF_NAME:
        return True
    return False


def list_backups():
    """列出所有升级备份容器（backup/newer），供「备份管理」面板使用。"""
    st, rows = dkr_json("GET", "/containers/json?all=1")
    if st != 200 or not isinstance(rows, list):
        return []
    out = []
    for c in rows:
        names = c.get("Names") or []
        name = (names[0] if names else c.get("Id", "")[:12]).lstrip("/")
        base = backup_base(name)
        if not base:
            continue
        labels = c.get("Labels") or {}
        out.append({
            "id": c.get("Id", ""),
            "shortId": c.get("Id", "")[:12],
            "name": name,
            "base": base,
            "kind": "newer" if "-newer-" in name else "backup",
            "image": resolve_image_ref(c.get("Image", "")),
            "state": c.get("State", ""),
            "status": c.get("Status", ""),
            "project": labels.get("com.docker.compose.project", ""),
            "created": c.get("Created", 0),
        })
    out.sort(key=lambda x: (x["base"], -x["created"]))
    return out


def project_members(project):
    """返回某 Compose 项目下的「正式成员」（排除升级备份），含依赖信息。"""
    st, rows = dkr_json("GET", "/containers/json?all=1")
    if st != 200 or not isinstance(rows, list):
        return []
    out = []
    for c in rows:
        names = c.get("Names") or []
        name = (names[0] if names else c.get("Id", "")[:12]).lstrip("/")
        if backup_base(name):
            continue
        labels = c.get("Labels") or {}
        if labels.get("com.docker.compose.project", "") != project:
            continue
        depends = []
        for part in (labels.get("com.docker.compose.depends_on", "") or "").split(","):
            part = part.strip()
            if part:
                depends.append(part.split(":")[0])
        out.append({"id": c.get("Id", ""), "name": name,
                    "service": labels.get("com.docker.compose.service", ""),
                    "depends": depends, "state": c.get("State", "")})
    return out


def project_topo(members):
    """按 com.docker.compose.depends_on 做拓扑排序，依赖优先；有环时降级保序。"""
    services = set(m["service"] for m in members if m["service"])
    by_id = {}
    for m in members:
        deps = set(d for d in m["depends"] if d and d in services and d != m["service"])
        by_id[m["id"]] = deps
    ordered, remaining = [], list(members)
    while remaining:
        done_services = set(x["service"] for x in ordered)
        # ready = 该节点的所有依赖都已完成（依赖优先，被依赖者先启动）
        ready = [m for m in remaining if by_id[m["id"]] <= done_services]
        if not ready:            # 依赖成环：剩余全部按顺序追加，绝不死循环
            ordered.extend(remaining)
            break
        for m in ready:
            ordered.append(m)
            remaining.remove(m)
    return ordered


def project_action(project, action):
    """对一个 Compose 项目的全部容器批量 start/stop/restart。
    start：依赖优先；stop：依赖方先停（逆序）；restart：先逆序停、再正序起。"""
    if action not in ("start", "stop", "restart"):
        return {"ok": False, "error": "未知操作：" + str(action)}
    members = project_members(project)
    if not members:
        return {"ok": False, "error": "项目「%s」下没有可操作的容器" % project}
    # 1.0.26 自我保护：批量项目操作不得包含面板本体（会导致管理界面中断）
    if action in ("stop", "restart") and any(is_self(m["id"], m["name"]) for m in members):
        return {"ok": False, "code": "SELF_PROTECTED",
                "error": "该批量操作包含 LiteDock 本体容器，已整体拒绝，避免管理界面中断。"}
    topo = project_topo(members)
    if action == "start":
        seq = [(m, "start") for m in topo]
    elif action == "stop":
        seq = [(m, "stop?t=10") for m in reversed(topo)]
    else:
        seq = ([(m, "stop?t=10") for m in reversed(topo)] +
               [(m, "start") for m in topo])

    def call(m, sub):
        st, body = dkr("POST", "/containers/%s/%s" % (m["id"], sub), timeout=60)
        return st in (200, 204, 304), st

    results, failed = [], 0
    for m, sub in seq:
        succ, st = call(m, sub)
        if not succ:
            failed += 1
        results.append({"name": m["name"], "op": sub.split("?")[0], "ok": succ, "status": st})
    invalidate_stats()
    label = {"start": "启动", "stop": "停止", "restart": "重启"}[action]
    return {
        "ok": failed == 0, "action": action, "project": project,
        "total": len(members), "failed": failed,
        "results": results,
        "message": ("项目「%s」%s完成，共 %d 个容器" % (project, label, len(members))) if failed == 0
                   else ("项目「%s」%s：%d 个容器失败" % (project, label, failed)),
    }


def rollback_backup(bid):
    """用某个升级备份恢复项目：停当前同名容器并改名 newer 保留，再把备份改回原名启动。"""
    st, ins = dkr_json("GET", "/containers/%s/json" % bid, timeout=15)
    if st != 200 or not isinstance(ins, dict):
        return {"ok": False, "error": "找不到该备份容器"}
    bname = (ins.get("Name") or "").lstrip("/")
    base = backup_base(bname)
    if not base:
        return {"ok": False, "error": "该容器不是升级备份，拒绝回退"}
    ts = int(time.time())
    newer_name = "%s-newer-%d" % (base, ts)

    # 1. 找到当前占用原名的容器
    st2, cur = dkr_json("GET", "/containers/%s/json" % urllib.parse.quote(base), timeout=15)
    cur_id = ""
    if st2 == 200 and isinstance(cur, dict):
        cur_id = cur.get("Id", "")
        if (cur.get("State") or {}).get("Running"):
            s, _ = dkr("POST", "/containers/%s/stop?t=15" % cur_id, timeout=60)
            if s not in (200, 204, 304):
                return {"ok": False, "error": "停止当前容器失败 HTTP %d，未做任何更改" % s}
        s, _ = dkr("POST", "/containers/%s/rename?name=%s" %
                   (cur_id, urllib.parse.quote(newer_name)), timeout=20)
        if s != 204:
            return {"ok": False, "error": "当前容器改名失败 HTTP %d，未做更改" % s}

    def undo_current():
        if cur_id:
            dkr("POST", "/containers/%s/rename?name=%s" %
                (newer_name, urllib.parse.quote(base)), timeout=20)
            dkr("POST", "/containers/%s/start" % cur_id, timeout=30)

    # 2. 备份改名回原名
    s, _ = dkr("POST", "/containers/%s/rename?name=%s" %
               (bid, urllib.parse.quote(base)), timeout=20)
    if s != 204:
        undo_current()
        return {"ok": False, "error": "备份容器改名失败 HTTP %d，已尝试还原" % s}
    # 3. 启动恢复后的容器
    s, _ = dkr("POST", "/containers/%s/start" % bid, timeout=60)
    if s not in (200, 204, 304):
        dkr("POST", "/containers/%s/rename?name=%s" %
            (bid, urllib.parse.quote(bname)), timeout=20)
        undo_current()
        return {"ok": False, "error": "启动恢复容器失败 HTTP %d，已尝试还原" % s}
    invalidate_stats()
    return {"ok": True, "message": "已回退到 %s，当前版本保留为 %s（停止状态）" % (base, newer_name),
            "base": base, "newer": newer_name}


def delete_backup(bid):
    """永久删除一个升级备份容器（安全校验：必须是 backup/newer 命名）。"""
    st, ins = dkr_json("GET", "/containers/%s/json" % bid, timeout=15)
    if st != 200 or not isinstance(ins, dict):
        return {"ok": False, "error": "找不到该容器"}
    name = (ins.get("Name") or "").lstrip("/")
    if not backup_base(name):
        return {"ok": False, "error": "拒绝删除：该容器不是升级备份"}
    if (ins.get("State") or {}).get("Running"):
        return {"ok": False, "error": "该备份容器正在运行，请先停止"}
    s, body = dkr("DELETE", "/containers/%s?force=1" % bid, timeout=30)
    if s not in (200, 204):
        return {"ok": False, "error": "删除失败 HTTP %d" % s}
    invalidate_stats()
    return {"ok": True, "message": "已删除备份容器 %s" % name}


def build_containers():
    st, rows = dkr_json("GET", "/containers/json?all=1")
    if st != 200 or not isinstance(rows, list):
        raise RuntimeError("Docker API 返回 %s：%s" % (st, str(rows)[:300]))
    out = []
    for c in rows:
        cid = c.get("Id", "")
        names = c.get("Names") or []
        name = (names[0] if names else cid[:12]).lstrip("/")
        # 1.0.24：升级产生的 backup/newer 容器从主列表隐藏，不再混入项目卡
        if backup_base(name):
            continue
        labels = c.get("Labels") or {}
        # Docker 的 /containers/json 会按「绑定 IP」逐条返回端口：双栈 NAS
        # （同时监听 0.0.0.0 与 ::）上，同一个 宿主端口→容器端口 会出现两条
        # 完全相同的记录，只是 IP 不同。面板按宿主端口生成访问链接，重复记录
        # 会让卡片「快捷访问」把同一个端口画两遍（部分 NAS 上尤其明显）。
        # 这里按 (宿主端口, 容器端口, 协议) 去重，并优先保留 IPv4 记录。
        ports = []
        port_index = {}
        for p in c.get("Ports") or []:
            if not p.get("PublicPort"):
                continue
            key = (p.get("PublicPort"), p.get("PrivatePort"), p.get("Type", "tcp"))
            ip = p.get("IP", "0.0.0.0")
            item = {
                "host": p.get("PublicPort"),
                "container": p.get("PrivatePort"),
                "proto": p.get("Type", "tcp"),
                "ip": ip,
            }
            if key not in port_index:
                port_index[key] = len(ports)
                ports.append(item)
            elif ":" in str(ports[port_index[key]]["ip"]) and ":" not in str(ip):
                ports[port_index[key]] = item
        out.append({
            "id": cid,
            "shortId": cid[:12],
            "name": name,
            # 1.0.20：Compose 重建过的容器 Image 会变成 sha256: 摘要，卡片第二行与
            # 「检查更新」就只剩一串 hash。先经 resolve_image_ref 反查 RepoTags 还原
            # 可读的 repo:tag；本地缓存 tag 也一并给出，前端优先显示可读名。
            "image": resolve_image_ref(c.get("Image", "")),
            "imageShort": short_image(resolve_image_ref(c.get("Image", ""))),
            "state": c.get("State", "unknown"),
            "status": c.get("Status", ""),
            "created": c.get("Created", 0),
            "ports": ports,
            "networkMode": "",
            "exposedPorts": [],
            "project": labels.get("com.docker.compose.project", ""),
            "service": labels.get("com.docker.compose.service", ""),
            "labels": labels,
            # 1.0.9：内置图标库自动匹配（自定义图标 config.icons 优先级更高）
            "iconAuto": icon_auto(name, c.get("Image", "")),
            # 1.0.26：标记「运行本面板的容器自己」，前端据此显示本体徽标 + 禁用危险操作
            "isSelf": is_self(cid, name),
            # 1.0.44：升级/检查进行中标记，前端据此把按钮锁成「升级中…」/「检查中…」
            "upgrading": cid in _upgrading,
            "checking": cid in _checking,
        })
    # 并发补采网络模式与 ExposedPorts（host 网络容器靠它显示端口）
    if out:
        with ThreadPoolExecutor(max_workers=min(16, len(out))) as ex:
            for c, extra in zip(out, ex.map(lambda x: container_extra(x["id"]), out)):
                c["networkMode"], c["exposedPorts"] = extra
    # CPU / 内存改读后台缓存：进程内第一次同步预热保证首屏就有数据，
    # 之后按 TTL 由后台线程刷新，请求线程永不等待 1 秒采样周期。
    snap, ts, busy = _stats_snapshot()
    if not _stats_ready and not busy:
        refresh_stats(rows)
        snap, ts, busy = _stats_snapshot()
    elif time.time() - ts >= STATS_TTL and not busy:
        threading.Thread(target=refresh_stats, args=(rows,), daemon=True).start()
    for c in out:
        c["stats"] = snap.get(c["id"])
    # 1.0.35：更新检测状态从后台缓存注入（零网络开销，与 stats 同模式）
    upd_snap, upd_ts, upd_busy = _update_snapshot()
    if not upd_ts and not upd_busy:
        # 首屏同步预热一次，保证打开页面就有状态（后台线程也会周期性刷）
        threading.Thread(target=scan_all_updates, args=(True,), daemon=True).start()
    for c in out:
        c.setdefault("stats", None)
        u = upd_snap.get(c["id"])
        c["update"] = ({"hasUpdate": bool(u.get("hasUpdate")),
                        "tag": u.get("tag", ""), "mode": u.get("mode", ""),
                        "checkedAt": u.get("checkedAt", 0)} if u else None)
    out.sort(key=lambda x: (x["project"] or "zzz", x["name"].lower()))
    return out


def get_info():
    """全部字段实时取自本机 Docker Engine，不含任何写死的机型/系统信息。"""
    st, d = dkr_json("GET", "/info", timeout=10)
    if st != 200 or not isinstance(d, dict):
        return {"ok": False, "socket": DOCKER_SOCK, "apiPath": API}
    st2, ver = dkr_json("GET", "/version", timeout=10)
    ver = ver if isinstance(ver, dict) else {}
    return {
        "ok": True,
        "name": d.get("Name") or "Docker 主机",
        "version": ver.get("Version", "") if st2 == 200 else "",
        "apiVersion": ver.get("ApiVersion", "") if st2 == 200 else "",
        "os": d.get("OperatingSystem", ""),
        "arch": d.get("Architecture", ""),
        "kernel": d.get("KernelVersion", ""),
        "socket": DOCKER_SOCK,
        "apiPath": API,
        "containers": d.get("Containers", 0),
        "running": d.get("ContainersRunning", 0),
        "stopped": d.get("ContainersStopped", 0),
        "paused": d.get("ContainersPaused", 0),
        "images": d.get("Images", 0),
    }


def get_logs(cid, tail=150):
    st, raw = dkr("GET", "/containers/%s/logs?stdout=1&stderr=1&tail=%d&timestamps=0" % (cid, tail), timeout=15)
    if st != 200:
        return {"ok": False, "error": "HTTP %d" % st}
    # Docker 多路复用流：8 字节头 [stream,0,0,0,len(4)]
    text = bytearray()
    buf = raw
    i = 0
    if len(buf) >= 8 and buf[0] in (1, 2) and buf[1:4] == b"\x00\x00\x00":
        while i + 8 <= len(buf):
            ln = int.from_bytes(buf[i + 4:i + 8], "big")
            i += 8
            if ln <= 0 or i + ln > len(buf):
                break
            text += buf[i:i + ln]
            i += ln
    else:
        text = bytearray(buf)
    return {"ok": True, "text": text.decode("utf-8", "replace")[-16000:]}


def pull_if_possible(image):
    """尽力拉取镜像；仓库不可达不视为致命错误（离线环境也要能升级）。"""
    repo, tag = split_image(image)
    auth = base64.b64encode(b"{}").decode()
    try:
        pst, praw = dkr("POST", "/images/create?fromImage=%s&tag=%s" %
                        (urllib.parse.quote(repo, safe=""), urllib.parse.quote(tag, safe="")),
                        timeout=180, headers={"X-Registry-Auth": auth})
        if pst == 200:
            return True, ""
        return False, "HTTP %d %s" % (pst, praw.decode("utf-8", "replace")[:120])
    except Exception as e:
        return False, str(e)[:160]


def local_image_id(image):
    ist, idata = dkr_json("GET", "/images/%s/json" % urllib.parse.quote(image, safe=""), timeout=15)
    return (idata or {}).get("Id", "") if ist == 200 else ""


def _do_check_update(cid):
    """只检查、绝不重建（由 check_update 加 per-container 锁后调用）。仓库不可达时仍会比较本地同名 tag 的镜像 ID，
    因此用镜像加速源手动 pull + tag 后，这里一样能识别出「有新镜像」。
    1.0.20：image 经 resolve_image_ref 还原为 repo:tag（Compose 重建过的容器
    Config.Image 是 sha256: 摘要，直接 pull 会失败且前端显示不出版本号），
    并返回当前/最新的 repo:tag + 提取出的版本号 tag，前端据此显示具体版本。"""
    st, ins = dkr_json("GET", "/containers/%s/json" % cid, timeout=15)
    if st != 200 or not isinstance(ins, dict):
        return {"ok": False, "error": "无法读取容器信息 (HTTP %d)" % st}
    raw_image = ins.get("Config", {}).get("Image", "")
    old_id = ins.get("Image", "")
    image = resolve_image_ref(raw_image) or raw_image
    repo, tag = split_image(image)
    name = (ins.get("Name") or "").lstrip("/")

    # 1.0.44 治本：手动「检查更新」必须与全局扫描同口径。
    # 旧实现直接 pull_if_possible（Docker daemon 走加速源，不带面板代理），
    # 于是出现「扫描判有更新、手动检查却报仓库不可达」的自相矛盾（lucky v3.8.1）。
    # 现在复用扫描引擎 probe_image_once：摘要模式读远端内容 ID（走面板代理/token），
    # 只有摘要不可用才回退 pull；has 判定与 scan_all_updates 完全一致。
    cfg = load_config()
    proxy = (cfg.get("registryProxy") or "").strip()
    use_digest = _net_mode in ("digest-proxy", "digest-direct")
    hub_token = ""
    platform = None
    if use_digest:
        reg, repo_full, _ = _registry_target(image)
        if reg == "registry-1.docker.io":
            hub_token = _hub_token(proxy, [repo_full])
        platform = _daemon_platform_info()
    probe = probe_image_once(image, proxy, use_digest, hub_token, platform)

    latest_id = probe.get("latestId") or ""
    online = bool(probe.get("online"))
    pull_err = probe.get("pullError") or ""
    # 容器绑定 ID 优先用 inspect 的 Image（老 daemon 也可靠），与扫描 _bound_image_id 同口径
    bound = _bound_image_id(cid, old_id)
    has = bool(bound and latest_id and bound != latest_id)

    # 有更新时：远端 ID 即 latestId；无更新时展示容器绑定 ID 作为「当前」。
    new_id = latest_id or bound
    if has:
        # 1.0.26 自我保护：本体禁止面板内升级（会自断且回滚依赖自身进程）。
        # 因此本体的「发现新版本」提示必须指向正确升级路径，否则用户会去点被禁用的「升级」。
        msg = ("发现新版本，请用 NAS 部署脚本升级（本体不支持面板内升级）"
               if is_self(cid, name) else "发现新镜像，可点「升级」重建")
    elif online:
        msg = "已是最新版本"
    else:
        msg = "镜像仓库不可达，本地也无新版本（可手动从加速源 pull 同名 tag）"
    return {
        "ok": True, "image": image,
        "repo": repo, "tag": tag,
        "oldId": (bound or old_id)[:19], "newId": new_id[:19],
        "hasUpdate": has, "online": online, "pullError": pull_err,
        "message": msg,
        "netMode": probe.get("mode") or _net_mode,
        "checkedAt": probe.get("checkedAt") or time.time(),
    }


def check_update(cid):
    """1.0.44：带 per-container 锁的检查入口，与 upgrade() 同一套防连点语义。

    检查更新在 pull 回退模式下同样会阻塞几十秒，旧版仅靠前端按钮短暂 disabled，
    刷新 DOM / 连点 / 脚本调用都能绕开，导致重复探测与缓存互相覆盖。这里：
      · 同一 cid 已有检查在途 → {ok:false, code:BUSY}，前端专门 toast；
      · 写 _checking 状态，build_containers 注入 checking 字段，
        页面自动刷新后按钮仍保持「检查中…」禁用；
      · per-cid 锁串行，finally 必清理，异常也不卡死。
    """
    with _check_lock:
        if cid in _checking:
            started = _checking[cid].get("startedAt", 0)
            return {"ok": False, "code": "BUSY",
                    "error": "该容器正在检查更新中，请勿重复点击（已运行 %.0f 秒）" % (time.time() - started)}
        _checking[cid] = {"name": cid[:12], "startedAt": time.time(), "phase": "探测中"}
        lock = _check_locks.setdefault(cid, threading.Lock())
    acquired = lock.acquire(blocking=False)
    if not acquired:
        with _check_lock:
            _checking.pop(cid, None)
        return {"ok": False, "code": "BUSY", "error": "该容器正在检查更新中，请勿重复点击"}
    try:
        return _do_check_update(cid)
    except Exception as ex:
        return {"ok": False, "error": "检查异常：" + str(ex)[:200]}
    finally:
        lock.release()
        with _check_lock:
            _checking.pop(cid, None)


def _do_upgrade(cid):
    """升级的实际实现（由 upgrade() 加 per-container 锁后调用）。
    1.0.20：image 的 Config.Image 若是 sha256: 摘要（Compose 重建常见），
    先经 resolve_image_ref 还原 repo:tag 再 pull，否则 /images/create 会 404。"""
    st, ins = dkr_json("GET", "/containers/%s/json" % cid, timeout=15)
    if st != 200 or not isinstance(ins, dict):
        return {"ok": False, "error": "无法读取容器信息"}
    name = (ins.get("Name") or "").lstrip("/")
    raw_image = ins.get("Config", {}).get("Image", "")
    old_id = ins.get("Image", "")
    image = resolve_image_ref(raw_image) or raw_image
    repo, tag = split_image(image)

    online, pull_err = pull_if_possible(image)
    new_id = local_image_id(image)
    if not new_id:
        return {"ok": False, "error": "本地找不到镜像 " + image}
    if old_id and new_id == old_id:
        # 治本配套：以升级同口径确认「已是最新」后，同步清掉该容器缓存的「新镜像」
        # 徽标，避免面板上徽标与下方 toast 同时出现、自相矛盾。
        with _update_lock:
            stale = _update_cache.get(cid)
            if stale:
                stale["hasUpdate"] = False
                stale["checkedAt"] = time.time()
                stale["message"] = "已是最新版本"
        return {
            "ok": True, "changed": False,
            "message": ("镜像已是最新，无需重建" if online else
                        "镜像仓库不可达且本地无新版本，未做任何更改。可先用加速源 pull 同名 tag 再点升级"),
        }

    # 备份原配置，便于人工回滚
    backup_file = os.path.join(DATA_DIR, "backup-%s-%d.json" % (re.sub(r"[^\w.-]", "_", name), int(time.time())))
    with open(backup_file, "w", encoding="utf-8") as f:
        json.dump(ins, f, ensure_ascii=False, indent=1)

    cfg = ins.get("Config") or {}
    host = dict(ins.get("HostConfig") or {})
    create = {
        "Image": image,
        "Hostname": cfg.get("Hostname", ""),
        "Domainname": cfg.get("Domainname", ""),
        "User": cfg.get("User", ""),
        "Env": cfg.get("Env"),
        "Cmd": cfg.get("Cmd"),
        "Entrypoint": cfg.get("Entrypoint"),
        "WorkingDir": cfg.get("WorkingDir", ""),
        "Labels": cfg.get("Labels") or {},
        "ExposedPorts": cfg.get("ExposedPorts") or {},
        "Healthcheck": cfg.get("Healthcheck"),
        "StopSignal": cfg.get("StopSignal"),
        "Volumes": cfg.get("Volumes"),
        "Tty": cfg.get("Tty", False),
        "OpenStdin": cfg.get("OpenStdin", False),
        "StdinOnce": cfg.get("StdinOnce", False),
        "AttachStdin": False, "AttachStdout": False, "AttachStderr": False,
        "HostConfig": host,
    }
    nets = (ins.get("NetworkSettings") or {}).get("Networks") or {}
    if nets:
        create["NetworkingConfig"] = {"EndpointsConfig": nets}
    # 这些字段 create 不接受
    for k in ("AutoRemove", "Links", "VolumeDriver"):
        host.pop(k, None)

    was_running = (ins.get("State") or {}).get("Running", False)
    backup_name = "%s-backup-%d" % (name, int(time.time()))

    def rollback(msg):
        # 尽力把旧容器名字与状态还原
        try:
            dkr("POST", "/containers/%s/rename?name=%s" % (backup_name, urllib.parse.quote(name)))
            if was_running:
                dkr("POST", "/containers/%s/start" % cid, timeout=30)
        except Exception:
            pass
        return {"ok": False, "error": msg + "（已尝试回滚，旧容器保留）"}

    # 1. 停旧 + 改名让出容器名
    if was_running:
        s1, _ = dkr("POST", "/containers/%s/stop?t=15" % cid, timeout=60)
        if s1 not in (204, 304):
            return {"ok": False, "error": "停止旧容器失败 HTTP %d，未做任何更改" % s1}
    s2, r2 = dkr("POST", "/containers/%s/rename?name=%s" % (cid, urllib.parse.quote(backup_name)), timeout=20)
    if s2 != 204:
        return rollback("旧容器改名失败 HTTP %d" % s2)

    # 2. 创建新容器
    s3, r3 = dkr_json("POST", "/containers/create?name=%s" % urllib.parse.quote(name),
                      body=create, timeout=60)
    if s3 not in (201, 200) or not isinstance(r3, dict) or not r3.get("Id"):
        return rollback("创建新容器失败 HTTP %d：%s" % (s3, str(r3)[:220]))
    new_cid = r3["Id"]

    # 3. 启动并做健康检查
    s4, _ = dkr("POST", "/containers/%s/start" % new_cid, timeout=60)
    if s4 not in (204, 304):
        try:
            dkr("DELETE", "/containers/%s?force=1" % new_cid)
        except Exception:
            pass
        return rollback("新容器启动失败 HTTP %d" % s4)

    # 治本配套：新容器已换镜像 ID，异步强制重扫一次，让全局横幅/徽标及时归位
    threading.Thread(target=scan_all_updates, args=(True,), daemon=True).start()
    return {
        "ok": True, "changed": True,
        "message": "升级完成，旧容器已保留为 %s（停止状态）" % backup_name,
        "newId": new_cid[:12], "backup": backup_name, "configBackup": os.path.basename(backup_file),
    }


def upgrade(cid):
    """1.0.44：带 per-container 锁的升级入口。

    upgrade 是同步阻塞几十秒的操作（pull + 停 + 重建），若不加锁，用户连点两下
    会让两次请求同时进入 stop/rename/create，第二次作用在已被第一次改名的容器上，
    报「改名失败」并回滚 —— 表现就是「要点好几次才成功」。这里：
      · 用 _upgrade_lock 保护状态表，同一 cid 已有进行中任务时直接返回
        {ok:false, code:BUSY}，前端据此保持「升级中…」禁用态；
      · 把进行中状态写入 _upgrading，build_containers 注入 upgrading 字段，
        DOM 重建后按钮仍禁用；
      · 用 per-cid 线程锁串行化（try_acquire 非阻塞），finally 必清理状态。
    """
    with _upgrade_lock:
        if cid in _upgrading:
            started = _upgrading[cid].get("startedAt", 0)
            return {"ok": False, "code": "BUSY",
                    "error": "该容器正在升级中，请勿重复点击（已运行 %.0f 秒）" % (time.time() - started)}
        # 立即占位，防止并发第二个请求挤进来
        _upgrading[cid] = {"name": cid[:12], "startedAt": time.time(), "phase": "准备中"}
        # 每个 cid 一把可重入锁：同 cid 串行，不同 cid 并行
        lock = _upgrade_locks.setdefault(cid, threading.Lock())
    acquired = lock.acquire(blocking=False)
    if not acquired:
        with _upgrade_lock:
            _upgrading.pop(cid, None)
        return {"ok": False, "code": "BUSY", "error": "该容器正在升级中，请勿重复点击"}
    try:
        return _do_upgrade(cid)
    except Exception as ex:
        return {"ok": False, "error": "升级异常：" + str(ex)[:200]}
    finally:
        lock.release()
        with _upgrade_lock:
            _upgrading.pop(cid, None)


# ---------------------------------------------------------------- config
def load_config():
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    try:
        with _config_lock:
            if os.path.exists(CONFIG_FILE):
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    user = json.load(f)
                if isinstance(user, dict):
                    # 1.0.1 → 1.0.2：把旧默认副标题升级为新默认值，用户自定义值不动
                    old_ver = user.get("configVersion", 1)
                    v2 = not isinstance(old_ver, int) or old_ver < 2
                    v3 = not isinstance(old_ver, int) or old_ver < 3
                    legacy = v2 and user.get("subtitle") in (None, "", "容器管理")
                    cfg.update(user)
                    if legacy:
                        cfg["subtitle"] = DEFAULT_CONFIG["subtitle"]
                    # 旧配置升级：没自定义过分组的机器（刚部署完的）直接享受
                    # 「全部集中到常用服务」；已有自定义分组的保持按项目分组，不打乱布局
                    if v3 and "groupMode" not in user:
                        custom_groups = bool(user.get("groups")) or bool(user.get("containerGroups"))
                        cfg["groupMode"] = "project" if custom_groups else "single"
                    cfg["configVersion"] = DEFAULT_CONFIG["configVersion"]
    except Exception:
        pass
    return cfg


def save_config(cfg):
    clean = {}
    for k, v in cfg.items():
        if k in DEFAULT_CONFIG:
            clean[k] = v
    with _config_lock:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(clean, f, ensure_ascii=False, indent=2)
    return clean


def list_assets():
    result = {"wallpaper": [], "icon": [], "card": []}
    for kind in result:
        d = os.path.join(UPLOAD_DIR, kind)
        if os.path.isdir(d):
            for fn in sorted(os.listdir(d)):
                result[kind].append({"name": fn, "url": "/media/%s/%s" % (kind, urllib.parse.quote(fn))})
    return result


SAFE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".bmp", ".avif"}


def handle_upload(kind, filename, data):
    if kind not in ("wallpaper", "icon", "card"):
        return None, "kind 只能是 wallpaper / icon / card"
    ext = os.path.splitext(filename)[1].lower()
    if ext not in SAFE_EXT:
        return None, "只支持图片格式：%s" % ", ".join(sorted(SAFE_EXT))
    if len(data) > 30 * 1024 * 1024:
        return None, "文件超过 30MB"
    safe = "%s-%d-%s%s" % (kind, int(time.time() * 1000),
                           base64.b16encode(os.urandom(3)).decode().lower(), ext)
    path = os.path.join(UPLOAD_DIR, kind, safe)
    with open(path, "wb") as f:
        f.write(data)
    return {"name": filename, "url": "/media/%s/%s" % (kind, urllib.parse.quote(safe))}, None


# ---------------------------------------------------------------- 安全辅助
def _inside(base, target):
    """按路径分量判断包含关系，避免 /app/web_evil 之类字符串前缀绕过 /app/web。"""
    base, target = os.path.abspath(base), os.path.abspath(target)
    try:
        return os.path.commonpath([base, target]) == base
    except ValueError:
        return False


# 登录失败限速：纯内存计数，成功即清零；正常输错 1~2 次完全无感。
_login_fails = {}   # client ip -> (连续失败次数, 解锁时间戳)
_login_lock = threading.Lock()
LOGIN_MAX_FAILS = 5
LOGIN_LOCK_SECONDS = 30

# 安全加固：POST 请求体上限（在读取之前按 Content-Length 校验）。
# ThreadingHTTPServer 每连接一线程，未登录客户端若声明超大 Content-Length，
# rfile.read(length) 会同时占住线程并分配大块内存。故鉴权前置 + 分档限长：
#   · /api/login  只需密码字段，8 KB 足够；
#   · /api/upload 与 handle_upload() 的 30 MB 上限对齐（不能误伤自定义图标上传）；
#   · 其它 /api/* 为 JSON/指令，1 MB 远超实际需求。
MAX_BODY_LOGIN = 8 * 1024
MAX_BODY_API = 1024 * 1024
MAX_BODY_UPLOAD = 30 * 1024 * 1024


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    # HTTP Server 头也曾硬编码 1.0.14 漏改过 —— 改为动态引用，杜绝再漏
    server_version = "LiteDock/" + APP_VERSION

    def log_message(self, fmt, *args):
        print("[%s] %s" % (time.strftime("%H:%M:%S"), fmt % args), flush=True)

    def _check_auth(self):
        """访问密码门禁：恒定时间比对，防时序侧信道；中文密码按 UTF-8 编码后比对。"""
        if not ACCESS_PASSWORD:
            return True
        return hmac.compare_digest(
            (self.headers.get(AUTH_HEADER, "") or "").encode("utf-8"),
            ACCESS_PASSWORD.encode("utf-8"))

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, obj, code=200):
        self._send(code, obj)

    def _file(self, path):
        if not os.path.isfile(path):
            return self._send(404, "Not Found", "text/plain; charset=utf-8")
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json", "image/svg+xml"):
            ctype += "; charset=utf-8"
        with open(path, "rb") as f:
            data = f.read()
        extra = {"Cache-Control": "public, max-age=300"}
        # 上传资源禁止 MIME 嗅探；SVG 即使被直接打开也不执行脚本。
        if _inside(UPLOAD_DIR, path):
            extra["X-Content-Type-Options"] = "nosniff"
            if ctype.startswith("image/svg+xml"):
                extra["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'"
        self._send(200, data, ctype, extra)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        p = urllib.parse.unquote(u.path)
        q = urllib.parse.parse_qs(u.query)
        try:
            # 静态资源（页面 / 资源）始终放行；只有 /api/* 受访问密码保护。
            # 1.0.27：/api/health 例外放行——Docker HEALTHCHECK 与 APP「测试连接」探针不带
            # token，若被门禁拦成 401，容器会被判 unhealthy（部分 NAS 项目页显示「非正常」）。
            if p.startswith("/api/") and p != "/api/health" and not self._check_auth():
                return self._send(401, {"ok": False, "error": "需要密码访问", "code": "NEED_AUTH"},
                                  "application/json; charset=utf-8")
            if p == "/" or p == "/index.html":
                return self._file(os.path.join(WEB_DIR, "index.html"))

            if p.startswith("/media/"):
                parts = p.split("/")
                if len(parts) != 4 or parts[2] not in ("wallpaper", "icon", "card"):
                    return self._send(403, "Forbidden", "text/plain")
                target = os.path.normpath(os.path.join(UPLOAD_DIR, parts[2], parts[3]))
                if not _inside(os.path.join(UPLOAD_DIR, parts[2]), target):
                    return self._send(403, "Forbidden", "text/plain")
                return self._file(target)

            if p.startswith("/assets/"):
                target = os.path.normpath(os.path.join(WEB_DIR, p.lstrip("/")))
                if not _inside(WEB_DIR, target):
                    return self._send(403, "Forbidden", "text/plain")
                return self._file(target)

            if p == "/api/state":
                info = get_info()
                containers = build_containers()
                cfg = load_config()
                _, upd_ts, upd_busy = _update_snapshot()
                prog, last_err = _progress_snapshot()
                available = sum(1 for c in containers
                                if (c.get("update") or {}).get("hasUpdate"))
                return self._json({"ok": True, "appVersion": APP_VERSION,
                                   "info": info, "containers": containers,
                                   "config": cfg, "assets": list_assets(),
                                   "updateSummary": {"available": available,
                                                     "checkedAt": upd_ts,
                                                     "enabled": bool(cfg.get("updateCheckEnabled", True)),
                                                     "netMode": _net_mode_snapshot(),
                                                     "scanning": bool(upd_busy),
                                                     "progress": prog,
                                                     "lastError": last_err}})

            if p == "/api/info":
                return self._json(get_info())

            if p == "/api/config":
                return self._json(load_config())

            if p == "/api/assets":
                return self._json(list_assets())

            if p == "/api/backups":
                return self._json({"ok": True, "backups": list_backups()})

            m = re.match(r"^/api/container/([^/]+)/logs$", p)
            if m:
                return self._json(get_logs(m.group(1), int(q.get("tail", ["150"])[0])))

            if p == "/api/health":
                # 1.0.27：健康探针保持轻量且与密码解耦。用 2s 短超时探测 docker.sock，
                # 无论 socket 是否就绪都回 200（ok 字段反映 socket 状态）——避免 NAS 上
                # socket 抖动/慢响应把整个容器拖成 unhealthy（外层 HEALTHCHECK 仅 3s）。
                try:
                    st, _ = dkr_json("GET", "/version", timeout=2)
                    socket_ok = (st == 200)
                except Exception:
                    socket_ok = False
                # 安全加固：免密探针只回存活状态与版本号，不泄漏 Docker Socket
                # 路径 / API 版本（与 README 安全说明「只返回存活状态与版本号」一致）。
                return self._json({"ok": socket_ok, "version": APP_VERSION})

            return self._send(404, "Not Found", "text/plain")
        except Exception as e:
            traceback.print_exc()
            return self._json({"ok": False, "error": str(e)}, 500)

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        p = urllib.parse.unquote(u.path)
        q = urllib.parse.parse_qs(u.query)
        try:
            # 安全加固：鉴权前置到读取请求体之前。未登录请求直接 401，
            # 不消耗任何 body 字节，也就不给未认证客户端制造内存/线程开销。
            # /api/login 例外（它本身就是取凭证的入口），但它有独立的 8 KB 上限。
            # 所有「读取前拒绝」分支都主动关闭连接：客户端可能仍在发送 body，
            # 不关闭的话残留字节会被当成下一个请求解析，且线程被白占。
            def reject(code, msg):
                self.close_connection = True
                return self._json({"ok": False, "error": msg}, code)

            if p != "/api/login" and p.startswith("/api/") and not self._check_auth():
                self.close_connection = True
                return self._send(401, {"ok": False, "error": "需要密码访问", "code": "NEED_AUTH"},
                                  "application/json; charset=utf-8")

            # 读取之前严格校验 Content-Length：缺失 / 非法 / 负数 / 超限一律拒绝，
            # 且绝不调用 rfile.read（避免按客户端声明值分配内存或阻塞等数据）。
            raw_length = self.headers.get("Content-Length")
            if raw_length is None or raw_length == "":
                return reject(411, "缺少 Content-Length")
            try:
                length = int(raw_length)
            except (TypeError, ValueError):
                return reject(400, "Content-Length 非法")
            if length < 0:
                return reject(400, "Content-Length 非法")
            limit = (MAX_BODY_LOGIN if p == "/api/login" else
                     MAX_BODY_UPLOAD if p == "/api/upload" else MAX_BODY_API)
            if length > limit:
                return reject(413, "请求体过大")
            raw = self.rfile.read(length) if length else b""

            # 登录接口始终开放：用于校验访问密码并返回是否启用。
            if p == "/api/login":
                ip = self.client_address[0]
                now = time.time()
                with _login_lock:
                    cnt, until = _login_fails.get(ip, (0, 0))
                    if now >= until and cnt >= LOGIN_MAX_FAILS:
                        cnt, until = 0, 0
                        _login_fails.pop(ip, None)
                    if now < until:
                        return self._json({"ok": False, "error": "尝试次数过多，请稍后再试"}, 429)
                try:
                    d = json.loads(raw.decode("utf-8")) if raw else {}
                except Exception:
                    return self._json({"ok": False, "error": "JSON 格式错误"}, 400)
                pw = (d or {}).get("password", "")
                if not ACCESS_PASSWORD:
                    return self._json({"ok": True, "enabled": False})
                if hmac.compare_digest(str(pw).encode("utf-8"), ACCESS_PASSWORD.encode("utf-8")):
                    with _login_lock:
                        _login_fails.pop(ip, None)
                    return self._json({"ok": True, "enabled": True})
                with _login_lock:
                    cnt, _ = _login_fails.get(ip, (0, 0))
                    cnt += 1
                    until = now + LOGIN_LOCK_SECONDS if cnt >= LOGIN_MAX_FAILS else 0
                    _login_fails[ip] = (cnt, until)
                if cnt >= LOGIN_MAX_FAILS:
                    return self._json({"ok": False, "error": "尝试次数过多，请稍后再试"}, 429)
                return self._json({"ok": False, "error": "密码错误"}, 401)

            # 鉴权已在读取请求体之前完成（见本方法开头）。
            if p == "/api/config":
                try:
                    cfg = json.loads(raw.decode("utf-8"))
                except Exception:
                    return self._json({"ok": False, "error": "JSON 格式错误"}, 400)
                return self._json({"ok": True, "config": save_config(cfg)})

            if p == "/api/upload":
                kind = q.get("kind", ["wallpaper"])[0]
                filename = q.get("name", ["upload.png"])[0]
                res, err = handle_upload(kind, filename, raw)
                if err:
                    return self._json({"ok": False, "error": err}, 400)
                return self._json({"ok": True, **res})

            m = re.match(r"^/api/container/([^/]+)/(start|stop|restart|pause|unpause)$", p)
            if m:
                cid, action = m.group(1), m.group(2)
                # 1.0.26 自我保护：禁止通过面板停止/重启/暂停自己，否则管理界面自断，
                # restart:unless-stopped 不会拉起手动 stop，只能 SSH 救回。
                if action in ("stop", "restart", "pause") and is_self(cid):
                    return self._json({"ok": False, "code": "SELF_PROTECTED",
                                       "error": "这是 LiteDock 本体容器，禁止在面板内停止/重启/暂停自己（会导致管理界面中断）。请在 NAS 的容器管理界面中操作。"}, 403)
                path = "/containers/%s/%s" % (cid, action)
                if action in ("stop", "restart"):
                    path += "?t=10"
                st, body = dkr("POST", path, timeout=60)
                if st in (204, 200, 304):
                    invalidate_stats()
                    return self._json({"ok": True, "action": action, "status": st})
                return self._json({"ok": False, "error": "HTTP %d %s" %
                                   (st, body.decode("utf-8", "replace")[:200])}, 500)

            # 1.0.41：手动"全部检查"——同步等本轮扫描真正完成再返回明确结果。
            # 修复旧版竞态：旧代码等 busy 清零后直接 scan_all_updates(force=True)，
            # 但后台守护线程可能在两者之间又抢到锁 → 返回「扫描进行中」→ 前端误报
            # 「检查失败：扫描进行中」（用户截图里的报错）。新版改成 while 重试：
            # 遇到「扫描进行中」就继续等，直到真正拿到一轮结果或超时，绝不把内部
            # 竞态暴露成失败。摘要模式秒级完成，正常 1~3 秒内返回。
            if p == "/api/updates/refresh":
                deadline = time.time() + 90
                err = ""
                while time.time() < deadline:
                    _, _, busy = _update_snapshot()
                    if busy:
                        time.sleep(0.2)
                        continue
                    _, _, err = scan_all_updates(force=True)
                    if err == "扫描进行中":
                        # 后台线程抢先了：等它跑完，用它的结果，不再另起一轮
                        time.sleep(0.2)
                        continue
                    break
                snap, ts, _ = _update_snapshot()
                available = sum(1 for u in snap.values() if u.get("hasUpdate"))
                ok = bool(ts) and not err
                return self._json({"ok": ok, "available": available,
                                   "checkedAt": ts, "netMode": _net_mode_snapshot(),
                                   "message": ("检查完成" if ok else (err or "检查超时，请稍候重试"))})

            # 1.0.40：代理连通性测试——用请求体里传来的当前值实测，不写入配置。
            # 前端「检测」按钮调用；地址填错当场可见，无需先保存。
            if p == "/api/proxy/test":
                try:
                    d = json.loads(raw.decode("utf-8")) if raw else {}
                except Exception:
                    d = {}
                test_proxy = str((d or {}).get("proxy") or "").strip()
                images = (d or {}).get("images") or []
                if not isinstance(images, list):
                    images = []
                t0 = time.time()
                reachable = registry_reachable(test_proxy, images, timeout=5.0)
                elapsed = time.time() - t0
                if not test_proxy:
                    msg = ("直连可达，无需代理" if reachable else
                           "直连不通，建议填代理地址或依赖本地 pull 复核")
                else:
                    msg = ("代理可用（%.1f 秒响应）" % elapsed if reachable else
                           "代理不可用或超时，检测时会自动改用本地 pull")
                return self._json({"ok": True, "reachable": reachable,
                                   "elapsed": round(elapsed, 2), "proxy": test_proxy,
                                   "message": msg})

            m = re.match(r"^/api/container/([^/]+)/check$", p)
            if m:
                return self._json(check_update(m.group(1)))

            m = re.match(r"^/api/container/([^/]+)/upgrade$", p)
            if m:
                cid = m.group(1)
                # 1.0.26 自我保护：升级自己会停旧建新，中途面板失联且回滚依赖自身进程，
                # 风险极高，禁止通过面板操作本体（用部署脚本升级 Web 才是正确路径）。
                if is_self(cid):
                    return self._json({"ok": False, "code": "SELF_PROTECTED",
                                       "error": "这是 LiteDock 本体容器，禁止在面板内升级重建自己。请用 NAS 上的部署脚本升级。"}, 403)
                res = upgrade(cid)
                invalidate_stats()
                return self._json(res)

            # 1.0.24：Compose 项目批量启停 / 升级备份回退与清理
            m = re.match(r"^/api/project/([^/]+)/(start|stop|restart)$", p)
            if m:
                return self._json(project_action(m.group(1), m.group(2)))

            m = re.match(r"^/api/backup/([^/]+)/rollback$", p)
            if m:
                return self._json(rollback_backup(m.group(1)))

            m = re.match(r"^/api/backup/([^/]+)/delete$", p)
            if m:
                return self._json(delete_backup(m.group(1)))

            return self._send(404, "Not Found", "text/plain")
        except Exception as e:
            traceback.print_exc()
            return self._json({"ok": False, "error": str(e)}, 500)


def advertised_url():
    """1.0.27：拼出对外访问地址。
    宿主端口从「自身容器」的端口映射读取（各 NAS 映射的宿主端口可能不同，不能写死）；
    宿主 IP 容器内无法可靠得知，用可选的 LITEDOCK_PUBLIC_HOST 环境变量，留空显示占位提示。
    """
    host = PUBLIC_HOST or "<NAS的IP>"
    host_port = str(PORT)
    cid = SELF_ID or SELF_NAME
    if cid:
        try:
            st, ins = dkr_json("GET", "/containers/%s/json" % urllib.parse.quote(cid), timeout=3)
            if st == 200 and ins:
                pm = (((ins.get("NetworkSettings") or {}).get("Ports") or {})
                      .get(str(PORT) + "/tcp") or [])
                if pm and pm[0].get("HostPort"):
                    host_port = str(pm[0]["HostPort"])
        except Exception:
            pass
    return "http://%s:%s" % (host, host_port)


def main():
    # 通用版安全底线：未设置访问密码时拒绝启动，杜绝 docker.sock≈root 的容器裸奔。
    # 需要临时本地调试可显式设 LITEDOCK_ALLOW_NOAUTH=1 绕过（仅限受信任的隔离环境）。
    if not ACCESS_PASSWORD and os.environ.get("LITEDOCK_ALLOW_NOAUTH") != "1":
        print("=" * 56, flush=True)
        print("  [ refusing to start ] ACCESS_PASSWORD is empty.", flush=True)
        print("  LiteDock mounts docker.sock (≈ host root). A public/通用 deployment", flush=True)
        print("  must set a password. Add to your compose environment:", flush=True)
        print("    - ACCESS_PASSWORD=<your-strong-password>", flush=True)
        print("  For isolated local debugging only: LITEDOCK_ALLOW_NOAUTH=1", flush=True)
        print("=" * 56, flush=True)
        raise SystemExit(1)
    os.chdir(WEB_DIR)
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    srv.daemon_threads = True
    print("LiteDock listening on :%d | docker.sock=%s | data=%s" %
          (PORT, DOCKER_SOCK, DATA_DIR), flush=True)
    negotiate_api()
    # 1.0.35：启动后台更新检测线程（延迟首扫 + 周期扫描，config 可关）
    start_update_scanner()
    try:
        st, _ = dkr_json("GET", "/version", timeout=5)
        print("Docker API %s:" % API, "OK" if st == 200 else "HTTP %d (检查 socket 挂载)" % st, flush=True)
    except Exception as e:
        print("Docker API 连接失败:", e, flush=True)
    # 1.0.27：启动完成后打印访问地址；设置了访问密码才打印密码行（敏感信息不落空日志）。
    print("=" * 56, flush=True)
    print("  LiteDock %s 已就绪" % APP_VERSION, flush=True)
    print("  访问地址: %s" % advertised_url(), flush=True)
    if not PUBLIC_HOST:
        print("  (如需显示完整地址，在 compose 环境变量加 LITEDOCK_PUBLIC_HOST=<NAS的IP>)", flush=True)
    if ACCESS_PASSWORD:
        print("  访问密码: %s" % ACCESS_PASSWORD, flush=True)
    print("=" * 56, flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
