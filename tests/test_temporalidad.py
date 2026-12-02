"""Temporalidad: «hace 3 días tuve» no es un «no te entendí». Solo síntomas que no son de alarma; la alarma no cambia.

DECISIÓN CLÍNICA PENDIENTE DE VALIDAR: "tuve X hace N días" sin estado actual se trata como aclaración (ni presente ni
ausente). Ver app/motor/temporalidad.py."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.datos import pregunta
from app.main import app, peticiones, sesiones


@pytest.fixture(autouse=True)
def apagar_llm(monkeypatch):
    from app.motor import extractor_llm
    monkeypatch.setattr(extractor_llm, "extraer", lambda texto: None)
    for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        monkeypatch.delenv(k, raising=False)


cliente = TestClient(app)


def nueva() -> str:
    return "temp_" + uuid.uuid4().hex


def enviar(sesion: str, mensaje: str) -> dict:
    peticiones.clear()
    r = cliente.post("/api/chat", json={"sesion": sesion, "mensaje": mensaje, "vista": "paciente"})
    assert r.status_code == 200, r.text
    return r.json()


def llegar_a(sesion: str, objetivo: str, inicio: str = "tengo dolor de cabeza") -> dict:
    """Desde «tengo dolor de cabeza», «no» a todo (y «30 años» a la edad) hasta que la pregunta pendiente sea `objetivo`."""
    r = enviar(sesion, inicio)
    for _ in range(15):
        if sesiones[sesion]["pendiente"] == objetivo:
            return r
        r = enviar(sesion, "30 años" if sesiones[sesion]["pendiente"] == "grupo_edad" else "no")
    raise AssertionError(f"no se llegó a {objetivo}")


def hasta_resumen(sesion: str) -> dict:
    r = None
    for _ in range(15):
        if sesiones[sesion]["confirmando"]:
            return r
        r = enviar(sesion, "30 años" if sesiones[sesion]["pendiente"] == "grupo_edad" else "no")
    raise AssertionError("no se llegó al resumen")


def foto(sesion: str, r: dict) -> tuple:
    s = sesiones[sesion]
    return s["pendiente"], sorted(s["presentes"]), sorted(s["ausentes"]), dict(s.get("pregunta_intentos", {})), r["mensaje"]


# 1. Pregunta de ALARMA: sin cambios (salidas idénticas a la línea base A2c)
def test_1_alarma_hace_3_dias_tuve_igual_que_hoy():
    s = nueva()
    enviar(s, "tengo dolor de cabeza")
    assert sesiones[s]["pendiente"] == "dificultad_respirar"
    r = enviar(s, "hace 3 días tuve")
    assert foto(s, r) == ("dificultad_respirar", ["dolor_cabeza"], [], {"dificultad_respirar": 1},
                          "Perdona, no te entendí. " + pregunta("dificultad_respirar"))
    r = enviar(s, "hace 3 días tuve")
    pend, pres, aus, intentos, mensaje = foto(s, r)
    assert (pend, pres, aus, intentos) == (None, ["dificultad_respirar", "dolor_cabeza"], [], {"dificultad_respirar": 0})
    assert mensaje.startswith("Por precaución, al no poder descartar este síntoma de alarma, te recomendamos acudir de "
                              "inmediato a emergencias. Acude a EMERGENCIAS ahora o llama al SAMU 106.")
    assert any("Por precaución se asume presencia" in l for l in r["traza"]) or r["urgencia"] == "urgencia_alta"


# 2. Fiebre: «hace 3 días tuve» → aclaración, ni presente ni ausente
def test_2_fiebre_hace_3_dias_tuve_pide_aclaracion():
    s = nueva()
    llegar_a(s, "fiebre")
    r = enviar(s, "hace 3 días tuve")
    assert sesiones[s]["pendiente"] == "fiebre"
    assert "fiebre" not in sesiones[s]["presentes"] and "fiebre" not in sesiones[s]["ausentes"]
    assert r["mensaje"] == "Entiendo que hubo fiebre hace 3 días. ¿Hay fiebre ahora mismo?"
    assert "no te entend" not in r["mensaje"]
    assert [o["etiqueta"] for o in r["opciones"]][:2] == ["Sí", "No"]
    assert sesiones[s]["pregunta_intentos"]["fiebre"] == 1


# 3. Tras la aclaración: «sí» → presente; «no» → ausente
@pytest.mark.parametrize("respuesta, conjunto", [("sí", "presentes"), ("no", "ausentes")])
def test_3_tras_aclaracion_si_o_no(respuesta, conjunto):
    s = nueva()
    llegar_a(s, "fiebre")
    enviar(s, "hace 3 días tuve")
    enviar(s, respuesta)
    assert "fiebre" in sesiones[s][conjunto]
    assert "fiebre_persistente" not in sesiones[s]["presentes"]


# 4. «ya no, se me pasó» → ausente, con el antecedente en el resumen
def test_4_ya_no_se_me_paso_ausente_con_antecedente():
    s = nueva()
    llegar_a(s, "fiebre")
    enviar(s, "ya no, se me pasó")
    assert "fiebre" in sesiones[s]["ausentes"] and "fiebre" not in sesiones[s]["presentes"]
    r = hasta_resumen(s)
    assert "También mencionaste: fiebre antes (ahora no) (no se usa para decidir)." in r["mensaje"]


# 5. Primer mensaje con pasado + negación actual → fiebre NO entra a presentes (ni deduce duración)
def test_5_primer_mensaje_ahora_no_pero_hace_3_dias_tuve_fiebre():
    s = nueva()
    enviar(s, "ahora mismo no pero hace 3 días tuve fiebre")
    ses = sesiones[s]
    assert "fiebre" not in ses["presentes"] and "fiebre" in ses["ausentes"]
    assert "fiebre_persistente" not in ses["presentes"] | ses["ausentes"] and "duracion_fiebre" not in ses["respondidas"]
    assert "fiebre hace 3 días (ahora no)" in ses["menciones"]


# 6. Terminación: 12 respuestas temporales seguidas terminan con el mismo tope que 12 respuestas ambiguas de hoy
def test_6_terminacion_igual_que_respuestas_ambiguas():
    recorridos = []
    for mensaje in ("hace 3 días tuve", "mmm"):
        s = nueva()
        llegar_a(s, "fiebre")
        pasos = []
        for _ in range(12):
            enviar(s, mensaje)
            ses = sesiones[s]
            pasos.append((ses["estado"], ses["pendiente"], ses["turnos"], ses["confirmando"], sorted(ses["ausentes"])))
        recorridos.append(pasos)
    assert recorridos[0] == recorridos[1]
    estado, pendiente, _, confirmando, _ = recorridos[0][-1]
    assert confirmando or estado != "TRIAJE"


# Casos adicionales pedidos
def test_si_hace_3_dias_gana_el_si():
    s = nueva()
    llegar_a(s, "fiebre")
    enviar(s, "sí, hace 3 días")
    assert "fiebre" in sesiones[s]["presentes"]


def test_solo_tiempo_aclaracion_neutra_y_luego_si():
    s = nueva()
    llegar_a(s, "fiebre")
    r = enviar(s, "hace tres días")
    assert r["mensaje"] == "Entiendo que fue hace 3 días. ¿Hay fiebre ahora mismo?"
    assert "fiebre" not in sesiones[s]["presentes"] | sesiones[s]["ausentes"]
    enviar(s, "sí")
    assert "fiebre" in sesiones[s]["presentes"]


def test_primer_mensaje_hace_3_dias_tuve_fiebre_luego_el_arbol_pregunta():
    s = nueva()
    r = enviar(s, "hace 3 días tuve fiebre")
    ses = sesiones[s]
    assert ses["estado"] == "TRIAJE"
    assert "fiebre" not in ses["presentes"] | ses["ausentes"] and "duracion_fiebre" not in ses["respondidas"]
    assert r["mensaje"].startswith("Entiendo que hubo fiebre hace 3 días. ")
    vistas = []
    for _ in range(12):
        if ses["pendiente"] is None:
            break
        vistas.append(ses["pendiente"])
        if ses["pendiente"] == "fiebre":
            break
        enviar(s, "30 años" if ses["pendiente"] == "grupo_edad" else "no")
    assert "fiebre" in vistas


def test_primer_mensaje_tengo_fiebre_desde_hace_3_dias_no_cambia():
    s = nueva()
    enviar(s, "tengo fiebre desde hace 3 días")
    ses = sesiones[s]
    assert "fiebre" in ses["presentes"] and "duracion_fiebre" in ses["respondidas"]
    assert "fiebre_persistente" in ses["ausentes"]


def test_ya_no_tengo_fiebre_la_tuve_ayer_antecedente():
    s = nueva()
    enviar(s, "ya no tengo fiebre, la tuve ayer")
    assert "fiebre" in sesiones[s]["ausentes"] and "fiebre ayer (ahora no)" in sesiones[s]["menciones"]


def test_ventana_no_cruza_el_estado_actual():
    s = nueva()
    enviar(s, "tuve fiebre pero ahora tengo tos")
    assert "tos" in sesiones[s]["presentes"]
    assert "fiebre" not in sesiones[s]["presentes"] | sesiones[s]["ausentes"]


def test_factor_no_cambia():
    s = nueva()
    llegar_a(s, "embarazo")
    r = enviar(s, "hace 3 días tuve")
    assert r["mensaje"].startswith("Perdona, no te entendí. ")


@pytest.mark.parametrize("texto, tiempo", [
    ("hace 3 días", "hace 3 días"), ("hace tres dias", "hace 3 días"), ("hace una semana", "hace una semana"),
    ("hace dos semanas", "hace 2 semanas"), ("hace diez días", "hace 10 días"), ("hace un mes", "hace un mes"),
    ("ayer", "ayer"), ("anteayer", "anteayer"), ("anoche", "anoche"), ("la semana pasada", "la semana pasada"),
    ("desde ayer", "desde ayer"), ("antes", "antes"), ("tengo fiebre", None),
])
def test_tiempos_reconocidos(texto, tiempo):
    from app.motor import temporalidad
    assert temporalidad.analizar(texto).tiempo == tiempo


def test_alarma_nunca_se_pospone():
    from app.motor import temporalidad
    assert not temporalidad.analizar("hace 3 días tuve dificultad para respirar", {"dificultad_respirar"}).sintomas_pasados


@pytest.mark.parametrize("texto, negacion", [("ahora no sé", False), ("no sé", False), ("ya no, se me pasó", True),
                                             ("ahorita no", True), ("hoy no", True)])
def test_negacion_actual_y_duda(texto, negacion):
    from app.motor import temporalidad
    assert temporalidad.analizar(texto).negacion_actual is negacion
