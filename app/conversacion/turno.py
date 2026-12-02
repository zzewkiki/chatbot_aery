"""Un turno de la conversación: procesa el mensaje, deshace un paso o repite la pregunta pendiente."""
from app.conversacion.clasificar import clasificar
from app.conversacion.respuestas import (derivar, explicar, mostrar_ruta, opciones_seguro, opciones_si_no,
                                         opciones_ubicacion, pedir_confirmacion, resumen_grupo,
                                         texto_pedir_ubicacion)
from app.conversacion.sesion import (AVISO, MAX_TURNOS, apilar, ausentes_arbol, modo_clinica, nueva_sesion, paso,
                                     sesiones)
from app.datos import cargar, ids_alarma, nombre
from app.motor import arbol, dialogo, extractor, fsm, inferencia, preguntas, relaciones, vista
from app.schemas import ChatRequest, ChatResponse


def procesar(req: ChatRequest, nueva_consulta: bool = False) -> ChatResponse:
    """Cuerpo del chat, fuera del limitador de peticiones. Agrega «Me equivoqué» cuando hay algo que deshacer."""
    respuesta = _procesar(req, nueva_consulta)
    s = sesiones.get(req.sesion)
    if s and s["pila"] and not any(o.accion == "deshacer" for o in respuesta.opciones):
        respuesta.opciones = [*respuesta.opciones, dialogo.opcion_deshacer()]
    if req.vista == "paciente":
        respuesta.traza = vista.limpiar_traza(respuesta.traza)
    return respuesta


def _trae_sintomas(texto: str) -> bool:
    """«¿Por qué tengo fiebre?» no es «¿por qué me preguntas esto?»: si hay síntomas, es un mensaje normal."""
    e, _ = extractor.extraer(texto)
    return bool(e.presentes or e.ausentes)


def deshacer(s: dict, traza: list[str]) -> ChatResponse:
    """«Me equivoqué»: restaura el estado anterior y repite la pregunta de entonces.

    Es una máquina de Mealy EXTENDIDA CON PILA: una máquina de estados finita solo recuerda en qué estado está, no
    cómo llegó; deshacer exige recordar la historia, así que la sesión guarda los últimos MAX_PILA estados."""
    if not s["pila"]:
        paso(s, "deshacer", traza, "pila vacía: no hay nada que deshacer")
        return ChatResponse(estado=s["estado"], traza=traza, mensaje="No hay nada que deshacer.")
    habia_alarma = s["alarma_ultima"]
    actual = s["estado"]
    paso(s, "deshacer", traza)
    anterior, pila = s["pila"].pop(), s["pila"]
    s.clear()
    s.update(anterior)
    s["pila"] = pila
    if s["estado"] in ("SALUDO", "TRIAJE"):
        s["cuadros"] = []
    traza.append(f"Mealy+pila: se restaura el estado {s['estado']} (antes era {actual}); quedan {len(pila)} pasos que deshacer")
    avisos = ["Sin problema, volvamos atrás."]
    if habia_alarma:
        avisos.append(dialogo.AVISO_DESHACER_ALARMA)
        traza.append("Se deshizo una respuesta que había dado alarma: se restaura igual, pero se avisa")
    respuesta = reiterar(s, traza)          # después de la traza: la respuesta copia la lista al construirse
    respuesta.mensaje = " ".join(avisos) + "\n" + respuesta.mensaje
    return respuesta


