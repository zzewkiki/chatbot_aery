"""Emergencia en modo clínica: la ruta más rápida y, siempre como segunda opción, la sede æna 24 h (con su explicación)."""
import re

import pytest

from app.datos import cargar, zona
from app.main import STATIC
from app.conversacion.respuestas import nombre_corto, partes_dos_opciones
from app.motor import red_vial, ruteo, servicios
from tests.ayudas import SAN_JUAN_DE_MIRAFLORES, enviar, nueva, ruta_de_emergencia

ORIGEN = (-12.0565, -77.0830)
LOAYZA = "Hospital Nacional Arzobispo Loayza"
AENA_SM = "Clínica AENA - Sede San Miguel"
SAN_MIGUEL, PUEBLO_LIBRE, RIMAC, LINCE = (-12.0775, -77.0925), (-12.0745, -77.0630), (-12.030, -77.030), (-12.083, -77.035)
LEJOS = (-12.124, -77.014)          # la sede æna 24 h más rápida tarda unos 11 min más que la principal
LEY = "Por ley, toda emergencia debe ser atendida en cualquier establecimiento, sin importar tu seguro (Ley 27604)."
SAMU = "Si no puedes llegar, llama al SAMU 106."


@pytest.fixture(autouse=True)
def modo_clinica(monkeypatch):
    from app.motor import extractor_llm
    monkeypatch.setattr(extractor_llm, "extraer", lambda texto: None)
    monkeypatch.setenv("MODO_CLINICA", "1")


def planificar(punto, nivel="urgencia_alta", grupo=None):
    return ruteo.planificar(nivel, *punto, "eps_privado", clinica=True, grupo=grupo)


def cuadricula():
    """Puntos de control y una cuadrícula de ~2 km sobre toda la zona de cobertura."""
    z, paso = zona(), 0.018
    puntos = [(p["lat"], p["lng"]) for p in z["puntos_de_control"]]
    puntos += [(round(z["centro"]["lat"] + i * paso, 3), round(z["centro"]["lng"] + j * paso, 3))
               for i in range(-4, 5) for j in range(-4, 5)]
    return [p for p in puntos if red_vial.en_zona(*p)]


# ---------- lógica ----------
# El servidor redondea a 3 decimales: (-12.0565) llega como -12.056. Se prueba también así, en los mensajes.
def test_principal_loayza_y_alternativa_san_miguel():
    res = planificar(ORIGEN)
    assert res["ruta"]["destino"] == LOAYZA and res["ruta_aena"]["destino"] == AENA_SM
    assert 0 <= res["diferencia_min"] < 2
    assert f"Alternativa æna: {AENA_SM}, +{res['diferencia_min']:.1f} min respecto a la más rápida" in res["traza"]
    assert res["ruta"]["linea"][0] == res["ruta_aena"]["linea"][0] == list(ORIGEN)      # las dos salen del usuario


@pytest.mark.parametrize("punto, sede", [(SAN_MIGUEL, "San Miguel"), (PUEBLO_LIBRE, "Pueblo Libre")])
def test_junto_a_una_sede_aena_24h_hay_una_sola_ruta(punto, sede):
    res = planificar(punto)
    assert res["ruta"]["destino"] == f"Clínica AENA - Sede {sede}"
    assert res["ruta_aena"] is None and res["diferencia_min"] is None
    assert not any("Alternativa" in linea for linea in res["traza"])


def test_invariante_en_toda_la_zona_la_principal_nunca_tarda_mas():
    """Contra el Dijkstra completo (sin parada temprana), en toda la zona y con los minutos sin redondear."""
    red = red_vial.cargar_red()
    sedes = {i: e for i, e in cargar("sedes_aena")["establecimientos"].items() if e["emergencia_24h"]}
    todos = {**ruteo.establecimientos_del_nivel("urgencia_alta"), **sedes}
    con, aena_gana, lejos = 0, 0, 0
    for p in cuadricula():
        res = planificar(p)
        if res["ruta"] is None:
            continue
        dist, _ = red_vial.dijkstra_completo(red.adj, red_vial.nodo_mas_cercano(*p, red.nodos)[0])
        mejor = min(dist.get(e["nodo"], float("inf")) for e in todos.values() if e.get("nodo") is not None)
        mejor_aena = min(dist.get(e["nodo"], float("inf")) for e in sedes.values())
        assert res["minutos_exactos"] == pytest.approx(mejor)
        # hay alternativa si y solo si la principal no es æna y existe camino a una sede æna 24 h
        principal_es_aena = "AENA" in res["ruta"]["destino"]
        assert (res["ruta_aena"] is not None) == (not principal_es_aena and mejor_aena < float("inf"))
        aena_gana += principal_es_aena
        if res["ruta_aena"]:
            con += 1
            assert mejor <= mejor_aena and res["ruta"]["minutos"] <= res["ruta_aena"]["minutos"]
            assert res["diferencia_min"] == pytest.approx(mejor_aena - mejor) and res["diferencia_min"] >= 0
            lejos += res["diferencia_min"] > zona()["lejana_aena_min"]
    assert con >= 5 and aena_gana >= 1 and lejos >= 1       # los casos ocurren: la prueba no pasa por estar vacía


