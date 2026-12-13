/**
 * AntiGem en el PC · puente USB
 *
 * Este worker no puede leer /proc ni lanzar procesos, asi que habla con el
 * pequeno motor HTTP que el MCP del puente mantiene en 127.0.0.1 (puerto
 * anotado como motor_puerto en /sdcard/antiGem/pc/puente.json).
 *
 * Si el motor no esta disponible, hace comprobaciones directas leyendo el
 * puente y llamando a la API del telefono.
 */

const RUTAS_PUENTE = ["/sdcard/antiGem/pc/puente.json", "~/storage/downloads/proyecto/puente.json"];
const PUERTO_MOTOR = 47321;

async function leerTexto(ruta) {
  try {
    return await chrome.antigem.readFile({ path: ruta });
  } catch {
    return null;
  }
}

async function leerPuente() {
  for (const ruta of RUTAS_PUENTE) {
    const texto = await leerTexto(ruta);
    if (!texto) continue;
    try {
      const datos = JSON.parse(texto);
      if (datos && (Number(datos.puerto) > 0 || datos.retirado)) return { ...datos, ruta };
    } catch {}
  }
  return null;
}

function basic(clave) {
  return "Basic " + btoa("opencode:" + clave);
}

async function pedir(url, ms, cabeceras) {
  const control = new AbortController();
  const reloj = setTimeout(() => control.abort(), ms);
  try {
    const r = await fetch(url, { signal: control.signal, cache: "no-store", headers: cabeceras || {} });
    const texto = await r.text();
    return { status: r.status, texto };
  } finally {
    clearTimeout(reloj);
  }
}

async function motor(ruta, ms = 6000) {
  const puente = await leerPuente();
  const puertos = [];
  if (puente && Number(puente.motor_puerto)) puertos.push(Number(puente.motor_puerto));
  for (let i = 0; i < 10; i++) {
    const p = PUERTO_MOTOR + i;
    if (!puertos.includes(p)) puertos.push(p);
  }
  for (const puerto of puertos) {
    try {
      const salud = await pedir("http://127.0.0.1:" + puerto + "/salud", 1200);
      if (salud.status !== 200) continue;
      const r = await pedir("http://127.0.0.1:" + puerto + ruta, ms);
      return { puerto, status: r.status, texto: r.texto };
    } catch {}
  }
  return null;
}

async function apiResponde(puente) {
  if (!puente || !puente.puerto || !puente.clave) return null;
  try {
    const r = await pedir("http://127.0.0.1:" + puente.puerto + "/api/config", 4000, { authorization: basic(puente.clave) });
    return r.status;
  } catch {
    return null;
  }
}

function enmascarar(clave) {
  const t = String(clave || "");
  return t.length > 8 ? t.slice(0, 4) + "..." + t.slice(-4) : "****";
}

function lineasEstado(e) {
  const l = ["AntiGem · puente USB", ""];
  l.push("Estado: " + (e.ok ? "LISTO" : "NO LISTO"));
  l.push("Servidor responde: " + (e.servidor ? "si" : "no"));
  l.push("Puente escrito: " + (e.puente ? "si" : "no"));
  if (e.puerto) l.push("Puerto: " + e.puerto);
  if (e.clave_enmascarada) l.push("Clave: " + e.clave_enmascarada);
  if (e.actualizado) l.push("Actualizado: " + e.actualizado);
  if (e.ruta) l.push("Archivo: " + e.ruta);
  if (e.motor_puerto) l.push("Motor del plugin: puerto " + e.motor_puerto);
  l.push("", e.mensaje || "");
  return l.join("\n");
}

function lineasPreparar(r) {
  const l = ["AntiGem · puente USB", "", r.mensaje || ""];
  if (r.ok) {
    if (r.puerto) l.push("", "Puerto: " + r.puerto);
    if (r.clave_enmascarada) l.push("Clave: " + r.clave_enmascarada);
    if (r.pid) l.push("Proceso: " + r.pid);
    l.push("", "Ahora en el PC:");
    l.push("  1. Conecta el cable USB y acepta «Permitir depuracion USB».");
    l.push("  2. Abre AntiGemPC.exe.");
    l.push("  3. Espera a que diga «Conectado».");
  }
  if (r.fallos && r.fallos.length) l.push("", "Avisos:", ...r.fallos.map((f) => "  - " + f));
  return l.join("\n");
}

