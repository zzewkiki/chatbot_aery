"""Clasifica cada mensaje en un símbolo de Σ y aplica lo que trae: síntomas, edad, medidas y respuestas."""
from app.datos import ids_alarma, lexico, preguntas_especiales
from app.motor import dialogo, edad, extractor, medidas, menciones, preguntas, seguros
from app.motor.extractor_keywords import es_si, normalizar
from app.schemas import ChatRequest, Extraccion


def aplicar_grupo(s: dict, gid: str, traza: list[str], motivo: str) -> None:
    """Fija el grupo de edad y genera los literales que usan las reglas. La partición garantiza que es uno solo."""
    s["grupo"] = gid
    literales = edad.literales(gid)
    s["presentes"] |= literales
    s["ausentes"] = (s["ausentes"] | edad.ausentes_de_edad(gid)) - s["presentes"]
    s["no_aplica"] |= edad.no_aplica(gid)
    s["respondidas"].add("grupo_edad")
    traza.append(f"Grupo de edad: {gid} ({motivo}) → literales {sorted(literales) or 'ninguno'}"
                 + (f"; no se preguntará: {sorted(edad.no_aplica(gid))}" if edad.no_aplica(gid) else ""))


def responder_especial(s: dict, id_: str, texto: str, traza: list[str]) -> bool:
    """Contesta una pregunta especial (no sí/no). Devuelve True si el texto la respondió."""
    especial = preguntas_especiales()[id_]
    if especial["tipo"] == "grupo":
        gid, motivo = edad.reconocer_en_pregunta(texto) if id_ == "grupo_edad" else edad.reconocer(texto)
        if gid is None:
            return False
        if s["grupo"] is None:
            aplicar_grupo(s, gid, traza, motivo)
        return True
    opcion = preguntas.reconocer_opcion(id_, texto, medidas.dias(texto))
    if opcion is None:
        return False
    aplicar_opcion(s, id_, opcion, traza, "respuesta a la pregunta")
    return True


def aplicar_opcion(s: dict, id_: str, opcion: dict, traza: list[str], motivo: str) -> None:
    """Aplica los efectos de la opción elegida: literales que pasan a presentes o ausentes."""
    efecto = opcion.get("efecto", {})
    presentes, ausentes = set(efecto.get("presentes", [])), set(efecto.get("ausentes", []))
    s["presentes"] |= presentes
    s["ausentes"] = (s["ausentes"] | ausentes) - s["presentes"]
    s["respondidas"].add(id_)
    traza.append(f"Respuesta a '{id_}': «{opcion['etiqueta']}» ({motivo}) → presentes {sorted(presentes) or 'ninguno'}, "
                 f"ausentes {sorted(ausentes) or 'ninguno'}")


def deducir_medidas(s: dict, texto: str, traza: list[str]) -> bool:
    """Temperatura ("39 de fiebre", "38.5 grados": desde 38 °C es fiebre) y días ("hace 4 días") del texto libre."""
    aprendio = False
    grados = medidas.temperatura(texto)
    if grados is not None:
        if medidas.es_fiebre(grados):
            traza.append(f"Temperatura {grados:g} °C ≥ {medidas.UMBRAL_FIEBRE_C:g} °C: cuenta como fiebre")
            s["presentes"].add("fiebre")
            s["ausentes"].discard("fiebre")
            aprendio = True
        elif "fiebre" in s["presentes"]:
            traza.append(f"Temperatura {grados:g} °C: menor que {medidas.UMBRAL_FIEBRE_C:g} °C, pero el texto dice fiebre: se respeta")
        else:
            traza.append(f"Temperatura {grados:g} °C: menor que {medidas.UMBRAL_FIEBRE_C:g} °C, no cuenta como fiebre")
    if "fiebre" in s["presentes"] and "duracion_fiebre" not in s["respondidas"]:
        dias = medidas.dias(texto)
        opcion = preguntas.opcion_por_dias("duracion_fiebre", dias) if dias is not None else None
        if opcion:
            aplicar_opcion(s, "duracion_fiebre", opcion, traza, f"duración detectada en el texto: {dias} días")
            aprendio = True
    return aprendio


