from fastapi import APIRouter, Depends, HTTPException, Query
from database import fetch_one, fetch_all
from auth import get_current_user
from utils import calcular_morosidad
from schemas import HistorialEstadoCuentaResponse, UnidadEstadoCuenta
from datetime import datetime

router = APIRouter()


def _resolve_unidad_ids(user: dict, edificio_id: int) -> list[int] | None:
    """Return list of unidad_ids accessible by user, or None for all."""
    if user["rol"] in ("master", "administrador"):
        return None

    if user["rol"] == "propietario":
        prop = fetch_one(
            'SELECT "Id" FROM "propietarios" WHERE "UsuarioSistemaId" = %s AND "EstadoAuditoria" = TRUE',
            (user["id"],)
        )
        if not prop:
            prop = fetch_one(
                """SELECT "Id" FROM "propietarios"
                   WHERE REPLACE("NombreCompleto", ' ', '') ILIKE %s
                   AND "EstadoAuditoria" = TRUE""",
                (f"%{user['username']}%",)
            )
        if not prop:
            return []
        rows = fetch_all(
            'SELECT "Id" FROM "unidades" WHERE "EdificioId" = %s AND "PropietarioId" = %s AND "EstadoAuditoria" = TRUE',
            (edificio_id, prop["Id"])
        )
        return [r["Id"] for r in rows]

    if user["rol"] == "inquilino":
        inq = fetch_one(
            'SELECT "Id" FROM "inquilinos" WHERE "UsuarioSistemaId" = %s AND "EstadoAuditoria" = TRUE',
            (user["id"],)
        )
        if not inq:
            inq = fetch_one(
                """SELECT "Id" FROM "inquilinos"
                   WHERE REPLACE("NombreCompleto", ' ', '') ILIKE %s
                   AND "EstadoAuditoria" = TRUE""",
                (f"%{user['username']}%",)
            )
        if not inq:
            return []
        rows = fetch_all(
            """SELECT u."Id" FROM "unidades" u
               WHERE u."EdificioId" = %s AND u."InquilinoId" = %s
                 AND u."EstadoAuditoria" = TRUE""",
            (edificio_id, inq["Id"])
        )
        return [r["Id"] for r in rows]

    return []


