# ==========================================================
#  memoria.py - Memoria compartida entre TODOS los usuarios del servidor
#
#  Con 30 personas a la vez, si cada una recalcula la disponibilidad o el plan completo, el servidor se ahoga
#  (cada calculo ~1 s; 30 a la vez = 15 s de espera). Aqui cada tabla se calcula UNA vez por cambio y la
#  reusan todos. Si alguien la esta calculando, los demas esperan a ESE calculo (no lanzan otro igual).
#  Cada tabla tiene su propio candado: calcular la disponibilidad no detiene a quien abre el plan.
# ==========================================================
import threading
import time

_DATOS = {}                     # nombre -> (llave, valor, segundos que tardo)
_CANDADOS = {}
_CANDADO_GENERAL = threading.Lock()


def _candado(nombre):
    with _CANDADO_GENERAL:
        if nombre not in _CANDADOS:
            _CANDADOS[nombre] = threading.Lock()
        return _CANDADOS[nombre]


def compartida(nombre, llave, calcular, copia=True):
    """Devuelve calcular() para esa llave; solo se recalcula cuando cambia la llave."""
    g = _DATOS.get(nombre)
    if g is None or g[0] != llave:
        with _candado(nombre):
            g = _DATOS.get(nombre)
            if g is None or g[0] != llave:                 # nadie lo calculo mientras esperaba
                t = time.time()
                g = (llave, calcular(), time.time() - t)
                _DATOS[nombre] = g
    v = g[1]
    return v.copy() if copia and hasattr(v, "copy") else v


def olvidar(nombre=None):
    """Borra la memoria (todas o una tabla): la siguiente lectura recalcula."""
    with _CANDADO_GENERAL:
        if nombre is None:
            _DATOS.clear()
        else:
            _DATOS.pop(nombre, None)


def tiempos():
    """{tabla: segundos del ultimo calculo} (para la bitacora de velocidad)."""
    return {k: round(v[2], 2) for k, v in _DATOS.items()}
