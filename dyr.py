# =====================================================================
#  dyr.py - DYR: Devoluciones y Rechazos (Pepsico)
#
#  Reemplaza el Excel "DYR PEPSICO":
#    - OPS captura el FOLIO CLIENTE y los datos de la devolucion; ATC (y OPS) lo de PEPLINK y los cargos.
#    - TC, SUPER TC y JEFE OPS solo lo consultan.
#    - Lo FORMULADO (ECO, remolque, operador, origen, destino, localidad, modalidad, cita de carga,
#      salida de descarga, factura, CP y la descarga real) lo trae solo el TMS desde el Plan de carga.
#      Solo un MASTER puede corregirlo a mano.
#    - MESA DE CONTROL (folio interno ... fecha de entrega a liquidacion) y ESTATUS: solo MASTER.
#  REGLA: mientras la devolucion no este CERRADA y su PEPLINK siga abierto, la UNIDAD y la CAJA
#  NO pueden quedar disponibles ni asignarse a otro viaje (con PEPLINK CERRADO ya quedan libres).
# =====================================================================
import pandas as pd

import base_datos as bd

# (columna, encabezado del Excel, grupo)  grupo: OPS / ATC = lo capturan OPS y ATC (y MASTER) · FORM = formulado ·
#                                          MESA = mesa de control (MASTER)   (como el renglon 2 del Excel DYR PEPSICO)
CAMPOS = [
    ("folio_cliente", "FOLIO CLIENTE", "OPS"),
    ("eco", "ECO", "FORM"), ("remolque", "REMOLQUE", "FORM"), ("operador", "OPERADOR", "FORM"),
    ("origen", "ORIGEN", "FORM"), ("destino", "DESTINO", "FORM"), ("localidad", "LOCALIDAD DESTINO", "FORM"),
    ("modalidad", "MODALIDAD", "FORM"), ("cita_carga", "FECHA DE CITA DE CARGA", "FORM"),
    ("salida_descarga", "SALIDA DE DESCARGA", "FORM"),
    ("cantidad", "CANTIDAD DE MERCANCIA", "OPS"), ("descripcion", "DESCRIPCIÓN DE MERCANCIA", "OPS"),
    ("motivo", "MOTIVO DE LA DEVOLUCION Y/O RECHAZO", "OPS"),
    ("descarga_real", "FECHA Y HORA DE DESCARGA REAL", "OPS"),
    ("folio_peplink", "FOLIO PEPLINK", "ATC"), ("estatus_peplink", "ESTATUS PEPLINK", "ATC"),
    ("entrada_patio", "ENTRADA PATIO", "OPS"),
    ("folio_interno", "FOLIO INTERNO DE ENTREGA", "MESA"), ("cantidad_entregar", "CANTIDAD A ENTREGAR", "MESA"),
    ("cajas_cargo", "CAJAS A CARGO", "ATC"), ("costo_cargo", "COSTO DE CARGO", "ATC"),
    ("unidad_entrega", "UNIDAD", "MESA"), ("caja_entrega", "CAJA", "MESA"), ("operador_entrega", "OPERADOR ENTREGA", "MESA"),
    ("estatus_entrega", "ESTATUS DE ENTREGA", "MESA"), ("fecha_entrega_pepsico", "FECHA DE ENTREGA A PEPSICO", "MESA"),
    ("fecha_entrega_liquidacion", "FECHA DE ENTREGA A LIQUIDACIONES", "MESA"),
    ("comentarios", "COMENTARIOS", "OPS"), ("factura", "FACTURA", "FORM"), ("cp", "CP", "FORM"),
    ("estatus", "ESTATUS DEVOLUCIONES", "MESA"),
]
COLS = [c for c, _, _ in CAMPOS]
TITULO = {c: t for c, t, _ in CAMPOS}
GRUPO = {c: g for c, _, g in CAMPOS}
CAPTURA = {"OPS", "ATC"}                     # grupos que capturan OPS y ATC (lo demas: formulado o solo MASTER)
# Posicion de cada columna en la hoja DYR PEPSICO (B = 1), para las columnas que vienen sin encabezado (CP, ESTATUS)
POSICION = {1: "folio_cliente", 2: "eco", 3: "remolque", 4: "operador", 5: "origen", 6: "destino", 7: "localidad",
            8: "modalidad", 9: "cita_carga", 10: "salida_descarga", 11: "cantidad", 12: "descripcion", 13: "motivo",
            14: "descarga_real", 15: "folio_peplink", 16: "estatus_peplink", 17: "entrada_patio", 18: "folio_interno",
            19: "cantidad_entregar", 20: "cajas_cargo", 21: "costo_cargo", 22: "unidad_entrega", 23: "caja_entrega",
            24: "operador_entrega", 25: "estatus_entrega", 26: "fecha_entrega_pepsico", 27: "fecha_entrega_liquidacion",
            28: "comentarios", 30: "cp", 31: "estatus"}
