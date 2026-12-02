"""Respuestas al usuario: botones, resumen para confirmar, explicación, derivación según la urgencia y ruta."""
from app.conversacion.sesion import AVISO, LEY_EMERGENCIAS, NO_RUTA, PRIVACIDAD_UBICACION, modo_clinica, paso
from app.datos import literales_edad, niveles, nombre, sintomas, zona
from app.motor import dialogo, edad, fichas, ruteo, seguros
from app.schemas import ChatRequest, ChatResponse, EstablecimientoResultado, Opcion, Resultado


# ---------- botones de respuesta rápida ----------
opciones_si_no = dialogo.opciones_si_no


def opciones_seguro() -> list[Opcion]:
    return [Opcion(etiqueta=o["etiqueta"], valor=o["valor"]) for o in seguros.opciones()]


def opciones_ubicacion(reintento: bool = False) -> list[Opcion]:
    if reintento:
        return [Opcion(etiqueta="Intentar de nuevo", accion="ubicacion")]
    return [Opcion(etiqueta="Compartir mi ubicación", accion="ubicacion"),
            Opcion(etiqueta="Prefiero no compartirla", accion="sin_ubicacion")]


def explicar(s: dict, traza: list[str], vista_modo: str = "tecnica") -> ChatResponse:
    """«¿Por qué?»: explica la pregunta pendiente (con relaciones.py) y la repite. NO avanza la conversación: no consume
    turno, no cambia el estado, no apila y no modifica la pregunta pendiente."""
    paso(s, "explicar", traza, "no consume turno")
    id_ = s["pendiente"]
    texto, cuadros = dialogo.explicacion(id_, s["presentes"], vista=vista_modo)
    traza.append(f"Explicación de '{id_}': cuadros candidatos con ese dato en sus reglas → {cuadros or 'ninguno'}")
    pregunta_texto, opciones = dialogo.pregunta_y_opciones(id_)
    return ChatResponse(estado=s["estado"], traza=traza, opciones=opciones, mensaje=f"{texto}\n{pregunta_texto}")


def resumen_grupo(s: dict) -> str | None:
    return edad.etiqueta(s["grupo"]) if s["grupo"] else None


def pedir_confirmacion(s: dict, traza: list[str], prefijo: str = "") -> ChatResponse:
    """«Entendí que tienes… ¿Es correcto?»: se muestra antes de concluir para que el usuario pueda corregir."""
    s["confirmando"], s["pendiente"], s["correccion_modo"] = True, None, None
    texto = dialogo.texto_resumen(s["presentes"], s["ausentes"], resumen_grupo(s),
                                  sin_confirmar=s.get("sin_confirmar"), menciones=s.get("menciones"))
    traza.append("Fin del interrogatorio: se pide confirmar el resumen antes de concluir")
    puede = s["correcciones"] < dialogo.MAX_CORRECCIONES
    return ChatResponse(estado=s["estado"], mensaje=prefijo + texto, traza=traza, opciones=dialogo.opciones_confirmar(puede))


def texto_pedir_ubicacion(s: dict) -> str:
    emergencia = (s["centro"] or {}).get("nivel") == "urgencia_alta"
    que = "la emergencia más cercana" if emergencia else "el centro de salud más cercano"
    return f"Comparte tu ubicación para indicarte {que}. {PRIVACIDAD_UBICACION}"


