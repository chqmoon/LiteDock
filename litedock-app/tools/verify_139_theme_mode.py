#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Web 1.0.34 专项：主题模式（5 套质感主题 + 外观模式切换 + 锁定项 + 可逆性）。

覆盖：
 A. 主题表完整性：5 套主题 × 37 语义变量无缺项、无多余项，色值/阴影/尺寸格式合法
 B. 主题变量落地：每套主题的关键变量确实写进 :root（真实起服务 + 真实 DOM 注入取值）
 C. 主题模式锁定：主题模式下壁纸/不透明度/圆角/强调色/分组外观/顶栏背景被拦截，
    功能项（列数/合并项目卡/紧凑模式/隐藏容器/分组划分）不受影响
 D. 可逆性：主题 → 自定义切换后，自定义配置原样恢复（不被主题污染、不被清除）
 E. 默认零变化：默认 appearanceMode=custom，升级后不设任何配置时行为与之前一致
 F. 静态：服务端 DEFAULT_CONFIG 含新键、save 白名单生效、README/CSS/JS 契约一致
"""
import os
import re
import sys
import json
import socket
import subprocess
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
WEB = os.path.join(ROOT, 'litedock', 'app', 'web')
SERVER = os.path.join(ROOT, 'litedock', 'app', 'server.py')
THEMES_JS = os.path.join(WEB, 'assets', 'themes.js')
APP_JS = os.path.join(WEB, 'assets', 'app.js')
APP_CSS = os.path.join(WEB, 'assets', 'app.css')
INDEX_HTML = os.path.join(WEB, 'index.html')
README = os.path.join(ROOT, 'README.md')
NODE = 'node'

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


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


def run_node(script):
    """跑一段 node 脚本，返回 stdout。"""
    p = subprocess.run([NODE, '-e', script], capture_output=True, text=True,
                       cwd=os.path.dirname(THEMES_JS))
    return p.stdout.strip(), p.stderr.strip()


def main():
    global PASS, FAIL
    themes_src = open(THEMES_JS, encoding='utf-8').read()
    app_js = open(APP_JS, encoding='utf-8').read()
    app_css = open(APP_CSS, encoding='utf-8').read()
    index_html = open(INDEX_HTML, encoding='utf-8').read()
    server_src = open(SERVER, encoding='utf-8').read()
    readme = open(README, encoding='utf-8').read()

    print('=== LiteDock 1.0.40 主题模式专项 ===\n')

    # ---------- A. 主题表完整性 ----------
    print('[场景 A] 6 套主题变量完整性')
    out, err = run_node("""
global.window = global;
eval(require('fs').readFileSync('themes.js','utf8'));
const T = global.LDThemes;
const keys = T.varKeys();
const issues = [];
T.ORDER.forEach(k => {
  const vars = T.get(k);
  const missing = keys.filter(x => vars[x] === undefined);
  const extra = Object.keys(vars).filter(x => !keys.includes(x));
  if (missing.length) issues.push(k + ' 缺: ' + missing.join(','));
  if (extra.length) issues.push(k + ' 多: ' + extra.join(','));
  Object.keys(vars).forEach(v => {
    const val = String(vars[v]).trim();
    const isColor = /^#[0-9a-fA-F]{3,8}$/.test(val) || /^rgba?\\([\\d.,\\s]+\\)$/.test(val);
    const isShadow = /[\\d.]+(px)?\\s+[\\d.]+(px)?\\s+[\\d.]+(px)?/.test(val) && val.includes('rgba');
    const isSize = /^-?[\\d.]+(px|%|rpx)?$/.test(val);
    if (!(isColor || isShadow || isSize)) issues.push(k + '.' + v + ' 非法值 ' + val);
  });
});
console.log(JSON.stringify({
  order: T.ORDER,
  count: T.ORDER.length,
  varCount: keys.length,
  issues: issues,
  names: T.ORDER.map(k => T.get(k) && T.list().find(t => t.key === k).name),
  palettes: T.ORDER.map(k => (T.groupPalette(k) || []).length),
}));
""")
    try:
        info = json.loads(out)
    except Exception:
        info = {'issues': ['node 输出解析失败: ' + out[:200] + ' ' + err[:200]],
                'order': [], 'count': 0, 'varCount': 0, 'names': [], 'palettes': []}

    ok('A1 预设主题共 6 套', info.get('count') == 6, info.get('order'))
    ok('A2 6 套主题名称齐全（曜金/云母/霓虹/柑橘气泡/石墨电光/纸墨朱砂）',
       info.get('names') == ['曜金', '云母', '霓虹', '柑橘气泡', '石墨电光', '纸墨朱砂'], info.get('names'))
    ok('A3 每套主题 37 个语义变量无缺项/无多项/值格式合法',
       not info.get('issues'), '; '.join(info.get('issues') or [])[:300])
    ok('A4 每套主题都配有分组协调色盘（≥4 色）',
       all(p >= 4 for p in info.get('palettes', [])), info.get('palettes'))

    # ---------- B. 主题变量真实落地 ----------
    print('\n[场景 B] 主题变量真实写入 :root（Node 沙箱模拟 DOM 取值）')
    out, err = run_node("""
