# ==========================================================
#  columnas.py - El "mapa" de tu plan de carga y de tus catalogos
#  Si algun dia quieres UNA COLUMNA NUEVA, agregala aqui
#  y el sistema la crea solo (sin perder datos).
#
#  rol  : quien la llena (OPS, ATC, TC), TODOS (cualquiera) o AUTO (se calcula sola)
#  tipo : texto, entero, dinero, fecha, lista, catalogo, calculado
# ==========================================================
from collections import namedtuple

Columna = namedtuple("Columna", "clave titulo rol tipo")

COLUMNAS = [
    Columna("finalizado", "✅", "TODOS", "check"),   # palomita: viaje terminado -> la unidad queda libre
    Columna("cancelado", "❌", "TODOS", "check"),    # tache: viaje cancelado -> la unidad queda libre
    Columna("eco", "ECO", "OPS", "catalogo"),
    Columna("operador", "OPERADOR", "OPS", "catalogo"),
    Columna("nomina", "NÓMINA", "OPS", "texto"),
    Columna("tipo_operacion", "TIPO OPERACION", "ATC", "catalogo"),
    Columna("cliente", "CLIENTE", "ATC", "catalogo"),
    Columna("origen", "ORIGEN", "ATC", "catalogo"),
    Columna("destino", "DESTINO", "ATC", "catalogo"),
    Columna("localidad_destino", "LOCALIDAD DESTINO", "ATC", "texto"),
    Columna("modalidad", "MODALIDAD", "ATC", "lista"),
    Columna("pedido", "PEDIDO", "ATC", "texto"),
    Columna("folio_cliente", "FOLIO CLIENTE", "ATC", "texto"),
    Columna("flete", "FLETE", "ATC", "dinero"),
    Columna("remolque_1", "REMOLQUE 1", "OPS", "catalogo"),
    Columna("folio_confirmacion", "FOLIO DE CONFIRMACIÓN", "ATC", "texto"),
    Columna("sello_1", "SELLO 1", "OPS", "texto"),
    Columna("sello_2", "SELLO 2", "OPS", "texto"),
    Columna("fumigacion", "FUMIGACION", "ATC", "lista"),
    Columna("barras_rep", "BARRAS REP", "OPS", "entero"),
    Columna("barras_real", "BARRAS REAL", "OPS", "entero"),
    Columna("dif", "DIF.", "AUTO", "calculado"),
    Columna("barras_entregadas", "BARRAS ENTREGADAS", "ATC", "entero"),
    Columna("devolucion", "DEVOLUCIÓN", "ATC", "lista"),
    Columna("estatus", "ESTATUS", "TODOS", "lista"),
    Columna("cita_carga", "CITA DE CARGA", "ATC", "fecha"),
    Columna("cita_salida", "CITA DE SALIDA", "ATC", "fecha"),   # Coppel: carga hoy y sale hasta la noche / mañana
    Columna("llegada_carga", "LLEGADA CARGA", "TC", "fecha"),
    Columna("salida_carga", "SALIDA CARGA", "TC", "fecha"),
    Columna("tiempo_carga", "TIEMPO CARGA", "AUTO", "calculado"),
    Columna("motivo_carga", "MOTIVO DE INCUMPLIMIENTO CARGA", "ATC", "texto"),
    Columna("cita_descarga", "CITA DE DESCARGA", "ATC", "fecha"),
    Columna("llegada_descarga", "LLEGADA DESCARGA", "TC", "fecha"),
    Columna("salida_descarga", "SALIDA DESCARGA", "OPS", "fecha"),
    Columna("tiempo_descarga", "TIEMPO DESCARGA", "AUTO", "calculado"),
    Columna("motivo_descarga", "MOTIVO DE INCUMPLIMIENTO DESCARGA", "ATC", "texto"),
    Columna("inicio_ruta", "INICIO DE RUTA", "OPS", "fecha"),
    Columna("llegada_destino", "LLEGADA A DESTINO", "OPS", "fecha"),
    Columna("tiempo_transito", "T. TRÁNSITO", "AUTO", "calculado"),
    Columna("motivo_transito", "MOTIVO DE INCUMPLIMIENTO TRANSITO", "ATC", "texto"),
    Columna("instrucciones", "INSTRUCCIONES ESPECIALES", "ATC", "texto"),
    Columna("factura", "FACTURA", "OPS", "texto"),
    Columna("posicionam", "POSICIONAM", "OPS", "texto"),
    Columna("cp_cargado", "CP CARGADO", "OPS", "texto"),
    Columna("cp_vacio", "CP VACIO", "OPS", "texto"),
    Columna("num_viaje", "# VIAJE", "OPS", "texto"),
    Columna("viaje_vacio", "VIAJE VACIO", "OPS", "texto"),
    Columna("direccion_origen", "DIRECCION ORIGEN", "ATC", "texto"),
    Columna("link_origen", "LINK ORIGEN", "ATC", "texto"),
    Columna("direccion_destino", "DIRECCION DESTINO", "ATC", "texto"),
    Columna("link_destino", "LINK DESTINO", "ATC", "texto"),
    Columna("t_servicio", "T SERVICIO", "AUTO", "calculado"),
    Columna("estadia", "ESTADÍA (EXCEDENTE)", "AUTO", "calculado"),   # tiempo extra segun el cliente (ver catalogo Estadias)
]

