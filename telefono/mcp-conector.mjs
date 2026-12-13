#!/usr/bin/env node
/**
 * AntiGem · Puente USB para el PC  (MCP)
 *
 * AntiGem arranca este plugin con la app. Su unica mision es mantener al dia
 * el archivo que el programa del PC lee por el cable USB:
 *
 *     /sdcard/antiGem/pc/puente.json   →  { puerto, clave }
 *
 * No abre puertos, no lanza procesos aparte y no necesita Wi-Fi. El agente
 * sigue viviendo en el telefono; el PC solo muestra el chat.
 *
 * Herramientas:
 *   pc_estado       comprueba el puente y el servidor
 *   pc_preparar     escribe/refresca el puente (lo normal al abrir el PC)
 *   pc_diagnostico  informe para resolver problemas
 *   pc_retirar      borra el puente (deja de compartir con el PC)
 *
 * Habla MCP por stdin/stdout (un JSON por linea). Los logs van a
 * mcp-conector.log: stdout queda limpio para el protocolo.
 */

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import {
  VERSION as VERSION_PUENTE,
  RUTA_PUENTE,
  borrarPuente,
  buscarServidor,
  estadoPuente,
  leerPuente,
  prepararPuente,
} from "./puente.mjs";

const VERSION = "3.0.0";
const DIR = path.dirname(fileURLToPath(import.meta.url));
const LOG = path.join(DIR, "mcp-conector.log");

function log(texto) {
  try {
    fs.appendFileSync(LOG, `[${new Date().toISOString()}] ${texto}\n`);
  } catch {}
}

/* ------------------------------------------------------------------ */
/* Herramientas                                                        */
/* ------------------------------------------------------------------ */

const HERRAMIENTAS = [
  {
    name: "pc_estado",
    description:
      "ES: Comprueba si el puente USB esta listo y si el servidor de AntiGem responde. " +
      "Usala cuando el usuario pregunte si el PC puede conectarse o cuando AntiGemPC.exe no encuentra el telefono.",
    inputSchema: { type: "object", properties: {}, additionalProperties: false },
  },
  {
    name: "pc_preparar",
    description:
      "ES: Escribe o refresca el puente que lee AntiGemPC.exe (puerto y clave del servidor). " +
      "Llamala cuando el usuario vaya a abrir el programa del PC, cuando cambie de sesion, o si pc_estado dice que el servidor no responde. " +
      "Es segura: solo escribe un archivo en /sdcard/antiGem/pc/.",
    inputSchema: { type: "object", properties: {}, additionalProperties: false },
  },
  {
    name: "pc_diagnostico",
    description:
      "ES: Informe completo del puente: archivo, clave enmascarada, servidor, procesos y puertos locales. " +
      "Usala cuando el usuario diga que la ventana del PC no conecta y pc_preparar no lo arregla.",
    inputSchema: { type: "object", properties: {}, additionalProperties: false },
  },
  {
    name: "pc_retirar",
    description:
      "ES: Borra el puente para dejar de compartir el acceso con el PC. " +
      "Pide confirmacion al usuario antes de usarla: despues AntiGemPC.exe no podra conectarse hasta llamar a pc_preparar.",
    inputSchema: { type: "object", properties: {}, additionalProperties: false },
  },
];

/* ------------------------------------------------------------------ */
/* Utilidades del informe                                              */
/* ------------------------------------------------------------------ */

function puertosLocales() {
  const puertos = new Set();
  for (const archivo of ["/proc/net/tcp", "/proc/net/tcp6"]) {
    let texto = "";
    try {
      texto = fs.readFileSync(archivo, "utf8");
    } catch {
      continue;
    }
    for (const linea of texto.split("\n").slice(1)) {
      const partes = linea.trim().split(/\s+/);
      if (partes.length < 4 || partes[3] !== "0A") continue;
      const hex = partes[1].split(":").pop();
      const puerto = parseInt(hex, 16);
      if (puerto > 0) puertos.add(puerto);
    }
  }
  return [...puertos].sort((a, b) => a - b);
}

function procesosAntiGem() {
  const lista = [];
  try {
    for (const nombre of fs.readdirSync("/proc")) {
      if (!/^\d+$/.test(nombre)) continue;
      let cmd = "";
      try {
        cmd = fs.readFileSync(`/proc/${nombre}/cmdline`, "utf8").split("\0").join(" ").trim();
      } catch {
        continue;
      }
      if (!cmd) continue;
      if (/opencode|antigem/i.test(cmd)) {
        lista.push(`${nombre}: ${cmd.slice(0, 160)}`);
      }
    }
  } catch {}
  return lista.slice(0, 10);
}

function archivoPuente() {
  try {
    const info = fs.statSync(RUTA_PUENTE);
    return `${RUTA_PUENTE} · ${info.size} bytes · ${info.mtime.toISOString()}`;
  } catch {
    return `${RUTA_PUENTE} · no existe`;
  }
}

async function textoEstado() {
  const estado = await estadoPuente();
  const lineas = [
    "AntiGem · puente USB",
    "",
    `Estado: ${estado.ok ? "LISTO" : "NO LISTO"}`,
    `Servidor responde: ${estado.servidor ? "si" : "no"}`,
    `Puente escrito: ${estado.puente ? "si" : "no"}`,
  ];
  if (estado.puerto) lineas.push(`Puerto: ${estado.puerto}`);
  if (estado.clave_enmascarada) lineas.push(`Clave: ${estado.clave_enmascarada}`);
  if (estado.actualizado) lineas.push(`Actualizado: ${estado.actualizado}`);
  if (estado.ruta) lineas.push(`Archivo: ${estado.ruta}`);
  lineas.push("", estado.mensaje);
  return lineas.join("\n");
}

