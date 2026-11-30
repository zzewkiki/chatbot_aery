"""Tests exhaustivos de la Fase 0.7b: extractor de palabras clave y manejo de candidatos.
Garantiza que el extractor opere sin red y con LLM inactivo (LLM_API_KEY vacía).
"""
import os
import pytest
from pathlib import Path
from fastapi.testclient import TestClient

from app import datos
from app.main import app, sesiones, MAX_TURNOS
from app.motor import extractor, extractor_keywords as kw, extractor_llm
from tests.ayudas import nueva, enviar


@pytest.fixture(autouse=True)
def sin_llm(monkeypatch):
    """Garantiza que ningún test use red ni LLM real."""
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.setattr(extractor_llm, "extraer", lambda texto: None)


# ==============================================================================
# 1. CASOS NEGATIVOS (FRASES COTIDIANAS SIN ALARMA DIRECTA)
# ==============================================================================
@pytest.mark.parametrize("frase", [
    "mucho gusto",
    "hola buenas tardes",
    "hola doctor",
    "tengo buen gusto",
])
def test_frases_cotidianas_sin_sintomas(frase):
    extr, _ = extractor.extraer(frase)
    assert not (extr.presentes & datos.ids_alarma()), f"Alarma falsa detectada en '{frase}'"
    assert "perdida_olfato" not in extr.presentes, f"Falso positivo de perdida_olfato en '{frase}'"
    assert not extr.candidatos, f"Candidato inesperado en '{frase}'"


@pytest.mark.parametrize("frase, candidato_esperado", [
    ("mi pecho de pollo", "dolor_pecho"),
    ("analisis de sangre", "sangrado"),
    ("dia muy agitado", "respiracion_rapida"),
    ("siento un silbido", "silbido_pecho"),
    ("estoy muy decaido hoy", "somnolencia"),
    ("tengo un leve ahogo", "dificultad_respirar"),
])
def test_palabras_ambiguas_quedan_como_candidatos_nunca_presentes(frase, candidato_esperado):
    extr, _ = extractor.extraer(frase)
    assert candidato_esperado not in extr.presentes, f"'{candidato_esperado}' no debe estar en presentes para '{frase}'"
    assert not (extr.presentes & datos.ids_alarma()), f"No debe haber alarma directa en '{frase}'"
    assert candidato_esperado in extr.candidatos, f"'{candidato_esperado}' debe ser candidato para '{frase}'"


# ==============================================================================
# 2. NEGACIONES EXPLÍCITAS
# ==============================================================================
@pytest.mark.parametrize("frase, sintoma_negado", [
    ("no tengo dolor de pecho", "dolor_pecho"),
    ("no me duele el pecho", "dolor_pecho"),
    ("sin sangre", "sangrado"),
    ("sin fiebre", "fiebre"),
    ("no me cuesta respirar", "dificultad_respirar"),
    ("sin dolor de cabeza", "dolor_cabeza"),
])
def test_negaciones_explicitas_no_son_candidatos_ni_presentes(frase, sintoma_negado):
    extr, _ = extractor.extraer(frase)
    assert sintoma_negado not in extr.presentes, f"'{sintoma_negado}' no debe estar en presentes para '{frase}'"
    assert sintoma_negado not in extr.candidatos, f"'{sintoma_negado}' no debe ser candidato si fue negado en '{frase}'"
    assert sintoma_negado in extr.ausentes, f"'{sintoma_negado}' debe registrarse en ausentes para '{frase}'"


