# =====================================================================
#  disponibilidad.py - CONTROL DE DISPONIBILIDAD de la flota (reemplaza el Excel "CONTROL DE DISPONIBILIDAD")
#
#  Un renglon por unidad (como la hoja GRAL ER): operacion, gerencia, circuito, ECO, modalidad, operador titular,
#  estatus del operador, situacion de la unidad, remolques y comentarios.
#
#  OPS MANDA: lo capturan OPS, JEFE OPS (y MASTER), igual que en el Excel:
#    - ESTATUS DE LA UNIDAD: EN SERVICIO, PROGRAMADA, DISPONIBLE o lo que la detiene (TALLER, SINIESTRO, INACTIVA...);
#    - lo que impide trabajar al OPERADOR: DESCANSO, VACACIONES, INCAPACIDAD... con su fecha de REGRESA;
#    - circuito, remolques y sus estatus, comentarios y las columnas propias de cada hoja (sensores, GPS, cliente...).
#  El e-PC NO lo pisa: junta plan + torre + ZAM (estatus_unidad.py) y si no cuadra con lo de Ops lo marca como ALERTA.
#  Cada hoja del Excel (COPPEL PUEBLA, DEDICADO, PEPSICO DEDICADO, SPOT...) es una VISTA: al entrar se ven sus columnas.
#  REGLA: unidad que no esta OPERANDO, u operador que no esta ACTIVO, NO se puede asignar a un viaje (reglas.py).
# =====================================================================
import re
import unicodedata
from datetime import date, datetime

import pandas as pd

import base_datos as bd
import estatus_unidad as eu
from columnas import ESTATUS_OPERADOR, SITUACIONES

OPERACIONES = ["DEDICADO", "SPOT SENCILLO", "DDS"]
SEGMENTOS = ["TITULAR", "POSTURERO", "PATIERO", "DOBLE OPERADOR"]
MODALIDADES = ["TRACTOCAMION SEN", "TRACTOCAMION FULL", "TRACTOCAMION M2", "TORTHON", "CAMIONETA"]
# lo que la unidad hace segun sus viajes (no se captura)
AUTOMATICOS = ["EN SERVICIO", "PROGRAMADA", "DISPONIBLE"]
# situaciones que solo Mantenimiento (o MASTER) quita
SOLO_MTTO_LIBERA = ["TALLER"]

CAMPOS = ["operacion", "gerencia", "segmento", "circuito", "modalidad", "r1", "dolly", "r2", "comentarios", "jefe",
          # --- Control de disponibilidad (Ops manda)
          "hoja", "estatus_ops", "est_r1", "est_do", "est_r2",
          # --- columnas propias de algunas hojas
          "sensores", "gps", "ubicacion", "cliente", "estatus_servicio", "tipo_caja", "n924", "circuito_eco",
          "circuito_caja", "camara", "transito"]
ESTATUS_OPS = eu.ESTATUS_OPS                       # lista ESTATUS DE UNIDAD del Excel (BD LISTAS)
ESTATUS_REMOLQUE = ["EN SERVICIO", "DISPONIBLE", "PROGRAMADA", "TALLER", "SINIESTRO", "INACTIVA", "SEGURIDAD",
                    "RESCATE", "SIN REMOLQUE"]

# ---- Cada hoja del Excel = una vista: que columnas propias muestra y cuales esconde
COMUNES_HOJA = ["operacion", "gerencia", "operador", "estatus_operador", "regresa", "segmento", "circuito", "eco",
                "estatus_ops", "modalidad", "r1", "est_r1", "dolly", "est_do", "r2", "est_r2", "comentarios", "jefe"]
_SIN_DOLLY = ["dolly", "est_do", "r2", "est_r2"]
HOJAS = {
    "GRAL ER": {"extra": [], "quita": []},
    "COPPEL PUEBLA": {"extra": [], "quita": ["jefe"]},
    "COPPEL TEXCOCO": {"extra": ["sensores"], "quita": []},
    "DEDICADO": {"extra": ["sensores"], "quita": []},
    "DDS": {"extra": [], "quita": []},
    "PEPSICO DEDICADO": {"extra": ["ubicacion", "cliente", "estatus_servicio", "tipo_caja", "n924", "sensores", "gps",
                                   "circuito_eco", "circuito_caja", "transito"], "quita": _SIN_DOLLY},
    "PEPSICO CELAYA": {"extra": ["ubicacion", "cliente", "estatus_servicio", "tipo_caja", "sensores"], "quita": _SIN_DOLLY},
    "SPOT": {"extra": ["ubicacion", "cliente", "estatus_servicio", "tipo_caja", "camara", "transito"], "quita": _SIN_DOLLY},
}
# encabezado del Excel -> campo (para cargar cada hoja)
_EXCEL = {"OPERACION": "operacion", "GERENCIA": "gerencia", "OPERADOR": "operador", "SEGMENTO": "segmento",
          "CIRCUITO": "circuito", "ECO": "eco", "MODALIDAD": "modalidad", "R1": "r1", "REMOLQUE": "r1",
          "ESTATUS R1": "est_r1", "DO": "dolly", "ESTATUS DO": "est_do", "R2": "r2", "ESTATUS R2": "est_r2",
          "COMENTARIOS": "comentarios", "JEFE / COOR": "jefe", "SENSORES": "sensores", "GPS": "gps",
          "UBICACION": "ubicacion", "UBICACON": "ubicacion", "UBICACION DE DISPONIBLE": "ubicacion",
          "CLIENTE": "cliente", "ESTATUS DEL SERVICIO": "estatus_servicio", "TIPO DE CAJA": "tipo_caja", "924": "n924",
          "CIRCUITO ECO": "circuito_eco", "CIRCUITO CAJA": "circuito_caja", "CAMARA": "camara",
          "TRANSITO A CARGA": "transito", "TRANSITO CARGADO": "transito"}


