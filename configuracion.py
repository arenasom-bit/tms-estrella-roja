# ==========================================================
#  configuracion.py  -  Aqui van los "ajustes" de tu TMS
#  Solo cambia lo que esta entre comillas o los numeros.
#
#  Las CONTRASENAS ya no van aqui. Se leen, en este orden, de:
#    1) variables de entorno (OMNITRACS_USUARIO, OMNITRACS_CONTRASENA, OMNITRACS_CLIENTE)
#    2) el archivo configuracion_local.py (NO lo compartas ni lo subas a ningun lado)
#    3) los Secrets de Streamlit (pagina de la nube)
# ==========================================================
import os
import time as _time

# ---- Hora del TMS: centro de Mexico (GDL / CDMX, UTC-6, sin horario de verano) ----
# La pagina de la nube corre en un servidor con hora de Londres; con esto todo el TMS
# (bitacora, "modificado", horas de actualizacion) usa la hora de Mexico. En Windows ya es la local.
ZONA_HORARIA = "CST6"
if hasattr(_time, "tzset"):
    os.environ["TZ"] = ZONA_HORARIA
    _time.tzset()

try:
    import configuracion_local as _local
except ImportError:
    _local = None


def _de_secrets(nombre):
    """Secrets de Streamlit (pagina de la nube: Settings > Secrets). En la PC normalmente no hay."""
    try:
        import streamlit as st
        valor = st.secrets.get(nombre)
        return str(valor).strip() if valor else None
    except Exception:
        return None


def _secreto(nombre):
    """Lee un dato sensible de: variable de entorno, configuracion_local.py o Secrets de Streamlit."""
    valor = os.environ.get(nombre) or getattr(_local, nombre, None) or _de_secrets(nombre)
    return valor or "ESCRIBE_AQUI"


# ---- Base de datos en internet (Turso) ----
# SOLO la pagina de la nube (GitHub/Streamlit) la usa: TURSO_URL y TURSO_TOKEN van en Streamlit > Settings > Secrets.
# El TMS local (servidor / PC) trabaja siempre con su propio tms.db. Ver nube.py.

# ---- Datos de Omnitracs ----
OMNITRACS_URL = "https://command.omnitracs.com/customer-services/VehicleActivityService"
OMNITRACS_USUARIO = _secreto("OMNITRACS_USUARIO")
OMNITRACS_CONTRASENA = _secreto("OMNITRACS_CONTRASENA")
OMNITRACS_CLIENTE = _secreto("OMNITRACS_CLIENTE")
CLIENTE_OMNITRACS_ER = "mx371fe3"      # codigo de cliente de Estrella Roja en Omnitracs (siempre el mismo)
if OMNITRACS_CLIENTE.startswith("ESCRIBE_AQUI"):
    OMNITRACS_CLIENTE = CLIENTE_OMNITRACS_ER
# Si no hay usuario/contrasena, el TMS los pide en una ventana al entrar (ver app.py: ventana_omnitracs)

# ---- Como consultar posiciones ----
MINUTOS_HISTORIAL = 120          # cuantos minutos hacia atras pedimos a Omnitracs
AJUSTE_HORAS_RESPUESTA = -6      # si las horas salen mal, prueba con 0
SEGUNDOS_ENTRE_CONSULTAS = 60    # cada cuantos segundos se actualiza
CONSULTAR_AUTOMATICAMENTE = True # True = la pagina consulta sola Omnitracs

# ---- Vista de viajes abiertos (ZAM / ConsultaVista) ----
# De aqui se dan de alta ECOs y nominas nuevos, se guardan las placas del tracto
# y se marcan como ACTIVOS (no asignables) las unidades y operadores con viaje 'open'.
ZAM_URL = "https://er-zam-web01.estrellaroja.com.mx/ConsultaVista/Consulta.aspx"
# Unidades de PROVEEDOR EXTERNO (ej. TT1510): van aparte. No se monitorean ni cuentan en la disponibilidad de la flota.
PREFIJOS_PROVEEDOR_EXTERNO = ["TT"]

MINUTOS_ENTRE_SYNC_ZAM = 10      # cada cuantos minutos se actualiza el catalogo
SYNC_ZAM_AUTOMATICO = True       # True = se actualiza solo mientras el TMS este abierto

# ---- Plan de carga ----
DIAS_ATRAS_ABIERTOS = 15         # viajes sin terminar se arrastran hasta 15 dias

# ---- Archivos ----
ARCHIVO_BD = "tms.db"            # aqui se guarda TODA tu informacion (los viajes nunca se borran solos)
RESPALDOS_DIAS = 150             # respaldos que se conservan (150 dias = 5 meses); los mas viejos se borran solos
RESPALDO_HORA_INICIO = 2         # el respaldo automatico se hace 1 vez al dia entre estas horas (centro de Mexico),
RESPALDO_HORA_FIN = 5            # de madrugada, cuando nadie usa el TMS

