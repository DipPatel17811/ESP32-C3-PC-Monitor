"""
PC Monitor — system-tray app for ESP32-C3 OLED.
Minimal deps: pyserial, psutil. Tray via Win32 API.
Singleton instance via named mutex.
"""

import sys, os, time, threading, socket, queue, ctypes, ctypes.wintypes, gc, subprocess, atexit
import tkinter as tk
from tkinter import ttk, messagebox
import serial, serial.tools.list_ports
import psutil

# ── Singleton ────────────────────────────────────────────────
LOCK_DIR = os.path.join(os.environ.get("TEMP", "."), "PC_Monitor.lock")
try:
    os.mkdir(LOCK_DIR)
except FileExistsError:
    sys.exit(0)
atexit.register(lambda: os.rmdir(LOCK_DIR))

# ── Win32 ─────────────────────────────────────────────────────
class NID(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.wintypes.DWORD),
        ("hWnd", ctypes.wintypes.HWND),
        ("uID", ctypes.wintypes.UINT),
        ("uFlags", ctypes.wintypes.UINT),
        ("uCallbackMessage", ctypes.wintypes.UINT),
        ("hIcon", ctypes.wintypes.HICON),
        ("szTip", ctypes.wintypes.WCHAR * 128),
    ]

class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

u32 = ctypes.windll.user32
sh32 = ctypes.windll.shell32

for f, a, r in [
    (u32.LoadIconW, [ctypes.c_void_p, ctypes.c_uint], ctypes.c_void_p),
    (u32.LoadImageW, [ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_uint], ctypes.c_void_p),
    (u32.GetWindowLongPtrW, [ctypes.c_void_p, ctypes.c_int], ctypes.c_void_p),
    (u32.SetWindowLongPtrW, [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p], ctypes.c_void_p),
    (u32.CallWindowProcW, [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p], ctypes.c_int),
    (u32.GetCursorPos, [ctypes.c_void_p], ctypes.c_int),
    (u32.CreatePopupMenu, [], ctypes.c_void_p),
    (u32.DestroyMenu, [ctypes.c_void_p], ctypes.c_int),
    (u32.TrackPopupMenu, [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p], ctypes.c_int),
    (u32.SetForegroundWindow, [ctypes.c_void_p], ctypes.c_int),
    (u32.PostMessageW, [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p], ctypes.c_int),
    (sh32.Shell_NotifyIconW, [ctypes.c_uint, ctypes.c_void_p], ctypes.c_int),
]:
    f.argtypes = a; f.restype = r

WM_APP = 0x8000
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
WM_NULL = 0
GWL_WNDPROC = -4

u32.AppendMenuW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_wchar_p]
u32.AppendMenuW.restype = ctypes.c_int

def _make_icon():
    hdc = u32.CreateCompatibleDC(0)
    if not hdc: return None
    w, h = 24, 24
    bmi = (ctypes.c_ubyte * 40)()
    def w32(b, o, v):
        b[o]=v&0xFF;b[o+1]=(v>>8)&0xFF;b[o+2]=(v>>16)&0xFF;b[o+3]=(v>>24)&0xFF
    def w16(b, o, v):
        b[o]=v&0xFF;b[o+1]=(v>>8)&0xFF
    w32(bmi, 0, 40); w32(bmi, 4, w); w32(bmi, 8, -h)
    w16(bmi, 12, 1); w16(bmi, 14, 32)
    pp = ctypes.POINTER(ctypes.c_uint)()
    hbmp = u32.CreateDIBSection(hdc, bmi, 0, ctypes.byref(pp), 0, 0)
    u32.DeleteDC(hdc)
    if not hbmp or not pp: return None
    px = (ctypes.c_uint * (w * h)).from_address(ctypes.addressof(pp.contents))
    mid, r2max = w // 2, (w // 2 - 2) ** 2
    for y in range(h):
        for x in range(w):
            i = y * w + x
            dx, dy = x - mid, y - mid
            if dx*dx + dy*dy < r2max:
                t = y / (h-1)
                g = int(120 + t * 80)
                px[i] = 0xFF000000 | (80 << 16) | (g << 8) | 0x00
            elif dx*dx + dy*dy < r2max + 2*mid:
                px[i] = 0xFF000000 | (200 << 16) | (200 << 8) | 200
            else:
                px[i] = 0x00000000
    aw = (w + 31) // 32 * 4
    ab = (ctypes.c_ubyte * (aw * h))()
    hm = u32.CreateBitmap(w, h, 1, 1, ab)
    class II(ctypes.Structure):
        _fields_ = [("fIcon", ctypes.c_int), ("xHotspot", ctypes.c_uint),
                    ("yHotspot", ctypes.c_uint), ("hbmMask", ctypes.c_void_p),
                    ("hbmColor", ctypes.c_void_p)]
    ii = II(1, 0, 0, hm, hbmp)
    hicon = u32.CreateIconIndirect(ctypes.byref(ii))
    u32.DeleteObject(hm); u32.DeleteObject(hbmp)
    return hicon