def hoja_de_circuito(circuito):
    """Hoja del Excel donde vive un circuito nuevo (si nadie dijo otra)."""
    c = _k(circuito)
    if "CELAYA" in c:
        return "PEPSICO CELAYA"
    if "PEPSICO" in c:
        return "PEPSICO DEDICADO"
    if c.startswith("DDS") or "PATIOS (DDS)" in c:
        return "DDS"
    if "COPPEL" in c and "SPOT" not in c:
        return "COPPEL PUEBLA"
    if "SPOT" in c:
        return "SPOT"
    return "DEDICADO"


def columnas_de_hoja(hoja):
    """Columnas (en orden) que se ven en esa hoja + las del e-PC (ESTATUS, VENTA, ALERTA...)."""
    h = HOJAS.get(hoja or "GRAL ER", HOJAS["GRAL ER"])
    base = [c for c in COMUNES_HOJA if c not in h["quita"]]
    i = base.index("comentarios")
    return base[:i] + h["extra"] + base[i:]


def _k(v):
    if v is None:
        return ""
    try:
        if pd.isna(v):
            return ""
    except (TypeError, ValueError):
        pass
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    t = unicodedata.normalize("NFKD", str(v)).encode("ascii", "ignore").decode()
    return " ".join(t.split()).upper()


def _fecha(v):
    """Texto/fecha -> date (o None)."""
    if v is None or _k(v) == "":
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    f = pd.to_datetime(str(v)[:10], errors="coerce")
    return None if pd.isna(f) else f.date()


def crear_tabla(con):
    defs = ", ".join(f"{c} TEXT" for c in CAMPOS)
    con.execute(f"CREATE TABLE IF NOT EXISTS dispo_unidades (eco TEXT PRIMARY KEY, {defs}, modificado TEXT, modificado_por TEXT)")
    hay = {f[1] for f in con.execute("PRAGMA table_info(dispo_unidades)")}
    for c in CAMPOS:
        if c not in hay:
            con.execute(f"ALTER TABLE dispo_unidades ADD COLUMN {c} TEXT")
    # catalogo de CIRCUITOS (lista BD LISTAS del Excel). Uno nuevo lo da de alta solo JEFE OPS / MASTER.
    con.execute("CREATE TABLE IF NOT EXISTS dispo_circuitos (nombre TEXT PRIMARY KEY, hoja TEXT, jefe TEXT, "
                "activo TEXT, creado TEXT, creado_por TEXT)")


# ---------------------------------------------------------------- circuitos
def circuitos(solo_activos=True):
    """DataFrame nombre / hoja / jefe de los circuitos dados de alta (mas los que ya usan las unidades)."""
    with bd.conexion() as con:
        c = pd.read_sql_query("SELECT nombre, hoja, jefe, activo FROM dispo_circuitos", con)
        usados = [r[0] for r in con.execute("SELECT DISTINCT circuito FROM dispo_unidades WHERE TRIM(COALESCE(circuito,'')) <> ''")]
    faltan = [u for u in usados if _k(u) not in set(c["nombre"].map(_k))]
    if faltan:
        c = pd.concat([c, pd.DataFrame({"nombre": faltan, "hoja": [hoja_de_circuito(x) for x in faltan],
                                        "jefe": None, "activo": "SI"})], ignore_index=True)
    if solo_activos:
        c = c[c["activo"].fillna("SI") != "NO"]
    return c.sort_values("nombre").reset_index(drop=True)


def alta_circuito(nombre, hoja, jefe, quien):
    """Da de alta un circuito nuevo. Devuelve (ok, mensaje)."""
    n = " ".join(str(nombre or "").split()).upper()
    if len(n) < 4:
        return False, "Escribe el nombre completo del circuito (ej. COPPEL SEC SEN DEDICADO)."
    if not _k(jefe):
        return False, "Indica el JEFE DE OPS responsable del circuito."
    if _k(n) in set(circuitos(solo_activos=False)["nombre"].map(_k)):
        return False, f"El circuito {n} ya existe: elígelo de la lista."
    hoja = hoja if hoja in HOJAS else hoja_de_circuito(n)
    quien_txt = quien.get("usuario") if isinstance(quien, dict) else str(quien)
    with bd.conexion() as con:
        con.execute("INSERT INTO dispo_circuitos (nombre, hoja, jefe, activo, creado, creado_por) VALUES (?, ?, ?, 'SI', ?, ?)",
                    [n, hoja, " ".join(str(jefe).split()).upper(), datetime.now().strftime("%Y-%m-%d %H:%M:%S"), quien_txt])
    bd.bitacora(quien, "CIRCUITO_NUEVO", n, f"hoja {hoja} · jefe {jefe}")
    return True, f"Circuito {n} dado de alta (hoja {hoja}, jefe {str(jefe).upper()})."