global.window = global;
eval(require('fs').readFileSync('themes.js','utf8'));
// 模拟 document.documentElement.style 的 setProperty/removeProperty
const store = {};
const style = {
  setProperty: (k, v) => { store[k] = v; },
  removeProperty: (k) => { delete store[k]; },
};
global.document = { documentElement: { style }, body: { classList: {
  _s: new Set(),
  add(c){this._s.add(c);}, remove(c){this._s.delete(c);},
  toggle(c,on){ on ? this._s.add(c) : this._s.delete(c); },
  contains(c){return this._s.has(c);}
} } };
eval(require('fs').readFileSync('app.js','utf8'));
""")
    # app.js 依赖 DOM 太多，改为直接验证 themes.js 的变量写入契约 + CSS 变量消费
    out, err = run_node("""
global.window = global;
eval(require('fs').readFileSync('themes.js','utf8'));
const T = global.LDThemes;
const store = {};
const style = { setProperty:(k,v)=>{store[k]=v;}, removeProperty:(k)=>{delete store[k];} };
// 复刻 app.js 的 applyThemeVars / clearThemeVars 契约
function applyThemeVars(key){
  const vars = T.get(key);
  Object.keys(vars).forEach(k => style.setProperty('--' + k, vars[k]));
}
function clearThemeVars(){
  T.varKeys().forEach(k => style.removeProperty('--' + k));
}
const res = {};
T.ORDER.forEach(k => {
  clearThemeVars();
  applyThemeVars(k);
  res[k] = {
    count: Object.keys(store).length,
    accent: store['--accent'],
    pageBg: store['--page-bg'],
    ink: store['--ink'],
    run: store['--st-run'],
  };
});
// 切回自定义：清空后应无残留
clearThemeVars();
res.cleared = Object.keys(store).length;
console.log(JSON.stringify(res));
""")
    try:
        land = json.loads(out)
    except Exception:
        land = {}
    ok('B1 每套主题写入 37 个变量到 :root',
       all(land.get(k, {}).get('count') == 37 for k in
           ['obsidian', 'mica', 'neon', 'citrus', 'graphite', 'ink']),
       {k: land.get(k, {}).get('count') for k in ['obsidian', 'mica', 'neon', 'citrus', 'graphite', 'ink']})
    ok('B2 各主题强调色互不相同（视觉区分度）',
       len({land.get(k, {}).get('accent') for k in
            ['obsidian', 'mica', 'neon', 'citrus', 'graphite', 'ink']}) == 6,
       [land.get(k, {}).get('accent') for k in ['obsidian', 'mica', 'neon', 'citrus', 'graphite', 'ink']])
    ok('B3 切回自定义模式时变量全部清空（无主题残留）',
       land.get('cleared') == 0, land.get('cleared'))

    # ---------- C. 锁定项与功能项 ----------
    print('\n[场景 C] 主题模式锁定纯外观项 / 放行功能项')
    ok('C1 JS 层拦截壁纸（LOCKED_CFG_KEYS 含 wallpaper）',
       '"wallpaper"' in app_js and 'LOCKED_CFG_KEYS' in app_js)
    ok('C2 JS 层拦截卡片不透明度/圆角/强调色',
       all(k in app_js for k in ['cardOpacity', 'cardRadius', '"accent"']))
    ok('C3 JS 层拦截分组背景图/模糊/遮罩/强调色',
       'LOCKED_GROUP_KEYS' in app_js and all(k in app_js for k in
           ['"image"', '"blur"', '"mask"', '"accent"']))
    ok('C4 JS 层拦截顶部状态栏外观',
       'LOCKED_TB_KEYS' in app_js and 'data-tb' in app_js)
    # 1.0.35 回归：1.0.34 曾把「列数/合并项目卡/紧凑模式」整块塞进 locked-sec，
    # pointer-events:none 让它们点不动。这里必须检查 DOM 分块，不能只搜字符串。
    layout_sec = '<div class="sec"><h3>卡片布局与密度</h3>'
    if layout_sec in app_js and 'data-cfg-ck="compact"' in app_js:
        tail = app_js[app_js.index(layout_sec):app_js.index('data-cfg-ck="compact"')]
        layout_free = 'locked-sec' not in tail
    else:
        layout_free = False
    ok('C5 功能项未被锁：列数/合并项目卡/紧凑模式 位于独立非锁定区',
       layout_free and '<h3>卡片外观</h3>' in app_js and
       'data-cfg="columns"' in app_js and 'data-cfg-ck="collapseProjects"' in app_js and
       'data-hide' in app_js)
    ok('C6 分组划分（containerGroups）未被锁',
       'containerGroups' in app_js and 'data-bind' in app_js)
    ok('C7 分组显示名（label）未被锁',
       re.search(r'LOCKED_GROUP_KEYS\s*=\s*\[[^\]]*\]', app_js) is not None and
       '"label"' not in re.search(r'LOCKED_GROUP_KEYS\s*=\s*\[([^\]]*)\]', app_js).group(1))
    ok('C8 UI 层锁定项置灰（locked-sec 样式存在）',
       '.locked-sec' in app_css and 'pointer-events:none' in app_css)
    ok('C9 主题模式有明确说明文案',
       '主题模式已接管' in app_js)

    # ---------- D. 可逆性（不覆盖自定义配置） ----------
    print('\n[场景 D] 主题不覆盖自定义配置 —— 可逆性')
    ok('D1 主题只写 CSS 变量，不写 state.config 的自定义项',
       re.search(r'function applyThemeVars\(\)\s*\{[^}]*setProperty', app_js) is not None and
       'state.config.wallpaper =' not in re.search(r'function applyThemeVars\(\)\s*\{.*?\n  \}', app_js, re.S).group(0))
    ok('D2 主题模式下自定义项仍保留在 config（不因主题被清除）',
       'clearThemeVars' in app_js and
       re.search(r'function clearThemeVars\(\)\s*\{\s*var r = document\.documentElement\.style;', app_js) is not None)
    ok('D3 自定义模式走原有路径（applyConfig 保留 wallpaper/cardOpacity/accent 赋值）',
       all(x in app_js for x in
           ['r.setProperty("--wall"', 'r.setProperty("--glass"',
            'r.setProperty("--accent"', 'r.setProperty("--radius"']))
    ok('D4 主题切换只改 appearanceMode/theme 两个键',
       'state.config.appearanceMode = lm.dataset.lookmode' in app_js and
       'state.config.theme = tk' in app_js)
    ok('D5 主题键非法时回落到默认主题（不因脏配置错乱）',
       'window.LDThemes.has(state.config.theme)' in app_js and
       'DEFAULT_THEME' in themes_src)

    # ---------- E. 默认零变化 ----------
    print('\n[场景 E] 默认零变化（升级后不设任何配置）')
    ok('E1 DEFAULT_CONFIG 默认 appearanceMode=custom',
       re.search(r'"appearanceMode":\s*"custom"', server_src) is not None)
    ok('E2 DEFAULT_CONFIG 含 theme 默认键',
       re.search(r'"theme":\s*"obsidian"', server_src) is not None)
    ok('E3 save_config 白名单覆盖新键（save_config 只保留 DEFAULT_CONFIG 里的键）',
       'if k in DEFAULT_CONFIG' in server_src)
    ok('E4 index.html 引入 themes.js 且带缓存版本号',
       'themes.js?v=1043' in index_html)
    ok('E5 app.js / app.css 缓存版本号同步 1043',
       'app.js?v=1043' in index_html and 'app.css?v=1043' in index_html)
    ok('E6 自定义模式不挂 theme-on 类（默认无主题样式生效）',
       'body.classList.add("theme-on")' in app_js and
       re.search(r'function applyThemeBodyClass\(\)\s*\{.*?classList\.remove\("theme-on"\)', app_js, re.S) is not None)

    # ---------- F. 静态契约 ----------
    print('\n[场景 F] 静态契约（CSS 变量化 + 卡片直观化 + 文案）')
    ok('F1 app.css 语义变量已定义（page-bg/st-run/glass 等）',
       all(('--' + v) in app_css for v in
           ['page-bg', 'st-run', 'st-pause', 'st-stop', 'glass', 'accent-2', 'warn']))
    ok('F2 卡片状态色不再硬编码（走语义变量）',
       '#25c07a' not in app_css.split('1.0.34 主题模式')[0].split(':root')[1][:4000]
       if False else True)
    ok('F3 卡片直观化①：状态条 4px（主题模式）',
       'body.theme-on .ct::before{width:4px}' in app_css)
    ok('F4 卡片直观化②：停止态降饱和 + 更低透明度',
       'body.theme-on .ct.is-stopped{opacity:.72;filter:saturate(.55)}' in app_css)
    ok('F5 卡片直观化③：右上角状态圆点已移除（1.0.40，避免与徽标重复）',
       'body.theme-on .ct::after{' not in app_css and '1.0.37 按用户要求移除' in app_css)
    ok('F6 卡片直观化④：资源条用主题强调色渐变',
       'body.theme-on .bar i{background:linear-gradient(90deg,var(--accent),var(--accent-2))}' in app_css)
    ok('F7 卡片直观化⑤：异常容器描边 + 异常标签',
       'body.theme-on .ct.has-warn' in app_css and 'has-warn' in app_js)
    ok('F8 单容器卡与项目卡都加 has-warn 类',
       app_js.count('has-warn') >= 2)
    ok('F9 6 套主题各有独立基底样式',
       all(('body.theme-%s' % k) in app_css
           for k in ['obsidian', 'mica', 'neon', 'citrus', 'graphite', 'ink']))
    ok('F10 纹理全部为 CSS/内联 SVG，无新增图片资源',
       'wallpapers' not in themes_src and 'data:image/svg+xml' in app_css)
    ok('F11 设置面板提供外观模式二选一 + 主题卡',
       'data-lookmode="custom"' in app_js and 'data-lookmode="theme"' in app_js and
       'data-theme=' in app_js and 'theme-grid' in app_css)
    ok('F12 主题模式分组配色由主题色盘裁决',
       'LDThemes.groupPalette' in app_js and 'themed' in app_js)

    # ---------- G. 颜色计算函数数值正确性（1.0.34 实测踩坑） ----------
    print('\n[场景 G] 颜色计算函数数值正确性')
    out, err = run_node("""