async function textoPreparar() {
  const r = await prepararPuente();
  const lineas = [`AntiGem · puente USB`, "", r.mensaje];
  if (r.ok) {
    lineas.push("", `Puerto: ${r.puerto}`, `Clave: ${r.clave_enmascarada}`, `Proceso: ${r.pid}`);
    lineas.push("", "Ahora en el PC:");
    lineas.push("  1. Conecta el cable USB y acepta «Permitir depuracion USB».");
    lineas.push("  2. Abre AntiGemPC.exe.");
    lineas.push("  3. Espera a que diga «Conectado».");
  }
  if (r.fallos && r.fallos.length) lineas.push("", "Avisos:", ...r.fallos.map((f) => `  - ${f}`));
  return lineas.join("\n");
}

async function textoDiagnostico() {
  const puente = leerPuente();
  const servidor = await buscarServidor();
  const estado = await estadoPuente();
  const lineas = [
    "AntiGem · diagnostico del puente USB",
    "",
    `Plugin: v${VERSION} · puente v${VERSION_PUENTE}`,
    `Archivo: ${archivoPuente()}`,
    `Servidor responde: ${estado.servidor ? "si" : "no"}`,
  ];
  if (puente) {
    lineas.push(`Puerto del puente: ${puente.puerto}`);
    lineas.push(`Clave del puente: ${String(puente.clave).slice(0, 4)}...`);
  } else {
    lineas.push("Puente: no existe");
  }
  if (servidor) {
    lineas.push(`Servidor encontrado: pid ${servidor.pid} · puerto ${servidor.puerto}`);
    lineas.push(`Comando: ${servidor.comando.slice(0, 180)}`);
  } else {
    lineas.push("Servidor encontrado: no");
  }
  lineas.push("", "Puertos locales escuchando:");
  lineas.push("  " + (puertosLocales().join(", ") || "ninguno"));
  lineas.push("", "Procesos de AntiGem/OpenCode:");
  lineas.push(...(procesosAntiGem().map((p) => "  " + p) || ["  ninguno"]));
  lineas.push(
    "",
    "Si el PC no conecta:",
    "  - Ejecuta pc_preparar y vuelve a abrir AntiGemPC.exe.",
    "  - Comprueba el cable y la autorizacion de depuracion USB.",
    "  - Cierra y vuelve a abrir AntiGem si el servidor no aparece.",
  );
  return lineas.join("\n");
}

async function ejecutar(nombre) {
  if (nombre === "pc_estado") return await textoEstado();
  if (nombre === "pc_preparar") return await textoPreparar();
  if (nombre === "pc_diagnostico") return await textoDiagnostico();
  if (nombre === "pc_retirar") {
    const borrados = borrarPuente();
    return borrados.length
      ? `Puente retirado:\n${borrados.map((r) => "  - " + r).join("\n")}\n\nEl PC ya no podra conectarse hasta llamar a pc_preparar.`
      : "No habia ningun puente que borrar.";
  }
  return `Herramienta desconocida: ${nombre}`;
}

/* ------------------------------------------------------------------ */
/* Protocolo MCP (stdio, un JSON por linea)                            */
/* ------------------------------------------------------------------ */

function responder(mensaje) {
  try {
    process.stdout.write(JSON.stringify(mensaje) + "\n");
  } catch {}
}

async function atender(linea) {
  let peticion;
  try {
    peticion = JSON.parse(linea);
  } catch {
    return;
  }
  if (!peticion || typeof peticion.method !== "string") return;

  const id = peticion.id;
  const params = peticion.params || {};

  if (peticion.method === "initialize") {
    responder({
      jsonrpc: "2.0",
      id,
      result: {
        protocolVersion: params.protocolVersion || "2025-06-18",
        capabilities: { tools: { listChanged: false } },
        serverInfo: { name: "antigem-puente-usb", version: VERSION },
      },
    });
    return;
  }

  if (peticion.method === "notifications/initialized") return;

  if (peticion.method === "ping") {
    if (id !== undefined) responder({ jsonrpc: "2.0", id, result: {} });
    return;
  }

  if (peticion.method === "tools/list") {
    responder({ jsonrpc: "2.0", id, result: { tools: HERRAMIENTAS } });
    return;
  }

  if (peticion.method === "tools/call") {
    try {
      const texto = await ejecutar(params.name, params.arguments || {});
      responder({
        jsonrpc: "2.0",
        id,
        result: { content: [{ type: "text", text: texto }], isError: false },
      });
    } catch (err) {
      responder({
        jsonrpc: "2.0",
        id,
        result: { content: [{ type: "text", text: String(err && err.message ? err.message : err) }], isError: true },
      });
    }
    return;
  }

  if (id !== undefined) {
    responder({
      jsonrpc: "2.0",
      id,
      error: { code: -32601, message: `Metodo no soportado: ${peticion.method}` },
    });
  }
}

let pendiente = "";
process.stdin.setEncoding("utf8");
process.stdin.on("data", (trozo) => {
  pendiente += trozo;
  let corte;
  while ((corte = pendiente.indexOf("\n")) >= 0) {
    const linea = pendiente.slice(0, corte).trim();
    pendiente = pendiente.slice(corte + 1);
    if (linea) atender(linea).catch((err) => log("Error: " + (err && err.message ? err.message : err)));
  }
});
process.stdin.on("end", () => process.exit(0));
process.on("SIGTERM", () => process.exit(0));
process.on("SIGINT", () => process.exit(0));

// Refrescar el puente al arrancar, sin bloquear el handshake MCP.
setTimeout(() => {
  prepararPuente()
    .then((r) => log(`Arranque: ${r.ok ? `puerto ${r.puerto}` : r.mensaje}`))
    .catch((err) => log("Error al preparar: " + (err && err.message ? err.message : err)));
}, 200);