def cargar_circuitos(nombres, quien="CARGA EXCEL"):
    """Mete al catalogo los circuitos de la lista del Excel (los que ya existen no se tocan)."""
    hay = set(circuitos(solo_activos=False)["nombre"].map(_k))
    nuevos = [" ".join(str(n).split()).upper() for n in nombres if _k(n) and _k(n) not in hay]
    nuevos = list(dict.fromkeys(nuevos))
    with bd.conexion() as con:
        for n in nuevos:
            con.execute("INSERT OR IGNORE INTO dispo_circuitos (nombre, hoja, jefe, activo, creado, creado_por) "
                        "VALUES (?, ?, NULL, 'SI', ?, ?)", [n, hoja_de_circuito(n), datetime.now().strftime("%Y-%m-%d %H:%M:%S"), quien])
    return len(nuevos)


# ---------------------------------------------------------------- operadores
def motivo_operador(estatus, regresa, hoy=None):
    """'' si el operador puede trabajar; si no, el motivo (ej. 'VACACIONES hasta 01/12')."""
    est = bd.estatus_operador_valido(estatus)
    if not est:
        return ""
    hoy = hoy or date.today()
    r = _fecha(regresa)
    if r and r <= hoy:
        return ""                                   # ya regreso: vuelve solo a ACTIVO
    return est + (f" (regresa {r:%d/%m/%Y})" if r else "")


def operadores_no_disponibles(hoy=None):
    """{nombre_normalizado: motivo, nomina: motivo} de los operadores que hoy NO pueden trabajar."""
    ops = bd.leer_catalogo("operadores")
    salida = {}
    for nom, nombre, est, reg in zip(ops["nomina"], ops["nombre"], ops["estatus"], ops["regresa"]):
        m = motivo_operador(est, reg, hoy)
        if m:
            for x in (nombre, nom):                     # con y sin acentos (reglas.py compara sin quitarlos)
                if _k(x):
                    salida[_k(x)] = m
                    salida[" ".join(str(x).split()).upper()] = m
    return salida


# ---------------------------------------------------------------- la tabla
def _leer_dispo():
    with bd.conexion() as con:
        return pd.read_sql_query(f"SELECT eco, {', '.join(CAMPOS)}, modificado, modificado_por FROM dispo_unidades", con)


def tabla(ctx=None):
    """DataFrame (un renglon por unidad): lo que captura Ops + lo que ve el e-PC (plan, torre, ZAM).
    Se calcula UNA vez por cambio y lo comparten todos los usuarios (memoria.py)."""
    import memoria
    if ctx is not None:
        return _tabla(ctx)
    llave = (bd._VERSION[0], bd.huella_viajes(), pd.Timestamp.now().floor("min"))
    return memoria.compartida("disponibilidad", llave, _tabla)


