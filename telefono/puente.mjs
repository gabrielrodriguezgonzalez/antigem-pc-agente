#!/usr/bin/env node
/**
 * Puente USB de AntiGem.
 *
 * Deja en el almacenamiento compartido un archivo pequeno con el puerto y la
 * clave del servidor de AntiGem/OpenCode, para que el programa del PC pueda
 * encontrarlo por el cable USB:
 *
 *     /sdcard/antiGem/pc/puente.json
 *
 * Tambien guarda una copia dentro de la carpeta del plugin. Se refresca al
 * arrancar el plugin MCP y cuando el agente llama a pc_preparar.
 */

import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const VERSION = 3;
export const DIR = path.dirname(fileURLToPath(import.meta.url));
export const RUTA_PUENTE = "/sdcard/antiGem/pc/puente.json";
export const RUTA_PUENTE_LOCAL = path.join(DIR, "puente.json");
export const PUERTO_MOTOR_BASE = 47321;

// El plugin de AntiGem (la extension) habla con este proceso por HTTP local.
// El puerto se guarda en el puente para que la extension lo encuentre.
const motor = { puerto: 0 };

export function puertoMotor() {
  return motor.puerto;
}

export function fijarPuertoMotor(puerto) {
  motor.puerto = Number(puerto) || 0;
}

/* ------------------------------------------------------------------ */
/* Procesos y entorno                                                  */
/* ------------------------------------------------------------------ */

function leerTexto(ruta) {
  try {
    return fs.readFileSync(ruta, "utf8");
  } catch {
    return "";
  }
}

function cmdline(pid) {
  return leerTexto(`/proc/${pid}/cmdline`).split("\0").join(" ").trim();
}

function padre(pid) {
  try {
    const stat = leerTexto(`/proc/${pid}/stat`);
    const resto = stat.slice(stat.lastIndexOf(")") + 2).split(" ");
    return Number(resto[1]) || 0;
  } catch {
    return 0;
  }
}

function entorno(pid) {
  const bruto = leerTexto(`/proc/${pid}/environ`);
  const datos = {};
  for (const trozo of bruto.split("\0")) {
    const corte = trozo.indexOf("=");
    if (corte > 0) datos[trozo.slice(0, corte)] = trozo.slice(corte + 1);
  }
  return datos;
}

function puertoDe(argumentos, entornoProceso) {
  for (let i = 0; i < argumentos.length; i++) {
    const a = argumentos[i];
    if (a === "--port" || a === "-p") {
      const n = Number(argumentos[i + 1]);
      if (n > 0 && n < 65536) return n;
    }
    const m = a.match(/^--port=(\d+)$/);
    if (m) return Number(m[1]);
  }
  const env = Number(entornoProceso.OPENCODE_SERVER_PORT || entornoProceso.PORT || 0);
  return env > 0 && env < 65536 ? env : 0;
}

function pidsCandidatos() {
  const vistos = new Set();
  const lista = [];
  const agregar = (pid) => {
    if (!pid || vistos.has(pid)) return;
    vistos.add(pid);
    lista.push(pid);
  };

  let actual = process.pid;
  for (let i = 0; i < 6 && actual > 1; i++) {
    agregar(actual);
    actual = padre(actual);
  }

  try {
    for (const nombre of fs.readdirSync("/proc")) {
      if (!/^\d+$/.test(nombre)) continue;
      const cmd = cmdline(Number(nombre));
      if (cmd.includes("opencode") && cmd.includes("serve")) agregar(Number(nombre));
    }
  } catch {}

  return lista;
}

/* ------------------------------------------------------------------ */
/* Comprobacion del servidor                                           */
/* ------------------------------------------------------------------ */

export function credenciales(clave, usuario = "opencode") {
  return "Basic " + Buffer.from(`${usuario}:${clave}`, "utf8").toString("base64");
}

export function pedir(puerto, ruta, clave, ms = 2500) {
  return new Promise((listo) => {
    let hecho = false;
    const fin = (valor) => {
      if (!hecho) {
        hecho = true;
        listo(valor);
      }
    };
    try {
      const peticion = http.get(
        {
          host: "127.0.0.1",
          port: puerto,
          path: ruta,
          timeout: ms,
          headers: clave
            ? { authorization: credenciales(clave), "user-agent": `AntiGem-Puente/${VERSION}` }
            : { "user-agent": `AntiGem-Puente/${VERSION}` },
        },
        (respuesta) => {
          let datos = "";
          respuesta.setEncoding("utf8");
          respuesta.on("data", (t) => {
            if (datos.length < 200000) datos += t;
          });
          respuesta.on("end", () => fin({ status: respuesta.statusCode, cuerpo: datos }));
        },
      );
      peticion.on("timeout", () => {
        peticion.destroy();
        fin(null);
      });
      peticion.on("error", () => fin(null));
    } catch {
      fin(null);
    }
  });
}