FECHAS = {"cita_carga", "salida_descarga", "descarga_real", "fecha_entrega_pepsico", "fecha_entrega_liquidacion"}
MOTIVOS = ["DAÑADO", "FALTANTE DE ORIGEN", "MERMAS", "MOJADO", "SOBRANTE", "PRODUCTO NO FACTURADO", "PRODUCTO NO PEDIDO",
           "PRODUCTO CAMBIADO", "PRODUCTO NO SOLICITADO", "SIN CONFIRMACION DE CITA"]
ESTATUS = ["PROCESO", "VALIDACION", "CERRADO"]
ESTATUS_PEPLINK = ["ABIERTO", "CERRADO"]
ESTATUS_ENTREGA = ["PENDIENTE", "ENTREGADO"]
# del Plan de carga (por FOLIO CLIENTE) -> columna DYR
DEL_PLAN = {"eco": "eco", "remolque": "remolque_1", "operador": "operador", "origen": "origen", "destino": "destino",
            "localidad": "localidad_destino", "modalidad": "modalidad", "cita_carga": "cita_carga",
            "salida_descarga": "salida_descarga", "factura": "factura", "cp": "cp_cargado", "descarga_real": "llegada_descarga"}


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
    return " ".join(str(v).split()).upper()


def crear_tabla(con):
    defs = ", ".join(f"{c} TEXT" for c in COLS)
    con.execute(f"CREATE TABLE IF NOT EXISTS dyr (id INTEGER PRIMARY KEY AUTOINCREMENT, {defs}, viaje_id INTEGER, "
                "creado TEXT, creado_por TEXT, modificado TEXT, modificado_por TEXT)")
    hay = {f[1] for f in con.execute("PRAGMA table_info(dyr)")}
    for c in COLS:                                   # columnas nuevas del Excel (ej. COSTO DE CARGO)
        if c not in hay:
            con.execute(f"ALTER TABLE dyr ADD COLUMN {c} TEXT")


def leer():
    with bd.conexion() as con:
        df = pd.read_sql_query(f"SELECT id, {', '.join(COLS)} FROM dyr ORDER BY id", con)
    for c in FECHAS:
        df[c] = pd.to_datetime(df[c], errors="coerce")
    return df


def del_plan(folio):
    """Datos FORMULADOS: el viaje del plan con ese FOLIO CLIENTE (el mas reciente)."""
    f = _k(folio)
    if not f:
        return None, {}
    v = bd.leer_viajes("0000-01-01", "9999-12-31")
    v = v[v["folio_cliente"].map(_k) == f]
    if v.empty:
        return None, {}
    r = v.sort_values(["fecha_plan", "id"]).iloc[-1]
    datos = {}
    for c_dyr, c_plan in DEL_PLAN.items():
        x = r.get(c_plan)
        if x is not None and not (isinstance(x, float) and pd.isna(x)) and x is not pd.NaT and _k(x) not in ("", "NAT", "NAN"):
            datos[c_dyr] = x
    return int(r["id"]), datos


def _texto(c, v):
    if v is None or (isinstance(v, float) and pd.isna(v)) or v is pd.NaT:
        return None
    if c in FECHAS:
        t = pd.to_datetime(v, errors="coerce")
        return None if pd.isna(t) else t.strftime("%Y-%m-%d %H:%M:%S")
    s = " ".join(str(v).split())
    return s.removesuffix(".0") or None


