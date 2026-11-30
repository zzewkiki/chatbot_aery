"""Pruebas de terminación y cotas de turnos de la conversación.

Demostración de la cota (MAX_TURNOS + 2k):
1. La altura máxima del árbol de decisiones del triaje está acotada por MAX_TURNOS (12 turnos).
2. Cada uno de los k síntomas candidatos de alarma admite como máximo 2 preguntas de aclaración antes de resolverse (sí/no/precaución).
3. Por el principio de adición, la longitud máxima de cualquier rama de interrogatorio no puede superar MAX_TURNOS + 2k (12 + 2*6 = 24 turnos).
"""
import pytest
from app.main import MAX_TURNOS, sesiones
from app.motor.extractor_keywords import AMBIGUAS_ALARMA, _frases
from tests.ayudas import nueva, enviar


def calcular_k_y_cota() -> tuple[int, int]:
    """Calcula dinámicamente k y la cota teórica a partir del código, nunca a mano."""
    frases = _frases()
    sintomas_candidatos = set()
    for w in AMBIGUAS_ALARMA:
        for f, sid in frases:
            if f == [w]:
                sintomas_candidatos.add(sid)
    k = len(sintomas_candidatos)
    cota = MAX_TURNOS + 2 * k
    return k, cota


# -----------------------------------------------------------------------------
# 1. PEOR CASO: MENSAJE CON TODAS LAS PALABRAS AMBIGUAS + RESPUESTAS SIN SENTIDO
# -----------------------------------------------------------------------------
def test_peor_caso_todas_palabras_ambiguas_alarma():
    """Un mensaje con todas las palabras ambiguas encola los k candidatos. Con 20 respuestas
    sin sentido ('aajá', 'no sé', 'xyz', ''), la conversación concluye dentro de MAX_TURNOS + 2k."""
    k, cota = calcular_k_y_cota()
    assert k == 6
    assert cota == 24

    sesion = nueva()
    mensaje_todas = " ".join(sorted(AMBIGUAS_ALARMA))
    r_inicial = enviar(sesion, mensaje_todas)
    assert sesiones[sesion]["estado"] == "TRIAJE"
    assert len(sesiones[sesion]["candidatos"]) == k

    respuestas = [r_inicial]
    respuestas_sin_sentido = ["aajá", "no sé", "xyz", ""] * 5

    for m in respuestas_sin_sentido:
        r = enviar(sesion, m)
        respuestas.append(r)
        if sesiones[sesion]["confirmando"] or r["estado"] in ("DERIVACION", "UBICACION"):
            break

    # Debe alcanzar estado terminal (confirmando o derivación/ubicación) dentro de la cota
    assert sesiones[sesion]["confirmando"] or r["estado"] in ("DERIVACION", "UBICACION")
    assert len(respuestas) <= cota


# -----------------------------------------------------------------------------
# 2. 20 RESPUESTAS SIN SENTIDO A PREGUNTA NORMAL DEL ÁRBOL
# -----------------------------------------------------------------------------
def test_20_respuestas_sin_sentido_a_pregunta_normal():
    """Respuestas sin sentido partiendo de triaje normal alcanzan estado terminal dentro de la cota."""
    k, cota = calcular_k_y_cota()
    sesion = nueva()
    r_inicial = enviar(sesion, "tengo fiebre")

    respuestas = [r_inicial]
    respuestas_sin_sentido = ["aajá", "no sé", "xyz", ""] * 5

    for m in respuestas_sin_sentido:
        r = enviar(sesion, m)
        respuestas.append(r)
        if sesiones[sesion]["confirmando"] or r["estado"] in ("DERIVACION", "UBICACION"):
            break

    assert sesiones[sesion]["confirmando"] or r["estado"] in ("DERIVACION", "UBICACION")
    assert len(respuestas) <= cota


# -----------------------------------------------------------------------------
# 3. CANDIDATOS PENDIENTES NO SE PIERDEN AL LLEGAR A MAX_TURNOS
# -----------------------------------------------------------------------------
def test_candidatos_pendientes_no_se_pierden_al_llegar_a_max_turnos():
    """Si hay un candidato pendiente de alarma al alcanzar el tope de turnos,
    no se descarta silenciosamente: se asume presente por precaución y deriva."""
    sesion = nueva()
    enviar(sesion, "tengo fiebre y mi pecho de pollo")
    s = sesiones[sesion]
    assert "dolor_pecho" in s["candidatos"]

    # Simular que la conversación consumió turnos hasta MAX_TURNOS - 1
    s["turnos"] = MAX_TURNOS - 1
    r = enviar(sesion, "no sé")

    # Al ser dolor_pecho un candidato de alarma, no se pierde ni queda en None:
    # al cumplirse MAX_TURNOS se asume presente por precaución y deriva
    assert s["estado"] in ("DERIVACION", "UBICACION")
    assert "dolor_pecho" in s["presentes"]
    assert any("precauci" in t.lower() for t in r["traza"])


# -----------------------------------------------------------------------------
# 4. UN CANDIDATO RESPONDIDO «NO» NO REENTRA ANTE MENSAJE POSTERIOR
# -----------------------------------------------------------------------------
def test_candidato_respondido_no_no_reentra():
    """Un síntoma candidato que fue respondido con 'no' queda en ausentes y NO reingresa
    a la cola de candidatos si un mensaje posterior repite la palabra ambigua."""
    sesion = nueva()
    enviar(sesion, "ayer me dio algo en el pecho")
    s = sesiones[sesion]
    assert "dolor_pecho" in s["candidatos"]

    # Responder 'no': dolor_pecho pasa a ausentes
    enviar(sesion, "no")
    assert "dolor_pecho" in s["ausentes"]
    assert "dolor_pecho" not in s["candidatos"]

    # Mensaje posterior repite la palabra ambigua "pecho"
    enviar(sesion, "mi pecho de pollo")
    assert "dolor_pecho" not in s["candidatos"]
    assert "dolor_pecho" in s["ausentes"]
    assert "dolor_pecho" not in s["presentes"]