@router.get("/transacciones")
async def get_transacciones(
    edificio_id: int = Query(...),
    unidad_id: int = Query(None),
    combo_id: int = Query(None),
    periodo_desde: str = Query(None),
    periodo_hasta: str = Query(None),
    user: dict = Depends(get_current_user)
):
    """Itemized transactions: all charges + payments for selected filters."""
    accessible_ids = _resolve_unidad_ids(user, edificio_id)
    if accessible_ids is not None and len(accessible_ids) == 0:
        return {"unidades": [], "total_cargos": 0, "total_pagos": 0, "balance": 0}

    unit_ids = accessible_ids  # None = all

    if unidad_id:
        unit_ids = [unidad_id]
    elif combo_id:
        rows = fetch_all(
            'SELECT "Id" FROM "unidades" WHERE "ComboId" = %s AND "EstadoAuditoria" = TRUE',
            (combo_id,)
        )
        unit_ids = [r["Id"] for r in rows] if rows else []

    if unit_ids is not None and len(unit_ids) == 0:
        return {"unidades": [], "total_cargos": 0, "total_pagos": 0, "balance": 0}

    def unit_in(alias, ids):
        if ids is None:
            return "", []
        ph = ",".join(["%s"] * len(ids))
        return f' AND {alias}."UnidadId" IN ({ph})', ids

    def safe_fetch(q, p):
        return fetch_all(q, tuple(p) if p else None)

    # Expensas charges
    uf, up = unit_in("edu", unit_ids)
    expensas = safe_fetch(
        f"""SELECT edu."UnidadId", 'Expensa' as "Tipo", ec."Nombre" as "Concepto",
                   ep."Periodo", edu."MontoCargado" as "Monto", edu."EstadoPago" as "Estado"
            FROM "expensas_detalle_unidad" edu
            JOIN "expensas_periodo" ep ON ep."Id" = edu."ExpensaPeriodoId"
            JOIN "expensas_config" ec ON ec."Id" = ep."ExpensaConfigId"
            WHERE edu."EstadoAuditoria" = TRUE AND ec."EdificioId" = %s{uf}""",
        [edificio_id] + up)

    # Cargos extra charges
    uf, up = unit_in("ceu", unit_ids)
    cargos_extra = safe_fetch(
        f"""SELECT ceu."UnidadId", 'Cargo Extra' as "Tipo", ce."Concepto",
                   ce."PeriodoAplicacion" as "Periodo", ce."Monto", ceu."EstadoPago" as "Estado"
            FROM "cargos_extra_unidad" ceu
            JOIN "cargos_extraordinarios" ce ON ce."Id" = ceu."CargoId"
            WHERE ceu."EstadoAuditoria" = TRUE AND ce."EdificioId" = %s{uf}""",
        [edificio_id] + up)

    # Servicios charges
    uf, up = unit_in("sc", unit_ids)
    servicios = safe_fetch(
        f"""SELECT sc."UnidadId", 'Servicio' as "Tipo", sl."TipoServicio" as "Concepto",
                   sl."Periodo", sc."MontoCargado" as "Monto", sc."EstadoPago" as "Estado"
            FROM "servicios_cargos" sc
            JOIN "servicios_lecturas" sl ON sl."Id" = sc."LecturaId"
            WHERE sc."EstadoAuditoria" = TRUE AND sl."EdificioId" = %s{uf}""",
        [edificio_id] + up)

    # Payments
    uf, up = unit_in("p", unit_ids)
    pagos = safe_fetch(
        f"""SELECT p."UnidadId", 'Pago' as "Tipo",
                   CASE p."ConceptoTipo"
                       WHEN 'expensa' THEN 'Pago Expensa'
                       WHEN 'cargo_extra' THEN 'Pago Cargo Extra'
                       WHEN 'servicios_basicos' THEN 'Pago Servicio'
                       ELSE 'Pago'
                   END as "Concepto",
                   p."FechaPago"::TEXT as "Periodo",
                   p."MontoPagado" as "Monto"
            FROM "pagos" p
            JOIN "unidades" u ON u."Id" = p."UnidadId"
            WHERE p."EstadoAuditoria" = TRUE
              AND u."EdificioId" = %s{uf}""",
        [edificio_id] + up)

    # Cache unit info
    unit_cache = {}

    def get_unit_info(uid):
        if uid not in unit_cache:
            u = fetch_one(
                'SELECT "NombreUnidad", "Tipo" FROM "unidades" WHERE "Id" = %s',
                (uid,)
            )
            unit_cache[uid] = u or {}
        return unit_cache[uid]

    def periodo_val(p: str) -> str:
        """Normalize periodo to YYYY-MM format."""
        if not p:
            return ""
        return p[:7]

    def match_periodo(p: str) -> bool:
        p = periodo_val(p)
        if not p:
            return True
        if periodo_desde and p < periodo_desde[:7]:
            return False
        if periodo_hasta and p > periodo_hasta[:7]:
            return False
        return True

    transacciones = []
    for rows in [expensas or [], cargos_extra or [], servicios or []]:
        for r in rows:
            p = periodo_val(r.get("Periodo", ""))
            if not match_periodo(p):
                continue
            info = get_unit_info(r["UnidadId"])
            transacciones.append({
                "UnidadId": r["UnidadId"],
                "NombreUnidad": info.get("NombreUnidad") or f"#{r['UnidadId']}",
                "TipoUnidad": info.get("Tipo", ""),
                "Tipo": r["Tipo"],
                "Concepto": r["Concepto"] or r["Tipo"],
                "Periodo": p,
                "Monto": float(r["Monto"] or 0),
                "Signo": "cargo",
                "Estado": r.get("Estado", "")
            })

    for r in (pagos or []):
        p = periodo_val(r.get("Periodo", ""))
        if not match_periodo(p):
            continue
        info = get_unit_info(r["UnidadId"])
        transacciones.append({
            "UnidadId": r["UnidadId"],
            "NombreUnidad": info.get("NombreUnidad") or f"#{r['UnidadId']}",
            "TipoUnidad": info.get("Tipo", ""),
            "Tipo": r["Tipo"],
            "Concepto": r["Concepto"] or "Pago",
            "Periodo": p,
            "Monto": float(r["Monto"] or 0),
            "Signo": "pago",
            "Estado": "pagado"
        })

    transacciones.sort(key=lambda t: (t["UnidadId"], t["Periodo"], 0 if t["Signo"] == "cargo" else 1))

    total_cargos = sum(t["Monto"] for t in transacciones if t["Signo"] == "cargo")
    total_pagos = sum(t["Monto"] for t in transacciones if t["Signo"] == "pago")

    return {
        "unidades": transacciones,
        "total_cargos": round(total_cargos, 2),
        "total_pagos": round(total_pagos, 2),
        "balance": round(total_cargos - total_pagos, 2)
    }