def guardar(original, editado, quien, es_master):
    """Guarda la tabla del DYR. OPS solo puede cambiar sus columnas; lo formulado se llena solo.
    Devuelve (nuevos, cambiados, borrados, avisos)."""
    usuario = quien.get("usuario") if isinstance(quien, dict) else str(quien)
    ahora = bd.AHORA_TXT()
    permitido = set(COLS) if es_master else {c for c in COLS if GRUPO[c] in CAPTURA}
    avisos, nuevos, cambiados, borrados = [], 0, 0, 0
    ids_antes = {int(i) for i in original["id"].dropna()}
    ids_despues = {int(i) for i in editado["id"].dropna()} if "id" in editado else set()
    ant = original.set_index("id") if len(original) else original
    with bd.conexion() as con:
        if es_master:
            for i in ids_antes - ids_despues:
                con.execute("DELETE FROM dyr WHERE id = ?", [i])
                borrados += 1
        elif ids_antes - ids_despues:
            avisos.append("Solo un MASTER puede borrar renglones del DYR (no se borró nada).")
        for _, r in editado.iterrows():
            folio = _texto("folio_cliente", r.get("folio_cliente"))
            if not folio:
                continue
            vid, plan = del_plan(folio)
            valores = {c: _texto(c, r.get(c)) for c in COLS if c in editado.columns}
            if pd.isna(r.get("id")) if "id" in editado else True:
                fila = {c: (valores.get(c) if c in permitido else None) for c in COLS}
                for c, x in plan.items():                    # formulado: siempre del plan (salvo que MASTER lo escriba)
                    if not fila.get(c):
                        fila[c] = _texto(c, x)
                fila["estatus"] = fila.get("estatus") or "PROCESO"
                if not plan:
                    avisos.append(f"Folio {folio}: no está en el Plan de carga (NO ENCONTRADO); captura los datos a mano.")
                marcas = ", ".join("?" for _ in COLS)
                con.execute(f"INSERT INTO dyr ({', '.join(COLS)}, viaje_id, creado, creado_por, modificado, modificado_por) "
                            f"VALUES ({marcas}, ?, ?, ?, ?, ?)", [fila[c] for c in COLS] + [vid, ahora, usuario, ahora, usuario])
                nuevos += 1
                continue
            i = int(r["id"])
            antes = {c: _texto(c, ant.loc[i].get(c)) for c in COLS} if i in ant.index else {}
            cambios = {c: valores[c] for c in valores if c in permitido and valores[c] != antes.get(c)}
            if "folio_cliente" in cambios or any(not antes.get(c) for c in plan):
                for c, x in plan.items():                    # al cambiar el folio (o si falta) se vuelve a traer del plan
                    if (c not in cambios or not es_master) and ("folio_cliente" in cambios or not antes.get(c)):
                        cambios[c] = _texto(c, x)
            prohibidos = [TITULO[c] for c in valores if c not in permitido and valores[c] != antes.get(c)]
            if prohibidos:
                avisos.append(f"Folio {folio}: solo un MASTER puede cambiar {', '.join(prohibidos[:4])}.")
            if cambios:
                sets = ", ".join(f"{c} = ?" for c in cambios)
                con.execute(f"UPDATE dyr SET {sets}, viaje_id = COALESCE(?, viaje_id), modificado = ?, modificado_por = ? "
                            "WHERE id = ?", list(cambios.values()) + [vid, ahora, usuario, i])
                cambiados += 1
    bd.bitacora(quien, "DYR_GUARDADO", "DYR", f"{nuevos} nuevos · {cambiados} cambiados · {borrados} borrados")
    return nuevos, cambiados, borrados, avisos


def bloqueados():
    """Unidades y cajas con devolucion SIN liberar: {'eco': {k: folio}, 'remolque': {...}}.
    Bloquea mientras la devolucion NO este CERRADA y su PEPLINK siga abierto (con PEPLINK CERRADO la unidad ya
    entrego la mercancia: queda libre aunque la mesa de control siga con el tramite)."""
    try:
        df = leer()
    except Exception:
        return {"eco": {}, "remolque": {}}
    df = df[(df["estatus"].map(_k) != "CERRADO") & (df["estatus_peplink"].map(_k) != "CERRADO")]
    eco, rem = {}, {}
    for _, r in df.iterrows():
        u = _k(r.get("unidad_entrega")) or _k(r.get("eco"))
        c = _k(r.get("caja_entrega")) or _k(r.get("remolque"))
        if u:
            eco[u] = _k(r.get("folio_cliente"))
        if c:
            rem[c] = _k(r.get("folio_cliente"))
    return {"eco": eco, "remolque": rem}


def ficha(folio):
    """Ficha de la devolucion (como AG6:AH13 del Excel): solo se escribe el FOLIO CLIENTE."""
    df = leer()
    r = df[df["folio_cliente"].map(_k) == _k(folio)]
    if r.empty:
        return None
    r = r.iloc[-1]
    fecha = r["descarga_real"]
    return [("FOLIO CLIENTE", _k(folio)),
            ("UNIDAD", _k(r.get("unidad_entrega")) or _k(r.get("eco")) or None),
            ("CAJA", _k(r.get("caja_entrega")) or _k(r.get("remolque")) or None),
            ("CANTIDAD", r.get("cantidad")),
            ("DESCRIPCIÓN", r.get("descripcion")),
            ("MOTIVO", r.get("motivo")),
            ("FECHA Y HORA DESCARGA REAL", f"{fecha:%d/%m/%Y %H:%M}" if pd.notna(fecha) else None),
            ("ESTATUS", r.get("estatus"))]


