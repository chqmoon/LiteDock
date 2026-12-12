/* APP 1.0.32 真机返回链路专项（AppPlugin.backButton 通道）
   ★ 取证依据（C:/ldbuild/app/node_modules/@capacitor/app/android/.../AppPlugin.java）：
     AppPlugin.load() 无条件注册 OnBackPressedCallback(true)。其 handleOnBackPressed：
       hasListeners('backButton') == false → 仅当 webView.canGoBack() 才 goBack()，
                                              否则【吞掉返回，不派发 popstate】
       hasListeners('backButton') == true  → notifyListeners → JS 回调必达
     => 1.0.29/30 纯 history 方案：首次 goBack 弹提示，历史见底后返回全被吞，
        「3 秒内二次退出」「超时重新计时」全部失效。这就是真机根因。

   本脚本模拟真实 AppPlugin 语义：
   - 提供 Capacitor.addListener('App','backButton', cb) 并记录回调；
   - 「系统返回」= 调用该回调（不走 dispatchEvent 的 popstate）；
   - 断言 popstate 在原生接管后让位（一次返回只处理一次）；
   - 断言退出走 nativeCallback('App','exitApp') → 原生 finish()。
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

console.log('=== APP 1.0.32 真机返回链路（AppPlugin.backButton）专项 ===\n');
const shim = read(path.join(WWW, 'js', 'wx-shim.js'));

/* ---------- ① 静态机制 ---------- */
console.log('--- ① 静态机制 ---');
ok('① 版本 1.0.32', /LD\.APP_VERSION = '1\.0\.32'/.test(shim));
ok('① 启动绑定原生 backButton（带时序重试）',
  /ensureNativeBackBound\(\);/.test(shim) &&
  /show\('index', \{\}, false\);[\s\S]{0,260}ensureRootGuard\(\);[\s\S]{0,260}ensureNativeBackBound\(\);/.test(shim) &&
  /if \(nativeBackTries\+\+ < 12\) setTimeout\(ensureNativeBackBound, 100\)/.test(shim));