def deducir_edad(s: dict, texto: str, traza: list[str]) -> bool:
    """Si el texto ya trae la edad ("mi hijo de 3 años") no se vuelve a preguntar. Devuelve True si aprendió algo."""
    if s["grupo"] is not None:
        return False
    gid, motivo = edad.reconocer(texto)
    if gid is None and "embarazo" in s["presentes"]:
        gid, motivo = "persona_18_59", "el embarazo implica una persona de 18 a 59 años"
    if gid is None:
        return False
    aplicar_grupo(s, gid, traza, motivo)
    return True


def _es_boton_correccion(s: dict, texto: str) -> bool:
    """True si el texto es exactamente la etiqueta de un botón de corrección del resumen."""
    normal = normalizar(texto).strip()
    return s["confirmando"] and s["correccion_modo"] == "elegir" and (
        normal == normalizar(dialogo.AGREGAR)
        or any(normal == normalizar(dialogo.texto_quitar(i)) for i in dialogo.corregibles(s["presentes"])))


def clasificar_confirmacion(s: dict, texto: str, traza: list[str]) -> str | None:
    """Respuesta al resumen («¿Es correcto?»): confirmar, corregir o None (si trae otra cosa, p. ej. más síntomas)."""
    normal = normalizar(texto).strip()
    if s["correccion_modo"] == "elegir":
        if normal == normalizar(dialogo.AGREGAR):
            s["correccion"] = {"tipo": "agregar"}
            return "corregir"
        for id_ in dialogo.corregibles(s["presentes"]):
            if normal == normalizar(dialogo.texto_quitar(id_)):
                s["correccion"] = {"tipo": "quitar", "id": id_}
                return "corregir"
    respuesta = es_si(texto)
    if respuesta is True:
        traza.append("El usuario confirma el resumen")
        return "confirmar"
    if respuesta is False or any(f in normal for f in lexico()["corregir"]):
        s["correccion"] = {"tipo": "mostrar"}
        traza.append("El usuario quiere corregir el resumen")
        return "corregir"
    return None


