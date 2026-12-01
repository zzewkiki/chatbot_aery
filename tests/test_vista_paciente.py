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
        for vs in res.get("volver_si", []):
            found_vs = contiene_termino(vs)
            assert not found_vs, f"volver_si contiene término {found_vs}: '{vs}'"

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

    if r.get("urgencia"):
        lineas_urgencia = [l for l in r.get("traza", []) if l.startswith("Urgencia")]
        assert len(lineas_urgencia) >= 1, f"No se encontró línea de traza que empiece con 'Urgencia' explicando el nivel: {r.get('traza')}"
        for lu in lineas_urgencia:
            f_lu = contiene_termino(lu)
            assert not f_lu, f"línea de urgencia en traza contiene término {f_lu}: '{lu}'"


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
            if any("Matriz síntoma-cuadro" in l for l in resp.get("traza", [])):
                vio_matriz = True
            if sesiones.get(s, {}).get("confirmando"):
                resp = enviar_req(s, "Sí, es correcto", vista="tecnica")
                if any("Matriz síntoma-cuadro" in l for l in resp.get("traza", [])):
                    vio_matriz = True
                break
            pend = sesiones.get(s, {}).get("pendiente")
            if pend is None:
                break
            resp = enviar_req(s, "no", vista="tecnica")

        for c in resp.get("cuadros", []):
            cuadros_encontrados.add(c)

    assert len(cuadros_encontrados) >= 5, f"Solo se alcanzaron {len(cuadros_encontrados)} cuadros: {cuadros_encontrados}"
    assert vio_matriz, "No se encontró ninguna línea de traza con 'Matriz síntoma-cuadro'"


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
                break
            pend = sesiones.get(s, {}).get("pendiente")
            if pend is None:
                break
            resp = enviar_req(s, "no", vista="paciente")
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
                break
            pend = sesiones.get(s, {}).get("pendiente")
            if pend is None:
                break
            if not pregunto_por_que:
                r_pq = enviar_req(s, "¿Por qué?", vista="paciente")
                validar_respuesta_paciente(r_pq)
                pregunto_por_que = True
            resp = enviar_req(s, "no", vista="paciente")
            validar_respuesta_paciente(resp)


def test_5_vista_por_defecto_y_validacion():
    # Sin el campo vista se comporta como paciente
    s1 = "s_def_1"
    r1 = enviar_req(s1, "fiebre, tos, dolor muscular")
    validar_respuesta_paciente(r1)

    # vista='otra' devuelve 422
    peticiones.clear()
    r_bad = cliente.post("/api/chat", json={"sesion": "s_bad", "mensaje": "hola", "vista": "otra"})
    assert r_bad.status_code == 422


def test_6_niveles_no_contienen_terminos():
    niveles = cargar("niveles")["niveles"]
    for nid, n in niveles.items():
        for campo in ("accion", "cuando"):
            val = n.get(campo, "")
            found = contiene_termino(val)
            assert not found, f"Nivel {nid} {campo} contiene término {found}: '{val}'"


def test_7_razon_urgencia_incluye_edad_cuando_determina_riesgo():
    # Caso 1: Gastroenteritis con bebé (<6 meses) en vista paciente
    # Inicialmente diarrea y vómitos
    s_bebe = "s_bebe_gastro"
    r = enviar_req(s_bebe, "tengo diarrea líquida y vómitos", vista="paciente")
    validar_respuesta_paciente(r)

    # Responder al triaje hasta llegar a la pregunta de grupo de edad y elegir bebé
    for _ in range(20):
        if r.get("estado") in ("DERIVACION", "SEGURO", "UBICACION") and r.get("resultado") is not None:
            break
        opts = [o.get("etiqueta") for o in r.get("opciones", [])]
        if "Sí, es correcto" in opts:
            r = enviar_req(s_bebe, "Sí, es correcto", vista="paciente")
        elif "Bebé (menos de 6 meses)" in opts:
            r = enviar_req(s_bebe, "Bebé (menos de 6 meses)", vista="paciente")
        elif "No" in opts:
            r = enviar_req(s_bebe, "no", vista="paciente")
        elif r.get("opciones"):
            r = enviar_req(s_bebe, r["opciones"][0]["valor"], vista="paciente")
        else:
            break
        validar_respuesta_paciente(r)

    assert r.get("urgencia") == "urgencia_media"
    lineas_urg = [l for l in r.get("traza", []) if l.startswith("Urgencia")]
    assert len(lineas_urg) >= 1
    lu = lineas_urg[0]
    assert "edad" in lu.lower(), f"La línea de urgencia no contiene la palabra 'edad': '{lu}'"
    assert not contiene_termino(lu), f"La línea contiene términos de enfermedad: '{lu}'"

    # Caso 2: Adulto de 5 a 59 años con los mismos síntomas
    # No tiene literales de edad en hechos que determinen riesgo, por lo que no contiene "edad"
    s_adulto = "s_adulto_gastro"
    r2 = enviar_req(s_adulto, "tengo diarrea líquida y vómitos", vista="paciente")
    validar_respuesta_paciente(r2)

    for _ in range(20):
        if r2.get("estado") in ("DERIVACION", "SEGURO", "UBICACION") and r2.get("resultado") is not None:
            break
        opts = [o.get("etiqueta") for o in r2.get("opciones", [])]
        if "Sí, es correcto" in opts:
            r2 = enviar_req(s_adulto, "Sí, es correcto", vista="paciente")
        elif "Persona de 18 a 59 años" in opts:
            r2 = enviar_req(s_adulto, "Persona de 18 a 59 años", vista="paciente")
        elif "No" in opts:
            r2 = enviar_req(s_adulto, "no", vista="paciente")
        elif r2.get("opciones"):
            r2 = enviar_req(s_adulto, r2["opciones"][0]["valor"], vista="paciente")
        else:
            break
        validar_respuesta_paciente(r2)

    assert r2.get("urgencia") == "urgencia_baja"
    lineas_urg2 = [l for l in r2.get("traza", []) if l.startswith("Urgencia")]
    assert len(lineas_urg2) >= 1
    lu2 = lineas_urg2[0]
    assert "edad" not in lu2.lower(), f"La línea de urgencia para adulto no debería contener 'edad': '{lu2}'"
    assert not contiene_termino(lu2), f"La línea contiene términos de enfermedad: '{lu2}'"


