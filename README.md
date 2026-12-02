# æry
 
Asistente de pre-triaje con razonamiento explicable para **æna**, una red de clínicas ficticia creada para el proyecto del curso de Matemática Discreta (UNMSM).
 
**Orientación, no diagnóstico.** Ante una emergencia: SAMU 106.
 
æry vive como una burbuja flotante en el portal de æna. El paciente describe lo que siente y æry le hace preguntas cerradas. Al final le indica el nivel de urgencia, el servicio y la sede a la que debe ir, con la ruta en el mapa. Todas las decisiones salen de estructuras discretas (lógica, autómatas, árboles, grafos) y se pueden ver en **«Cómo razonó»**. El LLM es opcional y solo traduce el texto libre a una lista cerrada de síntomas.
 
## Correr en local (Windows)
 
Requiere Python 3.12 o superior.
 
```powershell
cd C:\qali-chaski
py -3.14 -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt     # incluye requirements.txt, pytest y osmnx
copy .env.example .env                  # opcional: completar solo si usan LLM
$env:MODO_CLINICA = "1"                 # modo clínica æna (ver abajo)
uvicorn app.main:app --reload
```
 
| Ruta | Qué muestra |
|---|---|
| http://127.0.0.1:8000/ | Portal de æna con la burbuja de æry |
| http://127.0.0.1:8000/asistente | El chat a pantalla completa (la burbuja lo carga con `?embed=1`) |
| http://127.0.0.1:8000/docs | Documentación automática de la API |
 
Sin `.env`, el sistema funciona solo con el extractor por palabras clave (plan B) y es totalmente determinista.

## Estructura
 
| Archivo | Qué hace | Tema del curso |
|---|---|---|
| `app/main.py` | App FastAPI y rutas | |
| `app/conversacion/` | Diálogo: sesiones, clasificación de mensajes, turnos y respuestas | |
| `app/motor/fsm.py` | Máquina de Mealy, 6 estados × 14 símbolos, δ total | Autómatas |
| `app/motor/inferencia.py` | Encadenamiento hacia adelante (41 reglas) | Lógica proposicional |
| `app/motor/arbol.py` | Árbol de decisión de altura 11 | Árboles, inducción |
| `app/motor/relaciones.py` | Matrices booleanas y su composición | Relaciones |
| `app/motor/red_vial.py` | Red vial de OpenStreetMap y Dijkstra | Grafos |
| `app/motor/levenshtein.py` | Corrección de errores de tipeo | Distancia de edición |
| `app/motor/verificacion.py` | Invariantes I1–I14 | Lógica, verificación |
| `data/` | Síntomas, reglas, árbol, sedes de æna y red vial (JSON) | |
| `static/` | Portal de æna, burbuja de æry y chat | |
| `tests/` | Pruebas con pytest | |
 
## Cómo conversa æry
 
Todo el diálogo es **determinista**; el LLM no participa aquí.
 
- **Atajos y aclaraciones:** el saludo ofrece síntomas comunes. "Tengo dolor" pregunta dónde; "me siento mal" pregunta qué sientes.
- **Una sola pregunta de edad:** bebé (menos de 6 meses), menor de 5 años, de 5 a 17 años, de 18 a 59 años o de 60 a más. Si el mensaje ya trae la edad ("mi hijo de 3 años"), no se vuelve a preguntar.
- **Errores de ortografía:** "fievre", "diarea" o "me duele el peho" se entienden gracias a la distancia de Levenshtein. El razonamiento muestra cada corrección.
- **Negaciones:** "no tengo fiebre ni tos, pero me duele la garganta" solo registra el dolor de garganta.
- **Duración e intensidad:** con fiebre pregunta desde cuándo (o lo toma de "hace 4 días" y "39 de fiebre"); con dolor de barriga, qué tan fuerte es.
- **Confirmación:** antes de concluir resume lo que entendió y deja corregirlo. Con un signo de alarma **no** pide confirmación y va directo a emergencia.
- **«Me equivoqué»** deshace el último paso (hasta 20). **«¿Por qué?»** explica por qué se hace esa pregunta, sin avanzar.
- **Vista del paciente:** muestra urgencia, servicio y sede, sin diagnósticos. **«Cómo razonó»** muestra las reglas, las transiciones y el camino del árbol.
- **Terminación:** como máximo 12 turnos, porque `MAX_TURNOS` ≥ altura del árbol (invariante I10).
## Red vial real (OpenStreetMap)
 
La ruta sigue las **calles reales** de Lima desde la ubicación del usuario. La red está en `data/red_lima.json` (unos 2,5 MB, ya incluida en el repo): 35 666 nodos y 85 022 aristas dirigidas en un radio de 9 km. La zona que cubre se define en `data/zona.json` (centro, radio y umbral de "fuera de zona"). Si ese archivo no existe, el sistema usa el grafo de distritos sin errores.
 
## Equipo
 
- Bautista de la Cruz Claudia Daniela
- Ccahuana Quiñones Judith Valeria
