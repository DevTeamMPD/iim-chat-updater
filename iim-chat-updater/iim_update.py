#!/usr/bin/env python3
"""
iim_update.py — IIM Chat Auto-Updater
======================================
วิธีใช้:  python iim_update.py

Script จะ:
  1. หา Brave/Chrome บนเครื่อง
  2. ถ้า debug port ยังไม่เปิด → ปิด-เปิด Brave ใหม่พร้อม port 9222 อัตโนมัติ
  3. ดึง cookie ผ่าน CDP (ไม่ต้อง Admin, ไม่ต้องแตะไฟล์)
  4. ดึงข้อมูล IIM และบันทึกเป็น JSON + HTML
"""

import sys, subprocess, importlib

# ─── Auto-install dependencies ────────────────────────────────────────────────
REQUIRED = ['requests', 'websocket-client']

def ensure_packages():
    missing = []
    pkg_map = {'websocket-client': 'websocket'}
    for pkg in REQUIRED:
        mod = pkg_map.get(pkg, pkg.replace('-', '_'))
        try:
            importlib.import_module(mod)
        except ImportError:
            missing.append(pkg)
    if missing:
        print(f'[SETUP] Installing: {", ".join(missing)}')
        subprocess.check_call([sys.executable, '-m', 'pip', 'install',
                               '--quiet', *missing])
        print('[SETUP] Done.\n')

ensure_packages()

# ─── Imports ──────────────────────────────────────────────────────────────────
import os, json, time
from datetime import datetime
from pathlib import Path
from urllib.request import urlopen
import requests
import websocket   # websocket-client

# โหลด .env ถ้ามี (python-dotenv optional)
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent / '.env')
except ImportError:
    pass

# ─── Config ───────────────────────────────────────────────────────────────────
JST_BASE   = 'https://asia-web.jsterp.com'
JST_DOMAIN = 'jsterp.com'
CDP_PORT   = 9222
WORKSPACE  = Path(r'C:\Users\supak\OneDrive\Desktop\Lead Mangagement')
CHECKPOINT = WORKSPACE / 'iim_checkpoint.json'

HEADERS = {
    'X-Requested-With': 'XMLHttpRequest',
    'Content-Type':     'application/json',
    'Referer':          f'{JST_BASE}/iim',
    'Origin':           JST_BASE,
    'User-Agent': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                   'AppleWebKit/537.36 (KHTML, like Gecko) '
                   'Chrome/125.0.0.0 Safari/537.36'),
}


# ─── Find & Launch Browser with Debug Port ───────────────────────────────────
def find_brave_exe() -> str | None:
    """ค้นหา brave.exe จาก path ทั่วไปและ registry"""
    import winreg

    # ค้นหาจาก path ปกติก่อน
    candidates = [
        os.path.expandvars(r'%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe'),
        os.path.expandvars(r'%PROGRAMFILES%\BraveSoftware\Brave-Browser\Application\brave.exe'),
        os.path.expandvars(r'%PROGRAMFILES(X86)%\BraveSoftware\Brave-Browser\Application\brave.exe'),
        os.path.expandvars(r'%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe'),
        os.path.expandvars(r'%PROGRAMFILES%\Google\Chrome\Application\chrome.exe'),
    ]
    for p in candidates:
        if os.path.exists(p):
            return p

    # ค้นหาจาก registry
    reg_keys = [
        (winreg.HKEY_CURRENT_USER,  r'Software\Microsoft\Windows\CurrentVersion\App Paths\brave.exe'),
        (winreg.HKEY_LOCAL_MACHINE, r'Software\Microsoft\Windows\CurrentVersion\App Paths\brave.exe'),
        (winreg.HKEY_CURRENT_USER,  r'Software\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe'),
        (winreg.HKEY_LOCAL_MACHINE, r'Software\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe'),
    ]
    for hive, key in reg_keys:
        try:
            with winreg.OpenKey(hive, key) as k:
                val, _ = winreg.QueryValueEx(k, '')
                if os.path.exists(val):
                    return val
        except FileNotFoundError:
            pass

    return None


def _launch_brave_with_cdp(brave: str, port: int):
    """ปิด Brave เดิมและเปิดใหม่พร้อม --remote-debugging-port + --remote-allow-origins=*"""
    import subprocess as sp
    browser_name = Path(brave).stem
    print(f'[CDP] พบ: {brave}')
    print(f'[CDP] ปิด {browser_name} เดิม...')
    sp.run(['taskkill', '/f', '/im', f'{browser_name}.exe'], capture_output=True)
    time.sleep(2)
    print(f'[CDP] เปิด {browser_name} พร้อม debug port {port}...')
    sp.Popen([brave,
              f'--remote-debugging-port={port}',
              '--remote-allow-origins=*',       # สำคัญ! ไม่งั้น WebSocket ถูก block
              '--restore-last-session',
              'https://asia-web.jsterp.com'],
             creationflags=0x00000008)  # DETACHED_PROCESS


