/* APP 1.0.33 专项验证：① 反代视图内外网链接隔离 ② 安卓返回手势映射页面栈
   ① 逻辑回放：从 bundle.js 抽取 chipsOf 函数体，在 Node 沙箱注入 cfg 回放
      反代/局域网两种视图，断言内网链接不再泄漏到外网视图。
   ② 静态：wx-shim 的 pushState / popstate / suppressPop 机制在位。
   ③ 浏览器：CDP 真实事件链 —— navigateTo 进详情页后 dispatch popstate，
      断言页面栈回退到首页（不退出、不刷新）。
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

console.log('=== APP 1.0.33 链接隔离 + 返回手势专项 ===\n');

/* ---------- ① 逻辑回放：chipsOf ---------- */
console.log('--- ① 反代视图内外网链接隔离（逻辑回放）---');
const bundle = read(path.join(WWW, 'js', 'bundle.js'));
const shim = read(path.join(WWW, 'js', 'wx-shim.js'));
const webApp = read(path.resolve(APP, '..', 'litedock', 'app', 'web', 'assets', 'app.js'));
const buildSrc = read(path.join(__dirname, 'build_bundle.py'));

// 从 bundle 抽取 chipsOf 函数（到下一个 function 声明前），构造可执行体
function extractFn(src, name) {
  const start = src.indexOf('function ' + name + '(');
  if (start < 0) return null;
  let depth = 0, i = src.indexOf('{', start);
  for (let j = i; j < src.length; j++) {
    if (src[j] === '{') depth++;
    else if (src[j] === '}') { depth--; if (depth === 0) return src.slice(start, j + 1); }
  }
  return null;
}
const chipsFn = extractFn(bundle, 'chipsOf');
ok('① 抽取到 chipsOf 函数体', !!chipsFn && chipsFn.length > 300);