def test_sede_aena_muy_lejana_igual_se_muestra():
    res = planificar(LEJOS)
    assert "AENA" not in res["ruta"]["destino"] and "AENA" in res["ruta_aena"]["destino"]
    assert res["diferencia_min"] > zona()["lejana_aena_min"] == 10
    r = ruta_de_emergencia(LEJOS)
    sede = nombre_corto(r["ruta_aena"]["destino"])
    assert (f"2. {sede}: es tu sede æna con emergencia 24 h, pero queda bastante más lejos. "
            "Si te sientes muy mal, no esperes: ve a la más rápida.") in r["mensaje"].split("\n")
    assert "dos opciones" in r["mensaje"] and LEY in r["mensaje"] and SAMU in r["mensaje"]


@pytest.fixture
def red_sin_camino_a_aena(monkeypatch):
    """La red real sin las calles que llegan a las sedes æna."""
    red = red_vial.cargar_red()
    nodos = {e["nodo"] for e in cargar("sedes_aena")["establecimientos"].values()}
    cortada = red_vial.Red(red.nodos, [[(v, m) for v, m in vecinos if v not in nodos] for vecinos in red.adj], red.meta)
    monkeypatch.setattr(red_vial, "cargar_red", lambda: cortada)


def test_sin_camino_a_ninguna_sede_aena_solo_la_principal(red_sin_camino_a_aena):
    r = ruta_de_emergencia(ORIGEN)
    assert r["ruta"]["destino"] == LOAYZA and r["ruta_aena"] is None
    assert r["mensaje"].startswith(f"Emergencia más cercana: {LOAYZA}.") and r["mensaje"].endswith(f"\n{SAMU}\n{LEY}")


def test_menor_de_edad_la_alternativa_tiene_emergencia_pediatrica():
    """La alternativa respeta el filtro pediátrico que ya tenía la ruta principal."""
    ids = servicios.sedes_elegibles("emergencia_pediatrica", "urgencia_alta")
    nombres = {cargar("sedes_aena")["establecimientos"][i]["nombre"] for i in ids}
    res = planificar(ORIGEN, grupo="bebe_menor_6m")
    assert res["ruta_aena"] and res["ruta_aena"]["destino"] in nombres


def test_solo_en_urgencia_alta_y_modo_clinica(monkeypatch):
    for nivel in ("urgencia_media", "urgencia_baja"):
        assert planificar(ORIGEN, nivel)["ruta_aena"] is None
    assert ruteo.planificar("urgencia_alta", *ORIGEN, "sis")["ruta_aena"] is None
    monkeypatch.delenv("MODO_CLINICA")
    r = ruta_de_emergencia(ORIGEN)
    assert r["ruta_aena"] is None and r["mensaje"].startswith("Emergencia más cercana: ")


def test_sin_red_de_calles_no_hay_alternativa(monkeypatch):
    monkeypatch.setattr(red_vial, "cargar_red", lambda: None)
    res = planificar(ORIGEN)
    assert res["ruta"] is not None and res["ruta_aena"] is None


@pytest.mark.parametrize("extra", [{"ubicacion_denegada": True}, {"punto": SAN_JUAN_DE_MIRAFLORES}])
def test_sin_ubicacion_o_fuera_de_zona_no_hay_alternativa(extra):
    s = nueva()
    enviar(s, "me duele el pecho")
    r = enviar(s, "", **extra)
    assert r["ruta"] is None and r["ruta_aena"] is None
    assert "dos opciones" not in r["mensaje"] and r["mensaje"].endswith(LEY)


