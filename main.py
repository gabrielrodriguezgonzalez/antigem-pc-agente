#!/usr/bin/env python3
"""AntiGem en el PC · interfaz por USB.

Muestra en el PC la interfaz de AntiGem que se ejecuta en el teléfono.
El agente, las sesiones, la memoria, las skills y los archivos siguen en el
teléfono; el PC solo abre su interfaz a través del cable USB.

Funcionamiento:

    PC 127.0.0.1:4097  ──adb forward──►  teléfono 127.0.0.1:4097
                                        (conector de AntiGem)

La app busca el conector en el teléfono, crea el reenvío USB con el adb que
lleva dentro, pide la clave una vez y abre la interfaz en una ventana de Edge
(o Chrome) en modo aplicación.

No requiere permisos de administrador.
"""

from __future__ import annotations

import html
import http.client
import json
import os
import queue
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import tkinter as tk
from tkinter import messagebox, ttk

APP = "AntiGem en el PC · USB"
VERSION = "2.0.0"
IS_WINDOWS = os.name == "nt"
CREATE_NO_WINDOW = 0x08000000 if IS_WINDOWS else 0

APPDATA = Path(os.environ.get("APPDATA") or Path.home())
BASE = APPDATA / "AntiGemPC"
CONFIG = BASE / "config.json"
LOG_FILE = BASE / "conexion.log"

# Puertos donde el conector de AntiGem puede estar escuchando en el teléfono.
PUERTOS_CONECTOR = (4097, 4096, 4098, 5000)
COOKIE_CONECTOR = "antigem_pc2"


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------

def ensure_dirs() -> None:
    BASE.mkdir(parents=True, exist_ok=True)


def load_config() -> dict:
    ensure_dirs()
    cfg = {
        "clave": "",
        "puerto_pc": 0,
        "puerto_telefono": 0,
    }
    try:
        if CONFIG.exists():
            data = json.loads(CONFIG.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                cfg.update({k: v for k, v in data.items() if k in cfg})
    except Exception:
        pass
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


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def resource_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", app_dir()))
    return app_dir()


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.25)
        return sock.connect_ex(("127.0.0.1", port)) != 0


def free_port(start: int) -> int:
    for port in range(start, start + 40):
        if port_free(port):
            return port
    raise RuntimeError(f"No hay ningún puerto libre entre {start} y {start + 39}.")


def http_json(url: str, timeout: float = 2.0):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": f"AntiGemPC/{VERSION}"})
        with urllib.request.urlopen(req, timeout=timeout) as response:
            if response.status != 200:
                return None
            return json.loads(response.read().decode("utf-8"))
    except Exception:
        return None


# ---------------------------------------------------------------------------
# adb
# ---------------------------------------------------------------------------

