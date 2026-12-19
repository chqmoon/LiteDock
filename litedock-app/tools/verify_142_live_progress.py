"""Web 1.0.42 专项：点「立即检查全部」时更新板块实时显示进度。

背景：旧版 15s 轮询只重绘图标/壁纸/分组三个抽屉页，更新页不重绘；检查请求
同步等待期间前端也没有独立轮询，用户必须退出设置再进来才能看到状态。

验证方式：静态断言 app.js 中的原地刷新契约（不依赖浏览器）。
"""
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
JS = os.path.join(ROOT, "litedock", "app", "web", "assets", "app.js")
HTML = os.path.join(ROOT, "litedock", "app", "web", "index.html")
SRV = os.path.join(ROOT, "litedock", "app", "server.py")

passed = failed = 0


def ok(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print("  ✓ " + name)
    else:
        failed += 1
        print("  ✘ " + name + ("  " + str(detail) if detail else ""))


def main():
    js = open(JS, encoding="utf-8").read()
    html = open(HTML, encoding="utf-8").read()
    srv = open(SRV, encoding="utf-8").read()

    print("[A] 版本与资源")
    ok("A1 APP_VERSION=1.0.42", 'APP_VERSION = "1.0.42"' in srv)
    ok("A2 资源版本 ?v=1043", html.count("?v=1043") >= 3, html.count("?v=1043"))

    print("[B] 状态节点可原地更新")
    ok('B1 可更新数值有 id', 'id="updAvail"' in js)
    ok('B2 当前模式有 id', 'id="updMode"' in js)
    ok('B3 上次检测/进度有 id', 'id="updTime"' in js)
    ok('B4 原地刷新函数存在', 'function paintUpdateStatus(us)' in js)
    for needle in ['a.textContent = (us.available', 'm.textContent = modeTxt',
                   't.textContent = statusTxt']:
        ok('B5 节点只改 textContent: ' + needle, needle in js)

    print("[C] 刷新链路覆盖更新页")
    ok('C1 load() 中更新页调用原地刷新',
       'if (state.tab === "update") paintUpdateStatus(d.updateSummary || {});' in js)
    ok('C2 更新页不再整页 renderDrawer（避免冲掉未保存输入）',
       'state.tab === "icon" || state.tab === "wall" || state.tab === "group"' in js
       and 'state.tab === "update") renderDrawer()' not in js)
    ok('C3 检查在途也显示检测中', '!!us.scanning || !!state.checkingAll' in js)

    print("[D] 点击检查后的秒级轮询")
    ok('D1 checkingAll 标志初始化', 'checkingAll: false' in js)
    ok('D2 点击时置位', 'state.checkingAll = true;' in js)
    ok('D3 1 秒轮询', '}, 1000);' in js)
    ok('D4 轮询只补 updateSummary',
       'if (d.updateSummary && state.data) state.data.updateSummary = d.updateSummary;' in js)
    ok('D5 轮询刷新顶栏与状态区',
       'renderSummary();' in js and 'paintUpdateStatus(d.updateSummary || {});' in js)
    ok('D6 完成后清轮询', 'clearInterval(pollTimer);' in js)
    ok('D7 完成后复位标志并重绘',
       'state.checkingAll = false;' in js
       and js.rfind('paintUpdateStatus((state.data') > js.rfind('state.checkingAll = false;'))
    ok('D8 隐藏页面时不轮询', 'if (document.hidden) return;' in js)

    print("\n结果: %d PASS / %d FAIL" % (passed, failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
