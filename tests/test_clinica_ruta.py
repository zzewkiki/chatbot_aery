"""Pruebas de conexión de sedes AENA al flujo de rutas con MODO_CLINICA=1 (Fase 2c-2)."""
import pytest

from app import datos
from app.main import sesiones
from app.motor import servicios, vista
from tests.ayudas import UNMSM, enviar, nueva

SAN_MIGUEL = (-12.0775, -77.0925)
PUEBLO_LIBRE = (-12.0745, -77.0630)
RIMAC = (-12.030, -77.030)


@pytest.fixture(autouse=True)
def apagar_llm(monkeypatch):
    from app.motor import extractor_llm
    monkeypatch.setattr(extractor_llm, "extraer", lambda texto: None)
    for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        monkeypatch.delenv(k, raising=False)


def _completar_gastroenteritis(sesion: str, vista_modo: str = "tecnica", grupo: str = "Persona de 18 a 59 años") -> dict:
    r = enviar(sesion, "tengo diarrea y vomitos", vista=vista_modo)
    for _ in range(40):
        pendiente = sesiones[sesion]["pendiente"]
        if pendiente is None:
            if sesiones[sesion]["confirmando"]:
                return enviar(sesion, "Sí, es correcto", vista=vista_modo)
            return r
        resp = grupo if pendiente == "grupo_edad" else "no"
        r = enviar(sesion, resp, vista=vista_modo)
    raise AssertionError("el triaje no terminó")


def test_a_flag_apagado_mismo_comportamiento_y_sin_aena(monkeypatch):
    """(a) Flag apagado: misma sede que hoy para un punto de control y sin mencionar AENA."""
    monkeypatch.delenv("MODO_CLINICA", raising=False)
    s2 = nueva()
    enviar(s2, "tengo fiebre")
    for _ in range(40):
        p = sesiones[s2]["pendiente"]
        if p is None:
            if sesiones[s2]["confirmando"]:
                enviar(s2, "Sí, es correcto")
            break
        if p == "grupo_edad":
            enviar(s2, "Persona de 18 a 59 años")
        elif p in ("dolor_ojos", "dolor_muscular"):
            enviar(s2, "si")
        else:
            enviar(s2, "no")
    enviar(s2, "sis")
    r = enviar(s2, "", punto=UNMSM)
    assert r["ruta"] is not None
    assert "AENA" not in r["ruta"]["destino"]
    assert "servicio:" not in r["mensaje"]


def test_b_media_gastroenteritis_adulto_san_miguel_servicio_en_tecnica(monkeypatch):
    """(b) Media + gastroenteritis adulto, ubicación cerca de San Miguel -> San Miguel, servicio visible en técnica."""
    monkeypatch.setenv("MODO_CLINICA", "1")
    s = nueva()
    r = _completar_gastroenteritis(s, vista_modo="tecnica")
    if r["urgencia"] == "urgencia_baja":
        r = enviar(s, "sí", vista="tecnica")
    assert r["estado"] == "UBICACION"

    r_ruta = enviar(s, "", punto=SAN_MIGUEL, vista="tecnica")
    assert r_ruta["ruta"] is not None
    assert r_ruta["ruta"]["destino"] == "Clínica AENA - Sede San Miguel"
    assert "Centro de salud más cercano: æna San Miguel · servicio: gastroenterología." in r_ruta["mensaje"]
    assert any("gastroenterologia" in l for l in r_ruta["traza"])


def test_c_vista_paciente_oculta_especialidad_y_enfermedades(monkeypatch):
    """(c) Vista paciente no contiene 'gastroenter', 'infect' ni términos de enfermedad en mensaje/traza/resultado."""
    monkeypatch.setenv("MODO_CLINICA", "1")
    s = nueva()
    r = _completar_gastroenteritis(s, vista_modo="paciente")
    if r["urgencia"] == "urgencia_baja":
        r = enviar(s, "sí", vista="paciente")

    r_ruta = enviar(s, "", punto=SAN_MIGUEL, vista="paciente")
    assert r_ruta["ruta"] is not None
    assert "Clínica AENA - Sede San Miguel" in r_ruta["ruta"]["destino"]
    assert "atención por especialidad" in r_ruta["mensaje"]
    assert "gastroenter" not in r_ruta["mensaje"].lower()
    assert "infect" not in r_ruta["mensaje"].lower()
    assert not vista.menciona_enfermedad(r_ruta["mensaje"])

    for linea in r_ruta["traza"]:
        assert "gastroenter" not in linea.lower()
        assert "infect" not in linea.lower()
        assert not vista.menciona_enfermedad(linea)
    assert any("Clínica AENA - Sede San Miguel" in l for l in r_ruta["traza"])
    assert r_ruta["resultado"]["cuadro"] is None


