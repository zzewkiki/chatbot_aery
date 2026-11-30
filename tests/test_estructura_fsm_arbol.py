import pytest
from collections import deque
from app.motor import fsm, arbol
from app.main import MAX_TURNOS


def test_determinismo_y_totalidad_fsm():
    """a) Determinismo y totalidad: claves de fsm.DELTA == producto Q x SIGMA y todos los destinos están en Q."""
    estados = set(fsm.Q)
    simbolos = set(fsm.SIGMA)
    claves_esperadas = {(q, s) for q in estados for s in simbolos}

    assert set(fsm.DELTA.keys()) == claves_esperadas
    for (q, s), (destino, _accion) in fsm.DELTA.items():
        assert destino in estados, f"Destino {destino} de ({q}, {s}) no está en Q"


def test_alcanzabilidad_desde_q0():
    """b) Alcanzabilidad: desde Q0 se alcanzan todos los estados (BFS)."""
    estados = set(fsm.Q)
    visitados = {fsm.Q0}
    cola = deque([fsm.Q0])

    while cola:
        actual = cola.popleft()
        for s in fsm.SIGMA:
            sig, _accion = fsm.DELTA[(actual, s)]
            if sig not in visitados:
                visitados.add(sig)
                cola.append(sig)

    assert visitados == estados, f"Estados no alcanzados desde Q0: {estados - visitados}"


def test_fuerte_conexidad_fsm():
    """c) Fuerte conexidad: desde CADA estado se alcanzan todos los demás."""
    estados = set(fsm.Q)

    for origen in estados:
        visitados = {origen}
        cola = deque([origen])
        while cola:
            actual = cola.popleft()
            for s in fsm.SIGMA:
                sig, _accion = fsm.DELTA[(actual, s)]
                if sig not in visitados:
                    visitados.add(sig)
                    cola.append(sig)
        assert visitados == estados, f"Desde {origen} no se alcanzan: {estados - visitados}"


def _contar_arbol(nodo):
    """Recursión sin memoización sobre arbol.raiz(): cuenta nodos internos k, hojas t y altura h."""
    if "sintoma" not in nodo:
        return 0, 1, 0
    k_si, t_si, h_si = _contar_arbol(nodo["si"])
    k_no, t_no, h_no = _contar_arbol(nodo["no"])
    k = 1 + k_si + k_no
    t = t_si + t_no
    h = 1 + max(h_si, h_no)
    return k, t, h


def test_arbol_triaje_desdoblado():
    """d) Árbol desdoblado: t == k + 1, t <= 2**h, y h == arbol.altura(arbol.raiz())."""
    raiz = arbol.raiz()
    k, t, h = _contar_arbol(raiz)

    assert t == k + 1, f"Árbol no es binario lleno: t={t}, k={k}"
    assert t <= 2 ** h, f"t={t} excede cota 2**{h}={2**h}"
    assert h == arbol.altura(raiz), f"h={h} no coincide con arbol.altura: {arbol.altura(raiz)}"


def test_altura_total_arbol_menor_igual_max_turnos():
    """e) Aserta arbol.altura_total() <= MAX_TURNOS (I10)."""
    assert arbol.altura_total() <= MAX_TURNOS, f"altura_total={arbol.altura_total()} > MAX_TURNOS={MAX_TURNOS}"
