"""Filtrado de nombres de enfermedad y códigos CIE-10 para la vista paciente."""
import functools
import re
import unicodedata

from app.datos import cuadros


def sin_tildes(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn").lower()


@functools.cache
def terminos_enfermedad() -> tuple[str, ...]:
    """Términos de enfermedad construidos desde data/cuadros.json."""
    c_dict = cuadros()
    terminos = set()
    for cid, c in c_dict.items():
        terminos.add(sin_tildes(cid))
        nombre = c.get("nombre", "")
        for frag in re.split(r"\(|\)|\/|\s+o\s+", nombre):
            frag = frag.strip()
            if frag:
                terminos.add(sin_tildes(frag))
        for k, v in c.items():
            if k.startswith("cie10") and isinstance(v, str):
                terminos.add(sin_tildes(v.strip()))
    return tuple(sorted(terminos, key=len, reverse=True))


def menciona_enfermedad(texto: str) -> bool:
    """True si texto menciona algún término de enfermedad (por palabra completa, sin tildes ni mayúsculas)."""
    if not texto:
        return False
    texto_norm = sin_tildes(texto)
    for t in terminos_enfermedad():
        if re.search(rf"\b{re.escape(t)}\b", texto_norm):
            return True
    return False


def limpiar_traza(lineas: list[str]) -> list[str]:
    """Descarta las líneas de la traza que mencionan algún término de enfermedad."""
    return [l for l in lineas if not menciona_enfermedad(l)]