def _cdp_ws_works(port: int) -> bool:
    """ลอง WebSocket handshake จริงๆ — return True ถ้าสำเร็จ"""
    try:
        version = json.loads(urlopen(f'http://localhost:{port}/json/version', timeout=3).read())
        ws_url  = version.get('webSocketDebuggerUrl')
        if not ws_url:
            return False
        ws = websocket.create_connection(ws_url, timeout=5,
                                         header={'Origin': 'devtools://devtools'})
        ws.close()
        return True
    except Exception:
        return False


def ensure_cdp_running(port: int = CDP_PORT):
    """ตรวจสอบว่า CDP + WebSocket พร้อมใช้ — ถ้าไม่พร้อมเปิด Brave ใหม่อัตโนมัติ"""
    from urllib.error import URLError

    def http_ok():
        try:
            urlopen(f'http://localhost:{port}/json/version', timeout=2)
            return True
        except (URLError, OSError):
            return False

    # กรณี 1: CDP HTTP พร้อม + WebSocket ผ่าน → เสร็จแล้ว
    if http_ok():
        if _cdp_ws_works(port):
            return  # ทุกอย่างพร้อม
        # กรณี 2: HTTP พร้อมแต่ WebSocket 403 (ขาด --remote-allow-origins=*)
        print('[CDP] Brave รันอยู่แต่ WebSocket ถูกบล็อก')
        print('[CDP] ต้องเปิดใหม่พร้อม --remote-allow-origins=*...')
    else:
        print(f'[CDP] Port {port} ไม่พร้อม — กำลังเปิด browser ใหม่...')

    brave = find_brave_exe()
    if not brave:
        print('[ERROR] หา Brave/Chrome ไม่เจอในเครื่อง')
        print('        กรุณาติดตั้ง Brave: https://brave.com')
        sys.exit(1)

    _launch_brave_with_cdp(brave, port)

    # รอให้ browser พร้อม (สูงสุด 20 วินาที)
    print('[CDP] รอ browser เริ่มต้น', end='', flush=True)
    for _ in range(20):
        time.sleep(1)
        print('.', end='', flush=True)
        try:
            urlopen(f'http://localhost:{port}/json/version', timeout=1)
            print(' พร้อมแล้ว!')
            print('[NOTICE] ถ้า JST ต้อง login ใหม่ กรุณา login แล้วรัน script นี้อีกครั้ง')
            time.sleep(3)
            return
        except (OSError, Exception):
            pass

    print()
    print('[ERROR] Browser ไม่ตอบสนองหลัง 20 วินาที กรุณาลองใหม่')
    sys.exit(1)


# ─── CDP WebSocket helper ────────────────────────────────────────────────────
def _cdp_ws_connect(port: int = CDP_PORT):
    """เชื่อมต่อ CDP WebSocket และคืน ws object"""
    version = json.loads(urlopen(f'http://localhost:{port}/json/version', timeout=5).read())
    ws_url  = version.get('webSocketDebuggerUrl')
    if not ws_url:
        targets = json.loads(urlopen(f'http://localhost:{port}/json', timeout=3).read())
        t = next((x for x in targets if x.get('type') in ('page', 'browser')), None)
        ws_url = t.get('webSocketDebuggerUrl') if t else None
    if not ws_url:
        raise ConnectionError('ไม่พบ WebSocket URL จาก CDP')
    ws = websocket.create_connection(ws_url, timeout=30,
                                     header={'Origin': 'devtools://devtools'})
    return ws


def _cdp_send(ws, method: str, params: dict = None, msg_id: int = 1) -> dict:
    ws.send(json.dumps({'id': msg_id, 'method': method, 'params': params or {}}))
    # รับจนกว่าจะได้ response ตรง id
    for _ in range(50):
        raw = json.loads(ws.recv())
        if raw.get('id') == msg_id:
            return raw.get('result', {})
    return {}


def _get_page_target(port: int = CDP_PORT) -> str | None:
    """หา webSocketDebuggerUrl ของ page target แรก"""
    try:
        targets = json.loads(urlopen(f'http://localhost:{port}/json', timeout=3).read())
        t = next((x for x in targets if x.get('type') == 'page'), None)
        return t.get('webSocketDebuggerUrl') if t else None
    except Exception:
        return None


# ─── JST Auto-Login via CDP ──────────────────────────────────────────────────
JST_EMAIL    = os.environ.get('JST_EMAIL', 'rpa@mpdgroup.co')
JST_PASSWORD = os.environ.get('JST_PASSWORD', '')


