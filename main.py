#!/usr/bin/env python3
"""AntiGem en el PC · ventana propia por USB.

El agente, las sesiones, la memoria, las skills y los archivos siguen en el
teléfono. El PC solo muestra una ventana de escritorio con el chat, conectada
al servidor de AntiGem/OpenCode que corre en el teléfono.

Cómo funciona:

    ventana WebView2  ──►  proxy local (inyecta Basic auth)
                                     │
                              adb forward tcp:LOCAL tcp:OPENCODE
                                     │
                          teléfono 127.0.0.1:<puerto OpenCode>

El puerto y la clave del servidor se leen de un pequeño archivo que deja el
plugin de AntiGem en el almacenamiento compartido:

    /sdcard/antiGem/pc/puente.json

No hace falta navegador externo, ni conector HTTP aparte, ni permisos de
administrador.
"""

from __future__ import annotations

import base64
import ctypes
import http.client
import json
import os
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

APP = "AntiGem"
VERSION = "3.1.0"
IS_WINDOWS = os.name == "nt"
CREATE_NO_WINDOW = 0x08000000 if IS_WINDOWS else 0

APPDATA = Path(os.environ.get("APPDATA") or Path.home())
BASE = APPDATA / "AntiGemPC"
CONFIG = BASE / "config.json"
LOG_FILE = BASE / "conexion.log"

PUENTE_REMOTO = "/sdcard/antiGem/pc/puente.json"
UI_PORT_INICIAL = 8890

CFG_DEFECTO = {
    "clave": "",
    "puerto_pc": 0,
    "puerto_telefono": 0,
    "ancho": 1280,
    "alto": 860,
}

_lock = threading.Lock()


# ---------------------------------------------------------------------------
# Registro y configuración
# ---------------------------------------------------------------------------

def ensure_dirs() -> None:
    BASE.mkdir(parents=True, exist_ok=True)


def log(texto: str) -> None:
    try:
        ensure_dirs()
        if LOG_FILE.exists() and LOG_FILE.stat().st_size > 2 * 1024 * 1024:
            LOG_FILE.replace(LOG_FILE.with_suffix(".log.1"))
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {texto}\n")
    except Exception:
        pass


def cargar_config() -> dict:
    ensure_dirs()
    cfg = dict(CFG_DEFECTO)
    try:
        if CONFIG.exists():
            datos = json.loads(CONFIG.read_text(encoding="utf-8"))
            if isinstance(datos, dict):
                for k in cfg:
                    if k in datos:
                        cfg[k] = datos[k]
    except Exception:
        pass
    return cfg


def guardar_config(cfg: dict) -> None:
    try:
        ensure_dirs()
        CONFIG.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        log(f"No se pudo guardar la configuración: {e}")


# ---------------------------------------------------------------------------
# Rutas y utilidades
# ---------------------------------------------------------------------------

def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def resource_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", app_dir()))
    return app_dir()


def ruta_adb() -> Path:
    exe = "adb.exe" if IS_WINDOWS else "adb"
    candidatos = [
        resource_dir() / "adb" / exe,
        app_dir() / "adb" / exe,
        app_dir() / "bin" / "adb" / exe,
    ]
    for c in candidatos:
        if c.exists():
            return c
    raise RuntimeError(
        "No encontré adb dentro del programa.\n\n"
        "Descarga de nuevo AntiGemPC.exe desde la Release."
    )


def puerto_libre(inicio: int) -> int:
    for p in range(inicio, inicio + 60):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.2)
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
    raise RuntimeError("No hay ningún puerto libre.")


# ---------------------------------------------------------------------------
# adb
# ---------------------------------------------------------------------------

