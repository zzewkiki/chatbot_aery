import pytest
from app.main import sesiones
from app.motor import dialogo, extractor_keywords as kw
from tests.ayudas import enviar, nueva, respuesta_a


@pytest.fixture(autouse=True)
def apagar_llm(monkeypatch):
    from app.motor import extractor_llm
    monkeypatch.setattr(extractor_llm, "extraer", lambda texto: None)
    for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        monkeypatch.delenv(k, raising=False)


def llegar_a_confirmando():
    s = nueva()
    r = enviar(s, "tengo tos")
    for _ in range(20):
        if sesiones.get(s, {}).get("confirmando"):
            break
        pend = sesiones[s].get("pendiente")
        r = enviar(s, respuesta_a(pend))
    assert sesiones[s].get("confirmando") is True
    return s


def test_1_confirmar_con_sangre_luego_no():
    s = llegar_a_confirmando()
    r = enviar(s, "Sí, es correcto, pero tengo un poco de sangre")
    assert sesiones[s]["estado"] == "TRIAJE"
    assert r.get("urgencia") is None
    assert sesiones[s]["pendiente"] == "sangrado"

    # Luego responder "no"
    r2 = enviar(s, "no")
    assert sesiones[s]["confirmando"] is True
    assert "sangrado" in sesiones[s]["ausentes"]
    assert sesiones[s]["candidatos"] == []

    # Luego "Sí, es correcto" concluye con urgencia_media
    r3 = enviar(s, "Sí, es correcto")
    assert r3.get("urgencia") == "urgencia_media"


def test_2_confirmar_con_sangre_luego_si():
    s = llegar_a_confirmando()
    r = enviar(s, "Sí, es correcto, pero tengo un poco de sangre")
    assert sesiones[s]["estado"] == "TRIAJE"
    assert r.get("urgencia") is None
    assert sesiones[s]["pendiente"] == "sangrado"

    # Responder "sí" a la pregunta
    r2 = enviar(s, "sí")
    assert r2.get("urgencia") == "urgencia_alta"
    assert sesiones[s]["estado"] == "UBICACION"
    assert "sangrado" in sesiones[s]["presentes"]


def test_3_confirmar_a_secas_regresion():
    s = llegar_a_confirmando()
    r = enviar(s, "Sí, es correcto")
    assert r.get("urgencia") is not None
    assert r.get("urgencia") in ("urgencia_baja", "urgencia_media", "urgencia_alta")


def test_4_no_pero_antes_si_tenia_sangre():
    s = llegar_a_confirmando()
    r = enviar(s, "no, pero antes sí tenía sangre")
    assert sesiones[s]["pendiente"] == "sangrado"
    assert r.get("urgencia") is None


@pytest.mark.parametrize("w", sorted(list(kw.AMBIGUAS_ALARMA)))
def test_5_invariante_confirmar_con_palabra_alarma(w):
    s = llegar_a_confirmando()
    r = enviar(s, f"Sí, es correcto, pero también {w}")
    if sesiones[s].get("candidatos"):
        assert sesiones[s]["estado"] == "TRIAJE"
        assert sesiones[s]["pendiente"] == sesiones[s]["candidatos"][0]


def test_6_boton_correccion_silbido_pecho():
    s = llegar_a_confirmando()
    sesiones[s]["presentes"].add("silbido_pecho")
    sesiones[s]["ausentes"].discard("dolor_pecho")
    sesiones[s]["correccion_modo"] = "elegir"

    texto_btn = dialogo.texto_quitar("silbido_pecho")
    r = enviar(s, texto_btn)

    assert "silbido_pecho" in sesiones[s]["ausentes"]
    assert "dolor_pecho" not in sesiones[s].get("candidatos", [])
    assert not any("Candidato de alarma detectado" in t for t in r.get("traza", []))


MENSAJES_CASO_7 = [
    "tengo algo de opresion y algo de sangre",
    "no", "no", "no", "no", "no", "no", "no"
]


@pytest.mark.parametrize("n", range(1, 9))
def test_7_deshacer_con_cola(n):
    s = nueva()
    for m in MENSAJES_CASO_7[:n]:
        enviar(s, m)
    enviar(s, "Me equivoqué")

    st = sesiones[s]
    if st.get("confirmando"):
        assert st.get("candidatos") == []
    if st.get("candidatos"):
        assert st.get("pendiente") == st["candidatos"][0]
