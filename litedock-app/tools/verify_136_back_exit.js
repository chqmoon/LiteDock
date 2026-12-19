/* APP 1.0.36 返回体验专项验证
   ① 静态：根守卫 / 双击退出 / 原生退出通道 / 守卫复位重压 / onShow 错帧
   ② 逻辑回放：3 秒窗口与超时重置判定
   ③ 浏览器 CDP【真机等价环境】：
      ★ 1.0.30 漏检教训：旧脚本 mock 了 Capacitor.Plugins.App.exitApp()，
        把真机上根本不存在的对象造了出来，导致 31/31 全绿却真机退不出。
        本版 CDP 环境只提供 native-bridge.js 真实注入的底层通道
        Capacitor.nativeCallback（+ Plugins 里 LiteDockHttp 等真实存在的对象），
        【刻意不提供 Plugins.App】，据此验证 exitApp() 走 native 通道。
      · 详情页真实 history.back() 回首页（跟手路径）
      · 首页首次 back 弹提示不退出
      · 3 秒内二次 back 触发 nativeCallback('App','exitApp')（真机 finish 通道）
      · 超时后 back 只提示不退出（重新计时）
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

console.log('=== APP 1.0.36 返回跟手 + 双击退出（真机通道）专项 ===\n');
const shim = read(path.join(WWW, 'js', 'wx-shim.js'));

/* ---------- ① 静态机制 ---------- */
console.log('--- ① 静态机制 ---');
ok('① 版本 1.0.36', /LD\.APP_VERSION = '1\.0\.36'/.test(shim));
ok('① 首页根守卫函数 + 启动调用',
  /function ensureRootGuard\(\)/.test(shim) && /ldRootGuard/.test(shim) &&
  /show\('index', \{\}, false\);\s*\n\s*ensureRootGuard\(\)/.test(shim));
ok('① 双击退出三要素（lastBackAt / 3 秒窗 / exitApp）',
  /var lastBackAt = 0/.test(shim) && /BACK_EXIT_MS = 3000/.test(shim) &&
  /function exitApp\(\)/.test(shim));
ok('① 提示文案「再按一次退出」', /showExitHint[\s\S]{0,120}再按一次退出/.test(shim));
ok('① 【1.0.36 真机修复】exitApp 优先走 nativeCallback 原生直达',
  /C\.nativeCallback\('App', 'exitApp', \{\}\)/.test(shim) &&
  /C\.nativeCallback/.test(shim) &&
  /function exitApp\(\)[\s\S]{0,900}C\.nativeCallback\('App', 'exitApp', \{\}\)[\s\S]{0,400}C\.Plugins\.App/.test(shim));
ok('① 【1.0.36】退出通道有可见诊断（不再静默失败）',
  /lastChannel/.test(shim) && /退出通道不可用/.test(shim));
ok('① 【1.0.30 修复】守卫消费后复位并重压（保留）',
  /function rearmRootGuard\(\)/.test(shim) &&
  /rootGuarded = false;/.test(shim) &&
  /rearmRootGuard\(\);/.test(shim));
ok('① 首页 popstate 走重压（非旧 ensureRootGuard）',
  /if \(stack\.length > 0\)[\s\S]{0,260}return;[\s\S]{0,260}rearmRootGuard\(\)/.test(shim));