# ---- Coincidencias con ZAM (el TMS NO sustituye a ZAM: solo toma datos de el) ----
# Si un viaje del plan no tiene PEDIDO pero coincide con un viaje de ZAM (misma unidad y
# horarios parecidos) el TMS pregunta si quieres traer el numero de viaje ZAM como PEDIDO.
ZAM_TOLERANCIA_HORAS = 4         # que tan parecidas deben ser las horas de cita vs. horas planeadas en ZAM

# Cuando el viaje ya tiene PEDIDO igual al numero de viaje ZAM y ZAM lo reporta con alguno de
# estos estatus, el TMS lo marca solo como ✅ finalizado / ❌ cancelado en el Plan del dia.
# (En minusculas. Revisa en Catalogos > Viajes ZAM los estatus reales que trae tu vista y ajusta.)
ZAM_AUTO_CERRAR = True
ZAM_ESTATUS_FINALIZADO = ["closed", "close", "complete", "completed", "finished", "delivered", "done",
                          "finalized", "finalizado", "cerrado"]
ZAM_ESTATUS_CANCELADO = ["cancelled", "canceled", "cancel", "cancelado", "void", "voided", "rejected"]

# ---- Ficha del pedido (pantalla para tomar captura) ----
# Si la liga de la ficha abre en otra direccion que no es la correcta, escribe aqui la liga base
# de tu TMS, por ejemplo "http://MIPC.estrellaroja.com.mx:8501". Vacio = se detecta sola.
URL_BASE_TMS = ""

# ---- Estadias: tiempo libre por cliente (horas por parada: carga y descarga) ----
# Solo se usa para llenar el catalogo la PRIMERA vez. Despues se edita en Catalogos > Estadias.
# Clientes que no esten en la lista = N/A (no se cuenta tiempo extra).
ESTADIAS_INICIALES = {
    "SABRITAS": 24, "BIMBO": 24, "WATCOM": 24, "SAMSUNG": 24, "CEREALES Y PASTAS": 24,
    "QUALAMEX": 24, "KUEHNE NAGEL": 12, "ACCEL": 8, "PABISAN": 8, "PEPSICO": 24,
    "GRUPO VIDA": 24, "MANANTIALES": 24,
}


# ---- Monitoreo: cuando se enciende una alerta ----
MON_HORAS_VACIO = 8                 # tras salir de su ultima descarga, la unidad se ve 🟤 VACÍO (regresando) estas horas
MON_CITA_PROXIMA_HORAS = 2          # 🟠 falta menos de esto para la cita de descarga (o ya se pasó = 🔴)
MON_SIN_REPORTAR_MIN = 60           # 🟠 la unidad lleva mas de esto sin mandar posicion
MON_DETENIDA_TRANSITO_MIN = 60      # 🟠 unidad CARGADA en transito, detenida mas de este tiempo
MON_METROS_PARA_CONSIDERAR_MOVIDA = 300   # cuanto debe moverse para dejar de contarla como "detenida desde"
MON_ESTATUS_MANUAL_HORAS = 12      # cuanto dura un ESTATUS 1/2 puesto a mano por TC (despues vuelve al automatico)

# ---- Estatus para clientes (pestaña de TC) ----
UBICACION_EN_TEXTO = True          # pone nombre (colonia, municipio, estado) a la ubicacion del command (usa OpenStreetMap)
ESTATUS_PEPSICO_HORAS_EXTRA = 2     # PEPSICO DEDICADO: horas que se le suman a la cita de carga y de descarga del plan

# ---- Disponibilidad (Ops manda) y estatus unico de cada unidad (estatus_unidad.py) ----
JEFES_OPS = ["ALVARO GIL", "LUIS ORTIZ", "ALAN JOAO", "DANIEL BOCANEGRA"]   # pueden dar de alta circuitos nuevos
DIAS_ZAM_RECIENTE = 3       # de cada unidad solo cuenta su viaje ZAM de los ultimos 3 dias
DIAS_ZAM_POR_CERRAR = 7     # abierto en ZAM hace mas de 7 dias: va a la lista "Por cerrar en ZAM"
DIAS_PLAN_VIEJO = 3         # viaje del plan sin ninguna hora nueva en 3 dias: no ocupa la unidad, va a "Por cerrar"
HORAS_DOCUMENTA_ANTES = 3   # ZAM: cita 3 h o mas despues de documentar = carga hoy y SALE despues (Coppel)
HORAS_ALERTA_SALIDA = 2     # ⏰ faltan menos de 2 h para que salga