# ---------- mensaje ----------
@pytest.mark.parametrize("vista", ["paciente", "tecnica"])
def test_mensaje_de_dos_opciones(vista):
    s = nueva()
    enviar(s, "me duele el pecho", vista=vista)
    r = enviar(s, "", punto=ORIGEN, vista=vista)
    assert r["ruta"]["destino"] == LOAYZA and r["ruta_aena"]["destino"] == AENA_SM
    assert r["mensaje"] == "\n".join([
        "Esto puede ser una emergencia. Te muestro dos opciones en el mapa:",
        f"1. {LOAYZA}: es la emergencia más rápida desde donde estás. {LEY}",
        "2. æna San Miguel: es tu sede æna con emergencia 24 h y está casi igual de cerca.",
        "Si te sientes muy mal o dudas, ve a la más rápida (la ruta en verde oscuro).",
        SAMU])
    assert "dos opciones" in r["mensaje"] and "Ley 27604" in r["mensaje"] and "SAMU 106" in r["mensaje"]
    assert not re.search(r"\d\s*min", r["mensaje"])              # sin minutos exactos


def test_mensaje_un_poco_mas_lejos():
    assert 2 <= planificar(LINCE)["diferencia_min"] <= 10
    assert "es tu sede æna con emergencia 24 h; queda un poco más lejos." in ruta_de_emergencia(LINCE)["mensaje"]


CERCA = "y está casi igual de cerca."
POCO = "; queda un poco más lejos."
BASTANTE = ", pero queda bastante más lejos. Si te sientes muy mal, no esperes: ve a la más rápida."


@pytest.mark.parametrize("diferencia, texto", [(0, " " + CERCA), (1.99, " " + CERCA), (2, POCO), (10, POCO), (10.01, BASTANTE)])
def test_frase_en_los_limites(diferencia, texto):
    assert partes_dos_opciones("A", AENA_SM, diferencia)[2] == f"2. æna San Miguel: es tu sede æna con emergencia 24 h{texto}"


GENERAL = "Si te sientes muy mal o dudas, ve a la más rápida (la ruta en verde oscuro)."


def test_sede_lejana_la_advertencia_sale_una_sola_vez():
    assert planificar(LEJOS)["diferencia_min"] > zona()["lejana_aena_min"]
    mensaje = ruta_de_emergencia(LEJOS)["mensaje"]
    assert mensaje.count("ve a la más rápida") == 1 and mensaje.count("Si te sientes muy mal") == 1
    assert GENERAL not in mensaje and BASTANTE in mensaje
    assert mensaje.endswith(f"\n{SAMU}") and LEY in mensaje


@pytest.mark.parametrize("diferencia, va_general", [(0, True), (1.99, True), (2, True), (10, True), (10.01, False)])
def test_la_linea_general_solo_falta_si_la_sede_queda_lejos(diferencia, va_general):
    partes = partes_dos_opciones("A", AENA_SM, diferencia)
    assert (GENERAL in partes) is va_general
    assert "\n".join(partes).count("ve a la más rápida") == 1


def test_nombre_corto_solo_cambia_las_sedes_aena():
    assert nombre_corto(AENA_SM) == "æna San Miguel" and nombre_corto(LOAYZA) == LOAYZA


@pytest.mark.parametrize("punto", [ORIGEN, SAN_MIGUEL, LINCE, LEJOS])
def test_las_frases_usan_el_nombre_corto_y_la_tarjeta_el_completo(punto):
    r = ruta_de_emergencia(punto)
    assert "Clínica AENA" not in r["mensaje"]
    sede = r["ruta_aena"] or r["ruta"]
    assert sede["destino"].startswith("Clínica AENA - Sede ")          # la tarjeta se dibuja con `destino`


def test_mensaje_cuando_la_sede_aena_es_la_mas_rapida():
    r = ruta_de_emergencia(SAN_MIGUEL)
    assert r["ruta_aena"] is None
    assert r["mensaje"] == f"Tu sede æna San Miguel es la emergencia más rápida desde donde estás.\n{LEY}\n{SAMU}"


# ---------- front ----------
def test_el_front_dibuja_las_dos_rutas():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "d.ruta_aena" in js and "#0E7C7B" in js and "#2BB3A3" in js and "dashArray" in js
    assert "`1 · ${principal.destino}`" in js and "`2 · ${aena.destino} · tu sede`" in js
    assert "más rápida" in js and "tu sede æna" in js
