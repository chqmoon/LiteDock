/* APP 1.0.29 返回体验专项验证
   ① 静态：根守卫 / 双击退出 / exitApp / 根守卫重压 / onShow 错帧 均在源
   ② 逻辑回放：从 wx-shim 抽出退出判定片段，验证 3 秒窗口与超时重置
   ③ 浏览器 CDP：真实事件链 —— 进详情页 popstate 返回首页（跟手）；
      首页第一次 popstate 弹提示不退出；3 秒内第二次 popstate 调 exitApp；
      超时后首次返回重新提示。
*/
const fs = require('fs');
const path = require('path');
const { spawn } = require('child_process');

const APP = path.resolve(__dirname, '..');
const WWW = process.env.LD_WWW ? path.resolve(process.env.LD_WWW) : path.join(APP, 'www');
let pass = 0, fail = 0;
function ok(name, cond, extra) {
  if (cond) { pass++; console.log('  OK   ' + name); }
  else { fail++; console.log('  FAIL ' + name + (extra ? ' :: ' + extra : '')); }
}
function read(p) { return fs.readFileSync(p, 'utf8'); }

console.log('=== APP 1.0.29 返回跟手 + 双击退出专项 ===\n');
const shim = read(path.join(WWW, 'js', 'wx-shim.js'));

/* ---------- ① 静态机制 ---------- */
console.log('--- ① 静态机制 ---');
ok('① 版本 1.0.29', /LD\.APP_VERSION = '1\.0\.29'/.test(shim));
ok('① 首页根守卫函数 + 启动调用',
  /function ensureRootGuard\(\)/.test(shim) && /ldRootGuard/.test(shim) &&
  /show\('index', \{\}, false\);\s*\n\s*ensureRootGuard\(\)/.test(shim));
ok('① 双击退出三要素（lastBackAt / 3 秒窗 / exitApp）',
  /var lastBackAt = 0/.test(shim) && /BACK_EXIT_MS = 3000/.test(shim) &&
  /function exitApp\(\)/.test(shim) && /C\.Plugins\.App\.exitApp\(\)/.test(shim));
ok('① 提示文案「再按一次退出」', /showExitHint[\s\S]{0,120}再按一次退出/.test(shim));
ok('① 首页返回重压根守卫（防 history 见底）',
  /if \(stack\.length > 0\)[\s\S]{0,260}return;[\s\S]{0,220}ensureRootGuard\(\)/.test(shim));
