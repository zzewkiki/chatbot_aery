"""No preguntar embarazo cuando no aplica: edad exacta menor de 12 años o texto que indica sexo masculino.
Los intervalos de data/grupos_edad.json no cambian (I14)."""
import uuid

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
    r = cliente.post("/api/chat", json={"sesion": sesion, "mensaje": mensaje, "vista": "paciente"})
    assert r.status_code == 200, r.text
    return r.json()


def preguntas_hechas(inicio: str, edad_si_pregunta: str = "30") -> list[str]:
    """Pendientes que aparecen respondiendo «no» a todo (y la edad, si se pregunta) hasta el resumen."""
    s = "emb_" + uuid.uuid4().hex
    enviar(s, inicio)
    vistas = []
    for _ in range(20):
        p = sesiones[s]["pendiente"]
        if p is None:
            break
        vistas.append(p)
        enviar(s, edad_si_pregunta if p == "grupo_edad" else "no")
    return vistas


@pytest.mark.parametrize("inicio", ["niño de 6 años con fiebre", "mi hija de 8 años tiene tos", "mi esposo de 40 tiene tos"])
def test_no_pregunta_embarazo(inicio):
    hechas = preguntas_hechas(inicio, edad_si_pregunta="40")
    assert hechas and "embarazo" not in hechas


@pytest.mark.parametrize("inicio, edad", [("mi hija de 15 años tiene tos", "15"),
                                          ("Niño o adolescente (5 a 17 años)", "15"),
                                          ("tengo tos por el frío", "30")])
def test_si_pregunta_embarazo(inicio, edad):
    assert "embarazo" in preguntas_hechas(inicio, edad_si_pregunta=edad)


def test_motivos():
    from app.motor import edad
    assert edad.motivo_sin_embarazo("niño de 6 años", 72)
    assert edad.motivo_sin_embarazo("mi esposo tiene tos", None)
    assert edad.motivo_sin_embarazo("él tiene fiebre", None)
    assert edad.motivo_sin_embarazo("me duele el pecho", None) is None
    assert edad.motivo_sin_embarazo("mi hija de 15 años", 180) is None