async function comprobar(puerto, clave) {
  const r = await pedir(puerto, "/api/config", clave, 2200);
  if (!r) return false;
  if (r.status === 200) return true;
  if (r.status === 401) {
    // Puede que la clave leida no sea la buena: probar otra vez sin auth
    // solo para distinguir "servidor equivocado" de "clave equivocada".
    return false;
  }
  return false;
}

/* ------------------------------------------------------------------ */
/* Busqueda y escritura                                                */
/* ------------------------------------------------------------------ */

export async function buscarServidor() {
  const vistos = new Set();
  for (const pid of pidsCandidatos()) {
    const cmd = cmdline(pid);
    if (!cmd || vistos.has(cmd)) continue;
    vistos.add(cmd);
    const argumentos = cmd.split(" ");
    const env = entorno(pid);
    const puerto = puertoDe(argumentos, env);
    if (!puerto) continue;

    const claves = [
      env.OPENCODE_SERVER_PASSWORD,
      process.env.OPENCODE_SERVER_PASSWORD,
    ].filter(Boolean);

    for (const clave of claves) {
      if (await comprobar(puerto, clave)) {
        return { pid, puerto, clave, comando: cmd };
      }
    }
  }
  return null;
}

function escribir(ruta, datos) {
  fs.mkdirSync(path.dirname(ruta), { recursive: true });
  fs.writeFileSync(ruta, JSON.stringify(datos, null, 2) + "\n", { encoding: "utf8", mode: 0o600 });
}

export async function prepararPuente() {
  const servidor = await buscarServidor();
  if (!servidor) {
    return {
      ok: false,
      mensaje:
        "No encontre el servidor de AntiGem en el telefono. Abre una conversacion en AntiGem y vuelve a intentarlo.",
    };
  }

  const datos = {
    version: VERSION,
    app: "AntiGem",
    host: "127.0.0.1",
    puerto: servidor.puerto,
    clave: servidor.clave,
    pid: servidor.pid,
    actualizado: new Date().toISOString(),
  };
  if (motor.puerto) datos.motor_puerto = motor.puerto;

  const rutas = [];
  const fallos = [];
  for (const ruta of [RUTA_PUENTE, RUTA_PUENTE_LOCAL]) {
    try {
      escribir(ruta, datos);
      rutas.push(ruta);
    } catch (err) {
      fallos.push(`${ruta}: ${err.message}`);
    }
  }

  return {
    ok: rutas.length > 0,
    mensaje: rutas.length
      ? "Puente listo. Abre AntiGemPC.exe en el PC con el cable conectado."
      : "No se pudo escribir el puente.",
    puerto: servidor.puerto,
    clave_enmascarada: `${servidor.clave.slice(0, 4)}...${servidor.clave.slice(-4)}`,
    pid: servidor.pid,
    motor_puerto: motor.puerto || null,
    rutas,
    fallos,
  };
}

export function leerPuente() {
  for (const ruta of [RUTA_PUENTE, RUTA_PUENTE_LOCAL]) {
    try {
      const datos = JSON.parse(fs.readFileSync(ruta, "utf8"));
      if (datos && Number(datos.puerto) > 0 && datos.clave) return { ...datos, ruta };
    } catch {}
  }
  return null;
}

export async function estadoPuente() {
  const puente = leerPuente();
  if (!puente) {
    return {
      ok: false,
      servidor: false,
      puente: false,
      mensaje: "Todavia no hay puente. Llama a pc_preparar.",
    };
  }
  const vivo = await comprobar(Number(puente.puerto), String(puente.clave));
  return {
    ok: vivo,
    servidor: vivo,
    puente: true,
    puerto: Number(puente.puerto),
    clave_enmascarada: `${String(puente.clave).slice(0, 4)}...${String(puente.clave).slice(-4)}`,
    actualizado: puente.actualizado || null,
    ruta: puente.ruta,
    motor_puerto: Number(puente.motor_puerto) || motor.puerto || null,
    mensaje: vivo
      ? "El servidor de AntiGem responde. El PC puede conectarse por USB."
      : "El puente existe, pero el servidor no responde a esa clave. Llama a pc_preparar para refrescarlo.",
  };
}

export function borrarPuente() {
  const borrados = [];
  for (const ruta of [RUTA_PUENTE, RUTA_PUENTE_LOCAL]) {
    try {
      fs.unlinkSync(ruta);
      borrados.push(ruta);
    } catch {}
  }
  return borrados;
}
