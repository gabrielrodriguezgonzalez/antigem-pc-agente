/* AntiGem en el PC · interfaz de escritorio
   Habla con el proxy local del ejecutable, que a su vez habla con el
   servidor de AntiGem/OpenCode del teléfono por el cable USB. */
"use strict";

const $ = (sel, raiz = document) => raiz.querySelector(sel);
const $$ = (sel, raiz = document) => [...raiz.querySelectorAll(sel)];

const estadoApp = {
  enlace: null,
  conectado: false,
  yaConectado: false,
  sesiones: [],
  sesion: null,
  mensajes: [],
  modelos: [],
  agentes: [],
  ejecutando: false,
  cargandoMensajes: false,
  pendienteMensajes: null,
  eventos: null,
  temporizadorMensajes: 0,
  temporizadorLista: 0,
  pegado: false,
  editando: null,
  copiar: new Map(),
};

/* ---------------------------------- utilidades --------------------------------- */

function escapar(texto) {
  return String(texto ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function hace(ms) {
  if (!ms) return "";
  const s = Math.max(0, Math.round((Date.now() - ms) / 1000));
  if (s < 60) return "ahora";
  const m = Math.round(s / 60);
  if (m < 60) return `hace ${m} min`;
  const h = Math.round(m / 60);
  if (h < 24) return `hace ${h} h`;
  const d = Math.round(h / 24);
  if (d < 7) return `hace ${d} d`;
  return new Date(ms).toLocaleDateString("es", { day: "numeric", month: "short" });
}

function hora(ms) {
  if (!ms) return "";
  return new Date(ms).toLocaleTimeString("es", { hour: "2-digit", minute: "2-digit" });
}

function aviso(texto, tipo = "") {
  const caja = $("#avisos");
  const el = document.createElement("div");
  el.className = "toast" + (tipo ? " " + tipo : "");
  el.textContent = texto;
  caja.appendChild(el);
  setTimeout(() => {
    el.style.opacity = "0";
    el.style.transition = "opacity .25s";
    setTimeout(() => el.remove(), 300);
  }, tipo === "error" ? 7000 : 3800);
}

async function copiarTexto(texto) {
  const limpio = String(texto ?? "");
  if (!limpio) { aviso("No hay texto que copiar."); return; }
  try {
    await navigator.clipboard.writeText(limpio);
    aviso("Copiado al portapapeles.");
    return;
  } catch {}
  const area = document.createElement("textarea");
  area.value = limpio;
  area.setAttribute("readonly", "");
  area.style.position = "fixed";
  area.style.top = "-1000px";
  area.style.opacity = "0";
  document.body.appendChild(area);
  area.select();
  try {
    document.execCommand("copy");
    aviso("Copiado al portapapeles.");
  } catch {
    aviso("No se pudo copiar.", "error");
  } finally {
    area.remove();
  }
}

async function api(ruta, opciones = {}) {
  const resp = await fetch(ruta, {
    ...opciones,
    headers: { "content-type": "application/json", ...(opciones.headers || {}) },
  });
  const tipo = resp.headers.get("content-type") || "";
  const cuerpo = tipo.includes("application/json") ? await resp.json().catch(() => null) : await resp.text();
  if (!resp.ok) {
    const mensaje = (cuerpo && cuerpo.mensaje) || (cuerpo && cuerpo.message) || (typeof cuerpo === "string" && cuerpo) || `Error ${resp.status}`;
    const err = new Error(mensaje);
    err.codigo = cuerpo && cuerpo.error;
    err.status = resp.status;
    throw err;
  }
  return cuerpo;
}

/* ----------------------------------- markdown ---------------------------------- */

function enLinea(texto) {
  const guardados = [];
  const guardar = (html) => {
    guardados.push(html);
    return `\u0000${guardados.length - 1}\u0000`;
  };
  let t = texto;
  t = t.replace(/`([^`\n]+)`/g, (_, c) => guardar(`<code>${c}</code>`));
  t = t.replace(/\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/g, (_, txt, url) =>
    guardar(`<a href="${url}" target="_blank" rel="noreferrer">${txt}</a>`));
  t = t.replace(/(^|[\s(])(https?:\/\/[^\s<)]+)/g, (_, pre, url) =>
    pre + guardar(`<a href="${url}" target="_blank" rel="noreferrer">${url}</a>`));
  t = t.replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
  t = t.replace(/__([^_\n]+)__/g, "<strong>$1</strong>");
  t = t.replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>");
  t = t.replace(/~~([^~\n]+)~~/g, "<del>$1</del>");
  t = t.replace(/\u0000(\d+)\u0000/g, (_, i) => guardados[Number(i)]);
  return t;
}

function markdown(bruto) {
  const bloques = [];
  const guardarBloque = (html) => {
    bloques.push(html);
    return `\u0000B${bloques.length - 1}\u0000`;
  };

  let texto = String(bruto ?? "").replace(/\r\n?/g, "\n");
  texto = texto.replace(/```([^\n`]*)\n([\s\S]*?)(?:```|$)/g, (_, idioma, codigo) =>
    guardarBloque(`<div class="bloque-codigo"><button type="button" class="copiar-codigo" title="Copiar código">Copiar</button><pre><code data-lang="${escapar(idioma.trim())}">${escapar(codigo.replace(/\n$/, ""))}</code></pre></div>`));

  const lineas = escapar(texto).split("\n");
  const salida = [];
  let parrafo = [];
  let lista = null;
  let cita = [];

  const cerrarParrafo = () => {
    if (parrafo.length) {
      salida.push(`<p>${enLinea(parrafo.join("\n")).replace(/\n/g, "<br>")}</p>`);
      parrafo = [];
    }
  };
  const cerrarLista = () => {
    if (lista) {
      salida.push(`<${lista.tipo}>${lista.items.map((i) => `<li>${enLinea(i)}</li>`).join("")}</${lista.tipo}>`);
      lista = null;
    }
  };
  const cerrarCita = () => {
    if (cita.length) {
      salida.push(`<blockquote>${enLinea(cita.join(" "))}</blockquote>`);
      cita = [];
    }
  };
  const cerrarTodo = () => { cerrarParrafo(); cerrarLista(); cerrarCita(); };

  for (let i = 0; i < lineas.length; i++) {
    const linea = lineas[i];
    const limpia = linea.trim();
    if (!limpia) { cerrarTodo(); continue; }

    if (/^\u0000B\d+\u0000$/.test(limpia)) { cerrarTodo(); salida.push(limpia); continue; }

    const titulo = linea.match(/^(#{1,6})\s+(.*)$/);
    if (titulo) { cerrarTodo(); salida.push(`<h${titulo[1].length}>${enLinea(titulo[2])}</h${titulo[1].length}>`); continue; }

    if (/^([-*_])\1{2,}$/.test(limpia)) { cerrarTodo(); salida.push("<hr>"); continue; }

    // tabla sencilla
    if (limpia.includes("|") && i + 1 < lineas.length && /^\s*\|?[\s:|-]+\|[\s:|-]*$/.test(lineas[i + 1])) {
      cerrarTodo();
      const celdas = (l) => l.replace(/^\s*\|/, "").replace(/\|\s*$/, "").split("|").map((c) => c.trim());
      const cabecera = celdas(linea);
      const filas = [];
      i += 2;
      while (i < lineas.length && lineas[i].includes("|") && lineas[i].trim()) {
        filas.push(celdas(lineas[i]));
        i++;
      }
      i--;
      salida.push(`<table><thead><tr>${cabecera.map((c) => `<th>${enLinea(c)}</th>`).join("")}</tr></thead><tbody>${filas
        .map((f) => `<tr>${f.map((c) => `<td>${enLinea(c)}</td>`).join("")}</tr>`).join("")}</tbody></table>`);
      continue;
    }

    const citaLinea = linea.match(/^\s*&gt;\s?(.*)$/);
    if (citaLinea) { cerrarParrafo(); cerrarLista(); cita.push(citaLinea[1]); continue; }
    cerrarCita();

    const punto = linea.match(/^\s*[-*+]\s+(.*)$/);
    if (punto) {
      cerrarParrafo();
      if (!lista || lista.tipo !== "ul") { cerrarLista(); lista = { tipo: "ul", items: [] }; }
      lista.items.push(punto[1]);
      continue;
    }
    const numero = linea.match(/^\s*\d+[.)]\s+(.*)$/);
    if (numero) {
      cerrarParrafo();
      if (!lista || lista.tipo !== "ol") { cerrarLista(); lista = { tipo: "ol", items: [] }; }
      lista.items.push(numero[1]);
      continue;
    }
    cerrarLista();
    parrafo.push(linea);
  }
  cerrarTodo();

  return salida.join("\n").replace(/\u0000B(\d+)\u0000/g, (_, i) => bloques[Number(i)]);
}

/* ----------------------------------- estado ----------------------------------- */

function pintarEstado(est) {
  estadoApp.enlace = est;
  const conectado = est.estado === "conectado";
  const punto = $("#punto-estado");
  punto.className = "estado-punto " + (conectado ? "ok" : ["sin_telefono", "sin_autorizar", "sin_puente", "error"].includes(est.estado) ? "mal" : "");

  $("#pie-titulo").textContent = conectado ? (est.modelo || "Teléfono conectado") : (est.mensaje || "Sin conexión");
  $("#pie-detalle").textContent = conectado
    ? `USB · puerto ${est.puerto_pc} → ${est.puerto_telefono}`
    : (est.detalle || "Conecta el cable USB");

  $("#comp-estado").textContent = conectado ? "Conectado por USB" : (est.mensaje || "Sin conexión");
  $("#cab-sub").textContent = conectado ? (est.modelo ? `${est.modelo} · por USB` : "Conectado por USB") : (est.mensaje || "");

  const capa = $("#capa-conexion");
  if (conectado) {
    capa.classList.add("oculto");
    $("#aviso-conexion")?.remove();
    if (!estadoApp.yaConectado || !estadoApp.conectado) {
      estadoApp.yaConectado = true;
      estadoApp.conectado = true;
      alConectar();
    }
    estadoApp.conectado = true;
  } else {
    if (estadoApp.conectado) {
      estadoApp.conectado = false;
      cerrarEventos();
      estadoApp.ejecutando = false;
      actualizarCompositor();
      if (estadoApp.yaConectado) mostrarAvisoConexion(est);
    }
    if (!estadoApp.yaConectado) {
      capa.classList.remove("oculto");
      $("#spin").className = "spinner" + (est.estado === "buscando" || est.estado === "iniciando" ? "" : " quieto");
      $("#conexion-titulo").textContent = est.mensaje || "Buscando el teléfono…";
      $("#conexion-texto").textContent = est.detalle || "Conecta el cable USB y activa la Depuración USB.";
    }
  }
}

function mostrarAvisoConexion(est) {
  if ($("#aviso-conexion")) return;
  const barra = document.createElement("div");
  barra.id = "aviso-conexion";
  barra.className = "aviso-conexion";
  barra.textContent = `Sin conexión con el teléfono: ${est.mensaje || "revisa el cable"}. Reintentando…`;
  $(".principal").insertBefore(barra, $(".chat"));
}

async function consultarEstado() {
  try {
    const est = await api("/__estado");
    pintarEstado(est);
  } catch (e) {
    if (!estadoApp.yaConectado) {
      $("#conexion-titulo").textContent = "El programa no responde";
      $("#conexion-texto").textContent = "Cierra AntiGem y vuelve a abrirlo.";
    }
  }
}

function alConectar() {
  cargarCatalogo();
  cargarSesiones(true);
  abrirEventos();
}

/* ---------------------------------- catálogo ---------------------------------- */

async function cargarCatalogo() {
  try {
    const modelos = await api("/api/model");
    estadoApp.modelos = (modelos.data || modelos || []).filter((m) => !m.type || m.type === "chat");
    const sel = $("#sel-modelo");
    sel.innerHTML = estadoApp.modelos
      .map((m) => `<option value="${escapar(`${m.providerID}/${m.id}/default`)}">${escapar(m.name || m.id)}</option>`)
      .join("");
    sel.disabled = false;
  } catch (e) {
    console.warn("modelos", e);
  }
  try {
    const agentes = await api("/api/agent");
    estadoApp.agentes = agentes.data || agentes || [];
    const sel = $("#sel-agente");
    sel.innerHTML = estadoApp.agentes.map((a) => `<option value="${escapar(a.id || a.name)}">${escapar(a.name || a.id)}</option>`).join("");
    sel.disabled = false;
  } catch (e) {
    console.warn("agentes", e);
  }
}

/* ---------------------------------- sesiones ---------------------------------- */

async function cargarSesiones(autoSeleccionar = false) {
  try {
    const datos = await api("/api/session?limit=60&order=desc");
    const lista = datos.data || datos || [];
    estadoApp.sesiones = lista;
    pintarSesiones();
    if (autoSeleccionar && !estadoApp.sesion && lista.length) {
      await abrirSesion(lista[0].id);
    }
  } catch (e) {
    console.warn("sesiones", e);
  }
}

function pintarSesiones() {
  const caja = $("#lista-sesiones");
  if (!estadoApp.sesiones.length) {
    caja.innerHTML = '<div class="lista-vacia">Aún no hay conversaciones.<br>Crea la primera con el botón de arriba.</div>';
    return;
  }
  caja.innerHTML = estadoApp.sesiones
    .map((s) => {
      const activa = estadoApp.sesion && estadoApp.sesion.id === s.id;
      return `<button class="item-sesion${activa ? " activa" : ""}" data-id="${escapar(s.id)}">
        <span class="t">${escapar(s.title || "Sin título")}</span>
        <span class="f">${hace((s.time && (s.time.updated || s.time.created)) || 0)}</span>
      </button>`;
    })
    .join("");
  $$(".item-sesion", caja).forEach((b) => b.addEventListener("click", () => abrirSesion(b.dataset.id)));
}

async function abrirSesion(id) {
  if (!id) return;
  if (estadoApp.sesion && estadoApp.sesion.id === id) return;
  if (estadoApp.editando) cancelarEdicion();
  estadoApp.sesion = estadoApp.sesiones.find((s) => s.id === id) || { id };
  estadoApp.mensajes = [];
  estadoApp.ejecutando = false;
  pintarSesiones();
  pintarCabecera();
  actualizarCompositor();
  const carga = cargarMensajes(true);
  pintarMensajes();
  await carga;
}

function pintarCabecera() {
  const s = estadoApp.sesion;
  $("#titulo-sesion").textContent = (s && s.title) || "AntiGem";
  $("#cab-sub").textContent = estadoApp.enlace && estadoApp.enlace.estado === "conectado"
    ? `${(estadoApp.enlace.modelo || "Teléfono")} · por USB`
    : "Sin conexión";

  if (s && s.model) {
    const v = `${s.model.providerID}/${s.model.id}/${s.model.variant || "default"}`;
    const sel = $("#sel-modelo");
    if ([...sel.options].some((o) => o.value === v)) sel.value = v;
  }
  if (s && s.agent) {
    const sel = $("#sel-agente");
    if ([...sel.options].some((o) => o.value === s.agent)) sel.value = s.agent;
  }
}

/* ---------------------------------- mensajes ---------------------------------- */

async function cargarMensajes(forzarAbajo = false) {
  if (!estadoApp.sesion) return;
  if (estadoApp.cargandoMensajes) {
    estadoApp.pendienteMensajes = {
      forzar: Boolean(forzarAbajo) || Boolean(estadoApp.pendienteMensajes && estadoApp.pendienteMensajes.forzar),
    };
    return;
  }
  const id = estadoApp.sesion.id;
  estadoApp.cargandoMensajes = true;
  const caja = $("#chat");
  const abajo = forzarAbajo || caja.scrollHeight - caja.scrollTop - caja.clientHeight < 130;
  try {
    const datos = await api(`/api/session/${encodeURIComponent(id)}/message?limit=120&order=desc`);
    // Si mientras tanto se abrio otra conversacion, esta respuesta ya no vale:
    // el finally lanzara la carga pendiente de la conversacion correcta.
    if (!estadoApp.sesion || estadoApp.sesion.id !== id) return;
    const crudos = datos.data || datos || [];
    // La API devuelve los mas nuevos primero. El chat se pinta del mas antiguo
    // al mas reciente, para que el mensaje enviado quede antes de la respuesta.
    estadoApp.mensajes = crudos
      .slice()
      .sort((a, b) => ((a.time && a.time.created) || 0) - ((b.time && b.time.created) || 0));
    pintarMensajes();
    if (abajo) requestAnimationFrame(() => { caja.scrollTop = caja.scrollHeight; });
  } catch (e) {
    if (e.status === 404) {
      estadoApp.sesion = null;
      estadoApp.mensajes = [];
      pintarMensajes();
      cargarSesiones(false);
    } else {
      console.warn("mensajes", e);
    }
  } finally {
    estadoApp.cargandoMensajes = false;
    if (estadoApp.pendienteMensajes) {
      const pendiente = estadoApp.pendienteMensajes;
      estadoApp.pendienteMensajes = null;
      if (estadoApp.sesion) cargarMensajes(pendiente.forzar);
    }
  }
}

function htmlHerramienta(p) {
  const est = p.state || {};
  const salida = Array.isArray(est.content)
    ? est.content.map((c) => c.text || "").join("\n")
    : (typeof est.content === "string" ? est.content : "");
  const entrada = est.input ? JSON.stringify(est.input, null, 2) : "";
  const estado = est.status || (p.executed ? "completed" : "pendiente");
  const marca = estado === "completed" ? "hecho" : estado === "error" || estado === "failed" ? "error" : estado === "running" ? "ejecutando" : estado;
  const cuerpo = [entrada && `Entrada:\n${entrada}`, salida && `Salida:\n${salida}`].filter(Boolean).join("\n\n").slice(0, 5000);
  return `<details class="extra tool" data-estado="${escapar(estado)}">
    <summary><span class="nombre">${escapar(p.name || "herramienta")}</span><span class="marca">${escapar(marca)}</span></summary>
    ${cuerpo ? `<div class="cuerpo">${escapar(cuerpo)}</div>` : ""}
  </details>`;
}

function htmlUsuario(m) {
  const creado = (m.time && (m.time.created || m.time.completed)) || 0;
  estadoApp.copiar.set(m.id, m.text || "");
  return `<div class="msg user" data-id="${escapar(m.id)}">
    <div class="msg-quien">
      <span class="avatar user">Tú</span><span>${hora(creado)}</span>
      <span class="msg-acciones">
        <button type="button" class="accion" data-accion="copiar" data-id="${escapar(m.id)}" title="Copiar mensaje">Copiar</button>
        <button type="button" class="accion" data-accion="editar" data-id="${escapar(m.id)}" title="Editar y reenviar">Editar</button>
      </span>
    </div>
    <div class="burbuja">${markdown(m.text || "")}</div>
  </div>`;
}

/* Un turno = todos los mensajes del asistente seguidos, hasta el siguiente
   mensaje del usuario. Asi las decenas de pasos con herramientas no llenan la
   pantalla: quedan dentro de una sola tarjeta de actividad, plegada. */
function agruparTurnos(lista) {
  const grupos = [];
  for (const m of lista) {
    if (m.type === "user") {
      grupos.push({ tipo: "user", m });
    } else if (m.type === "assistant") {
      const ultimo = grupos[grupos.length - 1];
      if (ultimo && ultimo.tipo === "turno") ultimo.msgs.push(m);
      else grupos.push({ tipo: "turno", msgs: [m] });
    } else if (m.type === "compaction") {
      grupos.push({ tipo: "otro", m });
    }
  }
  return grupos;
}

function htmlTurno(msgs, indice, usuarioPrevio) {
  const primero = msgs[0] || {};
  const creado = (primero.time && (primero.time.created || primero.time.completed)) || 0;
  const razonamientos = [];
  const herramientas = [];
  const textos = [];
  const errores = [];

  for (const m of msgs) {
    const partes = m.content || [];
    if (m.error) errores.push(m.error);
    for (const p of partes) {
      if (p.type === "reasoning" && (p.text || "").trim()) razonamientos.push(p.text);
      else if (p.type === "tool") herramientas.push(p);
      else if (p.type === "text" && (p.text || "").trim()) textos.push(p.text);
    }
  }

  const clave = primero.id || `turno-${indice}`;
  estadoApp.copiar.set(clave, textos.join("\n\n"));
  const puedeRegenerar = Boolean(usuarioPrevio) && !estadoApp.ejecutando;
  const acciones = razonamientos.length + herramientas.length;
  const piezas = [];
  if (acciones) {
    const detalle = [];
    if (razonamientos.length) {
      detalle.push(`<details class="extra razon"><summary>Razonamiento</summary><div class="cuerpo">${escapar(razonamientos.join("\n\n")).slice(0, 9000)}</div></details>`);
    }
    for (const h of herramientas) detalle.push(htmlHerramienta(h));
    piezas.push(`<details class="extra actividad">
      <summary><span class="nombre">Actividad</span><span class="marca">${acciones} ${acciones === 1 ? "paso" : "pasos"}</span></summary>
      <div class="actividad-lista">${detalle.join("")}</div>
    </details>`);
  }
  for (const t of textos) piezas.push(`<div class="burbuja">${markdown(t)}</div>`);

  if (errores.length) {
    const e = errores[0];
    const credencial = e.type === "provider.auth" || e.status === 401;
    const modelo = primero.model ? `${primero.model.providerID}/${primero.model.id}` : "el modelo actual";
    piezas.push(`<div class="burbuja error">
      <b>El modelo no respondió.</b><br>
      ${escapar(e.message || "Error desconocido")}${e.status ? ` (${escapar(e.status)})` : ""}
      ${credencial ? `<br>El teléfono rechazó la credencial de <code>${escapar(modelo)}</code>. Elige otro modelo en la lista de arriba o regenera con otro modelo.` : "<br>Puedes regenerar la respuesta sin volver a escribir el mensaje."}
      ${puedeRegenerar ? `<div class="acciones-error"><button type="button" class="accion fuerte" data-accion="regenerar" data-usuario="${escapar(usuarioPrevio)}">Regenerar respuesta</button></div>` : ""}
    </div>`);
  }

  if (!piezas.length) return "";
  return `<div class="msg assistant" data-id="${escapar(clave)}">
    <div class="msg-quien">
      <span class="avatar asistente">A</span><span>AntiGem</span><span>${hora(creado)}</span>
      <span class="msg-acciones">
        ${textos.length ? `<button type="button" class="accion" data-accion="copiar" data-id="${escapar(clave)}" title="Copiar respuesta">Copiar</button>` : ""}
        ${puedeRegenerar ? `<button type="button" class="accion" data-accion="regenerar" data-usuario="${escapar(usuarioPrevio)}" title="Volver a generar esta respuesta">Regenerar</button>` : ""}
      </span>
    </div>
    ${piezas.join("")}
  </div>`;
}

function pintarMensajes() {
  const caja = $("#mensajes");
  const bienvenida = $("#bienvenida");

  if (!estadoApp.sesion) {
    bienvenida.classList.remove("oculto");
    caja.innerHTML = "";
    $("#titulo-sesion").textContent = "AntiGem";
    return;
  }

  const visibles = estadoApp.mensajes.filter((m) => ["user", "assistant", "compaction"].includes(m.type));
  const grupos = agruparTurnos(visibles);

  if (!grupos.length && !estadoApp.ejecutando) {
    bienvenida.classList.add("oculto");
    caja.innerHTML = estadoApp.cargandoMensajes
      ? '<div class="bienvenida"><p>Abriendo conversación…</p></div>'
      : '<div class="bienvenida"><h2>Conversación nueva</h2><p>Escribe abajo para empezar. El agente trabaja en el teléfono y aquí ves la respuesta.</p></div>';
    return;
  }

  bienvenida.classList.add("oculto");
  estadoApp.copiar.clear();
  let html = "";
  let hayTurno = false;
  let usuarioPrevio = null;
  grupos.forEach((g, i) => {
    if (g.tipo === "user") {
      usuarioPrevio = g.m.id;
      html += htmlUsuario(g.m);
    } else if (g.tipo === "turno") {
      const trozo = htmlTurno(g.msgs, i, usuarioPrevio);
      if (trozo) {
        html += trozo;
        hayTurno = true;
      }
    } else if (g.m.type === "compaction") {
      html += `<div class="msg"><div class="msg-quien">Contexto compactado</div></div>`;
    }
  });

  if (estadoApp.ejecutando && !hayTurnoConTexto(grupos)) {
    html += `<div class="msg assistant"><div class="msg-quien"><span class="avatar asistente">A</span><span>AntiGem</span></div><div class="burbuja"><span class="pensando"><span class="puntos"><i></i><i></i><i></i></span> trabajando en el teléfono…</span></div></div>`;
  }
  caja.innerHTML = html;
  if (estadoApp.editando) marcarEditando(estadoApp.editando.id);
}

function hayTurnoConTexto(grupos) {
  const ultimo = [...grupos].reverse().find((g) => g.tipo === "turno");
  if (!ultimo) return false;
  return ultimo.msgs.some((m) => (m.content || []).some((c) => c.type === "text" && (c.text || "").trim()));
}

/* --------------------------------- compositor --------------------------------- */

function actualizarCompositor() {
  const listo = Boolean(estadoApp.conectado && estadoApp.sesion);
  const texto = $("#texto");
  const editando = Boolean(estadoApp.editando);
  texto.disabled = !listo;
  $("#btn-enviar").disabled = !listo || estadoApp.ejecutando || !texto.value.trim();
  $("#btn-detener").classList.toggle("oculto", !(estadoApp.ejecutando && listo));
  $("#btn-enviar").classList.toggle("oculto", estadoApp.ejecutando && listo);
  $("#editando").classList.toggle("oculto", !editando);
  texto.placeholder = !listo
    ? "Sin conexión con el teléfono"
    : editando
      ? "Edita el mensaje y pulsa Enviar…"
      : "Escribe un mensaje…  (Enter envía · Shift+Enter salto de línea)";
}

function ajustarAltura() {
  const t = $("#texto");
  t.style.height = "auto";
  t.style.height = Math.min(t.scrollHeight, 220) + "px";
}

function mensajePorId(id) {
  return estadoApp.mensajes.find((m) => m.id === id) || null;
}

function esUltimoMensajeDeUsuario(id) {
  const usuarios = estadoApp.mensajes.filter((m) => m.type === "user");
  return Boolean(usuarios.length) && usuarios[usuarios.length - 1].id === id;
}

function editarMensaje(id) {
  if (estadoApp.ejecutando) { aviso("Espera a que termine la respuesta actual."); return; }
  const m = mensajePorId(id);
  if (!m || m.type !== "user") { aviso("No encontré ese mensaje.", "error"); return; }
  estadoApp.editando = { id: m.id, texto: m.text || "" };
  const texto = $("#texto");
  texto.value = m.text || "";
  ajustarAltura();
  actualizarCompositor();
  texto.focus();
  texto.setSelectionRange(texto.value.length, texto.value.length);
  $("#editando-texto").textContent = esUltimoMensajeDeUsuario(m.id)
    ? "Al enviar se reemplaza este mensaje por la versión editada."
    : "Al enviar se eliminarán los mensajes posteriores y se enviará la versión editada.";
  marcarEditando(m.id);
  $("#texto").scrollIntoView({ block: "nearest", behavior: "smooth" });
}

function marcarEditando(id) {
  $$("#mensajes .msg.editando").forEach((el) => el.classList.remove("editando"));
  if (!id) return;
  const el = $$("#mensajes .msg").find((m) => m.dataset.id === id);
  if (el) el.classList.add("editando");
}

function cancelarEdicion(limpiar = true) {
  if (!estadoApp.editando) return;
  estadoApp.editando = null;
  marcarEditando(null);
  if (limpiar) {
    $("#texto").value = "";
    ajustarAltura();
  }
  actualizarCompositor();
}

async function revertirHasta(sesionID, mensajeID) {
  await api(`/api/session/${encodeURIComponent(sesionID)}/revert/stage`, {
    method: "POST",
    body: JSON.stringify({ messageID: mensajeID, files: false }),
  });
  await api(`/api/session/${encodeURIComponent(sesionID)}/revert/commit`, {
    method: "POST",
    body: "{}",
  });
}

async function reemplazarYEnviar(sesionID, mensajeID, texto, origen) {
  estadoApp.ejecutando = true;
  actualizarCompositor();
  try {
    await revertirHasta(sesionID, mensajeID);
    await api(`/api/session/${encodeURIComponent(sesionID)}/prompt`, {
      method: "POST",
      body: JSON.stringify({ text: texto }),
    });
    estadoApp.editando = null;
    marcarEditando(null);
    $("#texto").value = "";
    ajustarAltura();
    actualizarCompositor();
    programarMensajes(120);
    programarLista(1200);
    aviso(origen === "editar" ? "Mensaje actualizado." : "Generando de nuevo…");
  } catch (e) {
    estadoApp.ejecutando = false;
    actualizarCompositor();
    aviso(`No se pudo ${origen === "editar" ? "editar" : "regenerar"}: ${e.message}`, "error");
    cargarMensajes(true);
    if (origen === "editar") {
      // El mensaje original ya se retiro del servidor: deja el texto en el
      // compositor para que el usuario pueda enviarlo como mensaje nuevo.
      estadoApp.editando = null;
      marcarEditando(null);
      $("#texto").value = texto;
      ajustarAltura();
      actualizarCompositor();
    }
  }
}

async function enviar() {
  const texto = $("#texto").value.trim();
  if (!texto || !estadoApp.sesion || !estadoApp.conectado || estadoApp.ejecutando) return;
  const id = estadoApp.sesion.id;

  if (estadoApp.editando) {
    const editando = estadoApp.editando;
    if (!texto.trim()) return;
    if (!esUltimoMensajeDeUsuario(editando.id)) {
      const seguir = window.confirm("Se eliminarán los mensajes posteriores a este punto y se enviará la versión editada.\n\n¿Continuar?");
      if (!seguir) return;
    }
    await reemplazarYEnviar(id, editando.id, texto, "editar");
    return;
  }

  $("#texto").value = "";
  ajustarAltura();
  estadoApp.ejecutando = true;
  actualizarCompositor();
  pintarMensajes();
  try {
    await api(`/api/session/${encodeURIComponent(id)}/prompt`, {
      method: "POST",
      body: JSON.stringify({ text: texto }),
    });
    programarMensajes(120);
    programarLista(1200);
  } catch (e) {
    estadoApp.ejecutando = false;
    actualizarCompositor();
    $("#texto").value = texto;
    ajustarAltura();
    aviso(`No se pudo enviar: ${e.message}`, "error");
    pintarMensajes();
  }
}

async function regenerar(usuarioID) {
  if (!estadoApp.sesion || estadoApp.ejecutando) { aviso("Espera a que termine la respuesta actual."); return; }
  const m = mensajePorId(usuarioID);
  if (!m || m.type !== "user") { aviso("No encontré el mensaje original para regenerar.", "error"); return; }
  if (!esUltimoMensajeDeUsuario(usuarioID)) {
    const seguir = window.confirm("Se eliminarán los mensajes posteriores a este punto y se volverá a generar la respuesta.\n\n¿Continuar?");
    if (!seguir) return;
  }
  estadoApp.editando = null;
  actualizarCompositor();
  await reemplazarYEnviar(estadoApp.sesion.id, usuarioID, m.text || "", "regenerar");
}

async function detener() {
  if (!estadoApp.sesion) return;
  try {
    await api(`/api/session/${encodeURIComponent(estadoApp.sesion.id)}/interrupt`, { method: "POST", body: "{}" });
  } catch (e) {
    aviso(`No se pudo detener: ${e.message}`, "error");
  }
}

/* ----------------------------------- eventos ---------------------------------- */

function programarMensajes(ms = 450) {
  clearTimeout(estadoApp.temporizadorMensajes);
  estadoApp.temporizadorMensajes = setTimeout(() => cargarMensajes(false), ms);
}

function programarLista(ms = 700) {
  clearTimeout(estadoApp.temporizadorLista);
  estadoApp.temporizadorLista = setTimeout(() => cargarSesiones(false), ms);
}

function abrirEventos() {
  cerrarEventos();
  let fuente;
  try {
    fuente = new EventSource("/api/event");
  } catch (e) {
    return;
  }
  estadoApp.eventos = fuente;
  fuente.onmessage = (ev) => {
    let dato;
    try { dato = JSON.parse(ev.data); } catch { return; }
    if (!dato || !dato.type) return;
    const tipo = dato.type;
    const props = dato.data || dato.properties || {};
    const sesionID = props.sessionID || (props.session && props.session.id) || (props.info && props.info.id);

    if (tipo === "session.created" || tipo === "session.deleted" || tipo === "session.renamed" || tipo === "session.archived" || tipo === "session.unarchived") {
      programarLista(250);
    }
    if (tipo === "session.execution.started") {
      if (!sesionID || !estadoApp.sesion || sesionID === estadoApp.sesion.id) {
        estadoApp.ejecutando = true;
        actualizarCompositor();
        pintarMensajes();
      }
    }
    if (["session.execution.succeeded", "session.execution.failed", "session.execution.interrupted", "session.idle"].includes(tipo)) {
      if (!sesionID || !estadoApp.sesion || sesionID === estadoApp.sesion.id) {
        estadoApp.ejecutando = false;
        actualizarCompositor();
        programarMensajes(200);
        programarLista(600);
      }
    }
    if (tipo === "permission.asked") {
      aviso("El agente necesita un permiso. Ábrelo en la pantalla del teléfono.", "error");
    }
    const deSesion = tipo.startsWith("session.") && (!sesionID || !estadoApp.sesion || sesionID === estadoApp.sesion.id);
    if (deSesion && /^session\.(text|reasoning|tool|step|usage|compaction|inbox|status|synthetic|skill|shell)/.test(tipo)) {
      programarMensajes(tipo.includes("delta") || tipo.includes("streamed") ? 900 : 200);
    }
  };
}

function cerrarEventos() {
  if (estadoApp.eventos) {
    try { estadoApp.eventos.close(); } catch {}
    estadoApp.eventos = null;
  }
  clearTimeout(estadoApp.temporizadorMensajes);
  clearTimeout(estadoApp.temporizadorLista);
}

/* ----------------------------------- acciones --------------------------------- */

function modeloPreferido() {
  if (estadoApp.sesion && estadoApp.sesion.model) return estadoApp.sesion.model;
  const buenas = estadoApp.sesiones.filter((s) => s.model && s.outcome !== "failed");
  const cualquiera = estadoApp.sesiones.find((s) => s.model);
  const s = buenas[0] || cualquiera;
  return s ? s.model : null;
}

async function nuevaConversacion() {
  if (!estadoApp.conectado) { aviso("Conecta el teléfono primero."); return; }
  if (estadoApp.editando) cancelarEdicion();
  const modelo = modeloPreferido();
  const agente = (estadoApp.sesion && estadoApp.sesion.agent) || (estadoApp.sesiones.find((s) => s.agent) || {}).agent || null;
  try {
    const r = await api("/api/session", { method: "POST", body: JSON.stringify({ title: "Nueva conversación" }) });
    const s = r.data || r;
    // El servidor crea las sesiones con su modelo por defecto, que puede tener
    // la credencial caducada. Copiamos el modelo que ya estaba funcionando.
    if (modelo) {
      try {
        await api(`/api/session/${encodeURIComponent(s.id)}/model`, { method: "POST", body: JSON.stringify({ model: modelo }) });
        s.model = modelo;
      } catch {}
    }
    if (agente) {
      try {
        await api(`/api/session/${encodeURIComponent(s.id)}/agent`, { method: "POST", body: JSON.stringify({ agent: agente }) });
        s.agent = agente;
      } catch {}
    }
    estadoApp.sesiones.unshift(s);
    estadoApp.sesion = null;
    pintarSesiones();
    await abrirSesion(s.id);
    cargarMensajes(true);
    $("#texto").focus();
  } catch (e) {
    aviso(`No se pudo crear la conversación: ${e.message}`, "error");
  }
}

async function cambiarModelo() {
  if (!estadoApp.sesion) return;
  const [providerID, id, variant] = $("#sel-modelo").value.split("/");
  try {
    await api(`/api/session/${encodeURIComponent(estadoApp.sesion.id)}/model`, {
      method: "POST",
      body: JSON.stringify({ model: { providerID, id, variant: variant || "default" } }),
    });
  } catch (e) {
    aviso(`No se pudo cambiar el modelo: ${e.message}`, "error");
  }
}

async function cambiarAgente() {
  if (!estadoApp.sesion) return;
  try {
    await api(`/api/session/${encodeURIComponent(estadoApp.sesion.id)}/agent`, {
      method: "POST",
      body: JSON.stringify({ agent: $("#sel-agente").value }),
    });
  } catch (e) {
    aviso(`No se pudo cambiar el agente: ${e.message}`, "error");
  }
}

async function abrirDiagnostico() {
  $("#modal-diag").classList.remove("oculto");
  $("#diag-texto").textContent = "Consultando…";
  try {
    const texto = await api("/__diagnostico");
    $("#diag-texto").textContent = typeof texto === "string" ? texto : JSON.stringify(texto, null, 2);
  } catch (e) {
    $("#diag-texto").textContent = `No se pudo obtener el diagnóstico: ${e.message}`;
  }
}

function abrirAjustes() {
  const est = estadoApp.enlace || {};
  $("#ajustes-datos").innerHTML = [
    `Teléfono: ${escapar(est.modelo || "—")}`,
    `Estado: ${escapar(est.estado || "—")}`,
    `Puerto en el PC: ${escapar(est.puerto_pc || "—")}`,
    `Puerto en el teléfono: ${escapar(est.puerto_telefono || "—")}`,
    `adb: ${escapar(est.adb || "—")}`,
  ].map((x) => `<span>${x}</span>`).join("");
  $("#inp-clave").value = "";
  $("#modal-ajustes").classList.remove("oculto");
}

async function guardarAjustes() {
  try {
    await api("/__ajustes", { method: "POST", body: JSON.stringify({ clave: $("#inp-clave").value.trim() }) });
    $("#modal-ajustes").classList.add("oculto");
    aviso("Reconectando…");
  } catch (e) {
    aviso(`No se pudo guardar: ${e.message}`, "error");
  }
}

/* ------------------------------------ temas ----------------------------------- */

function aplicarTema(tema) {
  document.documentElement.dataset.theme = tema;
  localStorage.setItem("antigem-tema", tema);
}

function alternarTema() {
  aplicarTema(document.documentElement.dataset.theme === "light" ? "dark" : "light");
}

/* ------------------------------------ arranque -------------------------------- */

function conectarBotones() {
  $("#btn-nueva").addEventListener("click", nuevaConversacion);
  $("#btn-bienvenida").addEventListener("click", nuevaConversacion);
  $("#btn-recargar").addEventListener("click", () => { cargarSesiones(false); if (estadoApp.sesion) cargarMensajes(false); });
  $("#btn-reconectar").addEventListener("click", async () => { try { await api("/__conectar", { method: "POST", body: "{}" }); aviso("Buscando el teléfono…"); } catch {} });
  $("#btn-reintentar").addEventListener("click", async () => { try { await api("/__conectar", { method: "POST", body: "{}" }); } catch {} });
  $("#btn-abrir-telefono").addEventListener("click", async () => {
    try { const r = await api("/__abrir-telefono", { method: "POST", body: "{}" }); aviso(r.mensaje || "AntiGem abierto en el teléfono."); }
    catch (e) { aviso(e.message, "error"); }
  });
  $("#btn-ver-diag").addEventListener("click", abrirDiagnostico);
  $("#btn-diagnostico").addEventListener("click", abrirDiagnostico);
  $("#btn-copiar-diag").addEventListener("click", async () => {
    try { await navigator.clipboard.writeText($("#diag-texto").textContent); aviso("Diagnóstico copiado."); }
    catch { aviso("No se pudo copiar.", "error"); }
  });
  $("#btn-ajustes").addEventListener("click", abrirAjustes);
  $("#btn-guardar-ajustes").addEventListener("click", guardarAjustes);
  $("#btn-reiniciar-enlace").addEventListener("click", async () => {
    try { const r = await api("/__reiniciar", { method: "POST", body: "{}" }); $("#modal-ajustes").classList.add("oculto"); aviso(r.mensaje || "Enlace reiniciado."); }
    catch (e) { aviso(e.message, "error"); }
  });
  $("#btn-tema").addEventListener("click", alternarTema);
  $("#btn-enviar").addEventListener("click", enviar);
  $("#btn-detener").addEventListener("click", detener);
  $("#btn-cancelar-edicion").addEventListener("click", () => { cancelarEdicion(); $("#texto").focus(); });
  $("#sel-modelo").addEventListener("change", cambiarModelo);
  $("#sel-agente").addEventListener("change", cambiarAgente);

  $("#mensajes").addEventListener("click", (e) => {
    const codigo = e.target.closest(".copiar-codigo");
    if (codigo) {
      const bloque = codigo.closest(".bloque-codigo");
      copiarTexto(bloque ? bloque.querySelector("code")?.textContent || "" : "");
      codigo.classList.add("hecho");
      codigo.textContent = "Copiado";
      setTimeout(() => {
        codigo.classList.remove("hecho");
        codigo.textContent = "Copiar";
      }, 1300);
      return;
    }
    const boton = e.target.closest("button.accion");
    if (!boton) return;
    const accion = boton.dataset.accion;
    if (accion === "copiar") copiarTexto(estadoApp.copiar.get(boton.dataset.id) || mensajePorId(boton.dataset.id)?.text || "");
    else if (accion === "editar") editarMensaje(boton.dataset.id);
    else if (accion === "regenerar") regenerar(boton.dataset.usuario);
  });

  $$("[data-cerrar]").forEach((b) => b.addEventListener("click", () => $("#" + b.dataset.cerrar).classList.add("oculto")));
  $$(".modal").forEach((m) => m.addEventListener("click", (e) => { if (e.target === m) m.classList.add("oculto"); }));

  const texto = $("#texto");
  texto.addEventListener("input", () => { ajustarAltura(); actualizarCompositor(); });
  texto.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && estadoApp.editando) {
      e.preventDefault();
      cancelarEdicion();
      return;
    }
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      enviar();
    }
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      $$(".modal").forEach((m) => m.classList.add("oculto"));
      if (estadoApp.editando && document.activeElement !== $("#texto")) cancelarEdicion();
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "n") { e.preventDefault(); nuevaConversacion(); }
  });
}

function arrancar() {
  aplicarTema(localStorage.getItem("antigem-tema") || "dark");
  conectarBotones();
  actualizarCompositor();
  consultarEstado();
  setInterval(consultarEstado, 2500);
}

document.addEventListener("DOMContentLoaded", arrancar);