def clasificar(req: ChatRequest, s: dict, texto: str, traza: list[str]) -> str:
    """Clasifica la entrada en un símbolo de Σ. Aquí se consumen también el seguro y la ubicación."""
    estado = s["estado"]

    # La ubicación solo cuenta si se pidió (o si es un reintento): se ignora si llega sin haberla pedido.
    if req.lat is not None or req.ubicacion_denegada:
        if estado == "UBICACION" or (estado in ("DERIVACION", "TRIAJE") and s["centro"]):
            return "ubicacion"
        traza.append("Ubicación recibida sin haberla pedido: se ignora")
    if not texto:
        return "vacio"

    s.setdefault("menciones", set()).update(menciones.detectar(texto))

    extr, fuente = extractor.extraer(texto)
    traza += extr.correcciones                    # "Corregí 'fievre' → 'fiebre' (distancia 1)"
    traza.append(f"Extractor ({fuente}): presentes={sorted(extr.presentes)} ausentes={sorted(extr.ausentes)}"
                 + (f" candidatos={sorted(extr.candidatos)}" if extr.candidatos else ""))
    con_sintomas = bool(extr.presentes or extr.ausentes)
    alarma = extractor.hay_alarma(extr)

    # (b) En DERIVACION o UBICACION: no se preguntan candidatos
    if estado not in ("DERIVACION", "UBICACION") and extr.candidatos and not _es_boton_correccion(s, texto):
        _encolar_candidatos(s, extr, traza)

    if estado == "SEGURO" and not alarma:
        simbolo = _clasificar_seguro(s, texto, con_sintomas, traza)
        if simbolo:
            return simbolo
    if estado in ("SEGURO", "UBICACION") and con_sintomas and not alarma and s["retorno"]:
        # llegaron síntomas en mitad del triaje: se cancela la consulta del centro y se sigue con el triaje
        s["estado"], s["retorno"], s["centro"] = "TRIAJE", False, None
        estado = "TRIAJE"
        traza.append("Llegaron síntomas: se cancela la consulta del centro y se vuelve al triaje")
    if estado == "UBICACION" and not con_sintomas and not alarma:
        return "buscar_centro" if seguros.pide_centro(texto) else "invalido"

    # Resumen pendiente de confirmar: «Sí, es correcto» / «Corregir» (un candidato de alarma recién encolado se pregunta antes de confirmar)
    if estado == "TRIAJE" and s["confirmando"] and not alarma and not s.get("candidatos"):
        simbolo = clasificar_confirmacion(s, texto, traza)
        if simbolo:
            return simbolo

    # Oferta de un centro de salud (urgencia baja): sí / no
    if s["oferta"] and not alarma:
        simbolo = _responder_oferta(s, texto, traza)
        if simbolo:
            return simbolo

    # El usuario pide un establecimiento ("¿dónde me atiendo?", "hospital cerca"...)
    if not alarma and seguros.pide_centro(texto):
        traza.append("El usuario pide un establecimiento")
        return "seguro" if (s["seguro"] or s["nivel"] == "urgencia_alta") else "buscar_centro"

    # Síntomas, edad y respuestas a las preguntas del triaje
    pendiente = s["pendiente"]    # se guarda antes de limpiarlo, para evaluar la alarma de ESTE mensaje
    alarmas_antes = s["presentes"] & ids_alarma()
    es_candidato_actual = s.get("candidato_alarma") and s["candidato_alarma"] == pendiente
    contestada, alarma_respuesta = _responder_pendiente(s, pendiente, texto, traza, alarmas_antes, es_candidato_actual)
    if contestada:
        s["pendiente"] = None
    s["presentes"] |= extr.presentes
    s["ausentes"] = (s["ausentes"] | extr.ausentes) - s["presentes"]
    con_edad = deducir_edad(s, texto, traza)
    con_medidas = deducir_medidas(s, texto, traza)
    if alarma or alarma_respuesta:
        return "alarma"
    if contestada:
        return "respuesta"
    if con_sintomas or con_edad or con_medidas or (estado not in ("DERIVACION", "UBICACION") and s.get("candidatos") and not es_candidato_actual):
        s["aclaracion"] = None
        return "sintomas"

    # Mensaje incompleto: dice que algo le pasa pero no qué ("tengo dolor", "me siento mal", «Otro síntoma»)
    if estado in ("SALUDO", "TRIAJE", "ERROR", "DERIVACION"):
        simbolo = _clasificar_incompleto(s, texto, traza)
        if simbolo:
            return simbolo
    return "invalido"


def _encolar_candidatos(s: dict, extr: Extraccion, traza: list[str]) -> None:
    """Encola los candidatos de alarma del mensaje que aún no se conocen, para preguntarlos uno por uno."""
    for c in sorted(extr.candidatos):
        if c not in s["presentes"] and c not in s["ausentes"] and c not in s.setdefault("candidatos", []):
            s["candidatos"].append(c)
            traza.append(f"Candidato de alarma detectado: {c} (se preguntará)")


def _clasificar_seguro(s: dict, texto: str, con_sintomas: bool, traza: list[str]) -> str | None:
    """Respuesta a «¿qué seguro tienes?». None si el mensaje trae síntomas y hay que seguir clasificándolo."""
    sid = seguros.reconocer(texto)
    if sid:
        s["seguro"], s["seguro_intentos"] = sid, 0
        traza.append(f"Seguro reconocido: {sid}")
        return "seguro"
    if seguros.pide_centro(texto):
        return "buscar_centro"
    if not con_sintomas:
        s["seguro_intentos"] += 1
        if s["seguro_intentos"] >= 2:
            s["seguro"] = "no_se"
            traza.append("No reconocí el seguro dos veces: se asume 'no sé'")
            return "seguro"
        return "invalido"
    return None


def _responder_oferta(s: dict, texto: str, traza: list[str]) -> str | None:
    """Sí / no a la oferta de un centro de salud (urgencia baja). None si no es un sí ni un no."""
    r = es_si(texto)
    if r is not None:
        s["oferta"] = False
        traza.append(f"Respuesta a la oferta de un centro de salud: {'sí' if r else 'no'}")
        if r:
            return "seguro" if s["seguro"] else "buscar_centro"
        return "respuesta"
    return None