# ==============================================================================
# 3. LAS 13 ALARMAS: 3 FORMULACIONES CADA UNA (AL MENOS UNA ORIGINAL)
# ==============================================================================
TRES_FORMULACIONES_ALARMAS = [
    ("dolor_pecho", ["dolor de pecho", "me aprieta el pecho", "puntadas en el pecho"]),
    ("dificultad_respirar", ["dificultad para respirar", "me falta el aire", "me cuesta respirar"]),
    ("sangrado", ["sangrado", "me sangran las encias", "boto sangre"]),
    ("confusion", ["confusion", "habla incoherencias", "perdio el conocimiento"]),
    ("vomitos_persistentes", ["vomito todo", "no paro de vomitar", "vomitos seguidos"]),
    ("dolor_abdominal_intenso", ["dolor fuerte de estomago", "dolor intenso de barriga", "dolor insoportable de barriga"]),
    ("somnolencia", ["mucho sueno", "no reacciona", "cuesta despertarlo"]),
    ("labios_azulados", ["labios morados", "labios azules", "piel azulada"]),
    ("respiracion_rapida", ["respira rapido", "respiracion muy rapida", "se le hunden las costillas"]),
    ("silbido_pecho", ["silba el pecho", "le silba el pecho", "pecho que silba"]),
    ("sangre_heces", ["sangre en las heces", "caca con sangre", "heces con sangre"]),
    ("orina_poco", ["no orina nada", "hace muy poco pis", "casi no hace pis"]),
    ("piel_amarilla", ["piel amarilla", "ojos amarillos", "piel y ojos amarillos"]),
]

@pytest.mark.parametrize("sid, formulaciones", TRES_FORMULACIONES_ALARMAS)
def test_las_13_alarmas_detectadas_con_tres_formulaciones(sid, formulaciones):
    for f in formulaciones:
        extr, _ = extractor.extraer(f)
        assert sid in extr.presentes, f"Alarma '{sid}' no detectada con formulación '{f}'"
        assert extr.presentes & datos.ids_alarma(), f"Fallo al marcar alarma con '{f}'"


# ==============================================================================
# 4. COMPORTAMIENTO DE CANDIDATOS EN CONVERSACIÓN (/api/chat)
# ==============================================================================
def test_candidato_confirmado_con_si_deriva_a_emergencia():
    sesion = nueva()
    r1 = enviar(sesion, "ayer me dio algo en el pecho")
    assert sesiones[sesion]["estado"] == "TRIAJE"
    assert "dolor_pecho" in sesiones[sesion]["candidatos"]
    r2 = enviar(sesion, "sí")
    assert r2["estado"] == "UBICACION"
    assert r2["urgencia"] == "urgencia_alta"
    assert "dolor_pecho" in sesiones[sesion]["presentes"]


def test_candidato_descartado_con_no_continua_triaje():
    sesion = nueva()
    enviar(sesion, "tengo fiebre y algo en el pecho")
    assert "dolor_pecho" in sesiones[sesion]["candidatos"]
    r2 = enviar(sesion, "no")
    assert sesiones[sesion]["estado"] == "TRIAJE"
    assert "dolor_pecho" in sesiones[sesion]["ausentes"]
    assert "dolor_pecho" not in sesiones[sesion]["candidatos"]
    assert sesiones[sesion]["candidatos"] == []


def test_candidato_ambiguo_1_vez_repite_y_2_veces_asume_presente_por_precaucion():
    sesion = nueva()
    enviar(sesion, "siento algo en el pecho")
    # 1.ª ambigüedad -> repite
    r1 = enviar(sesion, "no sé")
    assert sesiones[sesion]["estado"] == "TRIAJE"
    assert "Perdona, no te entendí bien" in r1["mensaje"]
    assert "dolor_pecho" not in sesiones[sesion]["presentes"]
    # 2.ª ambigüedad -> asume presente y deriva a emergencia
    r2 = enviar(sesion, "no sé")
    assert r2["estado"] == "UBICACION"
    assert r2["urgencia"] == "urgencia_alta"
    assert "dolor_pecho" in sesiones[sesion]["presentes"]
    assert any("precauci" in t.lower() for t in r2["traza"])
    assert "precauci" in r2["mensaje"].lower()


def test_dos_candidatos_independientes():
    sesion = nueva()
    enviar(sesion, "tengo algo de opresion y algo de sangre")
    s = sesiones[sesion]
    assert s["candidatos"] == ["dolor_pecho", "sangrado"]
    # 1.er candidato: 1 respuesta ambigua, luego 'no'
    enviar(sesion, "no sé")
    assert s["candidato_intentos"]["dolor_pecho"] == 1
    enviar(sesion, "no")
    assert "dolor_pecho" in s["ausentes"]
    assert s["candidatos"] == ["sangrado"]
    # 2.º candidato: debe empezar en 0 intentos propios
    enviar(sesion, "no sé")
    assert s["estado"] == "TRIAJE"
    assert s["candidato_intentos"]["sangrado"] == 1
    # 2.ª respuesta ambigua del 2.º candidato -> deriva a emergencia
    r_final = enviar(sesion, "no sé")
    assert r_final["estado"] == "UBICACION"
    assert r_final["urgencia"] == "urgencia_alta"
    assert "sangrado" in s["presentes"]


