import os, re, sys, json, time, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote
import PySide6
_b = os.path.dirname(PySide6.__file__)
for _s in ["", "Qt6", "Qt6/bin", "bin"]:
    _p = os.path.join(_b, *_s.split("/"))
    if os.path.isdir(_p):
        try: os.add_dll_directory(_p)
        except Exception: pass
from PySide6.QtCore import QUrl, QTimer, Qt
from PySide6.QtGui import QShortcut, QKeySequence
from PySide6.QtWidgets import (QApplication, QMainWindow, QLineEdit, QToolBar,
    QPushButton, QTabWidget, QProgressBar, QSizePolicy, QDialog, QListWidget,
    QListWidgetItem, QVBoxLayout, QLabel, QMenu, QMessageBox)
from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEnginePage
from PySide6.QtWebEngineWidgets import QWebEngineView

HOME = "home"
SEARCH = "https://www.bing.com/search?q="
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
D_RE = re.compile(r"^([a-zA-Z0-9-]+\.)+[a-zA-Z]{2,}(:\d+)?(/.*)?$")
IP_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}(:\d+)?(/.*)?$")

def _sig(url):
    from urllib.parse import urlsplit, parse_qsl, urlencode
    try:
        p = urlsplit(url)
    except Exception:
        return url
    drop = {"rdr", "rdrig", "FORM", "form", "qs", "sp", "ghc", "pq",
            "sc", "sk", "cvid", "surl", "mkt", "PC", "first", "tsc",
            "IG", "IID", "SFX"}
    qs = sorted((k, v.strip()) for k, v in
                parse_qsl(p.query, keep_blank_values=True) if k not in drop)
    net = p.netloc[4:] if p.netloc.startswith("www.") else p.netloc
    return "%s://%s%s?%s" % (p.scheme, net, p.path, urlencode(qs))

def to_url(t):
    t = t.strip()
    if not t: return None
    if t.startswith(("http://", "https://", "file://", "about:")): return QUrl(t)
    if D_RE.match(t) or IP_RE.match(t): return QUrl("https://" + t)
    return QUrl(SEARCH + quote(t))

def app_dir():
    return os.path.dirname(sys.executable) if getattr(sys, "frozen", False) \
        else os.path.dirname(os.path.abspath(__file__))

def data_dir():
    d = os.path.join(app_dir(), "userdata"); os.makedirs(d, exist_ok=True); return d

def home_file():
    return os.path.join(app_dir(), "home.html")

SERVICE_ORIGIN = "http://127.0.0.1:18765"

class History:
    def __init__(self):
        self.path = os.path.join(data_dir(), "history.json")
        self.items = []
        self.lock = threading.RLock()
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
                if isinstance(loaded, list):
                    self.items = [x for x in loaded if isinstance(x, dict) and
                                  isinstance(x.get("url"), str) and x.get("url")]
                else:
                    print("[读取历史失败] 文件内容不是记录列表")
        except FileNotFoundError:
            pass
        except (OSError, json.JSONDecodeError) as e:
            print("[读取历史失败]", e)
        print("[历史]", self.path, len(self.items), "条")

    def recent(self):
        with self.lock:
            return [dict(x) for x in self.items[-24:]]

    def all_items(self):
        with self.lock:
            return [dict(x) for x in self.items]

    def save(self):
        with self.lock:
            try:
                p = self.path + ".tmp"
                with open(p, "w", encoding="utf-8") as f:
                    json.dump(self.items[-1000:], f, ensure_ascii=False, indent=1)
                os.replace(p, self.path)
                return True
            except OSError as e:
                print("[保存失败]", e)
                return False

    def remove(self, url):
        with self.lock:
            previous = self.items
            self.items = [x for x in previous if x.get("url") != url]
            if self.save():
                return True
            self.items = previous
            return False

    def clear(self):
        with self.lock:
            previous = self.items
            self.items = []
            if self.save():
                return True
            self.items = previous
            return False

    def add(self, url, title):
        if not url:
            return
        url = url.strip()
        low = url.lower()
        if low.startswith(("about:", "data:", "javascript:", "chrome:", "file:", "edge:")):
            return
        if low.startswith(SERVICE_ORIGIN + "/"):
            return
        if low.startswith("about:blank"):
            return
        title = (title or "").strip()
        if title in ("", "新标签页", "about:blank"):
            return

        with self.lock:
            now = time.strftime("%Y-%m-%d %H:%M:%S")
            host = ""
            if "//" in url:
                host = url.split("//", 1)[1].split("/")[0]
                if host.startswith("www."):
                    host = host[4:]

            # 最近 10 条里检查重复
            my_sig = _sig(url)
            for it in reversed(self.items[-10:]):
                iu = it.get("url", "")
                if _sig(it.get("url", "")) == my_sig:
                    self.items.remove(it)
                    it["title"] = title
                    it["time"] = now
                    self.items.append(it)
                    self.save()
                    return
                # 同站点 + 同标题 → 视为重复（防重定向记两次）
                if host and it.get("title") == title and host in iu:
                    return

            self.items.append({"url": url, "title": title, "time": now})
            if len(self.items) > 1000:
                self.items = self.items[-1000:]
            self.save()
        print("[历史+]", title, "->", url)

