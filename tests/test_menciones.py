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


def test_1_tengo_nauseas_con_pregunta_pendiente_aparece_en_resumen():
    # Flujo: inicio con dolor de cabeza -> pregunta dificultad_respirar
    # Cuando está pendiente dificultad_respirar, el usuario dice "tengo nauseas"
    s = "s_menciones_1"
    enviar(s, "tengo dolor de cabeza")
    assert sesiones[s]["pendiente"] is not None

    # Enviamos "tengo nauseas"
    enviar(s, "tengo nauseas")
    assert "nauseas" in sesiones[s].get("menciones", set()) or "náuseas" in sesiones[s].get("menciones", set())

    # Avanzamos hasta confirmando
    r = None
    for _ in range(15):
        if sesiones[s].get("confirmando"):
            break
        r = enviar(s, "no")

    # Al pedir confirmación, el mensaje debe contener la frase
    msg_confirmar = sesiones[s].get("ultimo_mensaje", "") or (r["mensaje"] if r else "")
    # Buscamos en el mensaje actual de confirmación
    r_conf = enviar(s, "no sé") if not sesiones[s].get("confirmando") else r
    # El mensaje de confirmación debe contener "También se mencionó: náuseas (no se usa para decidir)."
    # Si ya está confirmando, el mensaje en pantalla es el de confirmación:
    assert sesiones[s]["confirmando"]
    # Comprobar que en el mensaje de la pantalla o en s["confirmando"] el texto del resumen incluye la frase
    ultimo_msg = r["mensaje"] if r else ""
    assert "También se mencionó: náuseas (no se usa para decidir)." in ultimo_msg


def test_2_misma_conversacion_con_y_sin_mencion_identicos():
    # Conversación A: sin náuseas
    s_a = "s_sin_nauseas"
    enviar(s_a, "tengo fiebre y dolor de garganta")
    for _ in range(15):
        if sesiones[s_a].get("confirmando"):
            break
        enviar(s_a, "no")
    res_a = enviar(s_a, "Sí, es correcto")

    # Conversación B: con náuseas en medio
    s_b = "s_con_nauseas"
    enviar(s_b, "tengo fiebre y dolor de garganta")
    enviar(s_b, "tengo náuseas")  # mención en pregunta pendiente
    for _ in range(15):
        if sesiones[s_b].get("confirmando"):
            break
        enviar(s_b, "no")
    res_b = enviar(s_b, "Sí, es correcto")

    assert res_a["urgencia"] == res_b["urgencia"]
    assert res_a["estado"] == res_b["estado"]
    assert res_a["resultado"] == res_b["resultado"]


def test_3_si_y_tengo_nauseas_al_confirmar_queda_registrado():
    s = "s_confirmar_nauseas"
    enviar(s, "tengo tos")
    for _ in range(15):
        if sesiones[s].get("confirmando"):
            break
        enviar(s, "no")

    assert sesiones[s]["confirmando"]
    # El usuario responde confirmando pero añadiendo la mención:
    r = enviar(s, "sí y tengo nauseas")
    # La sesión debe haber registrado la mención
    assert "nauseas" in sesiones[s].get("menciones", set()) or "náuseas" in sesiones[s].get("menciones", set())
    # Y debió confirmar
    assert r["estado"] in ("DERIVACION", "SEGURO", "UBICACION")
