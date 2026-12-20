#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""1.0.40 专项：Web 移除右上状态点 + APP 更新机制与 Web 对齐。
静态契约验证（本机无 Docker/浏览器，读源码断言）。"""
import os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WEB = os.path.join(ROOT, "litedock", "app", "web", "assets")
MP = os.path.join(ROOT, "litedock-miniprogram")
APWWW = os.path.join(ROOT, "litedock-app", "www")
LD = os.path.join(ROOT, "litedock-app", "www", "js")

P = F = 0
def ok(name, cond, detail=""):
    global P, F
    if cond:
        P += 1; print("  ✓ " + name)
    else:
        F += 1; print("  ✘ " + name + ("  << " + str(detail) if detail else ""))

def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()

print("=== A. Web 卡片右上角状态点移除 ===")
css = read(os.path.join(WEB, "app.css"))
ok("A1 主题模式 ::after 状态点规则已删除",
   "body.theme-on .ct::after{" not in css)
ok("A2 保留移除说明", "1.0.37 按用户要求移除" in css)
ok("A3 状态条 4px 仍在", "body.theme-on .ct::before{width:4px}" in css)
ok("A4 停止态降饱和仍在", "body.theme-on .ct.is-stopped{opacity:.72;filter:saturate(.55)}" in css)

print("=== B. Web 版本 1.0.40 / 资源 1041 ===")
srv = read(os.path.join(ROOT, "litedock", "app", "server.py"))
ok("B1 APP_VERSION=1.0.44", 'APP_VERSION = "1.0.44"' in srv)
html = read(os.path.join(ROOT, "litedock", "app", "web", "index.html"))
ok("B2 无旧资源版本 1037", "?v=1037" not in html)
ok("B3 新资源版本 1048", html.count("?v=1048") >= 3)
dock = read(os.path.join(ROOT, "litedock", "Dockerfile"))
ok("B4 Dockerfile 版本 1.0.44", 'image.version="1.0.44"' in dock)

print("=== C. APP 顶栏四项（与 Web 同口径）===")
wxml = read(os.path.join(MP, "pages", "index", "index.wxml"))
ok("C1 已停止项 + stopped", "已停止" in wxml and "vm.stopped" in wxml)
ok("C2 镜像项 + images", "镜像" in wxml and "vm.images" in wxml)
ok("C3 可更新项 + updateAvailable", "可更新" in wxml and "vm.updateAvailable" in wxml)
ok("C4 旧的容器总数/分组/宿主机已移除",
   "容器总数" not in wxml and "vm.groupCount" not in wxml.split('class="stat-panel"')[1].split("</view>")[0])
ok("C5 可更新项绑定点击事件", 'bindtap="checkAllUpdates"' in wxml)
tpl = read(os.path.join(APWWW, "js", "templates.js"))
ok("C6 APP 模板同步四项",
   all(k in tpl for k in ["已停止", "镜像", "可更新", "vm.stopped", "vm.images", "vm.updateAvailable"]))
ok("C7 APP 模板可更新项可点",
   'data-ev="checkAllUpdates"' in tpl)

print("=== D. APP 检查全部机制 ===")
api = read(os.path.join(MP, "utils", "api.js"))
ok("D1 refreshAll 端点一致", "/api/updates/refresh" in api and "refreshAll:" in api)
ok("D2 超时 90s", "refreshAll: () => request('POST', '/api/updates/refresh', undefined, 90000)" in api)
idx = read(os.path.join(MP, "pages", "index", "index.js"))
ok("D3 checkAllUpdates 方法存在", "checkAllUpdates()" in idx)
ok("D4 检查中提示", "正在检查全部容器" in idx)
ok("D5 完成明确回音", "检查完成：发现" in idx and "全部已是最新" in idx)
ok("D6 超时兜底", "检查超时" in idx)
bundle = read(os.path.join(LD, "bundle.js"))
ok("D7 bundle 含 refreshAll", "refreshAll: () => request('POST', '/api/updates/refresh'" in bundle)
ok("D8 bundle 含 checkAllUpdates", "checkAllUpdates()" in bundle)
cssgen = read(os.path.join(APWWW, "css", "litedock.css"))
ok("D9 s-orange 语义化到 st-pause", "s-orange { background: var(--st-pause" in cssgen)

print("=== E. APP 版本 1.0.37 / vc37 ===")
shim = read(os.path.join(LD, "wx-shim.js"))
ok("E1 APP_VERSION=1.0.37", "LD.APP_VERSION = '1.0.37'" in shim)
apkpy = read(os.path.join(ROOT, "litedock-app", "tools", "build_apk.py"))
ok("E2 APK 输出名 1.0.37", "LiteDock-App-1.0.37.apk" in apkpy)
gradle = read(r"C:\ldbuild\app\android\app\build.gradle")
ok("E3 versionCode 38", "versionCode 38" in gradle)
ok("E4 versionName 1.0.37", 'versionName "1.0.37"' in gradle)

print("\n=== 结果：%d PASS / %d FAIL ===" % (P, F))
sys.exit(1 if F else 0)