// 反代偏好：开关 A 开 / B 关（默认），模拟 window.LD.appLinkPrefs
function makeCtx(prefs) {
  return {
    window: { LD: { appLinkPrefs: () => prefs } },
    normLink(u) { let v = String(u == null ? '' : u).trim(); if (!v) return ''; if (v.charAt(0) === '/') return v; if (!/^https?:\/\//i.test(v)) v = 'http://' + v; return v; },
    shortLabel(u) { const s = String(u).replace(/^https?:\/\//i, '').replace(/\/$/, ''); return s.length > 20 ? s.slice(0, 19) + '…' : s; },
    portUrl(port, cfg, host) { return 'http://' + (host || 'localhost') + ':' + Number(port); }
  };
}
// 上面字符串拼接方式对嵌套 } 不稳健，改用直接注入完整函数 + 绑定局部名
const vm = require('vm');
function runChips2(ctx, list, cfg, host, isProxy) {
  const sandbox = Object.assign({}, ctx, {
    __list: list, __cfg: cfg, __host: host, __proxy: isProxy, JSON: JSON,
    console: console
  });
  vm.createContext(sandbox);
  return vm.runInContext(chipsFn + '\nchipsOf(__list, __cfg, __host, __proxy);', sandbox, { timeout: 3000 });
}

const cfg = {
  links: { 'myhost-ct': '192.168.88.99:8080' },      // 只配了内网 IP:端口
  linksWan: {},                                        // 没配外网地址（用户场景）
  httpsPorts: [443, 5001, 8443, 9443]
};
const hostCt = {
  name: 'myhost-ct', state: 'running', networkMode: 'host',
  ports: [], exposedPorts: ['8080']                    // HOST 网络无端口映射
};
const ctx = makeCtx({ wan: true, ports: false });      // A 开 B 关（默认）

let proxyChips = [];
try { proxyChips = runChips2(ctx, [hostCt], cfg, 'nas.example.com', true); }
catch (e) { ok('① 反代 chips 回放不抛错', false, e.message); }
ok('① 反代视图：只配内网地址时不再泄漏内网链接',
  proxyChips.length === 0, JSON.stringify(proxyChips));
ok('① 反代视图：内网 IP 不出现在任何 chip',
  !proxyChips.some(c => /192\.168\.88\.99/.test(c.url)));

// 场景2：配了外网地址 → 反代视图应显示外网地址
const cfg2 = { links: { 'myhost-ct': '192.168.88.99:8080' }, linksWan: { 'myhost-ct': 'https://svc.example.com' }, httpsPorts: [443] };
const proxyChips2 = runChips2(ctx, [hostCt], cfg2, 'nas.example.com', true);
ok('① 反代视图：配了外网地址则显示外网地址',
  proxyChips2.length === 1 && proxyChips2[0].url === 'https://svc.example.com', JSON.stringify(proxyChips2));
ok('① 反代视图：外网地址存在时不混入内网地址',
  !proxyChips2.some(c => /192\.168/.test(c.url)));

// 场景3：局域网视图 → 显示内网地址（行为不变）
const lanChips = runChips2(ctx, [hostCt], cfg, '192.168.88.10', false);
ok('① 局域网视图：内网地址照常显示（无回归）',
  lanChips.some(c => c.url === 'http://192.168.88.99:8080'), JSON.stringify(lanChips));

// 场景4：preferChip —— host 端口与外部 URL 同址时，host 标签顶替
const hostCt2 = { name: 'p', state: 'running', networkMode: 'host', ports: [], exposedPorts: ['9000'] };
const cfg3 = { links: { p: 'http://nas.example.com:9000' }, linksWan: {}, httpsPorts: [] };
const preferChips = runChips2(ctx, [hostCt2], cfg3, 'nas.example.com', false);
ok('① preferChip：host 端口标签顶替同址自定义标签',
  preferChips.length === 1 && /host · 9000/.test(preferChips[0].label), JSON.stringify(preferChips));

// Web 端同源：linkFor 外网视图不回退
ok('① Web 端 linkFor 外网视图不再回退内网地址',
  webApp.includes('return isWanView() ? (wan[name] || "") : (lan[name] || "")'));

/* ---------- ② 静态：返回手势机制 ---------- */
console.log('\n--- ② 返回手势静态机制 ---');
ok('② navigateTo 时 pushState 占位', /pushNavEntry\(\)/.test(shim) && /history\.pushState\(\{ ldNavDepth/.test(shim));
ok('② popstate 监听映射到 navigateBack', /addEventListener\('popstate'/.test(shim) && /fromPopstate: true/.test(shim));
ok('② 抑制标志避免双退', /suppressPop/.test(shim) && /if \(suppressPop\)/.test(shim));
ok('② 点按钮返回同步 history.back', /navHistoryDepth--/.test(shim) && /history\.back\(\)/.test(shim));
ok('② navHistoryDepth 显式声明', /var navHistoryDepth = 0/.test(shim));

/* ---------- ③ 浏览器：CDP 真实事件链 ---------- */
console.log('\n--- ③ 浏览器返回手势事件链（CDP）---');
const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const PREVIEW_PORT = 8907, CDP_PORT = 9367;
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
    '--user-data-dir=C:/ldbuild/chrome-prof-134-nav-' + Date.now(),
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
    ok('③ shim 启动在首页', await evalJs("!!document.querySelector('.scope-index, .index-page') || (window.LD && LD.APP_VERSION === '1.0.33')"));

    // 用 LD.navigateTo 进入详情页（走真实 show() + pushState 路径）
    const entered = await evalJs(`(function(){
      if (!window.LD || !LD.navigateTo) return 'no-navigate';
      LD.navigateTo('/pages/detail/detail?id=demo');
      return 'ok:' + (LD._navHistory ? LD._navHistory.depth() : 'na');
    })()`);
    await sleep(500);
    const depthAfterEnter = await evalJs('String(window.LD && LD._navHistory && LD._navHistory.depth())');
    ok('③ navigateTo 后历史占位 +1', depthAfterEnter === '1', 'entered=' + entered + ' depth=' + depthAfterEnter);
    ok('③ 详情页已渲染', await evalJs("!!document.querySelector('.detail-page, .scope-detail')"));

    // 模拟安卓系统返回手势：dispatch popstate（历史指针由 pushState 占位，这里直接派发）
    const beforeBack = await evalJs("String(window.LD && LD._navHistory && LD._navHistory.depth())");
    await evalJs("window.dispatchEvent(new PopStateEvent('popstate', {state:{}})); true");
    await sleep(600);
    const afterBack = await evalJs("String(window.LD && LD._navHistory && LD._navHistory.depth())");
    ok('③ popstate 后历史占位回退到 0', afterBack === '0', 'before=' + beforeBack + ' after=' + afterBack);
    ok('③ popstate 后回到首页（未退出）', await evalJs("!!document.querySelector('.scope-index, .index-page') || !!document.getElementById('ld-root')"));

    // 点按钮返回路径：再进一次详情页，点左上角返回，断言不双退
    await evalJs("LD.navigateTo('/pages/detail/detail?id=demo2'); true");
    await sleep(400);
    await evalJs("(function(){var b=document.getElementById('ld-nav-back');if(b)b.click();return 1;})()");
    await sleep(700);
    const depthAfterBtn = await evalJs("String(window.LD && LD._navHistory && LD._navHistory.depth())");
    ok('③ 点按钮返回后占位归零（无双退）', depthAfterBtn === '0', 'depth=' + depthAfterBtn);
  } finally {
    if (ws) try { ws.close(); } catch (e) {}
    try { srv.kill(); } catch (e) {}
    try { chrome.kill(); } catch (e) {}
  }
}
browserCheck().then(report).catch(e => { ok('③ 浏览器回放异常', false, e.message); report(); });

function report() {
  console.log('\n=== 结果: PASS ' + pass + ' / FAIL ' + fail + ' ===');
  process.exit(fail ? 1 : 0);
}
