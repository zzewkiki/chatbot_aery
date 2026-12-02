"""Textos y botones del diálogo (sin estado): preguntas, atajos y aclaraciones. Todo determinista, sin LLM."""
from app.datos import grupos_edad, ids_alarma, lexico, literales_edad, nombre, pregunta, preguntas_especiales
from app.motor import fichas, relaciones
from app.motor.extractor_keywords import normalizar
from app.schemas import Opcion

# Los botones envían su etiqueta como mensaje; el extractor la entiende porque contiene las claves del síntoma.
ATAJOS = ["Fiebre", "Tos", "Dolor de garganta", "Diarrea", "Dolor de cabeza", "Otro síntoma"]
DONDE = ["Pecho", "Cabeza", "Garganta", "Barriga", "Cuerpo/músculos", "Detrás de los ojos", "Otro lugar"]   # Pecho primero: es alarma
QUE = ["Fiebre", "Tos", "Dolor de garganta", "Diarrea", "Vómitos", "Dolor de cabeza", "Cansancio", "Otro síntoma"]

AYUDA = "No estoy seguro de haber entendido. ¿Alguno de estos se parece a lo que sientes?"
# Completo: ya aclara que no da diagnósticos y qué hacer en una emergencia, así que no se le agrega AVISO.
SALUDO = ("¡Hola! Soy æry, el asistente de pre-triaje de æna. Cuéntame qué síntomas tienes o elige una opción. "
          "Te orientaré sobre qué tan urgente es y dónde atenderte, pero no doy diagnósticos médicos. "
          "Si es una emergencia, llama al SAMU 106.")
MENSAJE_ACLARAR = {
    "donde": "¿Dónde te duele?",
    "que": "¿Qué sientes?",
    "libre": "Cuéntame con tus palabras qué sientes.",
    "agregar": "¿Qué otro síntoma tienes? Elige uno o cuéntamelo con tus palabras.",
    "zona": "Por ahora no tengo preguntas para dolor en esa zona. ¿Hay algún otro síntoma, como fiebre, tos o malestar?",
}
# Saludos como mensaje completo: se responden con el saludo inicial (igual que un mensaje vacío)
SALUDOS = frozenset({"hola", "buenas", "buenos dias", "buenas tardes", "buenas noches", "hey"})
# Partes del cuerpo que el léxico no tiene: tras «¿Dónde te duele?» no se repite la pregunta (normalizadas, sin tildes)
ZONAS_SIN_PREGUNTAS = frozenset({"rodilla", "rodillas", "espalda", "brazo", "brazos", "pierna", "piernas", "pie", "pies",
                                 "mano", "manos", "hombro", "hombros", "cuello", "codo", "codos", "tobillo", "tobillos",
                                 "muneca", "munecas", "cadera", "columna", "cintura", "dedo", "oido", "oidos", "muela",
                                 "muelas", "diente", "dientes"})


def es_saludo(texto: str) -> bool:
    return " ".join(normalizar(texto).split()) in SALUDOS


def nombra_zona_sin_preguntas(texto: str) -> bool:
    return any(t in ZONAS_SIN_PREGUNTAS for t in normalizar(texto).split())


def _opciones(etiquetas: list[str]) -> list[Opcion]:
    return [Opcion(etiqueta=e, valor=e) for e in etiquetas]


def opciones_si_no() -> list[Opcion]:
    return [Opcion(etiqueta="Sí", valor="sí"), Opcion(etiqueta="No", valor="no")]


def opciones_atajos() -> list[Opcion]:
    return _opciones(ATAJOS)


def opciones_aclarar(tipo: str) -> list[Opcion]:
    return _opciones({"donde": DONDE, "que": QUE, "agregar": QUE, "zona": ATAJOS}.get(tipo, []))


def pregunta_y_opciones(id_: str) -> tuple[str, list[Opcion]]:
    """Texto y botones de una pregunta del árbol. Sin '(sí / no)': los botones ya lo dicen."""
    especial = preguntas_especiales().get(id_)
    if especial and especial["tipo"] == "grupo":
        botones = _opciones([g["etiqueta"] for g in grupos_edad().values()])
    elif especial:
        botones = _opciones([o["etiqueta"] for o in especial["opciones"]])
    else:
        botones = opciones_si_no()
    return pregunta(id_), botones + [opcion_por_que()]


