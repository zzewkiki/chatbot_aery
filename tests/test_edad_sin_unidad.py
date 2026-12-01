import pytest
from fastapi.testclient import TestClient

from app.main import app, peticiones, sesiones


@pytest.fixture(autouse=True)
def apagar_llm(monkeypatch):
    from app.motor import extractor_llm
    monkeypatch.setattr(extractor_llm, "extraer", lambda texto: None)
    for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        monkeypatch.delenv(k, raising=False)


cliente = TestClient(app)


def enviar(sesion: str, mensaje: str) -> dict:
    peticiones.clear()
    r = cliente.post("/api/chat", json={"sesion": sesion, "mensaje": mensaje, "vista": "tecnica"})
    assert r.status_code == 200, r.text
    return r.json()


def llegar_a_grupo_edad(sesion: str):
    # Con diarrea y vómitos, pregunta dificultad_respirar, luego dolor_pecho, luego grupo_edad
    enviar(sesion, "tengo diarrea líquida y vómitos")
    enviar(sesion, "no")  # dificultad_respirar
    r = enviar(sesion, "no")  # dolor_pecho
    assert sesiones[sesion]["pendiente"] == "grupo_edad"
    return r


@pytest.mark.parametrize("frase, gid_esperado", [
    ("23", "persona_18_59"),
    ("tengo 23", "persona_18_59"),
    ("persona de 23", "persona_18_59"),
    ("para mí tengo 23", "persona_18_59"),
    ("23 años", "persona_18_59"),
    ("23 añitos", "persona_18_59"),
    ("70", "persona_60_mas"),
    ("tengo 70", "persona_60_mas"),
    ("3", "nino_menor_5"),
    ("5 meses", "bebe_menor_6m"),
    ("8 meses", "nino_menor_5"),
])
def test_edad_aceptada_cuando_pendiente_grupo_edad(frase, gid_esperado):
    sesion = f"s_edad_ok_{frase.replace(' ', '_')}"
    llegar_a_grupo_edad(sesion)
    r = enviar(sesion, frase)
    assert sesiones[sesion]["grupo"] == gid_esperado
    assert "grupo_edad" not in (sesiones[sesion].get("pendiente") or "")
    assert any(f"Grupo de edad: {gid_esperado}" in l for l in r.get("traza", []))


@pytest.mark.parametrize("frase", [
    "0",
    "-5",
    "125",
    "23 y 30",
    "hace 23",
    "23 de gestacion",
    "23 días",
    "23 semanas",
    "hola",
    "no sé",
])
def test_edad_rechazada_cuando_invalida(frase):
    sesion = f"s_edad_bad_{frase.replace(' ', '_')}"
    llegar_a_grupo_edad(sesion)
    r = enviar(sesion, frase)
    # Debe seguir pendiente o rechazar
    assert sesiones[sesion]["grupo"] is None
    assert sesiones[sesion]["pendiente"] == "grupo_edad"