def reiterar(s: dict, traza: list[str]) -> ChatResponse:
    """Repite la pregunta que correspondía al estado restaurado."""
    estado = s["estado"]
    if estado == "SEGURO":
        return ChatResponse(estado=estado, traza=traza, opciones=opciones_seguro(),
                            mensaje="Para indicarte el centro de salud más cercano, ¿qué seguro tienes?")
    if estado == "UBICACION":
        return ChatResponse(estado=estado, traza=traza, opciones=opciones_ubicacion(), mensaje=texto_pedir_ubicacion(s))
    if estado == "DERIVACION":
        if s["oferta"]:
            return ChatResponse(estado=estado, traza=traza, opciones=opciones_si_no(),
                                mensaje="¿Quieres que te indique un centro de salud cercano por si lo necesitas?")
        return ChatResponse(estado=estado, traza=traza, mensaje="Listo. Cuéntame qué síntomas tienes para empezar de nuevo.")
    if estado == "TRIAJE":
        if s["confirmando"] and s["correccion_modo"] == "elegir":
            return ChatResponse(estado=estado, traza=traza, opciones=dialogo.opciones_quitar(s["presentes"]),
                                mensaje="¿Qué quieres corregir?")
        if s["confirmando"]:
            return pedir_confirmacion(s, traza)
        if s["aclaracion"]:
            return ChatResponse(estado=estado, traza=traza, opciones=dialogo.opciones_aclarar(s["aclaracion"]),
                                mensaje=dialogo.MENSAJE_ACLARAR[s["aclaracion"]])
        pregunta_id = s["pendiente"] or arbol.siguiente_pregunta(s["presentes"], ausentes_arbol(s))
        if pregunta_id is None:
            return pedir_confirmacion(s, traza)
        s["pendiente"] = pregunta_id
        texto, opciones = dialogo.pregunta_y_opciones(pregunta_id)
        return ChatResponse(estado=estado, traza=traza, opciones=opciones, mensaje=texto)
    return ChatResponse(estado=estado, traza=traza, opciones=dialogo.opciones_atajos(), mensaje=f"{dialogo.SALUDO} {AVISO}")


def _procesar(req: ChatRequest, nueva_consulta: bool = False) -> ChatResponse:
    s = sesiones.setdefault(req.sesion, nueva_sesion())
    if s.get("seguro") is None and modo_clinica():
        s["seguro"] = "eps_privado"
    traza: list[str] = ["Nueva consulta"] if nueva_consulta else []
    anterior = s["estado"]
    texto = req.mensaje.strip()

    if texto and req.lat is None and not req.ubicacion_denegada and dialogo.es_deshacer(texto):
        traza.append("El usuario pide deshacer el último paso")
        return deshacer(s, traza)
    if (texto and s["pendiente"] and req.lat is None and not req.ubicacion_denegada and dialogo.es_por_que(texto)
            and not _trae_sintomas(texto)):
        return explicar(s, traza, vista_modo=req.vista)
    if texto or req.lat is not None or req.ubicacion_denegada:        # una respuesta del usuario: se guarda el estado
        apilar(s)

    simbolo = clasificar(req, s, texto, traza)
    aclaracion = s.pop("aclaracion_temporal", None)     # solo vale para la respuesta de ESTE turno
    s["alarma_ultima"] = simbolo == "alarma"
    salida = paso(s, simbolo, traza)

    if salida == "reiniciar":
        sesiones[req.sesion] = nueva_sesion(seguro=s["seguro"])
        if simbolo in ("sintomas", "incompleto"):
            # el mensaje trae síntomas: no se pierde, se procesa como nueva consulta (el seguro se conserva)
            return _procesar(req, nueva_consulta=True)
        return ChatResponse(estado=fsm.Q0, mensaje="Empecemos una nueva consulta. ¿Qué síntomas tienes?", traza=traza)
    if salida == "saludar":
        return ChatResponse(estado=s["estado"], traza=traza, opciones=dialogo.opciones_atajos(),
                            mensaje=f"{dialogo.SALUDO} {AVISO}")
    if salida == "ayuda":
        return ChatResponse(estado=s["estado"], traza=traza, opciones=dialogo.opciones_atajos(), mensaje=dialogo.AYUDA)
    if salida == "aclarar":
        tipo = s["aclaracion"] or "libre"
        return ChatResponse(estado=s["estado"], traza=traza, opciones=dialogo.opciones_aclarar(tipo),
                            mensaje=dialogo.MENSAJE_ACLARAR[tipo])
    if salida == "emergencia":
        # La urgencia ya está decidida (alta); la inferencia solo agrega el cuadro y su traza.
        hechos, pasos, _ = inferencia.inferir(inferencia.literales(s["presentes"], s["ausentes"]))
        traza += pasos
        motivo = ("Por precaución, al no poder descartar este síntoma de alarma, te recomendamos acudir de inmediato a emergencias."
                  if s.pop("candidato_precaucion", False) else "Signo de alarma detectado.")
        return derivar(s, "urgencia_alta", traza, cuadros=inferencia.cuadros(hechos), hechos=hechos,
                       motivo=motivo, modo=req.vista)

    # Consulta de un establecimiento: seguro → ubicación → ruta
    respuesta = _responder_centro(req, s, salida, anterior, traza)
    if respuesta is not None:
        return respuesta

    prefijo_extra = ""
    if salida == "corregir":
        respuesta, prefijo_extra = _corregir(s, traza)
        if respuesta is not None:
            return respuesta
    if salida == "concluir":
        # confirmado: ahora sí se concluye con lo que hay (la transición (TRIAJE, confirmar) ya llevó a DERIVACION)
        s["confirmando"], s["correccion_modo"] = False, None
        hechos, pasos, iters = inferencia.inferir(inferencia.literales(s["presentes"], s["ausentes"]))
        traza += pasos
        traza.append(f"Inferencia final terminó en {iters} iteraciones")
        urg = inferencia.urgencia(hechos)
        if urg is None:
            traza.append("Sin conclusión: derivación segura por defecto (centro de salud)")
        return derivar(s, urg or "urgencia_media", traza, cuadros=inferencia.cuadros(hechos), hechos=hechos, modo=req.vista)

    return _avanzar_triaje(req, s, salida, prefijo_extra, traza, aclaracion)