@router.get("/estado-cuenta", response_model=HistorialEstadoCuentaResponse)
async def get_estado_cuenta(
    edificio_id: int = Query(...),
    unidad_id: int = Query(None),
    combo_id: int = Query(None),
    user: dict = Depends(get_current_user)
):
    edificio = fetch_one(
        'SELECT "Id", "Nombre" FROM "edificios" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (edificio_id,)
    )
    if not edificio:
        raise HTTPException(status_code=404, detail="Edificio no encontrado")

    accessible_ids = _resolve_unidad_ids(user, edificio_id)
    if accessible_ids is not None and len(accessible_ids) == 0:
        return HistorialEstadoCuentaResponse(
            edificio_id=edificio_id,
            edificio_nombre=edificio["Nombre"],
            unidades=[]
        )

    conditions = ['u."EstadoAuditoria" = TRUE', 'u."EdificioId" = %s']
    params = [edificio_id]

    if accessible_ids is not None:
        placeholders = ",".join(["%s"] * len(accessible_ids))
        conditions.append(f'u."Id" IN ({placeholders})')
        params.extend(accessible_ids)

    if unidad_id:
        conditions.append('u."Id" = %s')
        params.append(unidad_id)
    if combo_id:
        conditions.append('u."ComboId" = %s')
        params.append(combo_id)

    where = " AND ".join(conditions)
    unidades = fetch_all(
        f"""SELECT u."Id", u."NombreUnidad", u."Tipo", u."ComboId",
                   COALESCE(p."NombreCompleto", '') as "Propietario"
            FROM "unidades" u
            LEFT JOIN "propietarios" p ON p."Id" = u."PropietarioId" AND p."EstadoAuditoria" = TRUE
            WHERE {where}
            ORDER BY u."Id" """,
        tuple(params)
    )

    unidad_ids = [u["Id"] for u in unidades]
    if not unidad_ids:
        return HistorialEstadoCuentaResponse(
            edificio_id=edificio_id,
            edificio_nombre=edificio["Nombre"],
            unidades=[]
        )

    ids_placeholders = ",".join(["%s"] * len(unidad_ids))

    deudas = fetch_all(
        f"""SELECT u."Id",
                   COALESCE(edu.total_e, 0) + COALESCE(ceu.total_c, 0) + COALESCE(sc.total_s, 0) as "TotalDeuda"
            FROM "unidades" u
            LEFT JOIN (
                SELECT "UnidadId", SUM("MontoCargado") as total_e
                FROM "expensas_detalle_unidad"
                WHERE "EstadoPago" = 'pendiente' AND "EstadoAuditoria" = TRUE
                  AND "UnidadId" IN ({ids_placeholders})
                GROUP BY "UnidadId"
            ) edu ON edu."UnidadId" = u."Id"
            LEFT JOIN (
                SELECT ceu."UnidadId", SUM(ce."Monto") as total_c
                FROM "cargos_extra_unidad" ceu
                JOIN "cargos_extraordinarios" ce ON ce."Id" = ceu."CargoId"
                WHERE ceu."EstadoPago" = 'pendiente' AND ceu."EstadoAuditoria" = TRUE
                  AND ceu."UnidadId" IN ({ids_placeholders})
                GROUP BY ceu."UnidadId"
            ) ceu ON ceu."UnidadId" = u."Id"
            LEFT JOIN (
                SELECT "UnidadId", SUM("MontoCargado") as total_s
                FROM "servicios_cargos"
                WHERE "EstadoPago" = 'pendiente' AND "EstadoAuditoria" = TRUE
                  AND "UnidadId" IN ({ids_placeholders})
                GROUP BY "UnidadId"
            ) sc ON sc."UnidadId" = u."Id"
            WHERE u."Id" IN ({ids_placeholders})""",
        tuple(unidad_ids + unidad_ids + unidad_ids + unidad_ids)
    )
    deuda_map = {r["Id"]: float(r["TotalDeuda"]) for r in deudas}

    saldos = fetch_all(
        f"""SELECT "UnidadId", COALESCE(SUM("Saldo"), 0) as "Saldo"
            FROM "saldos_favor"
            WHERE "UnidadId" IN ({ids_placeholders}) AND "EstadoAuditoria" = TRUE
            GROUP BY "UnidadId" """,
        tuple(unidad_ids)
    )
    saldo_map = {r["UnidadId"]: float(r["Saldo"]) for r in saldos}

    fecha_corte = datetime.now().strftime("%Y-%m-%d")
    morosos = calcular_morosidad(edificio_id, fecha_corte, unidad_ids)
    unidades_en_mora = set(r["UnidadId"] for r in morosos)

    resultado = []
    for u in unidades:
        uid = u["Id"]
        total_deuda = deuda_map.get(uid, 0)
        saldo_favor = saldo_map.get(uid, 0)

        if uid in unidades_en_mora:
            estado = "mora"
        elif total_deuda > 0:
            estado = "deuda_pendiente"
        elif saldo_favor > 0:
            estado = "saldo_favor"
        else:
            estado = "al_dia"

        resultado.append(UnidadEstadoCuenta(
            unidad_id=uid,
            nombre_unidad=u.get("NombreUnidad") or f"#{uid}",
            tipo=u.get("Tipo"),
            combo_id=u.get("ComboId"),
            propietario=u.get("Propietario") or "N/A",
            estado=estado,
            total_deuda=round(total_deuda, 2),
            saldo_favor=round(saldo_favor, 2)
        ))

    return HistorialEstadoCuentaResponse(
        edificio_id=edificio_id,
        edificio_nombre=edificio["Nombre"],
        unidades=resultado
    )