def _get_hicon():
    h = u32.LoadIconW(None, 32512)
    if h: return h
    h = _make_icon()
    if h: return h
    return None

# ── GPU ───────────────────────────────────────────────────────
_gc = (0.0, 0.0); _gt = 0.0

def gpu_stats():
    global _gc, _gt
    t = time.time()
    if t - _gt < 5: return _gc
    try:
        o = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total",
             "--format=csv,noheader,nounits"],
            timeout=2, stderr=subprocess.DEVNULL, creationflags=0x08000000
        ).decode().strip()
        if o:
            p = o.split(", "); g = float(p[0]); mu, mt = float(p[1]), float(p[2])
            v = (mu / mt * 100) if mt else 0
            _gc = (g, v); _gt = t
    except: _gc = (0.0, 0.0)
    return _gc

# ── Net tracker ──────────────────────────────────────────────
class NetT:
    __slots__ = ("b", "t")
    def __init__(self):
        self.b = psutil.net_io_counters(); self.t = time.time()
    def get(self):
        c = psutil.net_io_counters(); n = time.time(); d = n - self.t or 1
        return (max(0, (c.bytes_recv - self.b.bytes_recv) / (1048576 * d)),
                max(0, (c.bytes_sent - self.b.bytes_sent) / (1048576 * d)))

