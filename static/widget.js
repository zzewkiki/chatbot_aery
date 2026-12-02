(function () {
  "use strict";
  if (window.aenaChat) return;

  var script = document.currentScript;
  var URL_CHAT = (script && script.dataset.url) || "/asistente";
  var SELECTOR_EVITAR = (script && script.dataset.evitar) || "";
  var CLAVE_AVISO = "aena-aviso-visto";

  var css = `
  .aw-burbuja { position: fixed; right: 24px; bottom: 24px; z-index: 2147483000; width: 64px; height: 64px; border-radius: 50%;
    border: 0; background: #0E7C7B; color: #fff; cursor: pointer; display: grid; place-items: center;
    box-shadow: 0 0 0 1px rgba(255, 255, 255, .18), 0 6px 18px rgba(15, 61, 94, .32);   /* contorno claro: se distingue sobre fondos oscuros */
    transition: transform .18s ease, background .18s ease; }
  .aw-burbuja:hover { background: #0A6665; transform: scale(1.05); }
  .aw-burbuja:focus-visible { outline: 3px solid #2BB3A3; outline-offset: 3px; }
  .aw-burbuja img { width: 38px; height: auto; }   /* solo para el respaldo, si no se pudo cargar burbuja-ae.svg */

  /* Ícono animado de la burbuja (SVG en línea de /static/img/burbuja-ae.svg): las letras laten y,
     al abrir, se encogen mientras la X gira y crece hasta el centro. */
.aw-burbuja .aw-ae { width: 40px; height: auto; overflow: visible; }
.aw-letras { transform-box: view-box; transform-origin: 238px 145px; transition: transform .28s cubic-bezier(.3,.7,.4,1), opacity .2s; }
.aw-latido { transform-box: fill-box; transform-origin: center; animation: aw-latido 4s ease-in-out infinite; }
.aw-x { transform: translate(323.5px, 94.5px) rotate(0deg) scale(.68); opacity: 0;
  transition: transform .32s cubic-bezier(.3,.7,.4,1), opacity .18s; }
.aw-abierto .aw-letras { transform: scale(.4); opacity: 0; }
.aw-abierto .aw-x { transform: translate(238px, 145px) rotate(135deg) scale(2.5); opacity: 1; }
.aw-burbuja:hover .aw-latido { animation-duration: 1.2s; }
@keyframes aw-latido { 0%, 70%, 100% { transform: scale(1); } 76% { transform: scale(1.28); } 82% { transform: scale(1); } 88% { transform: scale(1.18); } }
@media (prefers-reduced-motion: reduce) { .aw-latido { animation: none; } .aw-letras, .aw-x { transition: none; } }

  .aw-aviso { position: fixed; right: 100px; bottom: 34px; z-index: 2147483000; max-width: 250px; padding: 12px 38px 12px 16px;
    background: #fff; color: #13232F; border: 1px solid #CFDDDB; border-radius: 14px; font: 15px/1.4 "Atkinson Hyperlegible", system-ui, sans-serif;
    box-shadow: 0 6px 18px rgba(15, 61, 94, .14); cursor: pointer; }
  .aw-aviso button { position: absolute; top: 6px; right: 6px; width: 28px; height: 28px; border: 0; background: none; color: #4B6577;
    font-size: 18px; cursor: pointer; border-radius: 6px; }
  .aw-aviso button:focus-visible { outline: 2px solid #2BB3A3; }

  /* --aw-sup: espacio libre arriba (p. ej. la cabecera fija del portal). Lo pone el JS a partir de
     --aw-espacio-superior del documento anfitrión; 24px si no está definida.
     min-height: si la ventana es muy baja, el panel se superpone a la cabecera antes que quedar inutilizable,
     pero nunca se sale por arriba de la pantalla. */
  .aw-panel { position: fixed; right: 24px; bottom: 100px; z-index: 2147483000; width: 400px;
    height: min(640px, calc(100vh - 100px - var(--aw-sup, 24px))); min-height: min(360px, calc(100vh - 124px));
    background: #fff; border-radius: 18px; overflow: hidden; display: flex; flex-direction: column;
    /* 1.ª capa: contorno sobre fondos oscuros del portal (p. ej. el tablero); 2.ª: contorno sobre fondos claros. */
    box-shadow:
      0 0 0 1px rgba(255, 255, 255, .16),
      0 0 0 2px rgba(15, 61, 94, .10),
      0 20px 56px rgba(8, 30, 48, .38),
      0 4px 14px rgba(8, 30, 48, .22);
    transform-origin: bottom right;
    opacity: 0; transform: translateY(12px) scale(.98); visibility: hidden; transition: opacity .2s ease, transform .2s ease, visibility 0s .2s; }
  .aw-abierto .aw-panel { opacity: 1; transform: none; visibility: visible;
    transition: opacity .2s ease, transform .2s ease, width .2s ease, height .2s ease, bottom .2s ease; }
  /* align-items: center centra los botones Ampliar y Cerrar respecto al bloque de texto (logo + subtítulo). */
  .aw-cab { display: flex; align-items: center; gap: 10px; padding: 14px 10px 14px 18px; background: #0F3D5E; color: #fff;
    font: 500 15px "Lexend", system-ui, sans-serif; }
  .aw-titulo { flex: 1; min-width: 0; display: flex; flex-direction: column; align-items: flex-start; }
  .aw-titulo img { height: 22px; width: auto; display: block; }
  .aw-titulo span { margin-top: 6px; font-size: 12px; font-weight: 400; line-height: 1.3; color: #D6E4EE; }
  .aw-cab button { width: 36px; height: 36px; border: 0; border-radius: 8px; background: transparent; color: #fff; cursor: pointer; display: grid; place-items: center; }
  .aw-cab button:hover { background: rgba(255,255,255,.12); }
  .aw-cab button:focus-visible { outline: 2px solid #2BB3A3; }
  .aw-cab svg { width: 20px; height: 20px; }
  .aw-panel iframe { flex: 1; width: 100%; border: 0; background: #F1F5F9; }

  /* Modo ampliado: deja visible una franja del portal a la izquierda y la cabecera arriba.
     Equivale a top: var(--aw-sup) y bottom: 24px con height auto, pero con alto explícito para que se pueda animar.
     El fondo empieza justo en el borde inferior de la cabecera (--aw-borde, sin margen), así la cabecera
     sigue visible y usable y no queda una franja clara entre ella y el fondo. Sin data-evitar: top 0. */
  .aw-fondo { position: fixed; top: var(--aw-borde, 0px); right: 0; bottom: 0; left: 0; z-index: 2147482999; background: rgba(15, 61, 94, .38);
    opacity: 0; visibility: hidden; transition: opacity .2s ease, visibility 0s .2s; }
  @media (min-width: 561px) {
    .aw-ampliado .aw-panel { top: auto; right: 24px; bottom: 24px; width: min(1120px, calc(100vw - 120px));
      height: calc(100vh - 24px - var(--aw-sup, 24px)); }
    .aw-ampliado .aw-fondo { opacity: 1; visibility: visible; transition: opacity .2s ease; }
    .aw-ampliado .aw-burbuja { display: none; }
  }

  @media (max-width: 560px) {
    .aw-panel { inset: 0; width: 100%; height: 100%; border-radius: 0; box-shadow: none; }
    .aw-abierto .aw-burbuja { display: none; }
    .aw-cab .aw-ampliar { display: none; }
    .aw-aviso { right: 96px; bottom: 30px; max-width: 200px; }
  }
  @media (prefers-reduced-motion: reduce) {
    .aw-burbuja, .aw-panel, .aw-abierto .aw-panel, .aw-fondo, .aw-ampliado .aw-fondo { transition: none; }
  }`;

  var X = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" fill="none"/></svg>';

  var ICONO_AMPLIAR = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 4h6v6M10 20H4v-6M20 4l-6.5 6.5M4 20l6.5-6.5" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" fill="none"/></svg>';
  var ICONO_REDUCIR = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 14h6v6M20 10h-6V4M14 10l6.5-6.5M10 14l-6.5 6.5" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" fill="none"/></svg>';

  var estilo = document.createElement("style");
  estilo.textContent = css;
  document.head.appendChild(estilo);

  var raiz = document.createElement("div");
  raiz.className = "aw";
  raiz.innerHTML =
    '<div class="aw-fondo" aria-hidden="true"></div>' +
    '<div class="aw-panel" id="aw-panel" role="dialog" aria-label="æry, asistente de orientación de æna" aria-hidden="true">' +
    '<div class="aw-cab">' +
    '<div class="aw-titulo"><img src="/static/img/aery-palabra-blanco.svg" alt="æry"><span>Asistente de orientación de æna</span></div>' +
    '<button type="button" class="aw-ampliar" aria-label="Ampliar æry" aria-pressed="false">' + ICONO_AMPLIAR + '</button>' +
    '<button type="button" class="aw-cerrar" aria-label="Cerrar æry">' + X + '</button></div>' +
    '</div>' +
    '<button type="button" class="aw-burbuja" aria-controls="aw-panel" aria-expanded="false" aria-label="Abrir æry, asistente de orientación">' +
    '<img src="/static/img/aena-simbolo-blanco.svg" alt=""></button>';
  document.body.appendChild(raiz);

  var panel = raiz.querySelector(".aw-panel");
  var burbuja = raiz.querySelector(".aw-burbuja");
  var btnAmpliar = raiz.querySelector(".aw-ampliar");
  var fondo = raiz.querySelector(".aw-fondo");
  var iframe = null;
  var aviso = null;

  // Ícono animado de la burbuja: se inserta en línea para poder animar sus partes con CSS.
  // Mientras carga, o si falla, queda el <img> del símbolo como respaldo.
  fetch("/static/img/burbuja-ae.svg")
    .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.text(); })
    .then(function (svg) {
      if (svg.trim().indexOf("<svg") !== 0) throw new Error("no es un SVG");  // p. ej. una página de error con 200
      burbuja.innerHTML = svg;
    })
    .catch(function () { });

  // Dos valores, para no tapar la cabecera del portal:
  // - --aw-borde: borde inferior real del elemento de data-evitar (mínimo 0), sin redondear para que el fondo
  //   calce justo con la cabecera. Es el top del fondo oscuro. Sin data-evitar no se pone y el fondo usa 0.
  // - --aw-sup: top del panel = borde + 16px (mínimo 24px). Sin data-evitar (o si el selector no encuentra nada):
  //   --aw-espacio-superior del portal, o 24px.
  // Ambos siguen a la cabecera cuando la franja superior se va con el scroll o cambia de alto al redimensionar.
  function leerEspacioSuperior() {
    var sup = "";
    var el = null;
    if (SELECTOR_EVITAR) {
      try { el = document.querySelector(SELECTOR_EVITAR); } catch (e) { }   // selector inválido: se ignora
    }
    if (el) {
      var borde = Math.max(0, el.getBoundingClientRect().bottom);
      raiz.style.setProperty("--aw-borde", borde + "px");
      sup = Math.max(24, Math.round(borde + 16)) + "px";
    } else {
      raiz.style.removeProperty("--aw-borde");
      sup = getComputedStyle(document.documentElement).getPropertyValue("--aw-espacio-superior").trim();
    }
    raiz.style.setProperty("--aw-sup", sup || "24px");
  }
  leerEspacioSuperior();

  // En scroll/resize se recalcula como mucho una vez por cuadro, y solo con el panel abierto
  // (al abrir se recalcula de todos modos).
  var recalculoPendiente = false;
  function programarRecalculo() {
    if (!SELECTOR_EVITAR || recalculoPendiente || !estaAbierto()) return;
    recalculoPendiente = true;
    requestAnimationFrame(function () { recalculoPendiente = false; leerEspacioSuperior(); });
  }
  window.addEventListener("scroll", programarRecalculo, { passive: true });
  window.addEventListener("resize", programarRecalculo);

  function crearIframe() {
    if (iframe) return;
    iframe = document.createElement("iframe");
    iframe.src = URL_CHAT;
    iframe.title = "Chat del asistente de orientación";
    iframe.allow = "geolocation";          // sin esto, "Compartir mi ubicación" falla dentro del iframe
    // Esc con el foco dentro del chat: las teclas del iframe no llegan a este documento, así que escuchamos también ahí.
    // Solo funciona si el chat es del mismo origen; si algún día se sirve desde otro dominio, se omite sin romper nada.
    iframe.addEventListener("load", function () {
      try { iframe.contentWindow.document.addEventListener("keydown", manejarEscDelChat, true); } catch (e) { }
    });
    panel.appendChild(iframe);
  }

  function quitarAviso() {
    if (!aviso) return;
    aviso.remove();
    aviso = null;
    try { sessionStorage.setItem(CLAVE_AVISO, "1"); } catch (e) { }
  }

  function abrir() {
    crearIframe();                         // se carga recién al abrir: no despierta el servidor si nadie lo usa
    leerEspacioSuperior();                 // posición actual de la cabecera (o la variable, si cambió)
    quitarAviso();
    raiz.classList.add("aw-abierto");
    panel.setAttribute("aria-hidden", "false");
    burbuja.setAttribute("aria-expanded", "true");
    burbuja.setAttribute("aria-label", "Cerrar æry, asistente de orientación");
    setTimeout(function () { iframe.focus(); }, 60);
  }

  function estaAbierto() { return raiz.classList.contains("aw-abierto"); }
  function estaAmpliado() { return raiz.classList.contains("aw-ampliado"); }
  function esPantallaChica() { return window.matchMedia("(max-width: 560px)").matches; }

  function marcarAmpliado(si) {
    raiz.classList.toggle("aw-ampliado", si);
    btnAmpliar.setAttribute("aria-pressed", si ? "true" : "false");
    btnAmpliar.setAttribute("aria-label", si ? "Reducir æry" : "Ampliar æry");
    btnAmpliar.innerHTML = si ? ICONO_REDUCIR : ICONO_AMPLIAR;
  }

  function ampliar() {
    if (esPantallaChica()) return;         // en pantallas chicas el panel ya ocupa toda la pantalla
    if (!estaAbierto()) {                  // llamado desde la API con el panel cerrado: abre ya ampliado
      abrir();
      marcarAmpliado(true);
      return;
    }
    leerEspacioSuperior();
    marcarAmpliado(true);
    btnAmpliar.focus();
  }

  function reducir() {
    if (!estaAmpliado()) return;
    marcarAmpliado(false);
    if (estaAbierto()) btnAmpliar.focus();
  }

  function cerrar() {
    if (estaAmpliado()) marcarAmpliado(false);   // la próxima vez abre en tamaño normal
    raiz.classList.remove("aw-abierto");
    panel.setAttribute("aria-hidden", "true");
    burbuja.setAttribute("aria-expanded", "false");
    burbuja.setAttribute("aria-label", "Abrir æry, asistente de orientación");
    if (getComputedStyle(burbuja).display !== "none") burbuja.focus();
  }

  function alternar() { raiz.classList.contains("aw-abierto") ? cerrar() : abrir(); }

  burbuja.addEventListener("click", alternar);
  raiz.querySelector(".aw-cerrar").addEventListener("click", cerrar);
  btnAmpliar.addEventListener("click", function () { estaAmpliado() ? reducir() : ampliar(); });
  fondo.addEventListener("click", reducir);  // clic fuera del panel ampliado: vuelve a tamaño normal, no cierra
  function manejarEsc(e) {
    if (e.key !== "Escape" || !estaAbierto()) return;
    if (estaAmpliado() && !esPantallaChica()) reducir(); else cerrar();
  }

  // Dentro del chat, Esc ya cierra su panel inferior (mapa / razón) en celular. Si ese panel está abierto,
  // dejamos que el chat lo cierre y no hacemos nada aquí: un mismo Esc no debe cerrar dos cosas.
  // Se registra en fase de captura para mirar el estado antes de que el chat lo cambie.
  function manejarEscDelChat(e) {
    if (e.key !== "Escape") return;
    try {
      var doc = iframe.contentWindow.document;
      var panelChat = doc.querySelector(".panel.abierto");
      if (panelChat && !iframe.contentWindow.matchMedia("(min-width: 900px)").matches) return;
    } catch (err) { }
    manejarEsc(e);
  }

  document.addEventListener("keydown", manejarEsc);
  document.querySelectorAll("[data-abrir-chat]").forEach(function (b) {
    b.addEventListener("click", function (e) { e.preventDefault(); abrir(); });
  });

  // Aviso corto junto a la burbuja, una vez por sesión del navegador.
  var visto = false;
  try { visto = sessionStorage.getItem(CLAVE_AVISO) === "1"; } catch (e) { }
  if (!visto) {
    setTimeout(function () {
      if (raiz.classList.contains("aw-abierto")) return;
      aviso = document.createElement("div");
      aviso.className = "aw-aviso";
      aviso.innerHTML = "¿Tienes síntomas? æry te orienta sobre qué hacer y a qué sede ir." +
        '<button type="button" aria-label="Cerrar aviso">×</button>';
      aviso.addEventListener("click", function (e) {
        if (e.target.tagName === "BUTTON") { quitarAviso(); } else { abrir(); }
      });
      raiz.appendChild(aviso);
    }, 1500);
  }

  window.aenaChat = { abrir: abrir, cerrar: cerrar, ampliar: ampliar, reducir: reducir };
})();