# ==============================================================================
# 5. TERMINACIÓN DENTRO DE LA COTA MAX_TURNOS + 2k
# ==============================================================================
def test_terminacion_con_20_respuestas_sin_sentido_a_candidato():
    sesion = nueva()
    cliente = TestClient(app)
    # Empieza con un candidato de alarma
    cliente.post("/api/chat", json={"sesion": sesion, "mensaje": "algo en el pecho"})
    # Respuestas sin sentido consecutivas
    respuestas = []
    for _ in range(25):
        r = cliente.post("/api/chat", json={"sesion": sesion, "mensaje": "bla bla bla xyz"})
        respuestas.append(r)
        if sesiones[sesion]["estado"] in ("DERIVACION", "UBICACION") or sesiones[sesion]["confirmando"]:
            break
    # Cota: MAX_TURNOS + 2*k (con k=1, máx 22 turnos; de hecho a la 2ª ambigüedad ya deriva)
    assert len(respuestas) <= MAX_TURNOS + 2 * 1
    assert sesiones[sesion]["estado"] in ("DERIVACION", "UBICACION")


def test_terminacion_con_20_respuestas_sin_sentido_a_pregunta_normal():
    sesion = nueva()
    cliente = TestClient(app)
    # Triaje normal
    cliente.post("/api/chat", json={"sesion": sesion, "mensaje": "tengo fiebre"})
    respuestas = []
    for _ in range(25):
        r = cliente.post("/api/chat", json={"sesion": sesion, "mensaje": "no sé"})
        respuestas.append(r)
        if sesiones[sesion]["confirmando"] or sesiones[sesion]["estado"] in ("DERIVACION", "UBICACION"):
            break
    # Debe terminar pidiendo confirmación o derivando dentro de MAX_TURNOS + 2k
    assert len(respuestas) <= MAX_TURNOS + 12
    assert sesiones[sesion]["confirmando"] or sesiones[sesion]["estado"] in ("DERIVACION", "UBICACION")


# ==============================================================================
# 6. ARCHIVO tests/frases_reales.txt
# ==============================================================================
def test_archivo_frases_reales():
    ruta = Path(__file__).parent / "frases_reales.txt"
    assert ruta.exists(), "El archivo tests/frases_reales.txt debe existir"
    lineas = ruta.read_text(encoding="utf-8").splitlines()
    for num, linea in enumerate(lineas, start=1):
        linea = linea.strip()
        if not linea or linea.startswith("#"):
            continue
        partes = [p.strip() for p in linea.split("|")]
        assert len(partes) == 2, f"Línea {num} mal formateada: '{linea}' (se espera 'frase | esperado')"
        frase, esperado = partes[0], partes[1]
        extr, _ = extractor.extraer(frase)
        if esperado == "ninguno":
            assert not (extr.presentes & datos.ids_alarma()), f"Línea {num} '{frase}': no debía tener alarma"
            assert not extr.candidatos, f"Línea {num} '{frase}': no debía tener candidatos"
        elif esperado.startswith("alarma:"):
            alarma_id = esperado.split(":", 1)[1]
            assert alarma_id in extr.presentes, f"Línea {num} '{frase}': debía tener alarma '{alarma_id}'"
        elif esperado.startswith("candidato:"):
            cand_id = esperado.split(":", 1)[1]
            assert cand_id in extr.candidatos, f"Línea {num} '{frase}': debía tener candidato '{cand_id}'"
            assert cand_id not in extr.presentes, f"Línea {num} '{frase}': no debía tener alarma directa"
        else:
            pytest.fail(f"Línea {num}: esperado desconocido '{esperado}'")
