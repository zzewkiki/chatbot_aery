"""Temporalidad: distingue «tuve fiebre hace 3 días» (pasado) de «tengo fiebre» (ahora). Lista léxica cerrada, sin LLM.

Todo el vocabulario temporal vive aquí, normalizado sin tildes (extractor_keywords.normalizar). Solo afecta a síntomas
(sintomas()) que NO son de alarma: la alarma nunca se quita ni se pospone.

DECISIÓN CLÍNICA PENDIENTE DE VALIDAR: "tuve X hace N días" sin estado actual se trata como aclaración (ni presente ni
ausente): no se marca presente ni ausente y se pregunta si lo hay ahora mismo.
Nunca se deduce fiebre_persistente (ni ninguna duración) a partir de un «hace N días» en pasado.
"""
from dataclasses import dataclass, field

from app.datos import ids_alarma, sintomas
from app.motor.extractor_keywords import normalizar

VENTANA = 4   # palabras máximas entre la clave del síntoma y el verbo en pasado

# Verbos en pasado: en texto libre, solo estos convierten un síntoma en antecedente («hace 3 días tuve fiebre»).
# «tengo fiebre hace 3 días» NO es pasado (en Perú «hace» también significa «desde hace»).
VERBOS_PASADO = frozenset({"tuve", "tuvo", "tuvimos", "tuvieron", "tenia", "tenian", "dio", "estuve", "estuvo"})
# Verbos que afirman el estado actual: cortan la ventana («tuve fiebre pero ahora tengo tos»: la tos es de ahora).
CORTAN_VENTANA = frozenset({"tengo", "tiene", "tienes", "tenemos", "tienen", "estoy", "esta", "hay", "siento", "siente",
                            "duele", "pero", "sino", "aunque", "ahora", "ahorita"})
# Negación del estado actual. Las primeras implican que el síntoma existió antes.
NEGACION_CON_PASADO = (("ya", "no"), ("se", "me", "paso"), ("ya", "paso"), ("ya", "se", "paso"))
NEGACION_AHORA = (("ahora", "mismo", "no"), ("ahora", "no"), ("ahorita", "no"), ("hoy", "no"))
# Dudas: «ahora no sé» no es una negación
DUDAS = (("no", "se"), ("no", "lo", "se"), ("no", "estoy", "seguro"), ("no", "estoy", "segura"), ("no", "sabria"))

NUMEROS = {"un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8,
           "nueve": 9, "diez": 10}
UNIDADES = {"dia": ("día", "días"), "dias": ("día", "días"), "semana": ("semana", "semanas"),
            "semanas": ("semana", "semanas"), "mes": ("mes", "meses"), "meses": ("mes", "meses")}
FEMENINAS = {"semana", "semanas"}
# Expresiones fijas (tokens normalizados → texto que se muestra). La más larga primero.
FIJAS = (
    (("antes", "de", "ayer"), "antes de ayer"), (("la", "semana", "pasada"), "la semana pasada"),
    (("el", "mes", "pasado"), "el mes pasado"), (("el", "otro", "dia"), "el otro día"),
    (("hace", "un", "rato"), "hace un rato"), (("hace", "rato"), "hace un rato"),
    (("anteayer",), "anteayer"), (("antier",), "anteayer"), (("anoche",), "anoche"), (("ayer",), "ayer"),
    (("antes",), "antes"),
)


@dataclass
class Temporal:
    """Lo que dice el texto sobre el tiempo."""
    tiempo: str | None = None         # «hace 3 días», «ayer», «la semana pasada»... (None si no hay)
    verbo_pasado: bool = False        # «tuve», «me dio», «tenía»
    negacion_actual: bool = False     # «ya no», «ahora no», «se me pasó»...
    implica_pasado: bool = False      # la negación implica que hubo síntoma antes («ya no», «se me pasó»)
    sintomas_pasados: set[str] = field(default_factory=set)   # síntomas no de alarma junto a un verbo en pasado


def _contiene(tokens: list[str], frase: tuple[str, ...]) -> bool:
    n = len(frase)
    return any(tuple(tokens[i:i + n]) == frase for i in range(len(tokens) - n + 1))


def _hay_duda(tokens: list[str]) -> bool:
    """«no sé» es duda; «no, se me pasó» no (normalizado también queda «no se», pero le sigue un pronombre)."""
    for d in DUDAS:
        n = len(d)
        for i in range(len(tokens) - n + 1):
            if tuple(tokens[i:i + n]) == d and not (d == ("no", "se") and tokens[i + n:i + n + 1] in (["me"], ["te"], ["le"], ["nos"], ["les"])):
                return True
    return False


def _cantidad(tok: str) -> int | None:
    if tok.isdigit():
        return int(tok)
    return NUMEROS.get(tok)


def _tiempo(tokens: list[str]) -> str | None:
    """La primera expresión de tiempo pasado del texto, lista para mostrar."""
    for i, tok in enumerate(tokens):
        previo = "desde " if i > 0 and tokens[i - 1] == "desde" else ""
        if tok == "hace" and i + 2 < len(tokens):
            cant, unidad = tokens[i + 1], tokens[i + 2]
            if unidad in UNIDADES:
                singular, plural = UNIDADES[unidad]
                if cant in ("unos", "unas"):
                    return f"{previo}hace {cant} {plural}"
                n = _cantidad(cant)
                if n == 1:
                    return f"{previo}hace {'una' if unidad in FEMENINAS else 'un'} {singular}"
                if n is not None:
                    return f"{previo}hace {n} {plural}"
        for frase, texto in FIJAS:
            if tuple(tokens[i:i + len(frase)]) == frase:
                return previo + texto
    return None


def _posiciones_claves(tokens: list[str], sid: str) -> list[int]:
    posiciones = []
    for clave in sintomas()[sid]["claves"]:
        frase = normalizar(clave).split()
        n = len(frase)
        posiciones += [i for i in range(len(tokens) - n + 1) if tokens[i:i + n] == frase]
    return posiciones


def _junto_a_pasado(tokens: list[str], pos_clave: int, pos_verbos: list[int]) -> bool:
    """True si hay un verbo en pasado a ≤ VENTANA palabras de la clave y nada entre ambos afirma el estado actual."""
    for v in pos_verbos:
        if abs(v - pos_clave) <= VENTANA:
            entre = tokens[min(v, pos_clave) + 1:max(v, pos_clave)]
            if not any(t in CORTAN_VENTANA for t in entre):
                return True
    return False


def es_aplicable(sid: str | None) -> bool:
    """La temporalidad solo se aplica a síntomas que no son de alarma (no a factores como embarazo)."""
    return bool(sid) and sid in sintomas() and sid not in ids_alarma()


def analizar(texto: str, candidatos: set[str] = frozenset()) -> Temporal:
    """Analiza el texto. `candidatos`: síntomas extraídos; se devuelven los que están junto a un verbo en pasado."""
    tokens = normalizar(texto).split()
    t = Temporal(tiempo=_tiempo(tokens))
    pos_verbos = [i for i, tok in enumerate(tokens) if tok in VERBOS_PASADO]
    t.verbo_pasado = bool(pos_verbos)
    if not _hay_duda(tokens):
        t.implica_pasado = any(_contiene(tokens, n) for n in NEGACION_CON_PASADO)
        t.negacion_actual = t.implica_pasado or any(_contiene(tokens, n) for n in NEGACION_AHORA)
    for sid in candidatos:
        if es_aplicable(sid) and any(_junto_a_pasado(tokens, p, pos_verbos) for p in _posiciones_claves(tokens, sid)):
            t.sintomas_pasados.add(sid)
    return t
