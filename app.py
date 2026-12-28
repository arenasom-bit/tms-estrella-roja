# ==========================================================
#  app.py - La pantalla de tu TMS (lo que ves en el navegador)
# ==========================================================
import hmac
import re
from datetime import date, datetime, time, timedelta

import pandas as pd
import pydeck as pdk
import streamlit as st

# ------------------------------------------------------------------ TMS EN LA NUBE: CERRADO
# Desde el 08/12/2026 el TMS solo corre en el servidor de la empresa. Si este codigo se ejecuta en
# Streamlit Cloud (carpeta /mount/src), solo muestra el aviso y se detiene: no abre la base ni pide usuario.
import os as _os_nube
if _os_nube.path.abspath(__file__).replace("\\", "/").startswith("/mount/src/"):
    st.set_page_config(page_title="TMS · Estrella Roja", page_icon="🚛")
    st.title("🚛 ¡Nos mudamos!")
    st.error("Esta página del TMS ya no se usa.")
    st.markdown("El TMS de Estrella Roja ahora está en el **servidor de la empresa**. Entra aquí:\n\n"
                "### 👉 [http://er-vm-torrecont.estrellaroja.com.mx:8501/](http://er-vm-torrecont.estrellaroja.com.mx:8501/)\n\n"
                "Ábrela desde la red de la empresa o desde el escritorio remoto. "
                "Si no tienes acceso, pídeselo a Torre de Control.")
    st.link_button("Ir al TMS nuevo", "http://er-vm-torrecont.estrellaroja.com.mx:8501/", type="primary")
    st.stop()

import importlib as _importlib
import os as _os
import sys as _sys

# Al publicar cambios, Streamlit solo vuelve a leer app.py: los demas archivos del TMS se quedan en memoria
# con la version vieja. Aqui se recargan los que cambiaron (el TMS sigue funcionando, no hace falta reiniciar).
_MODULOS_TMS = ["configuracion", "columnas", "nube", "base_datos", "vistas_monitoreo", "calculos", "conciliacion", "reglas", "estilo",
                "omnitracs", "zam", "estatus_clientes", "respaldos", "importar_plan", "usuarios_excel", "catalogos_excel",
                "operativo", "coherencia", "paradas", "zam_excel",
                "dyr", "flota", "mantenimiento", "memoria", "estatus_unidad", "roles_plan", "disponibilidad"]


def _recargar_modulos_cambiados():
    viejo = "nube" in _sys.modules and not hasattr(_sys.modules["nube"], "_sin_repetidos")
    for _n in _MODULOS_TMS:
        _m = _sys.modules.get(_n)
        if _m is None or not getattr(_m, "__file__", None):
            continue
        try:
            _t = _os.path.getmtime(_m.__file__)
        except OSError:
            continue
        if viejo or (hasattr(_m, "_cargado_mtime") and _t > _m._cargado_mtime):
            _m = _importlib.reload(_m)
        _m._cargado_mtime = _t


_recargar_modulos_cambiados()

import base_datos as bd
import calculos
import catalogos_excel
import conciliacion
import configuracion as cfg
import estatus_clientes as ec
import estilo
import importar_plan
import nube
import omnitracs
import operativo
import coherencia
import paradas
import zam_excel
import dyr
import disponibilidad
import estatus_unidad as eu
import roles_plan
import flota
import mantenimiento
import reglas
import respaldos
import usuarios_excel
import vistas_monitoreo as vm
import zam
from columnas import (CATALOGO_DE, CATALOGOS, COLUMNAS, CONTEXTO, ESTATUS_CERRADOS, FICHA_REQUERIDOS, LISTAS,
                      PENDIENTES, PERMISOS, PESTANAS, ROLES, SITUACIONES, TIPO_POR_CLAVE, TITULO_POR_CLAVE,
                      ESTATUS_OPERADOR, PERFILES_DISPO, PROTEGIDAS_DISPO)

VERSION_TMS = "12/11 v4"            # se ve en la pantalla de entrada: sirve para saber que version esta publicada
st.set_page_config(page_title="e-PC · Estrella Roja",
                   page_icon=str(estilo.ISOTIPO) if estilo.ISOTIPO.exists() else "🚛", layout="wide")
bd.crear_tablas()
coherencia.ejecutar()          # Plan, ZAM y Monitoreo de acuerdo (cada minuto como mucho)
ec.crear_tabla()
estilo.aplicar()


@st.cache_resource(show_spinner=False)
def _hilo_zam():
    """Un solo hilo por servidor que actualiza el catalogo desde ZAM cada N minutos."""
    return zam.iniciar_actualizacion_automatica()


if getattr(cfg, "SYNC_ZAM_AUTOMATICO", True):
    _hilo_zam()


@st.cache_resource(show_spinner=False)
def _hilo_ubicaciones():
    """Un solo hilo por servidor que le pone nombre (colonia, municipio, estado) a las posiciones de Omnitracs."""
    return ec.iniciar_geocodificacion()


if getattr(cfg, "UBICACION_EN_TEXTO", True):
    _hilo_ubicaciones()


@st.cache_resource(show_spinner=False)
def _hilo_respaldos():
    """Un solo hilo por servidor: respaldo automatico una vez al dia, de madrugada (ver respaldos.py)."""
    return respaldos.iniciar()


_hilo_respaldos()

if "version" not in st.session_state:
    st.session_state.version = 0

# ------------------------------------------------------------------ FICHA DEL PEDIDO (pantalla para captura)
def _vacio(v):
    if v is None:
        return True
    try:
        if pd.isna(v):
            return True
    except (TypeError, ValueError):
        pass
    return str(v).strip() == ""


def base_url():
    """Liga base de este TMS (para armar la liga de la ficha). Se detecta sola o sale de configuracion.py."""
    fija = str(getattr(cfg, "URL_BASE_TMS", "") or "").strip().rstrip("/")
    if fija:
        return fija
    try:
        h = st.context.headers
        host = h.get("Host")
        if host:
            return f"{h.get('X-Forwarded-Proto', 'http')}://{host}"
    except Exception:
        pass
    return ""


def faltantes_ficha(fila):
    """Datos que faltan para habilitar la ficha de un viaje (lista de titulos)."""
    return [TITULO_POR_CLAVE[k] for k in FICHA_REQUERIDOS if _vacio(fila.get(k))]


def fmt_cita(v):
    return None if _vacio(v) else pd.to_datetime(v).strftime("%d/%m/%Y %H:%M")


def mostrar_ficha(id_txt, pagina=True):
    """Pantalla tipo 'ficha de pedido' (como el formato en Excel) lista para tomarle captura.
    pagina=False: se muestra dentro de una ventana encima del TMS (con su X para cerrar)."""
    try:
        id_ = int(id_txt)
    except (TypeError, ValueError):
        st.error("Liga de ficha no válida.")
        return
    todos = bd.leer_viajes("0000-01-01", "9999-12-31")
    v = todos[todos["id"] == id_]
    if v.empty:
        st.error("Ese viaje ya no existe en el e-PC.")
        return
    v = v.iloc[0]
    falta = faltantes_ficha(v)
    if falta:
        st.warning("La ficha está incompleta. Falta: " + ", ".join(falta))
    g = lambda k: None if _vacio(v.get(k)) else v.get(k)
    estilo.ficha([
        ("PEDIDO", g("pedido")), ("UNIDAD", g("eco")), ("OPERADOR", g("operador")), ("MODALIDAD", g("modalidad")),
        ("REMOLQUE", g("remolque_1")), ("ORIGEN", g("origen")), ("DOMICILIO ORIGEN", g("direccion_origen")),
        ("DESTINO", g("destino")), ("CLIENTE", g("cliente")), ("DOMICILIO DESTINO", g("direccion_destino")),
        ("CITA CARGA", fmt_cita(v.get("cita_carga"))), ("FOLIO CLIENTE", g("folio_cliente")),
        ("FUMIGACION", g("fumigacion")), ("CITA DESCARGA", fmt_cita(v.get("cita_descarga"))),
        ("INSTRUCCIONES ESPECIALES", g("instrucciones")),
    ], destacado="PEDIDO", pagina=pagina)
    if pagina:
        st.markdown('<p class="er-ficha-tip">📸 Toma la captura de esta pantalla (en Windows: <b>Win + Shift + S</b>). '
                    '&nbsp;·&nbsp; <a href="?" target="_self">← Volver al e-PC</a></p>', unsafe_allow_html=True)
    else:
        st.markdown('<p class="er-ficha-tip">📸 Toma la captura (en Windows: <b>Win + Shift + S</b>) y cierra con la '
                    '<b>✕</b> de arriba.</p>', unsafe_allow_html=True)


@st.dialog("📸 Ficha del pedido", width="medium")
def ventana_ficha(id_):
    mostrar_ficha(id_, pagina=False)


@st.dialog("📸 Estatus para el cliente", width=1400)
def ventana_estatus(plantilla, tablas):
    st.markdown(estilo.VENTANA_CAPTURA_CSS, unsafe_allow_html=True)
    st.markdown(ec.html_captura(plantilla, tablas), unsafe_allow_html=True)
    st.markdown('<p class="er-ficha-tip">📸 Toma la captura (en Windows: <b>Win + Shift + S</b>) y cierra con la '
                '<b>✕</b> de arriba.</p>', unsafe_allow_html=True)

# ------------------------------------------------------------------ acceso con usuario y contraseña
ficha_id = st.query_params.get("ficha")        # si viene en la liga, se abre la FICHA del pedido y nada mas
estatus_id = st.query_params.get("estatus")    # ... o el ESTATUS de un cliente, limpio para tomarle captura
st.sidebar.markdown("### Plan de carga e-PC")

if "usuario" not in st.session_state:
    estilo.encabezado("Plan de carga e-PC", "Inicia sesión para continuar")
    with st.form("login"):
        u_in = st.text_input("Usuario")
        p_in = st.text_input("Contraseña", type="password")
        entrar = st.form_submit_button("Entrar", type="primary")
    if nube.activa():                       # estado de la base en internet (sin datos secretos)
        _e = nube.estado()
        _p = nube.pendientes(bd.RUTA_BD)
        st.caption(("☁️ Base en internet: conectada" if _e["lista"] else "☁️ Base en internet: sin conexión")
                   + (f" · {_p} cambio(s) esperando" if _p else "")
                   + (f" · {_e['error'][:140]}" if _e["error"] else "") + f" · versión {VERSION_TMS}")
    else:
        st.caption(f"💾 Base de datos local de esta computadora · versión {VERSION_TMS}")
    if entrar:
        datos_u, msg = bd.autenticar(u_in, p_in)
        if datos_u:
            st.session_state.usuario = datos_u
            st.rerun()
        st.error(msg)
    st.stop()

USR = st.session_state.usuario                   # {'usuario', 'nombre', 'perfil'}; perfil MASTER = administrador
es_master = USR["perfil"] == "MASTER"
if es_master:
    rol = st.sidebar.selectbox("Trabajar como", ROLES, help="Como usuario MASTER puedes ver el e-PC con cualquier perfil. "
                               "Todo lo que hagas queda en la bitácora con tu nombre.")
elif USR["perfil"] == "SUPER TC":
    rol = st.sidebar.radio("Trabajar como", ["SUPER TC", "TC"], horizontal=True, key="modo_super_tc",
                           help="SUPER TC: Plan, Estatus clientes, Operativos y descargas. "
                                "TC: entra al Monitoreo cuando necesites monitorear.")
else:
    rol = USR["perfil"]
USR["actuando_como"] = rol
st.sidebar.write(f"👤 **{USR['nombre']}**  \n{USR['usuario']} · {'MASTER' if es_master else USR['perfil']}"
                 + (f" (modo {rol})" if not es_master and rol != USR["perfil"] else ""))
if st.sidebar.button("Cerrar sesión"):
    bd.bitacora(USR, "LOGOUT", "", "Cierre de sesión")
    del st.session_state["usuario"]
    st.rerun()

if ficha_id:
    mostrar_ficha(ficha_id)
    st.stop()

if estatus_id:
    if estatus_id not in ec.PLANTILLAS:
        st.error("Liga de estatus no válida.")
    else:
        st.markdown(estilo.PAGINA_CAPTURA_CSS.replace("max-width: 980px", "max-width: 1500px"), unsafe_allow_html=True)
        _f = ec.Fuentes()
        _tablas = {s_.clave: ec.armar(estatus_id, s_.clave, _f)[0] for s_ in ec.PLANTILLAS[estatus_id]["secciones"]}
        st.markdown(ec.html_captura(estatus_id, _tablas), unsafe_allow_html=True)
        st.markdown('<p class="er-ficha-tip">📸 Toma la captura de esta pantalla (en Windows: <b>Win + Shift + S</b>). '
                    '&nbsp;·&nbsp; <a href="?" target="_self">← Volver al e-PC</a></p>', unsafe_allow_html=True)
    st.stop()

perm = PERMISOS[rol]

dia = st.sidebar.date_input("Día del plan", value=date.today(), format="DD/MM/YYYY")
tipo_sel = st.sidebar.selectbox("Tipo de operación", ["(Todos)"] + bd.opciones_catalogo("tipos_operacion"))
abiertos = st.sidebar.checkbox(
    "Sumar viajes sin terminar de días anteriores", value=False, key="incluir_abiertos",
    help=f"Apagado: la vista del día muestra SOLO los viajes con ese DÍA PLAN.  \n"
         f"Encendido: agrega los viajes de los {cfg.DIAS_ATRAS_ABIERTOS} días anteriores que siguen abiertos "
         "(sin ✅ finalizado, sin ❌ cancelado y sin estatus DISPONIBLE).",
)


# ------------------------------------------------------------------ funciones de ayuda

def cargar_plan(dia, abiertos):
    desde = dia - timedelta(days=cfg.DIAS_ATRAS_ABIERTOS) if abiertos else dia
    df = calculos.agregar_calculados(bd.leer_viajes(desde, dia))
    if abiertos:
        df = df[(df["fecha_plan"] == str(dia)) | (~df["estatus"].isin(ESTATUS_CERRADOS))]
    return df.reset_index(drop=True)


def posiciones_por_eco(ecos_extra=()):
    """Ultima posicion de Omnitracs por alias, clasificada en TRACTO / REMOLQUE / FUERA de catalogo.
    'clave' solo se llena en tractos (es el ECO con el que se empata contra el plan)."""
    pos = bd.leer_posiciones()
    if pos.empty:
        return pos.assign(clave=pd.Series(dtype=object), tipo=pd.Series(dtype=object),
                          en_mov=pd.Series(dtype=bool), exacto=pd.Series(dtype=bool))
    tractos = {omnitracs.normalizar_alias(e) for e in bd.opciones_catalogo("unidades")}
    tractos |= {omnitracs.normalizar_alias(e) for e in ecos_extra if e}
    remolques = {omnitracs.normalizar_alias(r) for r in bd.opciones_catalogo("remolques")}
    clas = pos["alias"].map(lambda a: omnitracs.clasificar_alias(a, tractos, remolques))
    pos["tipo"] = clas.map(lambda x: x[0])
    pos["clave"] = clas.map(lambda x: x[1] if x[0] == "TRACTO" else "")
    pos["en_mov"] = pos["velocidad"].map(omnitracs.en_movimiento)
    pos["exacto"] = pos["alias"].map(omnitracs.normalizar_alias) == pos["clave"]
    return pos


def una_por_eco(pos):
    """Si un ECO tiene varios aliases, se queda con el exacto y el mas reciente."""
    con_clave = pos[pos["clave"] != ""].sort_values(["exacto", "fecha"])
    return con_clave.drop_duplicates("clave", keep="last")


_COL = {c.clave: c for c in COLUMNAS}


def puede_capturar(rol, clave, tipo=None):
    """¿Ese perfil captura esa columna en ese tipo de operación? Manda el RENGLÓN 1 de la pestaña del Excel
    (OPS / ATC / TDC / FORMULADO, ver roles_plan.py); si la pestaña no tiene esa columna, la regla general del e-PC."""
    c = _COL.get(clave)
    if c is None or c.rol == "AUTO":
        return False
    if c.rol == "TODOS":
        return True
    r = roles_plan.ROLES_DEL_TIPO.get(tipo or "")
    if r and clave in r:
        return rol in r[clave]
    return c.rol == rol


def claves_visibles(rol, tipo="(Todos)"):
    """Con un tipo de operación elegido se ven las columnas de SU pestaña del Excel (como al entrar a la hoja)."""
    hoja = roles_plan.COLUMNAS_DEL_TIPO.get(tipo or "")
    if hoja:
        quiero = set(hoja) | set(CONTEXTO) | set(claves_editables(rol, tipo)) | {"estatus", "tiempo_carga", "tiempo_descarga",
                                                                               "tiempo_transito", "estadia"}
        return [c.clave for c in COLUMNAS if c.clave in quiero]
    if rol in ("TODOS", "JEFE OPS", "SUPER TC"):
        return [c.clave for c in COLUMNAS]
    return [c.clave for c in COLUMNAS if c.clave in CONTEXTO or c.clave in claves_editables(rol, tipo)]


def claves_editables(rol, tipo="(Todos)"):
    """Columnas que el perfil puede editar (renglón 1 del Excel de cada cliente). TODOS = solo consulta (ninguna).
    Con (Todos): las que captura en ALGÚN cliente; al guardar se revisa viaje por viaje (permisos_por_viaje)."""
    if not PERMISOS[rol]["editar"]:
        return []
    if tipo in roles_plan.ROLES_DEL_TIPO:
        return [c.clave for c in COLUMNAS if puede_capturar(rol, c.clave, tipo)]
    return [c.clave for c in COLUMNAS if puede_capturar(rol, c.clave)
            or any(puede_capturar(rol, c.clave, t) for t in roles_plan.ROLES_DEL_TIPO)]


def permisos_por_viaje(base, editado, rol):
    """Errores si alguien cambió una columna que en el Excel de ESE cliente captura otro perfil."""
    if base is None or not len(base):
        return []
    tipos = {c.clave: c.tipo for c in COLUMNAS}
    orig = base.set_index("id")
    errores = []
    for _, f in editado.iterrows():
        if pd.isna(f.get("id")) or int(f["id"]) not in orig.index:
            continue
        o = orig.loc[int(f["id"])]
        tipo = f.get("tipo_operacion") or o.get("tipo_operacion")
        for k in f.index:
            if k in tipos and k in o.index and bd.normalizar(f[k], tipos[k]) != bd.normalizar(o[k], tipos[k]) \
                    and not puede_capturar(rol, k, tipo):
                quien_ = "/".join(x.replace("TC", "TDC (Torre)") for x in roles_plan.ROLES_DEL_TIPO.get(tipo, {}).get(k, [_COL[k].rol]))
                errores.append(f"Viaje #{int(f['id'])} ({tipo}): **{TITULO_POR_CLAVE[k]}** lo captura **{quien_}** en esa "
                               "pestaña del plan. No se guardó.")
    return errores


def con_usados(opciones, serie):
    """Agrega a la lista los valores que ya existen en los datos aunque no esten en el catalogo."""
    extra = [x for x in serie.dropna().unique() if x and x not in opciones]
    return list(opciones) + extra


def tabla_a_excel(df, hoja="Monitoreo"):
    import io
    buf = io.BytesIO()
    df.to_excel(buf, index=False, sheet_name=hoja)
    return buf.getvalue()


def _nombre_hoja(texto, usados):
    """Nombre valido de pestaña de Excel (max 31, sin caracteres prohibidos) y sin repetir."""
    base = re.sub(r"[:\\/?*\[\]]", "-", str(texto or "(SIN DATO)")).strip()[:31] or "(SIN DATO)"
    nombre, n = base, 2
    while nombre.upper() in usados:
        nombre = f"{base[:28]} {n}"
        n += 1
    usados.add(nombre.upper())
    return nombre


def tablas_a_excel(grupos):
    """grupos: {nombre: DataFrame} -> un Excel con una pestaña por grupo."""
    import io
    buf, usados = io.BytesIO(), set()
    with pd.ExcelWriter(buf) as xw:
        for nombre, df in grupos.items():
            df.to_excel(xw, index=False, sheet_name=_nombre_hoja(nombre, usados))
    return buf.getvalue()


def config_columnas(visibles, df, opciones=None):
    """opciones: {clave: [valores]} para las listas de sugerencias (ej. solo unidades que se pueden usar)."""
    opciones = opciones or {}
    cc = {"fecha_plan": st.column_config.TextColumn("DÍA PLAN", disabled=True),
          "ficha": st.column_config.LinkColumn(
              "FICHA", display_text="📸 Ver ficha", width="small",
              help="Se habilita cuando el viaje (ya guardado) tiene todos los datos de la ficha. "
                   "Abre la pantalla lista para tomarle captura.")}
    for c in COLUMNAS:
        if c.clave not in visibles:
            continue
        t = c.titulo
        if c.tipo == "fecha":
            cc[c.clave] = st.column_config.DatetimeColumn(t, format="DD/MM/YYYY HH:mm", step=60)
        elif c.tipo == "entero":
            cc[c.clave] = st.column_config.NumberColumn(t, format="%d", step=1)
        elif c.tipo == "dinero":
            cc[c.clave] = st.column_config.NumberColumn(t, format="$%.2f MXN")
        elif c.tipo == "lista":
            cc[c.clave] = st.column_config.SelectboxColumn(t, options=con_usados(LISTAS[c.clave], df[c.clave]))
        elif c.tipo == "catalogo":
            tabla, col = CATALOGO_DE[c.clave]
            base_op = opciones.get(c.clave, bd.opciones_catalogo(tabla, col))
            cc[c.clave] = st.column_config.SelectboxColumn(t, options=con_usados(base_op, df[c.clave]))
        elif c.tipo == "check":
            cc[c.clave] = st.column_config.CheckboxColumn(
                t, width="small", default=False,
                help=("FINALIZAR viaje: la unidad queda libre en la flota (estatus DISPONIBLE)."
                      if c.clave == "finalizado" else
                      "CANCELAR viaje: la unidad queda libre en la flota (estatus CANCELADO)."))
        elif c.clave in ("link_origen", "link_destino"):
            lado = "Origen" if c.clave == "link_origen" else "Destino"
            cc[c.clave] = st.column_config.LinkColumn(t, display_text=f"📍 {lado}",
                                                      help="Liga de Google Maps. Clic para abrir; ATC puede editarla.")
        elif c.tipo == "calculado":
            cc[c.clave] = (st.column_config.NumberColumn(t + " 🔒", format="%d", disabled=True)
                           if c.clave == "dif" else st.column_config.TextColumn(t + " 🔒", disabled=True))
        else:
            cc[c.clave] = st.column_config.TextColumn(t)
    return cc


def estado_zam():
    """Texto corto con la ultima actualizacion del catalogo desde ZAM."""
    ultima = bd.leer_meta("zam_ultima_sync")
    if not ultima:
        return "Catálogo ZAM: aún no se actualiza"
    return f"Catálogo ZAM: {datetime.strptime(ultima, '%Y-%m-%d %H:%M:%S'):%d/%m/%Y %H:%M}"


def _hace(segundos):
    """Convierte segundos en texto: 'hace 3 min 20 s'."""
    s = int(max(segundos, 0))
    if s < 60:
        return f"hace {s} s"
    if s < 3600:
        return f"hace {s // 60} min {s % 60:02d} s"
    return f"hace {s // 3600} h {(s % 3600) // 60:02d} min"


@st.fragment(run_every=15)
def panel_zam():
    """Recuadro de la barra lateral: contador desde la ultima actualizacion y boton manual.
    Se refresca solo cada 15 segundos sin recargar el resto de la pantalla."""
    intervalo = cfg.MINUTOS_ENTRE_SYNC_ZAM * 60
    ultima = bd.leer_meta("zam_ultima_sync")
    st.markdown("**🔄 Catálogo ZAM**")
    if ultima:
        pasados = bd.segundos_desde_sync_zam()
        st.caption(f"Última actualización: {datetime.strptime(ultima, '%Y-%m-%d %H:%M:%S'):%d/%m/%Y %H:%M:%S}  \n"
                   f"**{_hace(pasados)}** · automática cada {cfg.MINUTOS_ENTRE_SYNC_ZAM} min")
        if pasados > intervalo * 2 + 60:
            st.warning("La actualización automática lleva más tiempo del esperado. Usa el botón.")
        else:
            st.caption(f"Próxima en {_hace(intervalo - pasados).replace('hace ', '')}"
                       if pasados < intervalo else "Próxima: en curso…")
    else:
        st.caption("Aún no se ha actualizado.")
    if bd.leer_meta("zam_ultimo_error"):
        st.error(f"Último error: {bd.leer_meta('zam_ultimo_error')}")
    if st.button("Actualizar ahora", key="btn_zam_lateral", type="primary", use_container_width=True):
        try:
            with st.spinner("Consultando ZAM..."):
                zam.actualizar_ahora()
            st.session_state.version += 1
            st.session_state.mensaje = "Catálogo actualizado desde ZAM ✅  " + (bd.leer_meta("zam_ultimo_resumen") or "")
            st.rerun(scope="app")     # recarga toda la pantalla con el catalogo nuevo
        except Exception as e:
            st.error(f"No se pudo actualizar desde ZAM: {e}")



def aviso_nube():
    """Barra lateral: si la base en internet esta conectada y al dia."""
    if not nube.activa():
        d = nube.diagnostico()
        if USR.get("perfil") == "MASTER" and d["TURSO_URL"] != d["TURSO_TOKEN"]:      # a medio configurar
            st.caption("☁️ Base en internet a medio configurar · "
                       f"TURSO_URL {'✅' if d['TURSO_URL'] else '❌'} · TURSO_TOKEN {'✅' if d['TURSO_TOKEN'] else '❌'}")
        else:                                   # TMS local (servidor / PC): su propia base, sin internet
            st.caption("💾 Base de datos local de esta computadora (tms.db)")
        return
    e = nube.estado()
    pend = nube.pendientes(bd.RUTA_BD)
    if not e["lista"]:
        if not e["error"]:                       # no se ha podido revisar: intentarlo ya y dejar constancia
            bd.refrescar_desde_nube()
            e = nube.estado()
            if not e["lista"]:
                nube._diag("aviso_sin_lista", {k: v for k, v in e.items()})
        if e["lista"]:
            st.caption("☁️ Base en internet: conectada y al día")
            return
        st.warning("☁️ No se pudo conectar con la base en internet. Lo que captures se queda solo en esta computadora."
                   + (f"  \nDetalle: {e['error'][:200]}" if e["error"] else ""))
    elif pend or e["error"]:
        st.warning(f"☁️ Sin conexión con la base en internet: {pend} cambio(s) esperando para subirse. "
                   "Se mandan solos cuando regrese la conexión."
                   + (f"  \nDetalle: {e['error'][:160]}" if USR.get("perfil") == "MASTER" and e["error"] else ""))
    else:
        st.caption("☁️ Base en internet: conectada y al día" +
                   (f" · último envío {e['ultimo_envio'][11:16]}" if e["ultimo_envio"] else ""))


with st.sidebar:
    aviso_nube()


# ------------------------------------------------------------------ Omnitracs: usuario y contraseña compartidos
@st.cache_resource(show_spinner=False)
def _omni_compartido():
    """Lo que alguien escribió en la ventana de Omnitracs. Vive en el servidor: sirve para TODOS los conectados
    (se pierde si la página se reinicia; entonces el primero que entre lo vuelve a poner)."""
    return {"usuario": None, "contrasena": None, "quien": None, "cuando": None}


_OMNI = _omni_compartido()
if _OMNI["usuario"] and (not omnitracs.credenciales_configuradas() or cfg.OMNITRACS_USUARIO != _OMNI["usuario"]):
    omnitracs.poner_credenciales(_OMNI["usuario"], _OMNI["contrasena"])     # p. ej. tras recargar configuracion.py


def _omni_omitir():
    st.session_state.omni_omitido = True