async function estado() {
  const m = await motor("/estado", 5000);
  if (m && m.status === 200) {
    try {
      return lineasEstado(JSON.parse(m.texto));
    } catch {}
  }
  const puente = await leerPuente();
  const status = await apiResponde(puente);
  const servidor = status === 200;
  return lineasEstado({
    ok: Boolean(puente) && servidor,
    servidor,
    puente: Boolean(puente),
    puerto: puente && puente.puerto,
    clave_enmascarada: puente && enmascarar(puente.clave),
    actualizado: puente && puente.actualizado,
    ruta: puente && puente.ruta,
    motor_puerto: puente && puente.motor_puerto,
    mensaje: servidor
      ? "El servidor de AntiGem responde. El PC puede conectarse por USB."
      : "No puedo comprobar el servidor. Abre AntiGem y una conversacion, y vuelve a intentarlo.",
  });
}

async function preparar() {
  const m = await motor("/preparar", 15000);
  if (m) {
    try {
      const r = JSON.parse(m.texto);
      return lineasPreparar(r);
    } catch {}
  }
  const puente = await leerPuente();
  const status = await apiResponde(puente);
  if (status === 200) {
    try {
      await chrome.antigem.writeFile({
        path: "/sdcard/antiGem/pc/puente.json",
        data: JSON.stringify({ ...puente, actualizado: new Date().toISOString() }, null, 2) + "\n",
      });
    } catch {}
    return lineasPreparar({
      ok: true,
      mensaje: "El puente ya apuntaba al servidor correcto y el servidor responde.",
      puerto: puente.puerto,
      clave_enmascarada: enmascarar(puente.clave),
      pid: puente.pid,
    });
  }
  return [
    "AntiGem · puente USB",
    "",
    "No pude refrescar el puente automaticamente.",
    "",
    "El motor del plugin no responde. Suele pasar tras reiniciar AntiGem:",
    "  1. Cierra y vuelve a abrir AntiGem en el telefono.",
    "  2. Abre una conversacion (eso inicia el servidor).",
    "  3. Llama otra vez a pc_preparar.",
    "",
    "Si el problema sigue, comprueba en Ajustes que el plugin «AntiGem en el PC» esta activado.",
  ].join("\n");
}

async function diagnostico() {
  const m = await motor("/diagnostico", 10000);
  if (m && m.status === 200) return m.texto;
  const puente = await leerPuente();
  const status = await apiResponde(puente);
  const l = [
    "AntiGem · diagnostico del puente USB",
    "",
    "Motor del plugin: no responde",
  ];
  if (puente) {
    l.push("Archivo: " + puente.ruta);
    l.push("Puerto del puente: " + puente.puerto);
    l.push("Clave del puente: " + enmascarar(puente.clave));
    l.push("Actualizado: " + (puente.actualizado || "desconocido"));
    l.push("Servidor responde: " + (status === 200 ? "si (" + status + ")" : "no" + (status ? " (" + status + ")" : "")));
  } else {
    l.push("Puente: no existe");
    l.push("Servidor responde: no comprobado");
  }
  l.push(
    "",
    "Si el PC no conecta:",
    "  - Cierra y abre AntiGem para reiniciar el motor del plugin.",
    "  - Vuelve a llamar a pc_preparar.",
    "  - Revisa el cable y la autorizacion de depuracion USB.",
  );
  return l.join("\n");
}

async function retirar() {
  const m = await motor("/retirar", 6000);
  if (m) {
    let borrados = [];
    try { borrados = JSON.parse(m.texto).borrados || []; } catch {}
    return borrados.length
      ? "Puente retirado:\n" + borrados.map((r) => "  - " + r).join("\n") + "\n\nEl PC ya no podra conectarse hasta llamar a pc_preparar."
      : "No habia ningun puente que borrar.";
  }
  try {
    await chrome.antigem.writeFile({
      path: "/sdcard/antiGem/pc/puente.json",
      data: JSON.stringify({ version: 3, app: "AntiGem", retirado: true, actualizado: new Date().toISOString() }, null, 2) + "\n",
    });
    return "Puente retirado (marca de retirada escrita). El PC ya no podra conectarse hasta llamar a pc_preparar.";
  } catch (e) {
    return "No pude retirar el puente: " + (e && e.message ? e.message : e);
  }
}

async function manejar(herramienta) {
  if (herramienta === "pc_estado") return estado();
  if (herramienta === "pc_preparar") return preparar();
  if (herramienta === "pc_diagnostico") return diagnostico();
  if (herramienta === "pc_retirar") return retirar();
  return "Herramienta desconocida: " + herramienta;
}

chrome.runtime.onMessage.addListener((mensaje, _remitente, responder) => {
  if (!mensaje || mensaje.type !== "mcp_tool_call") return;
  manejar(mensaje.tool)
    .then((texto) => responder({ content: [{ type: "text", text: texto }], isError: false }))
    .catch((err) => responder({ content: [{ type: "text", text: "Error: " + (err && err.message ? err.message : err) }], isError: true }));
  return true;
});
