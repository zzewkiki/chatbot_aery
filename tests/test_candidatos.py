"""Pruebas de casos borde para candidatos, dudas, reinicio de consulta y excepciones de alarma.
LLM apagado por defecto mediante fixture.
"""
import pytest
from app import datos
from app.main import app, sesiones, MAX_TURNOS
from app.motor import extractor, extractor_keywords as kw, extractor_llm
from app.motor.extractor_keywords import es_si
from app.schemas import Extraccion
from tests.ayudas import nueva, enviar, respuesta_a


@pytest.fixture(autouse=True)
def apagar_llm(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.setattr(extractor_llm, "extraer", lambda texto: None)


# -----------------------------------------------------------------------------
# 1. REINICIO DE CONSULTA EN LA MISMA SESIÓN (AMBAS RAMAS)
# -----------------------------------------------------------------------------
def test_reinicio_consulta_en_misma_sesion_con_sintomas():
    """Partiendo de dos candidatos, confirmar el primero deriva. Al completar ubicación se pasa a DERIVACION.
    Un mensaje con síntomas inicia nueva consulta: candidatos, candidato_alarma y candidato_intentos quedan vacíos."""
    sesion = nueva()
    enviar(sesion, "tengo algo de opresion y algo de sangre")
    assert sesiones[sesion]["candidatos"] == ["dolor_pecho", "sangrado"]

    # Confirmar dolor_pecho deriva a emergencias (UBICACION) con sangrado aún en candidatos
    r_si = enviar(sesion, "sí")
    assert r_si["estado"] == "UBICACION"
    assert "sangrado" in sesiones[sesion]["candidatos"]

    # Completar paso ubicación para llegar al estado final DERIVACION
    r_ub = enviar(sesion, ubicacion_denegada=True)
    assert r_ub["estado"] == "DERIVACION"
    assert "sangrado" in sesiones[sesion]["candidatos"]

    # Mensaje con síntomas en la misma sesión reinicia consulta
    r_reinicia = enviar(sesion, "tengo fiebre")
    assert r_reinicia["estado"] == "TRIAJE"
    assert any("nueva consulta" in t.lower() for t in r_reinicia["traza"])
    assert sesiones[sesion]["candidatos"] == []
    assert sesiones[sesion]["candidato_alarma"] is None
    assert sesiones[sesion]["candidato_intentos"] == {}
    assert "sangrado" not in sesiones[sesion]["presentes"]
    assert "sangrado" not in sesiones[sesion]["ausentes"]


def test_reinicio_consulta_en_misma_sesion_sin_sintomas():
    """Partiendo de candidatos y derivación completa, un mensaje sin síntomas reinicia y responde
    'Empecemos una nueva consulta'. Candidatos quedan vacíos y el viejo no se pregunta."""
    sesion = nueva()
    enviar(sesion, "tengo algo de opresion y algo de sangre")
    enviar(sesion, "sí")
    enviar(sesion, ubicacion_denegada=True)
    assert sesiones[sesion]["estado"] == "DERIVACION"
    assert "sangrado" in sesiones[sesion]["candidatos"]

    # Mensaje sin síntomas para reiniciar
    r_reinicia = enviar(sesion, "hola")
    assert r_reinicia["estado"] == "SALUDO"
    assert "Empecemos una nueva consulta" in r_reinicia["mensaje"]
    assert sesiones[sesion]["candidatos"] == []
    assert sesiones[sesion]["candidato_alarma"] is None
    assert sesiones[sesion]["candidato_intentos"] == {}


# -----------------------------------------------------------------------------
# 2. ME EQUIVOQUÉ DURANTE CANDIDATO Y DESDE DERIVACIÓN
# -----------------------------------------------------------------------------
def test_deshacer_durante_candidato_y_desde_derivacion():
    """«Me equivoqué» restaura correctamente la pila de estados sin dejar candidatos corruptos."""
    sesion = nueva()
    enviar(sesion, "tengo fiebre y mi pecho de pollo")
    s = sesiones[sesion]
    assert s["candidatos"] == ["dolor_pecho"]
    assert s["candidato_alarma"] == "dolor_pecho"

    # Deshacer vuelve a antes de preguntar el candidato
    r_deshace = enviar(sesion, "me equivoqué")
    assert any("se restaura" in t.lower() for t in r_deshace["traza"])

    # Ahora probar llegar a derivación con otro candidato pendiente y luego deshacer
    sesion2 = nueva()
    enviar(sesion2, "tengo algo de opresion y algo de sangre")
    enviar(sesion2, "sí")
    s2 = sesiones[sesion2]
    assert s2["estado"] == "UBICACION"

    r_deshace2 = enviar(sesion2, "me equivoqué")
    assert any("se deshizo una respuesta que había dado alarma" in t.lower() for t in r_deshace2["traza"])
    assert s2["estado"] == "TRIAJE"


# -----------------------------------------------------------------------------
# 3. EN DERIVACIÓN Y UBICACIÓN NO SE ENCOLAN CANDIDATOS NUEVOS
# -----------------------------------------------------------------------------
def test_no_se_preguntan_candidatos_en_derivacion_ni_ubicacion():
    """Mensajes con palabras ambiguas en UBICACION o DERIVACION no agregan candidatos."""
    sesion = nueva()
    enviar(sesion, "me duele el pecho")
    s = sesiones[sesion]
    assert s["estado"] == "UBICACION"

    # Enviar mensaje con palabras ambiguas mientras está en UBICACION
    enviar(sesion, "mi pecho de pollo y tengo algo de sangre")
    assert s["candidatos"] == []
    assert s["candidato_alarma"] is None


# -----------------------------------------------------------------------------
# 4. STUB DE LLM: PRESENTE SUPRIME CANDIDATO, AUSENTE LO MANTIENE
# -----------------------------------------------------------------------------
def test_stub_llm_presente_y_ausente(monkeypatch):
    """El LLM marcando presente evita el candidato; marcando ausente NO lo suprime (las alarmas se preservan)."""
    # Caso presente
    monkeypatch.setattr(extractor_llm, "extraer", lambda txt: Extraccion(presentes={"dolor_pecho"}))
    extr1, _ = extractor.extraer("mi pecho de pollo")
    assert "dolor_pecho" in extr1.presentes
    assert "dolor_pecho" not in extr1.candidatos

    # Caso ausente: el LLM no puede vetar la alarma de keywords
    monkeypatch.setattr(extractor_llm, "extraer", lambda txt: Extraccion(ausentes={"dolor_pecho"}))
    extr2, _ = extractor.extraer("mi pecho de pollo")
    assert "dolor_pecho" not in extr2.presentes
    assert "dolor_pecho" in extr2.candidatos


# -----------------------------------------------------------------------------
# 5. RESPUESTA «NO, PERO MI PECHO DE POLLO» CON PREGUNTA PENDIENTE
# -----------------------------------------------------------------------------
def test_respuesta_negativa_con_candidato_adicional():
    """«no, pero mi pecho de pollo» responde 'no' a la pregunta previa y encola el candidato."""
    sesion = nueva()
    enviar(sesion, "tengo fiebre")
    s = sesiones[sesion]
    pend = s["pendiente"]  # dificultad_respirar
    assert pend == "dificultad_respirar"

    r = enviar(sesion, "no, pero mi pecho de pollo")
    assert "dificultad_respirar" in s["ausentes"]
    assert "dolor_pecho" in s["candidatos"]
    assert s["pendiente"] == "dolor_pecho"


# -----------------------------------------------------------------------------
# 6. DUDAS EN PREGUNTA NO DE ALARMA («NO SÉ» X5 A TOS)
# -----------------------------------------------------------------------------
def test_dudas_en_pregunta_no_alarma_hasta_confirmacion():
    """Ante 'no sé' reiterado en una pregunta no de alarma, tras 2 repeticiones se asume ausente
    y se refleja como 'Sin confirmar: ...' en el mensaje de confirmación."""
    sesion = nueva()
    enviar(sesion, "tengo fiebre")
    while sesiones[sesion].get("pendiente") != "tos":
        p = sesiones[sesion].get("pendiente")
        enviar(sesion, respuesta_a(p))

    s = sesiones[sesion]
    assert s["pendiente"] == "tos"

    # Envío 1: repetición 1
    r1 = enviar(sesion, "no se")
    assert s["pendiente"] == "tos"

    # Envío 2: repetición 2
    r2 = enviar(sesion, "no se")
    assert s["pendiente"] == "tos"

    # Envío 3: 3.er intento -> pasa a ausentes y sin_confirmar, avanza a dolor_ojos
    r3 = enviar(sesion, "no se")
    assert "tos" in s["ausentes"]
    assert "tos" in s["sin_confirmar"]
    assert s["pendiente"] == "dolor_ojos"

    # Envío 4: repetición de dolor_ojos
    r4 = enviar(sesion, "no se")
    assert s["pendiente"] == "dolor_ojos"

    # Envío 5: alcanza MAX_TURNOS (12) -> dolor_ojos pasa a ausente y sin_confirmar, pide confirmación
    r5 = enviar(sesion, "no se")
    assert s["confirmando"] is True
    assert "tos" in s["sin_confirmar"]
    assert "dolor_ojos" in s["sin_confirmar"]
    assert "Sin confirmar:" in r5["mensaje"]
    assert "tos" in r5["mensaje"]
    assert "NO tienes: tos" not in r5["mensaje"]


# -----------------------------------------------------------------------------
# 7. ALARMA DEL ÁRBOL CON DUDA REITERADA DERIVA POR PRECAUCIÓN
# -----------------------------------------------------------------------------
def test_alarma_del_arbol_con_duda_reiterada_deriva_por_precaucion():
    """Una pregunta de alarma directa del árbol ('dificultad_respirar') ante dos respuestas
    de duda se asume presente por precaución y deriva a emergencias."""
    sesion = nueva()
    enviar(sesion, "tengo fiebre")
    s = sesiones[sesion]
    assert s["pendiente"] == "dificultad_respirar"

    # 1.ª respuesta ambigua: repite
    r1 = enviar(sesion, "no sé")
    assert s["pendiente"] == "dificultad_respirar"
    assert s["estado"] == "TRIAJE"

    # 2.ª respuesta ambigua: asume presente por precaución
    r2 = enviar(sesion, "no sé")
    assert s["estado"] == "UBICACION"
    assert r2["urgencia"] == "urgencia_alta"
    assert "dificultad_respirar" in s["presentes"]
    assert any("precauci" in t.lower() for t in r2["traza"])
    assert "precauci" in r2["mensaje"].lower()


# -----------------------------------------------------------------------------
# 8. PENDIENTE DE ALARMA AL LLEGAR A MAX_TURNOS DERIVA POR PRECAUCIÓN
# -----------------------------------------------------------------------------
def test_pendiente_alarma_al_tope_de_turnos_deriva_por_precaucion():
    """Si al alcanzar MAX_TURNOS el síntoma pendiente es una alarma, se asume presente por precaución."""
    sesion = nueva()
    enviar(sesion, "tengo fiebre")
    s = sesiones[sesion]
    assert s["pendiente"] == "dificultad_respirar"

    # Forzar turnos a MAX_TURNOS - 1 para que el siguiente mensaje alcance el tope
    s["turnos"] = MAX_TURNOS - 1
    r = enviar(sesion, "xyz respuesta no entendida")
    assert s["estado"] == "UBICACION"
    assert r["urgencia"] == "urgencia_alta"
    assert "dificultad_respirar" in s["presentes"]
    assert any("precauci" in t.lower() for t in r["traza"])


# -----------------------------------------------------------------------------
# 9. CASOS UNITARIOS DE es_si
# -----------------------------------------------------------------------------
def test_es_si_casos_unitarios():
    assert es_si("ajá") is True
    assert es_si("aajá") is None
    assert es_si("no se") is None
    assert es_si("no, se me pasó") is False
    assert es_si("si") is True
    assert es_si("no") is False


# -----------------------------------------------------------------------------
# 10. PECHO/POLLO Y BOTONES DE ACLARACIÓN
# -----------------------------------------------------------------------------
def test_pecho_pollo_y_botones_aclaracion():
    # 'pecho/pollo' y 'mi pecho/pollo' siguen siendo candidato de dolor_pecho
    extr1, _ = extractor.extraer("pecho/pollo")
    assert "dolor_pecho" in extr1.candidatos
    assert "dolor_pecho" not in extr1.presentes

    extr2, _ = extractor.extraer("mi pecho/pollo")
    assert "dolor_pecho" in extr2.candidatos
    assert "dolor_pecho" not in extr2.presentes

    # Etiquetas de botones de aclaración funcionan directo como presentes
    extr3, _ = extractor.extraer("Pecho")
    assert "dolor_pecho" in extr3.presentes

    extr4, _ = extractor.extraer("Cuerpo/músculos")
    assert "dolor_muscular" in extr4.presentes
