import copy
import pytest
from collections import Counter
from app import datos
from app.main import MAX_TURNOS, sesiones, _procesar
from app.schemas import ChatRequest
from app.motor import extractor_keywords as kw
from tests.ayudas import nueva


@pytest.fixture(autouse=True)
def apagar_llm(monkeypatch):
    from app.motor import extractor_llm
    monkeypatch.setattr(extractor_llm, "extraer", lambda texto: None)
    for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        monkeypatch.delenv(k, raising=False)


def calcular_K():
    frases = kw._frases()
    sint_ambiguas = set()
    for frase, sid in frases:
        if len(frase) == 1 and frase[0] in kw.AMBIGUAS_ALARMA:
            sint_ambiguas.add(sid)
    arbol_alarma = datos.cargar("arbol")["alarma"]
    k_calc = len(sint_ambiguas) - len(arbol_alarma)
    return k_calc


class LimiteExcedido(Exception):
    pass


def test_dfs_terminacion_exhaustiva(capfd):
    """DFS sobre conversaciones:
    - Estado copiado con copy.deepcopy.
    - Mensaje inicial: 'tengo tos'.
    - Opciones: 'no', 'no sé', 'sí' y ráfaga R a lo sumo una vez por rama.
    - Cota de seguridad: si se superan 200,000 nodos explorados, parar y reportar.
    - Aserciones:
      (1) ninguna rama alcanza profundidad 24;
      (2) en confirmación: turnos <= MAX_TURNOS + K;
      (3) P1: cola vacía y todo candidato detectado en presentes/ausentes;
      (4) I-b: si algún candidato detectado está en presentes, rama de emergencia.
    """
    K = calcular_K()
    print(f"\nValor calculado de K: {K} (MAX_TURNOS + K = {MAX_TURNOS + K})")

    R = "tengo opresion algo de sangre agitado silbido decaido ahogo"
    alfabeto_base = ["no", "no sé", "sí"]

    nodos_explorados = 0
    ramas_por_tipo = Counter()
    max_turnos_obs = 0
    seq_max_turnos = []
    fallos = []

    sesion = nueva()
    r_init = _procesar(ChatRequest(sesion=sesion, mensaje="tengo tos"))
    nodos_explorados += 1

    def dfs(profundidad, r_actual, r_usada, candidatos_detectados, camino):
        nonlocal nodos_explorados, max_turnos_obs, seq_max_turnos

        # Fin por urgencia
        if r_actual.urgencia is not None:
            ramas_por_tipo["emergencia"] += 1
            return

        s_curr = sesiones[sesion]
        # Fin por confirmación
        if s_curr.get("confirmando"):
            ramas_por_tipo["confirmacion"] += 1
            t = s_curr["turnos"]
            if t > max_turnos_obs:
                max_turnos_obs = t
                seq_max_turnos = list(camino)

            # Aserción (2): turnos <= MAX_TURNOS + K
            if t > MAX_TURNOS + K:
                fallos.append(f"Turnos {t} > {MAX_TURNOS + K} en camino: {camino}")

            # Aserción (3): P1 (cola vacía y todo candidato resuelto)
            cola_vacia = len(s_curr["candidatos"]) == 0
            todos_resueltos = all(c in s_curr["presentes"] or c in s_curr["ausentes"] for c in candidatos_detectados)
            if not (cola_vacia and todos_resueltos):
                fallos.append(
                    f"P1 falló en camino {camino}: cola={s_curr['candidatos']}, "
                    f"candidatos_detectados={candidatos_detectados}, presentes={s_curr['presentes']}, ausentes={s_curr['ausentes']}"
                )

            # Aserción (4): I-b (si algún candidato en presentes, emergencia)
            cands_en_presentes = [c for c in candidatos_detectados if c in s_curr["presentes"]]
            if cands_en_presentes:
                fallos.append(f"I-b violado en confirmación (candidatos presentes): {cands_en_presentes}")

            return

        # Aserción (1): ninguna rama alcanza profundidad 24
        if profundidad >= 24:
            fallos.append(f"Profundidad 24 alcanzada en camino: {camino}")
            return

        opciones = list(alfabeto_base)
        if not r_usada:
            opciones.append(R)

        for msg in opciones:
            if nodos_explorados >= 200000:
                raise LimiteExcedido()

            snapshot = copy.deepcopy(sesiones[sesion])
            cands_next = set(candidatos_detectados)

            nodos_explorados += 1
            r_sig = _procesar(ChatRequest(sesion=sesion, mensaje=msg))

            for tr in r_sig.traza:
                if "Candidato de alarma detectado:" in tr:
                    cands_next.add(tr.split("Candidato de alarma detectado:")[1].split()[0])

            try:
                dfs(profundidad + 1, r_sig, r_usada or (msg == R), cands_next, camino + [msg])
            finally:
                sesiones[sesion] = copy.deepcopy(snapshot)

    parado_por_limite = False
    try:
        dfs(1, r_init, False, set(), ["tengo tos"])
    except LimiteExcedido:
        parado_por_limite = True

    print(f"Parado por límite (>= 200,000): {parado_por_limite}")
    print(f"Nodos explorados: {nodos_explorados}")
    print(f"Ramas por tipo: {dict(ramas_por_tipo)}")
    print(f"Máximo de turnos observado: {max_turnos_obs}")
    print(f"Secuencia que produjo el máximo: {seq_max_turnos}")

    assert not fallos, f"Fallos encontrados durante DFS: {fallos[:5]}"