TIPO_POR_CLAVE = {c.clave: c.tipo for c in COLUMNAS}
TITULO_POR_CLAVE = {c.clave: c.titulo for c in COLUMNAS}

ROLES = ["TODOS", "OPS", "ATC", "TC", "SUPER TC", "ADF", "MTTO", "JEFE OPS"]   # ADF = Admin de Flota · MTTO = Mantenimiento
                                                                 # JEFE OPS = Disponibilidad de la flota (crea usuarios OPS)

# Estados posibles de una unidad
ESTADOS_UNIDAD = [
    "DISPONIBLE", "CARGANDO", "EN RESGUARDO", "REGRESO VACIO",
    "TRANSITO CARGADO", "DESCARGANDO", "REGRESO CON DEVOLUCION",
    "REMOLQUE EN CARGA",
]

# Un viaje en estos estatus ya esta cerrado: su unidad queda LIBRE en la flota
ESTATUS_CERRADOS = ["DISPONIBLE", "CANCELADO"]

# Listas desplegables simples
LISTAS = {
    "modalidad": ["SPOT", "DEDICADO"],
    "fumigacion": ["SI", "NO"],
    "devolucion": ["SI", "NO"],
    # ESTATUS: se calcula solo, pero se puede cambiar a mano (borrarlo = volver al automatico)
    "estatus": ["PROGRAMADO"] + ESTADOS_UNIDAD + ["CANCELADO"],
}

# Situacion de cada vehiculo en el catalogo (vacio = OPERANDO)
SITUACIONES = ["OPERANDO", "CORRALON", "SINIESTRO", "TALLER", "NO DISPONIBLE", "INACTIVA",
               "SEGURIDAD", "AGENCIA", "DESHABILITACION", "HABILITACION", "RESCATE"]   # las ultimas: Control de Disponibilidad

# Estatus del OPERADOR (Control de Disponibilidad). Vacio o ACTIVO = puede trabajar; los demas lo bloquean
# hasta su fecha de REGRESO (ese dia vuelve solo a ACTIVO).
ESTATUS_OPERADOR = ["ACTIVO", "DESCANSO", "VACACIONES", "INCAPACIDAD", "PERMISO", "LICENCIA", "AUSENTISMO",
                    "CAPACITACION", "MEDICO", "AJUSTE DE PLANTILLA", "BAJA"]

# Catalogos: tabla -> columnas (la primera es la llave unica, no se repite)
CATALOGOS = {
    "unidades": ["eco", "operador", "situacion", "placas", "vin", "marca", "modelo", "anio"],   # placas = assets_id de la vista ZAM; vin/marca/modelo/anio = para el Reporte de Robo
    "remolques": ["remolque", "tipo", "placas", "situacion", "vin"],   # situacion: solo OPERANDO se puede asignar
    "operadores": ["nomina", "nombre", "telefono", "estatus", "regresa", "comentario"],   # estatus/regresa = vacaciones, descanso...
    "clientes": ["nombre", "rfc"],
    "origenes": ["nombre", "direccion", "link"],
    "destinos": ["nombre", "localidad", "direccion", "link"],
    "tipos_operacion": ["nombre", "cliente"],
    "estadias": ["cliente", "aplica", "horas_libres"],   # aplica = SI/NO ; horas_libres = tiempo libre por parada
}

# Columna del plan -> (tabla, columna) del catalogo que le da sus opciones
CATALOGO_DE = {
    "eco": ("unidades", "eco"),
    "operador": ("operadores", "nombre"),
    "remolque_1": ("remolques", "remolque"),
    "tipo_operacion": ("tipos_operacion", "nombre"),
    "cliente": ("clientes", "nombre"),
    "origen": ("origenes", "nombre"),
    "destino": ("destinos", "nombre"),
}

# Columnas que se ven siempre, aunque sean de otro rol (para dar contexto)
CONTEXTO = ["finalizado", "cancelado", "pedido", "eco", "operador", "tipo_operacion", "cliente",
            "origen", "destino", "estatus", "cita_carga", "cita_descarga", "link_origen", "link_destino", "estadia"]


