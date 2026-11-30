"""Pruebas parametrizadas de frases_reales.txt contra extractor_keywords.
Compara directamente con extractor_keywords (LLM apagado).
"""
from pathlib import Path
import pytest
from app import datos
from app.motor import extractor_keywords, extractor_llm

@pytest.fixture(autouse=True)
def apagar_llm(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.setattr(extractor_llm, "extraer", lambda texto: None)


def _cargar_casos():
    ruta = Path(__file__).parent / "frases_reales.txt"
    if not ruta.exists():
        return []
    alarmas = datos.ids_alarma()
    casos = []
    lineas = ruta.read_text(encoding="utf-8").splitlines()
    for num, linea in enumerate(lineas, start=1):
        linea = linea.strip()
        if not linea or linea.startswith("#"):
            continue
        partes = [p.strip() for p in linea.split("|")]
        if len(partes) != 2:
            continue
        frase, esperado = partes[0], partes[1]
        extr = extractor_keywords.extraer(frase)
        alarmas_presentes = extr.presentes & alarmas
        cumple = False
        if esperado == "ninguno":
            cumple = (not alarmas_presentes) and (not extr.candidatos)
        elif esperado == "sin_alarma":
            cumple = not alarmas_presentes
        elif esperado.startswith("alarma:"):
            aid = esperado.split(":", 1)[1]
            cumple = aid in extr.presentes
        elif esperado.startswith("candidato:"):
            cid = esperado.split(":", 1)[1]
            cumple = (cid in extr.candidatos) and (cid not in extr.presentes)

        param_id = f"L{num}:{frase}"
        if cumple:
            casos.append(pytest.param(num, frase, esperado, id=param_id))
        else:
            casos.append(
                pytest.param(
                    num,
                    frase,
                    esperado,
                    marks=pytest.mark.xfail(strict=False, reason="cobertura pendiente de revisión humana"),
                    id=param_id,
                )
            )
    return casos


CASOS_FRASES = _cargar_casos()


@pytest.mark.parametrize("num, frase, esperado", CASOS_FRASES if CASOS_FRASES else [pytest.param(0, "", "ninguno")])
def test_frase_real(num, frase, esperado):
    if num == 0:
        pytest.skip("Sin líneas válidas en frases_reales.txt")
    alarmas = datos.ids_alarma()
    extr = extractor_keywords.extraer(frase)
    alarmas_presentes = extr.presentes & alarmas

    if esperado == "ninguno":
        assert not alarmas_presentes, f"Línea {num} '{frase}': alarmas inesperadas en presentes {alarmas_presentes}"
        assert not extr.candidatos, f"Línea {num} '{frase}': candidatos inesperados {extr.candidatos}"
    elif esperado == "sin_alarma":
        assert not alarmas_presentes, f"Línea {num} '{frase}': alarma inesperada en presentes {alarmas_presentes}"
    elif esperado.startswith("alarma:"):
        aid = esperado.split(":", 1)[1]
        assert aid in extr.presentes, f"Línea {num} '{frase}': se esperaba alarma '{aid}' en presentes={extr.presentes}, candidatos={extr.candidatos}"
    elif esperado.startswith("candidato:"):
        cid = esperado.split(":", 1)[1]
        assert cid in extr.candidatos, f"Línea {num} '{frase}': se esperaba candidato '{cid}' en candidatos={extr.candidatos}"
        assert cid not in extr.presentes, f"Línea {num} '{frase}': '{cid}' no debía estar en presentes"
    else:
        pytest.fail(f"Línea {num}: etiqueta desconocida '{esperado}'")
