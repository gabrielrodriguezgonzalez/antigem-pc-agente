#!/usr/bin/env python3
"""AntiGem PC · Agente por USB.

Ejecuta OpenCode en el PC y conecta el teléfono por el cable USB con
`adb reverse`. El agente, los modelos y los archivos viven en el PC; el
teléfono solo muestra la interfaz.

La app no necesita permisos de administrador.
"""

from __future__ import annotations

import base64
import json
import os
import queue
import random
import re
import shutil
import socket
import string
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

try:
    import qrcode
except Exception:  # pragma: no cover - el QR es opcional
    qrcode = None

APP = "AntiGem PC · Agente por USB"
VERSION = "1.0.1"
DEFAULT_PORT = 4096
IS_WINDOWS = os.name == "nt"
CREATE_NO_WINDOW = 0x08000000 if IS_WINDOWS else 0

APPDATA = Path(os.environ.get("APPDATA") or Path.home())
BASE = APPDATA / "AntiGemPC"
TOOLS = BASE / "tools"
CONFIG = BASE / "config.json"
LOG_FILE = BASE / "agente.log"

OPENCODE_ZIP = (
    "https://github.com/anomalyco/opencode/releases/latest/download/"
    "opencode-windows-x64.zip"
)
PLATFORM_TOOLS_ZIP = (
    "https://dl.google.com/android/repository/platform-tools-latest-windows.zip"
)


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------


def ensure_dirs() -> None:
    for d in (BASE, TOOLS):
        d.mkdir(parents=True, exist_ok=True)


def load_config() -> dict:
    ensure_dirs()
    cfg = {
        "carpeta": str(Path.home() / "AntiGemProyectos"),
        "puerto": DEFAULT_PORT,
        "clave": "".join(random.choice(string.ascii_letters + string.digits) for _ in range(28)),
    }
    try:
        if CONFIG.exists():
            data = json.loads(CONFIG.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                cfg.update({k: v for k, v in data.items() if k in cfg})
    except Exception:
        pass
    if not cfg.get("clave"):
        cfg["clave"] = "".join(random.choice(string.ascii_letters + string.digits) for _ in range(28))
    return cfg


def save_config(cfg: dict) -> None:
    try:
        ensure_dirs()
        CONFIG.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def find_executable(names, extra_dirs=()):
    for name in names:
        found = shutil.which(name)
        if found:
            return Path(found)
    for folder in extra_dirs:
        if not folder:
            continue
        for name in names:
            candidate = Path(folder) / name
            if candidate.exists():
                return candidate
    return None


def download(url: str, dest: Path, log) -> Path:
    log(f"Descargando {url}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": f"AntiGemPC/{VERSION}"})
    try:
        with urllib.request.urlopen(req, timeout=60) as response, open(dest, "wb") as fh:
            total = int(response.headers.get("Content-Length") or 0)
            done = 0
            last = 0.0
            while True:
                chunk = response.read(262144)
                if not chunk:
                    break
                fh.write(chunk)
                done += len(chunk)
                now = time.time()
                if total and now - last > 2:
                    last = now
                    log(f"  {done * 100 // total}% · {done // 1048576} MB de {total // 1048576} MB")
    except urllib.error.HTTPError as exc:
        _discard(dest)
        raise RuntimeError(
            f"El servidor respondió {exc.code} al descargar:\n{url}\n\n"
            "Comprueba que el PC tiene internet y vuelve a intentarlo."
        ) from None
    except urllib.error.URLError as exc:
        _discard(dest)
        raise RuntimeError(
            f"No se pudo conectar para descargar:\n{url}\n\n"
            f"Motivo: {exc.reason}\n"
            "Revisa la conexión a internet o el firewall del PC."
        ) from None
    except (socket.timeout, TimeoutError):
        _discard(dest)
        raise RuntimeError(
            f"La descarga tardó demasiado y se canceló:\n{url}\n\n"
            "Comprueba la conexión y vuelve a intentarlo."
        ) from None
    except Exception:
        _discard(dest)
        raise
    log("Descarga terminada.")
    return dest


