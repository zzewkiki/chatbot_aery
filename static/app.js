"use strict";
/* TriajeLógico · front sin frameworks.
   - Todo el texto del servidor entra con textContent (nunca innerHTML): no hay inyección posible.
   - La ubicación solo se pide cuando el servidor la pide (opción «Compartir mi ubicación») y se envía redondeada a
     3 decimales. Las coordenadas exactas se quedan en esta pestaña, solo para dibujar «Estás aquí». */

const $ = (id) => document.getElementById(id);
const MIN_ESCRIBIENDO_MS = 400;
const ESCRITORIO = window.matchMedia("(min-width: 900px)");

let sesion = crypto.randomUUID();
let ocupado = false;                 // hay una petición en curso
let posicion = null;                 // {lat, lng, precision}: exacta, solo para el mapa

/** Crea un elemento: el([etiqueta], {className, text, attrs, on}, ...hijos). */
function el(etiqueta, props = {}, ...hijos) {
  const nodo = document.createElement(etiqueta);
  if (props.className) nodo.className = props.className;
  if (props.text != null) nodo.textContent = props.text;
  for (const [k, v] of Object.entries(props.attrs || {})) nodo.setAttribute(k, v);
  for (const [k, v] of Object.entries(props.on || {})) nodo.addEventListener(k, v);
  hijos.flat().filter(Boolean).forEach((h) => nodo.append(h));
  return nodo;
}

const icono = (id) => {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("aria-hidden", "true");
  const uso = document.createElementNS("http://www.w3.org/2000/svg", "use");
  uso.setAttribute("href", `#${id}`);
  svg.append(uso);
  return svg;
};

const hora = () => new Date().toLocaleTimeString("es-PE", { hour: "2-digit", minute: "2-digit" });
const dormir = (ms) => new Promise((r) => setTimeout(r, ms));
const telefonoLimpio = (t) => String(t).replace(/[^\d+]/g, "");
// Datos de contacto reales: vacío o «por confirmar» no se muestran; un teléfono necesita al menos 6 dígitos.
const dato = (v) => { const t = v == null ? "" : String(v).trim(); return t && !/^por confirmar$/i.test(t) ? t : ""; };
const telefonoReal = (v) => { const t = dato(v); return t && telefonoLimpio(t).replace(/\D/g, "").length >= 6 ? t : ""; };

// ---------- mapa (Leaflet) ----------
let mapa = null, capaRuta = null, capaUsuario = null, capaZona = null, leyendaRutas = null;
const COLOR_RAPIDA = "#0E7C7B", COLOR_AENA = "#2BB3A3";

function iniciarMapa() {
  if (typeof L === "undefined") {          // sin internet no carga la librería: el resto sigue funcionando
    $("mapa").append(el("p", { className: "nota", text: "No se pudo cargar el mapa. Los datos de la ruta siguen en la conversación.", attrs: { style: "padding:12px" } }));
    return;
  }
  mapa = L.map("mapa");
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: '© <a href="https://www.openstreetmap.org/copyright">colaboradores de OpenStreetMap</a> (ODbL)',
  }).addTo(mapa);
  capaZona = L.layerGroup().addTo(mapa);
  capaUsuario = L.layerGroup().addTo(mapa);
  capaRuta = L.layerGroup().addTo(mapa);
  mapa.setView([-12.07, -77.05], 12);
  fetch("/api/zona").then((r) => r.json()).then((z) => {     // la zona sale de data/zona.json: sin números fijos aquí
    L.circle([z.centro.lat, z.centro.lng], { radius: z.radio_m, color: "#4B6577", weight: 1, dashArray: "6 6", fill: false }).addTo(capaZona);
    if (!posicion) mapa.setView([z.centro.lat, z.centro.lng], 12);
  }).catch(() => {});
}

