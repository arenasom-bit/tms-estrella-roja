# ==========================================================
#  vistas_monitoreo.py - Una "hoja" de monitoreo por cliente, como en los Excel de seguimiento
#
#  Cada cliente tiene SUS columnas (las mismas que su hoja en SEGUIMIENTO DEDICADO / NATURA / LA COMER).
#  Cada unidad aparece en UN SOLO cliente a la vez (convergencia, adios a los "0 PRESTAMO"):
#     1. Trae viaje abierto en el PLAN ............ va en el cliente de ese viaje
#     2. Trae viaje abierto en ZAM (sin plan) ..... va en el cliente que se aprendio de ese folio ZAM
#     3. Esta libre ............................... va en su cliente BASE: el CIRCUITO que le puso el JEFE OPS
#                                                   en 🟢 Disponibilidad; si no tiene, la hoja del Excel donde
#                                                   NO estaba como prestamo; si tampoco, su ultimo viaje (30 dias)
#  Si trabaja en un cliente distinto a su base, en su base sale como "🔁 prestada a X" (solo si se pide verlas).
# ==========================================================
import threading
import unicodedata

import base_datos as bd

TODA = "🚚 Toda la flota"
SIN_CLIENTE = "SIN CLIENTE"

# columnas comunes (en el orden del Excel)
_INI = ["eco", "viaje", "nomina", "operador", "telefono"]
_EST = ["estatus1", "estatus2", "ubicacion", "reporto", "velocidad", "ignicion", "detenida_desde"]

# nombre de la vista -> palabras con que se reconoce (en el tipo de operacion o en el circuito) + columnas
# El ORDEN importa: se revisan de arriba hacia abajo (DDS antes que SPOT, NATURA antes que DHL...).
VISTAS = {
    "NATURA": {"palabras": ["NATURA"],
               "columnas": _INI + ["cliente", "origen", "destino", "ruta", "ciudad_destino", "remolque_1"] + _EST
               + ["observaciones", "remolque_ubic", "remolque_hora", "camara", "cita_descarga", "para_descarga"]},
    "LA COMER": {"palabras": ["LA COMER", "CITY FRESKO"],
                 "columnas": _INI + ["remolque_1"] + _EST
                 + ["observaciones", "paradas", "cita_carga", "para_carga"]},
    "COPPEL": {"palabras": ["COPPEL"],
               "columnas": _INI + ["origen", "destino", "remolque_1"] + _EST
               + ["observaciones", "cita_carga", "para_carga", "cita_descarga", "para_descarga",
                  "estadia"]},
    "KN (DDS)": {"palabras": ["DDS", "KN", "KUEHNE"],
                 "columnas": _INI + ["origen", "destino", "ruta", "ciudad_destino", "remolque_1"] + _EST
                 + ["observaciones", "asignacion", "cita_carga", "para_carga", "salida_ruta"],
                 "titulos": {"observaciones": "COMENTARIOS"}},
    "PEPSICO / SABRITAS": {"palabras": ["PEPSICO", "SABRITAS"],
                           "columnas": _INI + ["origen", "destino", "ruta", "ciudad_destino", "remolque_1"] + _EST
                           + ["observaciones", "cita_descarga", "para_descarga"]},
    "BARCEL": {"palabras": ["BARCEL"],
               "columnas": _INI + ["origen", "destino", "ruta", "ciudad_destino", "remolque_1"] + _EST
               + ["observaciones", "cita_descarga", "para_descarga"]},
    "BACHOCO / RYC": {"palabras": ["RYC", "BACHOCO"],
                      "columnas": _INI + ["origen", "destino", "ruta", "ciudad_destino", "remolque_1"] + _EST
                      + ["observaciones", "cita_carga", "salida_ruta", "cita_descarga", "para_descarga"]},
    "SIGMA": {"palabras": ["SIGMA"],
              "columnas": _INI + ["cliente", "origen", "destino", "ruta", "ciudad_destino", "remolque_1"] + _EST
              + ["observaciones", "cita_descarga", "para_descarga"]},
    "THERMOS": {"palabras": ["THERMOS"],
                "columnas": _INI + ["origen", "destino", "ciudad_destino", "remolque_1"] + _EST
                + ["observaciones", "cita_carga", "para_carga", "cita_descarga", "para_descarga"]},
    "PEMEX / TRATECSA": {"palabras": ["PEMEX", "TRATECSA"],
                         "columnas": _INI + ["origen", "ruta", "destino", "remolque_1", "sello_1", "sello_2"] + _EST
                         + ["observaciones", "cita_descarga", "para_descarga"],
                         "titulos": {"remolque_1": "TANQUE"}},
    "DHL REDES": {"palabras": ["DHL"],
                  "columnas": _INI + ["cliente", "origen", "destino", "ciudad_destino", "remolque_1"] + _EST
                  + ["observaciones", "cita_descarga", "para_descarga"]},
    "SPOT": {"palabras": ["SPOT"],
             "columnas": _INI + ["cliente", "origen", "destino", "ciudad_destino", "remolque_1"] + _EST
             + ["observaciones", "cita_carga", "para_carga", "cita_descarga", "para_descarga",
                "estadia"]},
}

