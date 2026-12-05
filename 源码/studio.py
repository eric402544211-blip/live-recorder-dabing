import csv
import datetime as dt
import fcntl
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, quote

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'vendor'))
import websocket

CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
HOME = Path.home()
DATA = HOME / 'Library/Application Support/LiveStudioLocal'
OUTPUT = HOME / 'Movies/直播录制'
KEY = secrets.token_urlsafe(24)
lock = threading.RLock()
room = None
session = None
last_folder = None
debug_port = 0
origin = ''

def request_debug(path, method='GET'):
    url = 'http://127.0.0.1:%d%s' % (debug_port, path)
    req = urllib.request.Request(url, method=method)
    with urllib.request.urlopen(req, timeout=5) as response:
        return json.load(response)

def rpc(target, method, **params):
    conn = websocket.create_connection(target['webSocketDebuggerUrl'], suppress_origin=True, timeout=7)
    try:
        conn.send(json.dumps(dict(id=1, method=method, params=params)))
        while True:
            msg = json.loads(conn.recv())
            if msg.get('id') == 1:
                if 'error' in msg:
                    raise ValueError(msg['error']['message'])
                return msg['result']
    finally:
        conn.close()

def evaluate(target, code):
    result = rpc(target, 'Runtime.evaluate', expression=code, returnByValue=True)
    if 'exceptionDetails' in result:
        raise ValueError('直播页正在加载，请稍后重试')
    return result['result'].get('value')

def platform(url):
    host = urlsplit(url).hostname or ''
    for suffix, name in [('douyin.com','抖音'), ('iesdouyin.com','抖音'), ('kuaishou.com','快手'), ('gifshow.com','快手')]:
        if host == suffix or host.endswith('.' + suffix):
            return name
    raise ValueError('请粘贴抖音或快手直播间的分享链接')

def open_room(value):
    global room
    if session:
        raise ValueError('请先结束当前录制')
    match = re.search(r'https?://[^\s<>「」“”，。]+', value)
    if not match:
        raise ValueError('分享内容里没有找到网址')
    url = match.group().rstrip('.,;)]）')
    name = platform(url)
    target = request_debug('/json/new?about:blank', 'PUT')
    handle = secrets.token_hex(12)
    script = (ROOT / 'collect.js').read_text().replace('HANDLE_VALUE', json.dumps(handle)).replace('STUDIO_ORIGIN', json.dumps(origin))
    room = dict(target=target, handle=handle, script=script, name=name, url=url)
    rpc(target, 'Page.navigate', url=url)
    return dict(platform=name, handle=handle)

def inspect_room():
    if not room:
        raise ValueError('先打开直播间')
    data = evaluate(room['target'], room['script'] + '\n;window.__studioRead?.()')
    if not data:
        raise ValueError('等待直播间加载。请在刚打开的标签页进入直播间')
    return data

def timestamp(ms):
    return dt.datetime.fromtimestamp(ms / 1000).astimezone().isoformat(timespec='milliseconds')

class Recording:
    def __init__(self, start, ext):
        self.start = start
        self.folder = OUTPUT / (dt.datetime.now().strftime('%Y-%m-%d_%H-%M-%S') + '_' + room['name'] + '_' + secrets.token_hex(2))
        self.folder.mkdir(parents=True)
        self.ext = ext
        self.video = self.folder / ('直播录像.录制中.' + ext)
        self.seq = 0
        self.count = 0
        self.latest = []
        self.stats = {}
        self.warning = ''
        self.next_sample = 0
        self.events = (self.folder / '弹幕.jsonl').open('w', encoding='utf8')
        self.file = (self.folder / '直播数据.csv').open('w', encoding='utf-8-sig', newline='')
        self.csv = csv.writer(self.file)
        self.csv.writerow(['本地时间','录像秒数','在线人数','点赞','累计观看'])
        self.meta = dict(platform=room['name'], room_url=room['url'], started_at=timestamp(start), status='录制中')
        self.save_meta()

    def save_meta(self):
        (self.folder / '场次.json').write_text(json.dumps(self.meta, ensure_ascii=False, indent=2))

    def collect(self):
        page = inspect_room()
        now = page['time']
        for item in page['events']:
            if item['time'] < self.start:
                continue
            line = dict(time=timestamp(item['time']), video_seconds=round((item['time']-self.start)/1000,3), author=item['author'], text=item['text'])
            self.events.write(json.dumps(line, ensure_ascii=False)+'\n')
            self.latest.append(line)
            self.latest = self.latest[-8:]
            self.count += 1
        self.events.flush()
        self.stats = page['stats']
        if now >= self.next_sample:
            self.csv.writerow([timestamp(now), round((now-self.start)/1000,3)] + [self.stats.get(k,'') for k in ['online','likes','views']])
            self.file.flush()
            self.next_sample = now + 4500
        self.warning = '' if page['playing'] else '直播页暂无播放中的视频，请检查直播间。'

    def finish(self):
        if self.video.exists():
            self.video.rename(self.folder / ('直播录像.' + self.ext))
        self.events.close()
        self.file.close()
        self.meta.update(status='已保存' if self.seq else '没有收到录像', ended_at=timestamp(time.time()*1000), comments=self.count)
        self.save_meta()