def _omni_exito():
    st.success(st.session_state.omni_ok)
    if st.button("Listo", type="primary", key="omni_listo"):
        st.session_state.pop("omni_ok", None)
        st.session_state.omni_omitido = True
        st.rerun()


@st.dialog("📡 Conectar Omnitracs", on_dismiss=_omni_omitir)
def ventana_omnitracs():
    if st.session_state.get("omni_ok"):
        _omni_exito()
        return
    if omnitracs.credenciales_configuradas() and not st.session_state.get("omni_cambiar"):
        st.success(f"✅ Omnitracs ya está conectado" + (f" (lo conectó {_OMNI['quien']})" if _OMNI["quien"] else "") + ".")
        if st.button("Cerrar", key="omni_cerrar"):
            _omni_omitir()
            st.rerun()
        return
    st.write("Para que **las posiciones de las unidades se actualicen**, escribe el usuario y la contraseña de Omnitracs.")
    st.caption(f"Código de cliente: **{cfg.OMNITRACS_CLIENTE}** · Al conectar, queda conectado para todos "
               "los que están usando el e-PC. Si cierras esta ventana, el e-PC funciona pero las posiciones no se actualizan.")
    with st.form("omni_form", border=False):
        u_omni = st.text_input("Usuario de Omnitracs", key="omni_u")
        p_omni = st.text_input("Contraseña de Omnitracs", type="password", key="omni_p")
        conectar = st.form_submit_button("🔌 Conectar", type="primary")
    if conectar:
        with st.spinner("Probando con Omnitracs..."):
            try:
                n = omnitracs.probar_credenciales(u_omni, p_omni)
            except Exception as e:
                st.error(f"❌ No se pudo conectar con Omnitracs: {e}")
                bd.bitacora(USR, "OMNITRACS_CONEXION_FALLIDA", "", f"usuario Omnitracs: {(u_omni or '').strip()}")
                return
        _OMNI.update(usuario=u_omni.strip(), contrasena=p_omni, quien=USR["nombre"],
                     cuando=datetime.now().strftime("%d/%m/%Y %H:%M"))
        bd.bitacora(USR, "OMNITRACS_CONECTADO", "", f"usuario Omnitracs: {u_omni.strip()} · {n} unidades")
        st.session_state.pop("omni_cambiar", None)
        st.session_state.omni_ok = (f"✅ Conectado con Omnitracs: respondieron **{n} unidades**. "
                                    "Las posiciones ya se actualizan para todos.")
        _omni_exito()
        return
    if st.button("Ahora no", key="omni_ahora_no"):
        _omni_omitir()
        st.rerun()


def _omni_abrir(cambiar=False):
    st.session_state.omni_omitido = False
    st.session_state.pop("omni_ok", None)
    st.session_state.omni_cambiar = cambiar


with st.sidebar:
    _err_omni = bd.leer_meta("ultimo_error") or ""
    if not omnitracs.credenciales_configuradas():
        st.warning("📡 Omnitracs sin conectar: las posiciones no se actualizan.")
        st.button("🔌 Conectar Omnitracs", on_click=_omni_abrir, key="omni_btn")
    elif "usuario, contrasena" in _err_omni:
        st.warning("📡 Omnitracs rechazó el usuario o la contraseña.")
        st.button("🔌 Cambiar usuario de Omnitracs", on_click=_omni_abrir, args=(True,), key="omni_btn")
    else:
        st.caption("📡 Omnitracs: conectado" + (f" · por {_OMNI['quien']} ({_OMNI['cuando']})" if _OMNI["quien"] else ""))

if perm["zam"]:
    with st.sidebar:
        st.divider()
        panel_zam()
else:
    with st.sidebar:
        st.divider()
        st.caption(estado_zam())
        if rol == "JEFE OPS":
            st.caption("🟢 Jefe Ops: capturas la Disponibilidad y los catálogos de Vehículos y Operadores; lo demás es solo consulta.")
        elif not perm["editar"] and rol not in ("ADF", "MTTO"):
            st.caption("🔒 Perfil de solo consulta: puedes ver el Plan del día y exportar.")

estilo.encabezado("Plan de carga e-PC", f"Operación del {dia:%d/%m/%Y} · vista {rol}")

# mensaje de "guardado" (se muestra arriba, en cualquier pestaña)
if st.session_state.get("mensaje"):
    st.success(st.session_state.pop("mensaje"), icon="🚛")

# ------------------------------------------------------------------ pestañas (cada perfil ve solo las suyas)
claves_tabs = (perm["pestanas"] + [k for k in ("nuevo", "mon", "est", "op", "dyr", "dispo") if es_master and k not in perm["pestanas"]]
               + (["seg"] if es_master else []))
try:                                     # key: la pagina recuerda en que pestaña estabas (tras guardar, avisos, etc.)
    _pestanas = st.tabs([PESTANAS[k] for k in claves_tabs], key=f"pestanas_{rol}", on_change="rerun")
except TypeError:                        # Streamlit viejo (sin key en tabs)
    _pestanas = st.tabs([PESTANAS[k] for k in claves_tabs])
T = dict(zip(claves_tabs, _pestanas))


def _abierta(k):
    """Solo se dibuja la pestaña que el usuario tiene abierta (Streamlit >= 1.5x). Antes, cada clic recalculaba TODAS
    las pestañas aunque no se vieran: con 4 pestañas del navegador abiertas eso se multiplicaba."""
    return getattr(T[k], "open", None) is not False


omnitracs.actualizar_si_toca()               # posiciones al día aunque nadie tenga abierto el Monitoreo
_tab_actual = st.session_state.get(f"pestanas_{rol}") or PESTANAS[claves_tabs[0]]
_tab_anterior = st.session_state.get("tab_anterior")
if _tab_anterior and _tab_anterior != _tab_actual:            # cambio de pestaña: ¿dejo algo sin guardar?
    if _tab_anterior == PESTANAS.get("plan") and st.session_state.get("plan_pend"):
        st.session_state.preguntar = "plan"
    elif _tab_anterior == PESTANAS.get("est") and st.session_state.get("est_pend"):
        st.session_state.preguntar = "est"
st.session_state.tab_anterior = _tab_actual


def pendiente(df, rol):
    """Viajes abiertos que a este perfil todavia le falta trabajar."""
    abierto = ~df["estatus"].isin(ESTATUS_CERRADOS)
    vacio = lambda col: df[col].isna() | (df[col].astype(str).str.strip() == "")
    if rol == "ATC":
        return abierto & vacio("pedido")
    if rol == "OPS":
        return abierto & (vacio("eco") | vacio("operador"))
    if rol == "TC":
        return abierto & (df["llegada_carga"].isna() | df["salida_carga"].isna()
                          | df["llegada_descarga"].isna() | df["salida_descarga"].isna())
    return pd.Series(True, index=df.index)


def agregar_ficha(df):
    """Columna FICHA: liga a la pantalla de captura, solo si el viaje ya tiene todos sus datos."""
    df = df.copy()
    base = base_url()
    df["ficha"] = [f"{base}/?ficha={int(r['id'])}" if not faltantes_ficha(r) else None
                   for _, r in df.iterrows()] if len(df) else pd.Series(dtype=object)
    return df


@st.dialog("¿Borrar todo el contenido?")
def confirmar_borrado():
    st.write("Se van a **vaciar todos los campos** del pedido que estás capturando. "
             "Esto no se puede deshacer. ¿Realmente quieres borrar el contenido?")
    c1, c2 = st.columns(2)
    if c1.button("Sí, borrar todo", type="primary", use_container_width=True):
        st.session_state.nuevo_ver = st.session_state.get("nuevo_ver", 0) + 1
        st.rerun()
    if c2.button("No, conservar", use_container_width=True):
        st.rerun()


_DIALOGO = {"abierto": False}            # Streamlit solo permite UNA ventana a la vez


def abrir_dialogo():
    if _DIALOGO["abierto"]:
        return False
    _DIALOGO["abierto"] = True
    return True


# ================================================================== CAMBIOS SIN GUARDAR
# Lo que alguien capturo y no ha guardado se recuerda aqui (plan_pend / est_pend) para:
#  - preguntar "¿Guardar o descartar?" si cambia de dia, tipo de operacion o cliente
#  - avisar el navegador si intenta cerrar o recargar la pagina
#  - guardarlo solo cada AUTOGUARDADO_MIN minutos (solo si pasa las revisiones)
AUTOGUARDADO_MIN = getattr(cfg, "AUTOGUARDADO_MIN", 5)


def guardar_plan_pendiente(p, quien, automatico=False):
    """p = {'base', 'editado', 'dia', 'tipo', 'claves'}. Devuelve (True, (resumen, n_finalizados)) o (False, errores)."""
    errores = reglas.validar_editor(p["base"], p["editado"]) + permisos_por_viaje(p["base"], p["editado"], rol)
    if errores:
        return False, errores
    defaults = {} if p["tipo"] == "(Todos)" else {"tipo_operacion": p["tipo"]}
    lo_que_cambio = reglas.diferencias(p["base"], p["editado"], p["claves"])
    r = bd.guardar_plan(p["base"], p["editado"], p["dia"], p["claves"], defaults)
    for accion, objeto, detalle in lo_que_cambio:
        bd.bitacora(quien, f"PLAN_{accion}", objeto, detalle + (" · (guardado automático)" if automatico else ""))
    auto = bd.finalizar_viajes_completos(devolver_viajes=True)
    for id_v, ped, eco_v in auto:
        bd.bitacora("SISTEMA", "FINALIZADO_AUTOMATICO", f"viaje #{id_v} · pedido {ped or '—'} · eco {eco_v or '—'}",
                    "Tenía todos sus tiempos capturados")
    coherencia.ejecutar(forzar=True, quien=quien)      # viajes viejos que la unidad ya dejó atrás
    st.session_state.pop("plan_pend", None)
    st.session_state.pop("plan_base", None)
    st.session_state.pop("autoguardado_error", None)
    st.session_state.version += 1
    return True, (r, len(auto))


@st.dialog("💾 Tienes cambios sin guardar", dismissible=False)
def preguntar_guardar_plan():
    p = st.session_state.plan_pend
    st.write(f"En el **Plan del día {p['dia']:%d/%m/%Y}** hay **{p['n']} viaje(s) con cambios sin guardar**. "
             "¿Qué quieres hacer con ellos?")
    c1, c2 = st.columns(2)
    if c1.button("💾 Guardar", type="primary", use_container_width=True, key="dlg_plan_si"):
        ok, res = guardar_plan_pendiente(p, USR)
        if ok:
            st.session_state.pop("preguntar", None)
            st.session_state.mensaje = f"Cambios del {p['dia']:%d/%m/%Y} guardados ✅"
            st.rerun()
        st.error("No se pudieron guardar:\n\n" + "\n".join(f"- {e}" for e in res)
                 + "\n\nDescártalos, o regresa a ese día para corregirlos.")
    if c2.button("Descartar", use_container_width=True, key="dlg_plan_no"):
        bd.bitacora(USR, "PLAN_CAMBIOS_DESCARTADOS", f"plan del {p['dia']}", f"{p['n']} viaje(s) con cambios sin guardar")
        st.session_state.pop("plan_pend", None)
        st.session_state.pop("plan_base", None)
        st.session_state.pop("preguntar", None)
        st.session_state.version += 1
        st.rerun()


@st.dialog("💾 Tienes cambios sin guardar", dismissible=False)
def preguntar_guardar_estatus():
    p = st.session_state.est_pend
    st.write(f"En el **estatus de {p['plantilla']}** hay **{p['n']} dato(s) sin guardar**. ¿Qué quieres hacer con ellos?")
    c1, c2 = st.columns(2)
    if c1.button("💾 Guardar", type="primary", use_container_width=True, key="dlg_est_si"):
        _guardar_estatus(p["plantilla"], p["secciones"], USR)
        st.session_state.pop("est_pend", None)
        st.session_state.est_ver = st.session_state.get("est_ver", 0) + 1
        st.session_state.pop("preguntar", None)
        st.session_state.mensaje = f"Estatus de {p['plantilla']} guardado ✅"
        st.rerun()
    if c2.button("Descartar", use_container_width=True, key="dlg_est_no"):
        st.session_state.pop("est_pend", None)
        st.session_state.pop("preguntar", None)
        st.session_state.est_ver = st.session_state.get("est_ver", 0) + 1
        st.rerun()


def aviso_al_salir(hay_pendientes):
    """Si hay cambios sin guardar, el navegador pregunta antes de cerrar o recargar la pagina."""
    import streamlit.components.v1 as components
    components.html(
        "<script>try{const w=window.parent;w.__tmsPendiente=" + ("true" if hay_pendientes else "false") + ";"
        "if(!w.__tmsAviso){w.__tmsAviso=1;w.addEventListener('beforeunload',function(e){"
        "if(w.__tmsPendiente){e.preventDefault();e.returnValue='';}});}}catch(err){}</script>", height=0)


@st.fragment(run_every=AUTOGUARDADO_MIN * 60)
def autoguardado():
    """Cada AUTOGUARDADO_MIN minutos guarda solo lo pendiente (si pasa las revisiones)."""
    ahora = datetime.now()
    ultimo = st.session_state.get("autoguardado_ultimo")
    if ultimo is None:                                 # primera vez en esta sesion: solo arranca el reloj
        st.session_state.autoguardado_ultimo = ahora
    elif (ahora - ultimo).total_seconds() >= AUTOGUARDADO_MIN * 60 - 5:
        st.session_state.autoguardado_ultimo = ahora
        guardo = []
        p = st.session_state.get("plan_pend")
        if p:
            ok, res = guardar_plan_pendiente(p, USR, automatico=True)
            if ok:
                guardo.append(f"plan del {p['dia']:%d/%m}")
            else:
                st.session_state.autoguardado_error = res
        e = st.session_state.get("est_pend")
        if e:
            _guardar_estatus(e["plantilla"], e["secciones"], USR, automatico=True)
            st.session_state.pop("est_pend", None)
            st.session_state.est_ver = st.session_state.get("est_ver", 0) + 1
            guardo.append(f"estatus de {e['plantilla']}")
        if guardo:
            st.session_state.autoguardado_hora = ahora
            st.session_state.mensaje = f"💾 Guardado automático ({ahora:%H:%M}): " + " y ".join(guardo)
            st.rerun(scope="app")
    hora = st.session_state.get("autoguardado_hora")
    st.caption(f"💾 Guardado automático cada {AUTOGUARDADO_MIN} min"
               + (f" · último {hora:%H:%M}" if hora else ""))


# ================================================================== PLAN DEL DÍA
ESTADOS_VIAJE = ["Todos", "⏳ Pendientes", "✅ Finalizados", "🔒 Cerrados"]


def estado_viaje(df):
    """Cada viaje cae en UNO solo:  ✅ Finalizado (tiene la palomita) · 🔒 Cerrado (❌ cancelado o
    liberado como DISPONIBLE sin palomita) · ⏳ Pendiente (todo lo demás: sigue abierto)."""
    fin = df["finalizado"].fillna(False).astype(bool)
    cerr = df["estatus"].isin(ESTATUS_CERRADOS) & ~fin
    return pd.Series("⏳ Pendientes", index=df.index).mask(fin, "✅ Finalizados").mask(cerr, "🔒 Cerrados")


FLOTAS = ["🚛 Propias", "🤝 Proveedor externo (TT)", "Todas"]


def filtrar_flota(df, key):
    """Las unidades de proveedor externo (TT) van aparte: por omisión se ven solo los viajes de unidades propias
    (y los que aún no tienen unidad). Devuelve (df filtrado, opción elegida)."""
    ext = bd.externas(df["eco"])
    cuenta = {FLOTAS[0]: int((~ext).sum()), FLOTAS[1]: int(ext.sum()), FLOTAS[2]: len(df)}
    elegido = st.radio("Flota", FLOTAS, horizontal=True, key=key, format_func=lambda o: f"{o} ({cuenta[o]})",
                       help="🤝 Las unidades TT son de proveedor externo: no se monitorean ni cuentan en la "
                            "disponibilidad. Aquí se ven aparte.")
    return aplicar_flota(df, elegido), elegido


def aplicar_flota(df, elegido):
    if elegido == FLOTAS[2]:
        return df
    ext = bd.externas(df["eco"])
    return df[ext] if elegido == FLOTAS[1] else df[~ext]


def es_vacio(guia):
    """Viaje VACÍO = su guía empieza con VC (VCCOP-..., VCDHL-..., VCPEP-...). Lo demás es cargado."""
    return guia.fillna("").astype(str).str.strip().str.upper().str.startswith("VC")


# ---------------------------------------------------------- disponibilidad: tabla y panel de VENTA (también en el Plan)
TIT_VENTA = {"venta": "VENTA", "alerta": "⚠️ ALERTA", "etapa": "ETAPA (e-PC)", "sale": "SALIDA", "ve_epc": "LO QUE VE EL e-PC",
             "zam_ultimo": "ÚLTIMO VIAJE ZAM", "estatus": "ESTATUS FINAL"}


def _cfg_dispo(puede, hoja_sel):
    lock = not puede
    circ = disponibilidad.circuitos()["nombre"].tolist()
    return {
        "venta": st.column_config.TextColumn("VENTA 🔒", disabled=True, width="medium",
                                             help="✅ PARA VENDER: Ops dice DISPONIBLE y nada lo contradice. "
                                                  "🟡 LIBRE EN SU CIRCUITO: Ops dice EN SERVICIO pero hoy no trae viaje. "
                                                  "🔴 REVISAR: no cuadra Ops con plan / torre / ZAM."),
        "alerta": st.column_config.TextColumn("⚠️ ALERTA 🔒", disabled=True, width="large"),
        "operacion": st.column_config.SelectboxColumn("OPERACIÓN", options=disponibilidad.OPERACIONES, disabled=lock),
        "gerencia": st.column_config.TextColumn("GERENCIA", disabled=lock),
        "operador": st.column_config.SelectboxColumn("OPERADOR", options=bd.opciones_catalogo("operadores", "nombre"),
                                                     disabled=lock, width="medium"),
        "estatus_operador": st.column_config.SelectboxColumn("ESTATUS OP", options=ESTATUS_OPERADOR, disabled=lock),
        "regresa": st.column_config.DateColumn("REGRESA", format="DD/MM/YYYY", disabled=lock,
                                               help="Ese día el operador vuelve solo a ACTIVO"),
        "segmento": st.column_config.SelectboxColumn("SEGMENTO", options=disponibilidad.SEGMENTOS, disabled=lock),
        "circuito": st.column_config.SelectboxColumn("CIRCUITO", options=circ, disabled=lock, width="medium",
                                                     help="Si no existe, el JEFE OPS lo da de alta en ➕ Nuevo circuito"),
        "eco": st.column_config.TextColumn("ECO", disabled=True),
        "estatus_ops": st.column_config.SelectboxColumn("ESTATUS ✏️" if puede else "ESTATUS", options=disponibilidad.ESTATUS_OPS,
                                                        disabled=lock, help="OPS MANDA: lo que pongas aquí es lo que ve ATC"),
        "modalidad": st.column_config.SelectboxColumn("MODALIDAD", options=disponibilidad.MODALIDADES, disabled=lock),
        "r1": st.column_config.TextColumn("R1" if hoja_sel not in ("PEPSICO DEDICADO",) else "REMOLQUE", disabled=lock),
        "est_r1": st.column_config.SelectboxColumn("ESTATUS R1", options=disponibilidad.ESTATUS_REMOLQUE, disabled=lock),
        "dolly": st.column_config.TextColumn("DO", disabled=lock),
        "est_do": st.column_config.SelectboxColumn("ESTATUS DO", options=disponibilidad.ESTATUS_REMOLQUE, disabled=lock),
        "r2": st.column_config.TextColumn("R2", disabled=lock),
        "est_r2": st.column_config.SelectboxColumn("ESTATUS R2", options=disponibilidad.ESTATUS_REMOLQUE, disabled=lock),
        "sensores": st.column_config.TextColumn("SENSORES", disabled=lock),
        "gps": st.column_config.TextColumn("GPS", disabled=lock),
        "ubicacion": st.column_config.TextColumn("UBICACIÓN", disabled=lock, width="medium"),
        "cliente": st.column_config.TextColumn("CLIENTE", disabled=lock),
        "estatus_servicio": st.column_config.TextColumn("ESTATUS DEL SERVICIO", disabled=lock),
        "tipo_caja": st.column_config.TextColumn("TIPO DE CAJA", disabled=lock),
        "n924": st.column_config.TextColumn("924", disabled=lock),
        "circuito_eco": st.column_config.TextColumn("CIRCUITO ECO", disabled=lock),
        "circuito_caja": st.column_config.TextColumn("CIRCUITO CAJA", disabled=lock),
        "camara": st.column_config.TextColumn("CÁMARA", disabled=lock),
        "transito": st.column_config.TextColumn("TRÁNSITO", disabled=lock),
        "comentarios": st.column_config.TextColumn("COMENTARIOS", disabled=lock, width="large"),
        "jefe": st.column_config.TextColumn("JEFE / COOR", disabled=lock),
        "estatus": st.column_config.TextColumn("ESTATUS FINAL 🔒", disabled=True,
                                               help="El de Ops; si la unidad está en TALLER, CORRALÓN... manda eso"),
        "etapa": st.column_config.TextColumn("ETAPA (e-PC) 🔒", disabled=True),
        "sale": st.column_config.TextColumn("SALIDA 🔒", disabled=True, help="Coppel y quien documenta antes: cuándo sale"),
        "ve_epc": st.column_config.TextColumn("LO QUE VE EL e-PC 🔒", disabled=True, width="medium"),
        "zam_ultimo": st.column_config.TextColumn("ÚLTIMO VIAJE ZAM 🔒", disabled=True, width="medium"),
        "modificado_por": st.column_config.TextColumn("ÚLTIMO CAMBIO 🔒", disabled=True),
    }


def panel_venta(datos_d, para="ATC"):
    """Lo que ATC necesita para vender sin preguntar: cuántas hay y cuáles (por operación / circuito / modalidad)."""
    base = datos_d[datos_d["hoja"].notna()] if "hoja" in datos_d.columns else datos_d
    cuenta = base["venta"].value_counts()
    k = st.columns(6)
    for col, (v, ayuda) in zip(k, [(eu.PARA_VENDER, "Ops dice DISPONIBLE y nada lo contradice: se puede vender ya"),
                                   (eu.LIBRE_CIRCUITO, "Ops dice EN SERVICIO pero hoy no trae viaje: pregunta a su jefe"),
                                   (eu.TRABAJANDO, "Con viaje (plan, torre o ZAM)"),
                                   (eu.REVISAR, "Ops y plan / torre / ZAM no cuadran: Ops lo revisa"),
                                   (eu.SIN_OPERADOR, "Sin operador titular o de descanso / vacaciones"),
                                   (eu.NO_DISPONIBLE, "Taller, corralón, siniestro, inactiva, DYR...")]):
        col.metric(v, int(cuenta.get(v, 0)), help=ayuda)
    pv = base[base["venta"] == eu.PARA_VENDER]
    if len(pv):
        st.success("**Para vender ahora:** " + " · ".join(
            f"**{e}** ({m or '—'}, {c or '—'})" for e, m, c in zip(pv["eco"], pv["modalidad"], pv["circuito"])))
    else:
        st.info("Ahora mismo **no hay unidades PARA VENDER** según Ops. Las 🟡 libres en su circuito se pueden pedir a su jefe.")
    with st.expander("📊 Resumen de unidades (operación × estatus) y quién está libre", expanded=False):
        c1, c2 = st.columns(2)
        c1.caption("Por **VENTA** (lo que ve ATC)")
        c1.dataframe(disponibilidad.resumen_venta(base), use_container_width=True)
        c2.caption("Por **ESTATUS** (como RESUMEN GRAL del Excel)")
        c2.dataframe(disponibilidad.resumen(base), use_container_width=True)
        libres = disponibilidad.disponibles_para_vender(base)
        if len(libres):
            st.dataframe(libres[["venta", "eco", "modalidad", "circuito", "operacion", "operador", "jefe", "zam_ultimo",
                                 "comentarios"]].rename(columns={"venta": "VENTA", "eco": "ECO", "modalidad": "MODALIDAD",
                                                                 "circuito": "CIRCUITO", "operacion": "OPERACIÓN",
                                                                 "operador": "OPERADOR", "jefe": "JEFE",
                                                                 "zam_ultimo": "ÚLTIMO VIAJE ZAM",
                                                                 "comentarios": "COMENTARIOS"}),
                         hide_index=True, use_container_width=True)


def panel_viajes_por_dia(dia, tipo_sel, flota_sel):
    """Semana (lunes a domingo) del día elegido: viajes del e-PC contra viajes de ZAM, cargados y vacíos."""
    lunes = dia - timedelta(days=dia.weekday())
    dias = [lunes + timedelta(days=i) for i in range(7)]
    dsem = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
    etiq = {str(d): ("▶ " if d == dia else "") + f"{dsem[d.weekday()]} {d:%d/%m}" for d in dias}

    ep = calculos.todos_calculados()
    f_v = ep["fecha_plan"].fillna("").astype(str)
    ep = ep[(f_v >= str(dias[0])) & (f_v <= str(dias[-1]))]
    if tipo_sel != "(Todos)":
        ep = ep[ep["tipo_operacion"] == tipo_sel]
    ep = aplicar_flota(ep, flota_sel)
    ep = ep.assign(_d=ep["fecha_plan"].astype(str), _vc=es_vacio(ep["cp_cargado"]))

    zr = bd.leer_zam_reporte(dias[0], dias[-1])
    zr = zr[~zr["estatus"].fillna("").str.upper().str.startswith("CANCEL")].rename(columns={"unidad": "eco"})
    if tipo_sel != "(Todos)":
        zr = zr[zr["tipo_operacion"].fillna("").str.upper() == tipo_sel.upper()]
    zr = aplicar_flota(zr, flota_sel)
    if flota_sel == FLOTAS[0]:                                   # propias = las que se monitorean
        zr = zr[bd.mascara_flota_propia(zr["eco"])]
    zr = zr.assign(_d=zr["despacho"].astype(str).str[:10], _vc=es_vacio(zr["guia"]))

    def fila(df, solo=None):
        x = df if solo is None else df[df["_vc"] == solo]
        c = x["_d"].value_counts()
        return [int(c.get(str(d), 0)) for d in dias]
    filas = {"e-PC · total": fila(ep), "e-PC · cargados": fila(ep, False), "e-PC · vacíos (VC)": fila(ep, True),
             "ZAM · total": fila(zr), "ZAM · cargados": fila(zr, False), "ZAM · vacíos (VC)": fila(zr, True)}
    filas["Diferencia cargados (ZAM − e-PC)"] = [a - b for a, b in zip(filas["ZAM · cargados"], filas["e-PC · cargados"])]
    tabla = pd.DataFrame(filas, index=[etiq[str(d)] for d in dias]).T
    tabla["SEMANA"] = tabla.sum(axis=1)
    tabla.index.name = "VIAJES POR DÍA"

    hoy = etiq[str(dia)]
    ult = bd.leer_meta("zam_reporte_ultimo")
    c_e, c_z = st.columns(2)
    with c_e.container(border=True):
        st.metric(f"📋 Viajes e-PC · {dia:%d/%m}", int(tabla.at["e-PC · total", hoy]),
                  help="Viajes del plan con ese DÍA PLAN (vacío = guía que empieza con VC)")
        st.caption(f"🚚 **{tabla.at['e-PC · cargados', hoy]}** cargados · 🟤 **{tabla.at['e-PC · vacíos (VC)', hoy]}** vacíos"
                   f" · semana **{tabla.at['e-PC · total', 'SEMANA']}**")
    with c_z.container(border=True):
        dif = int(tabla.at["Diferencia cargados (ZAM − e-PC)", hoy])
        st.metric(f"🔗 Viajes ZAM · {dia:%d/%m}", int(tabla.at["ZAM · total", hoy]),
                  delta=(f"{dif:+d} cargados vs e-PC" if dif else "cuadra con e-PC"),
                  delta_color="off" if dif == 0 else "inverse",
                  help="Reporte de viajes de ZAM por Fecha Despacho (sin cancelados). Se sube en 📚 Catálogos → "
                       "🔗 Poner el plan de acuerdo con ZAM" + (f" · último: {pd.Timestamp(ult):%d/%m %H:%M}" if ult else
                                                              " · aún no se ha subido ninguno"))
        st.caption(f"🚚 **{tabla.at['ZAM · cargados', hoy]}** cargados · 🟤 **{tabla.at['ZAM · vacíos (VC)', hoy]}** vacíos"
                   f" · semana **{tabla.at['ZAM · total', 'SEMANA']}**")
    with st.expander("📅 Ver la semana día por día (e-PC vs ZAM)", expanded=False):
        st.dataframe(tabla, height=36 * (len(tabla) + 1) + 4)


