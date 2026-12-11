# =====================================================================
#  estatus_unidad.py - UN SOLO ESTATUS por unidad, juntando las 4 fuentes
#
#    1. CONTROL DE DISPONIBILIDAD (Ops) ... MANDA: si la unidad puede trabajar y su estatus (EN SERVICIO,
#       PROGRAMADA, DISPONIBLE) o lo que la detiene (TALLER, SINIESTRO, INACTIVA, SEGURIDAD...).
#    2. PLAN DE CARGA ...................... viaje abierto = la unidad esta ASIGNADA (y en que etapa va).
#    3. TORRE (monitoreo) .................. avanza la etapa: EN CARGA, CARGADO, EN DESCARGA, VACIO.
#    4. ZAM (reporte de viajes) ............ el viaje MAS RECIENTE de cada unidad (los viejos sin cerrar se ignoran y
#                                            van a la lista "Por cerrar en ZAM"). Guia VC = viaje vacio.
#
#  Lo que no cuadra NO se esconde: sale como ALERTA para Ops (ej. Ops dice DISPONIBLE y ZAM la tiene cargada).
#  COPPEL (y cualquier cliente que documente antes): carga hoy y SALE hasta la noche o manana ->
#  "CARGADA - ESPERA SALIDA" (ocupada; la torre la vigila hasta que sale).
# =====================================================================
import re
import unicodedata
from datetime import datetime, timedelta

import pandas as pd

import base_datos as bd
import configuracion as cfg

DIAS_ZAM_RECIENTE = getattr(cfg, "DIAS_ZAM_RECIENTE", 3)        # viaje ZAM de hace mas de esto: ya no cuenta
DIAS_ZAM_POR_CERRAR = getattr(cfg, "DIAS_ZAM_POR_CERRAR", 7)    # abierto en ZAM hace mas de esto: "Por cerrar"
HORAS_DOCUMENTA_ANTES = getattr(cfg, "HORAS_DOCUMENTA_ANTES", 3)  # cita >= 3 h despues de documentar = sale despues
HORAS_ALERTA_SALIDA = getattr(cfg, "HORAS_ALERTA_SALIDA", 2)    # faltan menos de 2 h para salir: la torre revisa
DIAS_PLAN_VIEJO = getattr(cfg, "DIAS_PLAN_VIEJO", 3)            # viaje del plan sin movimiento en 3 dias: "Por cerrar"
_TIEMPOS = ["cita_carga", "llegada_carga", "salida_carga", "cita_salida", "cita_descarga", "llegada_descarga",
            "inicio_ruta", "llegada_destino"]

# etapas (de menos a mas avanzada)
ASIGNADO, EN_CARGA, ESPERA, CARGADO, DESCARGA, VACIO = (
    "🟡 ASIGNADO", "🟠 EN CARGA", "🟠 CARGADA – ESPERA SALIDA", "🔵 CARGADO", "🟣 EN DESCARGA", "🟤 VACÍO")
OCUPADA = [ASIGNADO, EN_CARGA, ESPERA, CARGADO, DESCARGA]

# lo que ve ATC / Ops (columna VENTA)
PARA_VENDER = "✅ PARA VENDER"
LIBRE_CIRCUITO = "🟡 LIBRE EN SU CIRCUITO"
TRABAJANDO = "🔵 TRABAJANDO"
REVISAR = "🔴 REVISAR"
NO_DISPONIBLE = "⛔ NO DISPONIBLE"
SIN_OPERADOR = "😴 SIN OPERADOR"
ORDEN_VENTA = [PARA_VENDER, LIBRE_CIRCUITO, REVISAR, TRABAJANDO, SIN_OPERADOR, NO_DISPONIBLE]

_DE_VIAJE = {"PROGRAMADO": ASIGNADO, "CARGANDO": EN_CARGA, "TRANSITO CARGADO": CARGADO, "DESCARGANDO": DESCARGA,
             "REGRESO VACIO": VACIO, "REMOLQUE EN CARGA": EN_CARGA}