# Toda la flota: lo de siempre + en que cliente va cada unidad
COLUMNAS_TODA = ["eco", "vista", "viaje", "estatus1", "estatus2", "operador", "telefono", "cliente", "pedido", "origen",
                 "destino", "paradas", "remolque_1", "ubicacion", "velocidad", "ignicion", "reporto", "detenida_desde",
                 "cita_carga", "para_carga", "cita_descarga", "para_descarga", "estadia", "observaciones"]

# lo que TC captura a mano (ademas de ESTATUS 1 / 2 y OBSERVACIONES)
EXTRAS = ["asignacion", "camara"]          # (T OK/NOK y temperatura: no se usan)
OPCIONES_T_OK = ["", "OK", "NOK"]
OPCIONES_CAMARA = ["", "SINE", "FT VISION", "KAIBIIN", "AVOCADO"]


def _norm(texto):
    t = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode().upper()
    return " " + " ".join(t.replace("+", " ").replace("/", " ").replace("-", " ").split()) + " "


def vista_de(texto):
    """'COPPEL DEDICADO SEN' -> 'COPPEL' · 'DDS SEC CAM SPOT' -> 'KN (DDS)' · None si no se reconoce."""
    t = _norm(texto)
    if not t.strip():
        return None
    for nombre, v in VISTAS.items():
        if any(f" {p} " in t for p in v["palabras"]):
            return nombre
    return None


def columnas_de(vista):
    return VISTAS[vista]["columnas"] if vista in VISTAS else COLUMNAS_TODA


def titulos_de(vista):
    return VISTAS[vista].get("titulos", {}) if vista in VISTAS else {}


# ---------------------------------------------------------- cliente BASE de cada unidad
def crear_tabla(con):
    """Cliente base que venia en los Excel de seguimiento (solo se usa si la unidad no tiene CIRCUITO en Disponibilidad)."""
    con.execute("CREATE TABLE IF NOT EXISTS monitoreo_base (eco TEXT PRIMARY KEY, vista TEXT, fuente TEXT, "
                "actualizado TEXT)")


def bases():
    """{eco: (vista, fuente)}: CIRCUITO de Disponibilidad primero, luego lo aprendido del Excel."""
    salida = {}
    with bd.conexion() as con:
        try:
            for eco, vista, fuente in con.execute("SELECT eco, vista, fuente FROM monitoreo_base"):
                if vista in VISTAS:
                    salida[_k(eco)] = (vista, fuente or "EXCEL")
        except Exception:
            pass
        try:
            for eco, circ, oper in con.execute("SELECT eco, circuito, operacion FROM dispo_unidades"):
                v = vista_de(circ) or vista_de(oper)
                if v:
                    salida[_k(eco)] = (v, "CIRCUITO")
        except Exception:
            pass
    return salida