def test_d_alta_bebe_cerca_pueblo_libre_va_a_aena_pueblo_libre(monkeypatch):
    """(d) Alta + bebé cerca de Pueblo Libre -> AENA Pueblo Libre con LEY_EMERGENCIAS y SAMU."""
    monkeypatch.setenv("MODO_CLINICA", "1")
    s = nueva()
    enviar(s, "mi bebe de 4 meses tiene dificultad para respirar")
    r = enviar(s, "", punto=PUEBLO_LIBRE)
    assert r["urgencia"] == "urgencia_alta"
    assert r["ruta"] is not None
    assert r["ruta"]["destino"] == "Clínica AENA - Sede Pueblo Libre"
    assert "emergencia pediátrica" in r["mensaje"]
    assert "Ley 27604" in r["mensaje"]
    assert "SAMU 106" in r["mensaje"]


def test_e_alta_usuario_en_rimac_va_a_hospital_publico(monkeypatch):
    """(e) Alta + usuario en Rímac -> hospital público más cercano, no AENA."""
    monkeypatch.setenv("MODO_CLINICA", "1")
    s = nueva()
    enviar(s, "me duele el pecho")
    r = enviar(s, "", punto=RIMAC)
    assert r["urgencia"] == "urgencia_alta"
    assert r["ruta"] is not None
    assert "AENA" not in r["ruta"]["destino"]
    assert "Ley 27604" in r["mensaje"]
    assert "SAMU 106" in r["mensaje"]


def test_f_sin_sede_elegible_respalda_a_red_publica(monkeypatch):
    """(f) Sin sede elegible -> respaldo a red pública MINSA/GORE con aviso claro."""
    monkeypatch.setenv("MODO_CLINICA", "1")
    monkeypatch.setattr(servicios, "sedes_elegibles", lambda servicio, urgencia=None: [])
    s = nueva()
    r = _completar_gastroenteritis(s, vista_modo="tecnica")
    if r["urgencia"] == "urgencia_baja":
        r = enviar(s, "sí", vista="tecnica")
    r_ruta = enviar(s, "", punto=SAN_MIGUEL, vista="tecnica")
    assert r_ruta["ruta"] is not None
    assert "AENA" not in r_ruta["ruta"]["destino"]
    assert "MINSA/GORE" in r_ruta["mensaje"] or "red pública" in r_ruta["mensaje"].lower()


def test_g_segunda_consulta_no_hereda_cuadro(monkeypatch):
    """(g) Segunda consulta en la misma sesión no hereda el cuadro de la anterior."""
    monkeypatch.setenv("MODO_CLINICA", "1")
    s = nueva()
    r = _completar_gastroenteritis(s, vista_modo="tecnica")
    if r["urgencia"] == "urgencia_baja":
        enviar(s, "sí", vista="tecnica")
    enviar(s, "", punto=SAN_MIGUEL, vista="tecnica")
    assert sesiones[s]["cuadros"] == ["gastroenteritis"]

    # Nueva consulta en la misma sesión (desde DERIVACION -> reiniciar)
    enviar(s, "hola", vista="tecnica")
    assert sesiones[s]["cuadros"] == []
    enviar(s, "quiero ir a un centro de salud", vista="tecnica")
    assert sesiones[s]["cuadros"] == []
    r2 = enviar(s, "", punto=SAN_MIGUEL, vista="tecnica")
    assert "gastroenterología" not in r2["mensaje"]
    assert "medicina general" in r2["mensaje"]


def test_h_sin_ubicacion_ubicacion_denegada_no_revienta(monkeypatch):
    """(h) Con ubicacion_denegada=True no revienta y recomienda sin ruta."""
    monkeypatch.setenv("MODO_CLINICA", "1")
    s = nueva()
    r = _completar_gastroenteritis(s, vista_modo="tecnica")
    if r["urgencia"] == "urgencia_baja":
        r = enviar(s, "sí", vista="tecnica")
    r_sin = enviar(s, "", ubicacion_denegada=True, vista="tecnica")
    assert r_sin["ruta"] is None
    assert r_sin["establecimientos"]
    assert "Clínica AENA - Sede San Miguel" in r_sin["mensaje"]