def derivar(s, urg, traza, cuadros=None, motivo="", hechos=None, modo: str = "tecnica") -> ChatResponse:
    """Muestra la conclusión y encadena el siguiente paso según la urgencia:
    alta → ubicación (sin preguntar el seguro, Ley 27604); media → seguro; baja → ofrecer un centro."""
    nivel = niveles()[urg]   # data/niveles.json: acción, momento y categorías de establecimiento
    traza.append(f"Nivel de urgencia: {urg} (cuándo: {nivel['cuando']})")
    s["nivel"], s["retorno"], s["pendiente"] = urg, False, None
    s["confirmando"], s["correccion_modo"], s["correccion"], s["aclaracion"] = False, None, None, None   # el interrogatorio terminó
    cuadros = cuadros or []
    s["cuadros"] = list(cuadros)
    hechos = hechos or set()
    if cuadros:
        traza.append("Cuadros: " + ", ".join(fichas.etiqueta(c, hechos) for c in cuadros))
    if modo == "paciente":
        resultado = Resultado(urgencia=urg, volver_si=fichas.datos_resultado(cuadros, hechos)["volver_si"])
        frase_cuadro = ""
        cuadros_resp = []
        n_txt = {"urgencia_alta": "alta", "urgencia_media": "media", "urgencia_baja": "baja"}.get(urg, urg)
        s_pres = [nombre(sid) for sid in sorted(hechos) if sid in sintomas()]
        base = f"Urgencia {n_txt} por: {', '.join(s_pres)}" if s_pres else f"Urgencia {n_txt}: no se confirmó ningún síntoma específico"
        edades_en_hechos = hechos & literales_edad()
        if edades_en_hechos and s.get("grupo"):
            etq = edad.etiqueta(s["grupo"]).lower()
            base += f"; edad: {etq}"
        traza.append(base)
    else:
        resultado = Resultado(urgencia=urg, **fichas.datos_resultado(cuadros, hechos))
        frase_cuadro = fichas.frase_cuadros(cuadros, hechos)
        cuadros_resp = cuadros

    siguiente, opciones = "", []
    if nivel.get("requiere_emergencia_24h"):
        paso(s, "seguro", traza, "emergencia: no se pregunta el seguro, Ley 27604")
        s["centro"] = {"nivel": urg}
        siguiente, opciones = f"{LEY_EMERGENCIAS}\n{texto_pedir_ubicacion(s)}", opciones_ubicacion()
    elif nivel.get("ruta_opcional"):
        s["oferta"] = True
        siguiente, opciones = "¿Quieres que te indique un centro de salud cercano por si lo necesitas?", opciones_si_no()
    else:
        s["centro"] = {"nivel": urg}
        if s["seguro"]:
            if modo_clinica():
                paso(s, "seguro", traza, "Seguro asumido: convenio de la clínica (modo demostración)")
                traza.append("Seguro asumido: convenio de la clínica (modo demostración)")
            else:
                paso(s, "seguro", traza, f"seguro ya conocido: {s['seguro']}")
            siguiente, opciones = texto_pedir_ubicacion(s), opciones_ubicacion()
        else:
            paso(s, "buscar_centro", traza)
            siguiente, opciones = "Para indicarte el centro de salud más cercano, ¿qué seguro tienes?", opciones_seguro()

    # El SAMU 106 no se repite: ya está en la acción de urgencia alta.
    aviso = "Esto es orientación, no un diagnóstico." if urg == "urgencia_alta" else AVISO
    # Urgencia alta: directo, sin frase de cierre. En las demás, un cierre empático antes; la indicación va tal cual.
    cierre = "" if urg == "urgencia_alta" else dialogo.CIERRE_EMPATICO
    principal = " ".join(x for x in [cierre, motivo, frase_cuadro, nivel["accion"]] if x)
    mensaje = "\n".join(x for x in [principal, siguiente, aviso] if x)
    return ChatResponse(estado=s["estado"], mensaje=mensaje, urgencia=urg, cuadros=cuadros_resp, traza=traza,
                        opciones=opciones, resultado=resultado)


NOMBRE_SERVICIO = {"emergencia": "emergencia", "emergencia_pediatrica": "emergencia pediátrica", "medicina_general": "medicina general",
                   "pediatria": "pediatría", "gastroenterologia": "gastroenterología", "infectologia": "infectología"}
SERVICIOS_OCULTOS_PACIENTE = {"gastroenterologia", "infectologia"}


def dato_contacto(valor: str | None) -> str | None:
    """Dirección o teléfono para el mensaje: vacío o «por confirmar» no se muestran."""
    texto = (valor or "").strip()
    return texto if texto and texto.lower() != "por confirmar" else None


SAMU_SI_NO_LLEGAS = "Si no puedes llegar, llama al SAMU 106."
CASI_IGUAL_MIN = 2      # menos diferencia que esto: la sede æna está «casi igual de cerca»
PREFIJO_SEDE = "Clínica AENA - Sede "


def nombre_corto(sede: str) -> str:
    """«Clínica AENA - Sede San Miguel» → «æna San Miguel», para las frases. Los demás nombres quedan igual."""
    return f"æna {sede.removeprefix(PREFIJO_SEDE)}" if sede.startswith(PREFIJO_SEDE) else sede


def frase_sede_aena(diferencia_min: float) -> str:
    """Qué tan lejos queda la sede æna frente a la emergencia más rápida, sin decir los minutos."""
    base = "es tu sede æna con emergencia 24 h"
    if diferencia_min < CASI_IGUAL_MIN:
        return f"{base} y está casi igual de cerca."
    if diferencia_min <= zona()["lejana_aena_min"]:
        return f"{base}; queda un poco más lejos."
    return f"{base}, pero queda bastante más lejos. Si te sientes muy mal, no esperes: ve a la más rápida."


def partes_dos_opciones(principal: str, sede_aena: str, diferencia_min: float) -> list[str]:
    """Emergencia con dos rutas: explica por qué se muestran dos y a cuál ir si hay dudas.

    Si la sede æna queda lejos, su frase ya advierte que vaya a la más rápida: no se repite."""
    lejana = diferencia_min > zona()["lejana_aena_min"]
    partes = ["Esto puede ser una emergencia. Te muestro dos opciones en el mapa:",
              f"1. {principal}: es la emergencia más rápida desde donde estás. {LEY_EMERGENCIAS}",
              f"2. {nombre_corto(sede_aena)}: {frase_sede_aena(diferencia_min)}",
              None if lejana else "Si te sientes muy mal o dudas, ve a la más rápida (la ruta en verde oscuro).",
              SAMU_SI_NO_LLEGAS]
    return [p for p in partes if p]