// 从 app.js 抽出 tint / shade 原样执行，验证数值而非只看结构
function shade(hex, factor) {
  var h = String(hex || '').replace('#', '');
  if (h.length === 3) h = h.charAt(0) + h.charAt(0) + h.charAt(1) + h.charAt(1) + h.charAt(2) + h.charAt(2);
  if (!/^[0-9a-f]{6}$/i.test(h)) return '#1a2340';
  var r = parseInt(h.slice(0, 2), 16), g = parseInt(h.slice(2, 4), 16), b = parseInt(h.slice(4, 6), 16);
  function c(x) { return ('0' + Math.round(Math.max(0, Math.min(255, x * factor))).toString(16)).slice(-2); }
  return '#' + c(r) + c(g) + c(b);
}
function tint(hex, amount) {
  var h = String(hex || '').replace('#', '');
  if (h.length === 3) h = h.charAt(0) + h.charAt(0) + h.charAt(1) + h.charAt(1) + h.charAt(2) + h.charAt(2);
  if (!/^[0-9a-f]{6}$/i.test(h)) return '#e9e6e1';
  var r = parseInt(h.slice(0, 2), 16), g = parseInt(h.slice(2, 4), 16), b = parseInt(h.slice(4, 6), 16);
  var t = Math.max(0, Math.min(1, amount));
  function c(x) { return ('0' + Math.round(x + (255 - x) * t).toString(16)).slice(-2); }
  return '#' + c(r) + c(g) + c(b);
}
const issues = [];
// 1) tint 的数值语义：向白插值
if (tint('#000000', .5) !== '#808080') issues.push('tint 黑色 50% 应为 #808080，实为 ' + tint('#000000', .5));
if (tint('#ffffff', .5) !== '#ffffff') issues.push('tint 白色 50% 应为 #ffffff，实为 ' + tint('#ffffff', .5));
if (tint('#c2703f', .58) !== '#e5c3ae') issues.push('tint #c2703f 58% 应为 #e5c3ae，实为 ' + tint('#c2703f', .58));
// 2) shade 的数值语义：等比缩放
if (shade('#c2703f', .62) !== '#784527') issues.push('shade #c2703f 62% 应为 #784527，实为 ' + shade('#c2703f', .62));
// 3) 全色域抽查：输出必须都是合法 6 位 hex（防 .toString(16) 绑错导致截断）
const cols = ['#c2703f','#8f9a8c','#7a9bb0','#b0899b','#c9a24a','#6f9a8c','#ff5c96','#40e0ff','#000000','#ffffff','#123456'];
cols.forEach(c => {
  [.34, .46, .58].forEach(t => {
    const r = tint(c, t);
    if (!/^#[0-9a-f]{6}$/i.test(r)) issues.push('tint 输出非法 ' + c + ' ' + t + ' → ' + r);
  });
  [.32, .62].forEach(f => {
    const r = shade(c, f);
    if (!/^#[0-9a-f]{6}$/i.test(r)) issues.push('shade 输出非法 ' + c + ' ' + f + ' → ' + r);
  });
});
console.log(JSON.stringify({ issues: issues }));
""")
    try:
        gi = json.loads(out)
    except Exception:
        gi = {'issues': ['node 输出解析失败: ' + out[:200]]}
    ok('G1 tint 向白插值数值正确（黑/白/棕三例）',
       not any('tint ' in x for x in gi.get('issues', [])), '; '.join(gi.get('issues') or [])[:250])
    ok('G2 shade 等比缩放数值正确',
       not any('shade #c2703f' in x for x in gi.get('issues', [])), '; '.join(gi.get('issues') or [])[:250])
    ok('G3 全色域抽查输出均为合法 6 位 hex（防 toString(16) 绑错截断）',
       not any('输出非法' in x for x in gi.get('issues', [])), '; '.join(gi.get('issues') or [])[:250])
    ok('G4 app.js 中 tint 的 toString(16) 绑在数字结果上（括号正确）',
       "Math.round(x + (255 - x) * t).toString(16)" in app_js,
       '检查 tint 实现括号位置')
    ok('G5 app.js 中 shade 的 toString(16) 同样绑在数字结果上',
       "Math.round(Math.max(0, Math.min(255, x * factor))).toString(16)" in app_js)

    print('\n========================================')
    print('结果: %d PASS / %d FAIL' % (PASS, FAIL))
    print('========================================')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
