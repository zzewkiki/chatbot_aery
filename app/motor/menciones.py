"""Reconocimiento de menciones de síntomas o expresiones que no forman parte del motor lógico."""
import re
import unicodedata

# Lista de palabras o términos a reconocer como menciones no lógicas
MENCIONES = ("nauseas",)


def sin_tildes(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn").lower()


def antecedente(nombre: str, tiempo: str | None) -> str:
    """Síntoma que hubo y ya no hay («fiebre hace 3 días (ahora no)»): se muestra en el resumen, no entra a la lógica."""
    return f"{nombre} {tiempo or 'antes'} (ahora no)"


def detectar(texto: str) -> set[str]:
    """Detecta menciones en el texto por palabra completa, sin tildes ni mayúsculas."""
    if not texto:
        return set()
    normal = sin_tildes(texto)
    hallados = set()
    for m in MENCIONES:
        if re.search(rf"\b{re.escape(m)}\b", normal):
            hallados.add("náuseas" if m == "nauseas" else m)
    return hallados
