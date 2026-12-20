/* LiteDock 1.0.43 —— 真浏览器（CDP）验证：项目折叠卡聚合更新徽标。
 * 用 window.panelRuntime 注入 mock compose 项目（两个容器、其一 hasUpdate），
 * 开合并模式，验证：折叠态能看到「↻ 1 个可更新」、点击徽标展开并定位子容器。
 */
const { spawn } = require('child_process');
const http = require('http');
const fs = require('fs');
const path = require('path');
const os = require('os');

const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const URL = process.env.LD_WEB_URL || 'http://192.168.1.10:23000/';
const PORT = 9343;
let PW = process.env.LD_PW || '';
if (!PW) {
  try { PW = fs.readFileSync(path.join(__dirname, '..', '..', '.ld_pw_tmp'), 'utf8').trim(); } catch (e) {}
}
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
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'ld-agg-'));
  const chrome = spawn(CHROME, [
    '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
    '--no-proxy-server', '--remote-debugging-port=' + PORT, '--user-data-dir=' + profile,
    '--window-size=1600,1000', '--hide-scrollbars', 'about:blank'
  ], { stdio: 'ignore' });

  let ws = null, id = 0;
  const pending = new Map();
  try {
    const targets = await waitFor(async () => {
      const arr = JSON.parse(await httpGet('http://127.0.0.1:' + PORT + '/json/list'));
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
      const mid = ++id;
      pending.set(mid, res);
      ws.send(JSON.stringify({ id: mid, method, params: params || {} }));
    });
    const evalJs = async expr => {
      const r = await send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true });
      if (r.result && r.result.exceptionDetails) throw new Error(JSON.stringify(r.result.exceptionDetails));
      return r.result && r.result.result && r.result.result.value;
    };

    await send('Page.enable');
    await send('Runtime.enable');
    await send('Page.navigate', { url: URL });
    await waitFor(async () => await evalJs('!!document.querySelector("#loginMask")'), 12000, 'page load');
    if (PW) {
      await evalJs(`localStorage.setItem('litedock_token', ${JSON.stringify(PW)})`);
      await send('Page.reload', { ignoreCache: true });
      await waitFor(async () => await evalJs('!!window.panelRuntime'), 15000, 'runtime ready');
    } else {
      await waitFor(async () => await evalJs('!!window.panelRuntime'), 15000, 'runtime ready');
    }

    console.log('=== 1.0.43 项目折叠卡聚合更新徽标 CDP ===\n');

    // 注入 mock compose 项目：一个项目 aggregatetest，两个容器，其中一个 hasUpdate
    const inject = await evalJs(`(function(){
      var st = window.panelRuntime.state();
      var mk = function(name, upd){ return {
        Id:'id-'+name, name:name, image:'nginx:latest', imageShort:'nginx:latest',
        state:'running', status:'Up 1 hour', project:'aggtest',
        update:{hasUpdate:upd}, ports:[], exposedPorts:[], stats:{cpu:1,memUsed:1024,memLimit:1024},
        networkMode:'bridge', iconAuto:''
      };};
      st.data = st.data || {};
      st.data.containers = [mk('agg_up', true), mk('agg_ok', false)];
      st.updates = {agg_up:true, agg_ok:false};
      st.config.groupMode = 'project';
      st.config.collapseProjects = true;
      var k='default';
      st.config.groups = st.config.groups || {};
      st.config.groups[k] = st.config.groups[k] || {label:'测试分组'};
      st.config.collapsedGroups = [];
      st.config.expandedProjects = [];
      st.query='';
      window.panelRuntime.rerender();
      return document.querySelectorAll('.project-card').length;
    })()`);
    ok('① 注入后生成 1 张合并项目卡', inject === 1, inject);

    // 折叠态：项目卡上应有聚合徽标
    const badge = await evalJs(`(function(){
      var card=document.querySelector('.project-card');
      if(!card) return {has:false};
      var b=card.querySelector('.upd-agg');
      return b ? {has:true,text:(b.textContent||'').trim(),goupdate:b.getAttribute('data-goupdate')} : {has:false};
    })()`);
    ok('② 折叠态项目卡显示聚合徽标', badge.has === true, JSON.stringify(badge));
    ok('③ 徽标文案含「1 个可更新」', /1 个可更新/.test(badge.text || ''), badge.text);
    ok('④ 徽标带 data-goupdate 定位属性', badge.goupdate === 'aggtest', badge.goupdate);

    // 子容器此时不可见（合并态）
    const beforeExpand = await evalJs(`document.querySelectorAll('[data-ctname="agg_up"]').length`);
    ok('⑤ 合并态子容器未展开', beforeExpand === 0, beforeExpand);

    // 点击聚合徽标 -> 展开并定位
    await sleep(300);
    await evalJs(`(function(){
      var b=document.querySelector('.project-card .upd-agg');
      if(b) b.click();
      return 1;
    })()`);
    await sleep(300);
    const afterExpand = await evalJs(`(function(){
      var up=document.querySelector('[data-ctname="agg_up"]');
      return {subCards:document.querySelectorAll('.ct[data-ctname]').length, upVisible:!!up};
    })()`);
    ok('⑥ 点击徽标后子容器展开', afterExpand.upVisible === true, JSON.stringify(afterExpand));

    // 顶栏定位：重新合并后调用 scrollToFirstUpdate，应自动展开
    const locate = await evalJs(`(function(){
      window.panelRuntime.state().config.expandedProjects=[];
      window.panelRuntime.rerender();
      var before=document.querySelectorAll('[data-ctname="agg_up"]').length;
      var btn=document.getElementById('statUpdate');
      if(btn) btn.click();
      return {before:before};
    })()`);
    await sleep(300);
    const locateAfter = await evalJs(`document.querySelectorAll('[data-ctname="agg_up"]').length`);
    ok('⑦ 顶栏可更新定位自动展开折叠项目', locate.before === 0 && locateAfter > 0,
       JSON.stringify({before:locate.before, after:locateAfter}));

    console.log('\n=== 结果: PASS ' + PASS + ' / FAIL ' + FAIL + ' ===');
  } catch (e) {
    console.error('ERROR', e && e.stack || e);
    FAIL++;
  } finally {
    if (ws) try { ws.close(); } catch (e) {}
    try { chrome.kill(); } catch (e) {}
  }
  process.exit(FAIL ? 1 : 0);
})();