def login_via_cdp(port: int = CDP_PORT):
    """
    Login เข้า JST ผ่าน CDP โดยให้ browser JS จัดการ RSA ให้เอง
    ใช้ Page target (ไม่ใช่ browser target) เพื่อ navigate + execute JS
    """
    print('[LOGIN] กำลัง login เข้า JST ผ่าน CDP...')

    # หา page target
    ws_url = _get_page_target(port)
    if not ws_url:
        print('[LOGIN] ไม่มี page target — เปิด tab ใหม่...')
        # ใช้ browser target เปิด tab ใหม่
        ws = _cdp_ws_connect(port)
        _cdp_send(ws, 'Target.createTarget',
                  {'url': f'{JST_BASE}/Org/Account/Login/index'}, msg_id=1)
        ws.close()
        time.sleep(3)
        ws_url = _get_page_target(port)

    if not ws_url:
        print('[LOGIN] ไม่สามารถเปิด tab ได้')
        return False

    ws = websocket.create_connection(ws_url, timeout=30,
                                     header={'Origin': 'devtools://devtools'})
    try:
        mid = 1

        # 1. Navigate ไปหน้า login
        print('[LOGIN] เปิดหน้า login...')
        _cdp_send(ws, 'Page.navigate',
                  {'url': f'{JST_BASE}/Org/Account/Login/index'}, msg_id=mid); mid += 1
        time.sleep(3)

        # 2. กรอก email + password + ติ๊ก checkbox + กด login ผ่าน JS
        print(f'[LOGIN] กรอก email: {JST_EMAIL}')
        js = f"""
(function() {{
    // กรอก email
    var emailEl = document.querySelector('input[placeholder*="Email"], input[type="text"]');
    if (emailEl) {{
        emailEl.value = {json.dumps(JST_EMAIL)};
        emailEl.dispatchEvent(new Event('input', {{bubbles:true}}));
        emailEl.dispatchEvent(new Event('change', {{bubbles:true}}));
    }}
    // กรอก password
    var pwEl = document.querySelector('input[type="password"]');
    if (pwEl) {{
        pwEl.value = {json.dumps(JST_PASSWORD)};
        pwEl.dispatchEvent(new Event('input', {{bubbles:true}}));
        pwEl.dispatchEvent(new Event('change', {{bubbles:true}}));
    }}
    // ติ๊ก checkbox
    var cb = document.querySelector('input[type="checkbox"]');
    if (cb && !cb.checked) cb.click();
    // กด login
    var btn = document.querySelector('button[type="button"]');
    if (btn) btn.click();
    return 'ok:' + (emailEl?'email':'no-email') + ':' + (pwEl?'pw':'no-pw') + ':' + (btn?'btn':'no-btn');
}})()
"""
        res = _cdp_send(ws, 'Runtime.evaluate',
                        {'expression': js, 'returnByValue': True}, msg_id=mid); mid += 1
        val = res.get('result', {}).get('value', '')
        print(f'[LOGIN] JS result: {val}')

        # 3. รอ redirect
        print('[LOGIN] รอ redirect', end='', flush=True)
        for _ in range(15):
            time.sleep(1)
            print('.', end='', flush=True)
            url_res = _cdp_send(ws, 'Runtime.evaluate',
                                {'expression': 'window.location.href', 'returnByValue': True},
                                msg_id=mid); mid += 1
            current = url_res.get('result', {}).get('value', '')
            if current and 'Login' not in current and 'login' not in current:
                print(f'\n[LOGIN] ✅ Login สำเร็จ! URL: {current}')
                return True

        # ตรวจ error message
        err_res = _cdp_send(ws, 'Runtime.evaluate', {
            'expression': "document.querySelector('.error,[class*=\"error\"],[class*=\"msg\"]')?.innerText || ''",
            'returnByValue': True}, msg_id=mid)
        err = err_res.get('result', {}).get('value', '')
        print(f'\n[LOGIN] ❌ Login ไม่สำเร็จ' + (f': {err}' if err else ''))
        return False

    finally:
        ws.close()