def _tabla(ctx=None):
    import reglas
    ctx = ctx or reglas.Contexto()
    ahora = pd.Timestamp.now()
    uni = bd.leer_catalogo("unidades")
    uni = uni[~bd.externas(uni["eco"])]                 # proveedor externo (TT): va aparte
    dis = _leer_dispo()
    dis["_k"] = dis["eco"].map(_k)
    dis = dis.drop_duplicates("_k", keep="last").set_index("_k")
    ops = bd.leer_catalogo("operadores")
    est_op = {_k(n): (e, r) for n, e, r in zip(ops["nombre"], ops["estatus"], ops["regresa"]) if _k(n)}
    hoja_circ = {_k(n): h for n, h in zip(*[circuitos(solo_activos=False)[c] for c in ("nombre", "hoja")])}
    hoy = date.today()
    zam = eu.zam_por_unidad(ahora)
    et = eu.etapas(ctx.abiertos, ahora, zam=zam)
    # vista en vivo de ZAM (sin guia): solo si no hay nada mas y si el viaje es reciente (los viejos sin cerrar no cuentan)
    zv = ctx.zam
    if not zv.empty and "salida_plan" in zv.columns:
        sp = pd.to_datetime(zv["salida_plan"], errors="coerce")
        zv = zv[sp.isna() | (sp >= ahora - pd.Timedelta(days=eu.DIAS_ZAM_RECIENTE))]
    zam_vista = set(zv["eco"].map(_k)) - {""} if not zv.empty else set()
    for e in zam_vista:
        k = _k(e)
        if k and k not in et:
            et[k] = {"etapa": eu.ASIGNADO, "fuente": "ZAM", "detalle": "viaje abierto en ZAM (vista)",
                     "cita_salida": None, "zam": None, "viaje_id": None, "cliente": None}

    filas = []
    for u in uni.to_dict("records"):
        e = _k(u["eco"])
        if not e:
            continue
        d = dis.loc[e] if e in dis.index else None
        g = (lambda c: (d[c] if d is not None and pd.notna(d[c]) and str(d[c]).strip() != "" else None))
        operador = u.get("operador") if _k(u.get("operador")) else None
        eo, ro = est_op.get(_k(operador), (None, None)) if operador else (None, None)
        sit = _k(u.get("situacion")) or "OPERANDO"
        m_op = motivo_operador(eo, ro, hoy) if operador else ""
        etapa = et.get(e)
        estatus, venta, alerta = eu.combinar(g("estatus_ops"), sit, etapa, operador_ok=not m_op,
                                             dyr=ctx.dyr["eco"].get(e))
        if not operador and venta == eu.PARA_VENDER:
            venta = eu.SIN_OPERADOR
        zr = (zam.get(e) or {}).get("reciente")
        circ = g("circuito")
        filas.append({
            "venta": venta, "alerta": alerta,
            "operacion": g("operacion"), "gerencia": g("gerencia"), "circuito": circ, "eco": u["eco"],
            "hoja": g("hoja") or hoja_circ.get(_k(circ)) or (hoja_de_circuito(circ) if circ else None),
            "modalidad": g("modalidad"), "segmento": g("segmento"), "operador": operador,
            "estatus_operador": (bd.estatus_operador_valido(eo) if m_op else None) or "ACTIVO",
            "regresa": _fecha(ro) if m_op else None,
            "situacion": sit, "estatus_ops": g("estatus_ops"), "estatus": estatus,
            "etapa": (etapa or {}).get("etapa") or "",
            "ve_epc": ((etapa or {}).get("detalle") or "") + (f" · {etapa['fuente']}" if etapa else ""),
            "sale": eu.texto_salida((etapa or {}).get("cita_salida"), ahora) if (etapa or {}).get("etapa") == eu.ESPERA else "",
            "zam_ultimo": (f"{zr['viaje']} · {zr['guia'] or '—'}{' (VACÍO)' if zr['vacio'] else ''} · {zr['estatus']} · "
                           f"{zr['despacho']:%d/%m %H:%M}" if zr and pd.notna(zr["despacho"]) else ""),
            "zam_por_cerrar": len((zam.get(e) or {}).get("por_cerrar", [])),
            "motivo": (f"{operador}: {m_op}" if m_op else ("Sin operador titular" if not operador else "")),
            **{c: g(c) for c in ("r1", "est_r1", "dolly", "est_do", "r2", "est_r2", "comentarios", "jefe", "sensores", "gps",
                                 "ubicacion", "cliente", "estatus_servicio", "tipo_caja", "n924", "circuito_eco",
                                 "circuito_caja", "camara", "transito")},
            "modificado": g("modificado"), "modificado_por": g("modificado_por"),
        })
    df = pd.DataFrame(filas)
    if not df.empty:
        orden_op = {o: i for i, o in enumerate(OPERACIONES)}
        df["_o"] = [(orden_op.get(_k(o), 9), _k(c), len(str(e)), str(e))
                    for o, c, e in zip(df["operacion"], df["circuito"], df["eco"])]
        df = df.sort_values("_o").drop(columns="_o").reset_index(drop=True)
    return df


def disponibles_para_vender(df=None):
    """Lo que ve ATC: unidades PARA VENDER (Ops dice DISPONIBLE y nada lo contradice) y las LIBRES EN SU CIRCUITO."""
    df = tabla() if df is None else df
    if df.empty:
        return df
    return df[df["venta"].isin([eu.PARA_VENDER, eu.LIBRE_CIRCUITO])]


def resumen(df):
    """Conteo ESTATUS x OPERACION (como RESUMEN GRAL)."""
    if df.empty:
        return df
    t = df.assign(operacion=df["operacion"].fillna("(sin operación)").replace("", "(sin operación)"))
    r = pd.crosstab(t["estatus"], t["operacion"], margins=True, margins_name="TOTAL")
    orden = [c for c in OPERACIONES if c in r.columns] + [c for c in r.columns if c not in OPERACIONES and c != "TOTAL"] + ["TOTAL"]
    r = r[orden]
    r["% DEL TOTAL"] = (r["TOTAL"] / r.loc["TOTAL", "TOTAL"] * 100).round(1)
    return r


def resumen_venta(df):
    """Conteo VENTA x OPERACION (para ATC: cuantas puedo vender)."""
    if df.empty:
        return df
    t = df.assign(operacion=df["operacion"].fillna("(sin operación)").replace("", "(sin operación)"))
    r = pd.crosstab(t["venta"], t["operacion"], margins=True, margins_name="TOTAL")
    return r.reindex([x for x in eu.ORDEN_VENTA if x in r.index] + ["TOTAL"])


