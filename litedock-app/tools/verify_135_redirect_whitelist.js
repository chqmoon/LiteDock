/* APP 1.0.30 自更新重定向白名单回放验证
   从 LiteDockHttp.java 源码解析白名单，回放 isSafeApkUrl 判定：
   ① GitHub 当前真实 CDN (release-assets) 必须放行
   ② 伪造/相似域名、非 HTTPS、跨项目路径必须拒绝
   ③ 重定向仍受 5 跳限制 + 二次校验 + SHA-256 约束
*/
const fs = require('fs');
const path = require('path');

const APP = path.resolve(__dirname, '..');
const java = fs.readFileSync(path.join(APP, 'android-config', 'LiteDockHttp.java'), 'utf8');
let pass = 0, fail = 0;
function ok(name, cond, extra) {
  if (cond) { pass++; console.log('  OK   ' + name); }
  else { fail++; console.log('  FAIL ' + name + (extra ? ' :: ' + extra : '')); }
}

/* 从源码抽取真实常量，避免测试与实现脱节 */
const hostM = java.match(/APK_HOST\s*=\s*"([^"]+)"/);
const prefixM = java.match(/APK_PATH_PREFIX\s*=\s*"([^"]+)"/);
const blockM = java.match(/APK_CDN_HOSTS\s*=\s*\{([\s\S]*?)\}/);
const cdnHosts = blockM ? Array.from(blockM[1].matchAll(/"([^"]+)"/g), m => m[1]) : [];
const APK_HOST = hostM ? hostM[1] : '<missing>';
const APK_PATH_PREFIX = prefixM ? prefixM[1] : '<missing>';

console.log('=== APP 1.0.30 自更新重定向白名单回放 ===\n');
console.log('  源码白名单 CDN: ' + cdnHosts.join(', '));
ok('① 源码可解析出 APK_HOST / PATH_PREFIX / CDN 数组',
  APK_HOST === 'github.com' && APK_PATH_PREFIX.indexOf('/releases/download/') > 0 && cdnHosts.length >= 3);

/* 等价回放 Java isSafeApkUrl（严格 https + 精确 host + 路径前缀） */
function isSafeApkUrl(raw) {
  try {
    const u = new URL(raw);
    const host = u.hostname;
    if (u.protocol.toLowerCase() !== 'https:') return false;
    if (cdnHosts.some(h => h.toLowerCase() === host.toLowerCase())) return true;
    return host.toLowerCase() === APK_HOST.toLowerCase() && (u.pathname || '').startsWith(APK_PATH_PREFIX);
  } catch (e) { return false; }
}
function check(name, url, expect) {
  const actual = isSafeApkUrl(url);
  ok(name + ' → ' + expect, actual === expect, url + ' got ' + actual);
}

console.log('\n--- ② GitHub 当前真实跳转链 ---');
check('② 发布页直链', 'https://github.com/chqmoon/LiteDock/releases/download/app-v1.0.30/LiteDock-App-1.0.30.apk', true);
check('② 当前 CDN release-assets（带签名 query）',
  'https://release-assets.githubusercontent.com/github-production-release-asset/1465194572/abc?sp=r&sv=2018-11-09&sig=deadbeef', true);
check('② 旧 CDN objects', 'https://objects.githubusercontent.com/github-production-release-asset/123/abc?sig=x', true);
check('② 备用 CDN github-releases', 'https://github-releases.githubusercontent.com/123/abc?sig=x', true);
check('② CDN 域名大小写变体', 'https://RELEASE-ASSETS.GITHUBUSERCONTENT.COM/path/abc?sig=x', true);

console.log('\n--- ③ 攻击与误配 Url 必须拒绝 ---');
check('③ 任意外部域名', 'https://evil.example.com/LiteDock-App-1.0.30.apk', false);
check('③ 后缀伪装域名', 'https://release-assets.githubusercontent.com.evil.com/path/abc', false);
check('③ 前缀伪装域名', 'https://evil-release-assets.githubusercontent.com/path/abc', false);
check('③ 其它 githubusercontent 子域', 'https://raw.githubusercontent.com/chqmoon/LiteDock/main/README.md', false);
check('③ 非 HTTPS 的 CDN', 'http://release-assets.githubusercontent.com/path/abc', false);
check('③ github.com 非发布路径', 'https://github.com/chqmoon/LiteDock/blob/main/README.md', false);
check('③ github.com 其它仓库发布路径', 'https://github.com/evil/repo/releases/download/x/apk.apk', false);
check('③ 相对路径重定向', '/malicious/path', false);
check('③ 空字符串', '', false);

console.log('\n--- ④ 下载链路安全约束仍在 ---');
ok('④ 禁止自动重定向 + 两道跳转校验',
  /setInstanceFollowRedirects\(false\)/.test(java) &&
  /!isSafeApkUrl\(loc\)/.test(java) && /!isSafeApkUrl\(current\)/.test(java));
ok('④ 跳转次数上限 5 + 临时文件删除',
  /hop < 5/.test(java) && /tmp\.delete\(\)/.test(java));
ok('④ 流式 SHA-256 校验未削弱',
  /MessageDigest\.getInstance\("SHA-256"\)/.test(java) && /sha256 mismatch/.test(java));

console.log('\n========================================');
console.log('PASS=' + pass + '  FAIL=' + fail);
console.log('========================================');
if (fail) process.exitCode = 1;