# ─── CDP Cookie Extractor ─────────────────────────────────────────────────────
def get_cookies_via_cdp(domain: str, port: int = CDP_PORT) -> dict:
    """
    ดึง cookies จาก Brave/Chrome ผ่าน Chrome DevTools Protocol
    ไม่ต้องอ่านไฟล์ ไม่ต้อง Admin — ทำงานขณะ browser รันอยู่
    ต้องเปิด browser ด้วย --remote-debugging-port=9222
    """
    print(f'[COOKIE] กำลังดึง cookies ผ่าน CDP (port {port})...')

    # 1. ตรวจว่า CDP พร้อมใช้
    try:
        version = json.loads(
            urlopen(f'http://localhost:{port}/json/version', timeout=3).read())
    except OSError:
        raise ConnectionError(f'CDP ไม่พร้อมใช้ที่ port {port}')

    browser_name = version.get('Browser', 'Unknown')
    print(f'[COOKIE] Browser: {browser_name}')

    # 2. ดึง cookies โดยลอง 3 วิธีตามลำดับ
    def _ws_get_all_cookies(ws_url: str) -> list:
        ws = websocket.create_connection(ws_url, timeout=10,
                                         header={'Origin': 'devtools://devtools'})
        try:
            for method in ('Network.getAllCookies', 'Network.getCookies'):
                params = {} if method == 'Network.getAllCookies' else \
                         {'urls': [f'https://{domain}', f'https://asia-web.{domain}']}
                ws.send(json.dumps({'id': 1, 'method': method, 'params': params}))
                for _ in range(30):
                    raw = json.loads(ws.recv())
                    if raw.get('id') == 1:
                        result = raw.get('result', {})
                        clist  = result.get('cookies', [])
                        if clist:
                            return clist
                        break
            return []
        finally:
            ws.close()

    # วิธีที่ 1: browser target
    all_cookies = []
    browser_ws = version.get('webSocketDebuggerUrl')
    if browser_ws:
        try:
            all_cookies = _ws_get_all_cookies(browser_ws)
        except Exception:
            pass

    # วิธีที่ 2: page target (มักได้ cookies ดีกว่า)
    if not any(domain in c.get('domain','') for c in all_cookies):
        try:
            targets = json.loads(urlopen(f'http://localhost:{port}/json', timeout=3).read())
            # เอา page ที่เป็น JST ก่อน ถ้าไม่มีก็เอา page แรก
            page = next((t for t in targets
                         if t.get('type') == 'page' and 'jsterp' in t.get('url','')), None) \
                or next((t for t in targets if t.get('type') == 'page'), None)
            if page:
                page_ws = page.get('webSocketDebuggerUrl')
                if page_ws:
                    all_cookies = _ws_get_all_cookies(page_ws)
        except Exception:
            pass

    # วิธีที่ 3: JS ใน page target — document.cookie (fallback สุดท้าย)
    if not any(domain in c.get('domain','') for c in all_cookies):
        try:
            targets = json.loads(urlopen(f'http://localhost:{port}/json', timeout=3).read())
            page = next((t for t in targets
                         if t.get('type') == 'page' and 'jsterp' in t.get('url','')), None)
            if page:
                ws = websocket.create_connection(
                    page['webSocketDebuggerUrl'], timeout=10,
                    header={'Origin': 'devtools://devtools'})
                try:
                    ws.send(json.dumps({'id': 1, 'method': 'Runtime.evaluate',
                                        'params': {'expression': 'document.cookie',
                                                   'returnByValue': True}}))
                    for _ in range(20):
                        r = json.loads(ws.recv())
                        if r.get('id') == 1:
                            cookie_str = r.get('result',{}).get('result',{}).get('value','')
                            if cookie_str:
                                # แปลง "k=v; k2=v2" → list of dict
                                all_cookies = [{'name': p.split('=',1)[0].strip(),
                                                'value': p.split('=',1)[1].strip() if '=' in p else '',
                                                'domain': f'asia-web.{domain}'}
                                               for p in cookie_str.split(';') if '=' in p]
                            break
                finally:
                    ws.close()
        except Exception:
            pass

    cookies_list = [c for c in all_cookies if domain in c.get('domain', '')]
    if not cookies_list:
        raise ValueError(
            f'ไม่พบ cookie สำหรับ {domain}\n'
            f'   กรุณาล็อกอิน JST ใน Brave/Chrome ก่อนแล้วรันใหม่')

    cookies = {c['name']: c['value'] for c in cookies_list}
    print(f'[COOKIE] พบ {len(cookies)} cookies สำหรับ {domain}')
    return cookies


# ─── Helpers ──────────────────────────────────────────────────────────────────
def san(text: str) -> str:
    import re
    t = str(text or '')
    t = re.sub(r'[\w.+\-]+@[\w\-]+\.[\w.]+', '[admin]', t)
    t = re.sub(r'https?://[^\s"\')<>]+', '[link]', t)
    t = re.sub(r'\b0[689]\d{8}\b', '[phone]', t)
    return t

TIME_LIMIT_SEC = 20 * 60   # 20 นาที
FRESH_PAGES    = 3         # เสมอเช็ค 3 pages แรก (newest) ทุกรอบ

def load_checkpoint() -> dict:
    try: return json.loads(CHECKPOINT.read_text(encoding='utf-8'))
    except: return {}

def save_checkpoint(cp: dict):
    CHECKPOINT.write_text(json.dumps(cp, ensure_ascii=False), encoding='utf-8')

def load_existing() -> dict:
    files = sorted(WORKSPACE.glob('IIM_Chats_*.json'))
    if not files: return {}
    data = json.loads(files[-1].read_text(encoding='utf-8'))
    return {s['ms_id']: s for s in data.get('sessions', [])}

def ch_icon(ch):
    return {'Facebook':'📘','Shopee':'🟠','Instagram':'📸','Line':'💚'}.get(ch,'💬')


# ─── JST API ──────────────────────────────────────────────────────────────────
def make_session(cookies: dict) -> requests.Session:
    s = requests.Session()
    s.cookies.update(cookies)
    s.headers.update(HEADERS)
    return s

def fetch_page(sess, page: int, limit: int = 100) -> tuple[list, int]:
    """ดึง 1 page จาก getSessions — คืน (batch, total)"""
    r = sess.post(f'{JST_BASE}/iim/getSessions',
                  json={'page': page, 'limit': limit,
                        'status': '', 'channel': '', 'search': ''})
    if r.status_code == 401:
        print('\n[ERROR] 401 — session หมดอายุ กรุณาล็อกอิน JST แล้วรันใหม่')
        sys.exit(1)
    r.raise_for_status()
    d   = r.json()
    raw = d.get('data', d)
    if isinstance(raw, dict):
        batch = raw.get('data') or raw.get('sessions') or raw.get('list') or []
        total = int(raw.get('total') or raw.get('total_count') or
                    raw.get('count') or raw.get('totalCount') or 0)
    else:
        batch = raw if isinstance(raw, list) else []
        total = int(d.get('total') or d.get('total_count') or 0)
    return (batch if isinstance(batch, list) else []), total