ok('① 注册 App/backButton 监听（底层 addListener 优先）',
  /C\.addListener\('App', 'backButton'/.test(shim) &&
  /C\.Plugins\.App\.addListener\('backButton'/.test(shim));
ok('① 原生接管后 popstate 让位（防双触发）',
  /if \(nativeBackBound\) return;/.test(shim));
ok('① 原生通道下按钮返回不动 history（防 suppressPop 残留）',
  /if \(!nativeBackBound && navHistoryDepth > 0/.test(shim));
ok('① 原生通道下不重压根守卫（防污染历史栈）',
  /if \(fromPopstate\) rearmRootGuard\(\);/.test(shim));
ok('① 退出走 nativeCallback(App/exitApp) 且有可见诊断',
  /C\.nativeCallback\('App', 'exitApp', \{\}\)/.test(shim) &&
  /退出通道不可用/.test(shim) && /lastChannel/.test(shim));
ok('① 双击退出 3 秒窗 + toast 文案',
  /BACK_EXIT_MS = 3000/.test(shim) && /再按一次退出/.test(shim));
ok('① 调试钩子暴露 nativeBound / lastChannel',
  /nativeBound: function \(\) \{ return nativeBackBound/.test(shim) &&
  /lastChannel/.test(shim));
ok('① 1.0.30 守卫复位重压仍保留（浏览器兜底）',
  /function rearmRootGuard\(\)/.test(shim) && /rootGuarded = false;/.test(shim));

/* ---------- ② 逻辑回放：时间窗 ---------- */
console.log('\n--- ② 双击退出时间窗逻辑回放 ---');
function decide(lastAt, now, windowMs) {
  return (lastAt && (now - lastAt) < windowMs) ? 'exit' : 'hint';
}
ok('② 从未返回过 → 首次提示', decide(0, 1000, 3000) === 'hint');
ok('② 1 秒后二次返回 → 真退出', decide(1000, 2000, 3000) === 'exit');
ok('② 恰好 3 秒 → 超时重新提示', decide(1000, 4000, 3000) === 'hint');
ok('② 2.9 秒 → 窗口内退出', decide(1000, 3900, 3000) === 'exit');

/* ---------- ③ CDP：模拟真实 AppPlugin 语义 ---------- */
console.log('\n--- ③ 浏览器 CDP（模拟 AppPlugin.backButton 派发） ---');
const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const PREVIEW_PORT = 8909, CDP_PORT = 9369;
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
    '--user-data-dir=C:/ldbuild/chrome-prof-137-native-' + Date.now(),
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

    /* ★ document-start 只放全局计数器（预览服务 serve_preview.py 会在
       wx-shim.js 之前注入自己的 window.Capacitor，覆盖 document-start 的对象）。
       页面加载完成后再补上 initEvents 的 addListener 与 initNativeBridge 的
       nativeCallback，然后调用 LD._bindNativeBack() 重绑 —— 这正好模拟真机
       「native-bridge 就绪晚于页面脚本」的时序，也验证重试兜底的效果。
       ★ 刻意不提供 Plugins.App：验证代码不依赖 JSExport 生成物。 */
    await send('Page.addScriptToEvaluateOnNewDocument', {
      source: `(function(){
        window.__nativeArgs = []; window.__exitCalls = 0;
        window.__backHandlers = []; window.__listenerRegs = [];
      })();`
    });
    await send('Page.navigate', { url: URL });
    await sleep(2200);

    await evalJs(`(function(){
      var C = window.Capacitor || (window.Capacitor = {});
      C.Plugins = C.Plugins || {};
      delete C.Plugins.App;
      C.addListener = function(plugin, event, cb){
        window.__listenerRegs.push(plugin + '/' + event);
        if (plugin === 'App' && event === 'backButton') window.__backHandlers.push(cb);
        return { remove: function(){} };
      };
      C.nativeCallback = function(plugin, method, opts){
        window.__nativeArgs.push(plugin + '/' + method);
        if (plugin === 'App' && method === 'exitApp') window.__exitCalls++;
      };
      return !!(window.LD && window.LD._bindNativeBack && window.LD._bindNativeBack());
    })()`);
    ok('③ 桥就绪后重绑成功（时序兜底生效）',
      await evalJs("window.__listenerRegs.indexOf('App/backButton') >= 0"),
      JSON.stringify(await evalJs('window.__listenerRegs')));
    ok('③ 原生通道标记为已接管',
      await evalJs("!!(window.LD && LD._navHistory && LD._navHistory.nativeBound && LD._navHistory.nativeBound())"));
    ok('③ 初始在首页', await evalJs("!!document.querySelector('.scope-index')"));
    ok('③ 环境刻意不含 Plugins.App（不依赖 JSExport 生成物）',
      await evalJs("!(window.Capacitor.Plugins && window.Capacitor.Plugins.App)"));

    /* 模拟一次「系统返回」：调用 AppPlugin notifyListeners 派发的回调 */
    const sysBack = async () => {
      await evalJs("(function(){var h=window.__backHandlers; if(!h.length) throw new Error('no backButton handler'); h[h.length-1]({canGoBack:true}); return 1;})()");
      await sleep(180);
    };

    const p0 = await evalJs('LD._backExit.pops()');

    // 进详情页 → 系统返回 → 回首页
    await evalJs("LD.navigateTo('/pages/detail/detail?id=z'); true");
    await sleep(350);
    ok('③ 详情页已渲染', await evalJs("!!document.querySelector('.detail-page, .scope-detail')"));
    await sysBack();
    ok('③ 原生返回从详情页回到首页', await evalJs("!!document.querySelector('.scope-index')"));
    ok('③ 页面返回未触发退出', await evalJs('window.__exitCalls') === 0);
    ok('③ 原生返回被计数', (await evalJs('LD._backExit.pops()')) > p0);

    // 首页第一次系统返回 → 提示，不退出
    const beforeHint = await evalJs('LD._backExit.lastAt()');
    await sysBack();
    const hintText = await evalJs("(function(){var t=document.getElementById('ld-toast');return t&&t.className.indexOf('show')>=0?t.textContent:'';})()");
    ok('③ 首页首次返回弹「再按一次退出」', /再按一次退出/.test(hintText || ''), 'toast=' + hintText);
    ok('③ 首次返回不退出', await evalJs('window.__exitCalls') === 0);
    ok('③ lastBackAt 已刷新', await evalJs('LD._backExit.lastAt()') > beforeHint);

    // 3 秒内第二次系统返回 → 原生 exitApp（1.0.29/30 真机在此 FAIL）
    await sysBack();
    const calls = await evalJs('window.__exitCalls');
    ok('③ 3 秒内二次返回触发原生 App/exitApp', calls === 1, 'calls=' + calls);
    ok('③ 退出通道 = native',
      await evalJs("LD._backExit.lastChannel") === 'native',
      'channel=' + await evalJs("LD._backExit.lastChannel"));
    ok('③ 原生调用参数为 App/exitApp',
      await evalJs("window.__nativeArgs.indexOf('App/exitApp') >= 0"));
    ok('③ 未出现「退出通道不可用」诊断',
      !await evalJs("/退出通道不可用/.test((document.getElementById('ld-toast')||{}).textContent||'')"));

    // 超时（>3s）后再次返回 → 只提示不退出（重新计时）
    await sleep(3200);
    await sysBack();
    const calls2 = await evalJs('window.__exitCalls');
    ok('③ 超时后返回重新提示、不退出', calls2 === 1, 'calls=' + calls2);
    ok('③ 超时后返回仍被计数（原生通道不丢事件）',
      (await evalJs('LD._backExit.pops()')) >= p0 + 4);

    // popstate 让位：原生接管后，合成 popstate 不应再处理一次
    const beforePop = await evalJs('LD._backExit.pops()');
    await evalJs("window.dispatchEvent(new PopStateEvent('popstate', {state:{}})); true");
    await sleep(150);
    ok('③ 原生接管后 popstate 让位（一次返回只处理一次）',
      (await evalJs('LD._backExit.pops()')) === beforePop);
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