function dibujarUsuario() {
  if (!mapa) return;
  capaUsuario.clearLayers();
  if (!posicion) return;
  const punto = [posicion.lat, posicion.lng];
  L.circle(punto, { radius: posicion.precision, color: "#0F3D5E", weight: 1, fillOpacity: 0.12 }).addTo(capaUsuario);
  L.circleMarker(punto, { radius: 8, color: "#fff", weight: 2, fillColor: "#0F3D5E", fillOpacity: 1 })
    .bindTooltip("Estás aquí", { permanent: true, direction: "top", offset: [0, -8] }).addTo(capaUsuario);
}

/** Dos rutas (emergencia): qué significa cada línea. Solo se muestra cuando hay alternativa æna. */
function crearLeyenda() {
  const control = L.control({ position: "topright" });
  control.onAdd = () => el("div", { className: "leyenda-rutas" },
    el("span", { className: "trazo rapida", text: "—", attrs: { "aria-hidden": "true" } }), el("span", { text: "más rápida" }),
    el("span", { className: "trazo aena", text: "···", attrs: { "aria-hidden": "true" } }), el("span", { text: "tu sede æna" }));
  return control;
}

function limpiarRutas() {
  capaRuta?.clearLayers();
  leyendaRutas?.remove();
  leyendaRutas = null;
}

/** Dibuja la ruta principal y, si hay, la de la sede æna encima. `foco`: la ruta en la que se centra (sin foco, todas). */
function dibujarRutas(principal, aena = null, foco = null) {
  if (!mapa || !principal) return;
  limpiarRutas();
  L.polyline(principal.linea, { weight: aena ? 7 : 5, color: COLOR_RAPIDA }).addTo(capaRuta);
  marcarDestino(principal);
  if (aena) {
    L.polyline(aena.linea, { weight: 5, color: COLOR_AENA, dashArray: "1 9", lineCap: "round" }).addTo(capaRuta);
    marcarDestino(aena);
    leyendaRutas = crearLeyenda().addTo(mapa);
  }
  const limites = L.latLngBounds(foco ? foco.linea : [...principal.linea, ...(aena ? aena.linea : [])]);
  if (posicion) limites.extend([posicion.lat, posicion.lng]);      // que se vean el usuario y el destino
  mapa.fitBounds(limites, { padding: [30, 30] });
}

function marcarDestino(ruta) {
  const destino = ruta.puntos[ruta.puntos.length - 1];
  const popup = el("div", {}, el("b", { text: ruta.destino }),
    dato(ruta.direccion) ? [el("br"), document.createTextNode(dato(ruta.direccion))] : null,
    telefonoReal(ruta.telefono) ? [el("br"), document.createTextNode(`Tel. ${telefonoReal(ruta.telefono)}`)] : null);
  L.marker([destino.lat, destino.lng]).bindPopup(popup).addTo(capaRuta);
}

// ---------- panel: mapa ----------
const panel = $("panel");
let disparador = null;

function abrirPanel(origen) {
  if (mapa) setTimeout(() => mapa.invalidateSize(), 60);
  if (ESCRITORIO.matches) return;                      // en escritorio el panel siempre está a la vista
  disparador = origen || document.activeElement;
  panel.classList.add("abierto");
  $("fondo-panel").hidden = false;
  if (mapa) setTimeout(() => mapa.invalidateSize(), 280);
  $("cerrar-panel").focus();
}

function cerrarPanel() {
  panel.classList.remove("abierto");
  $("fondo-panel").hidden = true;
  if (disparador && document.contains(disparador)) disparador.focus(); else $("entrada").focus();
}

$("cerrar-panel").addEventListener("click", cerrarPanel);
$("fondo-panel").addEventListener("click", cerrarPanel);
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && panel.classList.contains("abierto")) cerrarPanel(); });
ESCRITORIO.addEventListener("change", () => { panel.classList.remove("abierto"); $("fondo-panel").hidden = true; if (mapa) mapa.invalidateSize(); });

// ---------- chat ----------
const contMensajes = $("mensajes");

function bajar() { contMensajes.scrollTop = contMensajes.scrollHeight; }

function parrafos(texto) {
  return texto.split("\n").filter((l) => l.trim()).map((l) => el("p", { text: l }));
}