class Adb:
    def __init__(self) -> None:
        self.exe = str(ruta_adb())

    def run(self, *args: str, timeout: int = 20) -> subprocess.CompletedProcess:
        return subprocess.run(
            [self.exe, *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )

    def shell(self, comando: str, timeout: int = 20) -> str:
        r = self.run("shell", comando, timeout=timeout)
        return ((r.stdout or "") + (r.stderr or "")).replace("\r", "")

    def version(self) -> str:
        try:
            r = self.run("version", timeout=10)
            texto = ((r.stdout or "") + (r.stderr or "")).strip()
            return texto.splitlines()[0] if texto else "desconocida"
        except Exception:
            return "desconocida"

    def dispositivos(self):
        r = self.run("devices", "-l", timeout=15)
        salida = (r.stdout or "") + (r.stderr or "")
        listos, sin_permiso, modelos = [], [], {}
        for linea in salida.splitlines()[1:]:
            partes = linea.split()
            if len(partes) < 2:
                continue
            serial, estado = partes[0], partes[1]
            modelo = serial
            for p in partes[2:]:
                if p.startswith("model:"):
                    modelo = p[6:].replace("_", " ")
            if estado == "device":
                listos.append(serial)
                modelos[serial] = modelo
            elif estado == "unauthorized":
                sin_permiso.append(serial)
        return listos, sin_permiso, modelos

    def forward(self, serial: str, local: int, remoto: int) -> bool:
        r = self.run("-s", serial, "forward", f"tcp:{local}", f"tcp:{remoto}", timeout=15)
        return r.returncode == 0

    def quitar_forward(self, serial: str, local: int) -> None:
        try:
            self.run("-s", serial, "forward", "--remove", f"tcp:{local}", timeout=10)
        except Exception:
            pass

    def despertar(self, serial: str) -> None:
        try:
            self.run("-s", serial, "shell", "input", "keyevent", "KEYCODE_WAKEUP", timeout=10)
            self.run("-s", serial, "shell", "wm", "dismiss-keyguard", timeout=10)
            self.run("-s", serial, "shell", "svc", "power", "stayon", "usb", timeout=10)
        except Exception:
            pass

    def abrir_antigem(self, serial: str) -> None:
        self.run(
            "-s", serial, "shell",
            "monkey", "-p", "ai.antigem",
            "-c", "android.intent.category.LAUNCHER", "1",
            timeout=20,
        )

    def leer_puente(self, serial: str):
        texto = self.shell(f"cat {PUENTE_REMOTO} 2>/dev/null", timeout=15).strip()
        if not texto.startswith("{"):
            return None
        try:
            datos = json.loads(texto)
        except Exception:
            return None
        try:
            puerto = int(datos.get("puerto") or 0)
        except Exception:
            return None
        clave = str(datos.get("clave") or "")
        if not (0 < puerto < 65536) or not clave:
            return None
        datos["puerto"] = puerto
        return datos

    def puertos_escucha(self, serial: str):
        salida = self.shell("cat /proc/net/tcp /proc/net/tcp6 2>/dev/null", timeout=15)
        puertos = set()
        for linea in salida.splitlines():
            partes = linea.split()
            if len(partes) < 4 or partes[0] == "sl":
                continue
            if partes[3] != "0A":
                continue
            try:
                puerto = int(partes[1].rsplit(":", 1)[1], 16)
            except Exception:
                continue
            if 1024 <= puerto <= 65535:
                puertos.add(puerto)
        return sorted(puertos)


def basic_auth(usuario: str, clave: str) -> str:
    return "Basic " + base64.b64encode(f"{usuario}:{clave}".encode("utf-8")).decode("ascii")


def probar_opencode(adb: Adb, serial: str, puerto_phone: int):
    local = puerto_libre(15000)
    if not adb.forward(serial, local, puerto_phone):
        return False
    try:
        conn = http.client.HTTPConnection("127.0.0.1", local, timeout=2.5)
        conn.request("GET", "/", headers={"User-Agent": f"AntiGemPC/{VERSION}"})
        resp = conn.getresponse()
        if resp.status not in (200, 401):
            return False
        datos = resp.read(4096).decode("utf-8", "replace")
        return "OpenCode" in datos or "opencode" in datos.lower()
    except Exception:
        return False
    finally:
        try:
            conn.close()
        except Exception:
            pass
        adb.quitar_forward(serial, local)


# ---------------------------------------------------------------------------
# Enlace con el teléfono
# ---------------------------------------------------------------------------

class Enlace:
    def __init__(self, cfg: dict) -> None:
        self.cfg = cfg
        self.adb = Adb()
        self.estado = {
            "estado": "iniciando",
            "mensaje": "Buscando el teléfono…",
            "telefono": "",
            "modelo": "",
            "puerto_pc": 0,
            "puerto_telefono": 0,
            "adb": "",
            "actualizado": time.time(),
            "detalle": "",
        }
        self.serial = ""
        self._parar = threading.Event()
        self._lock = threading.Lock()

    def _set(self, estado: str, mensaje: str, **extra) -> None:
        with self._lock:
            self.estado.update({"estado": estado, "mensaje": mensaje, "actualizado": time.time()})
            self.estado.update(extra)

    def snapshot(self) -> dict:
        with self._lock:
            return dict(self.estado)

    def iniciar(self) -> None:
        threading.Thread(target=self._bucle, daemon=True).start()

    def detener(self) -> None:
        self._parar.set()

    def _bucle(self) -> None:
        while not self._parar.is_set():
            try:
                if self.estado["estado"] not in ("conectado", "sin_telefono", "sin_autorizar", "sin_puente", "error"):
                    self.conectar()
                self._vigilar()
            except Exception as e:
                log("Bucle: " + repr(e))
                self._set("error", str(e).strip() or "Error de conexión")
            self._parar.wait(4)

    # -- conexión -----------------------------------------------------------

    def conectar(self) -> None:
        self._set("buscando", "Preparando adb…")
        self.adb.run("start-server", timeout=20)
        version = self.adb.version()
        self._set("buscando", "Buscando el teléfono por USB…", adb=version)

        listos, sin_permiso, modelos = self.adb.dispositivos()
        if sin_permiso:
            self._set(
                "sin_autorizar",
                "El teléfono está conectado, pero falta autorizar la depuración USB.",
                detalle="Mira la pantalla del teléfono y acepta «Permitir depuración USB».",
            )
            return
        if not listos:
            self._set(
                "sin_telefono",
                "No hay ningún teléfono conectado por USB.",
                detalle="Conecta el cable, activa la Depuración USB y pulsa Reintentar.",
            )
            return

        serial = listos[0]
        self.serial = serial
        modelo = modelos.get(serial, serial)
        self._set("buscando", f"Teléfono detectado: {modelo}", telefono=serial, modelo=modelo)
        self.adb.despertar(serial)

        puente = self.adb.leer_puente(serial)
        puerto_phone = 0
        clave = str(self.cfg.get("clave") or "")
        if puente:
            puerto_phone = int(puente["puerto"])
            clave = str(puente.get("clave") or clave)
            if clave and clave != self.cfg.get("clave"):
                self.cfg["clave"] = clave
                guardar_config(self.cfg)
            puerto_phone = puerto_phone or int(self.cfg.get("puerto_telefono") or 0)
        else:
            self._set("buscando", "Buscando el servidor de AntiGem…", telefono=serial, modelo=modelo)
            candidatos = [int(self.cfg.get("puerto_telefono") or 0), 41501, 4097]
            candidatos += [p for p in self.adb.puertos_escucha(serial) if p not in candidatos]
            for p in candidatos:
                if p and probar_opencode(self.adb, serial, p):
                    puerto_phone = p
                    break

        if not puerto_phone:
            self._set(
                "sin_puente",
                "El teléfono está conectado, pero no encontré el servidor de AntiGem.",
                telefono=serial,
                modelo=modelo,
                detalle="Abre AntiGem en el teléfono y espera unos segundos. "
                        "Si sigue igual, en AntiGem ejecuta el plugin «preparar PC».",
            )
            return

        if not clave:
            self._set(
                "sin_puente",
                "Falta la clave del servidor de AntiGem.",
                telefono=serial,
                modelo=modelo,
                puerto_telefono=puerto_phone,
                detalle="Abre AntiGem en el teléfono y ejecuta el plugin «preparar PC». "
                        "También puedes pegarla en Ajustes → Clave del servidor.",
            )
            return

        local = int(self.cfg.get("puerto_pc") or 0)
        if not local or self.estado["estado"] == "conectado":
            local = puerto_libre(UI_PORT_INICIAL + 1)
        if not self.adb.forward(serial, local, puerto_phone):
            self._set("error", "No se pudo crear el enlace USB (adb forward).", telefono=serial, modelo=modelo)
            return

        salud = self._salud(local, clave)
        if salud == "401":
            puente = self.adb.leer_puente(serial)
            if puente and puente.get("clave") and puente["clave"] != clave:
                clave = puente["clave"]
                self.cfg["clave"] = clave
                guardar_config(self.cfg)
                salud = self._salud(local, clave)
        if salud != "ok":
            self.adb.quitar_forward(serial, local)
            self._set(
                "sin_puente",
                "El servidor de AntiGem rechazó la clave." if salud == "401"
                else "El servidor de AntiGem no responde por USB.",
                telefono=serial,
                modelo=modelo,
                puerto_telefono=puerto_phone,
                detalle="Abre AntiGem y ejecuta el plugin «preparar PC» para refrescar el puente.",
            )
            return

        self.cfg.update({"puerto_pc": local, "puerto_telefono": puerto_phone, "clave": clave})
        guardar_config(self.cfg)
        self._set(
            "conectado",
            "Conectado",
            telefono=serial,
            modelo=modelo,
            puerto_pc=local,
            puerto_telefono=puerto_phone,
            detalle="",
        )
        log(f"Conectado: {modelo} · PC {local} → teléfono {puerto_phone}")

    def _salud(self, local: int, clave: str) -> str:
        try:
            conn = http.client.HTTPConnection("127.0.0.1", local, timeout=4)
            conn.request(
                "GET",
                "/api/config",
                headers={"Authorization": basic_auth("opencode", clave), "User-Agent": f"AntiGemPC/{VERSION}"},
            )
            resp = conn.getresponse()
            resp.read(64)
            conn.close()
            if resp.status == 200:
                return "ok"
            if resp.status == 401:
                return "401"
            return f"http{resp.status}"
        except Exception:
            return "sin_respuesta"

    def _vigilar(self) -> None:
        if self.estado["estado"] == "conectado":
            listos, _, _ = self.adb.dispositivos()
            if not listos:
                self._set("sin_telefono", "El teléfono se desconectó.", detalle="Vuelve a conectar el cable.")
                return
            clave = str(self.cfg.get("clave") or "")
            salud = self._salud(int(self.estado["puerto_pc"]), clave)
            if salud == "ok":
                return
            self._set("buscando", "Reconectando…")
            self.conectar()
        elif self.estado["estado"] in ("sin_telefono", "sin_autorizar", "sin_puente", "error"):
            listos, sin_permiso, modelos = self.adb.dispositivos()
            if listos or sin_permiso:
                self.conectar()

    # -- acciones -----------------------------------------------------------

    def reintentar(self) -> None:
        self._set("buscando", "Reintentando…")
        threading.Thread(target=self.conectar, daemon=True).start()

    def abrir_en_telefono(self) -> str:
        try:
            if not self.serial:
                listos, _, _ = self.adb.dispositivos()
                if not listos:
                    return "No hay teléfono conectado."
                self.serial = listos[0]
            self.adb.abrir_antigem(self.serial)
            return "AntiGem abierto en el teléfono."
        except Exception as e:
            return f"No se pudo abrir AntiGem: {e}"

    def reiniciar_enlace(self) -> str:
        try:
            if self.serial and self.estado.get("puerto_pc"):
                self.adb.quitar_forward(self.serial, int(self.estado["puerto_pc"]))
        except Exception:
            pass
        self.cfg["puerto_pc"] = 0
        guardar_config(self.cfg)
        self.reintentar()
        return "Enlace reiniciado."

    def diagnostico(self) -> str:
        lineas = ["AntiGem en el PC · diagnóstico", ""]
        lineas.append(f"Versión: {VERSION} · Windows: {IS_WINDOWS}")
        lineas.append(f"adb: {self.adb.version()}")
        try:
            listos, sin_permiso, modelos = self.adb.dispositivos()
            lineas.append(f"Dispositivos listos: {listos or 'ninguno'}")
            lineas.append(f"Sin autorizar: {sin_permiso or 'ninguno'}")
            if listos:
                lineas.append(f"Modelo: {modelos.get(listos[0], '?')}")
                puente = self.adb.leer_puente(listos[0])
                if puente:
                    lineas.append(f"Puente: puerto {puente['puerto']} · clave {'sí' if puente.get('clave') else 'no'}")
                else:
                    lineas.append("Puente: no encontrado en el teléfono")
                forward = self.adb.run("forward", "--list", timeout=10)
                texto = ((forward.stdout or "") + (forward.stderr or "")).strip()
                lineas.append("Reenvíos adb:")
                lineas.extend("  " + x for x in (texto.splitlines() or ["  (ninguno)"]))
        except Exception as e:
            lineas.append(f"adb: error {e}")
        est = self.snapshot()
        lineas += [
            "",
            f"Estado: {est['estado']} · {est['mensaje']}",
            f"Puerto PC: {est.get('puerto_pc') or '-'} · Puerto teléfono: {est.get('puerto_telefono') or '-'}",
        ]
        if est.get("detalle"):
            lineas.append(f"Detalle: {est['detalle']}")
        lineas += ["", f"Registro: {LOG_FILE}"]
        return "\n".join(lineas)


# ---------------------------------------------------------------------------
# Proxy local (UI + API con autenticación)
# ---------------------------------------------------------------------------

class Proxy(BaseHTTPRequestHandler):
    enlace: Enlace = None
    ui_dir: Path = None
    server_version = f"AntiGemPC/{VERSION}"
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    # -- utilidades ---------------------------------------------------------

    def _json(self, datos, codigo: int = 200) -> None:
        cuerpo = json.dumps(datos, ensure_ascii=False).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(cuerpo)

    def _texto(self, texto: str, codigo: int = 200) -> None:
        cuerpo = texto.encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(cuerpo)

    def _estatico(self, ruta: str) -> None:
        rel = ruta.lstrip("/")
        if rel.startswith("ui/"):
            rel = rel[3:]
        if not rel or rel == "index.html":
            rel = "index.html"
        destino = (self.ui_dir / rel).resolve()
        try:
            if self.ui_dir.resolve() not in destino.parents and destino != self.ui_dir.resolve():
                self._texto("No encontrado", 404)
                return
            if not destino.is_file():
                self._texto("No encontrado", 404)
                return
            tipos = {
                ".html": "text/html; charset=utf-8",
                ".css": "text/css; charset=utf-8",
                ".js": "application/javascript; charset=utf-8",
                ".svg": "image/svg+xml",
                ".png": "image/png",
                ".woff2": "font/woff2",
            }
            cuerpo = destino.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", tipos.get(destino.suffix, "application/octet-stream"))
            self.send_header("Content-Length", str(len(cuerpo)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(cuerpo)
        except Exception as e:
            log(f"Estático: {e}")
            self._texto("Error", 500)

    def _leer_cuerpo(self) -> bytes:
        try:
            largo = int(self.headers.get("Content-Length") or 0)
        except Exception:
            largo = 0
        if largo <= 0:
            return b""
        return self.rfile.read(largo)

    # -- peticiones ---------------------------------------------------------

    def do_GET(self):
        self._atender("GET")

    def do_POST(self):
        self._atender("POST")

    def do_PATCH(self):
        self._atender("PATCH")

    def do_PUT(self):
        self._atender("PUT")

    def do_DELETE(self):
        self._atender("DELETE")

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Allow", "GET, POST, PATCH, PUT, DELETE, OPTIONS")
        self.end_headers()

    def _atender(self, metodo: str) -> None:
        ruta = urllib.parse.urlsplit(self.path).path
        cuerpo = self._leer_cuerpo()

        if ruta == "/__estado":
            self._json(self.enlace.snapshot())
            return
        if ruta == "/__diagnostico":
            self._texto(self.enlace.diagnostico())
            return
        if ruta == "/__conectar":
            self.enlace.reintentar()
            self._json({"ok": True})
            return
        if ruta == "/__reiniciar":
            self._json({"ok": True, "mensaje": self.enlace.reiniciar_enlace()})
            return
        if ruta == "/__abrir-telefono":
            self._json({"ok": True, "mensaje": self.enlace.abrir_en_telefono()})
            return
        if ruta == "/__ajustes":
            try:
                datos = json.loads(cuerpo.decode("utf-8") or "{}")
                clave = str(datos.get("clave") or "").strip()
                if clave:
                    self.enlace.cfg["clave"] = clave
                    guardar_config(self.enlace.cfg)
                log("Ajustes guardados.")
                self.enlace.reintentar()
                self._json({"ok": True})
            except Exception as e:
                self._json({"ok": False, "error": str(e)}, 400)
            return

        # API de OpenCode a través del forward USB.
        if ruta.startswith("/api/"):
            self._proxy(metodo, ruta, cuerpo)
            return

        if metodo == "GET":
            self._estatico(ruta)
            return

        self._texto("No encontrado", 404)

    def _proxy(self, metodo: str, ruta: str, cuerpo: bytes) -> None:
        est = self.enlace.snapshot()
        if est.get("estado") != "conectado" or not est.get("puerto_pc"):
            self._json({"error": "sin_conexion", "mensaje": est.get("mensaje") or "Sin conexión"}, 503)
            return

        clave = str(self.enlace.cfg.get("clave") or "")
        if not clave:
            self._json({"error": "sin_clave", "mensaje": "Falta la clave del servidor."}, 503)
            return

        ruta_completa = self.path if self.path.startswith("/") else "/" + self.path
        cabeceras = {}
        for k, v in self.headers.items():
            if k.lower() in ("host", "authorization", "connection", "content-length", "accept-encoding", "origin", "referer"):
                continue
            cabeceras[k] = v
        cabeceras["Authorization"] = basic_auth("opencode", clave)
        cabeceras["User-Agent"] = f"AntiGemPC/{VERSION}"

        conn = None
        try:
            conn = http.client.HTTPConnection("127.0.0.1", int(est["puerto_pc"]), timeout=300)
            conn.request(metodo, ruta_completa, body=cuerpo if cuerpo else None, headers=cabeceras)
            resp = conn.getresponse()

            if resp.getheader("Content-Type", "").startswith("text/event-stream"):
                self.send_response(resp.status)
                for k, v in resp.getheaders():
                    if k.lower() not in ("connection", "transfer-encoding", "content-length"):
                        self.send_header(k, v)
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                while True:
                    trozo = resp.read1(1024)
                    if not trozo:
                        break
                    self.wfile.write(trozo)
                    self.wfile.flush()
                self.close_connection = True
                return

            datos = resp.read()
            self.send_response(resp.status)
            for k, v in resp.getheaders():
                if k.lower() not in ("connection", "transfer-encoding", "content-length"):
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(datos)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(datos)
        except (ConnectionError, OSError) as e:
            log(f"Proxy: {e}")
            try:
                self._json({"error": "sin_conexion", "mensaje": "Se perdió el enlace con el teléfono."}, 503)
                self.enlace.reintentar()
            except Exception:
                pass
        except Exception as e:
            log("Proxy: " + repr(e))
            try:
                self._json({"error": "proxy", "mensaje": str(e)}, 502)
            except Exception:
                pass
        finally:
            try:
                if conn:
                    conn.close()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Ventana
# ---------------------------------------------------------------------------

def mensaje_windows(titulo: str, texto: str) -> None:
    try:
        ctypes.windll.user32.MessageBoxW(None, texto, titulo, 0x10)
    except Exception:
        print(f"{titulo}\n{texto}")


def abrir_ventana(url: str, cfg: dict) -> None:
    try:
        import webview  # type: ignore
    except Exception as e:
        log("pywebview no disponible: " + repr(e))
        mensaje_windows(
            "AntiGem",
            "Esta compilación no incluye el motor de ventana (pywebview).\n\n"
            "Descarga de nuevo el ejecutable desde la Release.",
        )
        return

    ancho = int(cfg.get("ancho") or 1280)
    alto = int(cfg.get("alto") or 860)
    try:
        webview.create_window(
            APP,
            url,
            width=ancho,
            height=alto,
            min_size=(900, 600),
            text_select=True,
            confirm_close=False,
        )
        webview.start(
            gui="edgechromium",
            debug=False,
            private_mode=False,
            storage_path=str(BASE / "ventana"),
        )
    except Exception as e:
        log("Ventana: " + repr(e))
        mensaje_windows(
            "AntiGem · falta WebView2",
            "Windows no pudo abrir la ventana porque falta el componente WebView2.\n\n"
            "Instálalo una vez con este enlace y vuelve a abrir AntiGem:\n"
            "https://go.microsoft.com/fwlink/p/?LinkId=2124703\n\n"
            f"Detalle: {e}",
        )


# ---------------------------------------------------------------------------
# Arranque
# ---------------------------------------------------------------------------

def main() -> int:
    ensure_dirs()
    cfg = cargar_config()
    log(f"AntiGem PC v{VERSION} · arranque")

    enlace = Enlace(cfg)
    Proxy.enlace = enlace
    Proxy.ui_dir = resource_dir() / "ui"

    puerto_ui = puerto_libre(UI_PORT_INICIAL)
    servidor = ThreadingHTTPServer(("127.0.0.1", puerto_ui), Proxy)
    servidor.daemon_threads = True
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    log(f"Interfaz local en 127.0.0.1:{puerto_ui}")

    enlace.iniciar()
    threading.Thread(target=enlace.conectar, daemon=True).start()

    abrir_ventana(f"http://127.0.0.1:{puerto_ui}/", cfg)
    enlace.detener()
    try:
        if enlace.serial and enlace.estado.get("puerto_pc"):
            enlace.adb.quitar_forward(enlace.serial, int(enlace.estado["puerto_pc"]))
    except Exception:
        pass
    servidor.shutdown()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        error = traceback.format_exc()
        log(error)
        mensaje_windows("AntiGem · error", error)
        sys.exit(1)