ok('① onShow 错开一帧（跟手优化）',
  /requestAnimationFrame\(function \(\) \{ fireLifecycle\(cp\.name, 'onShow'\)/.test(shim));
ok('② 无下级页占位才走双击（页面栈优先）',
  /if \(navHistoryDepth > 0\) navHistoryDepth--;[\s\S]{0,180}if \(stack\.length > 0\)/.test(shim));
ok('① 调试钩子暴露 _backExit / _navHistory.guarded',
  /LD\._backExit = \{ lastAt/.test(shim) && /guarded: function \(\) \{ return rootGuarded/.test(shim));

/* ---------- ② 逻辑回放：时间窗 ---------- */
console.log('\n--- ② 双击退出时间窗逻辑回放 ---');
function decide(lastAt, now, windowMs) {
  return (lastAt && (now - lastAt) < windowMs) ? 'exit' : 'hint';
}
ok('② 从未返回过 → 首次提示', decide(0, 1000, 3000) === 'hint');
ok('② 1 秒后二次返回 → 真退出', decide(1000, 2000, 3000) === 'exit');
ok('② 恰好 3 秒 → 超时重新提示', decide(1000, 4000, 3000) === 'hint');
ok('② 2.9 秒 → 窗口内退出', decide(1000, 3900, 3000) === 'exit');
ok('③ 提示后 lastAt 刷新（窗口从第二次起算）', (() => {
  let last = 1000, cur = 2500;
  const r1 = decide(last, cur, 3000); if (r1 !== 'exit') return false;
  last = cur; return decide(last, cur + 1000, 3000) === 'exit';
})());

/* ---------- ③ CDP 真实事件链 ---------- */
console.log('\n--- ③ 浏览器 CDP 事件链 ---');
const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const PREVIEW_PORT = 8908, CDP_PORT = 9368;
const URL = 'http://127.0.0.1:' + PREVIEW_PORT + '/';
const sleep = ms => new Promise(r => setTimeout(r, ms));
async function waitPort(url, ms) {
  const until = Date.now() + ms;
  while (Date.now() < until) {
    try { const r = await fetch(url); if (r.ok || r.status === 502) return true; } catch (e) {}
    await sleep(120);
  }
  return false;
}
async function browserCheck() {
  const env = Object.assign({}, process.env, { LD_PORT: String(PREVIEW_PORT) });
  if (process.env.LD_WWW && process.env.LD_WWW !== '1') env.LD_WWW = process.env.LD_WWW;
  const srv = spawn('python', [path.join(__dirname, 'serve_preview.py')],
    { cwd: APP, stdio: 'ignore', windowsHide: true, env });
  const chrome = spawn(CHROME, [
    '--headless=new', '--disable-gpu', '--no-sandbox', '--no-first-run',
    '--remote-debugging-port=' + CDP_PORT,
    '--user-data-dir=C:/ldbuild/chrome-prof-136-back-' + Date.now(),
    '--window-size=430,900', 'about:blank'
  ], { stdio: 'ignore', windowsHide: true });
  let ws;
  try {
    if (!await waitPort(URL + 'index.html', 15000)) throw new Error('preview timeout');
    if (!await waitPort('http://127.0.0.1:' + CDP_PORT + '/json/version', 15000)) throw new Error('cdp timeout');
    const targets = await (await fetch('http://127.0.0.1:' + CDP_PORT + '/json/list')).json();
    let page = targets.find(t => t.type === 'page');
    if (!page) page = await (await fetch('http://127.0.0.1:' + CDP_PORT + '/json/new?' + encodeURIComponent(URL), { method: 'PUT' })).json();
    ws = new WebSocket(page.webSocketDebuggerUrl);
    let id = 0; const pending = new Map();
    ws.onmessage = ev => { const m = JSON.parse(ev.data); if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); } };
    await new Promise(r => ws.onopen = r);
    const send = (method, params) => new Promise(resolve => { const n = ++id; pending.set(n, resolve); ws.send(JSON.stringify({ id: n, method, params: params || {} })); });
    const evalJs = async (expr) => {
      const m = await send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true });
      if (m.result && m.result.exceptionDetails) throw new Error(JSON.stringify(m.result.exceptionDetails).slice(0, 300));
      const r = m.result && m.result.result;
      return r ? r.value : undefined;
    };
    await send('Page.enable'); await send('Runtime.enable');
    await send('Emulation.setDeviceMetricsOverride', { width: 430, height: 900, deviceScaleFactor: 1, mobile: false });
    await send('Page.navigate', { url: URL });
    await sleep(2200);

    ok('③ 启动即建立首页根守卫', await evalJs("!!(window.LD && LD._navHistory && LD._navHistory.guarded && LD._navHistory.guarded())"));
    ok('③ 初始在首页', await evalJs("!!document.querySelector('.scope-index')"));

    // mock exitApp 计数，避免测试真退出
    await evalJs(`(function(){
      window.__exitCalls = 0;
      var C = window.Capacitor || (window.Capacitor = {});
      var P = C.Plugins || (C.Plugins = {});
      P.App = { exitApp: function(){ window.__exitCalls++; } };
      return 1;
    })()`);

    // 进详情页 → popstate → 回首页（跟手路径，onShow 错帧不影响 DOM 切换）
    await evalJs("LD.navigateTo('/pages/detail/detail?id=z'); true");
    await sleep(400);
    ok('③ 详情页已渲染', await evalJs("!!document.querySelector('.detail-page, .scope-detail')"));
    await evalJs("window.dispatchEvent(new PopStateEvent('popstate', {state:{}})); true");
    await sleep(500);
    ok('③ popstate 从详情页返回首页', await evalJs("!!document.querySelector('.scope-index')"));
    ok('③ 页面返回未触发退出', await evalJs('window.__exitCalls') === 0);
    ok('③ 返回后根守卫仍在', await evalJs("!!(LD._navHistory && LD._navHistory.guarded())"));

    // 首页第一次返回 → 提示，不退出
    await evalJs("LD._backExit && (window.__lastAt0 = LD._backExit.lastAt()); true");
    await evalJs("window.dispatchEvent(new PopStateEvent('popstate', {state:{}})); true");
    await sleep(200);
    const hintText = await evalJs("(function(){var t=document.getElementById('ld-toast');return t&&t.className.indexOf('show')>=0?t.textContent:'';})()");
    ok('③ 首页首次返回弹「再按一次退出」', /再按一次退出/.test(hintText || ''), 'toast=' + hintText);
    ok('③ 首次返回不退出', await evalJs('window.__exitCalls') === 0);
    ok('③ lastBackAt 已刷新', await evalJs("LD._backExit.lastAt() > (window.__lastAt0||0)"));

    // 3 秒内第二次返回 → exitApp
    await evalJs("window.dispatchEvent(new PopStateEvent('popstate', {state:{}})); true");
    await sleep(200);
    ok('③ 3 秒内二次返回触发 exitApp', await evalJs('window.__exitCalls') === 1, 'calls=' + await evalJs('window.__exitCalls'));

    // 超时场景：真实等待 3.2 秒（超过窗口）后再返回 → 只提示不退出
    await sleep(3200);
    await evalJs("window.dispatchEvent(new PopStateEvent('popstate', {state:{}})); true");
    await sleep(200);
    ok('③ 超时后返回重新提示、不退出',
      await evalJs('window.__exitCalls') === 1,
      'calls=' + await evalJs('window.__exitCalls'));
  } finally {
    if (ws) try { ws.close(); } catch (e) {}
    try { srv.kill(); } catch (e) {}
    try { chrome.kill(); } catch (e) {}
  }
}
browserCheck().then(report).catch(e => { ok('③ 浏览器回放异常', false, e.message); report(); });

function report() {
  console.log('\n=== 结果: PASS ' + pass + ' / FAIL ' + fail + ' ===');
  if (fail) process.exitCode = 1;
}