function agregarUsuario(texto) {
  contMensajes.append(el("div", { className: "fila usuario" },
    el("div", { className: "columna" }, el("div", { className: "burbuja" }, el("p", { text: texto })), el("span", { className: "hora", text: hora() }))));
  bajar();
}

function agregarBot(hijosColumna) {
  contMensajes.append(el("div", { className: "fila bot" }, avatar(), el("div", { className: "columna" }, hijosColumna, el("span", { className: "hora", text: hora() }))));
  bajar();
}

function avatar() {
  const svg = icono("i-bot");
  svg.setAttribute("class", "avatar");
  return svg;
}

function agregarError(texto, reintento) {
  agregarBot(el("div", { className: "burbuja error", attrs: { role: "alert" } }, el("p", { text: texto })));
  if (reintento) mostrarOpciones([{ etiqueta: "Reintentar", valor: "", accion: "reintentar", reintento }]);
}

let escribiendo = null;
function mostrarEscribiendo() {
  if (escribiendo) return;
  escribiendo = el("div", { className: "fila bot escribiendo", attrs: { role: "status", "aria-label": "TriajeLógico está escribiendo" } },
    avatar(), el("div", { className: "burbuja" }, el("i"), el("i"), el("i")));
  contMensajes.append(escribiendo);
  bajar();
}
function ocultarEscribiendo() { escribiendo?.remove(); escribiendo = null; }

function quitarOpciones() { contMensajes.querySelectorAll(".opciones").forEach((n) => n.remove()); }

const AUXILIARES = ["deshacer", "por_que"];   // botones pequeños: no son respuestas rápidas

function mostrarOpciones(opciones) {
  quitarOpciones();
  if (!opciones?.length) return;
  const rapidas = opciones.filter((o) => !AUXILIARES.includes(o.accion));
  const auxiliares = opciones.filter((o) => AUXILIARES.includes(o.accion));
  if (rapidas.length) agregarGrupo(rapidas, "opciones", "Respuestas rápidas", "opcion");
  if (auxiliares.length) agregarGrupo(auxiliares, "opciones aux", "Más opciones", "opcion-aux");
  bajar();
}

function agregarGrupo(opciones, clase, etiqueta, claseBoton) {
  const grupo = el("div", { className: clase, attrs: { role: "group", "aria-label": etiqueta } });
  opciones.forEach((o) => {
    const esUbicacion = o.accion === "ubicacion";
    const boton = el("button", { className: `${claseBoton}${esUbicacion ? " principal" : ""}`, attrs: { type: "button" } },
      esUbicacion ? icono("i-ubicacion") : null, document.createTextNode(o.etiqueta));
    boton.addEventListener("click", () => elegirOpcion(o));
    grupo.append(boton);
  });
  contMensajes.append(grupo);
}

function elegirOpcion(o) {
  if (ocupado) return;
  if (o.accion === "reintentar") { quitarOpciones(); o.reintento(); }
  else if (o.accion === "ubicacion") compartirUbicacion();
  else if (o.accion === "sin_ubicacion") enviarMensaje({ ubicacion_denegada: true }, "Prefiero no compartirla");
  else enviarMensaje({ mensaje: o.valor }, o.etiqueta);
  $("entrada").focus();
}

// ---------- tarjeta de resultado ----------
const NOMBRE_URGENCIA = { urgencia_alta: "Urgencia alta", urgencia_media: "Urgencia media", urgencia_baja: "Urgencia baja" };

function listaPlegable(titulo, items, clase) {
  return el("details", { className: `lista ${clase || ""}` }, el("summary", { text: titulo }), el("ul", {}, items.map((t) => el("li", { text: t }))));
}

function botonSamu(grande) {
  return el("a", { className: grande ? "btn-samu" : "btn secundario samu", attrs: { href: "tel:106" } }, icono("i-telefono"), document.createTextNode("Llamar al SAMU 106"));
}

