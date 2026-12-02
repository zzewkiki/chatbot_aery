"""La conversación del triaje, en capas: sesion ← respuestas ← clasificar ← turno.

Cada módulo solo importa de las capas anteriores. Aquí se reexporta lo que usa app/main.py."""
from app.conversacion.sesion import (AVISO, MAX_PETICIONES_MIN, MAX_PILA, MAX_TURNOS, apilar, modo_clinica,
                                     nueva_sesion, peticiones, sesiones)
from app.conversacion.turno import procesar

__all__ = ["AVISO", "MAX_PETICIONES_MIN", "MAX_PILA", "MAX_TURNOS", "apilar", "modo_clinica", "nueva_sesion",
           "peticiones", "procesar", "sesiones"]
