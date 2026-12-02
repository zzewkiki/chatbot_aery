"""Tono cercano sin cambiar la lógica: acuses deterministas, progreso, resumen en persona neutra y cierre empático.
Los textos de seguridad y los de alarma/emergencia no cambian."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.conversacion.sesion import AVISO, LEY_EMERGENCIAS
from app.datos import pregunta
from app.main import app, peticiones, sesiones
from app.motor import dialogo


@pytest.fixture(autouse=True)
def apagar_llm(monkeypatch):
    from app.motor import extractor_llm
    monkeypatch.setattr(extractor_llm, "extraer", lambda texto: None)
    for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        monkeypatch.delenv(k, raising=False)


cliente = TestClient(app)


def nueva() -> str:
    return "calido_" + uuid.uuid4().hex


def enviar(sesion: str, mensaje: str = "", **extra) -> dict:
    peticiones.clear()
    r = cliente.post("/api/chat", json={"sesion": sesion, "mensaje": mensaje, "vista": "paciente", **extra})
    assert r.status_code == 200, r.text
    return r.json()


def recorrido(inicio: str, respuestas: list[str]) -> list[str]:
    s = nueva()
    mensajes = [enviar(s, inicio)["mensaje"]]
    mensajes += [enviar(s, m)["mensaje"] for m in respuestas]
    return mensajes


# ---------- acuse determinista ----------
def test_acuse_rota_por_turno_y_nunca_al_azar():
    assert [dialogo.acuse(n) for n in (1, 2, 3, 5)] == ["Entendido. ", "Bien, anotado. ", "De acuerdo. ", "Entendido. "]
    assert dialogo.acuse(4) == "Gracias. " + dialogo.PROGRESO + " " and dialogo.acuse(8).endswith(dialogo.PROGRESO + " ")


def test_misma_conversacion_mismos_textos():
    respuestas = ["no", "no", "Persona de 18 a 59 años", "no", "no"]
    assert recorrido("tengo dolor de cabeza", respuestas) == recorrido("tengo dolor de cabeza", respuestas)


def test_primera_pregunta_sin_acuse_y_la_siguiente_con_acuse():
    s = nueva()
    r = enviar(s, "tengo dolor de cabeza")
    assert r["mensaje"] == pregunta("dificultad_respirar")                       # primera pregunta: sin acuse
    r = enviar(s, "no")
    assert r["mensaje"] == dialogo.acuse(sesiones[s]["turnos"]) + pregunta("dolor_pecho")


def test_aviso_de_progreso_en_el_cuarto_turno():
    s = nueva()
    enviar(s, "tengo dolor de cabeza")
    r = None
    while sesiones[s]["turnos"] < 4:
        r = enviar(s, "Persona de 18 a 59 años" if sesiones[s]["pendiente"] == "grupo_edad" else "no")
    assert dialogo.PROGRESO in r["mensaje"]


def test_no_te_entendi_sin_acuse():
    s = nueva()
    enviar(s, "tengo dolor de cabeza")
    enviar(s, "no")
    r = enviar(s, "mmm")
    assert r["mensaje"] == "Perdona, no te entendí. " + pregunta("dolor_pecho")


# ---------- sin acuse ni cierre tras una alarma ----------
def test_alarma_directa_sin_acuse_ni_cierre():
    s = nueva()
    enviar(s, "tengo dolor de cabeza")
    r = enviar(s, "sí")                                      # dificultad para respirar: alarma
    assert r["urgencia"] == "urgencia_alta"
    assert r["mensaje"].startswith("Signo de alarma detectado. Acude a EMERGENCIAS ahora o llama al SAMU 106.")
    assert not any(a.strip() in r["mensaje"] for a in dialogo.ACUSES) and dialogo.CIERRE_EMPATICO not in r["mensaje"]


def test_pregunta_de_candidato_de_alarma_sin_acuse():
    s = nueva()
    enviar(s, "tengo fiebre")
    enviar(s, "no")
    r = enviar(s, "y algo de opresion")
    assert sesiones[s]["pendiente"] == sesiones[s]["candidato_alarma"]
    assert not any(r["mensaje"].startswith(a.strip()) for a in dialogo.ACUSES)


# ---------- resumen en persona neutra ----------
def test_resumen_persona_neutra():
    t = dialogo.texto_resumen({"fiebre", "tos"}, {"dolor_pecho"}, "Persona de 60 años o más")
    assert t == ("Esto es lo que entendí: hay fiebre y tos. No hay dolor en el pecho. "
                 "La consulta es para una persona de 60 años o más. ¿Es correcto?")
    assert dialogo.texto_resumen(set(), set(), None) == "Esto es lo que entendí: no se mencionaron síntomas. ¿Es correcto?"


def test_resumen_largo_resume_las_alarmas_descartadas():
    t = dialogo.texto_resumen({"tos"}, {"fiebre", "diarrea", "congestion_nasal", "dificultad_respirar", "dolor_pecho"}, None)
    assert t == ("Esto es lo que entendí: hay tos. No hay congestión nasal, diarrea ni fiebre, "
                 "y se descartaron los signos de alarma que pregunté. ¿Es correcto?")


def test_resumen_del_flujo_sin_segunda_persona():
    s = nueva()
    r = enviar(s, "tengo tos")
    for _ in range(15):
        if sesiones[s]["confirmando"]:
            break
        r = enviar(s, "Persona de 18 a 59 años" if sesiones[s]["pendiente"] == "grupo_edad" else "no")
    m = r["mensaje"]
    assert m.startswith("Esto es lo que entendí: hay tos.") and m.endswith("¿Es correcto?")
    assert not any(p in m for p in ("tienes", "mencionaste", "NO tienes"))


# ---------- textos de seguridad intactos ----------
def test_textos_de_seguridad_intactos():
    assert AVISO == "Esto es orientación, no un diagnóstico. Ante una emergencia llama al SAMU 106."
    assert LEY_EMERGENCIAS == ("Por ley, toda emergencia debe ser atendida en cualquier establecimiento, "
                               "sin importar tu seguro (Ley 27604).")
    r = enviar(nueva(), "me duele el pecho")
    assert "SAMU 106" in r["mensaje"] and LEY_EMERGENCIAS in r["mensaje"]
    assert "Esto es orientación, no un diagnóstico." in r["mensaje"]


def test_resultado_no_alarma_con_cierre_empatico_e_indicacion_intacta():
    from app.datos import niveles
    s = nueva()
    r = enviar(s, "tengo tos")
    for _ in range(15):
        if sesiones[s]["confirmando"]:
            break
        r = enviar(s, "Persona de 18 a 59 años" if sesiones[s]["pendiente"] == "grupo_edad" else "no")
    r = enviar(s, "Sí, es correcto")
    assert r["urgencia"] in ("urgencia_media", "urgencia_baja")
    assert r["mensaje"].startswith(dialogo.CIERRE_EMPATICO)
    assert niveles()[r["urgencia"]]["accion"] in r["mensaje"] and AVISO in r["mensaje"]


def test_sin_confirmar_muestra_nombre_legible_no_id():
    t = dialogo.texto_resumen({"dolor_cabeza"}, set(), None, sin_confirmar={"grupo_edad"})
    assert "Sin confirmar: la edad." in t and "grupo edad" not in t and "grupo_edad" not in t