# ----------------------------------------------------------------------------------------------
#  PERMISOS POR PERFIL  ("zapatero a tu zapato")
#   pestanas : que pestanas ve cada perfil
#   agregar_borrar : puede agregar / borrar filas directo en la tabla del Plan del dia
#   editar   : False = el Plan del dia es solo lectura (se ve y se exporta, nada mas)
#   zam      : puede usar el boton "Actualizar ahora" del catalogo ZAM y aceptar coincidencias con ZAM
# ----------------------------------------------------------------------------------------------
PESTANAS = {
    "plan": "📋 Plan del día",
    "nuevo": "➕ Nuevo pedido",
    "mon": "📍 Monitoreo",
    "est": "📣 Estatus clientes",         # el estatus que TC le manda a cada cliente (captura de pantalla)
    "op": "🚨 Levantar operativo",
    "dyr": "↩️ DYR",                       # devoluciones y rechazos (capturan OPS y ATC · consultan TC, SUPER TC, JEFE OPS)
    "flota": "🚛 Flota",                   # Admin de Flota
    "mtto": "🔧 Mantenimiento",
    "dispo": "🟢 Disponibilidad",          # Control de disponibilidad de la flota (lo llenan OPS y JEFE OPS)
    "usr": "👥 Crear usuarios",            # JEFE OPS, SUPER TC, MTTO y ADF dan de alta los de su area
    "cat": "📚 Catálogos",
    "exp": "📤 Exportar / Descargar",
    "seg": "🔐 Usuarios y bitácora",      # solo usuarios MASTER
}

PERMISOS = {
    "ATC":   {"pestanas": ["plan", "nuevo", "mon", "est", "dyr", "cat", "exp"], "agregar_borrar": True,  "editar": True,  "zam": True,
              "monitoreo_editar": False},                       # Monitoreo solo lectura · DYR lo captura
    "OPS":   {"pestanas": ["plan", "dyr", "cat", "exp"],   "agregar_borrar": False, "editar": True,  "zam": True, "monitoreo_editar": False},
    "TC":    {"pestanas": ["plan", "mon", "dyr", "exp"],          "agregar_borrar": False, "editar": True,  "zam": False, "monitoreo_editar": True,
              "dyr_editar": False},                             # DYR solo lectura
    # SUPER TC: no monitorea; manda los Estatus a clientes, levanta Operativos y descarga plan / monitoreos.
    # Puede ponerse en modo TC (barra de la izquierda) cuando necesite monitorear.
    "SUPER TC": {"pestanas": ["plan", "est", "op", "dyr", "exp", "usr"], "agregar_borrar": False, "editar": False, "zam": False,
                 "monitoreo_editar": False, "dyr_editar": False},   # DYR solo lectura
    "TODOS": {"pestanas": ["plan", "exp"],                        "agregar_borrar": False, "editar": False, "zam": False, "monitoreo_editar": False},
    "ADF":   {"pestanas": ["flota", "usr"],                              "agregar_borrar": False, "editar": False, "zam": False, "monitoreo_editar": False},
    "MTTO":  {"pestanas": ["mtto", "usr"],                               "agregar_borrar": False, "editar": False, "zam": False, "monitoreo_editar": False},
    # JEFE OPS: ve todo SOLO LECTURA; edita Disponibilidad y los catalogos de vehiculos y operadores; crea usuarios OPS
    "JEFE OPS": {"pestanas": ["dispo", "plan", "dyr", "cat", "exp", "usr"], "agregar_borrar": False, "editar": False,
                 "zam": False, "monitoreo_editar": False, "catalogos": ["unidades", "operadores"], "dispo_editar": True,
                 "dyr_editar": False},
}
# Columnas de catalogo que solo cambian JEFE OPS y MASTER (Control de disponibilidad). Para los demas: 🔒
PROTEGIDAS_DISPO = {"operadores": ["estatus", "regresa", "comentario"], "unidades": ["operador", "situacion"]}
PERFILES_DISPO = ["JEFE OPS", "MASTER"]

# Por perfil: que catalogos puede guardar (si no se dice: todos los que ve) y si edita la Disponibilidad
for _p in PERMISOS.values():
    _p.setdefault("catalogos", None)
    _p.setdefault("dispo_editar", False)
    _p.setdefault("dyr_editar", True)
PERMISOS["OPS"]["pestanas"].insert(PERMISOS["OPS"]["pestanas"].index("plan"), "dispo")  # OPS la captura (Ops manda)
PERMISOS["OPS"]["dispo_editar"] = True        # OPS y JEFE OPS editan; solo JEFE OPS / MASTER dan de alta circuitos
PERMISOS["ATC"]["pestanas"].insert(PERMISOS["ATC"]["pestanas"].index("cat"), "dispo")   # ATC la consulta para vender

# Que significa "pendiente" para cada perfil (filtro rapido del Plan del dia)
PENDIENTES = {
    "ATC": "Sin pedido",
    "OPS": "Sin unidad u operador",
    "TC": "Sin llegada o salida registrada",
}

# Datos que debe tener un viaje para habilitar su FICHA (la pantalla para captura)
FICHA_REQUERIDOS = ["pedido", "eco", "operador", "modalidad", "remolque_1",
                    "origen", "destino", "cliente", "cita_carga", "cita_descarga"]


# Cuando un viaje tiene TODOS estos tiempos capturados (ATC: citas · TC: llegadas/salida de carga · OPS: salida de descarga)
# el TMS lo marca solo como ✅ finalizado y la unidad y el operador quedan DISPONIBLES para otro viaje.
TIEMPOS_PARA_FINALIZAR = ["cita_carga", "llegada_carga", "salida_carga",
                          "cita_descarga", "llegada_descarga", "salida_descarga"]