# ESTATUS 1 que la torre pone a mano (textos del Excel y del e-PC)
_DE_TORRE = [("ESPERA", ESPERA), ("EN CARGA", EN_CARGA), ("CARGADO", CARGADO), ("DESCARGA", DESCARGA),
             ("VACIO", VACIO), ("ASIGNADO", ASIGNADO)]


def _con_hora(t):
    """La cita de ZAM sirve como hora de salida solo si trae hora: 00:00 en punto es una cita capturada sin hora."""
    return pd.notna(t) and (pd.Timestamp(t).hour, pd.Timestamp(t).minute, pd.Timestamp(t).second) != (0, 0, 0)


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


def _ts(v):
    t = pd.to_datetime(v, errors="coerce")
    return None if pd.isna(t) else t


def _hm(td):
    m = int(abs(td.total_seconds()) // 60)
    return f"{m // 60}:{m % 60:02d} h"


def es_vacio(guia):
    return _k(guia).startswith("VC")


# ---------------------------------------------------------------- ZAM
def zam_por_unidad(ahora=None):
    """{eco: {'reciente': dict|None, 'por_cerrar': [dicts]}} con los viajes ABIERTOS del reporte de ZAM."""
    ahora = ahora or datetime.now()
    z = bd.leer_zam_abiertos()
    salida = {}
    if z.empty:
        return salida
    z["f_desp"] = pd.to_datetime(z["despacho"], errors="coerce")
    z["f_cita"] = pd.to_datetime(z["cita"], errors="coerce") if "cita" in z.columns else pd.NaT
    z = z.sort_values("f_desp")
    reciente = pd.Timestamp(ahora) - pd.Timedelta(days=DIAS_ZAM_RECIENTE)
    viejo = pd.Timestamp(ahora) - pd.Timedelta(days=DIAS_ZAM_POR_CERRAR)
    for r in z.itertuples(index=False):
        e = _k(r.unidad)
        if not e:
            continue
        d = {"viaje": str(r.viaje), "guia": r.guia, "vacio": es_vacio(r.guia), "estatus": _k(r.estatus),
             "despacho": r.f_desp, "cita": r.f_cita}
        s = salida.setdefault(e, {"reciente": None, "por_cerrar": []})
        if pd.notna(r.f_desp) and r.f_desp >= reciente:
            s["reciente"] = d                                   # ordenado: se queda el mas reciente
        if pd.isna(r.f_desp) or r.f_desp < viejo:
            s["por_cerrar"].append(d)
    return salida


def por_cerrar_en_zam(ahora=None):
    """Tabla de viajes abiertos en ZAM hace mas de DIAS_ZAM_POR_CERRAR (casi seguro ya terminaron)."""
    filas = []
    for e, s in zam_por_unidad(ahora).items():
        for d in s["por_cerrar"]:
            filas.append({"eco": e, "viaje ZAM": d["viaje"], "guía": d["guia"], "estatus ZAM": d["estatus"],
                          "documentado": d["despacho"],
                          "días abierto": (pd.Timestamp(ahora or datetime.now()) - d["despacho"]).days
                          if pd.notna(d["despacho"]) else None,
                          "¿tiene viaje más nuevo?": "SÍ" if s["reciente"] and s["reciente"]["viaje"] != d["viaje"] else ""})
    df = pd.DataFrame(filas)
    return df.sort_values("días abierto", ascending=False) if len(df) else df


# ---------------------------------------------------------------- plan: viajes viejos sin cerrar
def ultimo_movimiento(abiertos):
    """Serie: la hora mas reciente capturada en cada viaje (o su dia del plan)."""
    cols = [c for c in _TIEMPOS if c in abiertos.columns]
    t = pd.concat([pd.to_datetime(abiertos[c], errors="coerce") for c in cols]
                  + [pd.to_datetime(abiertos["fecha_plan"], errors="coerce")], axis=1)
    return t.max(axis=1)


def viejos_del_plan(abiertos, ahora=None):
    """Viajes abiertos del plan sin ningun movimiento en DIAS_PLAN_VIEJO dias (casi seguro ya terminaron)."""
    if abiertos.empty:
        return abiertos.iloc[0:0]
    ahora = pd.Timestamp(ahora or datetime.now())
    um = ultimo_movimiento(abiertos)
    v = abiertos[um < ahora - pd.Timedelta(days=DIAS_PLAN_VIEJO)].copy()
    v["ultimo_movimiento"] = um[v.index]
    return v


# ---------------------------------------------------------------- etapa de cada unidad
def etapas(abiertos, ahora=None, zam=None, torre=None):
    """{eco: {'etapa', 'fuente', 'detalle', 'cita_salida', 'zam'}} para las unidades con algo en curso.
    abiertos: viajes abiertos del plan (calculos.todos_calculados sin cerrados)."""
    ahora = pd.Timestamp(ahora or datetime.now())
    zam = zam_por_unidad(ahora) if zam is None else zam
    torre = bd.leer_monitoreo_manual() if torre is None else torre
    res = {}

    # 1) PLAN: viaje abierto (si hay varios, el mas avanzado / reciente)
    orden = {x: i for i, x in enumerate(OCUPADA + [VACIO])}
    if len(abiertos):                                        # los viejos sin cerrar no ocupan la unidad
        abiertos = abiertos[ultimo_movimiento(abiertos) >= ahora - pd.Timedelta(days=DIAS_PLAN_VIEJO)]
    for v in abiertos.to_dict("records"):
        e = _k(v.get("eco"))
        if not e:
            continue
        etapa = _DE_VIAJE.get(_k(v.get("estatus")), ASIGNADO)
        cita_sal = _ts(v.get("cita_salida"))
        zr = (zam.get(e) or {}).get("reciente")
        if cita_sal is None and zr and not zr["vacio"] and _con_hora(zr["cita"]) and pd.notna(zr["despacho"]) \
                and zr["cita"] - zr["despacho"] >= pd.Timedelta(hours=HORAS_DOCUMENTA_ANTES):
            cita_sal = zr["cita"]
        if etapa in (ASIGNADO, EN_CARGA) and cita_sal is not None and _ts(v.get("salida_carga")) is None \
                and cita_sal > ahora - pd.Timedelta(hours=12):
            etapa = ESPERA
        det = f"viaje #{int(v['id'])} · {v.get('cliente') or v.get('tipo_operacion') or ''}".rstrip(" ·")
        actual = res.get(e)
        if actual is None or orden.get(etapa, 0) > orden.get(actual["etapa"], 0):
            res[e] = {"etapa": etapa, "fuente": "Plan", "detalle": det, "cita_salida": cita_sal,
                      "viaje_id": int(v["id"]), "cliente": v.get("cliente") or v.get("tipo_operacion")}

    # 2) ZAM: solo el viaje mas reciente de cada unidad
    for e, s in zam.items():
        z = s["reciente"]
        if not z:
            continue
        r = res.get(e)
        if r is not None:
            r["zam"] = z
            continue
        if z["vacio"]:
            etapa = VACIO
        elif "TRANSITO" in z["estatus"]:
            etapa = CARGADO
        elif _con_hora(z["cita"]) and pd.notna(z["despacho"]) and \
                z["cita"] - z["despacho"] >= pd.Timedelta(hours=HORAS_DOCUMENTA_ANTES) and z["cita"] > ahora - pd.Timedelta(hours=12):
            etapa = ESPERA
        else:
            etapa = ASIGNADO
        res[e] = {"etapa": etapa, "fuente": "ZAM", "zam": z, "viaje_id": None, "cliente": None,
                  "detalle": f"ZAM {z['viaje']} · guía {z['guia'] or '—'}" + (" (vacío)" if z["vacio"] else ""),
                  "cita_salida": z["cita"] if etapa == ESPERA else None}

    # 3) TORRE: el ESTATUS 1 puesto a mano avanza la etapa (vale MON_ESTATUS_MANUAL_HORAS)
    for eco, m in (torre or {}).items():
        e1 = _k((m or {}).get("estatus1"))
        if not e1:
            continue
        etapa = next((et for txt, et in _DE_TORRE if txt in e1), None)
        if etapa is None:
            continue
        e = _k(eco)
        r = res.setdefault(e, {"etapa": etapa, "fuente": "Torre", "detalle": "", "cita_salida": None,
                               "viaje_id": None, "cliente": None})
        if r["fuente"] != "Torre" and orden.get(etapa, 0) >= orden.get(r["etapa"], 0):
            r["etapa"], r["fuente"] = etapa, r["fuente"] + " + Torre"
    for r in res.values():
        r.setdefault("zam", None)
    return res


def texto_salida(cita, ahora=None):
    """'sale en 3:20 h' / '🔴 debió salir hace 1:10 h'."""
    if cita is None or pd.isna(cita):
        return ""
    ahora = pd.Timestamp(ahora or datetime.now())
    d = pd.Timestamp(cita) - ahora
    if d.total_seconds() >= 0:
        return ("⏰ " if d <= pd.Timedelta(hours=HORAS_ALERTA_SALIDA) else "") + f"sale en {_hm(d)} ({pd.Timestamp(cita):%d/%m %H:%M})"
    return f"🔴 debió salir hace {_hm(d)} ({pd.Timestamp(cita):%d/%m %H:%M})"


# ---------------------------------------------------------------- juntar todo
BLOQUEOS_OPS = ["TALLER", "SINIESTRO", "INACTIVA", "SEGURIDAD", "AGENCIA", "DESHABILITACION", "HABILITACION", "RESCATE"]
ESTATUS_OPS = ["EN SERVICIO", "PROGRAMADA", "DISPONIBLE"] + BLOQUEOS_OPS


def combinar(estatus_ops, situacion, etapa, operador_ok=True, dyr=None):
    """(estatus, venta, alerta) de UNA unidad.
    estatus_ops: lo que puso Ops en el Control (o None) · situacion: catalogo de vehiculos (OPERANDO, TALLER...)
    etapa: dict de etapas() o None."""
    ops = _k(estatus_ops)
    sit = _k(situacion) or "OPERANDO"
    et = (etapa or {}).get("etapa")
    evid = ""
    if etapa:
        evid = f"{et} ({etapa['fuente']}: {etapa.get('detalle') or ''})".replace(": )", ")")
    moviendose = et in (CARGADO, DESCARGA) or (et and (etapa.get("zam") or {}).get("estatus", "").find("TRANSITO") >= 0)
    if sit != "OPERANDO":
        alerta = f"Está en {sit} pero {evid}" if moviendose else ""
        return sit, (REVISAR if alerta else NO_DISPONIBLE), alerta
    if dyr:
        return "DEVOLUCION DYR", NO_DISPONIBLE, ""
    if ops in BLOQUEOS_OPS:                                    # (normalmente tambien esta en la situacion)
        return ops, NO_DISPONIBLE, (f"Ops la tiene en {ops} pero {evid}" if moviendose else "")
    calc = ("EN SERVICIO" if et in (EN_CARGA, ESPERA, CARGADO, DESCARGA) else
            "PROGRAMADA" if et == ASIGNADO else "DISPONIBLE")
    estatus = ops or calc                                    # Ops manda; si nunca la capturo, lo calcula el e-PC
    alerta = ""
    if ops == "DISPONIBLE" and et in OCUPADA:
        alerta = f"Ops dice DISPONIBLE pero {evid}"
    if not operador_ok:
        return estatus, (REVISAR if alerta else SIN_OPERADOR), alerta
    if alerta:
        return estatus, REVISAR, alerta
    if estatus == "DISPONIBLE":
        return estatus, PARA_VENDER, ""
    if et in OCUPADA:
        return estatus, TRABAJANDO, ""
    return estatus, LIBRE_CIRCUITO, ""                      # Ops: EN SERVICIO, pero hoy no trae viaje
