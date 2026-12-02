"""Saludo como mensaje completo y zona del cuerpo sin preguntas tras «¿Dónde te duele?»."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app, peticiones, sesiones
from app.motor import dialogo


@pytest.fixture(autouse=True)
def apagar_llm(monkeypatch):
    from app.motor import extractor_llm
    monkeypatch.setattr(extractor_llm, "extraer", lambda texto: None)
    for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        monkeypatch.delenv(k, raising=False)


cliente = TestClient(app)
ZONA = "Por ahora no tengo preguntas para dolor en esa zona. ¿Hay algún otro síntoma, como fiebre, tos o malestar?"


def nueva() -> str:
    return "sz_" + uuid.uuid4().hex


def enviar(sesion: str, mensaje: str) -> dict:
    peticiones.clear()
    r = cliente.post("/api/chat", json={"sesion": sesion, "mensaje": mensaje, "vista": "paciente"})
    assert r.status_code == 200, r.text
    return r.json()


def etiquetas(r: dict) -> list[str]:
    return [o["etiqueta"] for o in r["opciones"]]


SALUDO_INICIAL = ("¡Hola! Soy æry, el asistente de pre-triaje de æna. Cuéntame qué síntomas tienes o elige una opción. "
                  "Te orientaré sobre qué tan urgente es y dónde atenderte, pero no doy diagnósticos médicos. "
                  "Si es una emergencia, llama al SAMU 106.")


@pytest.mark.parametrize("vista", ["paciente", "tecnica"])
def test_el_primer_mensaje_es_exactamente_el_saludo(vista):
    peticiones.clear()
    r = cliente.post("/api/chat", json={"sesion": nueva(), "mensaje": "", "vista": vista}).json()
    assert r["mensaje"] == SALUDO_INICIAL


def test_deshacer_hasta_el_inicio_repite_el_saludo():
    s = nueva()
    enviar(s, "tengo fiebre")
    assert enviar(s, "Me equivoqué")["mensaje"].endswith(SALUDO_INICIAL)


@pytest.mark.parametrize("saludo", ["hola", "Hola!", "buenas", "Buenos días", "buenas tardes", "buenas noches", "hey"])
def test_saludo_igual_que_mensaje_vacio(saludo):
    vacio = enviar(nueva(), "")
    s = nueva()
    r = enviar(s, saludo)
    assert r["estado"] == vacio["estado"] == "SALUDO"
    assert r["mensaje"] == vacio["mensaje"] == SALUDO_INICIAL
    assert etiquetas(r)[:len(dialogo.ATAJOS)] == dialogo.ATAJOS


def test_saludo_con_sintomas_no_es_saludo():
    s = nueva()
    enviar(s, "hola, tengo fiebre")
    assert "fiebre" in sesiones[s]["presentes"] and sesiones[s]["estado"] == "TRIAJE"


def test_saludo_con_pregunta_de_alarma_pendiente_no_cambia():
    s = nueva()
    enviar(s, "tengo dolor de cabeza")
    assert sesiones[s]["pendiente"] == "dificultad_respirar"
    r = enviar(s, "hola")
    assert sesiones[s]["pregunta_intentos"]["dificultad_respirar"] == 1 and r["mensaje"].startswith("Perdona, no te entendí. ")


@pytest.mark.parametrize("zona", ["rodilla", "la espalda", "el brazo", "Pie"])
def test_zona_fuera_del_lexico_tras_donde_te_duele(zona):
    s = nueva()
    r = enviar(s, "tengo dolor")
    assert r["mensaje"] == dialogo.MENSAJE_ACLARAR["donde"]
    r = enviar(s, zona)
    assert r["mensaje"] == ZONA
    assert etiquetas(r)[:len(dialogo.ATAJOS)] == dialogo.ATAJOS


def test_zona_no_se_repite_sin_fin():
    s = nueva()
    enviar(s, "tengo dolor")
    enviar(s, "rodilla")
    r = enviar(s, "rodilla")
    assert r["mensaje"] not in (ZONA, dialogo.MENSAJE_ACLARAR["donde"])
    assert sesiones[s]["estado"] == "TRIAJE" and sesiones[s]["pendiente"] is not None   # sigue el triaje (MAX_TURNOS)


def test_me_duele_la_rodilla_directo():
    r = enviar(nueva(), "me duele la rodilla")
    assert r["mensaje"] == ZONA


def test_zona_del_lexico_sigue_igual():
    s = nueva()
    enviar(s, "tengo dolor")
    enviar(s, "Cabeza")
    assert "dolor_cabeza" in sesiones[s]["presentes"]