function botonVerRuta(alTocar) {
  return el("button", { className: "btn", attrs: { type: "button" }, on: { click: (e) => { alTocar(); abrirPanel(e.currentTarget); } } },
    icono("i-mapa"), document.createTextNode("Ver ruta"));
}

function datosContacto(est) {
  const direccion = dato(est.direccion), telefono = telefonoReal(est.telefono);
  return [direccion ? el("span", { text: direccion }) : null,
    telefono ? el("span", {}, document.createTextNode("Tel. "), el("a", { text: telefono, attrs: { href: `tel:${telefonoLimpio(telefono)}` } })) : null];
}

/** Emergencia con dos rutas: 1 = la más rápida (con el SAMU); 2 = la sede æna. */
function tarjetasDosOpciones(principal, aena) {
  return [
    el("div", { className: "estab opcion-ruta rapida" }, el("h3", { text: `1 · ${principal.destino}` }), datosContacto(principal),
      el("div", { className: "acciones" }, botonVerRuta(() => dibujarRutas(principal, aena, principal)), botonSamu(false))),
    el("div", { className: "estab opcion-ruta aena" }, el("h3", { text: `2 · ${aena.destino} · tu sede` }), datosContacto(aena),
      el("div", { className: "acciones" }, botonVerRuta(() => dibujarRutas(principal, aena, aena)))),
  ];
}

function tarjetaEstablecimiento(est, urgencia, ruta) {
  const telefono = telefonoReal(est.telefono);
  const acciones = el("div", { className: "acciones" });
  if (ruta) acciones.append(botonVerRuta(() => dibujarRutas(ruta)));
  if (telefono) acciones.append(el("a", { className: "btn secundario", attrs: { href: `tel:${telefonoLimpio(telefono)}` } }, icono("i-telefono"), document.createTextNode("Llamar")));
  if (urgencia === "urgencia_alta") acciones.append(botonSamu(false));
  return el("div", { className: "estab" },
    el("h3", { text: est.nombre }),
    datosContacto(est),
    acciones);
}

function tarjetaResultado(res, ruta, rutaAena) {
  const alta = res.urgencia === "urgencia_alta";
  const tarjeta = el("div", { className: `tarjeta${alta ? " alta" : ""}`, attrs: { role: "group", "aria-label": "Resultado de la orientación" } });
  if (alta && !res.establecimiento) {
    tarjeta.append(el("div", { className: "tarjeta-alta-cab" }, icono("i-alerta"), el("span", { text: "Atención de emergencia ahora" })),
                   el("div", { className: "tarjeta-alta-accion" }, botonSamu(true)));
  }
  const cuerpo = el("div", { className: "tarjeta-cuerpo" });
  const hayCuadro = Boolean(res.cuadro);
  if (res.urgencia && (hayCuadro || !res.establecimiento)) {
    cuerpo.append(el("div", { className: "fila-insignia" },
      el("span", { className: `insignia ${res.urgencia.replace("urgencia_", "")}`, text: NOMBRE_URGENCIA[res.urgencia] }),
      hayCuadro ? el("span", { className: "cuadro", text: res.cuadro }) : null,
      res.cie10 ? el("span", { className: "cie", text: `CIE-10 ${res.cie10}` }) : null));
  }
  if (res.cuidados?.length) cuerpo.append(listaPlegable("Qué hacer", res.cuidados));
  if (res.volver_si?.length) cuerpo.append(listaPlegable("Vuelve si…", res.volver_si, "sub-volver"));
  if (ruta && rutaAena) cuerpo.append(...tarjetasDosOpciones(ruta, rutaAena));
  else if (res.establecimiento) cuerpo.append(tarjetaEstablecimiento(res.establecimiento, res.urgencia, ruta));
  if (res.nota_seguro) cuerpo.append(el("p", { className: "nota", text: res.nota_seguro }));
  tarjeta.append(cuerpo);
  return tarjeta;
}

