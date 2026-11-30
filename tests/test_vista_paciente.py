import json
import re
import unicodedata
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.datos import cargar, sintomas
from app.main import app, peticiones, sesiones


@pytest.fixture(autouse=True)
def apagar_llm(monkeypatch):
    from app.motor import extractor_llm
    monkeypatch.setattr(extractor_llm, "extraer", lambda texto: None)
    for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        monkeypatch.delenv(k, raising=False)


cliente = TestClient(app)


def sin_tildes(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn").lower()


def cargar_terminos() -> set[str]:
    p = Path(__file__).resolve().parent.parent / "data" / "cuadros.json"
    with open(p, encoding="utf-8") as f:
        cuadros = json.load(f)["cuadros"]
    terminos = set()
    for cid, c in cuadros.items():
        terminos.add(sin_tildes(cid))
        nombre = c.get("nombre", "")
        for frag in re.split(r"\(|\)|\/|\s+o\s+", nombre):
            frag = frag.strip()
            if frag:
                terminos.add(sin_tildes(frag))
        for k, v in c.items():
            if k.startswith("cie10") and isinstance(v, str):
                terminos.add(sin_tildes(v.strip()))
    return terminos


TERMINOS = cargar_terminos()


def contiene_termino(texto: str) -> list[str]:
    if not texto:
        return []
    texto_norm = sin_tildes(texto)
    return [t for t in TERMINOS if re.search(rf"\b{re.escape(t)}\b", texto_norm)]


def frase_de_regla(r: dict) -> str:
    sintomas_data = sintomas()
    partes = []
    for lit in r["si"]:
        if lit.startswith("~"):
            sid = lit[1:]
            partes.append(f"sin {sintomas_data[sid]['claves'][0]}")
        else:
            partes.append(sintomas_data[lit]["claves"][0])
    return ", ".join(partes)


def enviar_req(sesion: str, mensaje: str = "", **extra) -> dict:
    peticiones.clear()
    cuerpo = {"sesion": sesion, "mensaje": mensaje, **extra}
    r = cliente.post("/api/chat", json=cuerpo)
    assert r.status_code == 200, r.text
    return r.json()


def validar_respuesta_paciente(r: dict):
    assert r.get("cuadros") == [], f"cuadros no está vacío: {r.get('cuadros')}"
    res = r.get("resultado")
    if res:
        assert res.get("cuadro") is None, f"resultado.cuadro no es None: {res.get('cuadro')}"
        assert res.get("cie10") is None, f"resultado.cie10 no es None: {res.get('cie10')}"
        assert res.get("cuidados") == [], f"resultado.cuidados no está vacío: {res.get('cuidados')}"

    found_msg = contiene_termino(r.get("mensaje", ""))
    assert not found_msg, f"mensaje contiene término {found_msg}: {r.get('mensaje')}"

    for o in r.get("opciones", []):
        f_etq = contiene_termino(o.get("etiqueta", ""))
        assert not f_etq, f"opción etiqueta contiene término {f_etq}: {o}"
        f_val = contiene_termino(o.get("valor", ""))
        assert not f_val, f"opción valor contiene término {f_val}: {o}"

    for linea in r.get("traza", []):
        f_tr = contiene_termino(linea)
        assert not f_tr, f"traza contiene término {f_tr}: '{linea}'"


def test_1_y_2_control_positivo_vista_tecnica():
    reglas = cargar("reglas")["reglas"]
    reglas_r = [r for r in reglas if r["id"].startswith("R")]

    cuadros_encontrados = set()
    vio_matriz = False

    for r in reglas_r:
        s = f"s_tec_{r['id']}"
        frase = frase_de_regla(r)
        resp = enviar_req(s, frase, vista="tecnica")

        for _ in range(30):
            if sesiones.get(s, {}).get("confirmando"):
                resp = enviar_req(s, "Sí, es correcto", vista="tecnica")

            if resp.get("cuadros"):
                for c in resp["cuadros"]:
                    cuadros_encontrados.add(c)
            for linea in resp.get("traza", []):
                if "Matriz" in linea:
                    vio_matriz = True

            if resp.get("estado") == "DERIVACION":
                break
            if not resp.get("opciones"):
                break
            resp = enviar_req(s, resp["opciones"][0]["valor"], vista="tecnica")

    assert len(cuadros_encontrados) >= 5, f"Solo se encontraron {len(cuadros_encontrados)} cuadros en vista tecnica"
    assert vio_matriz, "No se encontró 'Matriz' en la traza de vista técnica"


def test_3_vista_paciente_sin_enfermedades():
    reglas = cargar("reglas")["reglas"]
    reglas_r = [r for r in reglas if r["id"].startswith("R")]

    for r in reglas_r:
        s = f"s_pac_{r['id']}"
        frase = frase_de_regla(r)
        resp = enviar_req(s, frase, vista="paciente")
        validar_respuesta_paciente(resp)

        for _ in range(30):
            if sesiones.get(s, {}).get("confirmando"):
                resp = enviar_req(s, "Sí, es correcto", vista="paciente")
                validar_respuesta_paciente(resp)

            if resp.get("estado") == "DERIVACION":
                break
            if not resp.get("opciones"):
                break
            resp = enviar_req(s, resp["opciones"][0]["valor"], vista="paciente")
            validar_respuesta_paciente(resp)


def test_4_vista_paciente_con_por_que():
    reglas = cargar("reglas")["reglas"]
    reglas_r = [r for r in reglas if r["id"].startswith("R")]

    for r in reglas_r:
        s = f"s_pq_{r['id']}"
        frase = frase_de_regla(r)
        resp = enviar_req(s, frase, vista="paciente")
        validar_respuesta_paciente(resp)

        pregunto_por_que = False
        for _ in range(30):
            if sesiones.get(s, {}).get("confirmando"):
                resp = enviar_req(s, "Sí, es correcto", vista="paciente")
                validar_respuesta_paciente(resp)

            if resp.get("estado") == "DERIVACION":
                break

            opciones = resp.get("opciones", [])
            if not opciones:
                break

            pq_opt = next((o for o in opciones if "¿Por qué" in o.get("etiqueta", "") or "¿Por qué" in o.get("valor", "")), None)
            if pq_opt and not pregunto_por_que:
                resp_pq = enviar_req(s, pq_opt["valor"], vista="paciente")
                validar_respuesta_paciente(resp_pq)
                pregunto_por_que = True

            resp = enviar_req(s, opciones[0]["valor"], vista="paciente")
            validar_respuesta_paciente(resp)


def test_5_vista_por_defecto_y_validacion():
    s = "s_default_vista"
    r = enviar_req(s, "tengo fiebre")
    validar_respuesta_paciente(r)

    r_inv = cliente.post("/api/chat", json={"sesion": "s_inv", "mensaje": "hola", "vista": "invalida"})
    assert r_inv.status_code == 422


def test_6_niveles_no_contienen_terminos():
    niveles = cargar("niveles")["niveles"]
    for nivel, info in niveles.items():
        assert not contiene_termino(nivel), f"Nivel {nivel} contiene término"
        assert not contiene_termino(info.get("nombre", "")), f"Nombre de nivel {nivel} contiene término"
        assert not contiene_termino(info.get("accion", "")), f"Acción de nivel {nivel} contiene término"