def _responder_pendiente(s: dict, pendiente: str | None, texto: str, traza: list[str], alarmas_antes: set[str],
                         es_candidato_actual) -> tuple[bool, bool]:
    """Aplica la respuesta a la pregunta pendiente, con los reintentos ante una respuesta ambigua.

    Devuelve (contestada, alarma_respuesta): si quedó respondida y si ESTE mensaje dio un signo de alarma."""
    contestada, alarma_respuesta = False, False
    if pendiente in preguntas_especiales():
        contestada = responder_especial(s, pendiente, texto, traza)
        alarma_respuesta = bool((s["presentes"] & ids_alarma()) - alarmas_antes)      # p. ej. «Fuerte y no se me pasa»
    elif pendiente:
        r = es_si(texto)
        if r is not None:
            (s["presentes"] if r else s["ausentes"]).add(pendiente)
            traza.append(f"Respuesta a '{pendiente}': {'sí' if r else 'no'}")
            contestada = True
            alarma_respuesta = r and pendiente in ids_alarma()     # solo la alarma de ESTE mensaje cuenta
            if s.get("candidatos") and s["candidatos"][0] == pendiente:
                s["candidatos"].pop(0)
            s["candidato_alarma"] = None
            s.setdefault("candidato_intentos", {})[pendiente] = 0
            s.setdefault("pregunta_intentos", {})[pendiente] = 0
        elif es_candidato_actual or pendiente in ids_alarma():
            # Respuesta ambigua a alarma (candidato o pregunta directa del árbol):
            # Máximo 1 repetición; a la 2ª respuesta ambigua se asume PRESENTE por precaución
            intentos = s.setdefault("candidato_intentos" if es_candidato_actual else "pregunta_intentos", {}).get(pendiente, 0) + 1
            if es_candidato_actual:
                s["candidato_intentos"][pendiente] = intentos
            else:
                s["pregunta_intentos"][pendiente] = intentos
            if intentos >= 2:
                # Tras la 2ª respuesta ambigua, se trata como PRESENTE por precaución (deriva a emergencia)
                s["presentes"].add(pendiente)
                s["candidato_precaucion"] = True
                traza.append(f"Por precaución se asume presencia del síntoma de alarma '{pendiente}' tras {intentos} respuestas ambiguas")
                contestada = True
                alarma_respuesta = True
                if s.get("candidatos") and s["candidatos"][0] == pendiente:
                    s["candidatos"].pop(0)
                s["candidato_alarma"] = None
                s.setdefault("candidato_intentos", {})[pendiente] = 0
                s.setdefault("pregunta_intentos", {})[pendiente] = 0
            else:
                # NUNCA marcar ausente por algo que no sea un "no" claro. Se mantiene para repetir la pregunta.
                traza.append(f"Respuesta ambigua a '{pendiente}': se repetirá la pregunta sin marcar ausente (intento {intentos}/2)")
                contestada = False
        else:
            # Pregunta NO de alarma con respuesta ambigua ("no sé", etc.):
            # Máximo 2 repeticiones; a la 3.ª respuesta ambigua se asume ausente
            intentos = s.setdefault("pregunta_intentos", {}).get(pendiente, 0) + 1
            s["pregunta_intentos"][pendiente] = intentos
            if intentos > 2:
                s["ausentes"].add(pendiente)
                s.setdefault("sin_confirmar", set()).add(pendiente)
                traza.append(f"Tras 2 repeticiones con duda se asume '{pendiente}' como ausente")
                contestada = True
                s["pregunta_intentos"][pendiente] = 0
            else:
                traza.append(f"Respuesta ambigua a '{pendiente}': repetición {intentos}/2")
                contestada = False
    return contestada, alarma_respuesta


def _clasificar_incompleto(s: dict, texto: str, traza: list[str]) -> str | None:
    """Mensaje incompleto: pide aclarar dónde o qué le pasa. None si no es un mensaje incompleto."""
    tipo = "libre" if dialogo.es_otro(texto) else dialogo.tipo_incompleto(texto)
    if tipo is None and s["aclaracion"] in ("donde", "que", "agregar"):
        tipo = s["aclaracion"]                       # sigue aclarando: se repite la misma pregunta
    if tipo:
        s["aclaracion"] = tipo
        traza.append(f"Mensaje incompleto: se pregunta {dialogo.MENSAJE_ACLARAR[tipo]!r}")
        return "incompleto"
    return None
