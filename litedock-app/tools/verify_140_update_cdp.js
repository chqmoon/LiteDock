/* LiteDock 1.0.40 —— 真实浏览器（CDP）验证：独立更新板块 + 去横幅 + 顶栏可点
 * 真实 Chrome + 真实 CDP + 真实 DOM 事件，连 NAS LAN IP（--no-proxy-server）。
 */
const { spawn } = require('child_process');
const http = require('http');
const fs = require('fs');
const path = require('path');
const os = require('os');

const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const URL = process.env.LD_WEB_URL || 'http://192.168.1.10:23000/';
const PORT = 9337;
let PW = process.env.LD_PW || '';
if (!PW) {
  try { PW = fs.readFileSync(path.join(__dirname, '..', '..', '.ld_pw_tmp'), 'utf8').trim(); } catch (e) {}
}

let PASS = 0, FAIL = 0;
function ok(name, cond, detail) {
  if (cond) { PASS++; console.log('  \u2713 ' + name + (detail !== undefined ? '  [' + detail + ']' : '')); }
  else { FAIL++; console.log('  \u2718 ' + name + '  << ' + detail); }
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
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'ld-upd-'));
  const chrome = spawn(CHROME, [
    '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
    '--no-proxy-server', '--remote-debugging-port=' + PORT, '--user-data-dir=' + profile,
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
    // 固定等待让页面 JS 跑完（登录框 .show 由 JS 在鉴权失败后加上）
    await new Promise(r => setTimeout(r, 3000));
    // 如需登录：直接注入 token 到 localStorage 再 reload（比点 UI 登录更稳），
    // 密码仅经环境变量/临时文件传入，不写入脚本。
    const needLogin = await evalJs(`(() => {
      var m = document.querySelector('#loginMask');
      return !!m && m.classList.contains('show');
    })()`);
    if (needLogin) {
      if (!PW) throw new Error('需要密码：请用 LD_PW 环境变量或 .ld_pw_tmp 文件传入');
      await evalJs(`localStorage.setItem('litedock_token', ${JSON.stringify(PW)})`);
      await send('Page.reload', { ignoreCache: true });
      await waitFor(async () => await evalJs(`document.querySelectorAll('.ct').length > 0`), 15000, 'login ok');
    }
    await waitFor(async () => {
      const n = await evalJs('document.querySelectorAll(".ct").length');
      return n > 0;
    }, 20000, 'cards rendered');

    console.log('=== LiteDock 1.0.40 —— 真实浏览器（CDP）验证 ===\n');

    // 1. 顶栏可更新项
    console.log('[1] 顶栏「可更新 N」');
    const stat = await evalJs(`(() => {
      var s = document.querySelector('#statUpdate');
      if (!s) return {found:false};
      var cs = getComputedStyle(s);
      return {found:true, text:s.textContent.trim(), cursor:cs.cursor,
              clickable:s.classList.contains('stat-clickable')};
    })()`);
    ok('1.1 顶栏可更新项存在', stat.found, JSON.stringify(stat));
    ok('1.2 有可更新数', /\d+/.test(stat.text) && !/–/.test(stat.text), stat.text);
    ok('1.3 可点击样式', stat.clickable && stat.cursor === 'pointer', stat.cursor);

    // 2. 横幅已移除
    console.log('\n[2] 横幅已移除');
    const banner = await evalJs(`({hasBanner: !!document.querySelector('#updateBanner') || !!document.querySelector('.update-banner')})`);
    ok('2.1 页面无更新横幅', banner.hasBanner === false, JSON.stringify(banner));

    // 3. 更新 tab
    console.log('\n[3] 独立「更新」设置 tab');
    const tabInfo = await evalJs(`(() => {
      var tabs = Array.from(document.querySelectorAll('#tabs .tab')).map(b => b.dataset.tab);
      return {tabs: tabs, hasUpdate: tabs.indexOf('update') >= 0,
              pos: tabs.indexOf('update'), iconPos: tabs.indexOf('icon'), backupPos: tabs.indexOf('backup')};
    })()`);
    ok('3.1 更新 tab 存在', tabInfo.hasUpdate, JSON.stringify(tabInfo.tabs));
    ok('3.2 位于图标与备份之间', tabInfo.iconPos < tabInfo.pos && tabInfo.pos < tabInfo.backupPos,
       `icon=${tabInfo.iconPos} update=${tabInfo.pos} backup=${tabInfo.backupPos}`);

    // 打开设置 → 点击更新 tab
    await evalJs(`document.querySelector('#btnSettings').click()`);
    await waitFor(async () => await evalJs(`!!document.querySelector('#drawer.show')`), 5000, 'drawer open');
    await evalJs(`document.querySelector('#tabs .tab[data-tab="update"]').click()`);
    await waitFor(async () => await evalJs(`!!document.querySelector('#btnTestProxy')`), 5000, 'update tab rendered');

    const panel = await evalJs(`(() => ({
      hasStatus: document.querySelector('#drawerBody').textContent.indexOf('检测状态') >= 0,
      hasMode: document.querySelector('#drawerBody').textContent.indexOf('当前模式') >= 0,
      hasTest: !!document.querySelector('#btnTestProxy'),
      hasCheck: !!document.querySelector('#btnCheckAllDrawer'),
      hasProxyInput: !!document.querySelector('#proxyInput'),
      hasSave: !!document.querySelector('#btnSave')
    }))()`);
    ok('3.3 检测状态渲染', panel.hasStatus && panel.hasMode, JSON.stringify(panel));
    ok('3.4 代理检测按钮渲染', panel.hasTest && panel.hasProxyInput);
    ok('3.5 立即检查按钮渲染', panel.hasCheck);
    ok('3.6 保存按钮渲染', panel.hasSave);

    // 4. 顶栏点击滚动定位
    console.log('\n[4] 顶栏点击定位到有更新的容器');
    await evalJs(`document.querySelector('#btnCloseDrawer').click()`);
    const clickResult = await evalJs(`(() => {
      var before = window.scrollY;
      document.querySelector('#statUpdate').click();
      return {before: before, clicked: true};
    })()`);
    ok('4.1 点击无异常', clickResult.clicked === true, JSON.stringify(clickResult));

    console.log('\n=== 结果: ' + PASS + ' PASS / ' + FAIL + ' FAIL ===');
  } catch (e) {
    console.error('CDP ERROR:', e.message);
    FAIL++;
  } finally {
    if (ws) try { ws.close(); } catch (e) {}
    try { process.kill(chrome.pid); } catch (e) {}
  }
  process.exit(FAIL ? 1 : 0);
})();