def aviso_tabla_vacia(dia, tipo_sel, df_total, df_filtrado, abiertos, rol):
    """La tabla del plan quedó sin renglones: decir por qué y qué cambiar (si no, parece que no deja capturar)."""
    del_dia = df_total[df_total["fecha_plan"] == str(dia)] if len(df_total) else df_total
    pasos = []
    if del_dia.empty:
        pasos.append(f"No hay viajes con DÍA PLAN **{dia:%d/%m/%Y}**. Elige otro **Día del plan** en la barra izquierda"
                     + ("" if abiertos else " o enciende **Sumar viajes sin terminar de días anteriores**") + ".")
    else:
        if tipo_sel != "(Todos)" and (del_dia["tipo_operacion"] != tipo_sel).all():
            pasos.append(f"Ese día hay **{len(del_dia)} viajes**, pero ninguno de **{tipo_sel}**: "
                         "pon **Tipo de operación = (Todos)** en la barra izquierda.")
        pasos.append("Revisa los botones de arriba de la tabla: pon **Flota = Todas** (los viajes de proveedor "
                     "externo TT van aparte), **Estado del viaje = Todos** y **Mostrar = Todos los viajes**.")
    if not PERMISOS[rol]["agregar_borrar"]:
        pasos.append("Tu perfil no crea viajes: si el viaje no existe, pídele a **ATC** que lo dé de alta "
                     "(➕ Nuevo pedido) y luego aquí le asignas lo tuyo.")
    st.warning("📭 **La tabla está vacía: con el día y los filtros que elegiste no hay viajes que mostrar**, por eso "
               "no hay celdas para capturar (el ✏️ del encabezado solo indica qué columnas son tuyas).\n\n"
               + "\n".join(f"- {p}" for p in pasos))
    if len(df_total) and len(df_filtrado) == 0:
        st.toast("📭 Sin viajes con estos filtros: revisa Tipo de operación y Flota.", icon="🔎")


def filtrar_estado(df, key):
    """Botones Todos / Pendientes / Finalizados / Cerrados con su conteo; devuelve solo los del botón elegido."""
    est = estado_viaje(df)
    cuenta = est.value_counts()
    etiqueta = lambda o: f"{o} ({len(df) if o == 'Todos' else int(cuenta.get(o, 0))})"
    elegido = st.radio("Estado del viaje", ESTADOS_VIAJE, horizontal=True, key=key, format_func=etiqueta,
                       help="⏳ Pendientes: siguen abiertos.  \n✅ Finalizados: tienen la palomita ✅.  \n"
                            "🔒 Cerrados: ❌ cancelados o liberados como DISPONIBLE sin palomita.")
    return df if elegido == "Todos" else df[est == elegido]


PERIODOS = ["📅 Día", "📆 Semana", "🗓️ 3 semanas", "🗓️ Mes"]


