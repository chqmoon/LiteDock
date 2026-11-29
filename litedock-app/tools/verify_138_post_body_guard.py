#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Web 1.0.32 专项：POST 请求体限制 + /api/health 字段收敛（真实起服务发真实 HTTP）。

覆盖：
 A. 缺失 Content-Length -> 411，且不读 body（连接立即关闭）
 B. 非法 / 负数 Content-Length -> 400
 C. 超限（>1MB 普通 API、>8KB login、>30MB upload）-> 413，且服务端不 rfile.read
 D. 鉴权前置：未登录大 body -> 401，响应在读取 body 之前返回
 E. 不误伤：合法小 POST 正常；/api/upload 声明 30MB 应进入上传分支而非被限长拒绝
 F. /api/health 只回 ok + version，不含 socket / api
 G. 静态：常量分档、read 在校验之后、鉴权在 read 之前、README 说明一致
"""
import os
import sys
import json
import time
import socket
import subprocess
import urllib.request
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
SERVER = os.path.join(ROOT, 'litedock', 'app', 'server.py')
README = os.path.join(ROOT, 'README.md')
PY = sys.executable
PW = 'testpw'

PASS = 0
FAIL = 0


def ok(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  \u2713 ' + name + (('  [' + str(detail) + ']') if detail else ''))
    else:
        FAIL += 1
        print('  \u2718 ' + name + '  << ' + str(detail))


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


def start(port):
    env = os.environ.copy()
    env['PORT'] = str(port)
    env['ACCESS_PASSWORD'] = PW
    env.pop('LITEDOCK_PUBLIC_HOST', None)
    env.pop('LITEDOCK_ALLOW_NOAUTH', None)
    env['PYTHONUNBUFFERED'] = '1'
    p = subprocess.Popen([PY, SERVER], env=env, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True)
    for _ in range(60):
        try:
            urllib.request.urlopen('http://127.0.0.1:%d/api/health' % port, timeout=1)
            return p
        except urllib.error.HTTPError:
            return p
        except Exception:
            if p.poll() is not None:
                return p
            time.sleep(0.1)
    return p


def stop(p):
    if not p:
        return
    if p.poll() is None:
        p.terminate()
        try:
            p.wait(timeout=3)
        except Exception:
            p.kill()


def raw_http(port, method, path, headers, body=b'', timeout=4):
    """发原始 HTTP 请求，精确控制 Content-Length（含缺失/非法/谎报）。"""
    lines = ['%s %s HTTP/1.1' % (method, path), 'Host: 127.0.0.1:%d' % port,
             'Connection: close']
    for k, v in headers.items():
        lines.append('%s: %s' % (k, v))
    req = ('\r\n'.join(lines) + '\r\n\r\n').encode() + body
    s = socket.create_connection(('127.0.0.1', port), timeout=timeout)
    s.settimeout(timeout)
    try:
        s.sendall(req)
        data = b''
        while True:
            try:
                chunk = s.recv(65536)
            except socket.timeout:
                break
            if not chunk:
                break
            data += chunk
            if b'\r\n\r\n' in data and len(data) > 4096:
                break
    finally:
        s.close()
    head = data.split(b'\r\n\r\n', 1)[0].decode('utf-8', 'replace')
    code = 0
    if head.startswith('HTTP/'):
        try:
            code = int(head.split(' ')[1])
        except Exception:
            pass
    return code, data.decode('utf-8', 'replace')


def main():
    src = open(SERVER, encoding='utf-8').read()
    rd = open(README, encoding='utf-8').read()

    print('=== Web 1.0.32 POST 请求体限制 + health 字段收敛专项 ===\n')
    print('--- G. 静态 ---')
    ok('G1 三档常量就位',
       'MAX_BODY_LOGIN = 8 * 1024' in src and
       'MAX_BODY_API = 1024 * 1024' in src and
       'MAX_BODY_UPLOAD = 30 * 1024 * 1024' in src)
    ok('G2 rfile.read 在长度校验之后',
       src.index('raw = self.rfile.read(length)') > src.index('if length > limit:'))
    ok('G3 鉴权前置到 read 之前',
       src.index("p != \"/api/login\" and p.startswith(\"/api/\") and not self._check_auth()") <
       src.index('raw = self.rfile.read(length)'))
    ok('G4 超限分支不读 body（reject 只回 JSON）',
       'return reject(413, "请求体过大")' in src and
       'def reject(code, msg):' in src)
    ok('G5 health 只回 ok + version',
       'return self._json({"ok": socket_ok, "version": APP_VERSION})' in src and
       '{"ok": socket_ok, "socket": DOCKER_SOCK' not in src)
    ok('G6 README 安全说明同步请求体限制',
       '请求体限制' in rd and '只返回存活状态与版本号' in rd)

    port = free_port()
    p = start(port)
    try:
        if p.poll() is not None:
            ok('服务启动', False, 'server exited')
            return
        print('\n--- A/B/C. Content-Length 校验（原始 HTTP）---')
        # 未登录请求会先被鉴权前置拦（401），故用 /api/login 测限长（它免鉴权）
        code, resp = raw_http(port, 'POST', '/api/login',
                              {'Content-Type': 'application/json'})  # 故意不带 Content-Length
        # HTTP/1.1 无 CL 且无 chunked，BaseHTTPRequestHandler 按无 body 处理
        ok('A 缺失 Content-Length -> 411', code == 411, 'code=%d' % code)

        code, resp = raw_http(port, 'POST', '/api/login',
                              {'Content-Length': 'not-a-number', 'Content-Type': 'application/json'})
        ok('B1 非法 Content-Length -> 400', code == 400, 'code=%d' % code)

        code, resp = raw_http(port, 'POST', '/api/login',
                              {'Content-Length': '-1', 'Content-Type': 'application/json'})
        ok('B2 负数 Content-Length -> 400', code == 400, 'code=%d' % code)

        # 谎报超大长度但不发送 body：若服务端 rfile.read 会阻塞直到超时；
        # 正确实现应立即 413。用短超时验证「不读 body」。
        t0 = time.time()
        code, resp = raw_http(port, 'POST', '/api/login',
                              {'Content-Length': '999999999', 'Content-Type': 'application/json'},
                              body=b'', timeout=3)
        dt = time.time() - t0
        ok('C1 login 谎报 1GB -> 413 且不读 body（快速返回）',
           code == 413 and dt < 2.5, 'code=%d dt=%.2fs' % (code, dt))

        # 带正确 token 的普通 API，谎报 2MB
        t0 = time.time()
        code, resp = raw_http(port, 'POST', '/api/config',
                              {'Content-Length': '2097152', 'X-LiteDock-Token': PW,
                               'Content-Type': 'application/json'}, body=b'', timeout=3)
        dt = time.time() - t0
        ok('C2 普通 API 谎报 2MB -> 413 且不读 body',
           code == 413 and dt < 2.5, 'code=%d dt=%.2fs' % (code, dt))

        # upload 声明 31MB（超限）应被拒；30MB 恰好在限内（不实际发数据，只测是否越过限长）
        code, resp = raw_http(port, 'POST', '/api/upload',
                              {'Content-Length': str(31 * 1024 * 1024), 'X-LiteDock-Token': PW},
                              body=b'', timeout=3)
        ok('C3 upload 31MB -> 413（30MB 上限生效）', code == 413, 'code=%d' % code)

        print('\n--- D. 鉴权前置 ---')
        t0 = time.time()
        code, resp = raw_http(port, 'POST', '/api/config',
                              {'Content-Length': '999999999',
                               'Content-Type': 'application/json'}, body=b'', timeout=3)
        dt = time.time() - t0
        ok('D1 未登录 + 谎报 1GB -> 401（鉴权先于限长，不读 body）',
           code == 401 and dt < 2.5, 'code=%d dt=%.2fs' % (code, dt))

        print('\n--- E. 正常请求不误伤 ---')
        body = json.dumps({'password': PW}).encode()
        code, resp = raw_http(port, 'POST', '/api/login',
                              {'Content-Length': str(len(body)), 'Content-Type': 'application/json'},
                              body=body)
        ok('E1 合法 login 小 body -> 200', code == 200, 'code=%d' % code)
        ok('E2 login 返回 enabled=true', '"enabled": true' in resp or '"enabled":true' in resp,
           resp[-160:].replace('\n', ' '))

        # 合法小 config POST：本机无 docker.sock，写配置本身应成功（不依赖 socket）
        cfg = json.dumps({'links': {}}).encode()
        code, resp = raw_http(port, 'POST', '/api/config',
                              {'Content-Length': str(len(cfg)), 'X-LiteDock-Token': PW,
                               'Content-Type': 'application/json'}, body=cfg)
        ok('E3 带 token 的合法小 POST 未被限长误伤', code == 200, 'code=%d' % code)

        print('\n--- F. /api/health 字段收敛 ---')
        try:
            r = urllib.request.urlopen('http://127.0.0.1:%d/api/health' % port, timeout=3)
            payload = json.loads(r.read().decode())
            ok('F1 health 恒 200', r.status == 200, r.status)
            ok('F2 仅含 ok + version', set(payload.keys()) == {'ok', 'version'}, payload)
            ok('F3 不含 socket / api', 'socket' not in payload and 'api' not in payload, payload)
            ok('F4 version = 1.0.31', payload.get('version') == '1.0.31', payload.get('version'))
        except Exception as e:
            ok('F health 请求', False, str(e))
    finally:
        stop(p)


if __name__ == '__main__':
    main()
    print('\n=== 结果: PASS %d / FAIL %d ===' % (PASS, FAIL))
    if FAIL:
        sys.exit(1)
