"""Pruebas de MODO_CLINICA: seguro asumido en modo clínica."""
import pytest
from app.main import sesiones
from tests.ayudas import enviar, hasta_conclusion, nueva


@pytest.fixture(autouse=True)
def apagar_llm(monkeypatch):
    from app.motor import extractor_llm
    monkeypatch.setattr(extractor_llm, "extraer", lambda texto: None)
    for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        monkeypatch.delenv(k, raising=False)


def _llegar_a_media(sesion: str, vista: str = "tecnica") -> dict:
    # Dengue: fiebre + dolor de ojos + dolor muscular -> urgencia media
    r = enviar(sesion, "tengo fiebre", vista=vista)
    for _ in range(40):
        pendiente = sesiones[sesion]["pendiente"]
        if pendiente is None:
            if sesiones[sesion]["confirmando"]:
                return enviar(sesion, "Sí, es correcto", vista=vista)
            return r
        if pendiente == "grupo_edad":
            resp = "Persona de 18 a 59 años"
        elif pendiente in ("dolor_ojos", "dolor_muscular"):
            resp = "si"
        else:
            resp = "no"
        r = enviar(sesion, resp, vista=vista)
    raise AssertionError("el triaje no terminó")


def test_modo_clinica_encendido_urgencia_media_salta_seguro(monkeypatch):
    """1) Flag encendida, urgencia media: no aparece la pregunta '¿qué seguro tienes?',

    estado no pasa por SEGURO, pregunta directamente ubicación.
    """
    monkeypatch.setenv("MODO_CLINICA", "1")
    s = nueva()
    r = _llegar_a_media(s)

    assert r["urgencia"] == "urgencia_media"
    assert r["estado"] == "UBICACION"
    assert "¿qué seguro tienes?" not in r["mensaje"]
    assert "Comparte tu ubicación" in r["mensaje"]
    etiquetas = [o["etiqueta"] for o in r["opciones"]]
    assert "Compartir mi ubicación" in etiquetas


def test_modo_clinica_traza_honesta_vista_paciente_y_tecnica(monkeypatch):
    """2) Flag encendida: la traza en vista paciente y en vista técnica contiene

    'Seguro asumido: convenio de la clínica (modo demostración)'.
    """
    monkeypatch.setenv("MODO_CLINICA", "1")
    texto_traza = "Seguro asumido: convenio de la clínica (modo demostración)"

    # Vista técnica
    s_tec = nueva()
    r_tec = _llegar_a_media(s_tec, vista="tecnica")
    assert any(texto_traza in linea for linea in r_tec["traza"]), f"No encontrado en vista técnica: {r_tec['traza']}"

    # Vista paciente
    s_pac = nueva()
    r_pac = _llegar_a_media(s_pac, vista="paciente")
    assert any(texto_traza in linea for linea in r_pac["traza"]), f"No encontrado en vista paciente: {r_pac['traza']}"


def test_modo_clinica_apagado_pregunta_seguro_normalmente(monkeypatch):
    """3) Flag apagada: pregunta el seguro normalmente (estado SEGURO)."""
    monkeypatch.delenv("MODO_CLINICA", raising=False)
    s = nueva()
    r = _llegar_a_media(s)

    assert r["urgencia"] == "urgencia_media"
    assert r["estado"] == "SEGURO"
    assert "¿qué seguro tienes?" in r["mensaje"]
    etiquetas = [o["etiqueta"] for o in r["opciones"]]
    assert "SIS" in etiquetas
    assert "EPS o seguro privado" in etiquetas


def test_modo_clinica_encendido_urgencia_alta_igual_que_apagado(monkeypatch):
    """4) Flag encendida, urgencia alta: se comporta exactamente igual que con flag apagada

    (ubicación de emergencia directa, Ley 27604).
    """
    # Con flag apagada
    monkeypatch.delenv("MODO_CLINICA", raising=False)
    s_off = nueva()
    r_off = enviar(s_off, "me duele el pecho")

    # Con flag encendida
    monkeypatch.setenv("MODO_CLINICA", "1")
    s_on = nueva()
    r_on = enviar(s_on, "me duele el pecho")

    assert r_on["urgencia"] == "urgencia_alta"
    assert r_on["estado"] == "UBICACION"
    assert r_on["estado"] == r_off["estado"]
    assert r_on["mensaje"] == r_off["mensaje"]
    assert [o["etiqueta"] for o in r_on["opciones"]] == [o["etiqueta"] for o in r_off["opciones"]]
    assert any("emergencia: no se pregunta el seguro, Ley 27604" in l for l in r_on["traza"])
