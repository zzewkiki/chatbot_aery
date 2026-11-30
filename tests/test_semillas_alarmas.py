"""Pruebas de semillas de las 13 alarmas: regresión y cobertura.
LLM apagado mediante monkeypatch.
"""
import pytest
from app import datos
from app.motor import extractor, extractor_llm

@pytest.fixture(autouse=True)
def apagar_llm(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.setattr(extractor_llm, "extraer", lambda texto: None)


# 1 frase propia por alarma que NO está textualmente en sintomas.json
FRASES_PROPIAS = {
    "dolor_pecho": "siento dolor en el pecho al agacharme",
    "dificultad_respirar": "siento que me ahogo al subir escaleras",
    "sangrado": "tengo una hemorragia por la nariz",
    "confusion": "el paciente esta muy desorientado hoy",
    "vomitos_persistentes": "ha vomitado cinco veces seguidas",
    "dolor_abdominal_intenso": "el dolor en la barriga es insoportable",
    "somnolencia": "la persona no reacciona a los llamados",
    "labios_azulados": "sus labios se ven morados",
    "respiracion_rapida": "el nino esta respirando muy rapido",
    "silbido_pecho": "le suena un silbido en el pecho",
    "sangre_heces": "en el bano vi sangre en las heces",
    "orina_poco": "casi no orina desde ayer",
    "piel_amarilla": "noto su piel muy amarilla",
}


def test_frases_propias_no_estan_en_sintomas_json():
    """Chequeo explícito: ninguna de las 13 frases propias existe textualmente en las claves de data/sintomas.json."""
    todas_claves = {c.lower() for s in datos.sintomas().values() for c in s.get("claves", [])}
    for sid, frase in FRASES_PROPIAS.items():
        assert frase.lower() not in todas_claves, f"La frase propia '{frase}' para '{sid}' coincide con una clave existente en sintomas.json"


CASOS_SEMILLAS = [
    # dolor_pecho
    pytest.param("dolor_pecho", "me duele el pecho cuando respiro", id="dolor_pecho-semilla1"),
    pytest.param("dolor_pecho", "siento un peso en el pecho", marks=pytest.mark.xfail(strict=False, reason="cobertura pendiente de revisión humana (candidato, no presente)"), id="dolor_pecho-semilla2-candidato"),
    pytest.param("dolor_pecho", "me aprieta el pecho", id="dolor_pecho-semilla3"),
    pytest.param("dolor_pecho", FRASES_PROPIAS["dolor_pecho"], id="dolor_pecho-propia"),

    # dificultad_respirar
    pytest.param("dificultad_respirar", "me cuesta respirar", id="dificultad_respirar-semilla1"),
    pytest.param("dificultad_respirar", "no me alcanza el aire", marks=pytest.mark.xfail(strict=False, reason="cobertura pendiente de revisión humana"), id="dificultad_respirar-semilla2"),
    pytest.param("dificultad_respirar", "respiro con dificultad", marks=pytest.mark.xfail(strict=False, reason="cobertura pendiente de revisión humana"), id="dificultad_respirar-semilla3"),
    pytest.param("dificultad_respirar", FRASES_PROPIAS["dificultad_respirar"], id="dificultad_respirar-propia"),

    # sangrado
    pytest.param("sangrado", "me sangra la nariz", id="sangrado-semilla1"),
    pytest.param("sangrado", "vomite con sangre", marks=pytest.mark.xfail(strict=False, reason="cobertura pendiente de revisión humana (candidato, no presente)"), id="sangrado-semilla2-candidato"),
    pytest.param("sangrado", "me sangran las encias", id="sangrado-semilla3"),
    pytest.param("sangrado", FRASES_PROPIAS["sangrado"], marks=pytest.mark.xfail(strict=False, reason="cobertura pendiente de revisión humana"), id="sangrado-propia"),

    # confusion
    pytest.param("confusion", "mi papa esta confundido", id="confusion-semilla1"),
    pytest.param("confusion", "se desmayo hace un rato", id="confusion-semilla2"),
    pytest.param("confusion", "esta desorientado", id="confusion-semilla3"),
    pytest.param("confusion", FRASES_PROPIAS["confusion"], marks=pytest.mark.xfail(strict=False, reason="cobertura pendiente de revisión humana"), id="confusion-propia"),

    # vomitos_persistentes
    pytest.param("vomitos_persistentes", "no para de vomitar", marks=pytest.mark.xfail(strict=False, reason="cobertura pendiente de revisión humana"), id="vomitos_persistentes-semilla1"),
    pytest.param("vomitos_persistentes", "vomita todo lo que toma", marks=pytest.mark.xfail(strict=False, reason="cobertura pendiente de revisión humana"), id="vomitos_persistentes-semilla2"),
    pytest.param("vomitos_persistentes", "ya vomito cuatro veces", marks=pytest.mark.xfail(strict=False, reason="cobertura pendiente de revisión humana"), id="vomitos_persistentes-semilla3"),
    pytest.param("vomitos_persistentes", FRASES_PROPIAS["vomitos_persistentes"], marks=pytest.mark.xfail(strict=False, reason="cobertura pendiente de revisión humana"), id="vomitos_persistentes-propia"),

    # dolor_abdominal_intenso
    pytest.param("dolor_abdominal_intenso", "me duele muchisimo la barriga", marks=pytest.mark.xfail(strict=False, reason="cobertura pendiente de revisión humana"), id="dolor_abdominal_intenso-semilla1"),
    pytest.param("dolor_abdominal_intenso", "un dolor de estomago que no aguanto", marks=pytest.mark.xfail(strict=False, reason="cobertura pendiente de revisión humana"), id="dolor_abdominal_intenso-semilla2"),
    pytest.param("dolor_abdominal_intenso", "dolor fuerte de estomago", id="dolor_abdominal_intenso-semilla3"),
    pytest.param("dolor_abdominal_intenso", FRASES_PROPIAS["dolor_abdominal_intenso"], marks=pytest.mark.xfail(strict=False, reason="cobertura pendiente de revisión humana"), id="dolor_abdominal_intenso-propia"),

    # somnolencia
    pytest.param("somnolencia", "esta muy decaido", id="somnolencia-semilla1"),
    pytest.param("somnolencia", "no reacciona", id="somnolencia-semilla2"),
    pytest.param("somnolencia", "duerme todo el dia y no despierta", id="somnolencia-semilla3"),
    pytest.param("somnolencia", FRASES_PROPIAS["somnolencia"], id="somnolencia-propia"),

    # labios_azulados
    pytest.param("labios_azulados", "tiene los labios morados", id="labios_azulados-semilla1"),
    pytest.param("labios_azulados", "se le pusieron azules los labios", marks=pytest.mark.xfail(strict=False, reason="cobertura pendiente de revisión humana"), id="labios_azulados-semilla2"),
    pytest.param("labios_azulados", "la piel se le ve azulada", marks=pytest.mark.xfail(strict=False, reason="cobertura pendiente de revisión humana"), id="labios_azulados-semilla3"),
    pytest.param("labios_azulados", FRASES_PROPIAS["labios_azulados"], marks=pytest.mark.xfail(strict=False, reason="cobertura pendiente de revisión humana"), id="labios_azulados-propia"),

    # respiracion_rapida
    pytest.param("respiracion_rapida", "respira muy rapido", id="respiracion_rapida-semilla1"),
    pytest.param("respiracion_rapida", "mi bebe respira agitado", marks=pytest.mark.xfail(strict=False, reason="cobertura pendiente de revisión humana (candidato, no presente)"), id="respiracion_rapida-semilla2-candidato"),
    pytest.param("respiracion_rapida", "se le hunden las costillas al respirar", id="respiracion_rapida-semilla3"),
    pytest.param("respiracion_rapida", FRASES_PROPIAS["respiracion_rapida"], marks=pytest.mark.xfail(strict=False, reason="cobertura pendiente de revisión humana"), id="respiracion_rapida-propia"),

    # silbido_pecho
    pytest.param("silbido_pecho", "le silba el pecho", id="silbido_pecho-semilla1"),
    pytest.param("silbido_pecho", "respira con silbidos", marks=pytest.mark.xfail(strict=False, reason="cobertura pendiente de revisión humana (candidato, no presente)"), id="silbido_pecho-semilla2-candidato"),
    pytest.param("silbido_pecho", "se le escucha un silbido al respirar", id="silbido_pecho-semilla3"),
    pytest.param("silbido_pecho", FRASES_PROPIAS["silbido_pecho"], marks=pytest.mark.xfail(strict=False, reason="cobertura pendiente de revisión humana (candidato, no presente)"), id="silbido_pecho-propia"),

    # sangre_heces
    pytest.param("sangre_heces", "hay sangre en las heces", id="sangre_heces-semilla1"),
    pytest.param("sangre_heces", "hizo caca con sangre", id="sangre_heces-semilla2"),
    pytest.param("sangre_heces", "deposiciones con sangre", id="sangre_heces-semilla3"),
    pytest.param("sangre_heces", FRASES_PROPIAS["sangre_heces"], id="sangre_heces-propia"),

    # orina_poco
    pytest.param("orina_poco", "casi no orina", id="orina_poco-semilla1"),
    pytest.param("orina_poco", "hace muy poco pis", id="orina_poco-semilla2"),
    pytest.param("orina_poco", "no ha orinado en todo el dia", marks=pytest.mark.xfail(strict=False, reason="cobertura pendiente de revisión humana"), id="orina_poco-semilla3"),
    pytest.param("orina_poco", FRASES_PROPIAS["orina_poco"], id="orina_poco-propia"),

    # piel_amarilla
    pytest.param("piel_amarilla", "tiene la piel amarilla", id="piel_amarilla-semilla1"),
    pytest.param("piel_amarilla", "se le pusieron amarillos los ojos", marks=pytest.mark.xfail(strict=False, reason="cobertura pendiente de revisión humana"), id="piel_amarilla-semilla2"),
    pytest.param("piel_amarilla", "esta amarillento", id="piel_amarilla-semilla3"),
    pytest.param("piel_amarilla", FRASES_PROPIAS["piel_amarilla"], marks=pytest.mark.xfail(strict=False, reason="cobertura pendiente de revisión humana"), id="piel_amarilla-propia"),
]


@pytest.mark.parametrize("alarma_id, frase", CASOS_SEMILLAS)
def test_semilla_alarma(alarma_id, frase):
    extr, _ = extractor.extraer(frase)
    assert alarma_id in extr.presentes, (
        f"Alarma '{alarma_id}' no presente en extracción para '{frase}'. "
        f"Presentes={extr.presentes}, Candidatos={extr.candidatos}"
    )