@router.get("/morosidad")
async def get_historial_morosidad(
    edificio_id: int = Query(...),
    unidad_id: int = Query(None),
    fecha_corte: str = Query(...),
    periodo_desde: str = Query(None),
    periodo_hasta: str = Query(None),
    user: dict = Depends(get_current_user)
):
    if unidad_id:
        unidad_ids = [unidad_id]
    else:
        unidad_ids = _resolve_unidad_ids(user, edificio_id)

    if periodo_desde or periodo_hasta:
        ufilter = ""
        uparams = []
        if unidad_ids:
            placeholders = ",".join(["%s"] * len(unidad_ids))
            ufilter = f' AND edu."UnidadId" IN ({placeholders})'
            uparams = unidad_ids

        periodo_filter = ""
        periodo_params = []
        if periodo_desde:
            periodo_filter += ' AND ep."Periodo" >= %s'
            periodo_params.append(periodo_desde)
        if periodo_hasta:
            periodo_filter += ' AND ep."Periodo" <= %s'
            periodo_params.append(periodo_hasta)

        dia_venc = 10
        edf = fetch_one('SELECT "DiaVencimiento" FROM "edificios" WHERE "Id" = %s', (edificio_id,))
        if edf and edf.get("DiaVencimiento"):
            dia_venc = int(edf["DiaVencimiento"])

        rows = fetch_all(
            f"""SELECT u."Id" as "UnidadId", u."Tipo" as "UnidadTipo",
                       COALESCE(u."NombreUnidad", '') as "NombreUnidad",
                       COALESCE(p."NombreCompleto", '') as "Propietario",
                       e."Nombre" as "EdificioNombre",
                       edu."MontoCargado" as "Monto",
                       ep."Periodo", 'expensa' as "TipoDeuda",
                       LEAST(
                           DATE(ep."Periodo" || '-01') + INTERVAL '{dia_venc - 1} days',
                           DATE_TRUNC('MONTH', DATE(ep."Periodo" || '-01')) + INTERVAL '1 MONTH - 1 DAY'
                       )::DATE as "FechaVencimiento"
                FROM "expensas_detalle_unidad" edu
                JOIN "expensas_periodo" ep ON ep."Id" = edu."ExpensaPeriodoId"
                JOIN "unidades" u ON u."Id" = edu."UnidadId"
                LEFT JOIN "propietarios" p ON p."Id" = u."PropietarioId" AND p."EstadoAuditoria" = TRUE
                JOIN "edificios" e ON e."Id" = u."EdificioId"
                WHERE u."EdificioId" = %s AND edu."EstadoPago" = 'pendiente'
                  AND edu."EstadoAuditoria" = TRUE AND ep."EstadoAuditoria" = TRUE
                  {ufilter} {periodo_filter}
                ORDER BY u."Id", ep."Periodo" """,
            tuple([edificio_id] + uparams + periodo_params)
        )
    else:
        rows = calcular_morosidad(edificio_id, fecha_corte, unidad_ids)

    if not rows:
        return {
            "edificio_id": edificio_id,
            "fecha_corte": fecha_corte,
            "total_adeudado": 0,
            "cantidad_unidades_mora": 0,
            "cantidad_cargos_mora": 0,
            "detalles": []
        }

    total = sum(float(r["Monto"]) for r in rows)
    unidades_set = set(r["UnidadId"] for r in rows)

    return {
        "edificio_id": edificio_id,
        "fecha_corte": fecha_corte,
        "total_adeudado": round(total, 2),
        "cantidad_unidades_mora": len(unidades_set),
        "cantidad_cargos_mora": len(rows),
        "detalles": [
            {
                "UnidadId": r["UnidadId"],
                "UnidadTipo": r["UnidadTipo"],
                "NombreUnidad": r["NombreUnidad"],
                "Propietario": r["Propietario"],
                "EdificioNombre": r.get("EdificioNombre", ""),
                "Monto": float(r["Monto"]),
                "Periodo": r["Periodo"],
                "TipoDeuda": r["TipoDeuda"],
                "FechaVencimiento": str(r["FechaVencimiento"]) if r.get("FechaVencimiento") else None
            }
            for r in rows
        ]
    }