def _responder_centro(req: ChatRequest, s: dict, salida: str, anterior: str, traza: list[str]) -> ChatResponse | None:
    """Consulta de un establecimiento: seguro → ubicación → ruta. None si la salida no es de esta consulta."""
    if salida in ("pedir_seguro", "pedir_ubicacion") and anterior not in ("SEGURO", "UBICACION"):
        iniciar_centro(s, anterior, traza)
    if salida == "pedir_seguro":
        return ChatResponse(estado=s["estado"], traza=traza, opciones=opciones_seguro(),
                            mensaje="Para indicarte el centro de salud más cercano, ¿qué seguro tienes?")
    if salida == "repetir_seguro":
        return ChatResponse(estado=s["estado"], traza=traza, opciones=opciones_seguro(),
                            mensaje="Perdona, no te entendí. ¿Qué seguro tienes? Elige una opción o escríbelo.")
    if salida == "pedir_ubicacion":
        return ChatResponse(estado=s["estado"], traza=traza, opciones=opciones_ubicacion(),
                            mensaje=texto_pedir_ubicacion(s))
    if salida == "repetir_ubicacion":
        return ChatResponse(estado=s["estado"], traza=traza, opciones=opciones_ubicacion(),
                            mensaje="Necesito tu ubicación para indicarte la ruta. Usa «Compartir mi ubicación» "
                                    "o elige no compartirla y te doy la recomendación sin ruta.")
    if salida == "mostrar_ruta":
        return mostrar_ruta(req, s, traza)
    if salida == "cerrar":
        return ChatResponse(estado=s["estado"], traza=traza,
                            mensaje="Entendido. Si luego necesitas un centro de salud, escribe «centro de salud cercano». "
                                    "Cuídate y vigila tus síntomas.")
    return None