def fetch_messages(sess, ms_id) -> list:
    r = sess.post(f'{JST_BASE}/iim/getMsgs',
                  json={'ms_id': ms_id, 'page':1, 'limit':200})
    if r.status_code != 200: return []
    d = r.json()
    raw = d.get('data', {})
    if isinstance(raw, dict):
        raw = raw.get('msgs') or raw.get('messages') or raw.get('data') or []
    return raw if isinstance(raw, list) else d.get('msgs') or d.get('messages') or []


# ─── HTML Generator ───────────────────────────────────────────────────────────
def generate_html(data: dict, out_path: Path):
    sessions  = data.get('sessions', [])
    total_msg = sum(s.get('msg_count', len(s.get('messages', []))) for s in sessions)
    channels  = sorted({s.get('channel','') for s in sessions if s.get('channel')})
    pages     = sorted({s.get('page','') for s in sessions if s.get('page')})

    fbtns = '<button onclick="setFilter(\'ALL\',this)" class="fbtn active">📋 ทั้งหมด</button>'
    for ch in channels:
        fbtns += f'<button onclick="setFilter(\'{ch}\',this)" class="fbtn">{ch_icon(ch)} {ch}</button>'

    # แปลงชื่อสี JST → CSS color
    COLOR_MAP = {
        'red':    '#e53935', 'pink':   '#d81b60', 'purple': '#8e24aa',
        'blue':   '#1e88e5', 'cyan':   '#00acc1', 'teal':   '#00897b',
        'green':  '#2e7d32', 'lime':   '#7cb342', 'yellow': '#f9a825',
        'orange': '#ef6c00', 'brown':  '#6d4c41', 'grey':   '#546e7a',
        'gray':   '#546e7a', 'black':  '#37474f',
    }

    cards = ''
    for i, s in enumerate(sessions):
        ch       = s.get('channel','')
        page     = s.get('page','')
        name     = s.get('customer','')
        mop      = s.get('mop_id','')
        mop_stat = s.get('mop_status','')
        ord_stat = s.get('order_status','')
        tag_list = s.get('tags', [])   # list of {'text':..,'color':..}
        sess_tag = s.get('session_tag','')
        unread   = s.get('no_read_count', 0)
        cnt      = s.get('msg_count', len(s.get('messages',[])))
        lt       = (s.get('last_time','') or '')[:16]
        msgs     = s.get('messages',[])

        tag_html = f'<span class="tag ct">{ch_icon(ch)} {ch}</span>'
        if page:     tag_html += f'<span class="tag pt">{page}</span>'
        if mop:      tag_html += f'<span class="badge g">{mop}</span>'
        if mop_stat: tag_html += f'<span class="badge o">{mop_stat}</span>'
        if ord_stat: tag_html += f'<span class="badge o">{ord_stat}</span>'
        if sess_tag: tag_html += f'<span class="badge p">{sess_tag}</span>'
        for tg in tag_list:
            txt = tg.get('text','') if isinstance(tg, dict) else str(tg)
            clr = tg.get('color','grey') if isinstance(tg, dict) else 'grey'
            css = COLOR_MAP.get(clr.lower(), '#546e7a')
            tag_html += f'<span class="badge" style="background:{css}">{txt}</span>'

        unread_dot = f'<span class="unread">{unread}</span>' if unread else ''

        bubs = ''
        for m in msgs:
            d   = m.get('dir','customer'); fmt = m.get('fmt','txt')
            txt = m.get('text','');        t   = (m.get('time','') or '')
            ts  = t[11:16] if len(t) > 10 else t
            sndr = m.get('sender','')
            lb  = f'แอดมิน {sndr}' if d == 'admin' else f'ลูกค้า {sndr}'
            if fmt == 'system':
                bubs += '<div class="sys">— [system] —</div>'
            elif fmt == 'image':
                bubs += f'<div class="bub {d}"><div class="lb">{lb} {ts}</div><div class="tx">🖼️ <em>[รูปภาพ]</em></div></div>'
            elif fmt in ('product','bundlemessage'):
                bubs += f'<div class="bub {d}"><div class="lb">{lb} {ts}</div><div class="tx">🛍️ <em>[{fmt}]</em></div></div>'
            else:
                safe = txt.replace('&','&amp;').replace('<','&lt;').replace('>','&gt;').replace('\n','<br>')
                bubs += f'<div class="bub {d}"><div class="lb">{lb} {ts}</div><div class="tx">{safe}</div></div>'

        sname = name.replace('<','&lt;').replace('>','&gt;')
        cards += (f'<div class="card" data-ch="{ch}" onclick="tog({i})">'
                  f'<div class="ch"><span style="font-size:22px">{ch_icon(ch)}</span>'
                  f'<div class="ci"><div class="cn">{sname} {unread_dot}</div>'
                  f'<div class="tg">{tag_html}</div></div>'
                  f'<div class="mt"><div>💬 {cnt}</div>'
                  f'<div style="font-size:11px">{lt[11:]}</div></div></div>'
                  f'<div class="ms" id="m{i}">{bubs}</div></div>\n')

    ft = data.get('fetched_at','')[:19].replace('T',' ')
    html = f'''<!DOCTYPE html><html lang="th"><head><meta charset="UTF-8"><title>IIM Chat Preview</title>
<style>*{{box-sizing:border-box;margin:0;padding:0}}body{{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;background:#f0f2f5;color:#333}}.hd{{background:linear-gradient(135deg,#1565c0,#7b1fa2);color:#fff;padding:20px;text-align:center}}.hd h2{{margin-bottom:8px;font-size:20px}}.st{{display:flex;justify-content:center;gap:12px;flex-wrap:wrap;margin-top:12px}}.sv{{background:rgba(255,255,255,.15);border-radius:10px;padding:10px 18px;text-align:center}}.sn{{font-size:26px;font-weight:700}}.sl{{font-size:11px;opacity:.8}}.ct2{{max-width:860px;margin:16px auto;padding:0 12px}}.fl{{margin:12px 0;display:flex;gap:6px;flex-wrap:wrap}}.fbtn{{padding:6px 14px;border:1px solid #ccc;border-radius:20px;cursor:pointer;background:#fff;font-size:13px}}.fbtn.active{{background:#1565c0;color:#fff;border-color:#1565c0}}.card{{background:#fff;border:1px solid #e0e0e0;border-radius:12px;margin:10px 0;cursor:pointer;overflow:hidden}}.ch{{display:flex;align-items:center;gap:12px;padding:14px 16px}}.ci{{flex:1;min-width:0}}.cn{{font-weight:600;font-size:14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}.tg{{margin-top:4px;display:flex;gap:4px;flex-wrap:wrap}}.tag{{padding:2px 8px;border-radius:10px;font-size:11px}}.ct{{background:#e3f0ff;color:#1565c0}}.pt{{background:#f3e5f5;color:#6a1b9a}}.badge{{padding:2px 8px;border-radius:10px;font-size:11px;color:#fff;background:#2e7d32}}.badge.g{{background:#2e7d32}}.badge.o{{background:#e65100}}.badge.p{{background:#6a1b9a}}.badge2{{padding:2px 8px;border-radius:10px;font-size:11px;color:#fff;background:#e67e22}}.unread{{display:inline-block;background:#e53935;color:#fff;border-radius:50%;font-size:10px;padding:1px 5px;margin-left:4px;vertical-align:middle}}.mt{{text-align:right;font-size:12px;color:#888;flex-shrink:0}}.ms{{display:none;border-top:1px solid #eee;padding:14px;background:#fafafa;max-height:420px;overflow-y:auto}}.bub{{margin:5px 0;display:flex;flex-direction:column}}.bub.customer{{align-items:flex-start}}.bub.admin{{align-items:flex-end}}.lb{{font-size:10px;color:#888;margin-bottom:2px}}.bub.admin .lb{{color:#1565c0}}.tx{{max-width:72%;padding:8px 12px;border-radius:10px;font-size:13px;line-height:1.5}}.bub.customer .tx{{background:#f1f3f5;border-left:3px solid #90a4ae}}.bub.admin .tx{{background:#e3f2fd;border-right:3px solid #1976d2}}.sys{{text-align:center;color:#bbb;font-size:11px;margin:4px 0}}</style></head>
<body><div class="hd"><h2>💬 IIM Chat Preview</h2><p style="font-size:12px;opacity:.7">อัปเดต: {ft}</p>
<div class="st"><div class="sv"><div class="sn">{len(sessions)}</div><div class="sl">แชท</div></div><div class="sv"><div class="sn">{total_msg}</div><div class="sl">ข้อความ</div></div><div class="sv"><div class="sn">{len(channels)}</div><div class="sl">ช่องทาง</div></div><div class="sv"><div class="sn">{len(pages)}</div><div class="sl">เพจ/ร้าน</div></div></div></div>
<div class="ct2"><div class="fl">{fbtns}</div><div id="cards">{cards}</div></div>
<script>function tog(i){{var d=document.getElementById('m'+i);d.style.display=d.style.display==='block'?'none':'block';}}
function setFilter(ch,btn){{document.querySelectorAll('.fbtn').forEach(b=>b.classList.remove('active'));btn.classList.add('active');document.querySelectorAll('.card').forEach(c=>{{c.style.display=(ch==='ALL'||c.dataset.ch===ch)?'':'none';}});}}</script></body></html>'''

    out_path.write_text(html, encoding='utf-8')
    print(f'   HTML  : {out_path.name} ({out_path.stat().st_size:,} bytes)')