# ---------------------------------------------------------------- guardar lo capturado
def guardar(original, editado, quien, perfil):
    """Guarda lo que cambio en la tabla. perfil: MASTER / JEFE OPS / OPS / MTTO. Devuelve (cambios, errores).
    Si otra persona cambio el mismo dato mientras tanto, NO se pisa: sale en errores para que lo revise."""
    errores, cambios = [], []
    ant = original.set_index(original["eco"].map(_k))
    ops = bd.leer_catalogo("operadores")
    nombres = {_k(n): n for n in ops["nombre"] if _k(n)}
    # operador -> unidades (como quedaria todo despues de guardar)
    uni = bd.leer_catalogo("unidades")
    titular = {_k(e): _k(o) for e, o in zip(uni["eco"], uni["operador"]) if _k(o)}
    for _, r in editado.iterrows():
        titular[_k(r["eco"])] = _k(r.get("operador"))
    dueno = {}
    for e, o in titular.items():
        if o:
            dueno.setdefault(o, []).append(e)
    hoy_txt = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    quien_txt = quien.get("usuario") if isinstance(quien, dict) else str(quien)
    validos_circ = set(circuitos(solo_activos=False)["nombre"].map(_k))
    choques, sit_movida = [], set()
    with bd.conexion() as con:
        for _, r in editado.iterrows():
            e = _k(r["eco"])
            if e not in ant.index:
                continue
            a = ant.loc[e]
            eco = str(a["eco"])
            # --- datos de la hoja (operacion, circuito, remolques...)
            camb = {c: (None if _k(r.get(c)) == "" else str(r.get(c)).strip()) for c in CAMPOS
                    if c in editado.columns and _k(r.get(c)) != _k(a.get(c))}
            if camb.get("circuito") and _k(camb["circuito"]) not in validos_circ:
                errores.append(f"{eco}: el circuito {camb['circuito']} no está en la lista. Si es nuevo, que el JEFE OPS "
                               "lo dé de alta (➕ Nuevo circuito).")
                camb.pop("circuito")
            # alguien mas lo cambio mientras tu lo tenias abierto: no se pisa
            if camb:
                fila_bd = con.execute(f"SELECT {', '.join(camb)}, modificado_por FROM dispo_unidades WHERE eco = ?",
                                      [eco]).fetchone()
                if fila_bd:
                    for i_, c in enumerate(list(camb)):
                        if _k(fila_bd[i_]) != _k(a.get(c)) and _k(fila_bd[i_]) != _k(camb[c]):
                            choques.append(f"{eco}: {c.upper()} lo cambió {fila_bd[-1] or 'otra persona'} a "
                                           f"'{fila_bd[i_] or '—'}' mientras lo tenías abierto. No se guardó el tuyo "
                                           f"('{camb[c] or '—'}'): revisa y vuelve a guardar.")
                            camb.pop(c)
            # ESTATUS DE LA UNIDAD de Ops: si la detiene (TALLER, SINIESTRO...) tambien cambia su SITUACION
            if "estatus_ops" in camb:
                nuevo = _k(camb["estatus_ops"])
                sit_a = _k(con.execute("SELECT situacion FROM unidades WHERE eco = ?", [eco]).fetchone()[0]) or "OPERANDO"
                sit_n = nuevo if nuevo in eu.BLOQUEOS_OPS else ("OPERANDO" if sit_a in eu.BLOQUEOS_OPS else sit_a)
                if sit_n != sit_a:
                    if sit_a in SOLO_MTTO_LIBERA and perfil not in ("MASTER", "MTTO"):
                        errores.append(f"{eco}: está en TALLER; solo Mantenimiento la libera.")
                        camb.pop("estatus_ops")
                    elif sit_a == "CORRALON" and perfil != "MASTER":
                        errores.append(f"{eco}: está en CORRALÓN; la libera Admin de Flota.")
                        camb.pop("estatus_ops")
                    else:
                        con.execute("UPDATE unidades SET situacion = ? WHERE eco = ?", [sit_n, eco])
                        cambios.append(f"{eco}: situación {sit_a} → {sit_n}")
                        sit_movida.add(e)
            if camb:
                existe = con.execute("SELECT 1 FROM dispo_unidades WHERE eco = ?", [eco]).fetchone()
                if not existe:
                    con.execute("INSERT INTO dispo_unidades (eco) VALUES (?)", [eco])
                con.execute(f"UPDATE dispo_unidades SET {', '.join(c + ' = ?' for c in camb)}, modificado = ?, modificado_por = ? "
                            "WHERE eco = ?", list(camb.values()) + [hoy_txt, quien_txt, eco])
                cambios += [f"{eco}: {c} {a.get(c) or '—'} → {v or '—'}" for c, v in camb.items()]
            # --- operador titular
            op_n, op_a = _k(r.get("operador")), _k(a.get("operador"))
            if op_n != op_a:
                if op_n and op_n not in nombres:
                    errores.append(f"{eco}: el operador {r.get('operador')} no está en el catálogo de operadores.")
                elif op_n and len(dueno.get(op_n, [])) > 1:
                    errores.append(f"{eco}: {nombres[op_n]} ya es titular de la unidad "
                                   f"{', '.join(x for x in dueno[op_n] if x != e)}. Quítalo de allá primero.")
                else:
                    con.execute("UPDATE unidades SET operador = ? WHERE eco = ?", [nombres.get(op_n), eco])
                    cambios.append(f"{eco}: operador {a.get('operador') or '—'} → {nombres.get(op_n) or '—'}")
            # --- estatus del operador (vacaciones, descanso...) y su regreso
            op_final = nombres.get(op_n) if op_n in nombres else None
            est_n = bd.estatus_operador_valido(r.get("estatus_operador"))
            est_a = bd.estatus_operador_valido(a.get("estatus_operador"))
            reg_n, reg_a = _fecha(r.get("regresa")), _fecha(a.get("regresa"))
            if (est_n != est_a or reg_n != reg_a) and op_final:
                if est_n and reg_n and reg_n <= date.today():
                    errores.append(f"{eco}: la fecha de REGRESA de {op_final} debe ser después de hoy.")
                else:
                    con.execute("UPDATE operadores SET estatus = ?, regresa = ? WHERE nombre = ?",
                                [est_n, str(reg_n) if (est_n and reg_n) else None, op_final])
                    cambios.append(f"{op_final}: {est_a or 'ACTIVO'} → {est_n or 'ACTIVO'}"
                                   + (f" (regresa {reg_n:%d/%m/%Y})" if est_n and reg_n else ""))
            elif (est_n != est_a or reg_n != reg_a) and not op_final:
                errores.append(f"{eco}: para poner {est_n or 'ACTIVO'} primero asigna el operador titular.")
            # --- situacion de la unidad
            sit_n, sit_a = bd.situacion_valida(r.get("situacion")) or "OPERANDO", _k(a.get("situacion")) or "OPERANDO"
            if sit_n != sit_a and e not in sit_movida and "situacion" in editado.columns:
                if sit_a in SOLO_MTTO_LIBERA and perfil not in ("MASTER", "MTTO"):
                    errores.append(f"{eco}: está en TALLER; solo Mantenimiento la libera.")
                else:
                    con.execute("UPDATE unidades SET situacion = ? WHERE eco = ?", [sit_n, eco])
                    cambios.append(f"{eco}: situación {sit_a} → {sit_n}")
    if cambios:
        bd.bitacora(quien, "DISPONIBILIDAD", f"{len(cambios)} cambios", "; ".join(cambios)[:3900])
    return cambios, choques + errores