def _corregir(s: dict, traza: list[str]) -> tuple[ChatResponse | None, str]:
    """«Corregir» en el resumen: muestra qué se puede corregir, pide el síntoma que falta o quita el elegido.

    Devuelve (respuesta, "") si hay que responder ya, o (None, prefijo) si se quitó un síntoma y sigue el triaje."""
    correccion, s["correccion"] = s["correccion"] or {"tipo": "mostrar"}, None
    if correccion["tipo"] == "mostrar":
        if s["correcciones"] >= dialogo.MAX_CORRECCIONES:
            traza.append(f"Ya se corrigió {s['correcciones']} veces: no se ofrecen más correcciones")
            return ChatResponse(estado=s["estado"], traza=traza, opciones=dialogo.opciones_confirmar(False),
                                mensaje="Ya corregimos varias veces. Si algo no calza, empieza una «Nueva consulta»; "
                                        "si no, confirma. " + dialogo.texto_resumen(s["presentes"], s["ausentes"], resumen_grupo(s),
                                                                                    menciones=s.get("menciones"))), ""
        s["correccion_modo"] = "elegir"
        return ChatResponse(estado=s["estado"], traza=traza, opciones=dialogo.opciones_quitar(s["presentes"]),
                            mensaje="¿Qué quieres corregir?"), ""
    s["correcciones"] += 1
    s["confirmando"], s["correccion_modo"] = False, None
    if correccion["tipo"] == "agregar":
        s["aclaracion"] = "agregar"
        traza.append("Corrección: el usuario agregará otro síntoma")
        return ChatResponse(estado=s["estado"], traza=traza, opciones=dialogo.opciones_aclarar("agregar"),
                            mensaje=dialogo.MENSAJE_ACLARAR["agregar"]), ""
    quitar_sintoma(s, correccion["id"], traza)
    return None, f"Listo, quité «{nombre(correccion['id'])}». "


