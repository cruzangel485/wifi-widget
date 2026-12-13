#!/usr/bin/env python3
"""Widget de escritorio: dispositivos conectados a la red wifi.

Mismo estilo que `ping_widget.py`: vive en la capa de escritorio
(`_NET_WM_WINDOW_TYPE_DESKTOP`), se ve sobre el fondo de pantalla y queda
**detrás** de las ventanas normales.

Muestra nombre, MAC e IP de cada equipo conectado al wifi y se re-escanea
cada 1 a 3 minutos (ajustable, mínimo 60 s).

Uso:
    python3 wifi_widget.py
    python3 wifi_widget.py --interval 60        # mínimo permitido
    python3 wifi_widget.py --interval 120       # por defecto
    python3 wifi_widget.py --once               # una pasada por consola
    python3 wifi_widget.py --iface wlo1

Controles:
    arrastrar  mover el widget
    clic der.  menú (actualizar ahora, intervalo, salir)
    doble clic cambiar opacidad

Cómo descubre los equipos (sin root, solo stdlib):
    1. Detecta la interfaz wifi en uso y su subred desde `ip`.
    2. Hace un barrido ICMP en paralelo del /24 con `ping`.
    3. Lee la tabla ARP/vecinos (`ip neigh`) → IP + MAC.
    4. Resuelve nombres por DNS inverso (`getent hosts`) y, si existen,
       por mDNS (`avahi-resolve`).
    5. Si no hay nombre usa el fabricante de la MAC (base OUI del sistema).

Dependencias: Python 3.10+ (tkinter), `ip` (iproute2) y `ping` (iputils-ping).
Opcionales: `avahi-resolve` para nombres .local y /usr/share/ieee-data/oui.txt
para el fabricante.
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import math
import shutil
import socket
import subprocess
import threading
import time
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

# ----------------------------------------------------------------- paleta
BG = "#080c11"
CARD = "#0d141d"
GRID = "#18222e"
TXT = "#dfeaf5"
DIM = "#64788d"
OK = "#2ee6a6"
WARN = "#ffc857"
DOWN = "#ff4d5e"
ACCENT = "#3aa0ff"

# ----------------------------------------------------------------- medidas
W = 344
HEADER = 30
ROW = 44
PAD = 14
MAX_ROWS = 18
MIN_INTERVAL = 60
STATE = Path.home() / ".config" / "wifi-widget" / "state.json"
OUI_FILE = Path("/usr/share/ieee-data/oui.txt")

# ----------------------------------------------------------------- utilidades


def mix(c1: str, c2: str, t: float) -> str:
    """Mezcla dos colores hex (t=0 → c1, t=1 → c2)."""
    t = max(0.0, min(1.0, t))
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def clip(text: str, limit: int) -> str:
    """Recorta un texto añadiendo puntos suspensivos."""
    return text if len(text) <= limit else text[:limit - 1] + "…"


def run(cmd: list[str], timeout: float = 4.0) -> str:
    """Ejecuta un comando y devuelve su stdout (vacío si falla)."""
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return proc.stdout
    except (subprocess.TimeoutExpired, OSError):
        return ""


def fmt_countdown(seconds: float) -> str:
    seconds = max(0, int(math.ceil(seconds)))
    return f"{seconds // 60}:{seconds % 60:02d}"


# ----------------------------------------------------------------- red
def is_wireless(iface: str) -> bool:
    return Path(f"/sys/class/net/{iface}/wireless").exists()


def iface_ipv4(iface: str) -> tuple[str, int] | None:
    """IP y prefijo IPv4 de una interfaz."""
    out = run(["ip", "-j", "addr", "show", "dev", iface])
    try:
        data = json.loads(out)
    except (json.JSONDecodeError, TypeError):
        return None
    for entry in data:
        for addr in entry.get("addr_info", []):
            if addr.get("family") == "inet" and addr.get("scope") == "global":
                return addr["local"], int(addr["prefixlen"])
    return None


def pick_wifi_iface(preferred: str | None = None) -> str | None:
    """Interfaz wifi activa: la preferida, la de la ruta por defecto o la primera."""
    if preferred and iface_ipv4(preferred):
        return preferred

    candidates: list[str] = []
    try:
        routes = json.loads(run(["ip", "-j", "route", "show", "default"]))
        candidates = [r["dev"] for r in routes if r.get("dev")]
    except (json.JSONDecodeError, TypeError):
        candidates = []

    for dev in candidates:
        if is_wireless(dev) and iface_ipv4(dev):
            return dev

    base = Path("/sys/class/net")
    if base.exists():
        for dev in sorted(p.name for p in base.iterdir()):
            if is_wireless(dev) and iface_ipv4(dev):
                return dev
    return None


def scan_hosts(ip: str, prefixlen: int) -> list[str]:
    """Lista de IPs a sondear (máx. /24 alrededor de la IP propia)."""
    iface = ipaddress.ip_interface(f"{ip}/{prefixlen}")
    if prefixlen < 24:
        # En redes grandes sondeamos solo nuestro /24 para no tardar minutos.
        octets = ip.split(".")
        net = ipaddress.ip_network(".".join(octets[:3] + ["0"]) + "/24")
    else:
        net = iface.network
    hosts = [str(h) for h in net.hosts()]
    return hosts[:1024]


def ping_sweep(hosts: list[str], timeout: float, progress) -> set[str]:
    """Ping en paralelo para poblar la tabla ARP; devuelve quién respondió."""
    total = len(hosts)
    if not total:
        return set()
    done = 0
    alive: set[str] = set()
    lock = threading.Lock()
    wait = max(1, int(math.ceil(timeout)))

    def one(host: str) -> None:
        nonlocal done
        replied = False
        try:
            proc = subprocess.run(
                ["ping", "-n", "-c", "1", "-W", str(wait), host],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=timeout + 1.0,
            )
            replied = proc.returncode == 0
        except (subprocess.TimeoutExpired, OSError):
            pass
        with lock:
            done += 1
            if replied:
                alive.add(host)
            progress(done / total)

    with ThreadPoolExecutor(max_workers=64) as pool:
        list(pool.map(one, hosts))
    return alive


def read_neighbors(iface: str) -> list[dict]:
    """Entradas ARP con MAC de una interfaz."""
    try:
        data = json.loads(run(["ip", "-j", "neigh", "show", "dev", iface]))
    except (json.JSONDecodeError, TypeError):
        return []

    entries = []
    for item in data:
        mac = item.get("lladdr", "")
        ip = item.get("dst", "")
        state = (item.get("state") or [""])[0].upper()
        if not ip or not mac:
            continue
        if state in ("FAILED", "INCOMPLETE"):
            continue
        if item.get("dev") and item["dev"] != iface:
            continue
        if mac == "ff:ff:ff:ff:ff:ff" or mac.startswith("00:00:00"):
            continue
        try:
            ipaddress.ip_address(ip)
        except ValueError:
            continue
        entries.append({"ip": ip, "mac": mac.lower(), "state": state})
    return entries


def resolve_name(ip: str) -> str | None:
    """Nombre por DNS inverso (y mDNS si está instalado)."""
    out = run(["getent", "hosts", ip], timeout=1.5)
    for line in out.splitlines():
        fields = line.split()
        if len(fields) >= 2 and fields[0] == ip:
            return fields[1]

    if shutil.which("avahi-resolve"):
        out = run(["avahi-resolve", "-a", ip], timeout=1.5)
        fields = out.strip().split("\t")
        if len(fields) >= 2 and fields[1]:
            return fields[1].rstrip(".")
    return None


def resolve_many(ips: list[str]) -> dict[str, str]:
    if not ips:
        return {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        names = list(pool.map(resolve_name, ips))
    return {ip: name for ip, name in zip(ips, names) if name}


_oui_cache: dict[str, str] | None = None
_oui_lock = threading.Lock()


def load_oui() -> dict[str, str]:
    """Carga la base OUI del sistema (prefijo MAC → fabricante)."""
    global _oui_cache
    with _oui_lock:
        if _oui_cache is not None:
            return _oui_cache
        table: dict[str, str] = {}
        try:
            with OUI_FILE.open(encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                    marker = line.find("(hex)")
                    if marker < 0:
                        continue
                    prefix = line[:marker].strip().replace("-", "").upper()
                    vendor = line[marker + 5:].strip()
                    if len(prefix) == 6 and vendor:
                        table[prefix] = vendor
        except OSError:
            pass
        _oui_cache = table
        return table


def vendor_of(mac: str) -> str:
    """Fabricante de la MAC (o aviso de MAC aleatoria)."""
    try:
        first = int(mac[:2], 16)
    except ValueError:
        return ""
    if first & 0x02:
        return "MAC aleatoria"
    vendor = load_oui().get(mac[:8].replace(":", "").upper(), "")
    return vendor


@dataclass
class Device:
    ip: str
    mac: str
    name: str
    vendor: str
    state: str
    is_self: bool = False

    @property
    def fresh(self) -> bool:
        return self.state in ("REACHABLE", "DELAY", "PROBE") or self.is_self


def scan_network(iface: str, timeout: float, progress) -> list[Device]:
    """Barrido completo: devuelve los equipos vistos en la wifi."""
    info = iface_ipv4(iface)
    if not info:
        raise RuntimeError(f"la interfaz {iface} no tiene IPv4")
    own_ip, prefixlen = info

    hosts = scan_hosts(own_ip, prefixlen)
    progress(0.02)
    alive = ping_sweep(hosts, timeout, lambda f: progress(0.05 + 0.75 * f))

    entries = read_neighbors(iface)
    # Descartar entradas viejas de la caché ARP que ya no responden.
    entries = [
        e for e in entries
        if e["ip"] in alive or e["state"] in ("REACHABLE", "DELAY", "PROBE")
    ]
    progress(0.82)

    # Este equipo no aparece en su propia tabla ARP.
    own_mac = ""
    try:
        own_mac = Path(f"/sys/class/net/{iface}/address").read_text().strip().lower()
    except OSError:
        pass
    if own_mac and not any(e["mac"] == own_mac for e in entries):
        entries.append({"ip": own_ip, "mac": own_mac, "state": "REACHABLE"})

    names = resolve_many([e["ip"] for e in entries])
    progress(0.95)

    devices = []
    for entry in entries:
        name = names.get(entry["ip"], "")
        vendor = vendor_of(entry["mac"])
        if not name:
            name = vendor if vendor and vendor != "MAC aleatoria" else "Desconocido"
        devices.append(Device(
            ip=entry["ip"], mac=entry["mac"], name=name,
            vendor="" if name == vendor else vendor,
            state=entry["state"],
            is_self=entry["mac"] == own_mac,
        ))

    devices.sort(key=lambda d: ipaddress.ip_address(d.ip))
    progress(1.0)
    return devices


# ----------------------------------------------------------------- widget
class WifiWidget:
    def __init__(self, root: tk.Tk, iface: str | None, interval: int,
                 timeout: float, opacity: float) -> None:
        self.root = root
        self.iface = iface
        self.interval = max(MIN_INTERVAL, int(interval))
        self.timeout = timeout
        self.opacity = opacity

        self._lock = threading.Lock()
        self._devices: list[Device] = []
        self._scanning = False
        self._progress = 0.0
        self._next_at = 0.0
        self._last_scan_end = 0.0
        self._error = ""
        self._known: set[str] = set()
        self._new_until: dict[str, float] = {}
        self._names: dict[str, str] = {}

        self.drag = (0, 0)
        self._h = HEADER + ROW + 8

        root.overrideredirect(False)
        # capa de escritorio: debajo de las ventanas normales, sobre el fondo
        try:
            root.wm_attributes("-type", "desktop")
        except tk.TclError:
            root.overrideredirect(True)
        root.attributes("-alpha", opacity)
        root.configure(bg=BG)

        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        self.max_rows = max(4, min(MAX_ROWS, (sh - 120 - HEADER) // ROW))
        x, y = self._load_pos()
        if x is None:
            x, y = sw - W - 26, 48
        self.x = max(0, min(x, sw - W))
        self.y = max(0, min(y, sh - self._h - 8))
        root.geometry(f"{W}x{self._h}+{self.x}+{self.y}")

        self.c = tk.Canvas(root, width=W, height=self._h, bg=BG,
                           highlightthickness=0)
        self.c.pack(fill="both", expand=True)

        self.f_mono = "DejaVu Sans Mono"
        self.f_sans = "DejaVu Sans"
        self._bind()

        self._interval_var = tk.IntVar(value=self.interval)
        self.menu = tk.Menu(root, tearoff=0, bg=CARD, fg=TXT,
                            activebackground=ACCENT, activeforeground="#000",
                            bd=0, font=(self.f_sans, 9))
        self.menu.add_command(label="Actualizar ahora", command=self.refresh)
        sub = tk.Menu(self.menu, tearoff=0, bg=CARD, fg=TXT,
                      activebackground=ACCENT, activeforeground="#000",
                      bd=0, font=(self.f_sans, 9))
        for minutes in (1, 1.5, 2, 3, 5):
            sub.add_radiobutton(
                label=f"{minutes:g} min" + (" (mínimo)" if minutes == 1 else ""),
                value=int(minutes * 60), variable=self._interval_var,
                command=lambda v=int(minutes * 60): self.set_interval(v),
            )
        self.menu.add_cascade(label="Intervalo de escaneo", menu=sub)
        self.menu.add_separator()
        self.menu.add_command(label="Salir", command=self.quit)

        self.refresh()
        self.root.after(200, self.tick)

    # ---------------------------------------------------------- controles
    def _bind(self) -> None:
        c = self.c
        c.bind("<ButtonPress-1>", self.press)
        c.bind("<B1-Motion>", self.drag_move)
        c.bind("<ButtonRelease-1>", self.drag_end)
        c.bind("<Button-3>", self.popup)
        c.bind("<Double-Button-1>", self.toggle_alpha)

    def press(self, e) -> None:
        self.drag = (e.x_root - self.root.winfo_x(),
                     e.y_root - self.root.winfo_y())

    def drag_move(self, e) -> None:
        dx, dy = self.drag
        self.x, self.y = e.x_root - dx, e.y_root - dy
        self.root.geometry(f"+{self.x}+{self.y}")

    def drag_end(self, _e) -> None:
        self._save_state()

    def popup(self, e) -> None:
        try:
            self.menu.tk_popup(e.x_root, e.y_root)
        finally:
            self.menu.grab_release()

    def toggle_alpha(self, _e) -> None:
        self.opacity = 0.74 if self.opacity > 0.85 else 0.95
        self.root.attributes("-alpha", self.opacity)
        self._save_state()

    def set_interval(self, seconds: int) -> None:
        seconds = max(MIN_INTERVAL, int(seconds))
        self.interval = seconds
        self._interval_var.set(seconds)
        with self._lock:
            now = time.monotonic()
            last = self._last_scan_end
            candidate = (last + seconds) if last else now
            self._next_at = max(now, candidate) if self._devices else now + 0.1
        self._save_state()

    def refresh(self) -> None:
        with self._lock:
            if self._scanning:
                return
            self._scanning = True
            self._progress = 0.0
            self._error = ""
        threading.Thread(target=self._scan_worker, daemon=True).start()

    def quit(self) -> None:
        self._save_state()
        self.root.destroy()

    # ---------------------------------------------------------- escaneo
    def _set_progress(self, value: float) -> None:
        self._progress = max(0.0, min(1.0, value))

    def _scan_worker(self) -> None:
        try:
            dev = pick_wifi_iface(self.iface)
            if not dev:
                raise RuntimeError("sin interfaz wifi con IP")
            devices = scan_network(dev, self.timeout, self._set_progress)
            if self._names:
                for d in devices:
                    if d.name == "Desconocido":
                        cached = self._names.get(d.mac)
                        if cached:
                            d.name = cached
            now = time.monotonic()
            with self._lock:
                self.iface = dev
                self._devices = devices
                self._scanning = False
                self._progress = 1.0
                self._last_scan_end = now
                self._next_at = now + self.interval
                for d in devices:
                    if d.name and d.name != "Desconocido":
                        self._names[d.mac] = d.name
                fresh = {d.mac for d in devices}
                for mac in fresh - self._known:
                    self._new_until[mac] = now + 90.0
                self._known |= fresh
                self._names = dict(list(self._names.items())[-500:])
        except Exception as exc:  # noqa: BLE001 - el widget nunca debe morir
            now = time.monotonic()
            with self._lock:
                self._error = str(exc)
                self._scanning = False
                self._next_at = now + self.interval
        finally:
            self._save_state()

    # ---------------------------------------------------------- bucle UI
    def tick(self) -> None:
        now = time.monotonic()
        with self._lock:
            idle = not self._scanning
            due = now >= self._next_at
        if idle and due:
            self.refresh()

        self._draw(now)
        self.root.after(200, self.tick)

    def _ensure_height(self, height: int) -> None:
        if height == self._h:
            return
        self._h = height
        self.c.configure(height=height)
        sh = self.root.winfo_screenheight()
        self.y = max(0, min(self.y, sh - height - 8))
        self.root.geometry(f"{W}x{height}+{self.x}+{self.y}")

    def _draw(self, now: float) -> None:
        c = self.c
        c.delete("all")
        with self._lock:
            devices = list(self._devices)
            scanning = self._scanning
            progress = self._progress
            next_at = self._next_at
            iface = self.iface or "—"
            error = self._error

        shown = devices[:self.max_rows]
        extra = max(0, len(devices) - self.max_rows)
        rows = len(shown) if shown else 1
        if extra:
            rows += 1
        height = HEADER + rows * ROW + 8
        self._ensure_height(height)

        c.create_rectangle(0, 0, W, self._h, fill=BG, outline="")
        c.create_rectangle(0, 0, W - 1, self._h - 1, outline="#1b2634")

        # barra superior: azul pulsante al escanear, verde en reposo
        if scanning:
            pulse = 0.5 + 0.5 * math.sin(now * 5.0)
            bar = mix(BG, ACCENT, 0.55 + 0.35 * pulse)
        else:
            bar = mix(BG, OK, 0.7)
        c.create_rectangle(0, 0, W, 2, fill=bar, outline="")

        c.create_text(PAD, HEADER / 2 + 1, text="◉  WIFI", anchor="w",
                      fill=mix(TXT, ACCENT, 0.55),
                      font=(self.f_sans, 7, "bold"))
        c.create_text(PAD + 62, HEADER / 2 + 2, text=iface, anchor="w",
                      fill=mix(DIM, BG, 0.15), font=(self.f_mono, 7))

        if scanning:
            dots = "." * (1 + int(now * 3) % 3)
            right = f"escaneando {progress * 100:.0f}%{dots}"
            right_col = mix(TXT, ACCENT, 0.45)
        elif error:
            right = "sin datos"
            right_col = WARN
        else:
            count = "1 equipo" if len(devices) == 1 else f"{len(devices)} equipos"
            right = f"{count} · {fmt_countdown(next_at - now)}"
            right_col = DIM
        c.create_text(W - PAD, HEADER / 2 + 1, text=right, anchor="e",
                      fill=right_col, font=(self.f_sans, 7, "bold"))

        if not shown:
            msg = clip(error, 40) if error else "Ningún dispositivo detectado"
            sub = "revisa la conexión wifi" if error else "esperando el próximo escaneo"
            c.create_text(W / 2, HEADER + ROW / 2, text=msg, anchor="center",
                          fill=mix(TXT, DIM, 0.35), font=(self.f_sans, 8, "bold"))
            c.create_text(W / 2, HEADER + ROW / 2 + 18, text=sub, anchor="center",
                          fill=DIM, font=(self.f_sans, 7))
            return

        for i, dev in enumerate(shown):
            y = HEADER + i * ROW
            if i:
                c.create_line(PAD, y, W - PAD, y, fill="#141d28")
            self._draw_row(dev, y, now)

        if extra:
            y = HEADER + len(shown) * ROW + ROW / 2
            c.create_text(W / 2, y, text=f"+ {extra} dispositivo"
                          + ("s" if extra > 1 else "") + " más",
                          anchor="center", fill=DIM, font=(self.f_sans, 7))

    def _draw_row(self, dev: Device, y: float, now: float) -> None:
        c = self.c
        is_new = self._new_until.get(dev.mac, 0) > now
        if dev.is_self:
            color = ACCENT
        elif dev.fresh:
            color = OK
        else:
            color = WARN

        pulse = 0.5 + 0.5 * math.sin(now * 4.0)
        r = 3.0 + (0.8 * pulse if is_new else 0.0)
        cy = y + 17
        if is_new:
            c.create_oval(16 - r - 2, cy - r - 2, 16 + r + 2, cy + r + 2,
                          outline=mix(BG, color, 0.35), width=1)
        c.create_oval(16 - r, cy - r, 16 + r, cy + r, fill=color, outline="")

        name = dev.name + (" · tú" if dev.is_self else "")
        c.create_text(28, y + 8, text=clip(name, 30), anchor="nw",
                      fill=mix(TXT, color, 0.18 if dev.is_self or is_new else 0.0),
                      font=(self.f_sans, 9, "bold"))
        c.create_text(W - PAD, y + 8, text=dev.ip, anchor="ne",
                      fill=mix(TXT, ACCENT, 0.30),
                      font=(self.f_mono, 9, "bold"))

        c.create_text(28, y + 27, text=dev.mac, anchor="nw",
                      fill=DIM, font=(self.f_mono, 7))
        note = dev.vendor
        if not dev.fresh:
            note = "hace rato" if not note else note
        if note:
            c.create_text(W - PAD, y + 28, text=clip(note, 24), anchor="ne",
                          fill=mix(DIM, BG, 0.15), font=(self.f_sans, 7))

    # ---------------------------------------------------------- estado
    def _load_pos(self):
        try:
            data = json.loads(STATE.read_text())
            self._names = {str(k): str(v) for k, v in data.get("names", {}).items()}
            self.interval = max(MIN_INTERVAL, int(data.get("interval", self.interval)))
            self.opacity = float(data.get("opacity", self.opacity))
            return int(data["x"]), int(data["y"])
        except Exception:
            return None, None

    def _save_state(self) -> None:
        with self._lock:
            data = {
                "x": self.x,
                "y": self.y,
                "interval": self.interval,
                "opacity": self.opacity,
                "names": self._names,
            }
        try:
            STATE.parent.mkdir(parents=True, exist_ok=True)
            STATE.write_text(json.dumps(data))
        except OSError:
            pass


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Widget de escritorio con los dispositivos de la wifi")
    ap.add_argument("--iface", help="interfaz wifi (por defecto: la activa)")
    ap.add_argument("--interval", type=int, default=120,
                    help=f"segundos entre escaneos (mínimo {MIN_INTERVAL})")
    ap.add_argument("--timeout", type=float, default=1.0,
                    help="segundos de espera por ping")
    ap.add_argument("--opacity", type=float, default=0.95)
    ap.add_argument("--once", action="store_true",
                    help="hacer un solo escaneo y listar por consola")
    args = ap.parse_args()

    interval = max(MIN_INTERVAL, args.interval)
    if interval != args.interval:
        print(f"Aviso: intervalo mínimo {MIN_INTERVAL} s; usando {interval} s.")

    if args.once:
        dev = pick_wifi_iface(args.iface)
        if not dev:
            print("ERROR: no hay interfaz wifi con IPv4")
            return 2
        devices = scan_network(dev, max(0.2, args.timeout), lambda _f: None)
        print(f"Interfaz {dev} — {len(devices)} equipos")
        print(f"{'IP':16} {'MAC':19} {'ESTADO':10} NOMBRE")
        for d in devices:
            print(f"{d.ip:16} {d.mac:19} {d.state:10} {d.name}"
                  + (" (este equipo)" if d.is_self else ""))
        return 0

    root = tk.Tk()
    WifiWidget(root, args.iface, interval, max(0.3, args.timeout),
               max(0.4, min(1.0, args.opacity)))
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
