import re
import pytest
from pathlib import Path
from fastapi.testclient import TestClient
from app.main import app


@pytest.fixture(autouse=True)
def apagar_llm(monkeypatch):
    from app.motor import extractor_llm
    monkeypatch.setattr(extractor_llm, "extraer", lambda texto: None)
    for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        monkeypatch.delenv(k, raising=False)


def obtener_regex_front():
    app_js = Path("static/app.js").read_text(encoding="utf-8")
    for linea in app_js.splitlines():
        if "linea.match(/^Extractor" in linea:
            # Extraer entre / y /
            match = re.search(r"linea\.match\(/(\^Extractor .*?)\/\)", linea)
            assert match, f"No se pudo extraer la regex de la línea: {linea}"
            patron = match.group(1)
            return re.compile(patron)
    raise AssertionError("No se encontró linea.match(/^Extractor en static/app.js")


MENSAJES_PRUEBA = [
    "tengo fiebre",
    "tengo algo de sangre",
    "tengo tos y algo de sangre",
    "no tengo fiebre y tengo algo de sangre",
    "tengo tos, fiebre y sangre en las heces"
]


@pytest.mark.parametrize("msg", MENSAJES_PRUEBA)
def test_contrato_extractor_front(msg):
    regex = obtener_regex_front()
    client = TestClient(app)
    r = client.post("/api/chat", json={"sesion": "s_front_" + msg[:10], "mensaje": msg, "vista": "tecnica"}).json()

    lineas_extractor = [l for l in r.get("traza", []) if l.startswith("Extractor")]
    assert len(lineas_extractor) == 1, f"Se esperaba 1 línea de Extractor, obtenidas: {lineas_extractor}"
    linea = lineas_extractor[0]

    m = regex.match(linea)
    assert m is not None, f"La regex del front no hizo match con la línea de traza: {linea!r}"

    presentes = m.group(2)
    ausentes = m.group(3)

    for g, nom in [(presentes, "presentes"), (ausentes, "ausentes")]:
        assert "[" not in g, f"'{nom}' contiene '[': {g}"
        assert "]" not in g, f"'{nom}' contiene ']': {g}"
        assert "candidatos" not in g, f"'{nom}' contiene 'candidatos': {g}"

    if "candidatos=" in linea:
        assert len(m.groups()) >= 4, f"La regex no tiene grupo para candidatos en: {linea}"
        cands_grupo = m.group(4)
        assert cands_grupo is not None, f"El grupo de candidatos es None en: {linea}"
        assert "[" not in cands_grupo and "]" not in cands_grupo

        # Limpiar comillas y corchetes como hace el frontend: replace("'", "")
        cands_limpios = cands_grupo.replace("'", "")
        cands_esperados_str = linea.split("candidatos=[")[1].rstrip("]").replace("'", "")
        assert cands_limpios == cands_esperados_str