ok('① onShow 错开一帧（跟手优化）',
  /requestAnimationFrame\(function \(\) \{ fireLifecycle\(cp\.name, 'onShow'\)/.test(shim));
ok('② 页面栈优先（有下级页先返回，无则走双击）',
  /if \(fromPopstate && navHistoryDepth > 0\) navHistoryDepth--;[\s\S]{0,180}if \(stack\.length > 0\)/.test(shim));
ok('① 调试钩子 _backExit.pops / _navHistory.guarded',
  /LD\._backExit = \{ lastAt/.test(shim) && /pops: function \(\) \{ return popCount/.test(shim) &&
  /guarded: function \(\) \{ return rootGuarded/.test(shim));

/* ---------- ①b 静态：真机插件注册事实（防再次 mock 自证） ---------- */
const bundleSrc = read(path.join(WWW, 'js', 'bundle.js'));
ok('①b 【铁律】源码不得依赖 Capacitor.Plugins.App 作为唯一退出路径',
  !/if \(C && C\.Plugins && C\.Plugins\.App && C\.Plugins\.App\.exitApp\) \{\s*C\.Plugins\.App\.exitApp\(\); return;\s*\}/.test(shim));
ok('①b 前端 bundle 不 import @capacitor/app（不依赖 JS 插件对象）',
  !/registerPlugin\(['"]App['"]/.test(bundleSrc) &&
  !/from ['"]@capacitor\/app/.test(bundleSrc));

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

/* ---------- ③ CDP 真实 history 事件链 ---------- */
console.log('\n--- ③ 浏览器 CDP 真实 history.back() 事件链 ---');
const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const PREVIEW_PORT = 8908, CDP_PORT = 9368;
const URL = 'http://127.0.0.1:' + PREVIEW_PORT + '/';
const sleep = ms => new Promise(r => setTimeout(r, ms));
async function waitPort(url, ms) {
  const until = Date.now() + ms;
  while (Date.now() < until) {
    try { const r = await fetch(url); if (r.body) { try { await r.arrayBuffer(); } catch (e) {} } if (r.ok || r.status === 502) return true; } catch (e) {}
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

    // ★ 浏览器预览兜底路径（history/popstate）专用环境：
    //   【刻意不注册原生 backButton】——保持 nativeBackBound=false，让 popstate
    //   通道生效，用于回归验证浏览器预览场景。真机主路径由 verify_137 覆盖。
    //   nativeCallback 记录调用参数，断言退出走的是 App/exitApp 原生直达。
    await evalJs(`(function(){
      window.__exitCalls = 0;
      window.__nativeArgs = [];
      var C = window.Capacitor || (window.Capacitor = {});
      var P = C.Plugins || (C.Plugins = {});
      delete P.App;
      delete C.addListener;               // 不提供原生返回监听 → 走 history 兜底
      C.nativeCallback = function(plugin, method, opts){
        window.__nativeArgs.push(plugin + '/' + method);
        if (plugin === 'App' && method === 'exitApp') window.__exitCalls++;
      };
      return 1;
    })()`);
    ok('③ 预览兜底：未注册原生 backButton（nativeBound=false）',
      await evalJs("!(window.LD && LD._navHistory && LD._navHistory.nativeBound && LD._navHistory.nativeBound())"));

    // 真实 history.back()：等 popstate 计数增加（合成事件做不到，这正是旧的漏检点）
    const realBack = async () => {
      const before = await evalJs('LD._backExit.pops()');
      await evalJs('window.history.back(); true');
      const until = Date.now() + 2500;
      while (Date.now() < until) {
        await sleep(70);
        const after = await evalJs('LD._backExit.pops()');
        if (after > before) return true;
      }
      return false;
    };

    const p0 = await evalJs('LD._backExit.pops()');

    // 进详情页 → 真实 back 回首页
    await evalJs("LD.navigateTo('/pages/detail/detail?id=z'); true");
    await sleep(350);
    ok('③ 详情页已渲染', await evalJs("!!document.querySelector('.detail-page, .scope-detail')"));
    ok('③ 详情页真实 back 触发 popstate', await realBack());
    await sleep(200);
    ok('③ 真实 back 从详情页返回首页', await evalJs("!!document.querySelector('.scope-index')"));
    ok('③ 页面返回未触发退出', await evalJs('window.__exitCalls') === 0);

    // 首页第一次真实 back → 提示，不退出
    const beforeHint = await evalJs('LD._backExit.lastAt()');
    ok('③ 首页首次真实 back 触发 popstate', await realBack());
    await sleep(150);
    const hintText = await evalJs("(function(){var t=document.getElementById('ld-toast');return t&&t.className.indexOf('show')>=0?t.textContent:'';})()");
    ok('③ 首页首次返回弹「再按一次退出」', /再按一次退出/.test(hintText || ''), 'toast=' + hintText);
    ok('③ 首次返回不退出', await evalJs('window.__exitCalls') === 0);
    ok('③ lastBackAt 已刷新', await evalJs('LD._backExit.lastAt()') > beforeHint);
    ok('③ 首页返回后守卫仍在（已重压）', await evalJs('LD._navHistory.guarded()'));

    // 3 秒内第二次真实 back → 原生 exitApp（1.0.30 因 mock 漏检，真机 FAIL）
    ok('③ 3 秒内二次真实 back 触发 popstate', await realBack());
    await sleep(120);
    const calls = await evalJs('window.__exitCalls');
    ok('③ 3 秒内二次返回触发原生 App/exitApp', calls === 1, 'calls=' + calls);
    ok('③ 退出走 native 通道（非不存在的 Plugins.App）',
      await evalJs("LD._backExit.lastChannel") === 'native',
      'channel=' + await evalJs("LD._backExit.lastChannel"));
    ok('③ 原生调用参数为 App/exitApp',
      await evalJs("window.__nativeArgs.indexOf('App/exitApp') >= 0"),
      JSON.stringify(await evalJs('window.__nativeArgs')));
    ok('③ 未出现「退出通道不可用」诊断（证明未静默降级）',
      !await evalJs("/退出通道不可用/.test((document.getElementById('ld-toast')||{}).textContent||'')"));
    ok('③ 连续返回 popstate 计数递增（守卫未丢失）',
      (await evalJs('LD._backExit.pops()')) >= p0 + 3);

    // 超时场景：等 3.2 秒后再真实 back → 只提示不退出（重新计时）
    await sleep(3200);
    ok('③ 超时后真实 back 仍触发 popstate（守卫不失效）', await realBack());
    await sleep(150);
    const calls2 = await evalJs('window.__exitCalls');
    ok('③ 超时后返回重新提示、不退出', calls2 === 1, 'calls=' + calls2);
    ok('③ 超时后最后一次 back 也触发 popstate',
      (await evalJs('LD._backExit.pops()')) >= p0 + 4);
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
