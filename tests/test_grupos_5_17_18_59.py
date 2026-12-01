"""Pruebas para la partición de grupos de edad 5-17 y 18-59 (Fase 2b)."""
import pytest

from app import datos
from app.main import sesiones
from app.motor import edad, verificacion
from tests.ayudas import enviar, nueva


@pytest.fixture(autouse=True)
def apagar_llm(monkeypatch):
    from app.motor import extractor_llm
    monkeypatch.setattr(extractor_llm, "extraer", lambda texto: None)
    for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        monkeypatch.delenv(k, raising=False)


def test_toda_edad_0_a_1500_meses_cae_en_un_solo_grupo():
    grupos = datos.grupos_edad()
    for meses in range(0, 1501):
        pertenece = [
            gid for gid, g in grupos.items()
            if g["desde_meses"] <= meses and (g["hasta_meses"] is None or meses < g["hasta_meses"])
        ]
        assert len(pertenece) == 1, f"Edad {meses} meses pertenece a {pertenece}"
        assert edad.grupo_de_meses(meses) == pertenece[0]


def test_fronteras_215_y_216_meses():
    assert edad.grupo_de_meses(215) == "persona_5_17"
    assert edad.grupo_de_meses(216) == "persona_18_59"


@pytest.mark.parametrize("texto, gid_esperado", [
    ("12 años", "persona_5_17"),
    ("17 años", "persona_5_17"),
    ("18 años", "persona_18_59"),
])
def test_edades_en_anos_reconocen_5_17_y_18_59(texto, gid_esperado):
    gid, _ = edad.reconocer(texto)
    assert gid == gid_esperado


def test_23_sin_unidad_en_pregunta_grupo_edad_da_18_59():
    sesion = nueva()
    enviar(sesion, "tengo diarrea líquida y vómitos")
    enviar(sesion, "no")  # dificultad_respirar
    enviar(sesion, "no")  # dolor_pecho
    assert sesiones[sesion]["pendiente"] == "grupo_edad"
    enviar(sesion, "23")
    assert sesiones[sesion]["grupo"] == "persona_18_59"


def test_estoy_embarazada_asigna_persona_18_59():
    sesion = nueva()
    enviar(sesion, "estoy embarazada y tengo fiebre")
    assert sesiones[sesion]["grupo"] == "persona_18_59"


def test_i14_particion_edades_ok():
    assert verificacion.i14_particion_edades(datos.grupos_edad(), set(datos.factores())) == []