def mostrar_ruta(req: ChatRequest, s: dict, traza: list[str]) -> ChatResponse:
    """Calcula la ruta con la ubicación de ESTA petición (no se guarda) y devuelve el establecimiento."""
    nivel = (s["centro"] or {}).get("nivel") or s["nivel"] or "urgencia_media"
    sin_coordenadas = req.ubicacion_denegada or req.lat is None
    plan = ruteo.planificar(nivel, None if sin_coordenadas else req.lat, None if sin_coordenadas else req.lng,
                            s["seguro"], clinica=modo_clinica(), cuadro=(s.get("cuadros") or [None])[0], grupo=s.get("grupo"))
    traza += plan["traza"] + (plan.get("traza_tecnica", []) if req.vista == "tecnica" else [])
    ruta, fuera = plan["ruta"], plan["fuera_de_zona"]
    emergencia = niveles()[nivel].get("requiere_emergencia_24h")
    que = "Emergencia más cercana" if emergencia else "Centro de salud más cercano"

    partes: list[str] = []
    resultado = Resultado(urgencia=nivel, nota_seguro=plan["nota"])
    if ruta:
        direccion, telefono = dato_contacto(ruta["direccion"]), dato_contacto(ruta["telefono"])
        detalle = ", ".join(x for x in (direccion, f"tel. {telefono}" if telefono else None) if x)
        srv = plan.get("servicio")
        srv_txt = ("atención por especialidad" if req.vista == "paciente" and srv in SERVICIOS_OCULTOS_PACIENTE
                   else NOMBRE_SERVICIO.get(srv or "", (srv or "").replace("_", " ")))
        corto = nombre_corto(ruta["destino"])
        dest_msg = f"{corto} · servicio: {srv_txt}" if plan.get("es_aena") and srv else corto
        if plan["ruta_aena"]:
            partes += partes_dos_opciones(ruta["destino"], plan["ruta_aena"]["destino"], plan["diferencia_min"])
        elif emergencia and plan.get("es_aena"):
            partes.append(f"Tu sede {corto} es la emergencia más rápida desde donde estás."
                          + (f" Servicio: {srv_txt}." if srv != "emergencia" else ""))   # p. ej. emergencia pediátrica
            partes += [LEY_EMERGENCIAS, SAMU_SI_NO_LLEGAS]
        else:
            partes.append(f"{que}: {dest_msg}." + (f" {detalle}." if detalle else ""))
            if emergencia:
                partes += [SAMU_SI_NO_LLEGAS, LEY_EMERGENCIAS]
        resultado.establecimiento = EstablecimientoResultado(
            nombre=ruta["destino"], direccion=ruta["direccion"], telefono=ruta["telefono"], minutos=ruta["minutos"])
        opciones: list[Opcion] = []
    else:
        partes.append(("Estás fuera de la zona cubierta. " if fuera else "") + NO_RUTA)
        partes.append(texto_lista(plan["establecimientos"]))
        opciones = opciones_ubicacion(reintento=True)
        if emergencia:
            partes.append(LEY_EMERGENCIAS)
    if plan["explicacion"]:      # nunca en emergencia: ahí no se filtra por seguro
        partes.append(plan["explicacion"])

    # Si el centro se pidió en mitad del triaje, se vuelve al triaje donde se quedó.
    if s["retorno"]:
        s["estado"], s["retorno"] = "TRIAJE", False
        traza.append("Fin de la consulta del centro: se restaura el estado TRIAJE (el triaje seguía en curso)")
    if s["estado"] == "TRIAJE" and s["pendiente"]:
        texto_pregunta, opciones_pregunta = dialogo.pregunta_y_opciones(s["pendiente"])
        partes.append("Volvamos al triaje: " + texto_pregunta)
        opciones = opciones + opciones_pregunta

    return ChatResponse(estado=s["estado"], mensaje="\n".join(p for p in partes if p), urgencia=nivel, traza=traza,
                        ruta=ruta, ruta_aena=plan["ruta_aena"], fuera_de_zona=fuera,
                        establecimientos=plan["establecimientos"] if not ruta else [], opciones=opciones, resultado=resultado)


def texto_lista(lista: list[dict]) -> str:
    """Recomendación sin ruta: los establecimientos adecuados."""
    if not lista:
        return ""
    lineas = []
    for f in lista:
        extra = ", ".join(x for x in (f["direccion"], f"tel. {f['telefono']}" if f["telefono"] else None) if x)
        lineas.append(f"• {f['nombre']}" + (f" ({extra})" if extra else ""))
    return "Establecimientos adecuados:\n" + "\n".join(lineas)
