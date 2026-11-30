"""Pruebas de sedes AENA y servicios (Fase 2a)."""
import json
from pathlib import Path
import pytest
from app.datos import DATA, cargar
from app.motor import red_vial

UNMSM = (-12.056, -77.084)


def test_sedes_aena_y_servicios_existen_y_cumplen_contrato():
    ruta_sedes = DATA / "sedes_aena.json"
    ruta_servicios = DATA / "servicios.json"

    assert ruta_sedes.exists(), "data/sedes_aena.json no existe"
    assert ruta_servicios.exists(), "data/servicios.json no existe"

    sedes_data = json.loads(ruta_sedes.read_text(encoding="utf-8"))
    servicios_data = json.loads(ruta_servicios.read_text(encoding="utf-8"))

    # 1. Vocabulario cerrado de servicios y cuadros
    vocabulario = set(servicios_data.get("vocabulario", []))
    assert vocabulario, "servicios.json debe definir un vocabulario cerrado de servicios"

    cuadros = list(cargar("cuadros")["cuadros"].keys())
    assert len(cuadros) == 7
    cuadro_servicio = servicios_data.get("cuadro_servicio", {})
    for c in cuadros:
        assert c in cuadro_servicio, f"El cuadro '{c}' no está en cuadro_servicio"
        assert cuadro_servicio[c] in vocabulario, f"El servicio para '{c}' ({cuadro_servicio[c]}) no está en vocabulario"

    # 2. Las 4 sedes AENA existen
    establecimientos = sedes_data.get("establecimientos", {})
    assert len(establecimientos) == 4, f"Se esperaban 4 sedes AENA, pero hay {len(establecimientos)}"

    red = red_vial.cargar_red()
    nodos = red.nodos

    for sid, s in establecimientos.items():
        assert s["institucion"] == "Privado", f"Sede {sid} no tiene institución Privado"
        assert s["coordenadas_fuente"] == "EJEMPLO (ficticia)"
        assert s["direccion"] == "por confirmar"
        assert s["telefono"] == "por confirmar"
        assert s["revisar"] is True
        assert "tipo" in s and s["tipo"] in ("hospital", "centro_salud")
        if s.get("emergencia_24h"):
            assert s["tipo"] == "hospital"
        else:
            assert s["tipo"] == "centro_salud"

        # Distancia a su nodo <= 150 m
        nodo_id = s["nodo"]
        assert 0 <= nodo_id < len(nodos), f"Nodo {nodo_id} fuera de rango"
        nodo_coord = nodos[nodo_id]
        dist_calculada = red_vial.haversine((s["lat"], s["lng"]), tuple(nodo_coord))
        assert dist_calculada <= 150.0, f"Sede {sid} a más de 150m de su nodo ({dist_calculada:.1f}m)"
        assert s["distancia_nodo_m"] <= 150.0

        # Ninguna a menos de 600 m de Ciudad Universitaria
        dist_unmsm = red_vial.haversine((s["lat"], s["lng"]), UNMSM)
        assert dist_unmsm >= 600.0, f"Sede {sid} a menos de 600m de UNMSM ({dist_unmsm:.1f}m)"

        # Cada servicio pertenece al vocabulario
        servicios_sede = s.get("servicios", [])
        assert servicios_sede, f"Sede {sid} no tiene servicios declarados"
        for srv in servicios_sede:
            assert srv in vocabulario, f"Servicio '{srv}' en sede {sid} no está en vocabulario"

    # 3. Vías extra y distritos extra
    distritos_grafo = set(cargar("grafo")["distritos"].keys())
    distritos_extra = set(sedes_data.get("distritos_extra", {}).keys())
    assert {"pueblo_libre", "san_miguel"} <= distritos_extra, "distritos_extra debe incluir pueblo_libre y san_miguel"

    todos_distritos = distritos_grafo | distritos_extra
    vias_extra = sedes_data.get("vias_extra", [])
    assert len(vias_extra) >= 3, "Debe haber al menos 3 vías extra"
    for v in vias_extra:
        d1, d2, minutos = v[0], v[1], v[2]
        assert d1 in todos_distritos, f"Distrito {d1} de vía extra no existe"
        assert d2 in todos_distritos, f"Distrito {d2} de vía extra no existe"
        assert isinstance(minutos, (int, float)) and minutos > 0