def guardar_bases(pares, fuente="EXCEL"):
    """pares: {eco: vista}. Reemplaza lo aprendido de esa fuente."""
    with bd.conexion() as con:
        crear_tabla(con)
        for eco, vista in pares.items():
            con.execute("INSERT OR REPLACE INTO monitoreo_base VALUES (?, ?, ?, ?)", [str(eco), vista, fuente, bd.AHORA_TXT()])
    return len(pares)


def _k(v):
    s = "" if v is None else str(v).strip()
    if s.endswith(".0") and s[:-2].isdigit():
        s = s[:-2]
    return s.upper()


def asignar(eco, tipo_viaje, tipo_zam, base, ultimo):
    """(vista_actual, base, fuente). Una unidad = un solo cliente."""
    v_base = base[0] if base else vista_de(ultimo)
    if tipo_viaje:
        return vista_de(tipo_viaje) or SIN_CLIENTE, v_base, "PLAN"
    if tipo_zam:
        return vista_de(tipo_zam) or SIN_CLIENTE, v_base, "ZAM"
    if base:
        return base[0], v_base, base[1]
    if ultimo:
        return vista_de(ultimo) or SIN_CLIENTE, v_base, "ULTIMO VIAJE"
    return SIN_CLIENTE, None, ""


# ---------------------------------------------------------- memoria compartida (todos los usuarios del servidor)
_MEMORIA, _CANDADO = {}, threading.Lock()


def compartida(nombre, llave, calcular):
    """Calcula una sola vez por 'llave' y lo comparte entre todas las sesiones (5+ usuarios = 1 calculo).
    Vive aqui (y no en app.py) porque app.py se vuelve a ejecutar en cada clic y perderia la memoria."""
    with _CANDADO:
        guardado = _MEMORIA.get(nombre)
        if guardado is None or guardado[0] != llave:
            guardado = (llave, calcular())
            _MEMORIA[nombre] = guardado
        return guardado[1].copy()


# ---------------------------------------------------------- encabezados para el Excel de descarga
TITULOS = {"alerta": "ALERTA", "eco": "ECO", "vista": "HOJA", "viaje": "VIAJE", "nomina": "NÓMINA", "operador": "OPERADOR",
           "telefono": "TELÉFONO", "cliente": "CLIENTE", "pedido": "PEDIDO", "origen": "ORIGEN", "destino": "DESTINO",
           "ruta": "RUTA", "ciudad_destino": "CIUDAD DESTINO", "remolque_1": "REMOLQUE", "sello_1": "SELLO 1",
           "sello_2": "SELLO 2", "estatus1": "ESTATUS 1", "estatus2": "ESTATUS 2", "ubicacion": "UBICACIÓN",
           "reporto": "REPORTÓ", "velocidad": "VEL.", "ignicion": "IGNICIÓN", "detenida_desde": "DETENIDA DESDE",
           "observaciones": "OBSERVACIONES", "asignacion": "ASIGNACIÓN", "camara": "CÁMARA", "paradas": "PARADAS",
           "remolque_ubic": "UBICACIÓN REMOLQUE", "remolque_hora": "HORA REMOLQUE", "cita_carga": "CITA CARGA",
           "para_carga": "PARA CARGA", "salida_ruta": "SALIDA A RUTA", "cita_descarga": "CITA DESCARGA",
           "para_descarga": "PARA DESCARGA", "estadia": "ESTADÍA", "mapa": "MAPA", "sale": "SALIDA"}


def para_excel(tabla, hoja):
    """La tabla de una hoja con sus columnas y encabezados, lista para Excel."""
    cols = [c for c in dict.fromkeys(["alerta"] + columnas_de(hoja) + ["mapa"]) if c in tabla.columns]
    t = tabla[cols].copy()
    for c in t.columns:
        if str(t[c].dtype).startswith("datetime"):
            t[c] = t[c].dt.strftime("%d/%m/%Y %H:%M").fillna("")
    return t.rename(columns={c: titulos_de(hoja).get(c, TITULOS.get(c, c.upper())) for c in cols})