def ensure_adb(log) -> Path:
    exe_name = "adb.exe" if IS_WINDOWS else "adb"
    candidates = [
        resource_dir() / "adb" / exe_name,
        app_dir() / "adb" / exe_name,
        app_dir() / exe_name,
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate

    local = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    found = find_executable(
        ["adb.exe", "adb"],
        [
            local / "Android" / "Sdk" / "platform-tools",
            Path("C:/platform-tools"),
        ],
    )
    if found:
        return found

    raise RuntimeError(
        "No se encontró adb.\n\n"
        "Este ejecutable debería incluirlo. Descárgalo de nuevo desde la Release."
    )


class Adb:
    def __init__(self, exe: Path, log):
        self.exe = str(exe)
        self.log = log

    def run(self, *args, timeout: int = 15):
        return subprocess.run(
            [self.exe, *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )

    def version(self) -> str:
        result = self.run("version", timeout=10)
        text = ((result.stdout or "") + (result.stderr or "")).strip()
        return text.splitlines()[0] if text else "desconocida"

    def devices(self):
        result = self.run("devices", "-l")
        output = (result.stdout or "") + (result.stderr or "")
        ready, unauthorized, models = [], [], {}
        for line in output.splitlines()[1:]:
            parts = line.split()
            if len(parts) < 2:
                continue
            serial, state = parts[0], parts[1]
            model = serial
            for part in parts[2:]:
                if part.startswith("model:"):
                    model = part[6:].replace("_", " ")
            if state == "device":
                ready.append(serial)
                models[serial] = model
            elif state == "unauthorized":
                unauthorized.append(serial)
        return ready, unauthorized, models

    def forward_add(self, serial: str, local: int, remote: int) -> bool:
        result = self.run("-s", serial, "forward", f"tcp:{local}", f"tcp:{remote}")
        return result.returncode == 0

    def forward_remove(self, serial: str, local: int) -> None:
        try:
            self.run("-s", serial, "forward", "--remove", f"tcp:{local}")
        except Exception:
            pass

    def forward_list(self) -> str:
        try:
            result = self.run("forward", "--list")
            return ((result.stdout or "") + (result.stderr or "")).strip()
        except Exception:
            return ""

    def open_antigem(self, serial: str) -> None:
        self.run(
            "-s", serial, "shell",
            "monkey", "-p", "ai.antigem",
            "-c", "android.intent.category.LAUNCHER", "1",
            timeout=20,
        )


# ---------------------------------------------------------------------------
# Página que entra sola con la clave
# ---------------------------------------------------------------------------

def login_page(key: str, connector_port: int) -> str:
    action = html.escape(f"http://127.0.0.1:{connector_port}/__login", quote=True)
    if key:
        clave = html.escape(key, quote=True)
        cuerpo = f"""
        <p>Conectando con AntiGem…</p>
        <form id="entrar" method="post" action="{action}">
          <input type="hidden" name="clave" value="{clave}">
          <input type="hidden" name="destino" value="/">
          <noscript><button type="submit">Entrar</button></noscript>
        </form>
        <script>document.getElementById("entrar").submit();</script>
        """
    else:
        cuerpo = f"""
        <p>Falta la clave de AntiGem.</p>
        <p>Escríbela en la ventana del programa o pulsa aquí:</p>
        <p><a href="http://127.0.0.1:{connector_port}/">Abrir la pantalla de acceso</a></p>
        """
    return f"""<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>AntiGem</title>
  <style>
    body {{ font-family: "Segoe UI", system-ui, sans-serif; background: #101827;
            color: #dbe7ff; display: grid; place-items: center; height: 100vh; margin: 0; }}
    main {{ text-align: center; padding: 32px; }}
    a {{ color: #7cc4ff; }}
    button {{ font-size: 16px; padding: 10px 22px; border-radius: 8px;
              border: 0; background: #2f6fed; color: white; cursor: pointer; }}
  </style>
</head>
<body><main>{cuerpo}</main></body>
</html>"""


class LoginServer:
    """Sirve una página mínima que envía la clave al conector y guarda la cookie."""

    def __init__(self, key_getter, connector_port: int):
        self.key_getter = key_getter
        self.connector_port = connector_port
        self.port = None
        self.httpd = None
        self.thread = None

    def start(self) -> int:
        self.port = free_port(8890)

        server_port = self.port
        connector_port = self.connector_port
        key_getter = self.key_getter

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                ruta = urllib.parse.urlparse(self.path).path
                if ruta not in ("/", "/entrar"):
                    self.send_error(404)
                    return
                page = login_page(key_getter(), connector_port)
                data = page.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", server_port), Handler)
        self.httpd.daemon_threads = True
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        return self.port

    def stop(self) -> None:
        if self.httpd is not None:
            try:
                self.httpd.shutdown()
                self.httpd.server_close()
            except Exception:
                pass
        self.httpd = None
        self.port = None


# ---------------------------------------------------------------------------
# Navegador en modo aplicación
# ---------------------------------------------------------------------------

def browser_command(url: str, profile: Path):
    edge_names = ["msedge.exe", "msedge"]
    chrome_names = ["chrome.exe", "chrome"]

    local = os.environ.get("LOCALAPPDATA") or ""
    pf = os.environ.get("PROGRAMFILES") or "C:/Program Files"
    pf86 = os.environ.get("PROGRAMFILES(X86)") or "C:/Program Files (x86)"

    found = find_executable(
        edge_names,
        [
            Path(pf86) / "Microsoft" / "Edge" / "Application",
            Path(pf) / "Microsoft" / "Edge" / "Application",
            Path(local) / "Microsoft" / "Edge" / "Application",
        ],
    )
    if not found:
        found = find_executable(
            chrome_names,
            [
                Path(pf) / "Google" / "Chrome" / "Application",
                Path(pf86) / "Google" / "Chrome" / "Application",
                Path(local) / "Google" / "Chrome" / "Application",
            ],
        )
    if not found:
        return None

    return [
        str(found),
        f"--app={url}",
        f"--user-data-dir={profile}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-background-mode",
        "--window-size=1280,900",
    ]


# ---------------------------------------------------------------------------
# Interfaz
# ---------------------------------------------------------------------------

class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.cfg = load_config()
        self.q: queue.Queue = queue.Queue()
        self._clave_cache = str(self.cfg.get("clave") or "")
        self.adb = None
        self.serial = None
        self.modelo = ""
        self.local_port = None
        self.phone_port = None
        self.running = False
        self.busy = False
        self.browser_proc = None
        self.browser_external = False
        self.login_server = None
        self._token = 0

        root.title(APP)
        root.geometry("780x700")
        root.minsize(700, 620)

        self._build()
        root.protocol("WM_DELETE_WINDOW", self._on_close)
        root.after(120, self._drain)
        self.log(f"{APP} v{VERSION}")
        self.log(f"Datos: {BASE}")
        self.log("AntiGem y sus archivos siguen en el teléfono; aquí solo se muestra su interfaz.")
        root.after(900, lambda: self.start(quiet=True))

    # -- construcción -------------------------------------------------------

    def _build(self) -> None:
        outer = ttk.Frame(self.root, padding=14)
        outer.pack(fill="both", expand=True)

        ttk.Label(
            outer,
            text="La interfaz de AntiGem, en el PC y por USB",
            font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w")
        ttk.Label(
            outer,
            text="El agente, las sesiones y los archivos se quedan en el teléfono. "
                 "El cable solo lleva la pantalla al PC.",
            foreground="#666666",
        ).pack(anchor="w", pady=(0, 10))

        key_box = ttk.LabelFrame(outer, text="Clave de AntiGem", padding=8)
        key_box.pack(fill="x")
        ttk.Label(key_box, text="8 caracteres (la muestra el conector en el teléfono)").pack(side="left")
        self.key_var = tk.StringVar(value=str(self.cfg.get("clave") or ""))
        self.key_entry = ttk.Entry(key_box, textvariable=self.key_var, width=16, show="•")
        self.key_entry.pack(side="left", padx=(10, 6))
        self.btn_show = ttk.Button(key_box, text="Ver", width=5, command=self._toggle_key)
        self.btn_show.pack(side="left")
        ttk.Button(key_box, text="Guardar", command=self._save_key).pack(side="left", padx=(6, 0))

        actions = ttk.Frame(outer)
        actions.pack(fill="x", pady=10)
        self.btn_start = ttk.Button(actions, text="Conectar", command=self.start)
        self.btn_start.pack(side="left")
        self.btn_open = ttk.Button(actions, text="Abrir AntiGem", command=self.open_ui, state="disabled")
        self.btn_open.pack(side="left", padx=8)
        self.btn_stop = ttk.Button(actions, text="Detener", command=self.stop, state="disabled")
        self.btn_stop.pack(side="left")
        ttk.Button(actions, text="Diagnóstico", command=self.diagnose).pack(side="left", padx=8)
        self.btn_phone = ttk.Button(actions, text="Abrir en el teléfono", command=self.open_on_phone)
        self.btn_phone.pack(side="right")

        status = ttk.LabelFrame(outer, text="Estado", padding=8)
        status.pack(fill="x")
        self.lbl_phone = ttk.Label(status, text="● Teléfono: buscando…", foreground="#b26a00")
        self.lbl_phone.pack(anchor="w")
        self.lbl_usb = ttk.Label(status, text="● Enlace USB: inactivo", foreground="#b00020")
        self.lbl_usb.pack(anchor="w")
        self.lbl_conn = ttk.Label(status, text="● Conector de AntiGem: sin comprobar", foreground="#b00020")
        self.lbl_conn.pack(anchor="w")
        self.lbl_ui = ttk.Label(status, text="● Ventana: cerrada", foreground="#b00020")
        self.lbl_ui.pack(anchor="w")

        address = ttk.LabelFrame(outer, text="Dirección en este PC", padding=8)
        address.pack(fill="x", pady=10)
        self.addr_var = tk.StringVar(value="sin conexión")
        ttk.Entry(address, textvariable=self.addr_var, state="readonly").pack(
            side="left", fill="x", expand=True)
        self.btn_copy = ttk.Button(address, text="Copiar", command=self._copy_address, state="disabled")
        self.btn_copy.pack(side="left", padx=(8, 0))
        self.btn_browser = ttk.Button(address, text="Navegador", command=self._open_in_browser, state="disabled")
        self.btn_browser.pack(side="left", padx=(8, 0))

        help_box = ttk.LabelFrame(outer, text="Cómo se usa", padding=8)
        help_box.pack(fill="x")
        ttk.Label(
            help_box,
            justify="left",
            text="1. Activa la Depuración USB en el teléfono y conecta el cable.\n"
                 "2. Abre AntiGem en el teléfono: su conector arranca solo (o ejecuta «bash iniciar.sh»).\n"
                 "3. Pulsa Conectar y escribe la clave una vez. La ventana de AntiGem se abrirá sola.",
        ).pack(anchor="w")

        log_box = ttk.LabelFrame(outer, text="Registro", padding=6)
        log_box.pack(fill="both", expand=True, pady=(10, 0))
        self.log_text = tk.Text(
            log_box, height=10, wrap="word", state="disabled",
            bg="#0f172a", fg="#dbe7ff", insertbackground="#dbe7ff",
            font=("Consolas", 9),
        )
        scroll = ttk.Scrollbar(log_box, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=scroll.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    # -- hilo seguro --------------------------------------------------------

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
        first = str(message).strip().splitlines()[0] if str(message).strip() else "Error"
        self.log("ERROR: " + first)
        messagebox.showerror(APP, str(message))

    # -- clave y dirección --------------------------------------------------

    def clave(self) -> str:
        return self.key_var.get().strip().upper()

    def _toggle_key(self) -> None:
        oculto = self.key_entry.cget("show") == "•"
        self.key_entry.configure(show="" if oculto else "•")
        self.btn_show.configure(text="Ocultar" if oculto else "Ver")

    def _save_key(self) -> None:
        self._clave_cache = self.clave()
        self.cfg["clave"] = self._clave_cache
        save_config(self.cfg)
        self.log("Clave guardada en este PC." if self.cfg["clave"] else "Clave borrada.")
        if self.running and self.local_port and self.cfg["clave"]:
            threading.Thread(target=self._save_key_worker, daemon=True).start()

    def _save_key_worker(self) -> None:
        if self._check_key(self.local_port, self._clave_cache):
            self.log("La clave es correcta.")
            self.ui(lambda: self._status("conn", "● Conector de AntiGem: listo", "#1b7f3a"))
        else:
            self.log("La clave no es correcta; revísala en el teléfono.")

    def _copy_address(self) -> None:
        if not self.local_port:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(f"http://127.0.0.1:{self.local_port}/")
        self.log("Dirección copiada.")

    def _open_in_browser(self) -> None:
        if not self.local_port:
            return
        url = f"http://127.0.0.1:{self.local_port}/"
        try:
            os.startfile(url)
        except Exception as exc:
            self._show_error(f"No se pudo abrir el navegador:\n{exc}")

    def _check_key(self, local_port: int, key: str) -> bool:
        if not key:
            return False
        body = urllib.parse.urlencode({"clave": key, "destino": "/"})
        conn = None
        try:
            conn = http.client.HTTPConnection("127.0.0.1", local_port, timeout=6)
            conn.request(
                "POST", "/__login", body=body,
                headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Content-Length": str(len(body)),
                },
            )
            resp = conn.getresponse()
            set_cookie = resp.getheader("Set-Cookie") or ""
            resp.read()
            return resp.status in (302, 303) and COOKIE_CONECTOR in set_cookie
        except Exception:
            return False
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    # -- conexión -----------------------------------------------------------

    def start(self, quiet: bool = False) -> None:
        if self.running or self.busy:
            return
        self._clave_cache = self.clave()
        self._token += 1
        self.busy = True
        self.running = True
        self.btn_start.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        self.btn_open.configure(state="disabled")
        self._status("phone", "● Teléfono: buscando…", "#b26a00")
        self._status("usb", "● Enlace USB: preparando…", "#b26a00")
        self._status("conn", "● Conector de AntiGem: buscando…", "#b26a00")
        threading.Thread(target=self._start_worker, args=(quiet,), daemon=True).start()

    def _start_worker(self, quiet: bool) -> None:
        token = self._token
        try:
            adb_exe = ensure_adb(self.log)
            self.adb = Adb(adb_exe, self.log)
            self.log(f"adb: {self.adb.version()}")

            ready, unauthorized, models = self.adb.devices()
            if unauthorized:
                raise RuntimeError(
                    "El teléfono está conectado pero falta autorizar la depuración USB.\n\n"
                    "Mira la pantalla del teléfono y acepta «Permitir depuración USB»."
                )
            if not ready:
                raise RuntimeError(
                    "No hay ningún teléfono conectado por USB.\n\n"
                    "Conecta el cable, activa la Depuración USB y vuelve a pulsar Conectar."
                )

            serial = ready[0]
            self.serial = serial
            self.modelo = models.get(serial, serial)
            self.log(f"Teléfono: {self.modelo}")
            self.ui(lambda: self._status("phone", f"● Teléfono: {self.modelo}", "#1b7f3a"))

            local, phone, health = self._find_connector(serial, token)
            if token != self._token:
                if local:
                    self.adb.forward_remove(serial, local)
                self.ui(lambda: self._set_busy(False))
                return
            if not local:
                raise RuntimeError(
                    "El teléfono está conectado, pero el conector de AntiGem no responde.\n\n"
                    "Abre AntiGem en el teléfono y espera unos segundos (arranca solo).\n"
                    "Si no arranca, en AntiGem → Terminal ejecuta:\n"
                    "    bash iniciar.sh"
                )

            self.local_port = local
            self.phone_port = phone
            self.cfg["puerto_pc"] = local
            self.cfg["puerto_telefono"] = phone
            save_config(self.cfg)

            self.log(f"Enlace USB: PC 127.0.0.1:{local} → teléfono 127.0.0.1:{phone}")
            self.ui(lambda: self._status("usb", "● Enlace USB: activo", "#1b7f3a"))
            self.ui(lambda: self._status(
                "conn",
                "● Conector de AntiGem: activo" if health.get("opencode")
                else "● Conector de AntiGem: activo (OpenCode cerrado)",
                "#1b7f3a" if health.get("opencode") else "#b26a00",
            ))
            self.ui(lambda: self._set_address(f"http://127.0.0.1:{local}/"))

            key = self._clave_cache
            if key:
                if self._check_key(local, key):
                    self.log("Clave correcta.")
                else:
                    self.log("La clave guardada no es correcta; se abrirá la pantalla de acceso.")
            else:
                self.log("No hay clave guardada; se abrirá la pantalla de acceso.")

            if token != self._token:
                self._stop_link()
                self.ui(lambda: self._set_busy(False))
                return

            self.login_server = LoginServer(lambda: self._clave_cache, local)
            ui_port = self.login_server.start()
            self.log(f"Preparada la ventana de entrada en 127.0.0.1:{ui_port}.")

            self.ui(self._open_window)
            self.ui(lambda: self._set_busy(False))
            threading.Thread(target=self._monitor, args=(token,), daemon=True).start()
        except Exception as exc:
            message = str(exc).strip() or exc.__class__.__name__
            self.log(f"ERROR: {message}")
            self.running = False
            self.ui(lambda: self._set_busy(False))
            self.ui(lambda: self._status("conn", "● Conector de AntiGem: sin conexión", "#b00020"))
            self.ui(lambda: self._status("usb", "● Enlace USB: inactivo", "#b00020"))
            self._stop_link()
            if quiet:
                self.log("Pulsa Conectar cuando el teléfono esté listo.")
            else:
                self.ui(lambda: self._show_error(message))

    def _find_connector(self, serial: str, token=None):
        saved = int(self.cfg.get("puerto_telefono") or 0)
        candidates = []
        if saved:
            candidates.append(saved)
        for port in PUERTOS_CONECTOR:
            if port not in candidates:
                candidates.append(port)

        for index, phone in enumerate(candidates):
            if token is not None and token != self._token:
                return None, None, {}
            local = int(self.cfg.get("puerto_pc") or 0) if index == 0 else 0
            if not local or not port_free(local):
                local = free_port(4097)
            if not self.adb.forward_add(serial, local, phone):
                continue
            for _ in range(3):
                health = http_json(f"http://127.0.0.1:{local}/__health", timeout=2)
                if health and health.get("conector"):
                    self.log(f"Conector encontrado en el puerto {phone} del teléfono.")
                    return local, phone, health
                time.sleep(0.4)
            self.adb.forward_remove(serial, local)
        return None, None, {}

    def _monitor(self, token: int) -> None:
        while self.running and token == self._token:
            try:
                if not self.adb:
                    break
                ready, _unauth, models = self.adb.devices()
                if not ready:
                    self.ui(lambda: self._status("phone", "● Teléfono: desconectado", "#b00020"))
                    self.ui(lambda: self._status("usb", "● Enlace USB: inactivo", "#b00020"))
                    self.ui(lambda: self._status("conn", "● Conector de AntiGem: sin conexión", "#b00020"))
                    self.serial = None
                    time.sleep(3)
                    continue
                serial = ready[0]
                if serial != self.serial:
                    self.serial = serial
                    self.modelo = models.get(serial, serial)
                    self.ui(lambda: self._status("phone", f"● Teléfono: {self.modelo}", "#1b7f3a"))
                if not self.browser_external and (
                        not self.browser_proc or self.browser_proc.poll() is not None):
                    self.ui(lambda: self._status("ui", "● Ventana: cerrada", "#b00020"))
                if self.local_port and self.phone_port:
                    health = self._health(self.local_port)
                    if not health:
                        health = self._retry_ports(serial)
                    if health and health.get("conector"):
                        abierto = bool(health.get("opencode"))
                        self.ui(lambda: self._status(
                            "conn",
                            "● Conector de AntiGem: activo" if abierto
                            else "● Conector de AntiGem: activo (OpenCode cerrado)",
                            "#1b7f3a" if abierto else "#b26a00",
                        ))
                        self.ui(lambda: self._status("usb", "● Enlace USB: activo", "#1b7f3a"))
                    else:
                        self.ui(lambda: self._status(
                            "conn", "● Conector de AntiGem: sin respuesta", "#b00020"))
                        self.ui(lambda: self._status("usb", "● Enlace USB: sin reenvío", "#b00020"))
            except Exception as exc:
                self.log(f"Monitor: {exc}")
            time.sleep(3)

    def _health(self, local_port: int):
        return http_json(f"http://127.0.0.1:{local_port}/__health", timeout=2)

    def _retry_ports(self, serial: str):
        """Vuelve a buscar el conector cuando el teléfono se reconecta."""
        candidatos = [self.phone_port] + [p for p in PUERTOS_CONECTOR if p != self.phone_port]
        for phone in candidatos:
            if not phone:
                continue
            self.adb.forward_add(serial, self.local_port, phone)
            health = self._health(self.local_port)
            if health and health.get("conector"):
                if phone != self.phone_port:
                    self.phone_port = phone
                    self.cfg["puerto_telefono"] = phone
                    save_config(self.cfg)
                    self.log(f"Conector reenlazado en el puerto {phone}.")
                return health
        return None

    # -- ventana ------------------------------------------------------------

    def _open_window(self) -> None:
        if not self.local_port:
            return
        key = self._clave_cache
        if key and self.login_server and self.login_server.port:
            url = f"http://127.0.0.1:{self.login_server.port}/entrar"
        else:
            url = f"http://127.0.0.1:{self.local_port}/"
        self._launch_browser(url)

    def _launch_browser(self, url: str) -> None:
        profile = BASE / "navegador"
        profile.mkdir(parents=True, exist_ok=True)
        command = browser_command(url, profile)
        try:
            if command:
                self._close_browser()
                self.browser_proc = subprocess.Popen(
                    command,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=CREATE_NO_WINDOW,
                )
                self.log("Ventana de AntiGem abierta en el PC.")
                self.ui(lambda: self._status("ui", "● Ventana: abierta", "#1b7f3a"))
            else:
                os.startfile(url)
                self.browser_external = True
                self.log("Abierto en el navegador predeterminado (no se encontró Edge ni Chrome).")
                self.ui(lambda: self._status("ui", "● Ventana: abierta en el navegador", "#b26a00"))
        except Exception as exc:
            self.log(f"No se pudo abrir la ventana: {exc}")
            try:
                os.startfile(url)
            except Exception:
                self._show_error(f"No se pudo abrir el navegador:\n{exc}")

    def _close_browser(self) -> None:
        self.browser_external = False
        proc = self.browser_proc
        self.browser_proc = None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    proc.kill()
        except Exception:
            pass

    def open_ui(self) -> None:
        if not self.local_port:
            self._show_error("Primero pulsa Conectar.")
            return
        self.ui(self._open_window)

    def open_on_phone(self) -> None:
        def worker():
            try:
                adb = self.adb
                if adb is None:
                    adb = Adb(ensure_adb(self.log), self.log)
                    self.adb = adb
                ready, unauth, _models = adb.devices()
                if unauth:
                    self.log("Acepta la depuración USB en el teléfono.")
                    return
                if not ready:
                    self.log("No hay teléfono conectado.")
                    return
                adb.open_antigem(ready[0])
                self.log("AntiGem abierto en el teléfono. Espera unos segundos y pulsa Conectar.")
            except Exception as exc:
                self.log(f"No se pudo abrir AntiGem en el teléfono: {exc}")
        threading.Thread(target=worker, daemon=True).start()

    # -- diagnóstico --------------------------------------------------------

    def diagnose(self) -> None:
        threading.Thread(target=self._diagnose_worker, daemon=True).start()

    def _diagnose_worker(self) -> None:
        self.log("── Diagnóstico ──")
        self.log(f"Windows: {sys.getwindowsversion() if IS_WINDOWS else os.uname().sysname}")
        self.log(f"Datos: {BASE}")
        try:
            adb_exe = ensure_adb(self.log)
            adb = Adb(adb_exe, self.log)
            self.log(f"adb: {adb_exe} · {adb.version()}")
            ready, unauth, models = adb.devices()
            self.log("Dispositivos: " + (", ".join(models.get(s, s) for s in ready) or "ninguno"))
            if unauth:
                self.log("Pendientes de autorizar: " + ", ".join(unauth))
            self.log("Reenvíos: " + (adb.forward_list() or "ninguno"))
        except Exception as exc:
            self.log(f"adb: error ({exc})")
        if self.local_port:
            health = http_json(f"http://127.0.0.1:{self.local_port}/__health", timeout=3)
            self.log(f"Conector: {json.dumps(health, ensure_ascii=False) if health else 'sin respuesta'}")
        else:
            self.log("Conector: sin enlace.")
        self.log("Clave guardada: " + ("sí" if self._clave_cache else "no"))
        profile = BASE / "navegador"
        self.log("Ventana: " + ("abierta" if self.browser_proc and self.browser_proc.poll() is None else "cerrada"))
        self.log(f"Perfil del navegador: {profile}")
        self.log("── Fin del diagnóstico ──")

    # -- parada -------------------------------------------------------------

    def stop(self) -> None:
        self.running = False
        self._token += 1
        threading.Thread(target=self._stop_worker, daemon=True).start()

    def _stop_worker(self) -> None:
        self._stop_link()
        self._close_browser()
        self.ui(lambda: self._status("ui", "● Ventana: cerrada", "#b00020"))
        self.ui(lambda: self._status("phone", "● Teléfono: sin conexión", "#b00020"))
        self.ui(lambda: self._status("usb", "● Enlace USB: inactivo", "#b00020"))
        self.ui(lambda: self._status("conn", "● Conector de AntiGem: sin comprobar", "#b00020"))
        self.ui(lambda: self._set_address("sin conexión"))
        self.ui(lambda: self._set_busy(False))
        self.log("Conexión detenida.")

    def _stop_link(self) -> None:
        if self.adb and self.serial and self.local_port:
            self.adb.forward_remove(self.serial, self.local_port)
        if self.login_server is not None:
            self.login_server.stop()
            self.login_server = None
        self.local_port = None
        self.phone_port = None

    def _on_close(self) -> None:
        self.running = False
        try:
            self._stop_link()
        except Exception:
            pass
        try:
            self._close_browser()
        except Exception:
            pass
        self.root.destroy()

    # -- pintado ------------------------------------------------------------

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        if busy:
            self.btn_start.configure(state="disabled")
            self.btn_stop.configure(state="normal")
            return
        self.btn_start.configure(state="disabled" if self.running else "normal")
        self.btn_stop.configure(state="normal" if self.running else "disabled")
        self.btn_open.configure(state="normal" if self.running and self.local_port else "disabled")

    def _set_address(self, text: str) -> None:
        self.addr_var.set(text)
        activo = text.startswith("http")
        self.btn_copy.configure(state="normal" if activo else "disabled")
        self.btn_browser.configure(state="normal" if activo else "disabled")

    def _status(self, which: str, text: str, color: str) -> None:
        label = {
            "phone": self.lbl_phone,
            "usb": self.lbl_usb,
            "conn": self.lbl_conn,
            "ui": self.lbl_ui,
        }[which]
        label.configure(text=text, foreground=color)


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
