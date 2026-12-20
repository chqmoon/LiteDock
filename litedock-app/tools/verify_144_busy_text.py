"""APP 1.0.37 BUSY 精准文案验证：源与构建产物一致性 + 分支逻辑正确性。
纯静态，无需浏览器——bundle.js 是 build_bundle.py 从 detail.js 生成的产物，
两者 BUSY 分支必须逐字一致；并核对分支标题/内容/key 正确。
"""
import os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WS = os.path.dirname(ROOT)
SRC = os.path.join(WS, "litedock-miniprogram", "pages", "detail", "detail.js")
BUNDLE = os.path.join(ROOT, "www", "js", "bundle.js")

ok = 0
fail = 0
def chk(name, cond, extra=""):
    global ok, fail
    if cond:
        ok += 1; print("  OK   " + name)
    else:
        fail += 1; print("  FAIL " + name + (" :: " + extra if extra else ""))

src = open(SRC, encoding="utf-8").read()
bun = open(BUNDLE, encoding="utf-8").read()

# 1) 源里两个分支的关键断言
chk("源 checkUpdate 识别 BUSY", "const busy = d.code === 'BUSY';" in src)
chk("源 checkUpdate 精准标题", "title: busy ? '正在检查中' : '检查更新失败'" in src)
chk("源 doUpgrade 识别 BUSY", "const busy = !d.ok && d.code === 'BUSY';" in src)
chk("源 doUpgrade 精准标题", "busy ? '正在升级中' : '升级未完成'" in src)

# 2) bundle（构建产物）必须含同样分支——证明改动已进 APP 前端
chk("bundle checkUpdate BUSY 分支", "const busy = d.code === 'BUSY';" in bun)
chk("bundle checkUpdate 标题", "title: busy ? '正在检查中' : '检查更新失败'" in bun)
chk("bundle doUpgrade BUSY 分支", "const busy = !d.ok && d.code === 'BUSY';" in bun)
chk("bundle doUpgrade 标题", "busy ? '正在升级中' : '升级未完成'" in bun)

# 3) 与后端 BUSY code 对齐（后端返回 code:BUSY）
srv = os.path.join(WS, "litedock", "app", "server.py")
s = open(srv, encoding="utf-8").read()
chk("后端 check 返回 BUSY", '"code": "BUSY"' in s and "该容器正在检查更新中" in s)

print("\n结果: %d OK / %d FAIL" % (ok, fail))
sys.exit(1 if fail else 0)
