# -*- coding: utf-8 -*-
"""1.0.44 专项：Compose 项目折叠卡聚合更新徽标（Web / APP / 小程序三端）。

背景：单容器卡有「↻ 新镜像」徽标，但项目一旦合并（collapseProjects）就没有
汇总标记，必须展开才知道有更新；顶栏「可更新 N」也定位不到折叠项目里的容器。
本专项锁定三端聚合字段 + Web 模板/事件 + 自动展开定位逻辑。
"""
import os, sys, re

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WEB = os.path.join(ROOT, "litedock", "app", "web", "assets")
MP = os.path.join(ROOT, "litedock-miniprogram")
AP = os.path.join(ROOT, "litedock-app", "www")

P = F = 0
def ok(name, cond, extra=""):
    global P, F
    if cond:
        P += 1; print("  OK   " + name)
    else:
        F += 1; print("  FAIL " + name + ("  " + str(extra) if extra else ""))

def rd(p):
    with open(p, encoding="utf-8") as f: return f.read()

print("=== 1.0.44 项目折叠卡聚合更新徽标专项 ===\n")

# --- A. Web 端 app.js ---
js = rd(os.path.join(WEB, "app.js"))
print("--- A. Web app.js ---")
ok("A1 版本 1.0.44", 'APP_VERSION = "1.0.44"' in rd(os.path.join(ROOT, "litedock", "app", "server.py")))
ok("A2 projectCardHTML 聚合 updCount", "var updCount = list.filter" in js and "state.updates[c.name] === true" in js)
ok("A3 折叠卡渲染聚合徽标", "upd-flag upd-agg" in js and "data-goupdate=" in js)
ok("A4 徽标文案「N 个可更新」", "个可更新" in js and "此项目内 " in js)
ok("A5 徽标点击展开+定位处理器", "t.closest(\"[data-goupdate]\")" in js and "expList().push(projectKey" in js)
ok("A6 定位先展开收起分组", "colList().splice(colList().indexOf(gk), 1)" in js)
ok("A7 定位先展开所属项目", "expList().indexOf(pk) < 0" in js and "expList().push(pk)" in js)
ok("A8 顶栏定位函数重写含自动展开", "function scrollToFirstUpdate()" in js and "hit.project" in js)

css = rd(os.path.join(WEB, "app.css"))
ok("A9 聚合徽标可点击样式", ".upd-flag.upd-agg{cursor:pointer" in css)
ok("A10 项目内子卡带 data-ctname 供定位", "data-inproject=\"1\" data-ctname=" in js)

# --- B. 小程序源 model + wxml + wxss ---
model = rd(os.path.join(MP, "utils", "model.js"))
wxml = rd(os.path.join(MP, "pages", "index", "index.wxml"))
wxss = rd(os.path.join(MP, "pages", "index", "index.wxss"))
print("--- B. 小程序源 ---")
ok("B1 projectCard 聚合 updCount", "const updCount = list.filter" in model and "c.update && c.update.hasUpdate" in model)
ok("B2 返回对象含 updCount/hasUpd", re.search(r"updCount,\s*\n\s*hasUpd: updCount > 0", model) is not None)
ok("B3 wxml 项目卡渲染聚合徽标", "card.hasUpd" in wxml and "card.updCount" in wxml and "个可更新" in wxml)
ok("B4 徽标可点击展开项目", "upd-agg" in wxml and "catchtap=\"toggleProject\"" in wxml)
ok("B5 wxss 聚合徽标描边", ".upd-flag.upd-agg" in wxss)

# --- C. APP www bundle/templates/wx-shim ---
bundle = rd(os.path.join(AP, "js", "bundle.js"))
tpl = rd(os.path.join(AP, "js", "templates.js"))
shim = rd(os.path.join(AP, "js", "wx-shim.js"))
print("--- C. APP www ---")
ok("C1 bundle 由源重生成含 updCount", "updCount" in bundle and bundle.count("updCount") >= 4)
ok("C2 templates 项目卡渲染聚合徽标", "card.hasUpd" in tpl and "upd-agg" in tpl and "个可更新" in tpl)
ok("C3 徽标走 toggleProject 事件", "data-ev=\"toggleProject\"" in tpl and "upd-agg" in tpl)
ok("C4 APP 版本 1.0.37", "LD.APP_VERSION = '1.0.37'" in shim)
ok("C5 build_apk 输出 1.0.37", "LiteDock-App-1.0.37.apk" in rd(os.path.join(ROOT, "litedock-app", "tools", "build_apk.py")))

# --- D. 资源版本 & 构建产物 ---
idx = rd(os.path.join(ROOT, "litedock", "app", "web", "index.html"))
print("--- D. 版本与资源 ---")
ok("D1 资源 ?v=1048", idx.count("?v=1048") == 3 and "?v=1047" not in idx)
apk = os.path.join(ROOT, "releases", "LiteDock-App-1.0.37.apk")
ok("D2 APK 1.0.37 已构建", os.path.exists(apk) and os.path.getsize(apk) > 4_000_000)

print("\n=== 结果：%d PASS / %d FAIL ===" % (P, F))
sys.exit(1 if F else 0)
