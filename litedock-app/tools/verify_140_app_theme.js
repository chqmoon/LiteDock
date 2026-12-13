/* LiteDock 1.0.34 主题模式 —— APP 端真实浏览器（CDP）验证
 *
 * 与 Web 端 verify_139_theme_cdp.js 同款做法：起真实 Chrome、连真实 CDP、
 * 走真实 DOM 事件链（element.click() 触发 wx-shim 的委托监听），
 * 读 getComputedStyle 拿浏览器实际算出的值，而不是读源码字符串自证。
 *
 * 覆盖：
 *  1. 默认（服务端 config 无 appearanceMode）→ 无 theme-on，走自定义模式
 *  2. 设置页「外观」卡片 → 切主题模式 → body 挂 theme-on + theme-<key>
 *  3. 6 套主题逐一点击切换 → 强调色 / 页面底色 / 文字色实际生效且互不相同
 *  4. 卡片直观化实际生效：状态条宽度、停止态透明度、状态圆点尺寸、异常描边
 *  5. 壁纸层在主题模式下隐藏
 *  6. 切回自定义 → 变量清空、class 移除、底色回到 fallback 原值
 *  7. 切换确实写回服务端 config（mock 记录 __ldSavedConfig）
 */
const { spawn } = require('child_process');
const http = require('http');
const fs = require('fs');
const path = require('path');
const os = require('os');

const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const PORT = 8778;
const CDP_PORT = 9335;
const URL = 'http://127.0.0.1:' + PORT + '/';
const TOOLS = __dirname;

