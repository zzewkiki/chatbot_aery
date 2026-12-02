"""Grupo de edad del paciente: una PARTICIÓN de todas las edades.

Los grupos de data/grupos_edad.json son intervalos de meses [desde, hasta) que no se traslapan y cubren desde
0 hasta el infinito, así que toda edad cae en UN grupo y solo uno. Eso reemplaza las tres preguntas sí/no
(menor de 6 meses, menor de 5 años, 60 años o más), que podían contradecirse entre sí.

El grupo se puede conocer de tres maneras (todas deterministas, sin LLM):
  1. el usuario toca una de las opciones de «¿Para quién es la consulta?»;
  2. el texto trae la edad ("mi hijo de 3 años", "tengo 70 años", "8 meses");
  3. el texto trae una frase que lo define ("adulto mayor", "recién nacido").
"""
import re

from app.datos import grupos_edad, literales_edad
from app.motor.extractor_keywords import normalizar

# "3 años", "70 anos", "8 meses". No cuenta si lo precede "hace" ("hace 3 años tuve…") ni "de embarazo" ("5 meses de embarazo").
PATRON_EDAD = re.compile(r"(?<!hace )\b(\d{1,3})\s*(anos?|meses|mes)\b(?!\s*de\s*(?:embarazo|gestacion))")
MAXIMO_ANOS = 120
MESES_SIN_EMBARAZO = 12 * 12          # edad exacta menor de 12 años: no se pregunta embarazo
# Palabras que indican sexo masculino (normalizadas, sin tildes): no se pregunta embarazo. «él» va aparte: sin tilde
# es el artículo «el», así que solo cuenta escrito con tilde (ver motivo_sin_embarazo).
MASCULINO = frozenset({"nino", "hijo", "nieto", "sobrino", "hermano", "esposo", "papa", "padre", "abuelo", "hombre",
                       "varon"})


def grupo_de_meses(meses: int) -> str:
    """El grupo que contiene esa edad. La partición garantiza que existe exactamente uno."""
    for gid, g in grupos_edad().items():
        if g["desde_meses"] <= meses and (g["hasta_meses"] is None or meses < g["hasta_meses"]):
            return gid
    raise ValueError(f"la edad {meses} meses no cae en ningún grupo: los grupos no son una partición")


def edad_en_meses(texto: str) -> int | None:
    """Edad que menciona el texto, en meses, o None."""
    m = PATRON_EDAD.search(normalizar(texto))
    if not m:
        return None
    n = int(m.group(1))
    if m.group(2).startswith("ano"):
        return n * 12 if n <= MAXIMO_ANOS else None
    return n


def reconocer(texto: str) -> tuple[str | None, str]:
    """(grupo, motivo) que se puede deducir del texto, o (None, '')."""
    normal = normalizar(texto).strip()
    for gid, g in grupos_edad().items():                       # 1. el botón que tocó (su etiqueta exacta)
        if normalizar(g["etiqueta"]).strip() == normal:
            return gid, "opción elegida"
    meses = edad_en_meses(texto)                                # 2. la edad en números
    if meses is not None:
        anos = f"{meses // 12} años" if meses >= 24 else f"{meses} meses"
        return grupo_de_meses(meses), f"edad detectada en el texto: {anos}"
    tokens = normal.split()                                     # 3. frases que definen el grupo (la más larga primero)
    frases = sorted(((c.split(), gid) for gid, g in grupos_edad().items() for c in g["claves"]), key=lambda f: -len(f[0]))
    for frase, gid in frases:
        n = len(frase)
        if any(tokens[i:i + n] == frase for i in range(len(tokens) - n + 1)):
            return gid, f"frase «{' '.join(frase)}»"
    return None, ""


def reconocer_en_pregunta(texto: str) -> tuple[str | None, str]:
    """Reconoce el grupo de edad cuando la pregunta pendiente es grupo_edad.
    Acepta lo mismo que reconocer() y además números sin unidad (interpretados como años)
    o con diminutivos ('añitos'). Rechaza 0, negativos, >120, múltiples números distintos,
    y frases con 'hace', 'de embarazo', 'de gestacion', 'dias', 'semanas'."""
    gid, motivo = reconocer(texto)
    if gid is not None:
        return gid, motivo
    meses = _anos_sin_unidad(texto)
    if meses is None:
        return None, ""
    return grupo_de_meses(meses), f"edad detectada en el texto: {meses // 12} años"


def _anos_sin_unidad(texto: str) -> int | None:
    """Número sin unidad como respuesta a «¿Para quién es la consulta?» ("30", "6 añitos"), en meses, o None."""
    normal = normalizar(texto).strip()
    # Rechazar negativos o frases con indicadores de tiempo o estado no compatibles
    if "-" in texto or any(p in normal for p in ("hace", "embarazo", "gestacion", "dia", "dias", "semana", "semanas")):
        return None

    # Buscar todos los números
    nums = re.findall(r"\b\d+\b", normal)
    if not nums:
        return None
    # Si hay números distintos, rechazar
    nums_set = set(nums)
    if len(nums_set) > 1:
        return None

    val = int(nums[0])
    if val <= 0 or val > MAXIMO_ANOS:
        return None
    return val * 12


def edad_exacta_en_meses(texto: str, en_pregunta: bool = False) -> int | None:
    """La edad exacta del texto, en meses (con `en_pregunta`, también un número sin unidad), o None."""
    meses = edad_en_meses(texto)
    if meses is None and en_pregunta:
        meses = _anos_sin_unidad(texto)
    return meses


def motivo_sin_embarazo(texto: str, edad_meses: int | None) -> str | None:
    """Por qué NO se pregunta embarazo (edad exacta menor de 12 años o texto que indica sexo masculino), o None.

    No cambia los grupos (la partición I14 sigue igual): solo se agrega 'embarazo' a s["no_aplica"]."""
    if edad_meses is not None and edad_meses < MESES_SIN_EMBARAZO:
        return f"edad exacta menor de {MESES_SIN_EMBARAZO // 12} años"
    normal = normalizar(texto).strip()
    if any(normalizar(g["etiqueta"]).strip() == normal for g in grupos_edad().values()):
        return None          # el botón «Niño o adolescente (5 a 17 años)» no dice el sexo
    palabra = next((t for t in normal.split() if t in MASCULINO), None)
    if palabra is None and re.search(r"(?<!\w)él(?!\w)", texto.lower()):
        palabra = "él"       # solo con tilde: sin ella es el artículo «el» («me duele el pecho»)
    return f"el texto indica sexo masculino («{palabra}»)" if palabra else None


def literales(gid: str) -> set[str]:
    return set(grupos_edad()[gid]["literales"])


def no_aplica(gid: str) -> set[str]:
    return set(grupos_edad()[gid]["no_aplica"])


def etiqueta(gid: str) -> str:
    return grupos_edad()[gid]["etiqueta"]


def ausentes_de_edad(gid: str) -> set[str]:
    """Los literales de edad que NO corresponden al grupo (para el razonamiento: es ese grupo y ningún otro)."""
    return literales_edad() - literales(gid)