function mostrarRespuesta(d) {
  const piezas = [];
  if (d.resultado) piezas.push(tarjetaResultado(d.resultado, d.ruta, d.ruta_aena));
  if (d.mensaje) piezas.push(el("div", { className: `burbuja${d.estado === "ERROR" ? " error" : ""}` }, parrafos(d.mensaje)));
  agregarBot(piezas);
  if (d.ruta) dibujarRutas(d.ruta, d.ruta_aena);
  if (d.fuera_de_zona && posicion && mapa) mapa.setView([posicion.lat, posicion.lng], 12);   // el marcador sigue visible
  mostrarOpciones(d.opciones);
}

// ---------- envío ----------
async function enviarMensaje(extra = {}, burbujaUsuario = null) {
  if (ocupado) return;
  ocupado = true;
  $("enviar").disabled = true;
  contMensajes.setAttribute("aria-busy", "true");
  const miSesion = sesion;
  if (burbujaUsuario) agregarUsuario(burbujaUsuario);
  quitarOpciones();
  mostrarEscribiendo();
  const cuerpo = { sesion: miSesion, mensaje: "", ...extra };
  try {
    const [r] = await Promise.all([fetch("/api/chat", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(cuerpo) }), dormir(MIN_ESCRIBIENDO_MS)]);
    const datos = await r.json();
    if (miSesion !== sesion) return;                              // se pidió una nueva consulta mientras esperábamos
    ocultarEscribiendo();
    if (r.status === 422 && datos.codigo === "ubicacion_invalida") {
      posicion = null; dibujarUsuario();
      ocupado = false;
      agregarError("No pude usar tu ubicación. Te doy la recomendación sin ruta.");
      return enviarMensaje({ ubicacion_denegada: true });
    }
    if (!datos.mensaje) throw new Error("respuesta vacía");
    mostrarRespuesta(datos);
  } catch (e) {
    if (miSesion !== sesion) return;
    ocultarEscribiendo();
    agregarError("No pude conectarme con el servidor. Revisa tu conexión e inténtalo de nuevo. Ante una emergencia llama al SAMU 106.",
                 () => enviarMensaje(extra));
  } finally {
    if (miSesion === sesion) {
      ocupado = false;
      $("enviar").disabled = false;
      contMensajes.removeAttribute("aria-busy");
    }
  }
}

function compartirUbicacion() {
  if (ocupado) return;
  agregarUsuario("📍 Compartir mi ubicación");
  quitarOpciones();
  if (!navigator.geolocation) {
    enviarMensaje({ ubicacion_denegada: true });
    return;
  }
  ocupado = true;
  mostrarEscribiendo();
  navigator.geolocation.getCurrentPosition(
    (pos) => {
      posicion = { lat: pos.coords.latitude, lng: pos.coords.longitude, precision: pos.coords.accuracy };
      dibujarUsuario();
      ocupado = false;
      ocultarEscribiendo();
      // al servidor solo viajan coordenadas redondeadas a 3 decimales (~100 m)
      enviarMensaje({ lat: +pos.coords.latitude.toFixed(3), lng: +pos.coords.longitude.toFixed(3) });
    },
    () => {                                                       // permiso negado o falla: recomendación sin ruta
      posicion = null; dibujarUsuario();
      ocupado = false;
      ocultarEscribiendo();
      enviarMensaje({ ubicacion_denegada: true });
    },
    { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 }
  );
}

$("form").addEventListener("submit", (ev) => {
  ev.preventDefault();
  const texto = $("entrada").value.trim();
  if (!texto || ocupado) return;
  $("entrada").value = "";
  enviarMensaje({ mensaje: texto }, texto);
  $("entrada").focus();
});

$("nueva").addEventListener("click", () => {
  sesion = crypto.randomUUID();           // sesión nueva: se olvida todo lo anterior, incluido el seguro
  ocupado = false;
  $("enviar").disabled = false;
  posicion = null;
  contMensajes.replaceChildren();
  escribiendo = null;
  limpiarRutas(); capaUsuario?.clearLayers();
  if (panel.classList.contains("abierto")) cerrarPanel();
  enviarMensaje({});
  $("entrada").focus();
});

iniciarMapa();
enviarMensaje({});
$("entrada").focus();