def _avanzar_triaje(req: ChatRequest, s: dict, salida: str, prefijo_extra: str, traza: list[str],
                    aclaracion: dict | None = None) -> ChatResponse:
    """Tras una respuesta del triaje: tope de turnos, motor lógico y el paso siguiente (derivar si la urgencia es
    alta, preguntar un candidato de alarma, hacer la siguiente pregunta del árbol o pedir confirmar el resumen).

    `aclaracion` (temporalidad): {"id": síntoma, "texto": ...} reemplaza la pregunta de ese síntoma (no es un «no te
    entendí»); con "id" None, su texto va antes de la pregunta («Entiendo que hubo fiebre hace 3 días. »)."""
    if aclaracion and aclaracion["id"] is None:
        prefijo_extra += aclaracion["texto"]
    # 3. Motor lógico + matriz como filtro previo
    s["confirmando"], s["correccion_modo"] = False, None
    s["turnos"] += 1
    if s["turnos"] >= MAX_TURNOS and s.get("pendiente"):
        pend = s["pendiente"]
        if pend in ids_alarma():
            s["presentes"].add(pend)
            s["candidato_precaucion"] = True
            traza.append(f"Tope de turnos alcanzado ({MAX_TURNOS}): por precaución se asume presencia del síntoma de alarma '{pend}'")
            if s.get("candidatos") and s["candidatos"][0] == pend:
                s["candidatos"].pop(0)
            s["candidato_alarma"] = None
        else:
            s["ausentes"].add(pend)
            s.setdefault("sin_confirmar", set()).add(pend)
            traza.append(f"Tope de turnos: '{pend}' sin confirmar, asumido ausente")
        s["pendiente"] = None

    hechos, pasos, iters = inferencia.inferir(inferencia.literales(s["presentes"], s["ausentes"]))
    traza.append(f"Matriz síntoma-cuadro (candidatos): {relaciones.candidatos(s['presentes'])}")
    traza += pasos
    traza.append(f"Inferencia terminó en {iters} iteraciones")
    urg = inferencia.urgencia(hechos)

    # 4. Candidatos pendientes de alarma, Árbol: siguiente pregunta, o concluir
    if urg == "urgencia_alta":                        # alarma: se deriva de inmediato, sin pedir confirmación
        paso(s, "conclusion", traza, "urgencia alta: no se pide confirmación")
        motivo = ("Por precaución, al no poder descartar este síntoma de alarma, te recomendamos acudir de inmediato a emergencias."
                  if s.pop("candidato_precaucion", False) else "")
        return derivar(s, urg, traza, cuadros=inferencia.cuadros(hechos), hechos=hechos, motivo=motivo, modo=req.vista)

    if s.get("candidatos"):
        prox = s["candidatos"][0]
        s["pendiente"] = prox
        s["candidato_alarma"] = prox
        traza.append(f"Confirmando candidato de alarma: {prox}")
        prefijo = prefijo_extra + ("Perdona, no te entendí bien. " if salida == "repetir" else "")
        texto_pregunta, opciones = dialogo.pregunta_y_opciones(prox)
        return ChatResponse(estado=s["estado"], mensaje=prefijo + texto_pregunta, traza=traza, opciones=opciones)

    prox = arbol.siguiente_pregunta(s["presentes"], ausentes_arbol(s))
    if prox is None or s["turnos"] >= MAX_TURNOS:     # fin del interrogatorio: antes de concluir, se confirma
        return pedir_confirmacion(s, traza, prefijo_extra + ("Perdona, no te entendí. " if salida == "repetir" else ""))

    s["pendiente"] = prox
    traza.append(f"Árbol: siguiente pregunta → {prox}")
    prefijo = prefijo_extra + ("Perdona, no te entendí. " if salida == "repetir" else "")
    texto_pregunta, opciones = dialogo.pregunta_y_opciones(prox)
    if aclaracion and aclaracion["id"] == prox:          # respuesta con tiempo pasado: se aclara, con los mismos botones
        prefijo, texto_pregunta = prefijo_extra, aclaracion["texto"]
    elif salida == "preguntar" and not prefijo and s["turnos"] > 1 and not s.get("alarma_ultima"):
        # acuse breve de la respuesta anterior (determinista, por turno); no en la primera pregunta ni tras una alarma
        prefijo = dialogo.acuse(s["turnos"])
    return ChatResponse(estado=s["estado"], mensaje=prefijo + texto_pregunta, traza=traza, opciones=opciones)


def quitar_sintoma(s: dict, id_: str, traza: list[str]) -> None:
    """El usuario dice que NO tiene ese síntoma: pasa a ausente. Si disparaba un seguimiento, este y sus efectos se anulan."""
    s["presentes"].discard(id_)
    s["ausentes"].add(id_)
    s.setdefault("sin_confirmar", set()).discard(id_)
    for sg in cargar("arbol").get("seguimientos", []):
        if sg["si"] == id_:
            s["respondidas"].discard(sg["pregunta"])
            for op in preguntas.opciones_de(sg["pregunta"]):
                for lit in op.get("efecto", {}).get("presentes", []) + op.get("efecto", {}).get("ausentes", []):
                    s["presentes"].discard(lit)
                    s["ausentes"].discard(lit)
    traza.append(f"Corrección: quito «{nombre(id_)}» (pasa a ausente) y vuelvo a razonar")


def iniciar_centro(s: dict, anterior: str, traza: list[str]) -> None:
    """Empieza la consulta de un establecimiento. Si no hay triaje se usa el nivel de centro de salud."""
    nivel = s["nivel"] or "urgencia_media"
    s["centro"] = {"nivel": nivel}
    traza.append(f"Consulta de establecimiento: nivel {nivel}" + ("" if s["nivel"] else " (aún no hay triaje: centro de salud)"))
    if anterior == "TRIAJE":
        s["retorno"] = True
        traza.append("Interrupción del triaje: se guarda el estado TRIAJE para volver al terminar")
