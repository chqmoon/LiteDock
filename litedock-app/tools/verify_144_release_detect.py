#!/usr/bin/env python3
"""验证 APP 自更新能检测到刚发布的 1.0.37：
用真实 GitHub /releases/latest 数据，复刻 bundle.js 的 checkAppUpdate 判定：
  tag 去 app-v 前缀 → 版本比较 → asset(带 sha256 digest) → 结论
- 旧版 1.0.36 应检出更新（hasUpdate=True）
- 新版 1.0.37 应判定最新（hasUpdate=False）
"""
import json, urllib.request, sys

PROXY = 'http://127.0.0.1:7897'
opener = urllib.request.build_opener(
    urllib.request.ProxyHandler({'https': PROXY, 'http': PROXY}))

def cmpver(a, b):
    pa = [int(x) for x in str(a).lstrip('vV').split('.')]
    pb = [int(x) for x in str(b).lstrip('vV').split('.')]
    for i in range(max(len(pa), len(pb))):
        x = pa[i] if i < len(pa) else 0
        y = pb[i] if i < len(pb) else 0
        if x != y:
            return 1 if x > y else -1
    return 0

P = F = 0
def chk(name, cond, extra=""):
    global P, F
    if cond: P += 1; print("  OK   " + name)
    else: F += 1; print("  FAIL " + name + (" :: " + str(extra)[:200] if extra else ""))

req = urllib.request.Request('https://api.github.com/repos/chqmoon/LiteDock/releases/latest',
                             headers={'User-Agent': 'LiteDock-Verify', 'Accept': 'application/vnd.github+json'})
with opener.open(req, timeout=30) as r:
    d = json.loads(r.read().decode('utf-8'))

tag = str(d.get('tag_name', ''))
latest = tag[5:] if tag.lower().startswith('app-v') else tag
assets = d.get('assets', [])
import re
asset = next((a for a in assets if str(a.get('name','')).lower().endswith('.apk')
              and re.match(r'^sha256:[0-9a-f]{64}$', str(a.get('digest','')), re.I)), None)

chk('latest Release tag = app-v1.0.37', tag == 'app-v1.0.37', tag)
chk('提取版本号 = 1.0.37', latest == '1.0.37', latest)
chk('存在带 sha256 digest 的 APK', asset is not None,
    [(a.get('name'), a.get('digest')) for a in assets])
chk('APK digest 格式合法', bool(asset and re.match(r'^sha256:[0-9a-f]{64}$', asset['digest'], re.I)),
    asset.get('digest') if asset else None)

# 判定：旧版能检出，新版不误报
old_has = cmpver(latest, '1.0.36') > 0
new_has = cmpver(latest, '1.0.37') > 0
chk('旧版 1.0.36 → 检出新版本', old_has is True)
chk('新版 1.0.37 → 已是最新', new_has is False)

# download_url 可达（HEAD，走代理）
if asset:
    dl = asset.get('browser_download_url', '')
    try:
        rq = urllib.request.Request(dl, method='HEAD', headers={'User-Agent': 'LiteDock-Verify'})
        with opener.open(rq, timeout=30) as rr:
            chk('APK download_url 可达', rr.status == 200, rr.status)
    except Exception as e:
        chk('APK download_url 可达', False, e)

print("\n结果: %d OK / %d FAIL" % (P, F))
sys.exit(1 if F else 0)
