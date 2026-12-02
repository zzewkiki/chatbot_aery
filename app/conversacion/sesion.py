"""Estado de la conversación: constantes, sesiones en memoria, transición de Mealy y pila para deshacer."""
import copy
import logging
import os
from collections import defaultdict, deque

from app.motor import fsm

log = logging.getLogger("triaje")

MAX_TURNOS = 12           # > altura total del árbol (11: 9 + 2 seguimientos): la conversación siempre termina (restricción I10)
MAX_PETICIONES_MIN = 30   # por IP
MAX_PILA = 20             # cuántos pasos se pueden deshacer
AVISO = "Esto es orientación, no un diagnóstico. Ante una emergencia llama al SAMU 106."
LEY_EMERGENCIAS = "Por ley, toda emergencia debe ser atendida en cualquier establecimiento, sin importar tu seguro (Ley 27604)."
NO_RUTA = "No pude calcular la ruta. Ante una emergencia llama al SAMU 106."
PRIVACIDAD_UBICACION = "La uso solo para calcular la ruta y no se guarda."

# Sesiones solo en memoria: no se guarda nada en disco ni en base de datos.
# Nunca se guardan coordenadas: la ubicación se usa en la petición que la trae y se descarta.
sesiones: dict[str, dict] = {}
peticiones: dict[str, deque] = defaultdict(deque)


def modo_clinica() -> bool:
    """Indica si el sistema opera en modo clínica (se asume seguro privado/convenio para la demo)."""
    return os.getenv("MODO_CLINICA", "0").lower() in ("1", "true", "si")


def nueva_sesion(seguro: str | None = None) -> dict:
    """`seguro` se conserva entre consultas: se pregunta una sola vez por sesión."""
    if seguro is None and modo_clinica():
        seguro = "eps_privado"
    return {"estado": fsm.Q0, "presentes": set(), "ausentes": set(), "pendiente": None, "turnos": 0,
            "menciones": set(),      # menciones registradas que no entran a la lógica (p. ej. náuseas)
            "candidatos": [],        # candidatos de alarma pendientes de confirmación
            "candidato_alarma": None,  # candidato de alarma que se está preguntando actualmente
            "candidato_intentos": {},  # intentos de respuesta ambigua por cada síntoma candidato: {sid: int}
            "pregunta_intentos": {},   # intentos de respuesta ambigua por pregunta no de alarma: {sid: int}
            "seguro": seguro, "seguro_intentos": 0,
            "nivel": None,       # urgencia de la última conclusión
            "cuadros": [],       # cuadros concluidos en la consulta actual (para derivación por servicio)
            "centro": None,      # {"nivel": ...} mientras se busca un establecimiento (sin coordenadas)
            "retorno": False,    # el centro se pidió en mitad del triaje: al terminar se vuelve a TRIAJE
            "oferta": False,     # se ofreció un centro de salud (urgencia baja) y se espera sí / no
            "grupo": None,       # grupo de edad (partición de data/grupos_edad.json)
            "no_aplica": set(),  # preguntas que no se hacen a este paciente (p. ej. embarazo a un niño)
            "respondidas": set(),  # preguntas especiales ya contestadas (grupo_edad, ...)
            "aclaracion": None,  # se pidió aclarar un mensaje incompleto: "donde" | "que" | "libre" | "agregar"
            "confirmando": False,    # se mostró el resumen y se espera «Sí, es correcto» o «Corregir»
            "correccion_modo": None,  # "elegir": se muestran los botones «Quitar X» / «Agregar otro síntoma»
            "correccion": None,      # lo que pidió corregir: {"tipo": "mostrar" | "quitar" | "agregar", "id": ...}
            "correcciones": 0,       # cuántas veces corrigió (tope: dialogo.MAX_CORRECCIONES)
            "pila": [],              # estados anteriores de la sesión, para «Me equivoqué» (máximo MAX_PILA)
            "alarma_ultima": False,  # la última respuesta del usuario fue un signo de alarma
            "sin_confirmar": set()}  # síntomas asumidos ausentes por duda o tope de turnos (se muestran aparte en confirmación)


# ---------- Mealy ----------
def paso(s: dict, simbolo: str, traza: list[str], nota: str = "") -> str:
    """Aplica δ, actualiza el estado de la sesión y agrega la transición a la traza. Devuelve la salida λ."""
    anterior = s["estado"]
    s["estado"], salida = fsm.paso(anterior, simbolo)
    traza.append(f"Mealy: δ({anterior}, {simbolo}) = {s['estado']}  /  λ = {salida}" + (f"  ({nota})" if nota else ""))
    return salida


def ausentes_arbol(s: dict) -> set[str]:
    """Lo que el árbol da por resuelto: lo negado, lo que no aplica a este paciente y las preguntas especiales ya contestadas."""
    return s["ausentes"] | s["no_aplica"] | s["respondidas"]


def apilar(s: dict) -> None:
    """Guarda una copia del estado de la sesión ANTES de procesar la respuesta (la pila no se copia a sí misma)."""
    copia = copy.deepcopy({k: v for k, v in s.items() if k != "pila"})
    # si el mensaje anterior no cambió nada, esta copia sería idéntica y gastaría una pulsación de «Me equivoqué»
    if s["pila"] and s["pila"][-1] == copia:
        return
    s["pila"].append(copia)
    if len(s["pila"]) > MAX_PILA:
        s["pila"].pop(0)