# ---------------------------------------------------------------- carga del Excel (hoja GRAL ER)
_MESES = {"ENERO": 1, "FEBRERO": 2, "MARZO": 3, "ABRIL": 4, "MAYO": 5, "JUNIO": 6, "JULIO": 7, "AGOSTO": 8,
          "SEPTIEMBRE": 9, "SETIEMBRE": 9, "OCTUBRE": 10, "NOVIEMBRE": 11, "DICIEMBRE": 12,
          "ENE": 1, "FEB": 2, "MAR": 3, "ABR": 4, "MAY": 5, "JUN": 6, "JUL": 7, "AGO": 8, "SEP": 9, "OCT": 10,
          "NOV": 11, "DIC": 12}


def fecha_regreso(texto, hoy=None):
    """'OP REGRESA 1 DE DICIEMBRE' / 'op regresa 19 de noviembre' -> date. None si no dice."""
    t = _k(texto)
    m = re.search(r"REGRESA\D{0,8}?(\d{1,2})\s*(?:DE\s+)?([A-Z]+)", t)
    if not m or m.group(2) not in _MESES:
        return None
    hoy = hoy or date.today()
    mes, dia = _MESES[m.group(2)], int(m.group(1))
    anio = hoy.year + (1 if mes < hoy.month - 6 else 0)
    try:
        return date(anio, mes, dia)
    except ValueError:
        return None


# GRAL ER es una formula (VSTACK) que junta las columnas A:T de estas hojas: (hoja, renglon donde empiezan, columna llave)
_GRAL_ER_DE = [("DEDICADO", 3, 1), ("PEPSICO DEDICADO", 3, 0), ("DDS", 3, 0), ("SPOT", 4, 0), ("COPPEL PUEBLA", 3, 1),
               ("PEPSICO CELAYA", 3, 1), ("COPPEL TEXCOCO", 3, 1)]


def _gral_er_armada(archivo, encabezados):
    """Si la formula de GRAL ER se guardo con error (#¡VALOR!) la hoja llega vacia: se arma igual que la formula."""
    partes = []
    for hoja, desde, llave in _GRAL_ER_DE:
        try:
            if hasattr(archivo, "seek"):
                archivo.seek(0)
            h = pd.read_excel(archivo, sheet_name=hoja, header=None, dtype=object, skiprows=desde - 1)
        except Exception:
            continue
        h = h.iloc[:, :len(encabezados)]
        h = h[h.iloc[:, llave].map(_k).astype(bool)]
        h = h[~h.iloc[:, llave].astype(str).str.startswith("#")]
        h.columns = encabezados[:h.shape[1]]
        partes.append(h)
    return pd.concat(partes, ignore_index=True) if partes else pd.DataFrame(columns=encabezados)