def texto_aclaracion_temporal(id_: str, tiempo: str | None, verbo_pasado: bool) -> str:
    """Respuesta con tiempo pasado («hace 3 días tuve»): no es un «no te entendí», se aclara si lo hay ahora.
    Impersonal, para que sirva también si la consulta es por otra persona."""
    sintoma = nombre(id_)
    if verbo_pasado or not tiempo:
        return f"Entiendo que hubo {sintoma} {tiempo or 'antes'}. ¿Hay {sintoma} ahora mismo?"
    return f"Entiendo que fue {tiempo}. ¿Hay {sintoma} ahora mismo?"


def texto_antecedente(ids: set[str], tiempo: str | None) -> str:
    """Prefijo cuando el texto libre cuenta síntomas pasados sin decir si siguen («hace 3 días tuve fiebre»)."""
    nombres = sorted(nombre(i) for i in ids)
    lista = " y ".join(nombres) if len(nombres) <= 2 else ", ".join(nombres[:-1]) + " y " + nombres[-1]
    return f"Entiendo que hubo {lista} {tiempo or 'antes'}. "


def _contiene(tokens: list[str], frase: list[str]) -> bool:
    n = len(frase)
    return any(tokens[i:i + n] == frase for i in range(len(tokens) - n + 1))


def tipo_incompleto(texto: str) -> str | None:
    """¿El mensaje dice que algo le pasa pero no QUÉ? 'donde' ("tengo dolor"), 'que' ("me siento mal") o None.
    Solo se usa cuando no se reconoció ningún síntoma."""
    lex = lexico()
    tokens = normalizar(texto).split()
    halladas = [f for f in lex["incompletos"] if _contiene(tokens, f.split())]
    if not halladas:
        return None
    return "que" if any(f in lex["incompletos_que"] for f in halladas) else "donde"


POR_QUE = "¿Por qué?"
SIN_PREGUNTA = "No hay una pregunta pendiente que explicar."


def opcion_por_que() -> Opcion:
    return Opcion(etiqueta=POR_QUE, valor=POR_QUE, accion="por_que")


def es_por_que(texto: str) -> bool:
    """«¿Por qué?», «¿Por qué me preguntas esto?», «¿para qué?»: frase corta que empieza con por qué / para qué."""
    tokens = normalizar(texto).split()
    return 0 < len(tokens) <= 8 and any(tokens[:len(f.split())] == f.split() for f in lexico()["por_que"])


def _unir(nombres: list[str]) -> str:
    return nombres[0] if len(nombres) == 1 else ", ".join(nombres[:-1]) + " y " + nombres[-1]


def explicacion(id_: str, presentes: set[str], vista: str = "tecnica") -> tuple[str, list[str]]:
    """Por qué se hace esa pregunta, con relaciones.py: los cuadros candidatos actuales que tienen ese literal en sus
    reglas. Devuelve (texto, ids de los cuadros nombrados)."""
    cuadros = relaciones.cuadros_de_pregunta(id_, presentes)
    nombres = [fichas.nombre_en_frase(c) for c in cuadros]
    dicho = sorted({nombre(i) for i in presentes - literales_edad()})
    partes = []
    if id_ in ids_alarma():
        partes.append("Es una pregunta de seguridad: descarta un signo de alarma que necesita emergencias.")
    if vista == "paciente":
        if cuadros:
            intro = f"Con {_unir(dicho)}, esta" if dicho else "Esta"
            partes.append(f"{intro} respuesta ayuda a precisar qué tan urgente es tu caso.")
        return " ".join(partes) or "Sirve para decidir qué tan urgente es tu caso.", []
    if nombres:
        verbo = "ayuda a distinguir entre" if len(nombres) > 1 else "ayuda a confirmar o descartar"
        intro = f"Con {_unir(dicho)}, esta" if dicho else "Esta"
        partes.append(f"{intro} respuesta {verbo} {_unir(nombres)}.")
    if relaciones.afecta_la_urgencia(id_) and id_ not in ids_alarma():
        partes.append("También puede subir qué tan urgente es tu caso.")
    return " ".join(partes) or "Sirve para decidir qué tan urgente es tu caso.", cuadros


def es_otro(texto: str) -> bool:
    """«Otro síntoma», «otro lugar»: quiere describirlo con sus palabras."""
    tokens = normalizar(texto).split()
    return any(_contiene(tokens, f.split()) for f in lexico()["otro"])


DESHACER = "Me equivoqué"
AVISO_DESHACER_ALARMA = "Si de verdad tienes ese síntoma, acude a emergencias o llama al SAMU 106."


