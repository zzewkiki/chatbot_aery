"""Backend FastAPI. Orquesta: extractor → Mealy → árbol → motor lógico → seguro → ubicación → Dijkstra."""
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.conversacion import (AVISO, MAX_PETICIONES_MIN, MAX_PILA, MAX_TURNOS, apilar,  # noqa: F401
                              modo_clinica, nueva_sesion, peticiones, procesar, sesiones)
from app.datos import zona as datos_zona
from app.motor import grafo, red_vial, verificacion
from app.schemas import ChatRequest, ChatResponse

load_dotenv()  # lee .env en local; en Render se usan sus variables de entorno
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("triaje")


@asynccontextmanager
async def ciclo_de_vida(_: FastAPI):
    """Al arrancar se comprueban las restricciones de integridad I1–I14; si alguna falla, el servidor no arranca."""
    resultado = verificacion.verificar(MAX_TURNOS)
    if not resultado["consistente"]:
        raise RuntimeError("Base de conocimiento inconsistente: " + "; ".join(resultado["problemas"]))
    red = red_vial.cargar_red()   # se carga al arrancar para que la primera consulta no espere
    log.info("red vial: %s", f"{len(red.nodos)} nodos" if red else "no hay red_lima.json; se usa el grafo de distritos")
    yield


app = FastAPI(title="TriajeLógico", version="0.1.0", lifespan=ciclo_de_vida)
STATIC = Path(__file__).resolve().parent.parent / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")


# ---------- manejo de errores: el usuario nunca ve una traza ----------
@app.exception_handler(RequestValidationError)
async def entrada_invalida(_: Request, exc: RequestValidationError):
    # Solo campo y tipo de error: nunca el valor recibido (podría ser una coordenada, Ley 29733).
    errores = [(".".join(str(x) for x in e["loc"]), e["type"]) for e in exc.errors()]
    log.info("entrada inválida: %s", errores)
    # El error de ubicación puede venir de un campo (lat/lng) o del validador "lat y lng juntas".
    if any(campo.split(".")[-1] in ("lat", "lng") for campo, _ in errores) or \
            any("lat y lng" in e["msg"] for e in exc.errors()):
        return JSONResponse(status_code=422, content={
            "estado": "ERROR", "codigo": "ubicacion_invalida",
            "mensaje": "Tu ubicación no es válida. Puedes seguir sin compartirla: te daré la recomendación sin ruta."})
    return JSONResponse(status_code=422, content={
        "estado": "ERROR", "mensaje": "No pude leer tu mensaje. Escríbelo de nuevo, en menos de 500 caracteres."})


@app.exception_handler(Exception)
async def error_interno(_: Request, exc: Exception):
    log.exception("error interno: %s", exc)
    return JSONResponse(status_code=500, content={
        "estado": "ERROR", "mensaje": f"Tuvimos un problema. Intenta otra vez. {AVISO}"})


# ---------- rutas ----------
@app.get("/")
def inicio():
    """Portal de la clínica æna (con la burbuja de æry)."""
    return FileResponse(STATIC / "clinica.html")


@app.get("/asistente")
def asistente():
    """El chat a pantalla completa; la burbuja del portal lo carga en un iframe (/asistente?embed=1)."""
    return FileResponse(STATIC / "index.html")


@app.get("/api/salud")
def salud():
    return {"ok": True}


@app.get("/api/zona")
def zona_cobertura():
    """Zona de cobertura (data/zona.json): el front centra el mapa y dibuja el círculo con esto."""
    z = datos_zona()
    return {"centro": z["centro"], "radio_m": z["radio_m"]}


@app.get("/api/grafo")
def grafo_endpoint():
    return grafo.grafo_completo()


@app.post("/api/chat", response_model=ChatResponse)
def chat(req: ChatRequest, request: Request) -> ChatResponse:
    ip = request.client.host if request.client else "?"
    ahora, cola = time.time(), peticiones[ip]
    while cola and ahora - cola[0] > 60:
        cola.popleft()
    if len(cola) >= MAX_PETICIONES_MIN:
        return ChatResponse(estado="ERROR", mensaje="Demasiados mensajes seguidos. Espera un minuto.")
    cola.append(ahora)
    return procesar(req)