def leer_excel(archivo):
    """Lee la hoja GRAL ER (encabezados en el renglon 2). Devuelve DataFrame con columnas normalizadas.
    Si GRAL ER viene vacia o con error, la arma con las hojas de cada circuito (lo mismo que hace su formula)."""
    g = pd.read_excel(archivo, sheet_name="GRAL ER", header=1, dtype=object)
    g.columns = [_k(c) for c in g.columns]
    eco_col = "ECO" if "ECO" in g.columns else None
    if eco_col and (g[eco_col].map(_k).astype(bool) & ~g[eco_col].astype(str).str.startswith("#")).sum() < 20:
        armada = _gral_er_armada(archivo, list(g.columns[:20]))
        if len(armada) > (g[eco_col].map(_k).astype(bool)).sum():
            g = armada
            g.attrs["armada"] = True
    # dos columnas ESTATUS: la 1a es del operador, la 2a (pandas la llama ESTATUS.1) de la unidad
    g = g.rename(columns={"ESTATUS": "est_op", "ESTATUS.1": "est_uni", "OPERACION": "operacion", "GERENCIA": "gerencia", "OPERADOR": "operador",
                          "SEGMENTO": "segmento", "CIRCUITO": "circuito", "ECO": "eco", "MODALIDAD": "modalidad",
                          "R1": "r1", "DO": "dolly", "R2": "r2", "COMENTARIOS": "comentarios", "JEFE / COOR": "jefe"})
    g["_fila"] = g.index + 3
    return g


def leer_hojas(archivo):
    """Lee las hojas de cada circuito (COPPEL PUEBLA, DEDICADO, PEPSICO DEDICADO, SPOT...) y la lista de CIRCUITOS.
    Devuelve ({eco: {'hoja', campos propios...}}, [circuitos de BD LISTAS])."""
    from openpyxl import load_workbook
    if hasattr(archivo, "seek"):
        archivo.seek(0)
    wb = load_workbook(archivo, read_only=True, data_only=True)
    por_eco, lista = {}, []
    if "BD LISTAS" in wb.sheetnames:
        filas = list(wb["BD LISTAS"].iter_rows(values_only=True))
        enc = [_k(x) for x in (filas[0] if filas else [])]
        if "CIRCUITO" in enc:
            j = enc.index("CIRCUITO")
            lista = [r[j] for r in filas[1:] if j < len(r) and _k(r[j])]
    for nombre in HOJAS:
        if nombre == "GRAL ER" or nombre not in wb.sheetnames:
            continue
        filas = list(wb[nombre].iter_rows(min_row=1, max_row=400, values_only=True))
        hi = next((i for i, r in enumerate(filas[:6]) if "ECO" in [_k(x) for x in r]), None)
        if hi is None:
            continue
        enc = [_k(x) for x in filas[hi]]
        ie = enc.index("ECO")
        pos = {}
        for i, h in enumerate(enc):
            campo = _EXCEL.get(h)
            if campo and campo not in pos.values() and campo not in ("eco", "operador", "operacion", "gerencia"):
                pos[i] = campo
        for r in filas[hi + 1:]:
            if ie >= len(r) or not _k(r[ie]):
                continue
            e = _k(r[ie])
            d = {"hoja": nombre}
            for i, campo in pos.items():
                if i < len(r) and _k(r[i]) and not str(r[i]).startswith("#"):
                    v = r[i]
                    if isinstance(v, float) and v.is_integer():
                        v = int(v)
                    d[campo] = " ".join(str(v).split())
            if ie + 1 < len(r) and enc[ie + 1] == "ESTATUS" and _k(r[ie + 1]):
                d["estatus_ops"] = _k(r[ie + 1])
            por_eco[e] = d
    return por_eco, lista


