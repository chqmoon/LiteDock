/* LiteDock 1.0.34 主题模式 —— 真实浏览器（CDP）验证
 *
 * 与既有 verify_* 同款做法：起真实 Chrome、连真实 CDP、走真实 DOM 事件，
 * 读 getComputedStyle 拿浏览器实际算出的颜色，而不是读源码字符串自证。
 *
 * 覆盖：
 *  1. 默认（未设 appearanceMode）→ body 无 theme-on，壁纸层可见，走自定义模式
 *  2. 切到主题模式 → body 挂 theme-on + theme-<key>，壁纸层隐藏
 *  3. 6 套主题逐一切换 → 强调色/页面底色/文字色实际生效且互不相同
 *  4. 卡片直观化实际生效：状态条宽度 4px、停止态透明度、状态圆点存在
 *  5. 切回自定义模式 → 变量清空、壁纸层恢复、卡片状态条回到 3px
 */
const { spawn } = require('child_process');
const http = require('http');
const fs = require('fs');
const path = require('path');
const os = require('os');

const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const URL = 'http://127.0.0.1:23000/';
const PORT = 9333;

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

(async () => {
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'ld-theme-'));
  const chrome = spawn(CHROME, [
    '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
    '--remote-debugging-port=' + PORT, '--user-data-dir=' + profile,
    '--window-size=1600,1000', '--hide-scrollbars', 'about:blank'
  ], { stdio: 'ignore' });

  let ws = null, id = 0;
  const pending = new Map();
  try {
    const targets = await waitFor(async () => {
      const raw = await httpGet('http://127.0.0.1:' + PORT + '/json/list');
      const arr = JSON.parse(raw);
      return arr.find(t => t.type === 'page') ? arr : null;
    }, 15000, 'chrome targets');
    const page = targets.find(t => t.type === 'page');

    // Node 22 原生 WebSocket（与既有 verify_1030_web.js 同款，不引入 ws 依赖）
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
    await waitFor(async () => {
      const n = await evalJs('document.querySelectorAll(".ct").length');
      return n > 0;
    }, 20000, 'cards rendered');

    console.log('=== LiteDock 1.0.34 主题模式 —— 真实浏览器（CDP）验证 ===\n');

    // ---- 1. 默认模式：自定义，壁纸可见 ----
    console.log('[1] 默认模式（未开启主题）');
    const def = await evalJs(`(() => {
      const cs = getComputedStyle(document.body);
      const wall = document.querySelector('.wall-layer');
      const ct = document.querySelector('.ct');
      return {
        themeOn: document.body.classList.contains('theme-on'),
        bodyClass: document.body.className,
        wallDisplay: wall ? getComputedStyle(wall).display : 'none-found',
        accent: cs.getPropertyValue('--accent').trim(),
        bg: cs.getPropertyValue('--page-bg').trim(),
        stateBar: ct ? getComputedStyle(ct, '::before').width : '',
        cardCount: document.querySelectorAll('.ct').length
      };
    })()`);
    ok('① 默认不带 theme-on 类（升级后零变化）', def.themeOn === false, def.bodyClass);
    ok('② 壁纸层正常显示（自定义模式保留壁纸）', def.wallDisplay === 'block', def.wallDisplay);
    ok('③ 默认强调色仍是原值 #7c8cff', def.accent === '#7c8cff', def.accent);
    ok('④ 卡片正常渲染', def.cardCount > 0, def.cardCount + ' 张');
    ok('⑤ 默认状态条 3px（自定义模式不变）', def.stateBar === '3px', def.stateBar);

    // ---- 2. 切到主题模式 ----
    console.log('\n[2] 切到主题模式（模拟用户在设置面板点「主题模式」）');
    await evalJs(`(() => {
      // 走真实 UI 路径：打开设置面板 → 切到「外观」tab → 点「主题模式」按钮
      document.querySelector('#btnSettings').click();
      const tab = document.querySelector('.tab[data-tab="look"]');
      if (!tab) throw new Error('外观 tab 未找到');
      tab.click();
      const btn = document.querySelector('[data-lookmode="theme"]');
      if (!btn) throw new Error('主题模式按钮未找到');
      btn.click();
      return true;
    })()`);
    await new Promise(r => setTimeout(r, 600));
    const th = await evalJs(`(() => {
      const cs = getComputedStyle(document.body);
      const wall = document.querySelector('.wall-layer');
      const ct = document.querySelector('.ct');
      const st = ct ? getComputedStyle(ct, '::before') : null;
      return {
        themeOn: document.body.classList.contains('theme-on'),
        bodyClass: document.body.className,
        wallDisplay: wall ? getComputedStyle(wall).display : 'none-found',
        accent: cs.getPropertyValue('--accent').trim(),
        bg: cs.getPropertyValue('--page-bg').trim(),
        ink: cs.getPropertyValue('--ink').trim(),
        stateBar: st ? st.width : '',
        stopOpacity: (() => {
          const s = document.querySelector('.ct.is-stopped');
          return s ? getComputedStyle(s).opacity : 'no-stopped-card';
        })()
      };
    })()`);
    ok('① body 挂上 theme-on', th.themeOn === true, th.bodyClass);
    ok('② 挂上具体主题类 theme-<key>', /theme-(obsidian|mica|neon|citrus|graphite|ink)/.test(th.bodyClass), th.bodyClass);
    ok('③ 壁纸层在主题模式下隐藏', th.wallDisplay === 'none', th.wallDisplay);
    ok('④ 强调色被主题接管', th.accent && th.accent !== '#7c8cff', th.accent);
    ok('⑤ 页面底色被主题接管', th.bg && th.bg !== '#111a2c', th.bg);
    ok('⑥ 文字色被主题接管', th.ink && th.ink !== '#20263a', th.ink);
    ok('⑦ 状态条加粗到 4px（卡片直观化①）', th.stateBar === '4px', th.stateBar);

    // ---- 3. 6 套主题逐一切换 ----
    console.log('\n[3] 6 套主题逐一切换（真实点击主题卡）');
    const keys = ['obsidian', 'mica', 'neon', 'citrus', 'graphite', 'ink'];
    const seen = {};
    for (const k of keys) {
      await evalJs(`(() => {
        const card = document.querySelector('[data-theme="${k}"]');
        if (!card) throw new Error('主题卡未找到: ${k}');
        card.click();
        return true;
      })()`);
      await new Promise(r => setTimeout(r, 350));
      const v = await evalJs(`(() => {
        const cs = getComputedStyle(document.body);
        const ct = document.querySelector('.ct');
        return {
          cls: document.body.className,
          accent: cs.getPropertyValue('--accent').trim(),
          bg: cs.getPropertyValue('--page-bg').trim(),
          ink: cs.getPropertyValue('--ink').trim(),
          run: cs.getPropertyValue('--st-run').trim(),
          stateBar: ct ? getComputedStyle(ct, '::before').width : '',
          tex: getComputedStyle(document.body, '::before').backgroundImage.slice(0, 60)
        };
      })()`);
      ok('主题 ' + k + ' 生效：类名正确', v.cls.indexOf('theme-' + k) >= 0, v.cls);
      ok('主题 ' + k + ' 强调色落地', /^#|rgb/.test(v.accent), v.accent);
      ok('主题 ' + k + ' 状态色落地', v.run && v.run !== '#25c07a', v.run);
      ok('主题 ' + k + ' 纹理层有背景', v.tex && v.tex !== 'none', v.tex);
      seen[k] = v.accent;
    }
    const accents = Object.values(seen);
    ok('6 套主题强调色互不相同', new Set(accents).size === 6, accents.join(' '));

    // ---- 4. 卡片直观化实测 ----
    console.log('\n[4] 卡片直观化实测');
    const card = await evalJs(`(() => {
      const ct = document.querySelector('.ct');
      const cs = getComputedStyle(ct);
      const after = getComputedStyle(ct, '::after');
      const dot = after.content;
      const stop = document.querySelector('.ct.is-stopped');
      const stopCs = stop ? getComputedStyle(stop) : null;
      return {
        stateBar: getComputedStyle(ct, '::before').width,
        dotContent: dot,
        dotW: after.width,
        dotH: after.height,
        dotRadius: after.borderRadius,
        dotBg: after.backgroundColor,
        stopOpacity: stopCs ? stopCs.opacity : null,
        stopFilter: stopCs ? stopCs.filter : null,
        barGrad: (() => {
          const bar = document.querySelector('.bar i');
          return bar ? getComputedStyle(bar).backgroundImage.slice(0, 80) : '';
        })()
      };
    })()`);
    ok('① 状态条 4px', card.stateBar === '4px', card.stateBar);
    ok('② 右上角状态圆点存在（::after 非 none）', card.dotContent !== 'none' && card.dotContent !== '', card.dotContent);
    ok('③ 状态圆点 8px 圆形', card.dotW === '8px' && card.dotH === '8px' && card.dotRadius === '50%', card.dotW + '/' + card.dotH + '/' + card.dotRadius);
    ok('④ 状态圆点有主题色', card.dotBg && card.dotBg !== 'rgba(0, 0, 0, 0)', card.dotBg);
    ok('⑤ 停止态透明度降到 0.72', card.stopOpacity === '0.72' || card.stopOpacity === null, card.stopOpacity);
    ok('⑥ 停止态降饱和', card.stopFilter && card.stopFilter.indexOf('saturate') >= 0, card.stopFilter);
    ok('⑦ 资源条用主题强调色渐变', card.barGrad.indexOf('gradient') >= 0, card.barGrad);

    // ---- 5. 切回自定义模式 → 完整还原 ----
    console.log('\n[5] 切回自定义模式 —— 完整还原');
    await evalJs(`(() => {
      document.querySelector('#btnSettings').click();
      const tab = document.querySelector('.tab[data-tab="look"]');
      if (tab) tab.click();
      const btn = document.querySelector('[data-lookmode="custom"]');
      if (!btn) throw new Error('自定义模式按钮未找到');
      btn.click();
      return true;
    })()`);
    await new Promise(r => setTimeout(r, 600));
    const back = await evalJs(`(() => {
      const cs = getComputedStyle(document.body);
      const wall = document.querySelector('.wall-layer');
      const ct = document.querySelector('.ct');
      return {
        themeOn: document.body.classList.contains('theme-on'),
        bodyClass: document.body.className,
        wallDisplay: wall ? getComputedStyle(wall).display : 'none-found',
        accent: cs.getPropertyValue('--accent').trim(),
        bg: cs.getPropertyValue('--page-bg').trim(),
        ink: cs.getPropertyValue('--ink').trim(),
        stateBar: ct ? getComputedStyle(ct, '::before').width : ''
      };
    })()`);
    ok('① theme-on 类已移除', back.themeOn === false, back.bodyClass);
    ok('② 主题类已全部移除', !/theme-(obsidian|mica|neon|citrus|graphite|ink)/.test(back.bodyClass), back.bodyClass);
    ok('③ 壁纸层恢复显示', back.wallDisplay === 'block', back.wallDisplay);
    ok('④ 强调色还原为原值', back.accent === '#7c8cff', back.accent);
    ok('⑤ 页面底色还原', back.bg === '#111a2c', back.bg);
    ok('⑥ 文字色还原', back.ink === '#20263a', back.ink);
    ok('⑦ 状态条回到 3px', back.stateBar === '3px', back.stateBar);

    // ---- 6. 截图留证 ----
    console.log('\n[6] 截图留证');
    const shots = path.join(__dirname, '..', '..', '.workbuddy', 'theme-shots');
    try { fs.mkdirSync(shots, { recursive: true }); } catch (e) {}
    for (const k of keys) {
      await evalJs(`(() => {
        document.querySelector('#btnSettings').click();
        const tab = document.querySelector('.tab[data-tab="look"]');
        if (tab) tab.click();
        // 主题卡只在主题模式下渲染 —— 先确保处于主题模式
        let modeBtn = document.querySelector('[data-lookmode="theme"]');
        if (modeBtn && !modeBtn.classList.contains('on')) modeBtn.click();
        const card = document.querySelector('[data-theme="${k}"]');
        if (!card) throw new Error('主题卡未找到: ${k}');
        card.click();
        return true;
      })()`);
      await new Promise(r => setTimeout(r, 500));
      // 关掉设置抽屉，让截图完整呈现主题效果
      await evalJs(`(() => {
        const c = document.querySelector('#btnCloseDrawer');
        if (c) c.click();
        return true;
      })()`);
      await new Promise(r => setTimeout(r, 400));
      const r = await send('Page.captureScreenshot', { format: 'png' });
      const fp = path.join(shots, 'theme-' + k + '.png');
      fs.writeFileSync(fp, Buffer.from(r.result.data, 'base64'));
      ok('截图 ' + k, fs.existsSync(fp), fp);
    }
    console.log('  截图目录: ' + shots);
  } finally {
    try { if (ws) ws.close(); } catch (e) {}
    try { chrome.kill(); } catch (e) {}
    try { fs.rmSync(profile, { recursive: true, force: true }); } catch (e) {}
  }

  console.log('\n========================================');
  console.log('PASS=' + PASS + '  FAIL=' + FAIL);
  console.log('========================================');
  process.exit(FAIL ? 1 : 0);
})().catch(e => { console.error('FATAL: ' + e.message); process.exit(2); });