# ── App ──────────────────────────────────────────────────────
class App:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("PC Monitor"); self.root.geometry("300x100")
        self.root.resizable(False, False)
        self.root.update_idletasks()
        sw = self.root.winfo_screenwidth(); sh = self.root.winfo_screenheight()
        self.root.geometry(f"+{(sw-300)//2}+{(sh-100)//2}")

        self.ser = None; self.q = queue.Queue()
        self._nid = None; self._tray_ok = False
        self._orig_proc = None; self._tray_proc = None

        self._ui(); self._scan()
        self.root.after(300, self._setup_tray)
        self.root.after(100, self._poll_q)

    def _ui(self):
        f = ttk.Frame(self.root, padding=12); f.pack(fill="both", expand=True)
        ttk.Label(f, text="Port:", font=("",10)).grid(row=0,column=0,sticky="w")
        self.cb = ttk.Combobox(f, width=20, state="readonly")
        self.cb.grid(row=0,column=1,padx=6)
        ttk.Button(f, text="↻", width=3, command=self._scan).grid(row=0,column=2)
        self.btn = ttk.Button(f, text="Connect", command=self._toggle)
        self.btn.grid(row=1,column=0,columnspan=3,pady=8,sticky="ew")
        self.st = ttk.Label(f, text="Disconnected", foreground="#999")
        self.st.grid(row=2,column=0,columnspan=3)

    def _scan(self):
        p = [x.device for x in serial.tools.list_ports.comports()]
        self.cb["values"] = p
        if p and not self.cb.get(): self.cb.set(p[0])

    # ── Tray ─────────────────────────────────────────────────
    def _setup_tray(self):
        try:
            hwnd = self.root.winfo_id()
            hicon = _get_hicon()
            if not hicon: return
            nid = NID()
            nid.cbSize = ctypes.sizeof(NID)
            nid.hWnd = hwnd; nid.uID = 1
            nid.uFlags = 7; nid.uCallbackMessage = WM_APP
            nid.hIcon = hicon; nid.szTip = "PC Monitor"
            if not sh32.Shell_NotifyIconW(0, ctypes.byref(nid)): return
            nid.uVersion = 4
            sh32.Shell_NotifyIconW(6, ctypes.byref(nid))
            self._nid = nid; self._tray_ok = True
            WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p)
            self._orig_proc = u32.GetWindowLongPtrW(hwnd, GWL_WNDPROC)
            def tray_msg(hw, m, wp, lp):
                if m == WM_APP:
                    if lp == WM_LBUTTONDBLCLK:
                        self.root.deiconify(); self.root.lift()
                    elif lp == WM_RBUTTONUP:
                        self._show_menu(hw)
                    return 0
                return u32.CallWindowProcW(self._orig_proc, hw, m, wp, lp)
            self._tray_proc = WNDPROC(tray_msg)
            u32.SetWindowLongPtrW(hwnd, GWL_WNDPROC, self._tray_proc)
        except: pass

    def _show_menu(self, hw):
        pt = POINT(); u32.GetCursorPos(ctypes.byref(pt))
        m = u32.CreatePopupMenu()
        u32.AppendMenuW(m, 0, 1, "Show")
        u32.AppendMenuW(m, 0, 2, "Quit")
        u32.SetForegroundWindow(hw)
        cmd = u32.TrackPopupMenu(m, 0x0200, pt.x, pt.y, 0, hw, None)
        u32.PostMessageW(hw, WM_NULL, None, None)
        if cmd == 1:
            self.root.after(0, lambda: (self.root.deiconify(), self.root.lift()))
        elif cmd == 2:
            self.root.after(0, self._exit)
        u32.DestroyMenu(m)

    def _remove_tray(self):
        if self._nid:
            sh32.Shell_NotifyIconW(2, ctypes.byref(self._nid))
            self._nid = None
        if self._orig_proc is not None:
            try:
                u32.SetWindowLongPtrW(self.root.winfo_id(), GWL_WNDPROC, self._orig_proc)
            except: pass
            self._orig_proc = None
        self._tray_proc = None; self._tray_ok = False

    def _poll_q(self):
        try:
            while True:
                c = self.q.get_nowait()
                if c == "disconnect": self._disconnect()
                elif c == "quit": self._exit()
        except queue.Empty: pass
        self.root.after(100, self._poll_q)

    # ── Connect ──────────────────────────────────────────────
    def _toggle(self):
        self._disconnect() if self.ser else self._connect()

    def _connect(self):
        p = self.cb.get()
        if not p: messagebox.showwarning("No Port", "Select a COM port first."); return
        try:
            s = serial.Serial(p, 115200, timeout=1, write_timeout=1)
            s.dtr = False; s.rts = False; time.sleep(2.5); s.reset_input_buffer()
            self.ser = s
        except Exception as e: messagebox.showerror("Error", str(e)); return
        self.btn.config(text="Disconnect")
        self.st.config(text=f"Connected to {p}", foreground="#0a0")
        self.cb.config(state="disabled")
        threading.Thread(target=self._send, daemon=True).start()

    def _disconnect(self):
        if self.ser:
            try: self.ser.close()
            except: pass
            self.ser = None
        self.btn.config(text="Connect")
        self.st.config(text="Disconnected", foreground="#999")
        self.cb.config(state="readonly")

    def _exit(self):
        self._remove_tray()
        if self.ser:
            try: self.ser.close()
            except: pass
        self.root.destroy()

    # ── Send ─────────────────────────────────────────────────
    def _send(self):
        nt = NetT(); h = socket.gethostname()
        try: self.ser.write(f"H:{h}\n".encode())
        except: pass
        while self.ser is not None:
            try:
                c = psutil.cpu_percent(interval=0)
                r = psutil.virtual_memory().percent
                g, v = gpu_stats()
                d, u = nt.get()
                self.ser.write(f"C:{c:.0f} R:{r:.0f} G:{g:.0f} M:{v:.0f}"
                               f" D:{d:.1f} U:{u:.1f}\n".encode())
            except serial.SerialException:
                self.q.put("disconnect"); break
            except: pass
            time.sleep(0.5)

    def run(self):
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.mainloop()

    def _on_close(self):
        if self._tray_ok:
            self.root.withdraw()
        else:
            self._exit()

if __name__ == "__main__":
    gc.collect(); App().run()