def importar_excel(archivo, quien, aplicar=True):
    """Carga la hoja GRAL ER del CONTROL DE DISPONIBILIDAD. Llena Disponibilidad, operador titular, estatus y regreso del
    operador y la SITUACION de la unidad (solo si en el TMS esta OPERANDO: no pisa lo que puso Flota o Mantenimiento).
    Devuelve dict con conteos y avisos (renglones dudosos del Excel)."""
    g = leer_excel(archivo)
    try:
        por_hoja, lista_circ = leer_hojas(archivo)
    except Exception:                                    # sin hojas por circuito: solo GRAL ER
        por_hoja, lista_circ = {}, []
    uni = bd.leer_catalogo("unidades")
    eco_tms = {_k(e): str(e) for e in uni["eco"]}
    sit_tms = {_k(e): (_k(s) or "OPERANDO") for e, s in zip(uni["eco"], uni["situacion"])}
    ops = bd.leer_catalogo("operadores")
    nombres = {_k(n): n for n in ops["nombre"] if _k(n)}
    avisos, vistos, op_de = [], {}, {}
    res = {"unidades": 0, "operadores": 0, "situaciones": 0, "ausencias": 0}
    sit_unidad = {"TALLER", "SINIESTRO", "SEGURIDAD", "AGENCIA", "DESHABILITACION", "HABILITACION", "INACTIVA"}
    planes = []
    estado_op = {}                                   # operador -> (estatus, regresa): TODOS los renglones, tengan ECO o no
    for _, r in g.iterrows():
        op_r = _k(r.get("operador"))
        if op_r in nombres:
            est = bd.estatus_operador_valido(r.get("est_op"))
            reg = fecha_regreso(r.get("comentarios")) if est else None
            if est and reg and reg <= date.today():
                est, reg = None, None                # ya regreso
            estado_op[op_r] = (est, reg)
        e = _k(r.get("eco"))
        if not e:
            continue
        fila = r["_fila"]
        if e not in eco_tms:
            avisos.append(f"Renglón {fila}: el ECO {e} no está en el catálogo de vehículos (no se cargó).")
            continue
        if e in vistos:
            avisos.append(f"Renglón {fila}: el ECO {e} ya venía en el renglón {vistos[e]} (se queda el último).")
        vistos[e] = fila
        op = _k(r.get("operador"))
        if op in ("", "SIN OPERADOR"):
            op = ""
        elif op not in nombres:
            avisos.append(f"Renglón {fila}: el operador {r.get('operador')} no está en el catálogo de operadores "
                          "(dalo de alta con su nómina).")
            op = ""
        elif op in op_de and op_de[op][0] != e:
            avisos.append(f"Renglón {fila}: {nombres[op]} también es titular del ECO {op_de[op][0]} "
                          f"(renglón {op_de[op][1]}); se deja en el primero.")
            op = ""
        if op:
            op_de[op] = (e, fila)
        planes.append((e, r, op))

    if not aplicar:
        return {**res, "avisos": avisos, "renglones": len(planes)}
    hoy_txt = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    quien_txt = quien.get("usuario") if isinstance(quien, dict) else str(quien)
    with bd.conexion() as con:
        for e, r, op in planes:
            eco = eco_tms[e]
            vals = {c: (None if _k(r.get(c)) == "" else " ".join(str(r.get(c)).split())) for c in CAMPOS}
            if vals["dolly"] and not re.search(r"\d", vals["dolly"] or ""):
                vals["dolly"] = None                     # en PEPSICO esa columna trae la ubicacion, no el dolly
            for c, cx in (("est_r1", "ESTATUS R1"), ("est_do", "ESTATUS DO"), ("est_r2", "ESTATUS R2")):
                vals[c] = None if _k(r.get(cx)) == "" else _k(r.get(cx))
            eu_txt = _k(r.get("est_uni"))
            vals["estatus_ops"] = eu_txt if eu_txt in ESTATUS_OPS else None      # Ops manda
            for c, v in por_hoja.get(e, {}).items():     # columnas propias de su hoja (sensores, GPS, cliente...)
                if v is not None and (c == "hoja" or not vals.get(c)):
                    vals[c] = v
            con.execute(f"INSERT OR REPLACE INTO dispo_unidades (eco, {', '.join(CAMPOS)}, modificado, modificado_por) "
                        f"VALUES (?, {', '.join('?' for _ in CAMPOS)}, ?, ?)",
                        [eco] + [vals[c] for c in CAMPOS] + [hoy_txt, quien_txt])
            res["unidades"] += 1
            if op:
                con.execute("UPDATE unidades SET operador = ? WHERE eco = ?", [nombres[op], eco])
            su = bd.situacion_valida(r.get("est_uni"))
            op_activo = not bd.estatus_operador_valido(r.get("est_op"))
            if su in sit_unidad and (su != "INACTIVA" or (op and op_activo)):
                if sit_tms.get(e) == "OPERANDO":
                    con.execute("UPDATE unidades SET situacion = ? WHERE eco = ?", [su, eco])
                    res["situaciones"] += 1
                elif sit_tms.get(e) != su:
                    avisos.append(f"ECO {e}: en el Excel dice {su} y en el e-PC está {sit_tms.get(e)} "
                                  "(se respetó el e-PC: lo cambia Flota/Mantenimiento).")
            elif _k(r.get("est_uni")) in AUTOMATICOS and sit_tms.get(e) not in ("OPERANDO", None):
                if sit_tms.get(e) in eu.BLOQUEOS_OPS and sit_tms.get(e) not in SOLO_MTTO_LIBERA:
                    con.execute("UPDATE unidades SET situacion = 'OPERANDO' WHERE eco = ?", [eco])   # Ops la liberó
                    res["situaciones"] += 1
                else:
                    avisos.append(f"ECO {e}: en el Excel dice {_k(r.get('est_uni'))} pero en el e-PC está {sit_tms.get(e)} "
                                  "(la libera Mantenimiento / Flota).")
        for op, (est, reg) in estado_op.items():
            con.execute("UPDATE operadores SET estatus = ?, regresa = ? WHERE nombre = ?",
                        [est, str(reg) if reg else None, nombres[op]])
            res["operadores"] += 1
            res["ausencias"] += 1 if est else 0
    res["circuitos_nuevos"] = cargar_circuitos(lista_circ + [r.get("circuito") for _, r in g.iterrows()],
                                               quien.get("usuario") if isinstance(quien, dict) else str(quien))
    bd.bitacora(quien, "DISPONIBILIDAD_EXCEL", "GRAL ER",
                f"{res['unidades']} unidades · {res['operadores']} operadores · {res['ausencias']} ausencias · "
                f"{res['situaciones']} situaciones · {len(avisos)} avisos")
    return {**res, "avisos": avisos, "renglones": len(planes)}