def _discard(path: Path) -> None:
    try:
        path.unlink()
    except Exception:
        pass



def extract_zip(archive: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as zf:
        zf.extractall(dest)


def ensure_opencode(log) -> Path:
    local = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    found = find_executable(
        ["opencode.exe", "opencode"],
        [
            TOOLS / "opencode",
            local / "Programs" / "opencode",
            local / "opencode" / "bin",
            Path.home() / ".opencode" / "bin",
        ],
    )
    if found:
        return found

    log("OpenCode no está en el PC. Se descarga la versión oficial (~130 MB), solo la primera vez.")
    archive = TOOLS / "opencode-windows.zip"
    download(OPENCODE_ZIP, archive, log)
    target = TOOLS / "opencode"
    extract_zip(archive, target)
    try:
        archive.unlink()
    except Exception:
        pass
    for candidate in target.rglob("opencode.exe"):
        log(f"OpenCode instalado en {candidate}")
        return candidate
    raise RuntimeError("No se encontró opencode.exe dentro del paquete descargado.")


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def resource_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", app_dir()))
    return app_dir()


def ensure_adb(log) -> Path:
    exe_name = "adb.exe" if IS_WINDOWS else "adb"
    candidates = [
        resource_dir() / "adb" / exe_name,
        app_dir() / "adb" / exe_name,
        app_dir() / exe_name,
        TOOLS / "platform-tools" / exe_name,
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate

    local = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    found = find_executable(
        ["adb.exe", "adb"],
        [
            TOOLS / "platform-tools",
            local / "Android" / "Sdk" / "platform-tools",
            Path("C:/platform-tools"),
        ],
    )
    if found:
        return found

    log("adb no está en el PC. Se intenta descargar de una fuente alternativa.")
    errors = []
    try:
        return _adb_from_google(log)
    except Exception as exc:
        errors.append(str(exc).strip().splitlines()[0])
    try:
        return _adb_from_scrcpy(log)
    except Exception as exc:
        errors.append(str(exc).strip().splitlines()[0])
    raise RuntimeError(
        "No se pudo obtener adb para el cable USB.\n\n"
        + "\n".join(errors)
        + "\n\nDescarga el ejecutable de nuevo desde la Release: incluye adb dentro."
    )


def _adb_from_google(log) -> Path:
    archive = TOOLS / "platform-tools.zip"
    download(PLATFORM_TOOLS_ZIP, archive, log)
    extract_zip(archive, TOOLS)
    _discard(archive)
    adb = TOOLS / "platform-tools" / ("adb.exe" if IS_WINDOWS else "adb")
    if adb.exists():
        return adb
    raise RuntimeError("El paquete de Google no contenía adb.")


def _adb_from_scrcpy(log) -> Path:
    api = "https://api.github.com/repos/Genymobile/scrcpy/releases/latest"
    req = urllib.request.Request(
        api,
        headers={
            "User-Agent": f"AntiGemPC/{VERSION}",
            "Accept": "application/vnd.github+json",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as response:
        release = json.loads(response.read().decode("utf-8"))
    asset = None
    for item in release.get("assets", []):
        name = str(item.get("name") or "")
        if name.startswith("scrcpy-win64") and name.endswith(".zip"):
            asset = item
            break
    if not asset:
        raise RuntimeError("No se encontró el paquete de scrcpy con adb.")
    log("Descargando adb desde el paquete de scrcpy…")
    archive = TOOLS / "scrcpy.zip"
    download(asset["browser_download_url"], archive, log)
    target = TOOLS / "scrcpy"
    extract_zip(archive, target)
    _discard(archive)
    for adb in target.rglob("adb.exe" if IS_WINDOWS else "adb"):
        log(f"adb instalado en {adb}")
        return adb
    raise RuntimeError("El paquete de scrcpy no contenía adb.")



def free_port(start: int) -> int:
    for port in range(start, start + 40):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.25)
            if sock.connect_ex(("127.0.0.1", port)) != 0:
                return port
    raise RuntimeError(f"No hay ningún puerto libre entre {start} y {start + 39}.")


# ---------------------------------------------------------------------------
# OpenCode
# ---------------------------------------------------------------------------


class Agent:
    def __init__(self, log):
        self.log = log
        self.proc = None
        self.port = None
        self.password = None
        self._lock = threading.Lock()

    def start(self, exe: Path, folder: Path, port: int, password: str) -> None:
        env = os.environ.copy()
        env["OPENCODE_SERVER_PASSWORD"] = password
        env["OPENCODE_DISABLE_AUTOUPDATE"] = "1"
        self.password = password
        self.port = port
        self.proc = subprocess.Popen(
            [str(exe), "serve", "--hostname", "127.0.0.1", "--port", str(port)],
            cwd=str(folder),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=CREATE_NO_WINDOW,
        )
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self) -> None:
        proc = self.proc
        if not proc or not proc.stdout:
            return
        for line in proc.stdout:
            line = line.rstrip()
            if line:
                self.log(f"opencode: {line}")

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def _request(self, method: str, path: str, body=None, timeout: float = 5.0):
        url = f"http://127.0.0.1:{self.port}{path}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        token = base64.b64encode(f"opencode:{self.password}".encode("utf-8")).decode("ascii")
        req.add_header("Authorization", "Basic " + token)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return response.status, response.read()

    def wait_ready(self, timeout: float = 120.0) -> None:
        end = time.time() + timeout
        while time.time() < end:
            if self.proc is not None and self.proc.poll() is not None:
                raise RuntimeError(
                    "El servidor de OpenCode se cerró al arrancar. Revisa el registro."
                )
            try:
                status, _ = self._request("GET", "/api/info", timeout=2)
                if status == 200:
                    return
            except Exception:
                pass
            time.sleep(0.5)
        raise RuntimeError("El servidor de OpenCode no respondió a tiempo.")

    def health(self) -> bool:
        try:
            status, _ = self._request("GET", "/api/info", timeout=2)
            return status == 200
        except Exception:
            return False

    def pair_link(self) -> str:
        _, raw = self._request("POST", "/api/pair", timeout=10)
        code = json.loads(raw.decode("utf-8"))["code"]
        return f"http://127.0.0.1:{self.port}/auth/connect/{code}"

    def stop(self) -> None:
        proc = self.proc
        self.proc = None
        if not proc:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=6)
                except subprocess.TimeoutExpired:
                    proc.kill()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# adb
# ---------------------------------------------------------------------------


class Adb:
    def __init__(self, exe: Path, log):
        self.exe = str(exe)
        self.log = log

    def run(self, *args, timeout: int = 12):
        return subprocess.run(
            [self.exe, *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )

    def devices(self):
        self.run("start-server")
        result = self.run("devices")
        output = (result.stdout or "") + (result.stderr or "")
        ready, unauthorized = [], []
        for line in output.splitlines()[1:]:
            parts = line.split()
            if len(parts) >= 2:
                if parts[1] == "device":
                    ready.append(parts[0])
                elif parts[1] == "unauthorized":
                    unauthorized.append(parts[0])
        return ready, unauthorized

    def reverse_add(self, serial: str, port: int) -> None:
        self.run("-s", serial, "reverse", f"tcp:{port}", f"tcp:{port}")

    def reverse_list(self, serial: str) -> str:
        return self.run("-s", serial, "reverse", "--list").stdout or ""

    def reverse_remove(self, serial: str, port: int) -> None:
        try:
            self.run("-s", serial, "reverse", "--remove", f"tcp:{port}")
        except Exception:
            pass

    def version(self) -> str:
        result = self.run("version", timeout=8)
        return ((result.stdout or "") + (result.stderr or "")).strip().splitlines()[0] if (result.stdout or result.stderr) else "desconocida"


# ---------------------------------------------------------------------------
# Interfaz
# ---------------------------------------------------------------------------


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.cfg = load_config()
        self.q: queue.Queue = queue.Queue()
        self.agent = None
        self.adb = None
        self.serial = None
        self.link = ""
        self.running = False
        self.port = int(self.cfg.get("puerto") or DEFAULT_PORT)

        root.title(APP)
        root.geometry("720x720")
        root.minsize(660, 620)
        try:
            root.iconphoto(False, tk.PhotoImage(width=1, height=1))
        except Exception:
            pass

        self._build()
        root.protocol("WM_DELETE_WINDOW", self._on_close)
        root.after(120, self._drain)
        self.log(f"{APP} v{VERSION}")
        self.log(f"Carpeta de datos: {BASE}")
        self.log("Listo. Elige la carpeta de trabajo y pulsa Iniciar.")

    # -- construcción -------------------------------------------------------

    def _build(self) -> None:
        outer = ttk.Frame(self.root, padding=14)
        outer.pack(fill="both", expand=True)

        title = ttk.Label(outer, text="Agente en el PC · conexión por USB", font=("Segoe UI", 14, "bold"))
        title.pack(anchor="w")
        ttk.Label(
            outer,
            text="OpenCode y los archivos se quedan en el PC. El teléfono abre la interfaz por el cable.",
            foreground="#666666",
        ).pack(anchor="w", pady=(0, 10))

        folder_box = ttk.LabelFrame(outer, text="Carpeta donde se crean los archivos", padding=8)
        folder_box.pack(fill="x")
        self.folder_var = tk.StringVar(value=self.cfg.get("carpeta") or str(Path.home() / "AntiGemProyectos"))
        ttk.Entry(folder_box, textvariable=self.folder_var).pack(side="left", fill="x", expand=True)
        ttk.Button(folder_box, text="Elegir…", command=self._pick_folder).pack(side="left", padx=(8, 0))

        actions = ttk.Frame(outer)
        actions.pack(fill="x", pady=10)
        self.btn_start = ttk.Button(actions, text="Iniciar", command=self.start)
        self.btn_start.pack(side="left")
        self.btn_stop = ttk.Button(actions, text="Detener", command=self.stop, state="disabled")
        self.btn_stop.pack(side="left", padx=8)
        ttk.Button(actions, text="Diagnóstico", command=self.diagnose).pack(side="left")
        ttk.Label(actions, text="Puerto").pack(side="left", padx=(18, 4))
        self.port_var = tk.StringVar(value=str(self.port))
        ttk.Spinbox(actions, from_=1024, to=65535, width=7, textvariable=self.port_var).pack(side="left")

        status = ttk.LabelFrame(outer, text="Estado", padding=8)
        status.pack(fill="x")
        self.lbl_server = ttk.Label(status, text="● Servidor: detenido", foreground="#b00020")
        self.lbl_server.pack(anchor="w")
        self.lbl_phone = ttk.Label(status, text="● Teléfono: sin dispositivo", foreground="#b00020")
        self.lbl_phone.pack(anchor="w")
        self.lbl_usb = ttk.Label(status, text="● Enlace USB: inactivo", foreground="#b00020")
        self.lbl_usb.pack(anchor="w")

        link_box = ttk.LabelFrame(outer, text="Enlace para el teléfono", padding=8)
        link_box.pack(fill="x", pady=10)
        self.link_var = tk.StringVar(value="")
        self.link_entry = ttk.Entry(link_box, textvariable=self.link_var, state="readonly")
        self.link_entry.pack(side="left", fill="x", expand=True)
        self.btn_copy = ttk.Button(link_box, text="Copiar", command=self._copy_link, state="disabled")
        self.btn_copy.pack(side="left", padx=(8, 0))
        self.btn_new = ttk.Button(link_box, text="Nuevo enlace", command=self.new_link, state="disabled")
        self.btn_new.pack(side="left", padx=(8, 0))

        qr_row = ttk.Frame(outer)
        qr_row.pack(fill="x")
        self.qr_canvas = tk.Canvas(qr_row, width=232, height=232, bg="white", highlightthickness=1,
                                   highlightbackground="#cccccc")
        self.qr_canvas.pack(side="left")
        self.qr_hint = ttk.Label(
            qr_row,
            text="Escanea el QR con la cámara del teléfono\no pega el enlace en el navegador.\n\n"
                 "Si no aparece el QR, copia el enlace\ny ábrelo en el teléfono.",
            justify="left",
        )
        self.qr_hint.pack(side="left", padx=14, anchor="n")

        log_box = ttk.LabelFrame(outer, text="Registro", padding=6)
        log_box.pack(fill="both", expand=True)
        self.log_text = tk.Text(log_box, height=10, wrap="word", state="disabled",
                                bg="#0f172a", fg="#dbe7ff", insertbackground="#dbe7ff",
                                font=("Consolas", 9))
        scroll = ttk.Scrollbar(log_box, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=scroll.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        ttk.Label(
            outer,
            text="Requiere Depuración USB activada en el teléfono (una vez). "
                 "Los modelos se ejecutan en el PC.",
            foreground="#666666",
        ).pack(anchor="w", pady=(8, 0))

    # -- helpers de hilo ----------------------------------------------------

    def log(self, text: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        self.q.put(("log", f"[{stamp}] {text}"))
        try:
            LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
            with open(LOG_FILE, "a", encoding="utf-8") as fh:
                fh.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {text}\n")
        except Exception:
            pass

    def ui(self, fn) -> None:
        self.q.put(("call", fn))

    def _drain(self) -> None:
        try:
            while True:
                kind, payload = self.q.get_nowait()
                if kind == "log":
                    self.log_text.configure(state="normal")
                    self.log_text.insert("end", payload + "\n")
                    self.log_text.see("end")
                    self.log_text.configure(state="disabled")
                elif kind == "call":
                    try:
                        payload()
                    except Exception:
                        self._show_error(traceback.format_exc())
        except queue.Empty:
            pass
        self.root.after(120, self._drain)

    def _show_error(self, message: str) -> None:
        self.log("ERROR: " + str(message).strip().splitlines()[0])
        messagebox.showerror(APP, str(message))

    # -- acciones -----------------------------------------------------------

    def _pick_folder(self) -> None:
        chosen = filedialog.askdirectory(initialdir=self.folder_var.get() or str(Path.home()))
        if chosen:
            self.folder_var.set(chosen)

    def _set_busy(self, busy: bool) -> None:
        state = "disabled" if busy else "normal"
        self.btn_start.configure(state=state)
        self.btn_stop.configure(state="normal" if (busy or self.running) else "disabled")

    def _copy_link(self) -> None:
        if not self.link:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(self.link)
        self.log("Enlace copiado al portapapeles.")

    def start(self) -> None:
        if self.running or self.agent:
            return
        folder = Path(self.folder_var.get().strip() or (Path.home() / "AntiGemProyectos"))
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except Exception as exc:
            self._show_error(f"No se pudo crear la carpeta:\n{folder}\n\n{exc}")
            return
        try:
            port = int(self.port_var.get())
        except ValueError:
            self._show_error("El puerto no es un número válido.")
            return
        self.running = True
        self.serial = None
        self._set_busy(True)
        self._status("server", "● Servidor: arrancando…", "#b26a00")
        self._status("phone", "● Teléfono: buscando…", "#b26a00")
        self._status("usb", "● Enlace USB: preparando…", "#b26a00")
        threading.Thread(target=self._start_worker, args=(folder, port), daemon=True).start()

    def _start_worker(self, folder: Path, port_hint: int) -> None:
        try:
            self.cfg["carpeta"] = str(folder)
            self.cfg["puerto"] = port_hint
            save_config(self.cfg)

            exe = ensure_opencode(self.log)
            adb_exe = ensure_adb(self.log)
            self.adb = Adb(adb_exe, self.log)

            port = free_port(port_hint)
            if port != port_hint:
                self.log(f"El puerto {port_hint} estaba ocupado; se usa {port}.")
                self.port = port
                self.ui(lambda: self.port_var.set(str(port)))

            self.log(f"Iniciando OpenCode en {folder} (puerto {port})…")
            self.agent = Agent(self.log)
            self.agent.start(exe, folder, port, self.cfg["clave"])
            self.agent.wait_ready()
            self.log("Servidor listo.")
            self.ui(lambda: self._status("server", "● Servidor: activo", "#1b7f3a"))

            if not self._prepare_link(initial=True):
                return

            self.log("Esperando al teléfono por USB…")
            threading.Thread(target=self._monitor, daemon=True).start()
        except Exception as exc:
            self.running = False
            message = str(exc).strip() or exc.__class__.__name__
            self.log(f"ERROR: {message}")
            self.ui(lambda: self._status("server", "● Servidor: detenido", "#b00020"))
            self.ui(lambda: self._set_busy(False))
            self.ui(lambda: self._show_error(message))
            self._stop_agent()

    def _prepare_link(self, initial: bool = False) -> bool:
        agent = self.agent
        if not agent or not agent.alive():
            return False
        try:
            link = agent.pair_link()
        except Exception as exc:
            self.log(f"No se pudo crear el enlace: {exc}")
            if initial:
                self.ui(lambda: self._show_error(
                    "El servidor arrancó, pero no se pudo crear el enlace de emparejamiento."
                ))
            return False
        self.link = link
        self.log("Enlace de emparejamiento creado.")
        self.ui(lambda: self._show_link(link))
        return True

    def _monitor(self) -> None:
        while self.running:
            try:
                agent = self.agent
                if not agent or not agent.alive():
                    if self.running:
                        self.log("El servidor se cerró. Pulsa Iniciar para reiniciarlo.")
                        self.ui(lambda: self._status("server", "● Servidor: detenido", "#b00020"))
                    break
                if not agent.health():
                    self.log("El servidor no responde; se reintenta…")

                ready, unauthorized = self.adb.devices()
                if ready:
                    serial = ready[0]
                    changed = serial != self.serial
                    self.serial = serial
                    listing = self.adb.reverse_list(serial)
                    if changed or f"tcp:{agent.port}" not in listing:
                        self.adb.reverse_add(serial, agent.port)
                        listing = self.adb.reverse_list(serial)
                        self.log(f"USB enlazado: teléfono {serial} → PC:{agent.port}")
                    if f"tcp:{agent.port}" in listing:
                        self.ui(lambda: self._status("phone", "● Teléfono: conectado", "#1b7f3a"))
                        self.ui(lambda: self._status("usb", "● Enlace USB: activo", "#1b7f3a"))
                    else:
                        self.ui(lambda: self._status("usb", "● Enlace USB: sin reenvío", "#b00020"))
                elif unauthorized:
                    self.ui(lambda: self._status(
                        "phone", "● Teléfono: autoriza la depuración USB", "#b26a00"))
                    self.ui(lambda: self._status("usb", "● Enlace USB: inactivo", "#b00020"))
                else:
                    self.ui(lambda: self._status("phone", "● Teléfono: sin dispositivo", "#b00020"))
                    self.ui(lambda: self._status("usb", "● Enlace USB: inactivo", "#b00020"))
                    self.serial = None
            except Exception as exc:
                self.log(f"Monitor: {exc}")
            time.sleep(3)

    def new_link(self) -> None:
        if not self.agent or not self.agent.alive():
            self._show_error("Primero pulsa Iniciar.")
            return
        threading.Thread(target=self._prepare_link, kwargs={"initial": False}, daemon=True).start()

    def diagnose(self) -> None:
        threading.Thread(target=self._diagnose_worker, daemon=True).start()

    def _diagnose_worker(self) -> None:
        self.log("── Diagnóstico ──")
        self.log(f"Windows: {sys.getwindowsversion() if IS_WINDOWS else os.uname().sysname}")
        self.log(f"Datos: {BASE}")
        self.log(f"Carpeta: {self.folder_var.get()}")
        try:
            exe = find_executable(
                ["opencode.exe", "opencode"],
                [TOOLS / "opencode", Path(os.environ.get("LOCALAPPDATA") or "") / "Programs" / "opencode"],
            )
            if exe:
                out = subprocess.run([str(exe), "--version"], capture_output=True, text=True,
                                     timeout=15, creationflags=CREATE_NO_WINDOW)
                self.log(f"OpenCode: {exe} · {(out.stdout or out.stderr).strip()}")
            else:
                self.log("OpenCode: no instalado todavía (se descarga al Iniciar).")
        except Exception as exc:
            self.log(f"OpenCode: error ({exc})")
        try:
            adb_exe = find_executable(
                ["adb.exe", "adb"],
                [TOOLS / "platform-tools",
                 Path(os.environ.get("LOCALAPPDATA") or "") / "Android" / "Sdk" / "platform-tools"],
            )
            if adb_exe:
                adb = Adb(adb_exe, self.log)
                ready, unauthorized = adb.devices()
                self.log(f"adb: {adb_exe} · {adb.version()}")
                self.log(f"Dispositivos listos: {', '.join(ready) or 'ninguno'}")
                if unauthorized:
                    self.log("Pendientes de autorizar: " + ", ".join(unauthorized))
                if ready:
                    self.log("Reenvíos: " + (adb.reverse_list(ready[0]).strip() or "ninguno"))
            else:
                self.log("adb: no instalado todavía (se descarga al Iniciar).")
        except Exception as exc:
            self.log(f"adb: error ({exc})")
        if self.agent:
            self.log(f"Servidor: {'responde' if self.agent.health() else 'no responde'} en 127.0.0.1:{self.agent.port}")
        else:
            self.log("Servidor: detenido.")
        self.log(f"Enlace: {self.link or 'sin enlace'}")
        self.log("── Fin del diagnóstico ──")

    def stop(self) -> None:
        self.running = False
        self._stop_agent()
        self.link = ""
        self.ui(lambda: self.link_var.set(""))
        self.ui(lambda: self.qr_canvas.delete("all"))
        self.ui(lambda: self.btn_copy.configure(state="disabled"))
        self.ui(lambda: self.btn_new.configure(state="disabled"))
        self.ui(lambda: self._status("server", "● Servidor: detenido", "#b00020"))
        self.ui(lambda: self._status("usb", "● Enlace USB: inactivo", "#b00020"))
        self.ui(lambda: self._status("phone", "● Teléfono: sin dispositivo", "#b00020"))
        self.ui(lambda: self._set_busy(False))

    def _stop_agent(self) -> None:
        if self.adb and self.serial and self.agent:
            self.adb.reverse_remove(self.serial, self.agent.port)
        if self.agent:
            self.agent.stop()
        self.agent = None

    def _on_close(self) -> None:
        self.running = False
        try:
            self._stop_agent()
        except Exception:
            pass
        self.root.destroy()

    # -- pintado ------------------------------------------------------------

    def _status(self, which: str, text: str, color: str) -> None:
        label = {"server": self.lbl_server, "phone": self.lbl_phone, "usb": self.lbl_usb}[which]
        label.configure(text=text, foreground=color)

    def _show_link(self, link: str) -> None:
        self.link_var.set(link)
        self.btn_copy.configure(state="normal")
        self.btn_new.configure(state="normal")
        self._draw_qr(link)

    def _draw_qr(self, link: str) -> None:
        self.qr_canvas.delete("all")
        if qrcode is None:
            return
        try:
            qr = qrcode.QRCode(border=2, box_size=1)
            qr.add_data(link)
            qr.make(fit=True)
            matrix = qr.get_matrix()
            modules = len(matrix)
            px = max(3, 224 // modules)
            size = modules * px
            offset = (232 - size) // 2
            for y, row in enumerate(matrix):
                for x, value in enumerate(row):
                    if value:
                        self.qr_canvas.create_rectangle(
                            offset + x * px, offset + y * px,
                            offset + (x + 1) * px, offset + (y + 1) * px,
                            fill="black", outline="",
                        )
        except Exception as exc:
            self.log(f"No se pudo dibujar el QR: {exc}")


def main() -> None:
    ensure_dirs()
    root = tk.Tk()
    try:
        ttk.Style().theme_use("vista" if IS_WINDOWS else "clam")
    except Exception:
        pass
    app = App(root)

    def excepthook(exc_type, exc, tb):
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        try:
            app.log("ERROR no controlado:\n" + text)
        except Exception:
            pass
        try:
            messagebox.showerror(APP, text)
        except Exception:
            pass

    sys.excepthook = excepthook
    root.mainloop()


if __name__ == "__main__":
    main()
