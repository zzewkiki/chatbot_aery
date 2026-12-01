"""Pruebas unitarias para app/motor/servicios.py (Fase 2c-1)."""
import copy
import pytest

from app import datos
from app.motor import servicios


def test_menor_de_18():
    assert servicios.menor_de_18("bebe_menor_6m") is True
    assert servicios.menor_de_18("nino_menor_5") is True
    assert servicios.menor_de_18("persona_5_17") is True
    assert servicios.menor_de_18("persona_18_59") is False
    assert servicios.menor_de_18("persona_60_mas") is False
    assert servicios.menor_de_18(None) is False


def test_urgencia_alta_adulto_asigna_sede_con_emergencia():
    sede_id, srv, motivo = servicios.asignar_sede("urgencia_alta", None, "persona_18_59")
    sedes = datos.cargar("sedes_aena")["establecimientos"]
    assert srv == "emergencia"
    assert sede_id in sedes
    assert sedes[sede_id]["emergencia_24h"] is True
    assert "emergencia" in sedes[sede_id]["servicios"]
    assert isinstance(motivo, str) and motivo


def test_urgencia_alta_bebe_asigna_pueblo_libre():
    sede_id, srv, motivo = servicios.asignar_sede("urgencia_alta", None, "bebe_menor_6m")
    assert srv == "emergencia_pediatrica"
    assert sede_id == "aena_pueblo_libre"
    assert isinstance(motivo, str) and motivo


def test_gastroenteritis_adulto_media_asigna_san_miguel():
    sede_id, srv, _ = servicios.asignar_sede("urgencia_media", "gastroenteritis", "persona_18_59")
    assert srv == "gastroenterologia"
    assert sede_id == "aena_san_miguel"


def test_dengue_adulto_asigna_infectologia_en_pl_o_sm():
    sede_id, srv, _ = servicios.asignar_sede("urgencia_media", "dengue", "persona_18_59")
    assert srv == "infectologia"
    assert sede_id in ("aena_pueblo_libre", "aena_san_miguel")
    assert set(servicios.sedes_elegibles("infectologia", "urgencia_media")) == {"aena_pueblo_libre", "aena_san_miguel"}


def test_resfrio_adulto_asigna_medicina_general():
    sede_id, srv, _ = servicios.asignar_sede("urgencia_baja", "resfrio", "persona_18_59")
    assert srv == "medicina_general"
    assert sede_id in datos.cargar("sedes_aena")["establecimientos"]


def test_nino_5_17_media_asigna_pediatria():
    sede_id, srv, _ = servicios.asignar_sede("urgencia_media", "dengue", "persona_5_17")
    assert srv == "pediatria"
    sedes = datos.cargar("sedes_aena")["establecimientos"]
    assert sede_id in sedes and "pediatria" in sedes[sede_id]["servicios"]


def test_cuadro_sin_sede_cae_a_medicina_general(monkeypatch):
    srv_orig = copy.deepcopy(datos.cargar("servicios"))
    srv_mod = copy.deepcopy(srv_orig)
    srv_mod["cuadro_servicio"]["cuadro_sin_especialista"] = "cardiologia"

    def cargar_mock(nombre: str):
        if nombre == "servicios":
            return srv_mod
        return datos.cargar(nombre)

    monkeypatch.setattr(servicios, "cargar", cargar_mock)
    sede_id, srv, motivo = servicios.asignar_sede("urgencia_media", "cuadro_sin_especialista", "persona_18_59")
    assert srv == "medicina_general"
    assert sede_id in datos.cargar("sedes_aena")["establecimientos"]
    assert isinstance(motivo, str) and motivo


def test_sin_sede_elegible_devuelve_red_publica(monkeypatch):
    sedes_orig = copy.deepcopy(datos.cargar("sedes_aena"))
    sedes_mod = copy.deepcopy(sedes_orig)
    for s in sedes_mod["establecimientos"].values():
        s["servicios"] = []

    def cargar_mock(nombre: str):
        if nombre == "sedes_aena":
            return sedes_mod
        return datos.cargar(nombre)

    monkeypatch.setattr(servicios, "cargar", cargar_mock)
    sede_id, srv, motivo = servicios.asignar_sede("urgencia_media", "dengue", "persona_18_59")
    assert (sede_id, srv, motivo) == (None, None, "sin sede: red pública")


def test_todos_los_cuadros_y_grupos_dan_resultado_sin_error():
    cuadros = list(datos.cuadros().keys()) + [None]
    grupos = list(datos.grupos_edad().keys()) + [None]
    urgencias = list(datos.niveles().keys())
    assert len(datos.cuadros()) == 7
    assert len(datos.grupos_edad()) == 5

    for u in urgencias:
        for c in cuadros:
            for g in grupos:
                cadena = servicios.cadena_servicios(u, c, g)
                assert cadena
                assert len(cadena) == len(set(cadena))
                sede_id, srv, motivo = servicios.asignar_sede(u, c, g)
                assert sede_id is not None
                assert srv in cadena
                assert isinstance(motivo, str) and motivo


def test_urgencia_desconocida_devuelve_medicina_general_sin_excepcion():
    cadena = servicios.cadena_servicios("desconocida", None, "persona_18_59")
    assert cadena == ["medicina_general"]
    sede_id, srv, _ = servicios.asignar_sede("desconocida", None, "persona_18_59")
    assert srv == "medicina_general"
    assert sede_id is not None


def test_funciones_no_mutan_los_json():
    antes_servicios = copy.deepcopy(datos.cargar("servicios"))
    antes_sedes = copy.deepcopy(datos.cargar("sedes_aena"))

    for u in ("urgencia_alta", "urgencia_media", "urgencia_baja", "desconocida"):
        for c in list(datos.cuadros().keys()) + [None]:
            for g in list(datos.grupos_edad().keys()) + [None]:
                servicios.cadena_servicios(u, c, g)
                servicios.asignar_sede(u, c, g)
    for srv in antes_servicios["vocabulario"]:
        servicios.sedes_elegibles(srv, "urgencia_alta")
        servicios.sedes_elegibles(srv, "urgencia_media")

    assert datos.cargar("servicios") == antes_servicios
    assert datos.cargar("sedes_aena") == antes_sedes