def poll():
    while True:
        time.sleep(1)
        with lock:
            if room:
                try:
                    if session:
                        session.collect()
                    else:
                        inspect_room()
                except Exception:
                    if session:
                        session.warning = '暂时读不到直播页，正在重试。'

def action(path, data):
    global session, last_folder
    if path == '/room':
        return open_room(data['url'])
    if path == '/pick':
        if not room or data.get('field') not in ('online','likes','views','chat'):
            raise ValueError('请先打开直播间')
        evaluate(room['target'],room['script'] + '\n;window.__studioPick(' + json.dumps(data['field']) + ')')
        rpc(room['target'], 'Page.bringToFront')
        return {}
    if path == '/folder':
        folder = last_folder or OUTPUT
        folder.mkdir(parents=True, exist_ok=True)
        subprocess.Popen(['/usr/bin/open', str(folder)])
    elif path == '/start':
        if session or not room or data['handle'] != room['handle']:
            raise ValueError('所选标签页与直播间不一致，或已有录制在进行')
        if not evaluate(room['target'], 'window.__studioHandle === ' + json.dumps(room['handle'])):
            raise ValueError('等待直播页加载后重试')
        session = Recording(data['start'], 'mp4' if data['ext']=='mp4' else 'webm')
        last_folder = session.folder
    elif path == '/stop':
        if session:
            try:
                session.collect()
            except Exception:
                pass
            session.finish()
            session = None
        return dict(folder=str(last_folder))
    elif path == '/status':
        return dict(active=bool(session), handle=room['handle'] if room else '', platform=room['name'] if room else '', folder=str(last_folder or OUTPUT), count=session.count if session else 0, stats=session.stats if session else {}, latest=session.latest if session else [], warning=session.warning if session else '')
    else:
        raise ValueError('未知操作')
    return {}

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass
    def reply(self, status, body, kind='application/json'):
        self.send_response(status)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control','no-store')
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        if self.path != '/' or self.headers.get('Host') != urlsplit(origin).netloc:
            return self.reply(404,b'')
        self.reply(200,(ROOT/'studio.html').read_bytes().replace(b'__KEY__',KEY.encode()),'text/html; charset=utf-8')
    def do_POST(self):
        if self.headers.get('X-Studio') != KEY or self.headers.get('Origin') != origin:
            return self.reply(403,b'{}')
        try:
            size = int(self.headers.get('Content-Length',0))
            if size < 0 or size > 128*1024*1024:
                raise ValueError('数据块过大')
            body = self.rfile.read(size)
            if len(body) != size:
                raise ValueError('录像数据块不完整')
            with lock:
                if self.path == '/chunk':
                    seq = int(self.headers['X-Seq'])
                    if not session or seq > session.seq:
                        raise ValueError('录像写入顺序异常')
                    if seq == session.seq:
                        with session.video.open('ab') as f:
                            offset = f.tell()
                            try:
                                f.write(body)
                                f.flush()
                            except OSError:
                                f.truncate(offset)
                                raise
                        session.seq += 1
                    result = {}
                else:
                    result = action(self.path,json.loads(body))
            self.reply(200,json.dumps(result).encode())
        except Exception as exc:
            self.reply(400,json.dumps(dict(error=str(exc))).encode())

def main():
    global origin, debug_port
    DATA.mkdir(parents=True,exist_ok=True)
    guard = (DATA/'running').open('a+')
    try:
        fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        guard.seek(0)
        url=guard.read().strip()
        if url:
            subprocess.Popen([CHROME,'--user-data-dir='+str(DATA/'Chrome'),url])
        return
    server = ThreadingHTTPServer(('127.0.0.1',0), Handler)
    origin = 'http://127.0.0.1:'+str(server.server_port)
    guard.seek(0); guard.truncate(); guard.write(origin); guard.flush()
    profile = DATA/'Chrome'
    subprocess.Popen([CHROME,'--user-data-dir='+str(profile),'--no-first-run','--no-default-browser-check','--disable-background-timer-throttling','--disable-renderer-backgrounding','--remote-debugging-port=0',origin],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    def connect():
        global debug_port
        while True:
            try:
                debug_port = int((profile/'DevToolsActivePort').read_text().splitlines()[0])
                request_debug('/json/version')
                break
            except Exception:
                time.sleep(.3)
        poll()
    threading.Thread(target=connect,daemon=True).start()
    def monitor():
        deadline = time.monotonic() + 90
        while not debug_port and time.monotonic() < deadline:
            time.sleep(1)
        misses = 0
        while True:
            time.sleep(4)
            try:
                tabs = request_debug('/json/list')
                visible = any(t['url'].rstrip('/') == origin for t in tabs)
            except Exception:
                visible = False
            misses = 0 if visible else misses + 1
            if misses == 3:
                with lock:
                    if session:
                        session.finish()
                server.shutdown()
                return
    threading.Thread(target=monitor,daemon=True).start()
    server.serve_forever()

if __name__ == '__main__':
    main()
