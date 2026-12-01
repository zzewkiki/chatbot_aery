"""Selección de servicio clínico y sedes AENA elegibles (funciones puras sobre data/servicios.json y data/sedes_aena.json)."""
from app.datos import cargar

GRUPOS_MENOR_18 = frozenset({"bebe_menor_6m", "nino_menor_5", "persona_5_17"})


def menor_de_18(grupo: str | None) -> bool:
    """True si el grupo de edad corresponde a un menor de 18 años."""
    return grupo in GRUPOS_MENOR_18


def cadena_servicios(urgencia: str | None, cuadro: str | None = None, grupo: str | None = None) -> list[str]:
    """Cadena ordenada de servicios (de más específico a medicina_general), sin duplicados."""
    es_menor = menor_de_18(grupo)
    if urgencia == "urgencia_alta":
        base = ["emergencia_pediatrica", "emergencia", "medicina_general"] if es_menor else ["emergencia", "medicina_general"]
        return list(dict.fromkeys(base))

    if es_menor:
        return ["pediatria", "medicina_general"]

    mapeo = cargar("servicios").get("cuadro_servicio", {})
    especifico = mapeo.get(cuadro) if cuadro else None
    if especifico:
        return list(dict.fromkeys([especifico, "medicina_general"]))
    return ["medicina_general"]


def sedes_elegibles(servicio: str, urgencia: str | None = None) -> list[str]:
    """Ids de sedes AENA que ofrecen `servicio` (y tienen emergencia_24h=True si urgencia=='urgencia_alta')."""
    establecimientos = cargar("sedes_aena").get("establecimientos", {})
    requiere_24h = urgencia == "urgencia_alta"
    return [
        sid for sid, sede in establecimientos.items()
        if servicio in sede.get("servicios", ()) and (not requiere_24h or bool(sede.get("emergencia_24h")))
    ]


def asignar_sede(urgencia: str | None, cuadro: str | None = None, grupo: str | None = None) -> tuple[str | None, str | None, str]:
    """Recorre la cadena de servicios y asigna la primera sede elegible; si ninguna, red pública."""
    cadena = cadena_servicios(urgencia, cuadro, grupo)
    for srv in cadena:
        elegibles = sedes_elegibles(srv, urgencia)
        if elegibles:
            sede_id = elegibles[0]
            if srv == cadena[0]:
                motivo = f"servicio '{srv}' en {sede_id}"
            else:
                motivo = f"sin sede para '{cadena[0]}'; respaldo '{srv}' en {sede_id}"
            return sede_id, srv, motivo
    return None, None, "sin sede: red pública"