class HistoryRequestHandler(BaseHTTPRequestHandler):
    history = None

    def __init__(self, *args, history, **kwargs):
        self.history = history
        super().__init__(*args, **kwargs)

    def log_message(self, fmt, *args):
        pass

    def _local_origin(self):
        return (self.headers.get("Host") == "127.0.0.1:18765" and
                self.headers.get("Origin") in (None, "null", SERVICE_ORIGIN))

    def _allowed(self):
        return (self._local_origin() and
                self.headers.get("X-Home-Client") == "browser-home")

    def _json(self, status, value):
        body = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        origin = self.headers.get("Origin")
        if origin in ("null", SERVICE_ORIGIN):
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        if not self._local_origin() or not self.headers.get("Origin"):
            self.send_error(403)
            return
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", self.headers.get("Origin"))
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Home-Client")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Access-Control-Max-Age", "600")
        self.send_header("Vary", "Origin")
        self.end_headers()

    def do_GET(self):
        if self.path in ("/", "/home.html"):
            try:
                with open(home_file(), "rb") as page:
                    body = page.read()
            except OSError as e:
                self._json(500, {"error": "Could not read home.html: " + str(e)})
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if not self._allowed():
            self._json(403, {"error": "Only local HTML pages may access history."})
            return
        if self.path != "/api/history":
            self._json(404, {"error": "Not found."})
            return
        self._json(200, {"items": self.history.recent()})

    def do_POST(self):
        if not self._allowed():
            self._json(403, {"error": "Only local HTML pages may access history."})
            return
        if self.path not in ("/api/history/delete", "/api/history/clear"):
            self._json(404, {"error": "Not found."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 0 or length > 4096:
                raise ValueError("Invalid request size.")
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
            self._json(400, {"error": "Invalid JSON request."})
            return
        if self.path.endswith("/delete"):
            url = payload.get("url") if isinstance(payload, dict) else None
            if not isinstance(url, str) or not url:
                self._json(400, {"error": "A history URL is required."})
                return
            saved = self.history.remove(url)
        else:
            saved = self.history.clear()
        if not saved:
            self._json(500, {"error": "Could not save browser history."})
            return
        self._json(200, {"items": self.history.recent()})

class HistoryService:
    def __init__(self, history):
        handler = lambda *args, **kwargs: HistoryRequestHandler(
            *args, history=history, **kwargs)
        self.server = ThreadingHTTPServer(("127.0.0.1", 18765), handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        print("[主页同步] http://127.0.0.1:18765")

    def close(self):
        self.server.shutdown()
        self.server.server_close()

class HDialog(QDialog):
    def __init__(self, h, cb, p=None):
        super().__init__(p)
        self.h = h
        self.cb = cb
        self.setWindowTitle("历史记录")
        self.resize(780, 540)

        v = QVBoxLayout(self)
        self.lbl = QLabel()
        v.addWidget(self.lbl)

        self.lw = QListWidget()
        v.addWidget(self.lw)

        # 右键菜单
        self.lw.setContextMenuPolicy(Qt.CustomContextMenu)
        self.lw.customContextMenuRequested.connect(self.popup)
        self.lw.itemDoubleClicked.connect(self.open)

        self.refresh()

    def refresh(self):
        self.lw.clear()
        items = self.h.all_items()
        for it in reversed(items):
            li = QListWidgetItem("%s  |  %s\n%s" % (
                it.get("time", ""), it.get("title", ""), it.get("url", "")))
            li.setData(256, it.get("url", ""))
            self.lw.addItem(li)
        self.lbl.setText("共 %d 条    %s" % (len(items), self.h.path))

    def popup(self, pos):
        item = self.lw.itemAt(pos)
        if item is None:
            return
        m = QMenu(self)
        a_del = m.addAction("🗑 删除这一条")
        a_clr = m.addAction("🧹 清空全部")
        act = m.exec(self.lw.mapToGlobal(pos))

        if act == a_del:
            url = item.data(256)
            if not self.h.remove(url):
                QMessageBox.warning(self, "保存失败", "无法保存浏览记录，请检查文件权限。")
            self.refresh()
        elif act == a_clr:
            if not self.h.clear():
                QMessageBox.warning(self, "保存失败", "无法保存浏览记录，请检查文件权限。")
            self.refresh()

    def open(self, li):
        u = li.data(256)
        if u:
            self.cb(u)
            self.close()

class Page(QWebEnginePage):
    def __init__(self, br, p=None):
        super().__init__(p); self.br = br
    def createWindow(self, _t):
        return self.br.new_tab(None).page() if self.br else super().createWindow(_t)
    def acceptNavigationRequest(self, url, _type, isMainFrame):
        s = url.toString()
        if s.startswith("del:") and self.br:
            from urllib.parse import unquote
            self.br.del_history(unquote(s[4:]))
            return False
        return super().acceptNavigationRequest(url, _type, isMainFrame)

class Browser(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("我的浏览器"); self.resize(1100, 750)
        self.h = History()
        try:
            self.history_service = HistoryService(self.h)
        except OSError as e:
            self.history_service = None
            print("[主页同步启动失败] 127.0.0.1:18765", e)
        pr = QWebEngineProfile.defaultProfile()
        st = os.path.join(data_dir(), "profile"); os.makedirs(st, exist_ok=True)
        pr.setPersistentStoragePath(st); pr.setCachePath(os.path.join(st, "cache"))
        pr.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
        pr.setHttpUserAgent(UA); self.profile = pr

        self.tabs = QTabWidget(); self.tabs.setTabsClosable(True); self.tabs.setMovable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self.on_tab)
        self.setCentralWidget(self.tabs)

        bar = QToolBar(); bar.setMovable(False); self.addToolBar(bar)
        for t, tip, fn in (("←","后退",self.back),("→","前进",self.fwd),
                           ("⟳","刷新",self.reload),("＋","新标签",lambda: self.new_tab(HOME)),
                           ("🏠","主页",self.go_home),("🕘","历史 Ctrl+H",self.show_hist)):
            b = QPushButton(t); b.setToolTip(tip); b.clicked.connect(fn); bar.addWidget(b)
        self.url = QLineEdit(); self.url.setPlaceholderText("网址或搜索，回车")
        self.url.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.url.returnPressed.connect(self.nav); bar.addWidget(self.url)
        self.pg = QProgressBar(); self.pg.setFixedWidth(130)
        self.pg.setTextVisible(False); bar.addWidget(self.pg)

        for k, f in (("Ctrl+T",lambda: self.new_tab(HOME)),("Ctrl+W",self.close_cur),
                     ("Ctrl+L",self.focus_url),("Ctrl+H",self.show_hist),
                     ("F5",self.reload),("Ctrl+R",self.reload),
                     ("Alt+Left",self.back),("Alt+Right",self.fwd)):
            QShortcut(QKeySequence(k), self, activated=f)
        self.new_tab(HOME)

    def cur(self): return self.tabs.currentWidget()

    def new_tab(self, url=HOME):
        v = QWebEngineView()
        v.setPage(Page(self, v))
        v._pend = None
        v._saved_title = None
        v._pending_save = False
        i = self.tabs.addTab(v, "新标签页")
        self.tabs.setCurrentIndex(i)
        v.urlChanged.connect(lambda u, vv=v: self.on_url(vv, u))
        v.loadProgress.connect(lambda p, vv=v: self.on_pg(vv, p))
        v.titleChanged.connect(lambda t, vv=v: self.on_title(vv, t))
        self.load(v, url)
        return v

    def load(self, v, url):
        if url == "home":
            path = home_file()
            if not os.path.isfile(path):
                print("[主页文件不存在]", path)
                v.setHtml("<!doctype html><meta charset='utf-8'><p>找不到主页文件 home.html。</p>")
                return
            q = QUrl(SERVICE_ORIGIN + "/") if self.history_service else QUrl.fromLocalFile(path)
            v.load(q)
            i = self.tabs.indexOf(v)
            if i >= 0:
                self.tabs.setTabText(i, "主页")
            return
        if not url:
            return
        q = QUrl(url) if isinstance(url, str) else url
        v.load(q)

    def go_home(self):
        v = self.cur() or self.new_tab(); self.load(v, HOME)

    def del_history(self, url):
        self.h.remove(url)
        v = self.cur()
        if v:
            self.load(v, HOME)

    def close_tab(self, i):
        w = self.tabs.widget(i); self.tabs.removeTab(i)
        if w: w.deleteLater()
        if self.tabs.count() == 0: self.new_tab(HOME)

    def close_cur(self):
        i = self.tabs.currentIndex()
        if i >= 0: self.close_tab(i)

    def focus_url(self):
        self.url.setFocus(); self.url.selectAll()

    def on_tab(self, i):
        v = self.cur()
        if not v: return
        s = v.url().toString()
        self.url.setText("" if s.startswith("about:") or self.is_home_url(s) else s)
        self.pg.setValue(0)

    def is_home_url(self, url):
        q = QUrl(url)
        if q.toString() == SERVICE_ORIGIN + "/":
            return True
        if not q.isLocalFile():
            return False
        return os.path.normcase(os.path.abspath(q.toLocalFile())) == \
            os.path.normcase(os.path.abspath(home_file()))

    def on_url(self, v, u):
        s = u.toString()
        if v is self.cur() and not self.url.hasFocus():
            self.url.setText("" if s.startswith("about:") or self.is_home_url(s) else s)
        if s and not s.startswith("about:"):
            v._pend = s
            v._pending_save = True
            v._saved_title = None
            QTimer.singleShot(800, lambda vv=v, uu=s: self.commit(vv, uu))

    def commit(self, v, u):
        if v._pend != u or not v._pending_save:
            return
        t = (v.title() or "").strip()
        if not t or t == "新标签页":
            return   # 标题还没出来，等 on_title 再试
        if v._saved_title == t:
            return
        v._saved_title = t
        v._pending_save = False
        self.h.add(u, t)

    def on_pg(self, v, p):
        if v is self.cur():
            self.pg.setValue(p)
            if p >= 100: self.pg.setValue(0)

    def on_title(self, v, t):
        i = self.tabs.indexOf(v)
        if i >= 0: self.tabs.setTabText(i, (t[:20] + "…") if len(t) > 20 else (t or "新标签页"))
        # 标题到达后走同一个保存入口，避免和延迟提交重复写历史
        if v._pending_save and t and v._pend and not v.url().toString().startswith("about:"):
            self.commit(v, v._pend)
        if v is self.cur():
            self.setWindowTitle((t + " - 我的浏览器") if t else "我的浏览器")

    def show_hist(self): HDialog(self.h, self.open_url, self).exec()

    def open_url(self, u):
        v = self.cur() or self.new_tab(None)
        self.load(v, u)

    def nav(self):
        u = to_url(self.url.text())
        if u is None:
            return
        v = self.cur() or self.new_tab(HOME)
        self.load(v, u)

    def back(self):
        v = self.cur()
        if v: v.back()

    def fwd(self):
        v = self.cur()
        if v: v.forward()

    def reload(self):
        v = self.cur()
        if v: v.reload()

    def closeEvent(self, event):
        if self.history_service:
            self.history_service.close()
        super().closeEvent(event)

if __name__ == "__main__":
    app = QApplication(sys.argv)
    print("[目录]", app_dir())
    w = Browser(); w.show(); sys.exit(app.exec())