def es_deshacer(texto: str) -> bool:
    """«Me equivoqué», «deshacer», «volver atrás»."""
    tokens = normalizar(texto).split()
    return any(_contiene(tokens, f.split()) for f in lexico()["deshacer"])


def opcion_deshacer() -> Opcion:
    return Opcion(etiqueta=DESHACER, valor=DESHACER, accion="deshacer")


# ---------- confirmación antes de concluir ----------
CONFIRMAR = "Sí, es correcto"
CORREGIR = "Corregir"
AGREGAR = "Agregar otro síntoma"
MAX_CORRECCIONES = 3        # tope: así el diálogo de corrección siempre termina


def corregibles(presentes: set[str]) -> list[str]:
    """Lo que el usuario puede quitar: síntomas y factores presentes (no la edad, que se fija por grupo), por nombre."""
    return sorted(presentes - literales_edad(), key=nombre)


def texto_quitar(id_: str) -> str:
    return f"Quitar {nombre(id_)}"


def _lista(ids, conjuncion: str = "y") -> str:
    """«fiebre, tos y diarrea» (o con «ni»): nombres legibles, ordenados, nunca ids."""
    nombres = sorted({nombre(i) for i in ids})
    if len(nombres) <= 1:
        return "".join(nombres)
    return ", ".join(nombres[:-1]) + f" {conjuncion} " + nombres[-1]


MAX_AUSENTES_LISTADOS = 4     # con más, las alarmas descartadas se resumen en una frase


def _grupo_con_articulo(grupo: str) -> str:
    texto = grupo[0].lower() + grupo[1:]
    return ("una " if texto.startswith("persona") else "un ") + texto


def texto_resumen(presentes: set[str], ausentes: set[str], grupo: str | None,
                  sin_confirmar: set[str] | None = None, menciones: set[str] | None = None) -> str:
    """«Esto es lo que entendí: hay … No hay … ¿Es correcto?» en persona neutra, con nombres legibles, nunca ids.

    Si la lista de lo que no hay es larga, las alarmas descartadas se resumen: «y se descartaron los signos de alarma
    que pregunté» (no «no hay signos de alarma»: solo se descartaron los que se preguntaron)."""
    tiene = presentes - literales_edad()
    dudosos = (sin_confirmar or set()) - literales_edad()
    no_tiene = (ausentes - dudosos) - literales_edad()
    texto = "Esto es lo que entendí: " + (f"hay {_lista(tiene)}." if tiene else "no se mencionaron síntomas.")
    if no_tiene:
        alarmas, otros = no_tiene & ids_alarma(), no_tiene - ids_alarma()
        if len(no_tiene) <= MAX_AUSENTES_LISTADOS or not alarmas:
            texto += f" No hay {_lista(no_tiene, 'ni')}."
        elif otros:
            texto += f" No hay {_lista(otros, 'ni')}, y se descartaron los signos de alarma que pregunté."
        else:
            texto += " Se descartaron los signos de alarma que pregunté."
    if dudosos:
        texto += " Sin confirmar: " + _lista(dudosos) + "."
    if menciones:
        texto += f" También se mencionó: {', '.join(sorted(menciones))} (no se usa para decidir)."
    if grupo:
        texto += f" La consulta es para {_grupo_con_articulo(grupo)}."
    return texto + " ¿Es correcto?"


# ---------- tono: acuses y progreso (deterministas: dependen del número de turno, nunca del azar) ----------
ACUSES = ("Gracias.", "Entendido.", "Bien, anotado.", "De acuerdo.")
PROGRESO = "Vamos bien: unas preguntas más y te digo a dónde ir."
CADA_PROGRESO = 4             # cada 4 turnos, el aviso de progreso
CIERRE_EMPATICO = "Gracias por contarme. Con eso ya puedo orientarte."   # va antes de la indicación (no en urgencia alta)


def acuse(turno: int) -> str:
    """Acuse breve antes de la siguiente pregunta del árbol: rota según el turno."""
    texto = ACUSES[turno % len(ACUSES)]
    if turno % CADA_PROGRESO == 0:
        texto += " " + PROGRESO
    return texto + " "


def opciones_confirmar(puede_corregir: bool = True) -> list[Opcion]:
    return _opciones([CONFIRMAR, CORREGIR] if puede_corregir else [CONFIRMAR])


def opciones_quitar(presentes: set[str]) -> list[Opcion]:
    return _opciones([texto_quitar(i) for i in corregibles(presentes)] + [AGREGAR])