# ─── Session processing helper ────────────────────────────────────────────────
def process_session(s: dict, raw_msgs: list) -> dict:
    """แปลง raw session + messages → dict พร้อม save"""
    ms_id    = s.get('ms_id') or s.get('id')
    last_t   = s.get('last_message_time') or s.get('time_sort') or ''
    raw_name = s.get('name') or ''
    msg_type = s.get('type', '')

    # ชื่อลูกค้า
    customer_name = raw_name
    if msg_type == 'Post' or not customer_name.strip():
        for m in raw_msgs:
            if m.get('io_type') == 'In' and m.get('sender_name'):
                customer_name = m['sender_name']
                break

    messages = []
    for m in raw_msgs:
        io   = m.get('io_type', 'In')
        fmt  = m.get('msg_format') or 'txt'
        text = m.get('msg_content') or m.get('message') or ''
        messages.append({
            'time':   m.get('send_time') or '',
            'dir':    'admin' if io == 'Out' else 'customer',
            'fmt':    fmt,
            'text':   san(text),
            'sender': san(m.get('sender_name') or ''),
        })

    raw_tags = s.get('tags') or []
    tag_list = []
    for t in raw_tags:
        if isinstance(t, str):
            tag_list.append({'text': t, 'color': 'grey'})
        elif isinstance(t, dict):
            tag_list.append({
                'text':  t.get('text') or t.get('key') or t.get('name') or '',
                'color': t.get('color') or 'grey',
            })

    return {
        'ms_id':         ms_id,
        'customer':      san(customer_name),
        'channel':       s.get('session_provider') or '',
        'page':          s.get('outer_account_name') or '',
        'msg_type':      msg_type,
        'account_type':  s.get('account_type') or '',
        'mop_id':        s.get('mop_id') or '',
        'mop_status':    s.get('mop_status') or '',
        'order_status':  s.get('order_status') or '',
        'tags':          tag_list,
        'session_tag':   s.get('session_tag') or '',
        'no_read_count': int(s.get('no_read_count') or 0),
        'remark':        s.get('remark') or '',
        'last_time':     last_t,
        'msg_count':     len(messages),
        'messages':      messages,
    }