def rango_periodo(dia, periodo):
    """Semana = lunes a domingo del día elegido · 3 semanas = la anterior, la actual y la siguiente · Mes = el mes."""
    if periodo == PERIODOS[1]:
        lunes = dia - timedelta(days=dia.weekday())
        return lunes, lunes + timedelta(days=6)
    if periodo == PERIODOS[2]:
        lunes = dia - timedelta(days=dia.weekday())
        return lunes - timedelta(days=7), lunes + timedelta(days=13)
    ini = dia.replace(day=1)
    fin = (ini + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    return ini, fin


def vista_periodo(dia, periodo, tipo_sel):
    """Plan de carga de varias semanas o del mes: resumen por día y la tabla completa (solo consulta)."""
    desde, hasta = rango_periodo(dia, periodo)
    df = calculos.todos_calculados()
    f_v = df["fecha_plan"].fillna("").astype(str)
    df = df[(f_v >= str(desde)) & (f_v <= str(hasta))]
    if tipo_sel != "(Todos)":
        df = df[df["tipo_operacion"] == tipo_sel]
    df = df.sort_values(["fecha_plan", "cita_carga", "id"]).reset_index(drop=True)
    titulo_tipo = "" if tipo_sel == "(Todos)" else f"  ·  {tipo_sel}"
    st.subheader(f"Plan de carga del {desde:%d/%m/%Y} al {hasta:%d/%m/%Y}{titulo_tipo}")
    st.caption("Vista de consulta. Para capturar o corregir un viaje, regresa a **📅 Día** y elige su fecha "
               "en *Día del plan* (barra de la izquierda).")
    if df.empty:
        st.info("No hay viajes en estas fechas.")
        return
    fc = st.columns([1.1, 1.4])
    with fc[0]:
        df, _ = filtrar_flota(df, "flota_periodo")
    with fc[1]:
        df = filtrar_estado(df, "estado_periodo")
    if df.empty:
        st.info("No hay viajes con ese estado en estas fechas.")
        return
    cerr = df["estatus"].isin(ESTATUS_CERRADOS)
    k = st.columns(5)
    k[0].metric("Viajes", len(df))
    k[1].metric("✅ Finalizados", int(df["finalizado"].fillna(False).astype(bool).sum()))
    k[2].metric("❌ Cancelados", int(df["cancelado"].fillna(False).astype(bool).sum()))
    k[3].metric("Abiertos", int((~cerr).sum()))
    k[4].metric("Unidades usadas", int(df["eco"].dropna().astype(str).str.strip().replace("", None).dropna().nunique()))
    # calendario: viajes por día y tipo de operación
    dias = pd.date_range(desde, hasta)
    dsem = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
    etiqueta = lambda d: f"{dsem[d.weekday()]} {d:%d/%m}"
    cal = (df.assign(_d=pd.to_datetime(df["fecha_plan"]).map(etiqueta),
                     _t=df["tipo_operacion"].fillna("(sin tipo)"))
           .pivot_table(index="_t", columns="_d", values="id", aggfunc="count", fill_value=0))
    cal = cal.reindex(columns=[etiqueta(d) for d in dias], fill_value=0)
    cal.loc["TOTAL"] = cal.sum()
    cal.insert(0, "TOTAL", cal.sum(axis=1))
    cal.index.name = "TIPO DE OPERACIÓN"
    st.markdown("**Viajes por día**")
    st.dataframe(cal, height=min(38 * (len(cal) + 1), 420))
    visibles = ["fecha_plan"] + claves_visibles(rol, tipo_sel)
    st.markdown(f"**Todos los viajes ({len(df)})**")
    st.dataframe(df, column_order=visibles, column_config=config_columnas(visibles, df), hide_index=True, height=520)
    salida = df[[c for c in visibles if c in df.columns]].rename(columns={**TITULO_POR_CLAVE, "fecha_plan": "DÍA PLAN"})
    st.download_button("⬇️ Descargar este periodo (Excel)", lambda: tabla_a_excel(salida),
                       file_name=f"plan_carga_{desde}_a_{hasta}.xlsx", type="primary",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                       on_click=bd.bitacora, args=(USR, "DESCARGA_PLAN", f"{desde} a {hasta}", f"{len(df)} viajes"))


# opciones del Plan: Día (el de la barra izquierda) · Ayer · Semana · 3 semanas · Mes · Fecha específica
AYER, FECHA_ESP = "⏪ Ayer", "🔎 Fecha específica"
OPCIONES_PLAN = [PERIODOS[0], AYER] + PERIODOS[1:] + [FECHA_ESP]
DIA_BARRA = dia                                      # el de la barra izquierda (se regresa al terminar el Plan)
periodo = PERIODOS[0]
if "plan" in T and _abierta("plan"):
  with T["plan"]:
    pc = st.columns([5, 1.4], vertical_alignment="center")
    opcion_plan = pc[0].radio("Periodo del plan", OPCIONES_PLAN, horizontal=True, key="plan_periodo",
                              label_visibility="collapsed",
                              help="📅 Día = el día de la barra izquierda · ⏪ Ayer · 🔎 Fecha específica = eliges el día aquí.")
    periodo = PERIODOS[0] if opcion_plan in (AYER, FECHA_ESP) else opcion_plan
    if opcion_plan == AYER:
        dia = date.today() - timedelta(days=1)
    elif opcion_plan == FECHA_ESP:
        dia = pc[1].date_input("Fecha", value=st.session_state.get("plan_fecha_esp_v", DIA_BARRA),
                               format="DD/MM/YYYY", key="plan_fecha_esp", label_visibility="collapsed")
        st.session_state["plan_fecha_esp_v"] = dia
    if periodo != PERIODOS[0]:
        vista_periodo(dia, periodo, tipo_sel)

if "plan" in T and _abierta("plan") and periodo == PERIODOS[0]:
  with T["plan"]:
    titulo_tipo = "" if tipo_sel == "(Todos)" else f"  ·  {tipo_sel}"
    st.subheader(f"Plan de carga del {dia:%d/%m/%Y}  ·  vista: {rol}{titulo_tipo}")

    if perm["editar"]:                              # viajes con todos sus tiempos -> ✅ finalizado solos
        auto = bd.finalizar_viajes_completos(devolver_viajes=True)
        n_auto = len(auto)
        for id_v, ped, eco_v in auto:
            bd.bitacora("SISTEMA", "FINALIZADO_AUTOMATICO", f"viaje #{id_v} · pedido {ped or '—'} · eco {eco_v or '—'}",
                        "Tenía todos sus tiempos capturados")
        if n_auto:
            st.toast(f"✅ {n_auto} viaje(s) tenían todos sus tiempos y se finalizaron solos. "
                     "Su unidad y operador ya están disponibles.", icon="🏁")
    df_total = cargar_plan(dia, abiertos)          # todo el plan (sin filtrar por tipo)
    plan_flota = cargar_plan(dia, True)            # para conciliar ecos de ZAM con el plan
    df = df_total
    if tipo_sel != "(Todos)":
        df = df[df["tipo_operacion"] == tipo_sel].reset_index(drop=True)

    fc = st.columns([1.1, 1.4])
    with fc[0]:
        df, flota_sel = filtrar_flota(df, "flota_dia")
    df = df.reset_index(drop=True)

    # --- de dónde salen los viajes que se ven (se calcula cada vez: cambia con el día, el tipo y la casilla) ---
    del_dia = df[df["fecha_plan"] == str(dia)]
    previos = aplicar_flota(cargar_plan(dia, True), flota_sel)
    if tipo_sel != "(Todos)":
        previos = previos[previos["tipo_operacion"] == tipo_sel]
    previos = previos[previos["fecha_plan"] != str(dia)]
    if abiertos:
        por_dia = (previos.groupby("fecha_plan").size().sort_index(ascending=False)
                   .rename(lambda f: f"{pd.Timestamp(f):%d/%m}"))
        detalle = " · ".join(f"{d}: {n}" for d, n in por_dia.items())
        st.info(f"📌 Ves **{len(df)} viajes** = **{len(del_dia)}** con DÍA PLAN {dia:%d/%m/%Y} "
                f"+ **{len(previos)}** abiertos de días anteriores"
                + (f" ({detalle})" if detalle else "")
                + ".  \nPara ver solo los del día, apaga *Sumar viajes sin terminar de días anteriores* (barra izquierda).")
    else:
        st.caption(f"📌 Vista diaria: **{len(del_dia)} viajes** con DÍA PLAN {dia:%d/%m/%Y}."
                   + (f"  Además hay **{len(previos)}** viajes de los {cfg.DIAS_ATRAS_ABIERTOS} días anteriores "
                      "que siguen abiertos: para verlos aquí activa *Sumar viajes sin terminar de días anteriores* "
                      "(barra izquierda)." if len(previos) else ""))
    with fc[1]:
        df = filtrar_estado(df, "estado_dia").reset_index(drop=True)

    # --- UNIDADES: la disponibilidad del Control (Ops manda) cruzada con plan, torre y ZAM — la misma de 🟢 Disponibilidad
    estados = ["PROGRAMADO", "CARGANDO", "TRANSITO CARGADO", "DESCARGANDO"]
    f1 = st.columns(5)
    f1[0].metric("Viajes e-PC", len(df), help="Los que se ven con el día, el tipo de operación y el estado elegidos.")
    for col, e in zip(f1[1:], estados):
        col.metric(e.title(), int((df["estatus"] == e).sum()))
    panel_viajes_por_dia(dia, tipo_sel, flota_sel)
    with st.container(border=True):
        st.markdown("**🚛 Unidades de la flota propia** · ESTATUS de Ops (Control de disponibilidad) cruzado con plan, "
                    "torre y ZAM — **✅ PARA VENDER = se puede vender sin preguntar**")
        try:
            dispo_plan = disponibilidad.tabla()
            panel_venta(dispo_plan)
            libres_k = {omnitracs.normalizar_alias(e) for e in disponibilidad.disponibles_para_vender(dispo_plan)["eco"]}
            pos_eco = una_por_eco(posiciones_por_eco(dispo_plan["eco"].tolist()))
            mov_libres = pos_eco[pos_eco["clave"].isin(libres_k) & pos_eco["en_mov"]]["clave"].tolist()
            if mov_libres:
                st.warning(f"🚨 Omnitracs ve **en movimiento** {len(mov_libres)} unidades que Ops tiene libres: "
                           f"{', '.join(mov_libres)}. Revisen si traen viaje.")
        except Exception as e:
            st.warning(f"No se pudo armar la disponibilidad: {e}")
    st.caption("Marca ✅ para finalizar un viaje o ❌ para cancelarlo y la unidad queda libre al guardar.")

    # ------------------------------------------------------------ tabla del plan
    claves_ed = claves_editables(rol, tipo_sel)
    visibles = ["fecha_plan"] + claves_visibles(rol, tipo_sel)
    deshabilitadas = ["fecha_plan", "ficha"] + [c.clave for c in COLUMNAS if c.clave not in claves_ed]

    if perm["editar"]:
        mis_cols = [TITULO_POR_CLAVE[k] for k in claves_ed if k not in ("finalizado", "cancelado")]
        st.caption(f"✏️ **Tu perfil ({rol}) captura:** {', '.join(mis_cols)}, y puedes marcar ✅ / ❌.  "
                   "Las demás columnas son de consulta; las que tienen 🔒 se calculan solas.")
    else:
        st.info("🔒 Perfil de solo consulta: aquí puedes ver el plan y exportarlo, pero no modificarlo. "
                "Para capturar, entra con el perfil que te corresponde (ATC, OPS o TC)."
                + ("  \nComo **SUPER TC** puedes cambiar a modo **TC** en la barra de la izquierda." if rol == "SUPER TC" else ""))

    # filtro rapido: "lo que me toca"
    df_tab = df
    if rol in PENDIENTES:
        vista_plan = st.radio("Mostrar", ["Todos los viajes", f"⏳ Pendientes: {PENDIENTES[rol]}"],
                              horizontal=True, label_visibility="collapsed", key="filtro_pendientes")
        if vista_plan.startswith("⏳"):
            df_tab = df[pendiente(df, rol)]
            st.caption(f"{len(df_tab)} de {len(df)} viajes tienen pendiente algo de tu perfil.")
    df_tab = agregar_ficha(df_tab.reset_index(drop=True))
    if df_tab.empty:
        aviso_tabla_vacia(dia, tipo_sel, df_total, df, abiertos, rol)

    # ------------------------------ ficha del pedido: se abre ENCIMA del plan (sin abrir otra pestaña)
    listas_ficha = df_tab[df_tab["ficha"].notna()]
    if not listas_ficha.empty:
        etiquetas = {int(r["id"]): f"{r['pedido']} · ECO {r['eco']} · {r['operador']} · {r['origen']} → {r['destino']}"
                     for _, r in listas_ficha.iterrows()}
        fc1, fc2 = st.columns([5, 1.3], vertical_alignment="bottom")
        elegido = fc1.selectbox(f"📸 Ficha del pedido para captura ({len(listas_ficha)} listas)", list(etiquetas),
                                format_func=etiquetas.get, key="ficha_sel",
                                help="Una ficha se habilita cuando el viaje ya guardado tiene: "
                                     + ", ".join(TITULO_POR_CLAVE[k] for k in FICHA_REQUERIDOS) + ".")
        if fc2.button("📸 Ver ficha", type="primary", key="ficha_ventana", use_container_width=True,
                      help="Se abre encima del plan, lista para la captura. Ciérrala con la ✕."):
            if abrir_dialogo():
                ventana_ficha(elegido)

    # ------------------------------ solo consulta (perfil TODOS)
    if not perm["editar"]:
        st.dataframe(df_tab, column_order=visibles, column_config=config_columnas(visibles, df_tab),
                     hide_index=True, height=520)
    else:
        # ------------------------------ edicion directa en la tabla
        ctx_plan = reglas.Contexto()
        ecos_cat = {reglas._k(e): e for e in bd.opciones_catalogo("unidades")}
        ecos_ok = [e for e in ecos_cat.values() if ctx_plan.eco_asignable(e)]
        ecos_ok += [ecos_cat[k] for k in conciliacion.ecos_zam_que_son_del_plan(plan_flota) if k in ecos_cat
                    and ecos_cat[k] not in ecos_ok and ctx_plan.situacion.get(k) == "OPERANDO"]
        opciones = {
            "eco": sorted(ecos_ok),                                    # solo unidades que se pueden usar
            "operador": [o for o in bd.opciones_catalogo("operadores", "nombre") if ctx_plan.operador_asignable(o)],
            "remolque_1": [r for r in bd.opciones_catalogo("remolques") if ctx_plan.remolque_asignable(r)],
        }

        ctx_key = f"{dia}|{rol}|{tipo_sel}|{abiertos}|{st.session_state.get('filtro_pendientes')}|{st.session_state.get('estado_dia')}|{st.session_state.get('flota_dia')}|{st.session_state.version}"
        pend_previo = st.session_state.get("plan_pend")
        if pend_previo and pend_previo["ctx"] != ctx_key and abrir_dialogo():   # cambio de dia/tipo/filtro sin guardar
            preguntar_guardar_plan()
        guardado = st.session_state.get("plan_base")
        base = guardado[1] if guardado and guardado[0] == ctx_key else df_tab       # con cambios sin guardar, o fresco
        ver = st.session_state.get("plan_ver", 0)
        clave_editor = f"editor_{ctx_key}_{ver}"

        zona_zam = st.container()      # (se llena despues de la tabla: coincidencias con ZAM)
        zona_botones = st.container()
        editado = st.data_editor(
            base,
            key=clave_editor,
            column_order=visibles,
            column_config=config_columnas(visibles, base, opciones),
            disabled=deshabilitadas,
            num_rows="dynamic" if perm["agregar_borrar"] else "fixed",
            hide_index=True,
            height=520,
        )

        # nomina <-> operador y operador habitual: se rellenan solos (sin perder lo que ya capturaste)
        editado_ac, hubo = reglas.autocompletar_editor(editado, base, ctx_plan)
        if hubo:
            st.session_state.plan_base = (ctx_key, editado_ac)
            st.session_state.plan_ver = ver + 1
            st.rerun()

        pendientes_guardar = reglas.contar_cambios(df_tab, editado, claves_ed)
        if pendientes_guardar:                                   # se recuerda para preguntar / guardar solo
            st.session_state.plan_pend = {"ctx": ctx_key, "base": df_tab, "editado": editado, "dia": dia,
                                          "tipo": tipo_sel, "claves": claves_ed, "n": pendientes_guardar}
        elif (st.session_state.get("plan_pend") or {}).get("ctx") == ctx_key:
            st.session_state.pop("plan_pend", None)
        if st.session_state.get("autoguardado_error"):
            st.warning("💾 El guardado automático no pudo guardar tus cambios del plan. Corrige esto y guarda:\n\n"
                       + "\n".join(f"- {e}" for e in st.session_state.autoguardado_error))

        with zona_botones:
            b1, b2, b3 = st.columns([1.2, 1.2, 5])
            guardar_arriba = b1.button("💾 Guardar cambios", type="primary", key="guardar_arriba")
            descartar = b2.button("↩️ Descartar", key="descartar_cambios", disabled=pendientes_guardar == 0)
            b3.markdown(f"🟠 **{pendientes_guardar} viaje(s) con cambios sin guardar**" if pendientes_guardar
                        else "🟢 Sin cambios pendientes")
        if descartar:
            st.session_state.pop("plan_base", None)
            st.session_state.pop("plan_pend", None)
            st.session_state.pop("autoguardado_error", None)
            st.session_state.version += 1
            st.rerun()

        # ------------------------------ coincidencias con ZAM (traer PEDIDO)
        if perm["zam"]:
            coinc = conciliacion.buscar_coincidencias(plan_flota)
            if not coinc.empty:
                with zona_zam:
                    with st.container(border=True):
                        st.markdown(f"🔗 **ZAM tiene {len(coinc)} viaje(s) que coinciden con viajes de tu plan "
                                    "que no tienen PEDIDO.** ¿Quieres que agregue el número de viaje ZAM como PEDIDO?")
                        vista_c = coinc.assign(agregar=True)[["agregar", "id", "eco", "operador", "cita_carga",
                                                              "shipment_id", "salida_zam", "motivo"]]
                        sel = st.data_editor(
                            vista_c, hide_index=True, key=f"coinc_{'_'.join(coinc['shipment_id'])}",
                            disabled=["id", "eco", "operador", "cita_carga", "shipment_id", "salida_zam", "motivo"],
                            column_config={
                                "agregar": st.column_config.CheckboxColumn("¿AGREGAR?", width="small"),
                                "id": st.column_config.NumberColumn("VIAJE #", format="%d", width="small"),
                                "eco": "ECO", "operador": "OPERADOR",
                                "cita_carga": st.column_config.DatetimeColumn("CITA CARGA (e-PC)", format="DD/MM/YYYY HH:mm"),
                                "shipment_id": "PEDIDO (VIAJE ZAM)",
                                "salida_zam": "SALIDA PLANEADA ZAM", "motivo": "POR QUÉ COINCIDE"})
                        marcados = [(int(r["id"]), r["shipment_id"]) for _, r in sel.iterrows() if r["agregar"]]
                        if pendientes_guardar:
                            st.warning("Primero guarda o descarta los cambios de la tabla para poder agregar pedidos.")
                        z1, z2, _ = st.columns([2, 2, 4])
                        if z1.button("✅ Sí, agregar los marcados", type="primary", key="coinc_si",
                                     disabled=bool(pendientes_guardar) or not marcados):
                            n = conciliacion.aplicar_pedidos(marcados)
                            for id_v, ship in marcados:
                                bd.bitacora(USR, "ZAM_PEDIDO_AGREGADO", f"viaje #{id_v}", f"Pedido {ship} tomado de ZAM")
                            st.session_state.pop("plan_base", None)
                            st.session_state.version += 1
                            st.session_state.mensaje = f"Pedido agregado desde ZAM en {n} viaje(s) ✅"
                            st.rerun()
                        if z2.button("No, no coinciden", key="coinc_no", disabled=not marcados):
                            conciliacion.ignorar(marcados)
                            bd.bitacora(USR, "ZAM_COINCIDENCIA_IGNORADA", "", ", ".join(f"viaje #{i} ≠ ZAM {z}" for i, z in marcados))
                            st.session_state.version += 1
                            st.rerun()

        st.caption(
            ("Para borrar un viaje: selecciona la fila (cuadrito de la izquierda) y presiona Suprimir. "
             "Para agregar: usa la fila vacía del final. " if perm["agregar_borrar"] else "")
            + "Las listas de ECO, OPERADOR y REMOLQUE solo sugieren lo que se puede usar. "
              "Si eliges ECO sin operador se sugiere su operador habitual, y NÓMINA y OPERADOR se llenan entre sí. "
              "El ESTATUS se calcula solo, pero puedes cambiarlo a mano; si borras tu valor, vuelve al automático. "
              "Nada se guarda hasta que presiones el botón.")

        avisos_mtto = []
        if mantenimiento.proximos():                          # 🔧 unidades/cajas con mantenimiento próximo
            try:
                avisos_mtto = mantenimiento.avisos(reglas.propuestas_desde_editor(df_tab, editado))
            except Exception:
                avisos_mtto = []
        for a in avisos_mtto:
            st.warning("🔧 " + a)
        guardar_abajo = st.button("💾 Guardar cambios", type="primary", key="guardar_abajo")
        p_guardar = {"base": df_tab, "editado": editado, "dia": dia, "tipo": tipo_sel, "claves": claves_ed}
        if (guardar_arriba or guardar_abajo) and avisos_mtto:
            st.session_state.mtto_dialogo = {"avisos": avisos_mtto, "p": p_guardar}   # primero: Aceptar en la ventana
        elif guardar_arriba or guardar_abajo:
            with st.spinner("Revisando unidades, operadores y remolques..."):
                ok, res = guardar_plan_pendiente(p_guardar, USR)
            if not ok:
                st.error("**No se guardó nada.** Corrige estas asignaciones (tus cambios siguen en la tabla):\n\n"
                         + "\n".join(f"- {e}" for e in res))
            else:
                r, n_auto = res
                st.session_state.mensaje = (
                    f"Guardado ✅  Nuevos: {r['nuevos']} · Modificados: {r['cambios']} · Borrados: {r['borrados']}"
                    + (f" · 🏁 {n_auto} viaje(s) completo(s) finalizado(s) solos: su unidad y operador ya están disponibles"
                       if n_auto else ""))
                st.rerun()

@st.dialog("🔧 Mantenimiento próximo", dismissible=False)
def ventana_mantenimiento():
    d = st.session_state.mtto_dialogo
    for a in d["avisos"]:
        st.warning(a)
    c1, c2 = st.columns(2)
    if c1.button("✅ Aceptar y asignar", type="primary", key="mtto_aceptar"):
        ok, res = guardar_plan_pendiente(d["p"], USR)
        st.session_state.pop("mtto_dialogo", None)
        if ok:
            bd.bitacora(USR, "MTTO_AVISO_ACEPTADO", "plan", " | ".join(d["avisos"])[:3900])
            r, n_auto = res
            st.session_state.mensaje = f"Guardado ✅  Nuevos: {r['nuevos']} · Modificados: {r['cambios']} · Borrados: {r['borrados']}"
        else:
            st.session_state.plan_errores = res
        st.rerun()
    if c2.button("Regresar sin guardar", key="mtto_regresar"):
        st.session_state.pop("mtto_dialogo", None)
        st.rerun()


if "plan" in T and _abierta("plan") and st.session_state.get("mtto_dialogo") and abrir_dialogo():
    ventana_mantenimiento()
if st.session_state.get("plan_errores"):
    st.error("**No se guardó nada.** Corrige estas asignaciones:\n\n" + "\n".join(f"- {e}" for e in st.session_state.pop("plan_errores")))
dia = DIA_BARRA                                      # las demás pestañas usan el día de la barra izquierda


# ================================================================== NUEVO PEDIDO (solo ATC)
def _link_automatico(lado, clave_lugar, clave_link):
    """Al elegir origen/destino, pone solo el link que ya se conoce (catálogo o pedidos anteriores)."""
    st.session_state[clave_link] = bd.link_conocido(lado, st.session_state.get(clave_lugar)) or ""


if "nuevo" in T and _abierta("nuevo"):
  with T["nuevo"]:
    st.subheader("Capturar un pedido nuevo")
    st.caption("Captura solo los datos del pedido. Al generarlo queda en el **Plan del día** para que OPS asigne "
               "unidad, operador y remolque, y TC registre sus tiempos.")
    nv = st.session_state.get("nuevo_ver", 0)
    k = lambda nombre: f"np_{nombre}_{nv}"           # cada "Borrar contenido" estrena campos nuevos
    tipos = bd.opciones_catalogo("tipos_operacion")
    with st.container(border=True):
        c1, c2, c3 = st.columns(3)
        tipo_op = c1.selectbox("TIPO OPERACION", tipos, index=tipos.index(tipo_sel) if tipo_sel in tipos else None,
                               placeholder="Elige una opción", key=k("tipo"))
        cliente = c2.selectbox("CLIENTE (si no lo eliges, se usa el del tipo de operación)",
                               bd.opciones_catalogo("clientes"), index=None, placeholder="Elige una opción", key=k("cliente"))
        modalidad = c3.selectbox("MODALIDAD", LISTAS["modalidad"], index=None, placeholder="Elige una opción",
                                 key=k("modalidad"))
        c1, c2 = st.columns(2)
        origen = c1.selectbox("ORIGEN", bd.opciones_catalogo("origenes"), index=None, placeholder="Elige una opción",
                              key=k("origen"), on_change=_link_automatico, args=("origen", k("origen"), k("link_origen")))
        destino = c2.selectbox("DESTINO", bd.opciones_catalogo("destinos"), index=None, placeholder="Elige una opción",
                               key=k("destino"), on_change=_link_automatico, args=("destino", k("destino"), k("link_destino")))
        c1, c2 = st.columns(2)
        link_o = c1.text_input("LINK DE ORIGEN (opcional)", key=k("link_origen"),
                               placeholder="Pega aquí la liga de Google Maps (si ya la conocemos, se pone sola)")
        link_d = c2.text_input("LINK DE DESCARGA (opcional)", key=k("link_destino"),
                               placeholder="Pega aquí la liga de Google Maps (si ya la conocemos, se pone sola)")
        if origen and link_o and link_o == bd.link_conocido("origen", origen):
            c1.caption("✅ Link ya conocido de pedidos anteriores")
        if destino and link_d and link_d == bd.link_conocido("destino", destino):
            c2.caption("✅ Link ya conocido de pedidos anteriores")
        c1, c2, c3 = st.columns(3)
        pedido = c1.text_input("PEDIDO", key=k("pedido"))
        folio = c2.text_input("FOLIO CLIENTE", key=k("folio"))
        flete = c3.number_input("FLETE", min_value=0.0, step=100.0, format="%.2f", key=k("flete"))
        c1, c2, c3, c4 = st.columns(4)
        f_carga = c1.date_input("Día cita de carga", value=dia, format="DD/MM/YYYY", key=k("f_carga"))
        h_carga = c2.time_input("Hora cita de carga", value=time(8, 0), key=k("h_carga"))
        f_desc = c3.date_input("Día cita de descarga", value=dia + timedelta(days=1), format="DD/MM/YYYY", key=k("f_desc"))
        h_desc = c4.time_input("Hora cita de descarga", value=time(8, 0), key=k("h_desc"))
        instr = st.text_area("INSTRUCCIONES ESPECIALES", key=k("instr"))
        g1, g2, _ = st.columns([1.3, 1.3, 4])
        generar = g1.button("✅ Generar pedido", type="primary", key=k("generar"))
        borrar = g2.button("🧹 Borrar contenido", key=k("borrar"))

    if borrar:
        confirmar_borrado()
    if generar:
        faltan = [n for n, v in (("TIPO OPERACION", tipo_op), ("ORIGEN", origen), ("DESTINO", destino)) if not v]
        c_carga, c_desc = datetime.combine(f_carga, h_carga), datetime.combine(f_desc, h_desc)
        links_mal = [n for n, v in (("LINK DE ORIGEN", link_o), ("LINK DE DESCARGA", link_d))
                     if v.strip() and not v.strip().lower().startswith(("http://", "https://"))]
        if faltan:
            st.error("Falta capturar: **" + ", ".join(faltan) + "**.")
        elif c_desc < c_carga:
            st.error("La cita de descarga no puede ser antes que la cita de carga.")
        elif links_mal:
            st.error("Revisa " + " y ".join(links_mal) + ": la liga debe empezar con http:// o https://")
        else:
            repetido = bd.viajes_con_pedido([pedido.strip()]) if pedido.strip() else {}
            bd.insertar_viaje({
                "tipo_operacion": tipo_op, "cliente": cliente, "origen": origen, "destino": destino,
                "modalidad": modalidad, "pedido": pedido, "folio_cliente": folio, "flete": flete or None,
                "cita_carga": c_carga, "cita_descarga": c_desc, "instrucciones": instr,
                "link_origen": link_o.strip() or None, "link_destino": link_d.strip() or None,
            }, dia)
            bd.bitacora(USR, "PEDIDO_CREADO", f"pedido {pedido.strip() or '—'}",
                        f"{tipo_op} · {origen} → {destino} · cita carga {c_carga:%d/%m %H:%M} · cita descarga {c_desc:%d/%m %H:%M}")
            bd.aprender_link("origen", origen, link_o)        # la próxima vez el link sale solo
            bd.aprender_link("destino", destino, link_d)
            st.session_state.nuevo_ver = nv + 1          # formulario limpio para el siguiente pedido
            st.session_state.version += 1
            st.session_state.mensaje = (
                f"Pedido generado ✅ Quedó en el Plan del día del {dia:%d/%m/%Y}, listo para que OPS asigne unidad y operador."
                + (f"  ⚠️ Ojo: el pedido {pedido.strip()} ya existía en otro viaje." if repetido else ""))
            st.rerun()

# ================================================================== MONITOREO
# Reemplaza el Excel de seguimiento: todo sale del plan de carga + ZAM + Omnitracs.
ESTATUS1 = {"DISPONIBLE": "⚪ DISPONIBLE", "PROGRAMADO": "🟡 ASIGNADO", "CARGANDO": "🟠 EN CARGA",
            "TRANSITO CARGADO": "🔵 CARGADO", "DESCARGANDO": "🟣 EN DESCARGA"}
ESTATUS1_EXTRA = ["🟠 CARGADA – ESPERA SALIDA", "🟤 VACÍO", "↩️ DEVOLUCIÓN", "🤝 PRÉSTAMO", "😴 SIN OPERADOR"]          # los que el Excel tenía y no son automáticos
AUTOMATICO = "🔄 AUTOMÁTICO"
# Estos estatus viven en el catálogo de Vehículos (SITUACIÓN): al elegirlos allá también cambia, y la unidad no se puede asignar
ESTATUS1_SITUACION = {"CORRALON": "🚫 CORRALÓN", "TALLER": "🔧 TALLER", "SINIESTRO": "🚨 SINIESTRO",
                      "NO DISPONIBLE": "⛔ NO DISPONIBLE", "INACTIVA": "⚫ INACTIVA", "SEGURIDAD": "🛡️ SEGURIDAD",
                      "AGENCIA": "🏭 AGENCIA", "DESHABILITACION": "🔩 DESHABILITACIÓN", "HABILITACION": "🔩 HABILITACIÓN"}
SITUACION_DE_TEXTO = {v: k for k, v in ESTATUS1_SITUACION.items()}
OPCIONES_ESTATUS1 = [AUTOMATICO] + list(ESTATUS1.values()) + ESTATUS1_EXTRA + list(ESTATUS1_SITUACION.values())
OPCIONES_ESTATUS2 = [AUTOMATICO, "🟢 EN TRÁNSITO", "🔴 DETENIDA", "🅿️ RESGUARDO"]


def _hm(minutos):
    m = int(abs(minutos))
    return f"{m // 60}:{m % 60:02d} h"


def _para_cita(cita, llego, ahora):
    """Texto tipo Excel 'TIEMPO RESTANTE': faltan / atrasada / ya llegó."""
    if pd.notna(llego):
        return "✔ ya llegó"
    if pd.isna(cita):
        return ""
    minutos = (cita - ahora).total_seconds() / 60
    return f"faltan {_hm(minutos)}" if minutos >= 0 else f"⚠️ atrasada {_hm(minutos)}"


def _alerta(f, ahora):
    """(prioridad, texto). 0 = rojo · 1 = naranja · 2 = en tiempo · 3 = sin viaje (sin alerta)."""
    if not f["_viaje"]:
        return 3, ""
    rojos, naranjas = [], []
    if f.get("_por_confirmar"):
        return 1, "🔔 Por confirmar: ¿ya terminó? (arriba de la tabla)"
    if pd.notna(f["_cita_desc"]) and pd.isna(f["_lleg_desc"]):
        falta = (f["_cita_desc"] - ahora).total_seconds() / 60
        if falta < 0:
            rojos.append(f"🔴 Descarga atrasada {_hm(falta)}")
        elif falta <= cfg.MON_CITA_PROXIMA_HORAS * 60:
            naranjas.append(f"🟠 Descarga en {_hm(falta)}")
    if f["estatus_viaje"] == "PROGRAMADO" and pd.notna(f["_cita_carga"]) and pd.isna(f["_lleg_carga"]) \
            and ahora > f["_cita_carga"]:
        vencida = (ahora - f["_cita_carga"]).total_seconds() / 60
        if vencida > 24 * 60:          # ya paso mas de un dia: casi seguro termino y no se capturo
            rojos.append(f"🔴 Sin capturar desde {f['_cita_carga']:%d/%m %H:%M}: si ya terminó, márcala DISPONIBLE")
        else:
            rojos.append(f"🔴 Cita de carga vencida {_hm(vencida)}")
    if f["_sin_pos"]:
        naranjas.append("🟠 Sin posición")
    elif f["_reporto_min"] is not None and f["_reporto_min"] > cfg.MON_SIN_REPORTAR_MIN:
        naranjas.append(f"🟠 Sin reportar {_hm(f['_reporto_min'])}")
    if (f["estatus_viaje"] == "TRANSITO CARGADO" and f["estatus2"].endswith("DETENIDA")
            and f["_detenida_min"] is not None and f["_detenida_min"] > cfg.MON_DETENIDA_TRANSITO_MIN):
        naranjas.append(f"🟠 Cargada detenida {_hm(f['_detenida_min'])}")
    if rojos:
        return 0, " · ".join(rojos + naranjas)
    if naranjas:
        return 1, " · ".join(naranjas)
    return 2, "🟢 En tiempo"


def _zam_por_eco():
    """Viaje ZAM abierto de cada unidad (el de salida mas reciente): {clave: {sid, tipo, cliente, nomina, origen, destino}}."""
    z = bd.leer_zam()
    if z.empty:
        return {}
    with bd.conexion() as con:
        try:
            clas = {str(s): (t, c) for s, t, c in con.execute("SELECT shipment_id, tipo_operacion, cliente FROM zam_clasif")}
        except Exception:
            clas = {}
    z = z[z["eco"].notna() & (z["eco"].astype(str).str.strip() != "")].sort_values("salida_plan")
    salida = {}
    for r in z.to_dict("records"):
        tipo, cli = clas.get(str(r["shipment_id"]), (None, None))
        salida[omnitracs.normalizar_alias(r["eco"])] = {
            "sid": str(r["shipment_id"]), "tipo": tipo, "cliente": cli, "nomina": r.get("nomina"),
            "origen": r.get("origen_id"), "destino": r.get("destino_id")}
    return salida


def _flota_monitoreo(dia):
    """Toda la flota calculada UNA vez y compartida entre todos los usuarios (se rehace solo cuando algo cambia
    en la base: posiciones nuevas, un viaje, una observacion... o al cambiar el minuto)."""
    llave = (str(dia), bd._VERSION[0], bd.huella_viajes(), pd.Timestamp.now().floor("min"))
    return vm.compartida("flota", llave, lambda: _calcular_flota(dia))


def armar_monitoreo(dia, vista_sel=None, ver_prestadas=False):
    """Una fila por tracto. vista_sel = hoja del cliente (vistas_monitoreo.VISTAS) o TODA / None = toda la flota.
    Cada unidad sale en UN solo cliente (el de su viaje; si no trae, el de su base). Las prestadas solo si se piden."""
    t = _flota_monitoreo(dia)
    if t.empty or vista_sel in (None, vm.TODA):
        return t
    propias = t["vista"] == vista_sel
    prestadas = (t["vista_base"] == vista_sel) & ~propias
    if not ver_prestadas:
        return t[propias].reset_index(drop=True)
    t = t[propias | prestadas].copy()
    pr = t["vista_base"].eq(vista_sel) & t["vista"].ne(vista_sel)
    t.loc[pr, "alerta"] = "🔁 Prestada a " + t.loc[pr, "vista"].astype(str) + " (se monitorea allá)"
    t.loc[pr, "_prio"] = 4
    return t.sort_values(["_prio", "eco"]).reset_index(drop=True)


def _calcular_flota(dia):
    """Una fila por tracto (como el Excel): operador, remolque, cliente, estatus, posición, citas y alerta."""
    ahora = pd.Timestamp.now()
    plan = cargar_plan(dia, True)
    abiertos = plan[~plan["estatus"].isin(ESTATUS_CERRADOS) & ~bd.externas(plan["eco"])].copy()   # sin TT (externas)
    abiertos["clave"] = abiertos["eco"].map(lambda e: omnitracs.normalizar_alias(e) if e else "")
    abiertos = coherencia.viaje_actual(abiertos[abiertos["clave"] != ""])     # el viaje que la unidad trae AHORA

    # --- universo: catálogo de unidades (+ unidades del plan que no estén en el catálogo)
    uni = bd.leer_catalogo("unidades")[["eco", "operador", "situacion"]].rename(
        columns={"operador": "operador_habitual"})
    uni = uni[bd.mascara_flota_propia(uni["eco"], abiertos["eco"])]   # sin TT ni unidades que solo están en ZAM
    faltan = abiertos[~abiertos["clave"].isin(uni["eco"].map(omnitracs.normalizar_alias))]
    if len(faltan):
        uni = pd.concat([uni, pd.DataFrame({"eco": faltan["eco"], "operador_habitual": None,
                                            "situacion": "OPERANDO"})], ignore_index=True)
    uni["clave"] = uni["eco"].map(omnitracs.normalizar_alias)
    uni = uni.drop_duplicates("clave")
    uni["situacion"] = uni["situacion"].fillna("OPERANDO").replace("", "OPERANDO")

    # --- posición Omnitracs (una por ECO) + la del remolque
    pos_todas = posiciones_por_eco(abiertos["eco"].tolist())
    for c in ("ubicacion", "temperatura"):
        if c not in pos_todas.columns:
            pos_todas[c] = None
    pos = una_por_eco(pos_todas)
    pos = pos[["clave", "alias", "fecha", "ignicion", "velocidad", "latitud", "longitud", "en_mov", "ubicacion",
               "temperatura"]]
    t = uni.merge(pos, on="clave", how="left")
    cols_viaje = ["clave", "id", "pedido", "num_viaje", "operador", "nomina", "tipo_operacion", "cliente", "origen", "destino",
                  "localidad_destino", "remolque_1", "sello_1", "sello_2", "inicio_ruta",
                  "estatus", "cita_carga", "llegada_carga", "cita_descarga", "llegada_descarga", "estadia",
                  "cita_salida", "salida_carga"]
    t = t.merge(abiertos[cols_viaje].rename(columns={"estatus": "estatus_viaje", "operador": "operador_viaje"}),
                on="clave", how="left")
    t["_viaje"] = t["id"].notna()

    # --- CONVERGENCIA: cada unidad en UN solo cliente (plan > ZAM > base > último viaje)
    zam = _zam_por_eco()
    t["_zam"] = t["clave"].map(lambda c: zam.get(c))
    base = {omnitracs.normalizar_alias(e): v for e, v in vm.bases().items()}
    ultimo = {omnitracs.normalizar_alias(e): tp for e, tp in bd.ultimo_tipo_por_eco().items()}
    asig = [vm.asignar(c, tv if v else None, (z or {}).get("tipo") if not v and z else None, base.get(c), ultimo.get(c))
            for c, tv, v, z in zip(t["clave"], t["tipo_operacion"], t["_viaje"], t["_zam"])]
    t["vista"] = [a[0] for a in asig]
    t["vista_base"] = [a[1] for a in asig]
    t["vista_fuente"] = [a[2] for a in asig]
    solo_zam = (~t["_viaje"]) & t["_zam"].notna()
    if solo_zam.any():                                     # trae viaje en ZAM que no está en el plan del TMS
        zz = t.loc[solo_zam, "_zam"]
        t.loc[solo_zam, "cliente"] = zz.map(lambda z: z["cliente"] or z["tipo"])
        t.loc[solo_zam, "tipo_operacion"] = zz.map(lambda z: z["tipo"])
        t.loc[solo_zam, "nomina"] = zz.map(lambda z: z["nomina"])
        t.loc[solo_zam, "origen"] = zz.map(lambda z: z["origen"])
        t.loc[solo_zam, "destino"] = zz.map(lambda z: z["destino"])
    t["viaje"] = [(_txt(nv) or (z or {}).get("sid") or "") for nv, z in zip(t["num_viaje"], t["_zam"])]

    # --- datos de apoyo
    cat_ops = bd.leer_catalogo("operadores")
    ops = cat_ops.drop_duplicates("nombre").set_index("nombre")["telefono"].to_dict()
    tel_nom = {reglas._k(n): tl for n, tl in zip(cat_ops["nomina"], cat_ops["telefono"]) if reglas._k(n) and tl}
    nom_de = cat_ops.drop_duplicates("nombre").set_index("nombre")["nomina"].to_dict()
    t["operador"] = t["operador_viaje"].where(t["operador_viaje"].notna(), t["operador_habitual"])
    t["nomina"] = [n if _txt(n) else nom_de.get(o) for n, o in zip(t["nomina"], t["operador"])]
    t["telefono"] = [tel_nom.get(reglas._k(n)) or (ops.get(o) if o else None)            # por NÓMINA y si no, por nombre
                     for n, o in zip(t["nomina"], t["operador"])]
    t["ruta"] = [f"{o} → {d}" if _txt(o) and _txt(d) else "" for o, d in zip(t["origen"], t["destino"])]
    t["ciudad_destino"] = t["localidad_destino"]
    t["salida_ruta"] = pd.to_datetime(t["inicio_ruta"], errors="coerce")
    rem_pos = pos_todas[pos_todas["tipo"] == "REMOLQUE"].sort_values("fecha")
    rem_pos = {omnitracs.normalizar_alias(a): (u, la, lo, f) for a, u, la, lo, f in
               zip(rem_pos["alias"], rem_pos["ubicacion"], rem_pos["latitud"], rem_pos["longitud"], rem_pos["fecha"])}

    def _ubic_rem(r):
        p = rem_pos.get(omnitracs.normalizar_alias(r)) if _txt(r) else None
        if not p:
            return "", ""
        u = p[0] if _txt(p[0]) else (f"{p[1]:.5f}, {p[2]:.5f}" if pd.notna(p[1]) and pd.notna(p[2]) else "")
        return u, str(p[3] or "")[5:16]
    ur = t["remolque_1"].map(_ubic_rem)
    t["remolque_ubic"], t["remolque_hora"] = ur.map(lambda x: x[0]), ur.map(lambda x: x[1])
    # --- 🟤 VACÍO: unidad sin viaje que salió de su última descarga hace poco (va de regreso, aún no está libre)
    recientes = bd.leer_viajes(dia - timedelta(days=3), dia + timedelta(days=1))
    sal = pd.to_datetime(recientes["salida_descarga"], errors="coerce")
    horas_vacio = getattr(cfg, "MON_HORAS_VACIO", 8)
    rec = recientes[(sal >= ahora - pd.Timedelta(hours=horas_vacio)) & (sal <= ahora)]
    vacio = {omnitracs.normalizar_alias(e): s for e, s in zip(rec["eco"], pd.to_datetime(rec["salida_descarga"]))
             if e}
    t["cliente"] = t["cliente"].where(t["cliente"].notna(), t["tipo_operacion"])

    # --- ESTATUS 1 y ESTATUS 2
    blk = dyr.bloqueados()
    dyr_eco = {omnitracs.normalizar_alias(e): fo for e, fo in blk["eco"].items()}
    ausentes_mon = disponibilidad.operadores_no_disponibles()          # operador titular de descanso/vacaciones...

    def estatus1(f):
        if f["situacion"] in ESTATUS1_SITUACION:
            return ESTATUS1_SITUACION[f["situacion"]]
        if f["clave"] in dyr_eco and not f["_viaje"]:
            return "↩️ DEVOLUCIÓN"
        if f["_viaje"]:
            return ESTATUS1.get(f["estatus_viaje"], f["estatus_viaje"] or "🟡 ASIGNADO")
        if f["_zam"]:                                   # ZAM ya le dio viaje: está ocupada aunque el plan no lo tenga
            return "🟡 ASIGNADO"
        if reglas._k(f["operador_habitual"]) in ausentes_mon:
            return "😴 SIN OPERADOR"
        if f["clave"] in vacio:
            return "🟤 VACÍO"
        return ESTATUS1["DISPONIBLE"]
    t["estatus1"] = t.apply(estatus1, axis=1)
    t["_sin_pos"] = t["alias"].isna()
    # --- COPPEL (y quien documenta antes): carga hoy y SALE hasta la noche / mañana -> la torre la vigila
    zam_u = eu.zam_por_unidad(ahora)

    def _cita_salida(f):
        if not f["_viaje"] or pd.notna(pd.to_datetime(f.get("salida_carga"), errors="coerce")):
            return None
        c = pd.to_datetime(f.get("cita_salida"), errors="coerce")
        if pd.isna(c):
            zr = (zam_u.get(reglas._k(f["eco"])) or {}).get("reciente")
            if zr and not zr["vacio"] and eu._con_hora(zr["cita"]) and pd.notna(zr["despacho"]) \
                    and zr["cita"] - zr["despacho"] >= pd.Timedelta(hours=eu.HORAS_DOCUMENTA_ANTES):
                c = zr["cita"]
        return None if pd.isna(c) or c < ahora - pd.Timedelta(hours=12) else c
    t["_cita_salida"] = t.apply(_cita_salida, axis=1)
    espera = t["_cita_salida"].notna() & t["estatus_viaje"].isin(["PROGRAMADO", "CARGANDO"])
    t.loc[espera & (t["situacion"] == "OPERANDO"), "estatus1"] = eu.ESPERA
    t["sale"] = [eu.texto_salida(c, ahora) if e else "" for c, e in zip(t["_cita_salida"], espera)]

    def estatus2(f):
        if f["_sin_pos"]:
            return "❔ SIN POSICIÓN"
        if f["en_mov"]:
            return "🟢 EN TRÁNSITO"
        return "🅿️ RESGUARDO" if "APAG" in str(f["ignicion"]).upper() else "🔴 DETENIDA"
    t["estatus2"] = t.apply(estatus2, axis=1)
    t["estatus1_auto"], t["estatus2_auto"] = t["estatus1"], t["estatus2"]
    res_par = paradas.resumen(t["id"].dropna().tolist())
    t["paradas"] = t["id"].map(lambda i: res_par.get(int(i), "") if pd.notna(i) else "")
    manual = bd.leer_monitoreo_manual()                      # lo que TC puso a mano (vale unas horas)
    m1 = t["eco"].map(lambda e: manual.get(str(e), {}).get("estatus1"))
    m2 = t["eco"].map(lambda e: manual.get(str(e), {}).get("estatus2"))
    t["estatus1"] = m1.where(m1.notna() & ~t["situacion"].isin(list(ESTATUS1_SITUACION)), t["estatus1"])
    t["estatus2"] = m2.where(m2.notna(), t["estatus2"])
    for x in vm.EXTRAS:
        t[x] = t["eco"].map(lambda e: manual.get(str(e), {}).get(x, ""))

    # --- tiempos de reporte y de detenida
    fecha = pd.to_datetime(t["fecha"], errors="coerce")
    t["_reporto_min"] = ((ahora - fecha).dt.total_seconds() / 60).where(fecha.notna())
    t["_reporto_min"] = t["_reporto_min"].astype(object).where(t["_reporto_min"].notna(), None)
    desde = t["alias"].map(bd.leer_referencias())
    desde = pd.to_datetime(desde, errors="coerce")
    det = ((ahora - desde).dt.total_seconds() / 60).where(desde.notna() & ~t["en_mov"].fillna(False).astype(bool))
    t["_detenida_min"] = det.astype(object).where(det.notna(), None)
    t["reporto"] = t["_reporto_min"].map(lambda m: f"hace {_hm(m)}" if m is not None else "")
    t["detenida_desde"] = t["_detenida_min"].map(lambda m: _hm(m) if m is not None else "")

    # --- citas y alertas
    t["_cita_desc"], t["_lleg_desc"] = t["cita_descarga"], t["llegada_descarga"]
    t["_cita_carga"], t["_lleg_carga"] = t["cita_carga"], t["llegada_carga"]
    t["para_carga"] = t.apply(lambda f: _para_cita(f["cita_carga"], f["llegada_carga"], ahora) if f["_viaje"] else "", axis=1)
    t["para_descarga"] = t.apply(lambda f: _para_cita(f["cita_descarga"], f["llegada_descarga"], ahora) if f["_viaje"] else "", axis=1)
    pend = coherencia.pendientes_confirmar()
    ids_pc = set(pend["viaje_id"].astype(int)) if not pend.empty else set()
    t["_por_confirmar"] = t["id"].map(lambda i: pd.notna(i) and int(i) in ids_pc)
    al = t.apply(lambda f: _alerta(f, ahora), axis=1)
    t["_prio"], t["alerta"] = [a[0] for a in al], [a[1] for a in al]
    for i in t.index[t["sale"] != ""]:                    # espera salida: ¿ya debió salir?
        txt, mov = t.at[i, "sale"], bool(t.at[i, "en_mov"]) if pd.notna(t.at[i, "en_mov"]) else False
        if txt.startswith("🔴"):
            t.at[i, "alerta"] = (f"🟢 Ya se mueve: captura su SALIDA ({txt[2:]})" if mov else
                                 f"🔴 Cargada y no ha salido: {txt[2:]}")
            t.at[i, "_prio"] = 1 if mov else 0
        elif txt.startswith("⏰") and t.at[i, "_prio"] > 1:
            t.at[i, "alerta"], t.at[i, "_prio"] = f"🟠 Cargada, {txt[2:]}", 1
    # --- doble check con ZAM
    for i in t.index[solo_zam & (t["situacion"] == "OPERANDO")]:
        t.at[i, "alerta"] = f"📋 Viaje ZAM {t.at[i, '_zam']['sid']} sin plan en el e-PC"
        t.at[i, "_prio"] = 1
    for i in t.index[t["_viaje"] & t["_zam"].notna()]:
        nv, sid = reglas._k(t.at[i, "num_viaje"]), reglas._k(t.at[i, "_zam"]["sid"])
        if nv and sid and nv != sid:
            t.at[i, "alerta"] = f"⚠️ ZAM trae el viaje {sid} y el plan dice {nv}" + (
                f" · {t.at[i, 'alerta']}" if t.at[i, "alerta"] and "En tiempo" not in t.at[i, "alerta"] else "")
            t.at[i, "_prio"] = min(t.at[i, "_prio"], 1)
    en_dyr = t["clave"].isin(set(dyr_eco))
    t.loc[en_dyr, "alerta"] = t.loc[en_dyr, "clave"].map(lambda c: f"↩️ Devolución DYR sin liberar (folio {dyr_eco[c]})") \
        + t.loc[en_dyr, "alerta"].map(lambda a: f" · {a}" if a and "En tiempo" not in a else "")
    t.loc[en_dyr, "_prio"] = 0

    # --- mapa / observaciones
    t["mapa"] = [f"https://www.google.com/maps?q={la},{lo}" if pd.notna(la) and pd.notna(lo) else None
                 for la, lo in zip(t["latitud"], t["longitud"])]
    t["observaciones"] = t["eco"].map(lambda e: manual.get(str(e), {}).get("texto", ""))
    t["en_mov"] = t["en_mov"].fillna(False).astype(bool)
    t = t.drop(columns=["_zam"])
    return t.sort_values(["_prio", "eco"]).reset_index(drop=True)


ORDEN_MON = ["⚠️ Primero las alertas", "🗂️ Como la torre (ESTATUS 1 → ESTATUS 2 → ubicación)"]
# Orden de los Excel de seguimiento (macros ACOMODA...: ESTATUS 1, luego ESTATUS 2, luego ubicación)
_ORDEN_E1 = ["DISPONIBLE", "ASIGNADO", "EN CARGA", "ESPERA SALIDA", "CARGADO", "EN DESCARGA", "VACÍO", "DEVOLUCIÓN",
             "PRÉSTAMO", "SIN OPERADOR"]
_ORDEN_E2 = ["EN TRÁNSITO", "DETENIDA", "RESGUARDO"]


def _pos_en(lista, texto):
    t = _txt(texto).upper()
    return next((i for i, x in enumerate(lista) if x in t), len(lista))


def orden_torre(t):
    """Ordena la tabla del Monitoreo como la macro ACOMODA del Excel de la torre (sin perder el índice: sirve al guardar)."""
    if t.empty:
        return t
    llave = pd.DataFrame({
        "e1": t["estatus1"].map(lambda v: _pos_en(_ORDEN_E1, v)) if "estatus1" in t else 0,
        "e2": t["estatus2"].map(lambda v: _pos_en(_ORDEN_E2, v)) if "estatus2" in t else 0,
        "ub": t["ubicacion"].map(lambda v: _txt(v).upper() or "~") if "ubicacion" in t else "",
        "eco": t["eco"].map(lambda e: (len(_txt(e)), _txt(e))),
    }, index=t.index)
    return t.loc[llave.sort_values(["e1", "e2", "ub", "eco"], kind="stable").index]


def _vel_tip(t):
    """Renglón de velocidad para el globito del mapa: '🚚 72 km/h · Encendido · reportó hace 5 min'."""
    def uno(f):
        v = pd.to_numeric(f.get("velocidad"), errors="coerce")
        if pd.isna(v):
            return "🛰️ Sin velocidad de Omnitracs"
        txt = f"{'🚚' if v > 5 else '🛑'} {int(round(v))} km/h"
        ign, rep = _txt(f.get("ignicion")), _txt(f.get("reporto"))
        return txt + (f" · {ign}" if ign else "") + (f" · reportó {rep}" if rep else "")
    return t.apply(uno, axis=1) if len(t) else pd.Series(dtype=object)


def _txt(v):
    return "" if v is None or (isinstance(v, float) and pd.isna(v)) else str(v).strip()


COLOR_MAPA = {0: [214, 40, 40, 230], 1: [245, 130, 32, 230], 2: [34, 160, 80, 230], 3: [110, 120, 130, 220],
              4: [180, 180, 190, 160]}


def _vista_mapa(m):
    """Encuadre del mapa calculado a mano (pydeck falla cuando hay 1 o 2 puntos). Funciona con cualquier cantidad."""
    import math
    lat, lon = m["lat"].astype(float), m["lon"].astype(float)
    if len(m) >= 20:                                   # con muchas unidades, ignora las más alejadas (2.5 % por lado)
        lat0, lat1, lon0, lon1 = lat.quantile(0.025), lat.quantile(0.975), lon.quantile(0.025), lon.quantile(0.975)
    else:
        lat0, lat1, lon0, lon1 = lat.min(), lat.max(), lon.min(), lon.max()
    span = max(lat1 - lat0, lon1 - lon0, 0.02) * 1.35  # grados; mínimo para que 1 punto no quede pegado
    zoom = max(3.0, min(12.0, math.log2(972 / span)))
    return pdk.ViewState(latitude=float((lat0 + lat1) / 2), longitude=float((lon0 + lon1) / 2), zoom=zoom)


def dibujar_mapa(d, con_alias):
    """Mapa: un punto por unidad con su alias. Color = semáforo (rojo/naranja/verde) o gris si no tiene viaje."""
    m = d.dropna(subset=["latitud", "longitud"]).rename(columns={"latitud": "lat", "longitud": "lon"})
    if m.empty:
        st.info("No hay coordenadas para mostrar en el mapa.")
        return
    m = m[["alias", "lat", "lon", "color", "tip"]].copy()
    capas = [pdk.Layer("ScatterplotLayer", data=m, get_position="[lon, lat]", get_fill_color="color",
                       get_radius=300, radius_min_pixels=5, radius_max_pixels=14, pickable=True)]
    if con_alias:
        capas.append(pdk.Layer("TextLayer", data=m, get_position="[lon, lat]", get_text="alias",
                               get_size=13, get_color=[20, 20, 20, 255], get_pixel_offset=[0, -14],
                               get_text_anchor="'middle'", get_alignment_baseline="'bottom'",
                               font_weight=700, pickable=False))
    vista = _vista_mapa(m)
    st.pydeck_chart(pdk.Deck(layers=capas, initial_view_state=vista, map_style="light", tooltip={"text": "{tip}"}))


def _refrescar_monitoreo():
    """Vuelve a dibujar el Monitoreo (solo el fragmento si se puede; si no, toda la pantalla)."""
    try:
        st.rerun(scope="fragment")
    except st.errors.StreamlitAPIException:
        st.rerun()


def _aplicar_monitoreo(cambios, situaciones, resumen):
    """Guarda lo escrito por TC en el Monitoreo, sincroniza la SITUACIÓN del catálogo y lo anota en la bitácora."""
    bd.guardar_monitoreo(cambios)
    for eco_u, c in cambios.items():          # DISPONIBLE en Monitoreo = el viaje queda finalizado en el Plan
        if c.get("estatus1") == ESTATUS1["DISPONIBLE"]:
            n_fin = coherencia.finalizar_por_monitoreo(eco_u, USR)
            if n_fin:
                bd.guardar_monitoreo({eco_u: {"estatus1": None}})        # ya lo dice el plan: vuelve al automático
                st.toast(f"Unidad {eco_u}: {n_fin} viaje(s) finalizado(s) en el Plan", icon="✅")
    for eco_u, sit in situaciones.items():
        antes_sit = bd.leer_catalogo("unidades").set_index("eco")["situacion"].get(eco_u)
        bd.poner_situacion(eco_u, sit)
        bd.bitacora(USR, "UNIDAD_SITUACION", f"unidad {eco_u}", f"Situación en Vehículos: {antes_sit} → {sit}")
    for eco_u, c in cambios.items():
        partes = []
        if "texto" in c:
            partes.append(f"OBSERVACIONES: {c['texto'] or '(borrada)'}")
        partes += [f"{x.upper()}: {c[x] or '(vacío)'}" for x in vm.EXTRAS if x in c]
        partes += [f"{campo}: {a} → {n}" for e, campo, a, n, _ in resumen if e == eco_u]
        bd.bitacora(USR, "MONITOREO_CAMBIO", f"unidad {eco_u}", "; ".join(partes))
    st.session_state.mon_ver = st.session_state.get("mon_ver", 0) + 1
    st.session_state.pop("mon_cache", None)
    extra = f" · {len(situaciones)} situación(es) cambiadas en Vehículos" if situaciones else ""
    st.toast(f"Guardado ({len(cambios)} unidades){extra}", icon="📝")


def seccion_paradas(dia, tipo_sel, puede_editar):
    """🛑 Paradas de un viaje (tiendas de La Comer, destinos de Dliver...). Conectado al Plan."""
    st.divider()
    st.markdown("#### 🛑 Paradas por viaje")
    st.caption("Para rutas con varias tiendas o destinos. La **ENTRADA de la 1a parada** pasa como LLEGADA DESCARGA y la "
               "**SALIDA de la última** como SALIDA DESCARGA: el viaje se cierra solo y la unidad queda 🟤 VACÍO.")
    plan = cargar_plan(dia, True)
    abiertos = plan[~plan["estatus"].isin(ESTATUS_CERRADOS)]
    if tipo_sel != "(Todos)":
        abiertos = abiertos[abiertos["tipo_operacion"] == tipo_sel]
    if abiertos.empty:
        st.info("No hay viajes abiertos en esta vista.")
        return
    abiertos = abiertos.sort_values(["cita_carga", "id"])
    res = paradas.resumen(abiertos["id"].tolist())
    etiqueta = {int(r["id"]): (f"#{int(r['id'])} · ECO {r['eco'] or '—'} · {r['cliente'] or r['tipo_operacion'] or ''} · "
                               f"{r['destino'] or ''}" + (f" · {pd.Timestamp(r['cita_carga']):%d/%m %H:%M}"
                                                         if pd.notna(r['cita_carga']) else "")
                               + (f"  [{res[int(r['id'])]}]" if int(r["id"]) in res else ""))
                for _, r in abiertos.iterrows()}
    vid = st.selectbox("Viaje", list(etiqueta), format_func=etiqueta.get, index=None,
                       placeholder="Elige el viaje (escribe el ECO o la tienda para buscar)", key="par_viaje")
    if vid is None:
        return
    actuales = paradas.leer(vid)
    if actuales.empty:
        actuales = pd.DataFrame({"orden": [1], "lugar": [None], "cita": [pd.NaT], "entrada": [pd.NaT],
                                 "salida": [pd.NaT], "notas": [None]})
    lugares = sorted(set(bd.opciones_catalogo("destinos")) | set(actuales["lugar"].dropna().astype(str)))
    ed = st.data_editor(actuales, num_rows="dynamic", hide_index=True, key=f"par_ed_{vid}_{st.session_state.get('par_ver', 0)}",
                        disabled=not puede_editar,
                        column_config={
                            "orden": st.column_config.NumberColumn("#", width="small", help="Orden de la parada"),
                            "lugar": st.column_config.SelectboxColumn("TIENDA / DESTINO", options=lugares, width="large",
                                                                      help="Del catálogo de Destinos"),
                            "cita": st.column_config.DatetimeColumn("CITA", format="DD/MM HH:mm"),
                            "entrada": st.column_config.DatetimeColumn("ENTRADA", format="DD/MM HH:mm"),
                            "salida": st.column_config.DatetimeColumn("SALIDA", format="DD/MM HH:mm"),
                            "notas": st.column_config.TextColumn("NOTAS", width="medium")})
    con_sal = ed.dropna(subset=["lugar"])
    hechas = int(con_sal["salida"].notna().sum()) if len(con_sal) else 0
    tiempos = [f"{r['lugar']}: {_hm((r['salida'] - r['entrada']).total_seconds() / 60)}"
               for _, r in con_sal.iterrows() if pd.notna(r["entrada"]) and pd.notna(r["salida"])]
    st.caption(f"Realizadas: **{hechas}/{len(con_sal)}**" + (" · Tiempo en cada parada: " + " · ".join(tiempos) if tiempos else ""))
    if not puede_editar:
        st.caption("🔒 Solo Torre de Control (TC) captura las paradas.")
    elif st.button("💾 Guardar paradas", type="primary", key="par_guardar"):
        n, cambios = paradas.guardar(vid, ed, USR)
        coherencia.ejecutar(forzar=True, quien=USR)
        st.session_state.par_ver = st.session_state.get("par_ver", 0) + 1
        st.session_state.pop("mon_cache", None)
        st.toast(f"{n} parada(s) guardadas" + (" · el Plan se actualizó (" + ", ".join(cambios) + ")" if cambios else ""),
                 icon="🛑")
        st.rerun()


def panel_por_confirmar(tipo_sel, puede_editar):
    """🔔 Viajes que el sistema cree terminados pero sin horas: TC dice qué pasó (pudo haber devolución)."""
    pc = coherencia.pendientes_confirmar()
    if not pc.empty and tipo_sel != "(Todos)":
        pc = pc[pc["tipo_operacion"] == tipo_sel]
    if pc.empty:
        return
    with st.expander(f"🔔 {len(pc)} viaje(s) por confirmar: ¿ya terminaron?", expanded=True):
        st.caption("ZAM ya los cerró o la unidad ya tiene un viaje posterior, pero **faltan horas de descarga**. "
                   "Antes de dejar la unidad DISPONIBLE, confirma qué pasó (pudo haber devolución).")
        vista = pd.DataFrame({
            "¿QUÉ PASÓ?": [None] * len(pc), "VIAJE": pc["viaje_id"].astype(int), "ECO": pc["eco"],
            "CLIENTE": pc["cliente"].fillna(pc["tipo_operacion"]), "ORIGEN": pc["origen"], "DESTINO": pc["destino"],
            "CITA CARGA": pd.to_datetime(pc["cita_carga"], errors="coerce"), "MOTIVO": pc["motivo"]})
        for c in ("ECO", "CLIENTE", "ORIGEN", "DESTINO", "MOTIVO"):
            vista[c] = vista[c].fillna("").astype(str).replace("None", "")
        ed = st.data_editor(vista, hide_index=True, disabled=[c for c in vista.columns if c != "¿QUÉ PASÓ?"],
                            key=f"pc_ed_{len(pc)}_{int(pc['viaje_id'].sum())}",
                            column_config={"¿QUÉ PASÓ?": st.column_config.SelectboxColumn(
                                               "¿QUÉ PASÓ?", options=list(coherencia.OPCIONES), width="medium"),
                                           "CITA CARGA": st.column_config.DatetimeColumn(format="DD/MM HH:mm")})
        elegidos = ed[ed["¿QUÉ PASÓ?"].notna()]
        if not puede_editar:
            st.caption("🔒 Solo Torre de Control (TC) confirma estos viajes.")
        elif st.button(f"💾 Aplicar ({len(elegidos)})", disabled=elegidos.empty, key="pc_aplicar", type="primary"):
            for _, f in elegidos.iterrows():
                coherencia.resolver(int(f["VIAJE"]), coherencia.OPCIONES[f["¿QUÉ PASÓ?"]], USR)
            st.session_state.pop("mon_cache", None)
            st.session_state.mon_ver = st.session_state.get("mon_ver", 0) + 1
            st.toast(f"{len(elegidos)} viaje(s) confirmados", icon="🔔")
            _refrescar_monitoreo()


@st.fragment(run_every=cfg.SEGUNDOS_ENTRE_CONSULTAS)
def panel_monitoreo(dia, tipo_sel, puede_editar):
    omnitracs.actualizar_si_toca()           # en segundo plano: una sola consulta por minuto para todos

    if not omnitracs.credenciales_configuradas():
        st.warning("📡 Omnitracs no está conectado: las posiciones no se actualizan. "
                    "Usa el botón **🔌 Conectar Omnitracs** de la barra de la izquierda.")
    err = bd.leer_meta("ultimo_error")
    if err:
        st.error(f"Último error al consultar Omnitracs: {err}")
    st.caption(f"Última actualización: {bd.leer_meta('ultima_consulta') or 'nunca'}")
    panel_por_confirmar(tipo_sel, puede_editar)

    if bd.leer_posiciones().empty:
        st.info("Todavía no hay posiciones guardadas.")
        return

    # ------------------------------ qué se está viendo
    segmento = tipo_sel != "(Todos)"
    hojas = [vm.TODA] + list(vm.VISTAS) + [vm.SIN_CLIENTE]
    por_filtro = vm.vista_de(tipo_sel) if segmento else None
    h1, h2 = st.columns([2, 3])
    hoja = h1.selectbox("📋 Hoja de monitoreo (cliente)", hojas, index=hojas.index(por_filtro) if por_filtro else 0,
                        key=f"mon_hoja_{tipo_sel}",
                        help="Cada cliente con SUS columnas, como su hoja del Excel de seguimiento. Cada unidad aparece "
                             "en un solo cliente: el de su viaje (plan o ZAM); si está libre, el de su base "
                             "(CIRCUITO en 🟢 Disponibilidad).")
    ver_prestadas = False
    if hoja != vm.TODA:
        ver_prestadas = h2.checkbox("🔁 Ver también las de esta hoja que hoy trabajan para otro cliente", value=False,
                                    key="mon_prestadas",
                                    help="Antes salían como '0 PRESTAMO' en el Excel. Aquí se monitorean en el cliente "
                                         "donde trabajan; esta casilla solo las muestra al final, como referencia.")
    vista = st.radio("Ver", ["🚚 Tractos", "🛞 Remolques", "❓ Unidades fuera de catálogo"],
                     horizontal=True, key="vista_mon", label_visibility="collapsed")

    pos_todas = posiciones_por_eco()
    if vista.startswith("🚚"):
        clave_ed = f"mon_ed_{hoja}_{ver_prestadas}_{st.session_state.get('mon_ver', 0)}"
        pendiente_obs = bool(st.session_state.get(clave_ed, {}).get("edited_rows"))
        if pendiente_obs and "mon_cache" in st.session_state:      # no mover las filas mientras se escribe
            tabla = st.session_state.mon_cache
        else:
            tabla = armar_monitoreo(dia, hoja, ver_prestadas)
            st.session_state.mon_cache = tabla
        if tabla.empty:
            st.info(f"No hay unidades en la hoja {hoja}. Elige 🚚 Toda la flota para ver todas.")
            return

        # ------------------------------ tarjetas (resumen para decidir rápido)
        titulo = "" if hoja == vm.TODA else f" · {hoja}"
        st.markdown(f"**📊 Resumen{titulo}**")
        k = st.columns(6)
        k[0].metric("Unidades", len(tabla))
        k[1].metric("🟢 En tránsito", int((tabla["estatus2"] == "🟢 EN TRÁNSITO").sum()))
        k[2].metric("🔴 Detenidas", int((tabla["estatus2"] == "🔴 DETENIDA").sum()))
        k[3].metric("⚪ Disponibles", int((tabla["estatus1"] == ESTATUS1["DISPONIBLE"]).sum()),
                    help="Unidades sin viaje abierto, listas para asignar.")
        k[4].metric("🔴 Alertas rojas", int((tabla["_prio"] == 0).sum()), help="Citas vencidas.")
        k[5].metric("🟠 Alertas naranja", int((tabla["_prio"] == 1).sum()),
                    help="Cita próxima, sin reportar, o cargada detenida mucho tiempo.")

        filtro = st.radio("Filtro rápido", ["Todas", "🔴🟠 Con alerta", "🟢 En tránsito", "🔴 Detenidas",
                                            "⚪ Disponibles"], horizontal=True, key="mon_filtro")
        datos = tabla
        if filtro.startswith("🔴🟠"):
            datos = tabla[tabla["_prio"].isin([0, 1])]
        elif filtro.startswith("🟢"):
            datos = tabla[tabla["estatus2"] == "🟢 EN TRÁNSITO"]
        elif filtro.startswith("🔴 "):
            datos = tabla[tabla["estatus2"] == "🔴 DETENIDA"]
        elif filtro.startswith("⚪"):
            datos = tabla[tabla["estatus1"] == ESTATUS1["DISPONIBLE"]]

        como = st.radio("Ordenar", ORDEN_MON, horizontal=True, key="mon_orden",
                        help="⚠️ Alertas: primero lo que necesita atención (citas vencidas, cargadas sin salir...).  \n"
                             "🗂️ Como la torre: igual que el botón ACOMODA del Excel de seguimiento — por ESTATUS 1 "
                             "(disponible, asignado, en carga, cargado, descarga, vacío), luego ESTATUS 2 "
                             "(tránsito, detenida, resguardo) y luego la ubicación.")
        if como == ORDEN_MON[1]:
            datos = orden_torre(datos)
        clave_ed = f"{clave_ed}_{filtro}_{como}"
        orden = list(dict.fromkeys(["alerta"] + vm.columnas_de(hoja) + ["mapa"]))
        if "sale" in datos.columns and (datos["sale"] != "").any() and "estatus1" in orden:   # Coppel: cuándo sale
            orden.insert(orden.index("estatus1") + 1, "sale")
        editables = ["observaciones", "estatus1", "estatus2"] + [x for x in vm.EXTRAS if x in orden]
        st.caption(f"{len(datos)} unidades en esta vista. Ordenadas: "
                   + ("como la torre (ESTATUS 1 → ESTATUS 2 → ubicación). " if como == ORDEN_MON[1]
                      else "primero las que necesitan atención. ")
                   + ("Puedes cambiar las columnas con ✏️ y presionar Guardar."
                      if puede_editar else "Solo el perfil **TC** puede cambiar los estatus y las observaciones."))
        cc = {"alerta": st.column_config.TextColumn("ALERTA", width="medium"),
              "sale": st.column_config.TextColumn("SALIDA", width="medium", help="Coppel y quien documenta antes: cuándo sale (cita de salida del plan o CITA CLIENTE de ZAM)"),
              "eco": st.column_config.TextColumn("ECO", width="small"),
              "estatus1": st.column_config.SelectboxColumn(
                  "ESTATUS 1" + (" ✏️" if puede_editar else ""), width="medium",
                  options=list(dict.fromkeys([o for o in OPCIONES_ESTATUS1 if es_master or o not in ESTATUS1_SITUACION.values()]
                                             + datos["estatus1"].dropna().tolist())),
                  help="Elige 🔄 AUTOMÁTICO para que el e-PC lo calcule solo. CORRALÓN, TALLER, SINIESTRO e INACTIVA "
                       "los pone el Admin de Flota / Mantenimiento."),
              "estatus2": st.column_config.SelectboxColumn(
                  "ESTATUS 2" + (" ✏️" if puede_editar else ""), width="medium",
                  options=list(dict.fromkeys(OPCIONES_ESTATUS2 + datos["estatus2"].dropna().tolist()))),
              "operador": "OPERADOR", "telefono": "TELÉFONO",
              "cliente": "CLIENTE", "pedido": "PEDIDO", "origen": "ORIGEN", "destino": "DESTINO",
              "paradas": st.column_config.TextColumn("PARADAS", help="Realizadas / total y en qué parada va (ver 🛑 Paradas abajo)"),
              "remolque_1": "REMOLQUE", "velocidad": st.column_config.NumberColumn("VEL.", format="%d", width="small"),
              "ignicion": "IGNICIÓN", "reporto": "REPORTÓ", "detenida_desde": "DETENIDA DESDE",
              "cita_carga": st.column_config.DatetimeColumn("CITA CARGA", format="DD/MM HH:mm"),
              "para_carga": "PARA CARGA",
              "cita_descarga": st.column_config.DatetimeColumn("CITA DESCARGA", format="DD/MM HH:mm"),
              "para_descarga": "PARA DESCARGA", "estadia": "ESTADÍA",
              "mapa": st.column_config.LinkColumn("MAPA", display_text="🗺️ Ver", width="small"),
              "observaciones": st.column_config.TextColumn("OBSERVACIONES ✏️", width="large"),
              "vista": st.column_config.TextColumn("HOJA", help="Cliente donde se monitorea la unidad"),
              "viaje": st.column_config.TextColumn("VIAJE", help="# de viaje del plan; si no trae, el viaje abierto en ZAM"),
              "nomina": "NÓMINA", "ruta": "RUTA", "ciudad_destino": "CIUDAD DESTINO",
              "ubicacion": st.column_config.TextColumn("UBICACIÓN", width="medium"),
              "temperatura": st.column_config.TextColumn("TEMP.", help="Lectura del termo que manda Omnitracs (si la manda)"),
              "t_ok": st.column_config.SelectboxColumn("T OK/NOK" + (" ✏️" if puede_editar else ""), options=vm.OPCIONES_T_OK,
                                                       width="small"),
              "asignacion": st.column_config.TextColumn("ASIGNACIÓN" + (" ✏️" if puede_editar else ""), width="medium"),
              "camara": st.column_config.SelectboxColumn("CÁMARA" + (" ✏️" if puede_editar else ""),
                                                         options=vm.OPCIONES_CAMARA, width="small"),
              "sello_1": "SELLO 1", "sello_2": "SELLO 2",
              "salida_ruta": st.column_config.DatetimeColumn("SALIDA A RUTA", format="DD/MM HH:mm"),
              "remolque_ubic": st.column_config.TextColumn("UBICACIÓN REMOLQUE", width="medium"),
              "remolque_hora": "HORA REMOLQUE"}
        for col, tit in vm.titulos_de(hoja).items():         # nombres propios de la hoja del cliente (TANQUE, COMENTARIOS...)
            base_cc = cc.get(col)
            if isinstance(base_cc, str) or base_cc is None:
                cc[col] = tit
            else:
                cc[col] = st.column_config.TextColumn(tit + (" ✏️" if col in editables and puede_editar else ""),
                                                      width="large" if col == "observaciones" else None)
        editado = st.data_editor(
            datos[orden], column_config=cc, hide_index=True, key=clave_ed, height=520,
            disabled=[c for c in orden if c not in editables or not puede_editar])
        if puede_editar:
            gc1, gc2, _ = st.columns([1.4, 1.4, 4])
            if gc1.button("💾 Guardar cambios", type="primary", key="mon_guardar"):
                cambios, situaciones, resumen = {}, {}, []
                for idx, r in editado.iterrows():
                    antes = datos.loc[idx]
                    eco_u, c = str(antes["eco"]), {}
                    if (r["observaciones"] or "") != (antes["observaciones"] or ""):
                        c["texto"] = r["observaciones"]
                    for x in vm.EXTRAS:
                        if x in r.index and (r[x] or "") != (antes[x] or ""):
                            c[x] = r[x] or None
                    if r["estatus1"] != antes["estatus1"]:
                        nuevo1 = r["estatus1"]
                        if nuevo1 == AUTOMATICO and antes["situacion"] in ESTATUS1_SITUACION:
                            pass                                          # ya es el automático de su situación
                        elif nuevo1 in SITUACION_DE_TEXTO:                # vive en el catálogo de unidades
                            situaciones[eco_u] = SITUACION_DE_TEXTO[nuevo1]
                            c["estatus1"] = None
                            resumen.append((eco_u, "ESTATUS 1", antes["estatus1"], nuevo1, "también cambia la SITUACIÓN en Vehículos"))
                        else:
                            c["estatus1"] = None if nuevo1 == AUTOMATICO else nuevo1
                            if antes["situacion"] in ESTATUS1_SITUACION:   # sale de taller/corralón/...
                                situaciones[eco_u] = "OPERANDO"
                            resumen.append((eco_u, "ESTATUS 1", antes["estatus1"], nuevo1,
                                            "la unidad vuelve a OPERANDO en Vehículos" if eco_u in situaciones else ""))
                    if r["estatus2"] != antes["estatus2"]:
                        c["estatus2"] = None if r["estatus2"] == AUTOMATICO else r["estatus2"]
                        resumen.append((eco_u, "ESTATUS 2", antes["estatus2"], r["estatus2"], ""))
                    if c:
                        cambios[eco_u] = c
                if resumen:                                                # hay estatus por cambiar: primero se pregunta
                    st.session_state.mon_confirmar = {"cambios": cambios, "situaciones": situaciones, "resumen": resumen}
                else:
                    _aplicar_monitoreo(cambios, situaciones, [])
                    _refrescar_monitoreo()
        pend_c = st.session_state.get("mon_confirmar")
        if puede_editar and pend_c:
            with st.container(border=True):
                st.warning("**¿Cambiar estos estatus o mantener los actuales?**")
                st.dataframe(pd.DataFrame(pend_c["resumen"], columns=["ECO", "CAMPO", "ESTÁ AHORA", "SE CAMBIARÍA A", "NOTA"]),
                             hide_index=True)
                q1, q2, _ = st.columns([1.6, 2.2, 3])
                if q1.button("✅ Sí, cambiar", type="primary", key="mon_si"):
                    _aplicar_monitoreo(pend_c["cambios"], pend_c["situaciones"], pend_c["resumen"])
                    st.session_state.pop("mon_confirmar", None)
                    _refrescar_monitoreo()
                if q2.button("❌ No, mantener el estatus actual", key="mon_no"):
                    solo_texto = {e: {k: v for k, v in c.items() if k not in ("estatus1", "estatus2")}
                                  for e, c in pend_c["cambios"].items()}
                    solo_texto = {e: c for e, c in solo_texto.items() if c}
                    _aplicar_monitoreo(solo_texto, {}, [])
                    bd.bitacora(USR, "MONITOREO_ESTATUS_NO_CAMBIADO", "", "; ".join(f"{e} {c}: se mantuvo {a}" for e, c, a, _, _ in pend_c["resumen"]))
                    st.session_state.pop("mon_confirmar", None)
                    st.toast("Se mantuvieron los estatus actuales (las observaciones sí se guardaron).", icon="↩️")
                    _refrescar_monitoreo()
        gc2 = gc2 if puede_editar else st.container()
        gc2.download_button("⬇️ Descargar esta vista (Excel)",
                            lambda d=datos, h=hoja: tabla_a_excel(vm.para_excel(d, h)),      # se arma solo al dar clic
                            file_name=f"monitoreo_{datetime.now():%Y%m%d_%H%M}.xlsx",
                            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

        mapa = datos.copy()
        mapa["color"] = mapa["_prio"].map(COLOR_MAPA)
        _s = lambda c: mapa[c].fillna("").astype(object).astype(str)
        mapa["tip"] = (mapa["alias"].fillna(mapa["eco"]).astype(object).astype(str) + "\n" + _s("estatus1") + " · "
                       + _s("estatus2") + "\n" + _vel_tip(mapa) + "\n" + _s("operador") + "\n→ " + _s("destino")
                       + "\n" + _s("alerta"))
        mapa["alias"] = mapa["alias"].fillna(mapa["eco"])
        st.caption("🗺️ Mapa: 🔴 alerta roja · 🟠 alerta naranja · 🟢 en tiempo · ⚪ sin viaje")
        con_alias = st.checkbox("Mostrar alias en el mapa", value=True, key="alias_mapa",
                                help="Si hay muchos puntos juntos, acerca el mapa para leer cada alias.")
        dibujar_mapa(mapa, con_alias)
    else:
        # remolques / fuera de catálogo
        tractos_norm = {omnitracs.normalizar_alias(e) for e in bd.opciones_catalogo("unidades")}
        d = pos_todas[pos_todas["tipo"] == ("REMOLQUE" if vista.startswith("🛞") else "FUERA")].copy()
        if segmento and vista.startswith("🛞"):
            plan_a = cargar_plan(dia, True)
            plan_a = plan_a[(~plan_a["estatus"].isin(ESTATUS_CERRADOS)) & (plan_a["tipo_operacion"] == tipo_sel)]
            rem = {omnitracs.normalizar_alias(r) for r in plan_a["remolque_1"].dropna()}
            d = d[d["alias"].map(omnitracs.normalizar_alias).isin(rem)]
            st.caption(f"Solo remolques de viajes abiertos de {tipo_sel}.")
        d["movimiento"] = d["en_mov"].map({True: "🟢 En movimiento", False: "⚪ Detenida"})
        st.caption(f"{len(d)} unidades en esta vista.")
        st.dataframe(d[["alias", "movimiento", "fecha", "ignicion", "velocidad", "latitud", "longitud"]]
                     .rename(columns=str.upper), hide_index=True)
        d["color"] = d["en_mov"].map(lambda v: [34, 160, 80, 230] if v else [214, 40, 40, 230])
        d["tip"] = d["alias"].astype(str) + "\n" + d["movimiento"] + "\nVelocidad: " + d["velocidad"].astype(str) + " km/h"
        dibujar_mapa(d, st.checkbox("Mostrar alias en el mapa", value=True, key="alias_mapa2"))

    with st.expander("📡 Cobertura de Omnitracs (toda la flota)"):
        tractos_all = pos_todas[pos_todas["tipo"] == "TRACTO"]
        rem_all = pos_todas[pos_todas["tipo"] == "REMOLQUE"]
        fuera = pos_todas[pos_todas["tipo"] == "FUERA"]
        pct = lambda rep, total: f"{rep / total * 100:.1f}%" if total else "0.0%"
        tot_tr, tot_rem = len(bd.opciones_catalogo("unidades")), len(bd.opciones_catalogo("remolques"))
        rep_tr = int(tractos_all["clave"].nunique())
        a1, a2, a3, a4, a5 = st.columns(5)
        a1.metric("Tractos reportando", rep_tr, help=f"{rep_tr} de {tot_tr} tractos del catálogo.")
        a2.metric("% tractos", pct(rep_tr, tot_tr))
        a3.metric("Remolques reportando", len(rem_all), help=f"{len(rem_all)} de {tot_rem} remolques del catálogo.")
        a4.metric("% remolques", pct(len(rem_all), tot_rem))
        a5.metric("Fuera de catálogo", len(fuera))


if "mon" in T and _abierta("mon"):
  with T["mon"]:
    st.subheader("Monitoreo de unidades" + ("" if tipo_sel == "(Todos)" else f"  ·  {tipo_sel}"))
    if tipo_sel != "(Todos)":
        st.caption(f"Solo se muestran las unidades de **{tipo_sel}** (filtro de la izquierda). "
                   "Para ver toda la flota, cambia el filtro a (Todos).")
    if st.button("🔄 Actualizar ahora"):
        try:
            n = omnitracs.actualizar_en_bd()
            st.success(f"{n} unidades actualizadas ✅")
        except Exception as e:
            st.error(f"No se pudo: {e}")
    panel_monitoreo(dia, tipo_sel, perm["monitoreo_editar"])
    seccion_paradas(dia, tipo_sel, perm["monitoreo_editar"])


# ================================================================== ESTATUS PARA CLIENTES (TC)
def _cambios_estatus(secciones_df):
    """Lo que se escribio a mano en las tablas de estatus y aun no se guarda: (cambios, borrar, n_datos)."""
    cambios, borrar, n_campos = {}, [], 0
    for sec_clave, (mostrado, editado, autos, cols) in secciones_df.items():
        mostrado = mostrado.set_index("id")
        for _, r in editado.iterrows():
            id_ = int(r["id"])
            if "quitar" in r and bool(r["quitar"]):
                borrar.append(id_)
                continue
            auto, datos = autos[id_]
            d = dict(datos)
            for c in cols:
                if c.modo == "auto":
                    continue
                nuevo, antes = ec._t(r.get(c.clave)), ec._t(mostrado.loc[id_, c.clave])
                if nuevo == antes:
                    continue
                n_campos += 1
                if nuevo == "" or nuevo == ec._t(auto.get(c.clave)):
                    d.pop(c.clave, None)                  # vacio = vuelve a lo automatico
                else:
                    d[c.clave] = nuevo[:ec.MAX_ESTATUS] if c.clave == "status" else nuevo
                if c.clave == "status":                   # el estatus a mano vale para el viaje con que se escribio
                    d["_status_folio"] = ec._t(r.get("folio")) if "folio" in r else ""
            if d != datos:
                cambios[id_] = d
    return cambios, borrar, n_campos


def _guardar_estatus(plantilla, secciones_df, quien, automatico=False):
    """Compara lo que quedo en las tablas contra lo que se mostro y guarda SOLO lo que se escribio a mano."""
    cambios, borrar, n_campos = _cambios_estatus(secciones_df)
    ec.guardar_datos(cambios, quien.get("usuario", "") if isinstance(quien, dict) else str(quien))
    ec.borrar_filas(borrar)
    if cambios or borrar:
        bd.bitacora(quien, "ESTATUS_CLIENTE_GUARDADO", plantilla,
                    f"{len(cambios)} renglón(es) con cambios · {n_campos} dato(s) · {len(borrar)} renglón(es) quitado(s)"
                    + (" · (guardado automático)" if automatico else ""))
    return len(cambios), len(borrar)


if "est" in T and _abierta("est"):
  with T["est"]:
    st.subheader("Estatus para clientes")
    st.caption("Escoge el cliente, captura **ECO, VIAJE, STATUS y COMENTARIO** y guarda. "
               "**HR. ACTUALIZADO** y **UBICACIÓN** salen solos del command (Omnitracs) de la unidad. "
               "Si el VIAJE es un pedido, folio de cliente o # viaje del plan de carga, ORIGEN, DESTINO y CITAS se llenan solos "
               "(si escribes encima, manda lo tuyo; si lo borras, vuelve lo automático). "
               "Abajo está la vista limpia para tomarle captura y mandarla al cliente.")
    puede_est = es_master or rol == "SUPER TC"          # ATC lo ve, pero solo SUPER TC y MASTER lo editan
    if not puede_est:
        st.info("🔒 Solo consulta: los estatus los capturan **SUPER TC** y **MASTER**. "
                "Puedes ver la tabla y abrir la vista para captura.")
    nombres = list(ec.PLANTILLAS)
    plantilla = st.selectbox("Cliente", nombres, key="est_cliente",
                             index=nombres.index("PEPSICO DEDICADO") if "PEPSICO DEDICADO" in nombres else 0)
    conf_p = ec.PLANTILLAS[plantilla]
    est_previo = st.session_state.get("est_pend")
    if est_previo and est_previo["plantilla"] != plantilla and abrir_dialogo():   # cambio de cliente sin guardar
        preguntar_guardar_estatus()
    ver_e = st.session_state.get("est_ver", 0)
    fuentes = ec.Fuentes()
    secciones_df, tablas = {}, {}
    for sec in conf_p["secciones"]:
        mostrado, autos = ec.armar(plantilla, sec.clave, fuentes)
        tablas[sec.clave] = mostrado
        if sec.rotulo:
            st.markdown(f"**{sec.rotulo}**")
        if conf_p.get("pepsico") == "dedicado":
            res = ec.resumen_estatus(mostrado)
            if not res.empty:
                st.caption("Estatus de las unidades → " + " · ".join(f"{r.ESTATUS}: {r.UNIDADES} ({r._3:.0f}%)"
                                                                     for r in res.itertuples()))
        vista = mostrado.copy()
        cc = {"id": None}
        if not conf_p.get("fijas"):
            vista.insert(1, "quitar", False)
            cc["quitar"] = st.column_config.CheckboxColumn("🗑️", width="small", help="Marca y guarda para quitar el renglón.")
        for c in sec.columnas:
            candado = " 🔒" if c.modo == "auto" else (" ⚙️" if c.modo == "semi" else "")
            ayuda = {"auto": "Sale solo del e-PC (Omnitracs / plan de carga).",
                     "semi": "Sale solo del plan de carga; puedes escribir encima. Si lo borras, vuelve lo automático.",
                     "manual": "Se captura a mano."}[c.modo]
            if c.clave == "status" and conf_p.get("pepsico"):
                cc[c.clave] = st.column_config.TextColumn(c.titulo.strip() + candado, max_chars=ec.MAX_ESTATUS,
                                                          help=f"Texto libre (máximo {ec.MAX_ESTATUS} caracteres). " + ayuda)
            else:
                cc[c.clave] = st.column_config.TextColumn(c.titulo.strip() + candado, help=ayuda,
                                                          width="large" if c.clave in ("ubicacion", "comentario") else None)
        ecos = vista["eco"].map(ec._k)
        rep = sorted({e for e in ecos[ecos != ""] if (ecos == e).sum() > 1})
        if rep:
            st.warning(f"Unidad repetida en esta tabla: {', '.join(rep)}. Revisa que no sea un duplicado.")
        if vista.empty:
            st.caption("Sin renglones todavía: usa ➕ Agregar fila.")
            editado = vista
        else:
            editado = st.data_editor(
              vista, key=f"est_{plantilla}_{sec.clave}_{ver_e}", hide_index=True, column_config=cc,
              column_order=([] if conf_p.get("fijas") or not puede_est else ["quitar"]) + [c.clave for c in sec.columnas],
              disabled=True if not puede_est else [c.clave for c in sec.columnas if c.modo == "auto"], num_rows="fixed",
              height=min(38 + 35 * max(len(vista), 1), 900))
        secciones_df[sec.clave] = (mostrado, editado, autos, sec.columnas)
        if not conf_p.get("fijas") and puede_est:
            if st.button("➕ Agregar fila", key=f"est_mas_{plantilla}_{sec.clave}"):
                if (st.session_state.get("est_pend") or {}).get("plantilla") == plantilla:
                    _guardar_estatus(plantilla, st.session_state.est_pend["secciones"], USR)   # no perder lo escrito
                    st.session_state.pop("est_pend", None)
                ec.agregar_fila(plantilla, sec.clave, quien=USR["usuario"])
                st.session_state.est_ver = ver_e + 1
                st.rerun()

    _c, _b, _n = _cambios_estatus(secciones_df) if puede_est else ({}, [], 0)
    if _c or _b:
        st.session_state.est_pend = {"plantilla": plantilla, "secciones": secciones_df, "n": _n + len(_b)}
        st.caption(f"🟠 **{_n + len(_b)} dato(s) sin guardar**")
    elif (st.session_state.get("est_pend") or {}).get("plantilla") == plantilla:
        st.session_state.pop("est_pend", None)
    g1, g2, g3, _ = st.columns([1.3, 1.6, 1.8, 2])
    if puede_est and g1.button("💾 Guardar estatus", type="primary", key="est_guardar"):
        n, b = _guardar_estatus(plantilla, secciones_df, USR)
        st.session_state.pop("est_pend", None)
        st.session_state.est_ver = ver_e + 1
        st.session_state.mensaje = f"Estatus de {plantilla} guardado ✅  ({n} renglón(es) con cambios" + \
                                   (f", {b} quitado(s))" if b else ")")
        st.rerun()
    if g2.button("📸 Ver para captura", key="est_ventana", help="Se abre encima, lista para la captura. Ciérrala con la ✕."):
        if abrir_dialogo():
            ventana_estatus(plantilla, tablas)
    st.caption("Lo que no guardes no aparece en la captura. Las columnas con 🔒 se calculan solas y las de ⚙️ salen del "
               "plan de carga pero puedes corregirlas.")
    st.markdown("**Vista para captura**")
    with st.container(border=True):
        st.markdown(ec.html_captura(plantilla, tablas), unsafe_allow_html=True)


# ================================================================== CATÁLOGOS
# ================================================================== LEVANTAR OPERATIVO (Reporte de Robo)
def _op_llenar(eco):
    """Llena el formulario con lo que sabe el sistema del tracto (catálogo, plan, ZAM, Omnitracs)."""
    datos, info = operativo.datos_unidad(eco)
    for k, _ in operativo.CAMPOS:
        st.session_state[f"op_{k}"] = datos.get(k, "")
    st.session_state.op_info = info
    st.session_state.op_cargado = eco


def _op_ubicacion_actual():
    eco = st.session_state.get("op_cargado")
    if eco:
        st.session_state.op_ubicacion = operativo.texto_ubicacion(operativo.posicion_tracto(eco))


def _op_datos():
    return {k: st.session_state.get(f"op_{k}", "") for k, _ in operativo.CAMPOS}


@st.fragment(run_every=cfg.SEGUNDOS_ENTRE_CONSULTAS)
def panel_operativo(eco, remolque):
    """Mapa del tracto y la caja + ligas para compartir. Se actualiza solo cada minuto."""
    omnitracs.actualizar_si_toca()           # en segundo plano: una sola consulta por minuto para todos
    pos = operativo.posiciones([eco])
    p_t = operativo.posicion_tracto(eco, pos)
    p_c = operativo.posicion_caja(remolque, pos) if remolque else None
    st.caption(f"🔄 Se actualiza solo cada {cfg.SEGUNDOS_ENTRE_CONSULTAS} s · Omnitracs consultado: "
               f"{bd.leer_meta('ultima_consulta') or 'nunca'}")

    puntos = []
    for p, nombre, color in ((p_t, f"TRACTO {eco}", [214, 40, 40, 235]), (p_c, f"CAJA {remolque}", [0, 93, 180, 235])):
        if p:
            vel = f"{p['velocidad']:.0f} km/h" if p["velocidad"] is not None else "s/d"
            puntos.append({"alias": nombre, "latitud": p["lat"], "longitud": p["lon"], "color": color,
                           "tip": f"{nombre}\n{p['fecha']:%d/%m %H:%M} ({operativo.hace(p['fecha'])})\n{vel} · {p['ignicion']}"})
    if puntos:
        st.caption("🗺️ 🔴 tracto · 🔵 caja")
        dibujar_mapa(pd.DataFrame(puntos), True)
    else:
        st.info("Omnitracs no tiene posición del tracto ni de la caja.")

    st.markdown("##### 🔗 Ligas para compartir")
    c1, c2 = st.columns(2)
    for col, p, titulo, sin in ((c1, p_t, f"🚚 Tracto {eco}", "El tracto no reporta en Omnitracs."),
                                (c2, p_c, f"🛞 Caja {remolque or '—'}",
                                 "La caja no reporta en Omnitracs." if remolque else "El viaje no tiene caja asignada.")):
        with col:
            st.markdown(f"**{titulo}**")
            if not p:
                st.warning(sin)
                continue
            vel = f"{p['velocidad']:.0f} km/h" if p["velocidad"] is not None else "s/d"
            st.caption(f"Reportó {p['fecha']:%d/%m/%Y %H:%M} ({operativo.hace(p['fecha'])}) · {vel} · {p['ignicion']}"
                       + (f"  \n📍 {p['lugar']}" if p.get("lugar") else ""))
            st.code(p["liga"], language=None, wrap_lines=True)
            st.link_button("Abrir en Google Maps", p["liga"])


if "op" in T and _abierta("op"):
  with T["op"]:
    st.subheader("🚨 Levantar operativo")
    st.caption("Escoge el **ECO del tracto**: el reporte se llena solo con el catálogo, el plan de carga, ZAM y Omnitracs. "
               "Corrige lo que haga falta, escribe la **mercancía** y copia el texto para WhatsApp "
               "(botón 📋 en la esquina del recuadro).")
    eco_op = st.selectbox("ECONÓMICO (tracto)", bd.opciones_catalogo("unidades"), index=None,
                          placeholder="Escribe o elige el ECO", key="op_sel_eco")
    if not eco_op:
        st.session_state.pop("op_cargado", None)        # al volver a elegir, se llena de nuevo
        st.info("Elige un ECO para empezar.")
    else:
        if st.session_state.get("op_cargado") != eco_op or "op_tipo_unidad" not in st.session_state:
            _op_llenar(eco_op)          # ECO nuevo, o la página se refrescó a medias y el formulario quedó vacío
        info = st.session_state.get("op_info", {})
        if info.get("viaje"):
            st.success(f"📦 {info['viaje']}")
        else:
            st.warning("Esta unidad no tiene viaje activo ni asignado en el plan ni en ZAM: "
                       "origen, destino, operador y caja quedan para llenarse a mano.")
        tipo_ev = st.radio("TIPO DE EVENTO", operativo.TIPOS_EVENTO, horizontal=True, key="op_tipo_evento",
                           help="Cambia el título del reporte y queda registrado en el historial")
        b1, b2, _ = st.columns([1.3, 1.6, 3])
        b1.button("🔄 Llenar de nuevo", on_click=_op_llenar, args=(eco_op,), key="op_rellenar")
        b2.button("📍 Poner ubicación actual", on_click=_op_ubicacion_actual, key="op_ubic")

        izq, der = st.columns(2)
        mitad = (len(operativo.CAMPOS) - 1) // 2 + 1
        for i, (k, etiqueta) in enumerate(operativo.CAMPOS):
            if k == "ubicacion":
                continue
            (izq if i < mitad else der).text_input(etiqueta, key=f"op_{k}",
                                                   placeholder="Escribe la mercancía" if k == "mercancia" else None)
        st.text_area(operativo.ETIQUETA["ubicacion"], key="op_ubicacion", height=90)
        faltan = [operativo.ETIQUETA[k] for k in ("placa", "vin", "marca", "anio", "modelo", "telefono", "mercancia")
                  if not str(st.session_state.get(f"op_{k}", "")).strip()]
        if faltan:
            st.caption("⚠️ Sin dato: " + ", ".join(faltan)
                       + ". (VIN, marca, año y modelo se cargan en Catálogos › Vehículos; el teléfono en Operadores).")

        datos_op = _op_datos()
        texto_op = operativo.texto_whatsapp(datos_op, operativo.titulo_evento(tipo_ev))
        st.markdown("**📲 Texto para WhatsApp** (pasa el mouse por el recuadro y da clic en 📋 para copiar)")
        st.code(texto_op, language=None, wrap_lines=True)
        from urllib.parse import quote as _quote
        w1, w2, w3, _ = st.columns([1.6, 1.6, 1.8, 2])
        w1.link_button("📲 Abrir en WhatsApp", "https://wa.me/?text=" + _quote(texto_op))
        w2.download_button("⬇️ Descargar .txt", texto_op.encode("utf-8"),
                           file_name=f"reporte_{'_'.join(tipo_ev.lower().replace('ó', 'o').split())}_{eco_op}_"
                                     f"{datetime.now():%Y%m%d_%H%M}.txt", mime="text/plain")
        if w3.button("📝 Registrar operativo", type="primary", key="op_registrar",
                     help="Guarda este reporte en el historial y en la bitácora (quién y a qué hora)."):
            operativo.registrar(USR, datos_op, texto_op, tipo_ev)
            st.toast(f"{tipo_ev.capitalize()} · unidad {eco_op}: operativo registrado", icon="🚨")

        st.divider()
        st.markdown("#### 🗺️ Dónde está")
        panel_operativo(eco_op, info.get("remolque", ""))

    with st.expander("📜 Operativos registrados (últimos 30)"):
        hist = operativo.historial()
        if hist.empty:
            st.caption("Todavía no hay operativos registrados.")
        else:
            st.dataframe(hist.rename(columns=str.upper), hide_index=True)


@st.cache_data(ttl=300, show_spinner=False)
def _excel_catalogos(con_datos, version):
    return catalogos_excel.generar_plantilla(con_datos)


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

if "cat" in T and _abierta("cat"):
  with T["cat"]:
    st.subheader("Catálogos")
    st.caption("Se llenan una vez y ahorran mucho tecleo: aparecen como listas desplegables en el plan.")

    if perm["catalogos"] is None:            # JEFE OPS: sin cargas masivas (solo Vehículos y Operadores a mano)
        with st.expander("📥 Cargar catálogos desde Excel (plantilla o reporte de viajes)"):
            st.write("1. Descarga la plantilla (vacía, o con lo que ya tienes) · 2. Llénala o agrégale filas · "
                     "3. Súbela aquí. **Cargar nunca borra nada**: solo agrega lo nuevo y completa lo que falte.")
            c1, c2 = st.columns(2)
            c1.download_button("⬇️ Plantilla vacía", _excel_catalogos(False, 0),
                               file_name="plantilla_catalogos.xlsx", mime=XLSX)
            c2.download_button("⬇️ Catálogos actuales (respaldo)", _excel_catalogos(True, st.session_state.version),
                               file_name=f"catalogos_{date.today()}.xlsx", mime=XLSX)
            archivo = st.file_uploader("Sube tu Excel", type=["xlsx"])
            if archivo is not None and st.button("Cargar catálogos", type="primary"):
                try:
                    tipo_arch, resumen = catalogos_excel.cargar_catalogos(
                    archivo, proteger=None if (es_master or rol in PERFILES_DISPO) else PROTEGIDAS_DISPO)
                    partes = [f"{t}: {r['nuevos']} nuevos, {r['actualizados']} actualizados" for t, r in resumen.items()]
                    bd.bitacora(USR, "CATALOGO_EXCEL_CARGADO", tipo_arch, " · ".join(partes))
                    st.session_state.version += 1
                    st.session_state.mensaje = f"Archivo ({tipo_arch}) cargado ✅  " + " · ".join(partes)
                    st.rerun()
                except Exception as e:
                    st.error(f"No se pudo cargar: {e}")

        with st.expander("🔄 Poner al día el plan de carga desde el Excel de planes (todas las pestañas)"):
            st.write("Sube el libro de planes (PEPSICO DEDICADO, PEPSICO CELAYA, SPOT, PEPSICO, KN, COPPEL, LA COMER, DHL, RYC). "
                     "Cada renglón se empata con su viaje del e-PC por **pedido, CP / folio ZAM, # viaje** o **unidad + cita**: "
                     "si ya existe se actualiza, si no se agrega. Antes junta los viajes que estén repetidos en el e-PC. "
                     "Puedes subirlo las veces que quieras: no duplica.")
            libro = st.file_uploader("Libro de planes (.xlsx)", type=["xlsx"], key="libro_planes")
            if libro is not None:
                p1, p2, _ = st.columns([1.3, 1.6, 4])
                if p1.button("👀 Revisar sin guardar", key="plan_probar"):
                    libro.seek(0)
                    r = importar_plan.sincronizar(libro, aplicar=False)
                    st.info(f"Si lo aplicas: {r['duplicados']} copias repetidas se juntan · {r['nuevos']} viajes nuevos · "
                            f"{r['actualizados']} se actualizan · {r['sin_cambio']} ya están al día · "
                            f"{r['finalizados']} quedan ✅ · {r['cancelados']} quedan ❌")
                    st.dataframe(pd.DataFrame(r["detalle"], columns=["PESTAÑA", "RENGLÓN", "QUÉ PASA", "DETALLE"]),
                                 hide_index=True, height=300)
                if p2.button("✅ Poner al día el plan", type="primary", key="plan_aplicar"):
                    libro.seek(0)
                    r = importar_plan.sincronizar(libro, aplicar=True, quien=USR)
                    coherencia.ejecutar(forzar=True, quien=USR)
                    st.session_state.version += 1
                    st.session_state.mensaje = (f"Plan al día ✅  {r['nuevos']} nuevos · {r['actualizados']} actualizados · "
                                                f"{r['sin_cambio']} sin cambio · {r['duplicados']} copias repetidas juntadas")
                    st.rerun()

        with st.expander("🔗 Poner el plan de acuerdo con ZAM (reporte de viajes de ZAM en Excel)"):
            st.write("Sube el **reporte de viajes de ZAM** (Viaje, Estatus Viaje, Num. Guía, Unidad, Operador, Remitente, "
                     "Destinatario, Tipo Operación, Fecha Despacho...). Cada viaje se empata con el plan por **# VIAJE**, "
                     "**guía (CP)** o **unidad + fecha**: se llenan **solo los datos vacíos** (# viaje, operador, nómina, "
                     "remolque, flete, inicio de ruta...) y los viajes que el plan no tiene se **agregan**. Lo que ZAM ya "
                     "terminó pero no tiene horas de descarga va a 🔔 Por confirmar. No duplica.  \n"
                     "Solo se **agregan** los viajes que se monitorean: **cargados** de unidades de la **flota propia**. "
                     "Los vacíos (guía VC), las TT y las unidades fuera del Control de disponibilidad no se agregan "
                     "(sí cuentan en el panel 📅 Viajes por día).")
            rep_zam = st.file_uploader("Reporte de viajes ZAM (.xlsx)", type=["xlsx"], key="rep_zam")
            if rep_zam is not None:
                z1, z2, _ = st.columns([1.3, 1.8, 4])
                if z1.button("👀 Revisar sin guardar", key="zam_probar"):
                    rep_zam.seek(0)
                    try:
                        r = zam_excel.sincronizar(rep_zam, aplicar=False)
                        st.info(f"De {r['zam']} viajes ZAM: {r['por_viaje']} ya enlazados por # VIAJE · {r['por_guia']} por guía · "
                                f"{r['por_unidad']} por unidad y fecha · **{r['nuevos']} se agregan** "
                                f"(no se agregan {r['sin_agregar_vacios']} vacíos VC ni {r['sin_agregar_no_monitoreo']} de unidades "
                                "que no se monitorean: TT o fuera del Control de disponibilidad) · "
                                f"**{r['llenados']} viajes reciben datos que les faltaban** · {r['cerrados']} se cierran · "
                                f"{r['por_confirmar']} van a 🔔 Por confirmar")
                        if r["campos"]:
                            st.caption("Datos que se llenan: " + ", ".join(f"{c} ({n})" for c, n in
                                                                         sorted(r["campos"].items(), key=lambda x: -x[1])))
                    except ValueError as e:
                        st.error(str(e))
                if z2.button("✅ Poner de acuerdo con ZAM", type="primary", key="zam_aplicar"):
                    rep_zam.seek(0)
                    try:
                        r = zam_excel.sincronizar(rep_zam, aplicar=True, quien=USR)
                        coherencia.ejecutar(forzar=True, quien=USR)
                        st.session_state.version += 1
                        st.session_state.mensaje = (f"Plan de acuerdo con ZAM ✅  {r['nuevos']} agregados "
                                                    f"(sin {r['sin_agregar_vacios']} vacíos ni {r['sin_agregar_no_monitoreo']} no monitoreados) · "
                                                    f"{r['llenados']} completados · "
                                                    f"{r['cerrados']} cerrados · {r['por_confirmar']} por confirmar")
                        st.rerun()
                    except ValueError as e:
                        st.error(str(e))

    puede_dispo_cat = es_master or rol in PERFILES_DISPO

    def editor_catalogo(tabla, config=None):
        df_c = bd.leer_catalogo(tabla)
        if tabla == "operadores":
            df_c["regresa"] = pd.to_datetime(df_c["regresa"], errors="coerce").dt.date
        st.caption(f"{len(df_c)} registros. La lupa de la tabla sirve para buscar.")
        if perm["catalogos"] is not None and tabla not in perm["catalogos"]:
            st.caption("🔒 Solo consulta para tu perfil.")
            st.dataframe(df_c, hide_index=True, column_config=config or {})
            return
        protegidas = [] if puede_dispo_cat else PROTEGIDAS_DISPO.get(tabla, [])
        cfg_e = dict(config or {})
        for c in protegidas:                   # solo JEFE OPS / MASTER: se ven con 🔒
            v = cfg_e.get(c)
            titulo = (v.get("label") if isinstance(v, dict) else v) or c.upper()
            cfg_e[c] = st.column_config.Column(f"{titulo} 🔒", disabled=True,
                                               help="Lo cambia el JEFE OPS (Control de disponibilidad)")
        ed = st.data_editor(df_c, key=f"cat_{tabla}_{st.session_state.version}", num_rows="dynamic",
                            hide_index=True, column_config=cfg_e)
        if st.button("💾 Guardar", key=f"btn_{tabla}"):
            antes_n = len(df_c)
            if protegidas:                     # doble candado: lo protegido se queda como estaba
                llave = CATALOGOS[tabla][0]
                ant_p = df_c.set_index(df_c[llave].astype(str))
                ed = ed.copy()
                for c in protegidas:
                    ed[c] = ed[llave].astype(str).map(lambda k, c=c: ant_p[c].get(k) if k in ant_p.index else None)
            if tabla == "unidades" and not es_master:          # de TALLER solo saca Mantenimiento
                ant_sit = dict(zip(df_c["eco"].astype(str), df_c["situacion"].fillna("OPERANDO")))
                malos = [str(e) for e, sn in zip(ed["eco"].astype(str), ed["situacion"].fillna("OPERANDO"))
                         if ant_sit.get(e) == "TALLER" and sn != "TALLER"]
                if malos:
                    st.error("Estas unidades están en TALLER y solo Mantenimiento las libera: " + ", ".join(malos))
                    return
            bd.reemplazar_catalogo(tabla, ed)
            bd.bitacora(USR, "CATALOGO_GUARDADO", tabla, f"Registros antes: {antes_n} · después: {len(ed)}")
            st.session_state.version += 1
            st.session_state.mensaje = "Catálogo guardado ✅"
            st.rerun()

    sub = st.tabs(["🚚 Vehículos", "🛞 Remolques", "👷 Operadores", "🏢 Clientes",
                   "📍 Orígenes", "🏁 Destinos", "🏷️ Tipos de operación", "⏱️ Estadías", "🔄 Viajes abiertos ZAM"])
    with sub[0]:
        st.caption("Solo las unidades en SITUACIÓN = OPERANDO se pueden asignar a un viaje.")
        editor_catalogo("unidades", {
            "eco": "ECO",
            "operador": st.column_config.SelectboxColumn(
                "OPERADOR HABITUAL", options=bd.opciones_catalogo("operadores", "nombre")),
            "situacion": st.column_config.SelectboxColumn("SITUACIÓN", options=SITUACIONES,
                                                          help="La cambia el Admin de Flota, el Jefe Ops (o Mantenimiento: TALLER)"),
            "placas": "PLACAS", "vin": "VIN", "marca": "MARCA", "modelo": "MODELO", "anio": "AÑO"})
    with sub[1]:
        st.caption("Solo los remolques en SITUACIÓN = OPERANDO se pueden asignar a un viaje.")
        editor_catalogo("remolques", {"remolque": "REMOLQUE", "tipo": "TIPO", "placas": "PLACAS",
                                      "situacion": st.column_config.SelectboxColumn("SITUACIÓN", options=SITUACIONES,
                                                                                    disabled=not es_master), "vin": "VIN"})
    with sub[2]:
        st.caption("ESTATUS vacío o ACTIVO = puede trabajar. DESCANSO, VACACIONES, INCAPACIDAD... = **no se puede asignar** "
                   "hasta la fecha de **REGRESA** (ese día vuelve solo a ACTIVO; sin fecha queda bloqueado hasta que lo cambien).")
        editor_catalogo("operadores", {"nomina": "NÓMINA", "nombre": "NOMBRE", "telefono": "TELÉFONO",
                                       "estatus": st.column_config.SelectboxColumn("ESTATUS", options=ESTATUS_OPERADOR),
                                       "regresa": st.column_config.DateColumn("REGRESA", format="DD/MM/YYYY"),
                                       "comentario": "COMENTARIO"})
    with sub[3]:
        editor_catalogo("clientes", {"nombre": "CLIENTE", "rfc": "RFC"})
    with sub[4]:
        editor_catalogo("origenes", {"nombre": "ORIGEN", "direccion": "DIRECCIÓN", "link": "LINK"})
    with sub[5]:
        editor_catalogo("destinos", {"nombre": "DESTINO", "localidad": "LOCALIDAD",
                                     "direccion": "DIRECCIÓN", "link": "LINK"})
    with sub[6]:
        editor_catalogo("tipos_operacion", {
            "nombre": "TIPO OPERACIÓN",
            "cliente": st.column_config.SelectboxColumn("CLIENTE", options=bd.opciones_catalogo("clientes"))})
    with sub[7]:
        st.caption("Tiempo libre (en horas, por parada: carga y descarga) de cada cliente. Lo que pase de ese tiempo "
                   "se cuenta como ESTADÍA en el Plan del día. Un cliente que NO esté aquí, o con APLICA = NO, "
                   "aparece como N/A. El nombre se empata por palabras (GRUPO VIDA aplica a GRUPO INDUSTRIAL VIDA).")
        editor_catalogo("estadias", {
            "cliente": "CLIENTE",
            "aplica": st.column_config.SelectboxColumn("APLICA ESTADIA", options=["SI", "NO"]),
            "horas_libres": "TIEMPO LIBRE (H)"})
    with sub[8]:
        st.caption(f"Se actualiza solo cada {cfg.MINUTOS_ENTRE_SYNC_ZAM} minutos desde {cfg.ZAM_URL}. "
                   "Da de alta ECOs (como OPERANDO) y nóminas nuevas, guarda las placas del tracto y "
                   "marca como ACTIVOS a la unidad y al operador de cada viaje 'open'.")
        c1, c2 = st.columns([1, 3])
        if perm["zam"] and c1.button("🔄 Actualizar ahora", key="btn_zam"):
            try:
                with st.spinner("Consultando viajes abiertos en ZAM..."):
                    zam.actualizar_ahora()
                st.session_state.version += 1
                st.session_state.mensaje = "Catálogo actualizado desde ZAM ✅  " + (bd.leer_meta("zam_ultimo_resumen") or "")
                st.rerun()
            except Exception as e:
                st.error(f"No se pudo actualizar desde ZAM: {e}")
        c2.write(f"**{estado_zam()}** · {bd.leer_meta('zam_ultimo_resumen') or ''}")
        todos_zam = bd.leer_zam_todos()
        if not todos_zam.empty:
            conteo = todos_zam["status"].fillna("(vacío)").value_counts()
            st.caption("Estatus que trae la vista ZAM (para saber cuáles cuentan como finalizado/cancelado, ver configuracion.py): "
                       + " · ".join(f"{k}: {v}" for k, v in conteo.items()))
        z = bd.leer_zam()
        if z.empty:
            st.info("Todavía no hay viajes de ZAM guardados.")
        else:
            ops = bd.leer_catalogo("operadores")
            z = z.merge(ops[["nomina", "nombre"]], on="nomina", how="left")
            sin_nombre = int(z["nombre"].isna().sum())
            if sin_nombre:
                st.warning(f"{sin_nombre} nóminas de ZAM no tienen nombre en el catálogo de operadores. "
                           "Complétalo en la pestaña 👷 Operadores.")
            st.dataframe(z[["shipment_id", "eco", "placas", "nomina", "nombre", "origen_id", "salida_plan",
                            "destino_id", "llegada_plan"]].rename(columns={
                "shipment_id": "VIAJE ZAM", "eco": "ECO", "placas": "PLACAS", "nomina": "NÓMINA",
                "nombre": "OPERADOR", "origen_id": "ORIGEN (ID)", "salida_plan": "SALIDA PLANEADA",
                "destino_id": "DESTINO (ID)", "llegada_plan": "LLEGADA PLANEADA"}), hide_index=True)

# ================================================================== EXPORTAR
# ================================================================== DYR: devoluciones y rechazos (OPS y MASTER)
if "dyr" in T and _abierta("dyr"):
  with T["dyr"]:
    st.subheader("↩️ DYR · Devoluciones y rechazos")
    st.caption("OPS escribe el **FOLIO CLIENTE** y los datos de la devolución; ATC lo de **PEPLINK** y los **cargos**; lo **formulado** (ECO, remolque, operador, "
               "origen, destino, cita, salida de descarga, factura, CP y descarga real) lo trae solo el e-PC del Plan de carga. "
               "**Mesa de control** y **ESTATUS** solo el MASTER. Mientras la devolución no esté **CERRADA** y su **PEPLINK** siga "
               "abierto, la unidad y la caja **no se pueden asignar ni quedan disponibles** (con PEPLINK CERRADO quedan libres).")
    datos_dyr = dyr.leer()
    tot = len(datos_dyr)
    cuenta = datos_dyr["estatus"].fillna("").str.upper().value_counts()
    m = st.columns(4)
    m[0].metric("TOTALES", tot)
    for col, e in zip(m[1:], ["CERRADO", "PROCESO", "VALIDACION"]):
        n = int(cuenta.get(e, 0))
        col.metric(e.capitalize(), n, f"{n / tot:.0%}" if tot else None, delta_color="off")
    f1, f2 = st.columns([1, 2])
    filtro_dyr = f1.selectbox("Ver", ["Abiertas (sin liberar)", "Todas", "CERRADO", "PROCESO", "VALIDACION"], key="dyr_filtro")
    buscar_dyr = f2.text_input("Buscar (folio, ECO, caja, operador...)", key="dyr_buscar")
    vista_dyr = datos_dyr
    if filtro_dyr == "Abiertas (sin liberar)":
        vista_dyr = vista_dyr[vista_dyr["estatus"].fillna("").str.upper() != "CERRADO"]
    elif filtro_dyr != "Todas":
        vista_dyr = vista_dyr[vista_dyr["estatus"].fillna("").str.upper() == filtro_dyr]
    if buscar_dyr.strip():
        q = buscar_dyr.strip().upper()
        vista_dyr = vista_dyr[vista_dyr.astype(str).apply(lambda r: q in " ".join(r).upper(), axis=1)]
    puede_master = es_master
    cfg_dyr = {"id": None}
    for c, titulo, grupo in dyr.CAMPOS:
        marca = "" if grupo in dyr.CAPTURA else (" 🔒" if grupo == "MESA" else " ⚙️")
        bloq = not (puede_master or grupo in dyr.CAPTURA) or not (puede_master or perm["dyr_editar"])
        if c in dyr.FECHAS:
            cfg_dyr[c] = st.column_config.DatetimeColumn(titulo + marca, format="DD/MM/YY HH:mm", disabled=bloq)
        elif c == "motivo":
            cfg_dyr[c] = st.column_config.SelectboxColumn(titulo + marca, options=dyr.MOTIVOS, disabled=bloq)
        elif c == "estatus":
            cfg_dyr[c] = st.column_config.SelectboxColumn(titulo + marca, options=dyr.ESTATUS, disabled=bloq,
                                                          help="CERRADO = el MASTER libera la unidad y la caja")
        elif c == "estatus_peplink":
            cfg_dyr[c] = st.column_config.SelectboxColumn(titulo + marca, options=dyr.ESTATUS_PEPLINK, disabled=bloq)
        elif c == "estatus_entrega":
            cfg_dyr[c] = st.column_config.SelectboxColumn(titulo + marca, options=dyr.ESTATUS_ENTREGA, disabled=bloq)
        elif c == "entrada_patio":
            cfg_dyr[c] = st.column_config.SelectboxColumn(titulo + marca, options=["SI", "NO"], disabled=bloq)
        else:
            cfg_dyr[c] = st.column_config.TextColumn(titulo + marca, disabled=bloq)
    st.caption("⚙️ = formulado (lo llena el e-PC; solo MASTER lo corrige) · 🔒 = mesa de control (solo MASTER). "
               "Para agregar: escribe el FOLIO CLIENTE en la fila vacía del final.")
    dyr_lectura = not (puede_master or perm["dyr_editar"])
    if dyr_lectura:
        st.caption("🔒 Solo consulta para tu perfil.")
    ed_dyr = st.data_editor(vista_dyr, column_config=cfg_dyr, hide_index=True, num_rows="fixed" if dyr_lectura else "dynamic",
                            key=f"dyr_ed_{st.session_state.get('dyr_ver', 0)}_{filtro_dyr}_{buscar_dyr}", height=420,
                            disabled=dyr_lectura)
    if not dyr_lectura and st.button("💾 Guardar DYR", type="primary", key="dyr_guardar"):
        n, c, b, avisos_d = dyr.guardar(vista_dyr, ed_dyr, USR, puede_master)
        for a in avisos_d:
            st.warning(a)
        st.session_state.dyr_ver = st.session_state.get("dyr_ver", 0) + 1
        st.toast(f"DYR guardado: {n} nuevos · {c} cambiados · {b} borrados", icon="↩️")
        if not avisos_d:
            st.rerun()
    if puede_master:
        with st.expander("📥 Cargar el DYR PEPSICO desde Excel (solo MASTER)"):
            st.caption("Sirve el Excel DYR o el Plan de carga DEDICADO PEPSICO / SPOT del OneDrive (se lee su hoja DYR PEPSICO).")
            arch_dyr = st.file_uploader("Excel DYR", type=["xlsx", "xlsm"], key="dyr_excel")
            pisar_dyr = st.checkbox("Poner lo que diga el Excel en las devoluciones que ya existen", value=True, key="dyr_pisar",
                                    help="Si no, solo se llena lo que está vacío en el e-PC.")
            if arch_dyr is not None and st.button("Cargar DYR", key="dyr_cargar"):
                n, c = dyr.importar_excel(arch_dyr, USR, reemplazar=pisar_dyr)
                st.session_state.dyr_ver = st.session_state.get("dyr_ver", 0) + 1
                st.session_state.mensaje = f"DYR cargado ✅  {n} nuevos · {c} actualizados"
                st.rerun()

    # ---------------- ficha (como AG6:AH13 del Excel): solo se escribe el folio
    st.divider()
    st.markdown("#### 🧾 Ficha de devolución")
    st.caption("Escribe **únicamente el FOLIO CLIENTE** y se arma la ficha para tomar captura.")
    folios = [f for f in datos_dyr["folio_cliente"].dropna().astype(str).tolist() if f]
    folio_f = st.selectbox("FOLIO CLIENTE", list(reversed(folios)), index=None, placeholder="Escribe o elige el folio",
                           key="dyr_ficha_folio")
    if folio_f:
        filas_f = dyr.ficha(folio_f)
        if filas_f is None:
            st.error("NO ENCONTRADO")
        else:
            estilo.ficha(filas_f, "FOLIO CLIENTE", pagina=False)


# ================================================================== FLOTA (Admin de Flota) y MANTENIMIENTO
def panel_flota(perfil):
    """ADF: placas y situación (OPERANDO/CORRALÓN/SINIESTRO/INACTIVA) · MTTO: TALLER ↔ OPERANDO y mantenimientos."""
    vista_f = st.radio("Ver", ["🚚 Tractos", "🛞 Cajas"], horizontal=True, key=f"flota_vista_{perfil}",
                       label_visibility="collapsed")
    tipo_f = "UNIDAD" if vista_f.startswith("🚚") else "REMOLQUE"
    df_f = flota.tabla(tipo_f)
    if df_f.empty:
        st.info("No hay registros en el catálogo.")
        return
    sit = df_f["situacion"].fillna("OPERANDO").str.upper().value_counts()
    k = st.columns(5)
    k[0].metric("Total", len(df_f))
    for col, s in zip(k[1:], ["OPERANDO", "TALLER", "CORRALON", "INACTIVA"]):
        col.metric(s.capitalize(), int(sit.get(s, 0)))
    buscar_f = st.text_input("Buscar ECO / caja / placas / operador", key=f"flota_buscar_{perfil}_{tipo_f}")
    if buscar_f.strip():
        q = buscar_f.strip().upper()
        df_f = df_f[df_f.astype(str).apply(lambda r: q in " ".join(r).upper(), axis=1)]
    opciones = flota.SITUACIONES_MTTO if perfil == "MTTO" else flota.SITUACIONES_ADF if perfil == "ADF" else SITUACIONES
    cols = ["clave", "placas", "situacion", "hace", "lugar", "mapa", "ultimo_operador", "telefono", "ultimo_cliente",
            "ultima_asignacion", "mtto"]
    ed_f = st.data_editor(
        df_f[cols], hide_index=True, key=f"flota_ed_{perfil}_{tipo_f}_{st.session_state.get('flota_ver', 0)}", height=430,
        disabled=[c for c in cols if c not in ("placas", "situacion") or (c == "placas" and perfil == "MTTO")],
        column_config={
            "clave": st.column_config.TextColumn("ECO" if tipo_f == "UNIDAD" else "CAJA", width="small"),
            "placas": st.column_config.TextColumn("PLACAS" + (" ✏️" if perfil != "MTTO" else "")),
            "situacion": st.column_config.SelectboxColumn(
                "SITUACIÓN ✏️", options=list(dict.fromkeys(opciones + df_f["situacion"].dropna().tolist())),
                help=("Mantenimiento: TALLER → OPERANDO" if perfil == "MTTO" else
                      "OPERANDO (disponible), CORRALÓN, SINIESTRO o INACTIVA. TALLER lo libera Mantenimiento.")),
            "hace": "ACTUALIZÓ", "lugar": "UBICACIÓN",
            "mapa": st.column_config.LinkColumn("MAPA", display_text="🗺️ Ver", width="small"),
            "ultimo_operador": "ÚLTIMO OPERADOR", "telefono": "TELÉFONO", "ultimo_cliente": "ÚLTIMO CLIENTE",
            "ultima_asignacion": st.column_config.DatetimeColumn("ÚLTIMA ASIGNACIÓN", format="DD/MM/YY HH:mm"),
            "mtto": st.column_config.DateColumn("PRÓX. MANTENIMIENTO", format="DD/MM/YYYY")})
    if st.button("💾 Guardar cambios", type="primary", key=f"flota_guardar_{perfil}_{tipo_f}"):
        orig = df_f[cols].copy()
        cambios_f, errores_f = flota.guardar(orig, ed_f, tipo_f, perfil, USR)
        for e in errores_f:
            st.error(e)
        if cambios_f:
            st.session_state.flota_ver = st.session_state.get("flota_ver", 0) + 1
            st.toast(f"{len(cambios_f)} cambio(s) guardado(s)", icon="🚛")
            if not errores_f:
                st.rerun()
    pts = df_f.dropna(subset=["lat", "lon"])
    if len(pts):
        colores = {"OPERANDO": [34, 160, 80, 230], "TALLER": [245, 130, 32, 230], "CORRALON": [214, 40, 40, 230],
                   "SINIESTRO": [214, 40, 40, 230], "INACTIVA": [110, 120, 130, 220]}
        mp = pd.DataFrame({"alias": pts["clave"].astype(str), "latitud": pts["lat"], "longitud": pts["lon"],
                           "color": pts["situacion"].fillna("OPERANDO").str.upper().map(lambda s: colores.get(s, [0, 93, 180, 230])),
                           "tip": pts["clave"].astype(str) + "\n" + pts["situacion"].fillna("") + "\n" + pts["hace"]
                                  + "\n" + pts["ultimo_operador"].fillna("") + "\n" + pts["ultimo_cliente"].fillna("")})
        st.caption("🗺️ 🟢 operando · 🟠 taller · 🔴 corralón/siniestro · ⚫ inactiva")
        dibujar_mapa(mp, st.checkbox("Mostrar ECO en el mapa", value=True, key=f"flota_alias_{perfil}_{tipo_f}"))


if "flota" in T and _abierta("flota"):
  with T["flota"]:
    st.subheader("🚛 Flota · Admin de Flota")
    st.caption("Dónde está cada tracto y caja, hace cuánto actualiza, su último operador (con teléfono) y su último cliente. "
               "Aquí se cambian **placas** y la **situación**: OPERANDO (disponible), CORRALÓN, SINIESTRO o INACTIVA.")
    panel_flota("ADF" if not es_master or rol == "ADF" else "MASTER")

if "mtto" in T and _abierta("mtto"):
  with T["mtto"]:
    st.subheader("🔧 Mantenimiento")
    st.caption("Pasa unidades y cajas de **TALLER a OPERANDO** y programa mantenimientos. Cuando OPS asigne una unidad o "
               "caja con mantenimiento próximo, el e-PC le avisa antes de guardar.")
    panel_flota("MTTO")
    st.divider()
    st.markdown("#### 📅 Mantenimientos programados")
    with st.form("mtto_nuevo", clear_on_submit=True):
        c1, c2, c3 = st.columns([1, 1.2, 1])
        tipo_m = c1.selectbox("Tipo", ["UNIDAD", "REMOLQUE"], format_func=lambda x: "Tracto" if x == "UNIDAD" else "Caja")
        claves_m = bd.opciones_catalogo("unidades") + bd.opciones_catalogo("remolques")
        clave_m = c2.selectbox("ECO / caja", claves_m, index=None, placeholder="Escribe o elige")
        fecha_m = c3.date_input("Fecha", value=date.today() + timedelta(days=7), format="DD/MM/YYYY")
        notas_m = st.text_input("Notas (servicio, taller...)")
        if st.form_submit_button("📅 Programar mantenimiento", type="primary"):
            if not clave_m:
                st.error("Elige el ECO o la caja.")
            else:
                tipo_real = "REMOLQUE" if clave_m in bd.opciones_catalogo("remolques") and clave_m not in bd.opciones_catalogo("unidades") else tipo_m
                mantenimiento.programar(tipo_real, clave_m, fecha_m, notas_m, USR)
                st.toast(f"Mantenimiento de {clave_m} programado para {fecha_m:%d/%m/%Y}", icon="📅")
    pend_m = mantenimiento.leer(solo_pendientes=True)
    if pend_m.empty:
        st.caption("No hay mantenimientos pendientes.")
    else:
        hoy_ts = pd.Timestamp(date.today())
        vm = pd.DataFrame({"HECHO": [False] * len(pend_m), "#": pend_m["id"], "TIPO": pend_m["tipo"].map({"UNIDAD": "Tracto", "REMOLQUE": "Caja"}),
                           "ECO / CAJA": pend_m["clave"], "FECHA": pend_m["fecha"].dt.date, "NOTAS": pend_m["notas"].fillna(""),
                           "CUÁNDO": pend_m["fecha"].map(lambda f: "⚠️ vencido" if f < hoy_ts else
                                                         ("🟠 esta semana" if f <= hoy_ts + pd.Timedelta(days=7) else ""))})
        ed_m = st.data_editor(vm, hide_index=True, key=f"mtto_ed_{st.session_state.get('mtto_ver', 0)}",
                              disabled=[c for c in vm.columns if c != "HECHO"],
                              column_config={"HECHO": st.column_config.CheckboxColumn("✅ REALIZADO",
                                                                                      help="Marca y guarda: ya no saldrá la alerta"),
                                             "FECHA": st.column_config.DateColumn(format="DD/MM/YYYY")})
        hechos = ed_m[ed_m["HECHO"]]
        if st.button(f"✅ Marcar realizado ({len(hechos)})", disabled=hechos.empty, key="mtto_realizado"):
            for mid in hechos["#"]:
                mantenimiento.realizado(int(mid), USR)
            st.session_state.mtto_ver = st.session_state.get("mtto_ver", 0) + 1
            st.rerun()


if "exp" in T and _abierta("exp"):
  with T["exp"]:
    st.subheader("Exportar plan de carga")
    opciones_exp = ["Día elegido", "Mes del día elegido", f"Año completo {dia.year}", "Todo lo que hay", "Otras fechas"]
    periodo_exp = st.radio("¿Qué quieres exportar?", opciones_exp, horizontal=True, key="exp_periodo",
                           help="Solo cambia lo que se exporta aquí; no cambia la vista del Plan del día.")
    if periodo_exp == opciones_exp[0]:
        rango = (dia, dia)
    elif periodo_exp == opciones_exp[1]:
        rango = rango_periodo(dia, PERIODOS[3])
    elif periodo_exp == opciones_exp[2]:
        rango = (date(dia.year, 1, 1), date(dia.year, 12, 31))
    elif periodo_exp == opciones_exp[3]:
        rango = (date(2000, 1, 1), date(2100, 12, 31))
    else:
        rango = st.date_input("¿Qué días quieres?", value=(dia.replace(day=1), dia), format="DD/MM/YYYY",
                              min_value=date(2020, 1, 1), max_value=date(dia.year + 1, 12, 31))
    if isinstance(rango, (tuple, list)) and len(rango) == 2:
        desde, hasta = rango
        todos_v = calculos.todos_calculados()           # ya calculado y compartido: un año entero sale al instante
        f_v = todos_v["fecha_plan"].fillna("").astype(str)
        datos = todos_v[(f_v >= str(desde)) & (f_v <= str(hasta))]
        datos = datos.sort_values(["fecha_plan", "id"]).reset_index(drop=True)
        # ---- de quien: todos, por operacion (tipo de operacion) o por cliente
        g1, g2 = st.columns([1.6, 3])
        por_exp = g1.radio("¿De quién?", ["Todos", "Por operación", "Por cliente"], horizontal=True, key="exp_por",
                           help="Elige una o varias operaciones / clientes. Vacío = todos.")
        campo_exp = {"Por operación": "tipo_operacion", "Por cliente": "cliente"}.get(por_exp)
        sel_exp = []
        if campo_exp:
            valores_exp = datos[campo_exp].fillna("").astype(str).str.strip()
            opciones_g = sorted(v for v in valores_exp.unique() if v)
            sel_exp = g2.multiselect("Operaciones" if campo_exp == "tipo_operacion" else "Clientes", opciones_g,
                                     key=f"exp_sel_{campo_exp}", placeholder="Todas" if campo_exp == "tipo_operacion" else "Todos")
            if sel_exp:
                datos = datos[valores_exp.isin(sel_exp)].reset_index(drop=True)
        if periodo_exp == opciones_exp[3] and len(datos):
            desde, hasta = pd.Timestamp(datos["fecha_plan"].min()).date(), pd.Timestamp(datos["fecha_plan"].max()).date()
        claves = [c.clave for c in COLUMNAS]
        elegidas = st.multiselect("Columnas", claves, default=claves,
                                  format_func=lambda k: {"finalizado": "FINALIZADO ✅", "cancelado": "CANCELADO ❌"}.get(k, TITULO_POR_CLAVE[k]))
        salida = datos[["fecha_plan"] + elegidas].copy()
        for k in elegidas:
            if TIPO_POR_CLAVE[k] == "fecha":
                salida[k] = salida[k].dt.strftime("%Y-%m-%d %H:%M")
        for k in elegidas:
            if TIPO_POR_CLAVE[k] == "check":
                salida[k] = salida[k].map({True: "SI", False: "NO"})
        salida = salida.rename(columns={**TITULO_POR_CLAVE, "fecha_plan": "DÍA PLAN",
                                        "finalizado": "FINALIZADO", "cancelado": "CANCELADO"})
        quien_exp = ", ".join(sel_exp) if sel_exp else ("todas las operaciones" if campo_exp == "tipo_operacion"
                                                         else "todos los clientes")
        st.write(f"{len(salida)} viajes entre {desde:%d/%m/%Y} y {hasta:%d/%m/%Y}" + (f" · {quien_exp}" if campo_exp else ""))
        por_hoja = bool(campo_exp) and st.checkbox(
            "Una pestaña por " + ("operación" if campo_exp == "tipo_operacion" else "cliente") + " en el Excel",
            value=True, key="exp_por_hoja")
        sufijo = ""
        if campo_exp and sel_exp:
            sufijo = "_" + re.sub(r"[^A-Za-z0-9]+", "_", "_".join(sel_exp))[:40].strip("_")
        st.dataframe(salida.head(500), hide_index=True)
        if len(salida) > 500:
            st.caption(f"Aquí solo se muestran los primeros 500; el archivo trae los {len(salida)}.")
        e1, e2, _ = st.columns([1.3, 1.3, 3])
        grupo_exp = datos[campo_exp].fillna("").astype(str).str.strip().replace("", "(SIN DATO)") if campo_exp else None
        e1.download_button(
            "⬇️ Descargar Excel",
            (lambda s_=salida, g_=grupo_exp: tablas_a_excel({k: s_[g_ == k] for k in sorted(g_.unique())}))
            if por_hoja else (lambda s_=salida: tabla_a_excel(s_, "Plan de carga")),
            type="primary", file_name=f"plan_carga_{desde}_a_{hasta}{sufijo}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            on_click=bd.bitacora, args=(USR, "EXPORTAR_EXCEL", f"{desde} a {hasta}" + (f" · {quien_exp}" if campo_exp else ""),
                                        f"{len(salida)} viajes"),
        )
        e2.download_button(
            "⬇️ Descargar CSV", lambda: salida.to_csv(index=False).encode("utf-8-sig"),
            file_name=f"plan_carga_{desde}_a_{hasta}{sufijo}.csv", mime="text/csv",
            on_click=bd.bitacora, args=(USR, "EXPORTAR_CSV", f"{desde} a {hasta}" + (f" · {quien_exp}" if campo_exp else ""),
                                        f"{len(salida)} viajes"),
        )
    else:
        st.info("Elige la fecha final del rango.")

    if es_master or rol in ("SUPER TC", "TC"):
        st.divider()
        st.subheader("⬇️ Descargar monitoreo")
        st.caption("Un archivo de Excel con una pestaña por hoja de cliente, con las mismas columnas que en 📍 Monitoreo "
                   "y la última posición de Omnitracs.")
        hojas_d = [vm.TODA] + list(vm.VISTAS) + [vm.SIN_CLIENTE]
        sel_h = st.multiselect("Hojas", hojas_d, default=[vm.TODA], key="exp_mon_hojas")
        if st.button("📄 Preparar archivo", key="exp_mon_preparar", disabled=not sel_h):
            if bd.leer_posiciones().empty:
                st.warning("Todavía no hay posiciones de Omnitracs guardadas.")
            else:
                import io
                buf = io.BytesIO()
                with pd.ExcelWriter(buf) as xw:
                    for h in sel_h:
                        vm.para_excel(armar_monitoreo(dia, h), h).to_excel(
                            xw, index=False, sheet_name=h.replace("/", "-").replace("🚚 ", "")[:31])
                st.session_state.exp_mon = (buf.getvalue(), f"monitoreo_{datetime.now():%Y%m%d_%H%M}.xlsx")
        if st.session_state.get("exp_mon"):
            datos_x, nombre_x = st.session_state.exp_mon
            st.download_button("⬇️ Descargar monitoreo (Excel)", datos_x, file_name=nombre_x, type="primary",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                               on_click=bd.bitacora, args=(USR, "DESCARGA_MONITOREO", nombre_x, ", ".join(sel_h)))

# ================================================================== DISPONIBILIDAD (Ops manda: OPS, JEFE OPS, MASTER)
if "dispo" in T and _abierta("dispo"):
  with T["dispo"]:
    st.subheader("🟢 Control de disponibilidad de la flota")
    puede_dispo = es_master or perm["dispo_editar"]
    puede_circ = es_master or rol == "JEFE OPS"
    st.caption("**Ops manda.** El **ESTATUS** que pone Ops (EN SERVICIO, PROGRAMADA, DISPONIBLE, TALLER...) es el que ve ATC. "
               "El e-PC junta **plan + torre + ZAM** y si no cuadra con lo de Ops lo marca 🔴 **REVISAR** (no lo cambia). "
               "Elige la **hoja** como en el Excel: se ven sus columnas.")
    try:
        datos_d = disponibilidad.tabla()
    except Exception as e:
        st.error(f"No se pudo armar la disponibilidad: {e}")
        datos_d = pd.DataFrame()
    if not datos_d.empty:
        panel_venta(datos_d)
        hojas_d = list(disponibilidad.HOJAS) + ["(fuera del Control)"]
        hoja_sel = st.pills("Hoja", hojas_d, default="GRAL ER", key="dispo_hoja") or "GRAL ER"
        if hoja_sel == "GRAL ER":
            vista_d = datos_d[datos_d["hoja"].notna()]
        elif hoja_sel == "(fuera del Control)":
            vista_d = datos_d[datos_d["hoja"].isna()]
        else:
            vista_d = datos_d[datos_d["hoja"] == hoja_sel]
        d2, d3, d4 = st.columns([2.2, 1.8, 2])
        circs = ["(Todos)"] + sorted({str(x) for x in vista_d["circuito"].dropna() if str(x).strip()})
        f_ci = d2.selectbox("Circuito", circs, key=f"dispo_circ_{hoja_sel}")
        f_ve = d3.selectbox("Venta / alerta", ["(Todas)"] + [v for v in eu.ORDEN_VENTA if v in set(vista_d["venta"])],
                            key="dispo_venta")
        f_bu = d4.text_input("Buscar (ECO, operador, caja...)", key="dispo_buscar")
        if f_ci != "(Todos)":
            vista_d = vista_d[vista_d["circuito"] == f_ci]
        if f_ve != "(Todas)":
            vista_d = vista_d[vista_d["venta"] == f_ve]
        if f_bu.strip():
            q_ = f_bu.strip().upper()
            vista_d = vista_d[vista_d.astype(str).apply(lambda r: q_ in " ".join(r).upper(), axis=1)]
        cols_d = (["venta", "alerta"] + disponibilidad.columnas_de_hoja(hoja_sel if hoja_sel in disponibilidad.HOJAS else "GRAL ER")
                  + ["estatus", "etapa", "sale", "ve_epc", "zam_ultimo", "modificado_por"])
        if not (vista_d["alerta"] != "").any():
            cols_d.remove("alerta")
        if not (vista_d["sale"] != "").any():
            cols_d.remove("sale")
        vista_d = vista_d.reset_index(drop=True)
        st.caption(f"{len(vista_d)} unidades · hoja **{hoja_sel}**" +
                   (" · ✏️ = lo capturas tú · 🔒 = lo calcula el e-PC" if puede_dispo else " · 🔒 solo consulta (lo captura Ops)"))
        ver_d = st.session_state.get("dispo_ver", 0)
        ed_d = st.data_editor(vista_d[cols_d], column_config=_cfg_dispo(puede_dispo, hoja_sel), hide_index=True,
                              num_rows="fixed", height=520, disabled=not puede_dispo,
                              key=f"dispo_ed_{ver_d}_{hoja_sel}_{f_ci}_{f_ve}_{f_bu}")
        g1, g2, g3, _ = st.columns([1.4, 1.5, 1.6, 2.5])
        if puede_dispo and g1.button("💾 Guardar disponibilidad", type="primary", key="dispo_guardar"):
            camb_d, err_d = disponibilidad.guardar(vista_d, ed_d, USR, "MASTER" if es_master else rol)
            for e_ in err_d:
                st.error(e_)
            if camb_d:
                st.session_state.dispo_ver = ver_d + 1
                st.toast(f"Disponibilidad guardada: {len(camb_d)} cambios", icon="🟢")
            if not err_d:
                st.rerun()
        if g2.button("🔄 Ver lo último", key="dispo_refrescar", help="Trae lo que otros guardaron mientras tanto"):
            st.session_state.dispo_ver = ver_d + 1
            st.rerun()
        g3.download_button("⬇️ Descargar en Excel", tabla_a_excel(vista_d[cols_d].rename(columns=TIT_VENTA)),
                           file_name=f"disponibilidad_{hoja_sel}_{date.today()}.xlsx", mime=XLSX, key="dispo_xlsx")

        alertas_d = datos_d[(datos_d["alerta"] != "") & datos_d["hoja"].notna()]
        with st.expander(f"🔴 Para revisar: Ops vs plan / torre / ZAM ({len(alertas_d)})", expanded=False):
            st.caption("No cuadra lo que dice Ops con lo que ve el e-PC. Corrige el ESTATUS (si Ops está mal) o cierra el viaje "
                       "en el plan / ZAM (si el viaje ya terminó).")
            st.dataframe(alertas_d[["eco", "circuito", "estatus", "alerta", "zam_ultimo", "jefe"]].rename(
                columns={"eco": "ECO", "circuito": "CIRCUITO", "estatus": "ESTATUS OPS", "alerta": "QUÉ NO CUADRA",
                         "zam_ultimo": "ÚLTIMO VIAJE ZAM", "jefe": "JEFE"}), hide_index=True, use_container_width=True)
        with st.expander("🧹 Viajes viejos sin cerrar (plan y ZAM)", expanded=False):
            try:
                ctx_v = reglas.Contexto()
                vp = eu.viejos_del_plan(ctx_v.abiertos)
                st.caption(f"**Plan:** {len(vp)} viajes abiertos sin ninguna hora nueva en {eu.DIAS_PLAN_VIEJO} días "
                           "(no ocupan la unidad; márcalos ✅ o ❌ en el Plan).")
                if len(vp):
                    st.dataframe(vp[["id", "fecha_plan", "eco", "cliente", "origen", "destino", "ultimo_movimiento"]].rename(
                        columns={"id": "VIAJE #", "fecha_plan": "DÍA", "eco": "ECO", "cliente": "CLIENTE", "origen": "ORIGEN",
                                 "destino": "DESTINO", "ultimo_movimiento": "ÚLTIMO MOVIMIENTO"}),
                        hide_index=True, use_container_width=True)
                pz = eu.por_cerrar_en_zam()
                st.caption(f"**ZAM:** {len(pz)} viajes abiertos hace más de {eu.DIAS_ZAM_POR_CERRAR} días (casi seguro ya "
                           "terminaron): ciérralos en ZAM. El e-PC solo toma el viaje más reciente de cada unidad.")
                if len(pz):
                    st.dataframe(pz, hide_index=True, use_container_width=True)
            except Exception as e:
                st.warning(f"No se pudo armar la lista: {e}")

    if puede_circ:
        with st.expander("➕ Nuevo circuito (solo JEFE OPS)"):
            st.caption("Antes de dar de alta, busca en la lista de CIRCUITO: **solo si no existe**.")
            n1, n2, n3 = st.columns([2.4, 1.4, 1.4])
            nom_c = n1.text_input("Nombre del circuito", placeholder="ej. COPPEL SEC SEN DEDICADO", key="circ_nombre")
            hoja_c = n2.selectbox("Hoja del Excel", list(disponibilidad.HOJAS)[1:], key="circ_hoja",
                                  index=list(disponibilidad.HOJAS)[1:].index(disponibilidad.hoja_de_circuito(nom_c))
                                  if nom_c else 0)
            jefes = list(dict.fromkeys(getattr(cfg, "JEFES_OPS", []) + ([USR.get("nombre", "").upper()] if rol == "JEFE OPS" else [])))
            jefe_c = n3.selectbox("Jefe de Ops", [j for j in jefes if j], key="circ_jefe")
            if st.button("➕ Dar de alta", key="circ_alta"):
                ok_c, msg_c = disponibilidad.alta_circuito(nom_c, hoja_c, jefe_c, USR)
                (st.success if ok_c else st.error)(msg_c)
                if ok_c:
                    st.session_state.dispo_ver = st.session_state.get("dispo_ver", 0) + 1
            st.dataframe(disponibilidad.circuitos().rename(columns={"nombre": "CIRCUITO", "hoja": "HOJA", "jefe": "JEFE",
                                                                   "activo": "ACTIVO"}),
                         hide_index=True, use_container_width=True, height=240)

    if puede_dispo:
        with st.expander("📥 Cargar el Excel CONTROL DE DISPONIBILIDAD (hoja GRAL ER)"):
            st.caption("Carga operación, circuito, operador titular, remolques y comentarios de cada ECO, el estatus del operador "
                       "(si el comentario dice 'REGRESA 1 DE DICIEMBRE' se toma como fecha de regreso) y la situación de la "
                       "unidad (TALLER, SINIESTRO, SEGURIDAD... solo si en el e-PC está OPERANDO). EN SERVICIO / DISPONIBLE no se "
                       "cargan: los calcula el e-PC.")
            arch_d = st.file_uploader("Excel de disponibilidad", type=["xlsx"], key="dispo_excel")
            if arch_d is not None:
                b1, b2, _ = st.columns([1.3, 1.5, 4])
                if b1.button("👀 Revisar sin guardar", key="dispo_probar"):
                    arch_d.seek(0)
                    r_ = disponibilidad.importar_excel(arch_d, USR, aplicar=False)
                    st.info(f"{r_['renglones']} unidades se cargarían · {len(r_['avisos'])} avisos")
                    for a_ in r_["avisos"]:
                        st.warning(a_)
                if b2.button("✅ Cargar disponibilidad", type="primary", key="dispo_cargar"):
                    arch_d.seek(0)
                    r_ = disponibilidad.importar_excel(arch_d, USR)
                    st.session_state.dispo_ver = st.session_state.get("dispo_ver", 0) + 1
                    st.session_state.mensaje = (f"Disponibilidad cargada ✅  {r_['unidades']} unidades · {r_['operadores']} "
                                                f"operadores ({r_['ausencias']} ausentes) · {r_['situaciones']} situaciones · "
                                                f"{len(r_['avisos'])} avisos")
                    st.session_state.dispo_avisos = r_["avisos"]
                    st.rerun()
            for a_ in st.session_state.get("dispo_avisos", []):
                st.warning(a_)

# ================================================================== USUARIOS OPS (JEFE OPS)
if "usr" in T and _abierta("usr"):
  with T["usr"]:
    puede_crear = bd.perfiles_que_crea(USR["perfil"])
    st.subheader("👥 Crear usuarios")
    st.caption(f"Como **{USR['perfil']}** puedes dar de alta usuarios con perfil **{' o '.join(puede_crear)}**. "
               "Para cambiar contraseñas o desactivar usuarios habla con un MASTER.")
    nv = st.session_state.get("usr_ver", 0)
    with st.form(f"form_usuario_{nv}"):
        u1, u2 = st.columns(2)
        o_user = u1.text_input("USUARIO", help="De 3 a 20 letras o números, sin espacios. Ej: JPEREZ")
        o_nombre = u2.text_input("NOMBRE")
        u3, u4 = st.columns(2)
        o_pwd = u3.text_input("CONTRASEÑA", type="password", help="Mínimo 8 caracteres.")
        o_perfil = u4.selectbox("PERFIL", puede_crear)
        if st.form_submit_button("➕ Crear usuario", type="primary"):
            ok_, msg_ = bd.crear_usuario(USR, o_user, o_nombre, o_pwd, o_perfil)
            if ok_:
                st.session_state.usr_ver = nv + 1
                st.session_state.mensaje = msg_
                st.rerun()
            st.error(msg_)
    lista_u = bd.listar_usuarios()
    lista_u = lista_u[lista_u["perfil"].isin(puede_crear)]
    st.dataframe(lista_u[["usuario", "nombre", "perfil", "activo", "creado", "creado_por", "ultimo_acceso"]]
                 .rename(columns=str.upper), hide_index=True)

# ================================================================== USUARIOS Y BITÁCORA (solo MASTER)
if "seg" in T and _abierta("seg") and es_master:        # doble candado: la pestaña solo existe para MASTER y se revisa otra vez aquí
  with T["seg"]:
    st.subheader("Usuarios y bitácora")
    sub_u, sub_b, sub_r = st.tabs(["👥 Usuarios", "🧾 Bitácora (quién hizo qué)", "💾 Respaldos"])
    with sub_u, st.expander("📥 Carga masiva de usuarios desde Excel (catálogo de usuarios)"):
            st.caption("Da de alta o actualiza muchos usuarios a la vez desde Excel. Columnas: USUARIO · NOMBRE · PERFIL · "
                       "CONTRASEÑA · ACTIVO. Un usuario que ya existe solo cambia su contraseña si escribes una nueva. "
                       "Los usuarios MASTER no se tocan.")
            m1, m2, _ = st.columns([1.3, 2, 3])
            m1.download_button("⬇️ Plantilla vacía", usuarios_excel.plantilla(False), file_name="plantilla_usuarios.xlsx",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            m2.download_button("⬇️ Usuarios actuales (sin contraseñas)", usuarios_excel.plantilla(True),
                               file_name=f"usuarios_{date.today()}.xlsx",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            arch_u = st.file_uploader("Sube el Excel de usuarios", type=["xlsx"], key="usuarios_excel")
            if arch_u is not None:
                try:
                    df_u = usuarios_excel.leer(arch_u)
                    det = usuarios_excel.revisar(df_u)
                    st.dataframe(pd.DataFrame([d[:4] for d in det], columns=["FILA", "USUARIO", "QUÉ PASA", "DETALLE"]),
                                 hide_index=True)
                    n_ok = sum(1 for d in det if d[4] is not None and not d[2].startswith("="))
                    n_mal = sum(1 for d in det if d[4] is None)
                    if n_mal:
                        st.warning(f"{n_mal} fila(s) no se van a cargar (ver ❌). Corrígelas en el Excel y vuelve a subirlo, "
                                   "o carga solo las correctas.")
                    if st.button(f"✅ Cargar {n_ok} usuario(s)", type="primary", disabled=n_ok == 0, key="usuarios_cargar"):
                        nuevos, act, err, _ = usuarios_excel.cargar(df_u, USR)
                        st.session_state.mensaje = (f"Usuarios cargados ✅  Nuevos: {nuevos} · Actualizados: {act}"
                                                    + (f" · Con error (no se cargaron): {err}" if err else "")
                                                    + ". Borra el Excel: tiene contraseñas.")
                        st.rerun()
                except Exception as e:
                    st.error(f"No se pudo leer el archivo: {e}")

    with sub_r:
        st.caption(f"Respaldo automático una vez al día, de madrugada ({getattr(cfg, 'RESPALDO_HORA_INICIO', 2)}:00 a "
                   f"{getattr(cfg, 'RESPALDO_HORA_FIN', 5)}:00, hora del centro de México), cuando nadie usa el e-PC. "
                   f"Se guardan máximo {respaldos.dias()} días; los más viejos se borran solos. "
                   + ("Se guardan en la base de internet, así que no se pierden si la página se reinicia."
                      if nube.activa() else "Este e-PC usa su base local: los respaldos se guardan en la carpeta "
                      "respaldos de esta computadora (conviene copiarlos a otro lugar de vez en cuando)."))
        st.info("🔔 Antes de modificar el e-PC (cambios en GitHub), haz un respaldo con el botón de abajo.")
        if st.button("💾 Hacer respaldo ahora", type="primary", key="resp_ahora"):
            with st.spinner("Haciendo respaldo..."):
                st.session_state.mensaje = respaldos.hacer("MANUAL", USR)
            st.rerun()
        lista_r = respaldos.listar()
        if not lista_r:
            st.info("Todavía no hay respaldos.")
        else:
            st.dataframe(pd.DataFrame(lista_r).rename(columns={"fecha": "FECHA", "motivo": "MOTIVO", "quien": "QUIÉN",
                                                               "viajes": "VIAJES", "kb": "TAMAÑO (KB)", "donde": "DÓNDE"}),
                         hide_index=True, height=260)
            etiquetas_r = {i: f"{r['fecha']} · {r['motivo'] or ''} · {r['donde']}" for i, r in enumerate(lista_r)}
            elegido_r = st.selectbox("Respaldo", list(etiquetas_r), format_func=etiquetas_r.get, key="resp_sel")
            r1, r2 = st.columns(2)
            if r1.button("⬇️ Preparar descarga", key="resp_desc"):
                st.session_state.resp_bytes = (elegido_r, respaldos.descargar(lista_r[elegido_r]))
            if st.session_state.get("resp_bytes", (None,))[0] == elegido_r:
                r1.download_button("💾 Descargar archivo .db", st.session_state.resp_bytes[1],
                                   file_name=f"tms_respaldo_{lista_r[elegido_r]['fecha'][:16].replace(' ', '_').replace(':', '')}.db")
            confirmar = r2.text_input("Para restaurar escribe RESTAURAR", key="resp_conf",
                                      help="Regresa TODO el e-PC (plan, catálogos, usuarios, estatus) a como estaba en ese "
                                           "respaldo. Antes se hace un respaldo de cómo está ahora, por si acaso.")
            if r2.button("↩️ Restaurar este respaldo", disabled=confirmar.strip().upper() != "RESTAURAR", key="resp_rest"):
                with st.spinner("Restaurando..."):
                    respaldos.restaurar(lista_r[elegido_r], USR)
                st.session_state.version += 1
                st.session_state.mensaje = f"e-PC restaurado al respaldo del {lista_r[elegido_r]['fecha']} ✅"
                st.rerun()
    with sub_u:
        st.markdown("**Crear usuario nuevo**")
        st.caption("Perfiles: **ATC** captura pedidos · **OPS** asigna unidad y operador · **TC** registra tiempos y estatus · "
                   "**TODOS** solo consulta · **JEFE OPS** captura la disponibilidad de la flota y crea usuarios OPS.")
        nu = st.session_state.get("usr_ver", 0)
        with st.form(f"form_usuario_{nu}"):
            c1, c2 = st.columns(2)
            f_user = c1.text_input("USUARIO", help="De 3 a 20 letras o números, sin espacios. Ej: JPEREZ")
            f_nombre = c2.text_input("NOMBRE")
            c3, c4 = st.columns(2)
            f_pwd = c3.text_input("CONTRASEÑA", type="password", help="Mínimo 8 caracteres.")
            f_perfil = c4.selectbox("PERFIL", bd.PERFILES_CREABLES)
            crear = st.form_submit_button("➕ Crear usuario", type="primary")
        if crear:
            ok, msg = bd.crear_usuario(USR, f_user, f_nombre, f_pwd, f_perfil)
            if ok:
                st.session_state.usr_ver = nu + 1
                st.session_state.mensaje = msg + " Entrégale su usuario y contraseña."
                st.rerun()
            st.error(msg)

        st.markdown("**Usuarios registrados**")
        usuarios = bd.listar_usuarios()
        vista_u = usuarios.assign(activo=usuarios["activo"].map({1: "✅ Activo", 0: "⛔ Desactivado"})).rename(columns={
            "usuario": "USUARIO", "nombre": "NOMBRE", "perfil": "PERFIL", "activo": "ESTADO", "creado": "CREADO",
            "creado_por": "CREADO POR", "ultimo_acceso": "ÚLTIMO ACCESO"})
        st.dataframe(vista_u, hide_index=True)

        normales = usuarios[usuarios["perfil"] != "MASTER"]
        if not normales.empty:
            with st.expander("Desactivar / activar usuario o restablecer su contraseña"):
                elegido = st.selectbox("Usuario", normales["usuario"].tolist(),
                                       format_func=lambda u: f"{u} · {normales.set_index('usuario').loc[u, 'nombre']}")
                esta_activo = bool(normales.set_index("usuario").loc[elegido, "activo"])
                b1, b2 = st.columns(2)
                if b1.button("⛔ Desactivar" if esta_activo else "✅ Activar", key="usr_toggle"):
                    ok, msg = bd.cambiar_usuario(USR, elegido, activo=not esta_activo)
                    st.session_state.mensaje = f"{elegido}: {'desactivado' if esta_activo else 'activado'}"
                    st.rerun()
                nueva = b2.text_input("Nueva contraseña (mínimo 8 caracteres)", type="password", key="usr_nueva")
                if b2.button("🔑 Restablecer contraseña", key="usr_reset"):
                    ok, msg = bd.cambiar_usuario(USR, elegido, nueva_pwd=nueva)
                    if ok:
                        st.session_state.mensaje = f"Contraseña de {elegido} restablecida."
                        st.rerun()
                    st.error(msg)

    with sub_b:
        st.caption("Aquí queda anotado todo lo que se hace en el e-PC: inicios de sesión, cambios al plan, pedidos nuevos, "
                   "estatus del monitoreo, catálogos, usuarios y lo que el sistema hace solo.")
        rango_b = st.date_input("Días", value=(date.today() - timedelta(days=7), date.today()), format="DD/MM/YYYY", key="bit_rango")
        if isinstance(rango_b, (tuple, list)) and len(rango_b) == 2:
            bit = bd.leer_bitacora(rango_b[0], rango_b[1])
            f1, f2, f3 = st.columns(3)
            quienes = f1.multiselect("Usuario", sorted(bit["usuario"].dropna().unique()))
            acciones = f2.multiselect("Acción", sorted(bit["accion"].dropna().unique()))
            texto = f3.text_input("Buscar (pedido, unidad, nombre…)")
            if quienes:
                bit = bit[bit["usuario"].isin(quienes)]
            if acciones:
                bit = bit[bit["accion"].isin(acciones)]
            if texto.strip():
                t_ = texto.strip().lower()
                bit = bit[bit.apply(lambda f: t_ in " ".join(str(v) for v in f.values).lower(), axis=1)]
            st.write(f"{len(bit)} registros")
            vista_b = bit.rename(columns=str.upper)
            st.dataframe(vista_b, hide_index=True, height=480, column_config={
                "DETALLE": st.column_config.TextColumn("DETALLE", width="large")})
            st.download_button("⬇️ Descargar bitácora (Excel)", tabla_a_excel(vista_b),
                               file_name=f"bitacora_{rango_b[0]}_a_{rango_b[1]}.xlsx",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        else:
            st.info("Elige la fecha final del rango.")

_preg = st.session_state.get("preguntar")
if _preg == "plan" and st.session_state.get("plan_pend") and abrir_dialogo():
    preguntar_guardar_plan()
elif _preg == "est" and st.session_state.get("est_pend") and abrir_dialogo():
    preguntar_guardar_estatus()
elif _preg and not _DIALOGO["abierto"]:
    st.session_state.pop("preguntar", None)

# Omnitracs sin usuario/contraseña (o rechazados): se pide en una ventana; se puede cerrar con ✕ o "Ahora no"
_omni_falta = (not omnitracs.credenciales_configuradas()
               or (st.session_state.get("omni_cambiar") and not st.session_state.get("omni_omitido")))
if ((_omni_falta or st.session_state.get("omni_ok")) and not st.session_state.get("omni_omitido")
        and abrir_dialogo()):
    ventana_omnitracs()

if perm["editar"]:
    with st.sidebar:
        autoguardado()
        aviso_al_salir(bool(st.session_state.get("plan_pend") or st.session_state.get("est_pend")))

estilo.pie()