def _hoja_dyr(wb, hoja=None):
    """La hoja DYR del libro: la que se pida, la que se llame 'DYR PEPSICO' o, si no, la primera."""
    nombres = [hoja] if hoja else []
    nombres += ["DYR PEPSICO"]
    for n in nombres:
        for h in wb.sheetnames:
            if _k(h) == _k(n):
                return wb[h]
    return wb.worksheets[0]


def importar_excel(archivo, quien, hoja=None, reemplazar=False):
    """Carga la hoja DYR PEPSICO (el Excel DYR o el Plan de carga DEDICADO PEPSICO / SPOT del OneDrive).
    Por FOLIO CLIENTE: agrega lo que no exista. A lo que ya exista le llena lo vacio, o con reemplazar=True le pone
    lo que diga el Excel (lo que el Excel trae vacio no se borra). Devuelve (nuevos, completados)."""
    from openpyxl import load_workbook
    wb = load_workbook(archivo, data_only=True, read_only=True)
    ws = _hoja_dyr(wb, hoja)
    filas = list(ws.iter_rows(max_col=40, values_only=True))
    fila_enc = next((i for i, f in enumerate(filas[:10]) if "FOLIO CLIENTE" in {_k(x) for x in f}), 2)
    enc = [_k(x) for x in filas[fila_enc]]
    por_titulo = {_k(t): c for c, t, _ in CAMPOS}
    por_titulo.update({"MOTIVO DE LA DEVOLUCION Y/O RECHAZO": "motivo", "OPERADOR": "operador",
                       "UNIDAD": "unidad_entrega", "CAJA": "caja_entrega",
                       "FECHA DE ENTREGA A LIQUIDACION": "fecha_entrega_liquidacion"})
    pos = {}
    for i, h in enumerate(enc):
        c = por_titulo.get(h)
        if h == "OPERADOR" and "operador" in pos.values():
            c = "operador_entrega"
        if not h and enc[1:2] == ["FOLIO CLIENTE"]:          # sin encabezado: por su lugar en la hoja (CP, ESTATUS)
            c = POSICION.get(i)
        if c and c not in pos.values():
            pos[i] = c
    actuales = {_k(f): int(i) for i, f in zip(*[leer()[c] for c in ("id", "folio_cliente")])}
    previos = set(actuales)
    usuario = quien.get("usuario") if isinstance(quien, dict) else str(quien)
    nuevos = completados = 0
    ahora = bd.AHORA_TXT()
    with bd.conexion() as con:
        for fila in filas[fila_enc + 1:]:
            d = {c: _texto(c, fila[i]) for i, c in pos.items() if i < len(fila)}
            folio = _k(d.get("folio_cliente"))
            if not folio or folio.startswith("#"):
                continue
            d = {c: (None if (v or "").upper() in ("NO ENCONTRADO", "#N/A", "N/A") else v) for c, v in d.items()}
            if d.get("estatus"):
                d["estatus"] = d["estatus"].upper()
            if folio in actuales:
                ant = con.execute(f"SELECT {', '.join(COLS)} FROM dyr WHERE id = ?", [actuales[folio]]).fetchone()
                if ant is None:
                    continue
                pisa = reemplazar and folio in previos         # un folio repetido en el mismo Excel solo completa
                cambia = {c: d[c] for j, c in enumerate(COLS) if c in d and d[c] and (not ant[j] or (pisa and d[c] != ant[j]))}
                if cambia:
                    con.execute(f"UPDATE dyr SET {', '.join(c + ' = ?' for c in cambia)}, modificado = ?, modificado_por = ? "
                                "WHERE id = ?", list(cambia.values()) + [ahora, usuario, actuales[folio]])
                    completados += 1
                continue
            vid, plan = del_plan(folio)
            for c, x in plan.items():
                if not d.get(c):
                    d[c] = _texto(c, x)
            d["estatus"] = (d.get("estatus") or "PROCESO").upper()
            cur = con.execute(f"INSERT INTO dyr ({', '.join(COLS)}, viaje_id, creado, creado_por, modificado, modificado_por) "
                              f"VALUES ({', '.join('?' for _ in COLS)}, ?, ?, ?, ?, ?)",
                              [d.get(c) for c in COLS] + [vid, ahora, usuario, ahora, usuario])
            nuevo_id = getattr(cur, "lastrowid", None) or con.execute("SELECT MAX(id) FROM dyr").fetchone()[0]
            actuales[folio] = int(nuevo_id)       # el mismo folio repetido en el Excel completa este renglon
            nuevos += 1
    bd.bitacora(quien, "DYR_EXCEL_CARGADO", "DYR", f"{ws.title}: {nuevos} nuevos · {completados} actualizados")
    return nuevos, completados