# ─── Main ─────────────────────────────────────────────────────────────────────
def main():
    import time as _t
    run_start = _t.time()
    def elapsed():  return _t.time() - run_start
    def t_left():   return TIME_LIMIT_SEC - elapsed()

    today = datetime.now().strftime('%Y%m%d')
    now   = datetime.now().isoformat()
    LIMIT = 100

    print('=' * 60)
    print('  IIM Auto-Update — Incremental (CDP mode)')
    print(f'  {datetime.now():%Y-%m-%d %H:%M:%S}  |  Time limit: {TIME_LIMIT_SEC//60} min')
    print('=' * 60)

    # 1. CDP + cookies
    ensure_cdp_running()
    try:
        cookies = get_cookies_via_cdp(JST_DOMAIN)
    except ValueError:
        print('[AUTH] ไม่มี session — กำลัง login อัตโนมัติ...')
        ok = login_via_cdp()
        if not ok:
            print('[ERROR] Login ไม่สำเร็จ กรุณาตรวจสอบ credentials')
            sys.exit(1)
        time.sleep(2)
        cookies = get_cookies_via_cdp(JST_DOMAIN)
    except Exception as e:
        print(f'[ERROR] {e}')
        sys.exit(1)

    sess = make_session(cookies)

    # 2. Load state
    raw_cp       = load_checkpoint()
    # รองรับ format เก่า (key=ms_id โดยตรง) กับ format ใหม่ (key='sessions')
    if 'sessions' in raw_cp or 'scan_cursor' in raw_cp:
        session_cp  = raw_cp.get('sessions', {})
        scan_cursor = raw_cp.get('scan_cursor', FRESH_PAGES + 1)
        total_known = raw_cp.get('total_known', 0)
    else:
        # migrate old format
        session_cp  = raw_cp
        scan_cursor = FRESH_PAGES + 1
        total_known = 0

    existing_map = load_existing()
    print(f'[DATA] Checkpoint: {len(session_cp)} sessions cached')
    print(f'[DATA] Existing JSON: {len(existing_map)} sessions')
    print(f'[DATA] Historical cursor: page {scan_cursor}')

    # ─── Phase 1: เช็ค fresh pages (newest) ─────────────────────────────────
    print(f'\n[PHASE 1] สแกน {FRESH_PAGES} pages ล่าสุด...')
    collected: dict = {}   # ms_id → raw session
    total_pages = 9999

    for page in range(1, FRESH_PAGES + 1):
        if t_left() < 60:
            print('[WARN] เวลาน้อยเกินไป หยุด phase 1')
            break
        print(f'  page {page}...', end='', flush=True)
        batch, total = fetch_page(sess, page, LIMIT)
        if total:
            total_known = total
            total_pages = (total // LIMIT) + (1 if total % LIMIT else 0)
        for s in batch:
            mid = s.get('ms_id') or s.get('id')
            collected[mid] = s
        print(f' {len(batch)} sessions (total={total or "?"})')
        if len(batch) < LIMIT:
            break
        time.sleep(0.2)

    # ─── Phase 2: ดึงย้อนหลัง (historical) ──────────────────────────────────
    if t_left() > 120 and scan_cursor <= total_pages:
        print(f'\n[PHASE 2] ดึงย้อนหลัง page {scan_cursor}→{total_pages}'
              f'  (เวลาเหลือ: {t_left():.0f}s)')
        new_cursor = scan_cursor
        while new_cursor <= total_pages and t_left() > 90:
            print(f'  page {new_cursor}/{total_pages}...', end='', flush=True)
            batch, total = fetch_page(sess, new_cursor, LIMIT)
            if total:
                total_known = total
                total_pages = (total // LIMIT) + (1 if total % LIMIT else 0)
            new_cursor_before = new_cursor
            for s in batch:
                mid = s.get('ms_id') or s.get('id')
                collected[mid] = s
            new_cursor += 1
            done = (new_cursor - 1 - scan_cursor + 1)
            pct  = ((new_cursor - 1) / max(total_pages, 1)) * 100
            print(f' {len(batch)} sessions  [{pct:.0f}%]  เวลาเหลือ: {t_left():.0f}s')
            if len(batch) < LIMIT:
                break
            time.sleep(0.2)
        scan_cursor = new_cursor
        print(f'[PHASE 2] หยุดที่ page {scan_cursor - 1}')
    else:
        new_cursor = scan_cursor
        if scan_cursor > total_pages and total_pages < 9999:
            print(f'\n[PROG] ดึงครบแล้วทุก {total_pages} pages! 🎉')

    # ─── หา sessions ที่ต้องดึง messages ─────────────────────────────────────
    to_fetch = []
    skipped  = 0
    for mid, s in collected.items():
        last_t = s.get('last_message_time') or s.get('time_sort') or ''
        unread = str(s.get('no_read_count', 0))
        prev   = session_cp.get(str(mid), {})
        already_cached = str(mid) in session_cp
        if already_cached and prev.get('last') == last_t and prev.get('unread') == unread:
            skipped += 1
        else:
            to_fetch.append(s)

    print(f'\n[DIFF] ต้องดึง messages: {len(to_fetch)}  |  ข้าม (ไม่เปลี่ยน): {skipped}')

    # ─── ดึง messages ────────────────────────────────────────────────────────
    fetched = 0
    for i, s in enumerate(to_fetch, 1):
        if t_left() < 30:
            print(f'\n[TIMEOUT] หมดเวลา — ดึงไปแล้ว {fetched}/{len(to_fetch)} sessions')
            break
        mid    = s.get('ms_id') or s.get('id')
        last_t = s.get('last_message_time') or s.get('time_sort') or ''
        unread = str(s.get('no_read_count', 0))
        name   = (s.get('name') or '')[:40]
        print(f'[MSG] {i}/{len(to_fetch)}: {mid}  {name}  (เหลือ {t_left():.0f}s)')

        raw_msgs = fetch_messages(sess, mid)
        existing_map[mid] = process_session(s, raw_msgs)
        session_cp[str(mid)] = {'last': last_t, 'unread': unread}
        fetched += 1
        time.sleep(0.25)

    # ─── Save checkpoint ──────────────────────────────────────────────────────
    new_cp = {
        'sessions':    session_cp,
        'scan_cursor': new_cursor,
        'total_known': total_known,
        'last_run':    now,
    }
    save_checkpoint(new_cp)

    # ─── Save JSON + HTML ─────────────────────────────────────────────────────
    merged = sorted(existing_map.values(),
                    key=lambda x: x.get('last_time', ''), reverse=True)
    result = {'fetched_at': now, 'total_sessions': len(merged), 'sessions': merged}

    out_json = WORKSPACE / f'IIM_Chats_{today}.json'
    out_json.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'\n[SAVE] JSON  : {out_json.name} ({out_json.stat().st_size:,} bytes)')

    out_html = WORKSPACE / f'IIM_Chats_Preview_{today}.html'
    generate_html(result, out_html)

    # ─── Summary ─────────────────────────────────────────────────────────────
    elapsed_min = elapsed() / 60
    pct_done    = ((new_cursor - 1) / max(total_pages, 1)) * 100 if total_pages < 9999 else '?'
    print(f'\n{"=" * 60}')
    print(f'  [DONE] ดึง messages: {fetched}  |  ข้าม: {skipped}')
    print(f'  [TIME] ใช้เวลา: {elapsed_min:.1f} / {TIME_LIMIT_SEC//60} นาที')
    print(f'  [PROG] Historical: page {new_cursor-1} / {total_pages}  ({pct_done}{"%" if isinstance(pct_done, float) else ""})')
    print(f'  [DATA] Total sessions in DB: {len(merged)}')
    if total_pages < 9999 and new_cursor > total_pages:
        print(f'  ✅ ดึงครบแล้วทุก session!')
    else:
        remaining = max(0, total_pages - (new_cursor - 1))
        print(f'  ⏳ เหลืออีกประมาณ {remaining} pages → รันรอบหน้าต่อได้เลย')
    print('=' * 60)


if __name__ == '__main__':
    main()
