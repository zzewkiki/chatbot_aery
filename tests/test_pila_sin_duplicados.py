import pytest
from app.main import sesiones
from tests.ayudas import enviar, nueva


@pytest.fixture(autouse=True)
def apagar_llm(monkeypatch):
    from app.motor import extractor_llm
    monkeypatch.setattr(extractor_llm, "extraer", lambda texto: None)
    for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        monkeypatch.delenv(k, raising=False)


def test_1_ubicacion_asdf_no_duplica_pila():
    s = nueva()
    enviar(s, "me duele el pecho")
    enviar(s, "sí")
    assert sesiones[s]["estado"] == "UBICACION"

    n = len(sesiones[s]["pila"])
    for _ in range(5):
        enviar(s, "asdf")

    # A lo sumo una copia nueva
    assert len(sesiones[s]["pila"]) <= n + 1


def test_2_reproduccion_bug_deshacer_en_derivacion():
    s = nueva()
    enviar(s, "hace días me duele la garganta, tengo escalofríos y mucho moco")
    enviar(s, "un poco")
    enviar(s, "pero ahora mismo no")
    assert sesiones[s]["estado"] == "UBICACION"

    enviar(s, "", ubicacion_denegada=True)
    assert sesiones[s]["estado"] == "DERIVACION"

    enviar(s, "Me equivoqué")
    r2 = enviar(s, "Me equivoqué")
    assert sesiones[s]["estado"] == "TRIAJE"


def test_3_regresion_triaje_crece_pila():
    s = nueva()
    enviar(s, "tengo fiebre")
    n = len(sesiones[s]["pila"])
    enviar(s, "mmm")
    # La pila crece en 1 porque difieren turnos y pregunta_intentos
    assert len(sesiones[s]["pila"]) == n + 1


def test_4_ubicacion_25_asdf_conserva_triaje():
    s = nueva()
    enviar(s, "tengo fiebre")
    enviar(s, "me duele el pecho")
    assert sesiones[s]["estado"] == "UBICACION"

    for _ in range(25):
        enviar(s, "asdf")

    # La pila sigue conteniendo al menos un snapshot con estado TRIAJE
    estados_en_pila = [snap["estado"] for snap in sesiones[s]["pila"]]
    assert "TRIAJE" in estados_en_pila