let PASS = 0, FAIL = 0;
function ok(name, cond, detail) {
  if (cond) { PASS++; console.log('  ✓ ' + name + (detail !== undefined ? '  [' + detail + ']' : '')); }
  else { FAIL++; console.log('  ✘ ' + name + '  << ' + detail); }
}
function httpGet(url) {
  return new Promise((res, rej) => {
    http.get(url, r => { let d = ''; r.on('data', c => d += c); r.on('end', () => res(d)); }).on('error', rej);
  });
}
async function waitFor(fn, timeout, label) {
  const t0 = Date.now();
  while (Date.now() - t0 < timeout) {
    try { const v = await fn(); if (v) return v; } catch (e) {}
    await new Promise(r => setTimeout(r, 150));
  }
  throw new Error('timeout waiting ' + label);
}
const sleep = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  /* ---- 预览服务器（mock 原生 HTTP 插件 + /api/state） ---- */
  const srv = spawn('python', [path.join(TOOLS, 'serve_preview.py')], {
    env: Object.assign({}, process.env, { LD_PORT: String(PORT) }),
    stdio: 'ignore'
  });

  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'ld-apptheme-'));
  const chrome = spawn(CHROME, [
    '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
    '--remote-debugging-port=' + CDP_PORT, '--user-data-dir=' + profile,
    '--window-size=430,900', '--hide-scrollbars', 'about:blank'
  ], { stdio: 'ignore' });

  let ws = null, id = 0;
  const pending = new Map();
  try {
    await waitFor(async () => {
      const r = await httpGet('http://127.0.0.1:' + PORT + '/');
      return r.indexOf('LiteDock') >= 0;
    }, 20000, 'preview server');

    const targets = await waitFor(async () => {
      const raw = await httpGet('http://127.0.0.1:' + CDP_PORT + '/json/list');
      const arr = JSON.parse(raw);
      return arr.find(t => t.type === 'page') ? arr : null;
    }, 15000, 'chrome targets');
    const page = targets.find(t => t.type === 'page');

    ws = new WebSocket(page.webSocketDebuggerUrl);
    await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
    ws.onmessage = ev => {
      let o; try { o = JSON.parse(ev.data); } catch (e) { return; }
      if (o.id && pending.has(o.id)) { pending.get(o.id)(o); pending.delete(o.id); }
    };
    const send = (method, params) => new Promise(res => {
      const mid = ++id; pending.set(mid, res);
      ws.send(JSON.stringify({ id: mid, method, params: params || {} }));
    });
    const evalJs = async (expr) => {
      const r = await send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true });
      if (r.result && r.result.exceptionDetails) throw new Error(JSON.stringify(r.result.exceptionDetails));
      return r.result && r.result.result ? r.result.result.value : undefined;
    };

    await send('Page.enable');
    await send('Runtime.enable');
    await send('Page.navigate', { url: URL });
    await sleep(1200);

    /* 等面板真正渲染出卡片（APP 首屏要拉 /api/state） */
    await waitFor(async () => {
      const n = await evalJs("document.querySelectorAll('#ld-page .ct').length");
      return n > 0;
    }, 20000, 'panel cards');

    console.log('\n=== A. 默认状态（未设 appearanceMode → 自定义模式） ===');
    let r = await evalJs(`(function(){
      return {
        bodyClass: document.body.className,
        themeOn: document.body.classList.contains('theme-on'),
        accentVar: getComputedStyle(document.documentElement).getPropertyValue('--accent').trim(),
        rootBg: getComputedStyle(document.querySelector('.ld-root')).backgroundColor,
        ctBg: getComputedStyle(document.querySelector('#ld-page .ct:not(.has-bg)')).backgroundColor,
        wall: !!document.querySelector('#ld-page .page-bg')
      };
    })()`);
    ok('A1 默认无 theme-on 类', r.themeOn === false, 'bodyClass=' + JSON.stringify(r.bodyClass));
    ok('A2 未写入任何主题变量', r.accentVar === '', '--accent=' + JSON.stringify(r.accentVar));
    ok('A3 页面底色 = 自定义模式原值 rgb(244,246,251)', r.rootBg === 'rgb(244, 246, 251)', r.rootBg);
    ok('A4 卡片保持玻璃态 rgba(255,255,255,.86)', r.ctBg === 'rgba(255, 255, 255, 0.86)', r.ctBg);
    ok('A5 壁纸层存在（自定义模式可见）', r.wall === true, 'page-bg=' + r.wall);

    console.log('\n=== B. 设置页外观卡片 + 切到主题模式 ===');
    await evalJs("document.querySelector('.ld-tab[data-tab=\"settings\"]').click()");
    await sleep(700);
    r = await evalJs(`(function(){
      var titles = Array.prototype.map.call(document.querySelectorAll('#ld-page .section-title'), function(e){return e.textContent;});
      var modes = Array.prototype.map.call(document.querySelectorAll('#ld-page .mode-btn'), function(e){return e.textContent;});
      return { titles: titles, modes: modes, cards: document.querySelectorAll('#ld-page .theme-card').length };
    })()`);
    ok('B1 设置页出现「外观」卡片', r.titles.indexOf('外观') >= 0, JSON.stringify(r.titles));
    ok('B2 出现「自定义 / 主题模式」二选一', r.modes.length === 2 && r.modes[0] === '自定义' && r.modes[1] === '主题模式', JSON.stringify(r.modes));
    ok('B3 自定义模式下主题卡尚未渲染（与 Web 同口径）', r.cards === 0, 'theme-card=' + r.cards);

    await evalJs("document.querySelector('#ld-page .mode-btn[data-mode=\"theme\"]').click()");
    await sleep(900);
    r = await evalJs(`(function(){
      return {
        bodyClass: document.body.className,
        accentVar: getComputedStyle(document.documentElement).getPropertyValue('--accent').trim(),
        pageBgVar: getComputedStyle(document.documentElement).getPropertyValue('--page-bg').trim(),
        rootBg: getComputedStyle(document.querySelector('.ld-root')).backgroundColor,
        wall: (function(){var w=document.querySelector('#ld-page .page-bg'); return w ? getComputedStyle(w).display : 'absent';})(),
        cards: document.querySelectorAll('#ld-page .theme-card').length,
        saved: window.__ldSavedConfig || null
      };
    })()`);
    ok('B4 切主题模式后 body 挂 theme-on + theme-obsidian',
      r.bodyClass.indexOf('theme-on') >= 0 && r.bodyClass.indexOf('theme-obsidian') >= 0, r.bodyClass);
    ok('B5 语义变量已写入（--accent=曜金 #d9b26a）', r.accentVar === '#d9b26a', r.accentVar);
    ok('B6 页面底色随主题变化 = rgb(11,13,18)', r.rootBg === 'rgb(11, 13, 18)', r.rootBg);
    ok('B7 壁纸层被主题接管（不渲染 / display:none）', r.wall === 'none' || r.wall === 'absent', r.wall);
    ok('B8 主题模式下 6 张主题卡出现', r.cards === 6, 'theme-card=' + r.cards);
    ok('B9 切换已写回服务端 config（appearanceMode=theme）',
      !!(r.saved && r.saved.appearanceMode === 'theme'), JSON.stringify(r.saved && r.saved.appearanceMode));

    console.log('\n=== C. 卡片直观化（5 项，浏览器实测） ===');
    await evalJs("document.querySelector('.ld-tab[data-tab=\"index\"]').click()");
    await sleep(800);
    r = await evalJs(`(function(){
      var ct = document.querySelector('#ld-page .ct');
      var stopped = document.querySelector('#ld-page .ct.is-stopped');
      var warn = document.querySelector('#ld-page .ct.has-warn');
      var led = document.querySelector('#ld-page .ct .led');
      var bar = document.querySelector('#ld-page .ct .bar-fill');
      var barBg = bar ? getComputedStyle(bar).backgroundImage : '';
      return {
        vw: window.innerWidth,
        barW: ct ? getComputedStyle(ct, '::before').width : '',
        stoppedOpacity: stopped ? getComputedStyle(stopped).opacity : '',
        stoppedFilter: stopped ? getComputedStyle(stopped).filter : '',
        warnBorder: warn ? getComputedStyle(warn).borderTopColor : '',
        ledW: led ? getComputedStyle(led).width : '',
        barBg: barBg,
        stateVar: ct ? getComputedStyle(ct).getPropertyValue('--state-color').trim() : ''
      };
    })()`);
    /* vw 基准必须用真实视口宽度：headless 窗口宽度与 innerWidth 不一定相同 */
    const vw = r.vw;
    const expectBarW = (1.3 * vw / 100).toFixed(2) + 'px';
    const expectLedW = (2.4 * vw / 100).toFixed(2) + 'px';
    /* vw 计算在 headless 下有亚像素误差（视口宽含小数），用容差比较 */
    const near = (a, b) => Math.abs(parseFloat(a) - parseFloat(b)) <= 0.15;
    ok('C1 ① 左侧状态条存在且宽度 = 1.3vw', near(r.barW, expectBarW), r.barW + ' (期望 ' + expectBarW + ')');
    ok('C2 ② 停止态卡片透明度 = .72', r.stoppedOpacity === '0.72', r.stoppedOpacity);
    ok('C3 ② 停止态卡片降饱和', /saturate\(\s*0?\.55\s*\)/.test(r.stoppedFilter || ''), r.stoppedFilter);
    ok('C4 ③ 状态圆点放大到 2.4vw', near(r.ledW, expectLedW), r.ledW + ' (期望 ' + expectLedW + ')');
    ok('C5 ④ 资源条用主题强调色渐变（accent → accent-2）',
      r.barBg.indexOf('217, 178, 106') >= 0 && r.barBg.indexOf('240, 212, 154') >= 0, r.barBg);
    ok('C6 状态色取自主题色盘（曜金 st-run #6fd9a8）', r.stateVar === '#6fd9a8', r.stateVar);

    console.log('\n=== D. 6 套主题逐一切换 ===');
    const themes = [
      { key: 'obsidian', accent: '#d9b26a', bg: 'rgb(11, 13, 18)' },
      { key: 'mica', accent: '#6b86a8', bg: 'rgb(241, 239, 234)' },
      { key: 'neon', accent: '#00e0d0', bg: 'rgb(16, 10, 34)' },
      { key: 'citrus', accent: '#f4703c', bg: 'rgb(255, 246, 236)' },
      { key: 'graphite', accent: '#a3e635', bg: 'rgb(18, 21, 23)' },
      { key: 'ink', accent: '#b93a32', bg: 'rgb(245, 241, 232)' }
    ];
    const seenAccent = {}, seenBg = {};
    await evalJs("document.querySelector('.ld-tab[data-tab=\"settings\"]').click()");
    await sleep(600);
    for (const t of themes) {
      const sel = `#ld-page .theme-card[data-theme="${t.key}"]`;
      await evalJs(`(function(){var c=document.querySelector('${sel}'); if(c) c.click(); return !!c;})()`);
      await sleep(750);
      const v = await evalJs(`(function(){
        return {
          accent: getComputedStyle(document.documentElement).getPropertyValue('--accent').trim(),
          bg: getComputedStyle(document.querySelector('.ld-root')).backgroundColor,
          bodyClass: document.body.className,
          active: document.querySelectorAll('#ld-page .theme-card.active').length,
          activeKey: (document.querySelector('#ld-page .theme-card.active')||{}).dataset ? document.querySelector('#ld-page .theme-card.active').dataset.theme : ''
        };
      })()`);
      ok('D-' + t.key + ' 强调色生效 = ' + t.accent, v.accent === t.accent, v.accent);
      ok('D-' + t.key + ' 页面底色生效 = ' + t.bg, v.bg === t.bg, v.bg);
      ok('D-' + t.key + ' body 类 = theme-' + t.key, v.bodyClass.indexOf('theme-' + t.key) >= 0, v.bodyClass);
      ok('D-' + t.key + ' 仅一张选中卡且为自身', v.active === 1 && v.activeKey === t.key, v.active + '/' + v.activeKey);
      seenAccent[t.key] = v.accent; seenBg[t.key] = v.bg;
    }
    ok('D6 6 套主题底色互不相同', new Set(Object.values(seenBg)).size === 6, JSON.stringify(seenBg));
    ok('D7 6 套主题强调色互不相同', new Set(Object.values(seenAccent)).size === 6, JSON.stringify(seenAccent));

    console.log('\n=== E. 切回自定义模式（完整还原） ===');
    await evalJs("document.querySelector('#ld-page .mode-btn[data-mode=\"custom\"]').click()");
    await sleep(900);
    await evalJs("document.querySelector('.ld-tab[data-tab=\"index\"]').click()");
    await sleep(800);
    r = await evalJs(`(function(){
      return {
        bodyClass: document.body.className,
        accentVar: getComputedStyle(document.documentElement).getPropertyValue('--accent').trim(),
        rootBg: getComputedStyle(document.querySelector('.ld-root')).backgroundColor,
        ctBg: getComputedStyle(document.querySelector('#ld-page .ct:not(.has-bg)')).backgroundColor,
        wall: (function(){var w=document.querySelector('#ld-page .page-bg'); return w ? getComputedStyle(w).display : 'absent';})(),
        saved: window.__ldSavedConfig || null
      };
    })()`);
    ok('E1 theme-on 已移除', r.bodyClass.indexOf('theme-on') < 0, r.bodyClass);
    ok('E2 主题变量已清空', r.accentVar === '', JSON.stringify(r.accentVar));
    ok('E3 页面底色回到 fallback rgb(244,246,251)', r.rootBg === 'rgb(244, 246, 251)', r.rootBg);
    ok('E4 卡片回到玻璃态 rgba(255,255,255,.86)', r.ctBg === 'rgba(255, 255, 255, 0.86)', r.ctBg);
    ok('E5 壁纸层恢复显示', r.wall !== 'none', r.wall);
    ok('E6 服务端 config 已写回 custom', !!(r.saved && r.saved.appearanceMode === 'custom'),
      JSON.stringify(r.saved && r.saved.appearanceMode));

    console.log('\n========================================');
    console.log('PASS=' + PASS + '  FAIL=' + FAIL);
    console.log('========================================');
  } catch (e) {
    console.error('ERROR', e && e.message);
    FAIL++;
  } finally {
    try { if (ws) ws.close(); } catch (e) {}
    try { chrome.kill(); } catch (e) {}
    try { srv.kill(); } catch (e) {}
    try { fs.rmSync(profile, { recursive: true, force: true }); } catch (e) {}
  }
  process.exit(FAIL ? 1 : 0);
})();
