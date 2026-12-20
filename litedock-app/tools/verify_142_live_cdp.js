/* LiteDock 1.0.42 —— 真浏览器（CDP）验证：点「立即检查全部」后进度实时可见
 * 连 NAS LAN IP（--no-proxy-server）；密码仅从环境变量 / 临时文件读取。
 */
const { spawn } = require('child_process');
const http = require('http');
const fs = require('fs');
const path = require('path');
const os = require('os');

const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const URL = process.env.LD_WEB_URL || 'http://192.168.1.10:23000/';
const PORT = 9342;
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
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'ld-live-'));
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
      const mid = ++id; pending.set(mid, res);
      ws.send(JSON.stringify({ id: mid, method: method, params: params || {} }));
    });
    const evalJs = async (expr) => {
      const r = await send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true });
      if (r.result && r.result.exceptionDetails) throw new Error(JSON.stringify(r.result.exceptionDetails));
      return r.result && r.result.result ? r.result.result.value : undefined;
    };

    await send('Page.enable');
    await send('Runtime.enable');
    await send('Page.navigate', { url: URL });
    await sleep(2500);
    if (!PW) throw new Error('需要密码：请用 LD_PW 或 .ld_pw_tmp 传入');
    await evalJs(`localStorage.setItem('litedock_token', ${JSON.stringify(PW)})`);
    await send('Page.reload', { ignoreCache: true });
    await sleep(2500);
    console.log('  login dbg:', await evalJs(`JSON.stringify({url:location.href,tok:localStorage.getItem('litedock_token'),body:document.body.innerText.slice(0,180),ct:document.querySelectorAll('.ct').length})`));
    await waitFor(async () => await evalJs('document.querySelectorAll(".ct").length > 0'), 15000, 'login ok');
    await waitFor(async () => await evalJs('document.querySelectorAll(".ct").length > 0'), 20000, 'cards rendered');

    console.log('=== LiteDock 1.0.42 实时进度 CDP 验证 ===\n');

    // 打开设置 → 更新 tab
    await evalJs(`document.querySelector('#btnSettings').click()`);
    await sleep(400);
    await evalJs(`(() => {
      var b=document.querySelector('[data-tab="update"]'); if(b) b.click(); return !!b;
    })()`);
    await waitFor(async () => await evalJs('!!document.querySelector("#btnCheckAllDrawer")'), 10000, 'update panel');
    const before = await evalJs(`document.querySelector('#updTime').textContent`);
    ok('A1 更新板块已打开', !!before, before);

    // 未保存输入不能被实时刷新冲掉
    await evalJs(`(() => { var i=document.querySelector('#proxyInput'); if(i) i.value='__unsaved_probe__'; return !!i; })()`);

    // 点击检查（真实 DOM click），随后每 250ms 采样状态文字
    await evalJs(`document.querySelector('#btnCheckAllDrawer').click()`);
    const seen = [];
    const t0 = Date.now();
    let done = false;
    while (Date.now() - t0 < 90000) {
      const snap = await evalJs(`(() => ({
        time: (document.querySelector('#updTime')||{}).textContent || '',
        btn: (document.querySelector('#btnCheckAllDrawer')||{}).textContent || '',
        disabled: !!(document.querySelector('#btnCheckAllDrawer')||{}).disabled,
        proxy: (document.querySelector('#proxyInput')||{}).value || ''
      }))()`);
      if (snap && snap.time) {
        const last = seen[seen.length - 1];
        if (!last || last.time !== snap.time) seen.push(snap);
        if (last && /检测中/.test(last.time) && !/检测中/.test(snap.time)) { done = true; break; }
      }
      await sleep(250);
    }
    console.log('  采样轨迹:', JSON.stringify(seen.slice(0, 14)));
    ok('B1 点击后页面出现「检测中」', seen.some(s => /检测中/.test(s.time)), seen.length);
    ok('B2 进度带 done/total 数字', seen.some(s => /检测中\s*\d+\/\d+/.test(s.time)),
       seen.map(s => s.time).join(' | '));
    ok('B3 检查期间按钮禁用', seen.some(s => s.disabled === true), seen.length);
    ok('B4 检查完成后状态离开「检测中」', done || (seen.length && !/检测中/.test(seen[seen.length-1].time)),
       seen[seen.length - 1] && seen[seen.length - 1].time);
    ok('B5 完成后按钮恢复可点', await evalJs('!document.querySelector("#btnCheckAllDrawer").disabled'));
    ok('B6 未保存的代理输入未被冲掉',
       await evalJs(`document.querySelector('#proxyInput').value === '__unsaved_probe__'`));
    const finalTime = await evalJs(`document.querySelector('#updTime').textContent`);
    ok('B7 完成后显示检测时间/失败原因', /失败|尚未检测|\d{4}[\/-]/.test(finalTime || ''), finalTime);
  } finally {
    try { ws && ws.close(); } catch (e) {}
    try { chrome.kill(); } catch (e) {}
  }
  console.log('\n结果: ' + PASS + ' PASS / ' + FAIL + ' FAIL');
  process.exit(FAIL ? 1 : 0);
})().catch(e => { console.error('ERROR', e); process.exit(1); });
