from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status, Query, Request
from fastapi.responses import FileResponse, HTMLResponse
from database import fetch_one, fetch_all, execute, get_db_cursor
from auth import get_current_user
from utils import log_auditoria, generar_recibo_pdf, RECIBOS_DIR
from schemas import PagoCreate, PagoMultipleCreate
from pathlib import Path
from datetime import datetime
import json

router = APIRouter()

METODOS_PAGO_VALIDOS = {"qr", "efectivo", "transferencia", "cheque"}

# Migración: asegurar columna ReciboId en pagos
try:
    execute('ALTER TABLE "pagos" ADD COLUMN IF NOT EXISTS "ReciboId" INTEGER REFERENCES "recibos"("Id")')
except Exception:
    pass
# Migración: asegurar columna EsMulta en cargos_extraordinarios
try:
    execute('ALTER TABLE "cargos_extraordinarios" ADD COLUMN IF NOT EXISTS "EsMulta" BOOLEAN DEFAULT FALSE')
except Exception:
    pass


@router.post("/", status_code=status.HTTP_201_CREATED)
async def create_pago(data: PagoCreate, request: Request, user: dict = Depends(get_current_user)):
    if data.metodo_pago not in METODOS_PAGO_VALIDOS:
        raise HTTPException(status_code=400, detail=f"Método de pago inválido")

    unidad = fetch_one(
        """SELECT u."Id", u."EdificioId", u."Tipo",
                  COALESCE(p."NombreCompleto", 'Desconocido') as "Propietario"
           FROM "unidades" u
           LEFT JOIN "propietarios" p ON p."Id" = u."PropietarioId" AND p."EstadoAuditoria" = TRUE
           WHERE u."Id" = %s AND u."EstadoAuditoria" = TRUE""",
        (data.unidad_id,)
    )
    if not unidad:
        raise HTTPException(status_code=404, detail="Unidad no encontrada")

    edificio_id = unidad["EdificioId"]

    # Validar concepto_detalle_id si se proporciona
    concepto_info = {"concepto": data.concepto_tipo, "periodo": "", "monto": data.monto_pagado}
    if data.concepto_detalle_id:
        if data.concepto_tipo == "expensa":
            detalle = fetch_one(
                """SELECT edu."Id", edu."MontoCargado", edu."EstadoPago", ep."Periodo", ec."Nombre" as "Concepto"
                   FROM "expensas_detalle_unidad" edu
                   JOIN "expensas_periodo" ep ON ep."Id" = edu."ExpensaPeriodoId"
                   JOIN "expensas_config" ec ON ec."Id" = ep."ExpensaConfigId"
                   WHERE edu."Id" = %s AND edu."EstadoAuditoria" = TRUE""",
                (data.concepto_detalle_id,)
            )
            if not detalle:
                raise HTTPException(status_code=404, detail="Detalle de expensa no encontrado")
            if detalle["EstadoPago"] == "pagado":
                raise HTTPException(status_code=400, detail="Este concepto ya ha sido pagado")
            concepto_info = {"concepto": detalle["Concepto"], "periodo": detalle["Periodo"], "monto": float(detalle["MontoCargado"])}
        elif data.concepto_tipo == "cargo_extra":
            detalle = fetch_one(
                """SELECT ceu."Id", ceu."EstadoPago", ce."Concepto", ce."Monto", ce."PeriodoAplicacion"
                   FROM "cargos_extra_unidad" ceu
                   JOIN "cargos_extraordinarios" ce ON ce."Id" = ceu."CargoId"
                   WHERE ceu."Id" = %s AND ceu."EstadoAuditoria" = TRUE""",
                (data.concepto_detalle_id,)
            )
            if not detalle:
                raise HTTPException(status_code=404, detail="Cargo extraordinario no encontrado")
            if detalle["EstadoPago"] == "pagado":
                raise HTTPException(status_code=400, detail="Este cargo ya ha sido pagado")
            concepto_info = {"concepto": detalle["Concepto"], "periodo": detalle["PeriodoAplicacion"], "monto": float(detalle["Monto"])}

    if data.concepto_tipo == "servicios_basicos":
        # Servicios básicos: concepto_detalle_id points to servicios_cargos.Id
        if not data.concepto_detalle_id:
            raise HTTPException(status_code=400, detail="Se requiere concepto_detalle_id para servicios_basicos")
        cargo = fetch_one(
            """SELECT sc."Id", sc."MontoCargado", sc."EstadoPago", sc."UnidadId",
                      sl."Periodo", sl."TipoServicio"
               FROM "servicios_cargos" sc
               JOIN "servicios_lecturas" sl ON sl."Id" = sc."LecturaId"
               WHERE sc."Id" = %s AND sc."EstadoAuditoria" = TRUE""",
            (data.concepto_detalle_id,)
        )
        if not cargo:
            raise HTTPException(status_code=404, detail="Cargo de servicio no encontrado")
        if cargo["EstadoPago"] == "pagado":
            raise HTTPException(status_code=400, detail="Este cargo ya ha sido pagado")
        if cargo["UnidadId"] != data.unidad_id:
            raise HTTPException(status_code=400, detail="El cargo no pertenece a la unidad especificada")
        concepto_info = {
            "concepto": f"Servicio {cargo['TipoServicio']} - {cargo['Periodo']}",
            "periodo": cargo["Periodo"],
            "monto": float(cargo["MontoCargado"])
        }

    if data.monto_pagado <= 0:
        raise HTTPException(status_code=400, detail="El monto pagado debe ser mayor a 0")

    # ==========================================
    # Combo: incluir deudas de baulera/parqueo
    # ==========================================
    combo_items = []
    if data.incluir_combo and data.concepto_detalle_id:
        unidad_actual = fetch_one(
            'SELECT "ComboId" FROM "unidades" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
            (data.unidad_id,)
        )
        if unidad_actual and unidad_actual["ComboId"]:
            combo_id = unidad_actual["ComboId"]
            cu_rows = fetch_all(
                'SELECT "Id", "Tipo", "NombreUnidad" FROM "unidades" WHERE "ComboId" = %s AND "Id" != %s AND "EstadoAuditoria" = TRUE',
                (combo_id, data.unidad_id)
            )
            for cu in cu_rows:
                # Expensas pendientes
                exp_rows = fetch_all(
                    """SELECT edu."Id", edu."MontoCargado", ep."Periodo", ec."Nombre"
                       FROM "expensas_detalle_unidad" edu
                       JOIN "expensas_periodo" ep ON ep."Id" = edu."ExpensaPeriodoId"
                       JOIN "expensas_config" ec ON ec."Id" = ep."ExpensaConfigId"
                       WHERE edu."UnidadId" = %s AND edu."EstadoPago" = 'pendiente' AND edu."EstadoAuditoria" = TRUE""",
                    (cu["Id"],)
                )
                for r in exp_rows:
                    combo_items.append({
                        "unidad_id": cu["Id"],
                        "concepto_tipo": "expensa",
                        "detalle_id": r["Id"],
                        "monto": float(r["MontoCargado"]),
                        "concepto": r["Nombre"],
                        "periodo": r["Periodo"]
                    })
                # Cargos extra pendientes
                ce_rows = fetch_all(
                    """SELECT ceu."Id", ce."Concepto", ce."Monto", ce."PeriodoAplicacion"
                       FROM "cargos_extra_unidad" ceu
                       JOIN "cargos_extraordinarios" ce ON ce."Id" = ceu."CargoId"
                       WHERE ceu."UnidadId" = %s AND ceu."EstadoPago" = 'pendiente' AND ceu."EstadoAuditoria" = TRUE""",
                    (cu["Id"],)
                )
                for r in ce_rows:
                    combo_items.append({
                        "unidad_id": cu["Id"],
                        "concepto_tipo": "cargo_extra",
                        "detalle_id": r["Id"],
                        "monto": float(r["Monto"]),
                        "concepto": r["Concepto"],
                        "periodo": r["PeriodoAplicacion"]
                    })
                # Servicios pendientes
                sc_rows = fetch_all(
                    """SELECT sc."Id", sc."MontoCargado", sl."Periodo", sl."TipoServicio"
                       FROM "servicios_cargos" sc
                       JOIN "servicios_lecturas" sl ON sl."Id" = sc."LecturaId"
                       WHERE sc."UnidadId" = %s AND sc."EstadoPago" = 'pendiente' AND sc."EstadoAuditoria" = TRUE""",
                    (cu["Id"],)
                )
                for r in sc_rows:
                    combo_items.append({
                        "unidad_id": cu["Id"],
                        "concepto_tipo": "servicios_basicos",
                        "detalle_id": r["Id"],
                        "monto": float(r["MontoCargado"]),
                        "concepto": f"Servicio {r['TipoServicio']} - {r['Periodo']}",
                        "periodo": r["Periodo"]
                    })

        if combo_items:
            combo_total = sum(item["monto"] for item in combo_items)
            total_required = concepto_info["monto"] + combo_total
            if data.monto_pagado < total_required:
                raise HTTPException(
                    status_code=400,
                    detail=f"El monto pagado ({data.monto_pagado:.2f}) no cubre el total requerido ({total_required:.2f}) incluyendo deudas de unidades combo"
                )

    # Build concept list for recibo
    recibo_conceptos = [{
        "concepto": concepto_info["concepto"],
        "periodo": concepto_info["periodo"],
        "monto": concepto_info["monto"]
    }]
    for item in combo_items:
        recibo_conceptos.append({
            "concepto": item["concepto"],
            "periodo": item["periodo"],
            "monto": item["monto"]
        })

    recibo_total = concepto_info["monto"] + sum(item["monto"] for item in combo_items)

    # Saldo a favor
    saldo_aplicado = data.saldo_favor_aplicado or 0
    saldo_favor = 0
    if saldo_aplicado > 0:
        sf = fetch_one(
            'SELECT "Saldo" FROM "saldos_favor" WHERE "UnidadId" = %s AND "EdificioId" = %s AND "EstadoAuditoria" = TRUE',
            (data.unidad_id, edificio_id)
        )
        if not sf or float(sf["Saldo"]) < saldo_aplicado:
            raise HTTPException(status_code=400, detail="Saldo a favor insuficiente")
        monto_total_cubierto = data.monto_pagado + saldo_aplicado
        if monto_total_cubierto < recibo_total:
            raise HTTPException(status_code=400, detail=f"El monto total (pagado {data.monto_pagado:.2f} + saldo {saldo_aplicado:.2f}) es menor al total ({recibo_total:.2f})")
        saldo_favor = round(monto_total_cubierto - recibo_total, 2)

    # Transacción: correlativo → pagos → actualizar estados → recibo
    with get_db_cursor(commit=True) as cur:
        cur.execute('SELECT "fn_obtener_correlativo_recibo"(%s)', (edificio_id,))
        correlativo = cur.fetchone()["fn_obtener_correlativo_recibo"]

        pagado_nombre = data.pagado_por_nombre if data.pagado_por_nombre else None
        pagado_tipo = data.pagado_por_tipo if data.pagado_por_tipo else None

        # Insert main pago
        cur.execute(
            """INSERT INTO "pagos" ("UnidadId", "ConceptoTipo", "ConceptoDetalleId", "MontoPagado",
               "MetodoPago", "FechaPago", "PagadoPorNombre", "PagadoPorTipo",
               "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, TRUE, %s, NOW()) RETURNING "Id" """,
             (data.unidad_id, data.concepto_tipo, data.concepto_detalle_id,
              concepto_info["monto"], data.metodo_pago, data.fecha_pago,
              pagado_nombre, pagado_tipo, user["username"])
        )
        pago_id = cur.fetchone()["Id"]

        # Update main debt status
        if data.concepto_detalle_id and data.concepto_tipo == "expensa":
            cur.execute(
                """UPDATE "expensas_detalle_unidad" SET "EstadoPago" = 'pagado',
                   "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW()
                   WHERE "Id" = %s AND "EstadoAuditoria" = TRUE""",
                (user["username"], data.concepto_detalle_id)
            )
        elif data.concepto_detalle_id and data.concepto_tipo == "cargo_extra":
            cur.execute(
                """UPDATE "cargos_extra_unidad" SET "EstadoPago" = 'pagado',
                   "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW()
                   WHERE "Id" = %s AND "EstadoAuditoria" = TRUE""",
                (user["username"], data.concepto_detalle_id)
            )
        elif data.concepto_detalle_id and data.concepto_tipo == "servicios_basicos":
            cur.execute(
                """UPDATE "servicios_cargos" SET "EstadoPago" = 'pagado',
                   "PagoId" = %s,
                   "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW()
                   WHERE "Id" = %s AND "EstadoAuditoria" = TRUE""",
                (pago_id, user["username"], data.concepto_detalle_id)
            )

        # Insert combo pagos and update their statuses
        combo_pago_ids = []
        for item in combo_items:
            cur.execute(
                """INSERT INTO "pagos" ("UnidadId", "ConceptoTipo", "ConceptoDetalleId", "MontoPagado",
                   "MetodoPago", "FechaPago", "PagadoPorNombre", "PagadoPorTipo",
                   "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, TRUE, %s, NOW()) RETURNING "Id" """,
                 (item["unidad_id"], item["concepto_tipo"], item["detalle_id"],
                  item["monto"], data.metodo_pago, data.fecha_pago,
                  pagado_nombre, pagado_tipo, user["username"])
            )
            cp_id = cur.fetchone()["Id"]
            combo_pago_ids.append(cp_id)

            if item["concepto_tipo"] == "expensa":
                cur.execute(
                    """UPDATE "expensas_detalle_unidad" SET "EstadoPago" = 'pagado',
                       "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW()
                       WHERE "Id" = %s AND "EstadoAuditoria" = TRUE""",
                    (user["username"], item["detalle_id"])
                )
            elif item["concepto_tipo"] == "cargo_extra":
                cur.execute(
                    """UPDATE "cargos_extra_unidad" SET "EstadoPago" = 'pagado',
                       "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW()
                       WHERE "Id" = %s AND "EstadoAuditoria" = TRUE""",
                    (user["username"], item["detalle_id"])
                )
            elif item["concepto_tipo"] == "servicios_basicos":
                cur.execute(
                    """UPDATE "servicios_cargos" SET "EstadoPago" = 'pagado',
                       "PagoId" = %s,
                       "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW()
                       WHERE "Id" = %s AND "EstadoAuditoria" = TRUE""",
                    (cp_id, user["username"], item["detalle_id"])
                )

        detalle_obj = {"items": recibo_conceptos}
        if saldo_aplicado > 0:
            detalle_obj["saldo_aplicado"] = saldo_aplicado
        if saldo_favor > 0:
            detalle_obj["saldo_favor"] = saldo_favor
        detalle_json = json.dumps(detalle_obj)

        cur.execute(
            """INSERT INTO "recibos" ("EdificioId", "NumeroCorrelativo", "FechaEmision",
               "DetalleJson", "MontoTotal", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
               VALUES (%s, %s, NOW(), %s::jsonb, %s, TRUE, %s, NOW()) RETURNING "Id" """,
            (edificio_id, correlativo, detalle_json, recibo_total, user["username"])
        )
        recibo_id = cur.fetchone()["Id"]

        # Vincular recibo con todos los pagos
        all_pago_ids = [pago_id] + combo_pago_ids
        for pid in all_pago_ids:
            cur.execute('UPDATE "pagos" SET "ReciboId" = %s WHERE "Id" = %s AND "EstadoAuditoria" = TRUE', (recibo_id, pid))

        # Saldo a favor
        neto_saldo = saldo_favor - saldo_aplicado
        if neto_saldo != 0:
            existing_sf = fetch_one(
                'SELECT "Id", "Saldo" FROM "saldos_favor" WHERE "UnidadId" = %s AND "EdificioId" = %s AND "EstadoAuditoria" = TRUE',
                (data.unidad_id, edificio_id)
            )
            if existing_sf:
                cur.execute(
                    'UPDATE "saldos_favor" SET "Saldo" = "Saldo" + %s, "UltimaActualizacion" = NOW(), "UsuarioAuditoria" = %s WHERE "Id" = %s',
                    (neto_saldo, user["username"], existing_sf["Id"])
                )
            else:
                cur.execute(
                    """INSERT INTO "saldos_favor" ("UnidadId", "EdificioId", "Saldo", "UsuarioAuditoria")
                       VALUES (%s, %s, %s, %s)""",
                    (data.unidad_id, edificio_id, neto_saldo, user["username"])
                )

    # Generar PDF (fuera de transacción)
    edificio = fetch_one('SELECT "Nombre", "Direccion" FROM "edificios" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE', (edificio_id,))
    conceptos_pdf = []
    for c in recibo_conceptos:
        conceptos_pdf.append({
            "concepto": c["concepto"],
            "periodo": c["periodo"],
            "monto": f"Bs {c['monto']:,.2f}"
        })
    datos_recibo = {
        "edificio_id": edificio_id,
        "edificio_nombre": edificio["Nombre"],
        "edificio_direccion": edificio.get("Direccion", "") or "",
        "numero_correlativo": f"{edificio['Nombre']} REC-{correlativo}",
        "correlativo_num": correlativo,
        "fecha_emision": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "unidad_id": data.unidad_id,
        "unidad_tipo": unidad["Tipo"],
        "propietario": unidad["Propietario"],
        "inquilino": None,
        "conceptos": conceptos_pdf,
        "monto_total": f"Bs {recibo_total:,.2f}",
        "metodo_pago": data.metodo_pago,
        "fecha_pago": data.fecha_pago,
        "saldo_favor": f"Bs {saldo_favor:,.2f}" if saldo_favor > 0 else None,
        "saldo_aplicado": f"Bs {saldo_aplicado:,.2f}" if saldo_aplicado > 0 else None
    }
    ruta_pdf = None
    try:
        ruta_pdf = generar_recibo_pdf(datos_recibo)
        execute('UPDATE "recibos" SET "RutaPdf" = %s WHERE "Id" = %s AND "EstadoAuditoria" = TRUE', (ruta_pdf, recibo_id))
    except Exception:
        pass

    ip = request.client.host if request.client else None
    log_auditoria("pagos", "CREATE", user["id"], user["username"], pago_id, datos_nuevos=data.dict(), ip=ip)
    if combo_pago_ids:
        for cpid in combo_pago_ids:
            log_auditoria("pagos", "CREATE", user["id"], user["username"], cpid,
                          datos_nuevos={"unidad_id": data.unidad_id, "concepto_tipo": "combo", "monto": 0}, ip=ip)
    log_auditoria("recibos", "CREATE", user["id"], user["username"], recibo_id,
                  datos_nuevos={"edificio_id": edificio_id, "correlativo": correlativo, "monto": recibo_total}, ip=ip)

    return {
        "success": True, "pago_id": pago_id, "recibo_id": recibo_id,
        "numero_correlativo": f"REC-{edificio_id}-{correlativo}",
        "ruta_pdf": ruta_pdf,
        "combo_count": len(combo_items)
    }


@router.post("/pagar-multiple", status_code=status.HTTP_201_CREATED)
async def create_pago_multiple(data: PagoMultipleCreate, request: Request, user: dict = Depends(get_current_user)):
    if data.metodo_pago not in METODOS_PAGO_VALIDOS:
        raise HTTPException(status_code=400, detail=f"Método de pago inválido")

    if len(data.items) != len(data.unidad_ids):
        raise HTTPException(status_code=400, detail="La cantidad de items no coincide con unidad_ids")

    # Validate all items belong to the same building
    edificio_id = None
    total_sum = 0
    validated = []
    for i, item in enumerate(data.items):
        uid = data.unidad_ids[i]
        unidad = fetch_one(
            'SELECT u."Id", u."EdificioId", u."NombreUnidad" FROM "unidades" u WHERE u."Id" = %s AND u."EstadoAuditoria" = TRUE',
            (uid,)
        )
        if not unidad:
            raise HTTPException(status_code=404, detail=f"Unidad {uid} no encontrada")
        if edificio_id is None:
            edificio_id = unidad["EdificioId"]
        elif unidad["EdificioId"] != edificio_id:
            raise HTTPException(status_code=400, detail="Todas las unidades deben pertenecer al mismo edificio")

        total_sum += item.monto

        # Validate debt is still pending (filter by concept type to avoid ID collision across tables)
        if item.concepto_tipo == "expensa":
            det = fetch_one(
                'SELECT "Id", "EstadoPago" FROM "expensas_detalle_unidad" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
                (item.detalle_id,)
            )
        elif item.concepto_tipo == "cargo_extra":
            det = fetch_one(
                'SELECT "Id", "EstadoPago" FROM "cargos_extra_unidad" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
                (item.detalle_id,)
            )
        elif item.concepto_tipo == "servicios_basicos":
            det = fetch_one(
                'SELECT "Id", "EstadoPago" FROM "servicios_cargos" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
                (item.detalle_id,)
            )
        else:
            raise HTTPException(status_code=400, detail=f"Tipo de concepto inválido: {item.concepto_tipo}")
        if not det:
            raise HTTPException(status_code=404, detail=f"Deuda {item.detalle_id} no encontrada")
        if det["EstadoPago"] != "pendiente":
            raise HTTPException(status_code=400, detail=f"Deuda {item.detalle_id} ya fue pagada")

        validated.append({"id": item.detalle_id, "tipo": item.concepto_tipo, "unidad_id": uid, "monto": item.monto, "concepto_label": item.concepto_label, "periodo": item.periodo, "unidad_nombre": unidad["NombreUnidad"] or ""})

    uniq_units = set(data.unidad_ids)
    if len(uniq_units) > 1:
        if (data.saldo_favor_aplicado or 0) > 0:
            raise HTTPException(status_code=400, detail="No se puede aplicar saldo a favor al pagar deudas de múltiples unidades distintas")
        if data.monto_pagado > total_sum:
            raise HTTPException(status_code=400, detail="No se puede generar saldo a favor al pagar deudas de múltiples unidades distintas. Pague el monto exacto.")

    saldo_aplicado = data.saldo_favor_aplicado or 0
    if saldo_aplicado > 0:
        # Validate saldo a favor exists
        sf = fetch_one(
            'SELECT "Saldo" FROM "saldos_favor" WHERE "UnidadId" = %s AND "EdificioId" = %s AND "EstadoAuditoria" = TRUE',
            (data.unidad_ids[0], edificio_id)
        )
        if not sf or float(sf["Saldo"]) < saldo_aplicado:
            raise HTTPException(status_code=400, detail="Saldo a favor insuficiente")

    monto_efectivo = data.monto_pagado
    monto_total_cubierto = monto_efectivo + saldo_aplicado
    if monto_total_cubierto < total_sum:
        raise HTTPException(status_code=400, detail=f"El monto total (pagado {monto_efectivo:.2f} + saldo {saldo_aplicado:.2f}) es menor al total de deudas ({total_sum:.2f})")

    # Excess after covering all debts becomes new saldo a favor
    saldo_favor = round(monto_total_cubierto - total_sum, 2)

    # Transaction
    with get_db_cursor(commit=True) as cur:
        cur.execute('SELECT "fn_obtener_correlativo_recibo"(%s)', (edificio_id,))
        correlativo = cur.fetchone()["fn_obtener_correlativo_recibo"]

        pagado_nombre = data.pagado_por_nombre or None
        pagado_tipo = data.pagado_por_tipo or None

        pago_ids = []
        recibo_conceptos = []
        for v in validated:
            cur.execute(
                """INSERT INTO "pagos" ("UnidadId", "ConceptoTipo", "ConceptoDetalleId", "MontoPagado",
                   "MetodoPago", "FechaPago", "PagadoPorNombre", "PagadoPorTipo",
                   "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, TRUE, %s, NOW()) RETURNING "Id" """,
                (v["unidad_id"], v["tipo"], v["id"], v["monto"], data.metodo_pago,
                 data.fecha_pago, pagado_nombre, pagado_tipo, user["username"])
            )
            pago_id = cur.fetchone()["Id"]
            pago_ids.append(pago_id)

            # Mark debt as paid
            if v["tipo"] == "expensa":
                cur.execute(
                    """UPDATE "expensas_detalle_unidad" SET "EstadoPago" = 'pagado',
                       "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW()
                       WHERE "Id" = %s AND "EstadoAuditoria" = TRUE""",
                    (user["username"], v["id"])
                )
            elif v["tipo"] == "cargo_extra":
                cur.execute(
                    """UPDATE "cargos_extra_unidad" SET "EstadoPago" = 'pagado',
                       "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW()
                       WHERE "Id" = %s AND "EstadoAuditoria" = TRUE""",
                    (user["username"], v["id"])
                )
            elif v["tipo"] == "servicios_basicos":
                cur.execute(
                    """UPDATE "servicios_cargos" SET "EstadoPago" = 'pagado',
                       "PagoId" = %s, "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW()
                       WHERE "Id" = %s AND "EstadoAuditoria" = TRUE""",
                    (pago_id, user["username"], v["id"])
                )

            recibo_conceptos.append({
                "concepto": v.get("concepto_label") or v["tipo"],
                "periodo": v.get("periodo") or "",
                "unidad_id": v["unidad_id"],
                "unidad_nombre": v.get("unidad_nombre") or "",
                "monto": v["monto"]
            })

        detalle_obj = { "items": recibo_conceptos }
        if saldo_aplicado > 0:
            detalle_obj["saldo_aplicado"] = saldo_aplicado
        if saldo_favor > 0:
            detalle_obj["saldo_favor"] = saldo_favor
        detalle_json = json.dumps(detalle_obj)

        cur.execute(
            """INSERT INTO "recibos" ("EdificioId", "NumeroCorrelativo", "FechaEmision",
               "DetalleJson", "MontoTotal", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
               VALUES (%s, %s, NOW(), %s::jsonb, %s, TRUE, %s, NOW()) RETURNING "Id" """,
            (edificio_id, correlativo, detalle_json, total_sum, user["username"])
        )
        recibo_id = cur.fetchone()["Id"]

        for pid in pago_ids:
            cur.execute(
                'UPDATE "pagos" SET "ReciboId" = %s WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
                (recibo_id, pid)
            )

        # Saldo a favor
        neto_saldo = saldo_favor - saldo_aplicado
        if neto_saldo != 0:
            existing = fetch_one(
                'SELECT "Id", "Saldo" FROM "saldos_favor" WHERE "UnidadId" = %s AND "EdificioId" = %s AND "EstadoAuditoria" = TRUE',
                (data.unidad_ids[0], edificio_id)
            )
            if existing:
                cur.execute(
                    'UPDATE "saldos_favor" SET "Saldo" = "Saldo" + %s, "UltimaActualizacion" = NOW(), "UsuarioAuditoria" = %s WHERE "Id" = %s',
                    (neto_saldo, user["username"], existing["Id"])
                )
            else:
                cur.execute(
                    """INSERT INTO "saldos_favor" ("UnidadId", "EdificioId", "Saldo", "UsuarioAuditoria")
                       VALUES (%s, %s, %s, %s)""",
                    (data.unidad_ids[0], edificio_id, neto_saldo, user["username"])
                )

    # Generate PDF
    unidad_ids_set = list(set(v["unidad_id"] for v in validated))
    unidades_list = []
    for uid in unidad_ids_set:
        u_ = fetch_one(
            """SELECT u."NombreUnidad", u."Tipo",
                      COALESCE(p."NombreCompleto", 'Desconocido') as "Propietario"
               FROM "unidades" u
               LEFT JOIN "propietarios" p ON p."Id" = u."PropietarioId" AND p."EstadoAuditoria" = TRUE
               WHERE u."Id" = %s AND u."EstadoAuditoria" = TRUE""",
            (uid,)
        )
        if u_:
            unidades_list.append({
                "nombre": u_["NombreUnidad"],
                "tipo": u_["Tipo"],
                "propietario": u_["Propietario"],
                "inquilino": None
            })
    edificio = fetch_one('SELECT "Nombre", "Direccion" FROM "edificios" WHERE "Id" = %s', (edificio_id,))
    conceptos_pdf = []
    for rc in recibo_conceptos:
        conceptos_pdf.append({
            "concepto": rc["concepto"],
            "periodo": rc.get("periodo") or "",
            "unidad_nombre": rc.get("unidad_nombre") or "",
            "monto": f"Bs {rc['monto']:,.2f}"
        })
    datos_recibo = {
        "edificio_id": edificio_id,
        "edificio_nombre": edificio["Nombre"],
        "edificio_direccion": (edificio.get("Direccion") or ""),
        "numero_correlativo": f"{edificio['Nombre']} REC-{correlativo}",
        "correlativo_num": correlativo,
        "fecha_emision": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "unidad_id": "",
        "unidad_tipo": "",
        "propietario": "",
        "inquilino": None,
        "unidades": unidades_list,
        "conceptos": conceptos_pdf,
        "monto_total": f"Bs {total_sum:,.2f}",
        "metodo_pago": data.metodo_pago,
        "fecha_pago": data.fecha_pago,
        "saldo_favor": f"Bs {saldo_favor:,.2f}" if saldo_favor > 0 else None,
        "saldo_aplicado": f"Bs {saldo_aplicado:,.2f}" if saldo_aplicado > 0 else None
    }
    ruta_pdf = None
    try:
        ruta_pdf = generar_recibo_pdf(datos_recibo)
        execute('UPDATE "recibos" SET "RutaPdf" = %s WHERE "Id" = %s', (ruta_pdf, recibo_id))
    except Exception:
        pass

    for pid in pago_ids:
        log_auditoria("pagos", "CREATE", user["id"], user["username"], pid,
                      datos_nuevos={"method": "batch", "item_count": len(validated)}, ip=request.client.host)
    log_auditoria("recibos", "CREATE", user["id"], user["username"], recibo_id,
                  datos_nuevos={"edificio_id": edificio_id, "correlativo": correlativo, "monto": total_sum, "saldo_favor": saldo_favor}, ip=request.client.host)

    return {
        "success": True,
        "pago_ids": pago_ids,
        "recibo_id": recibo_id,
        "numero_correlativo": f"REC-{edificio_id}-{correlativo}",
        "total_pagado": total_sum,
        "saldo_favor": saldo_favor,
        "ruta_pdf": ruta_pdf
    }


@router.get("/saldos")
async def get_saldos_favor(edificio_id: int = Query(None), unidad_id: int = Query(None), user: dict = Depends(get_current_user)):
    conds = ['sf."EstadoAuditoria" = TRUE']
    params = []
    if edificio_id:
        conds.append('sf."EdificioId" = %s')
        params.append(edificio_id)
    if unidad_id:
        conds.append('sf."UnidadId" = %s')
        params.append(unidad_id)
    where = " AND ".join(conds)
    rows = fetch_all(
        f"""SELECT sf."UnidadId", u."NombreUnidad", sf."Saldo"
            FROM "saldos_favor" sf
            JOIN "unidades" u ON u."Id" = sf."UnidadId"
            WHERE {where}
            ORDER BY sf."UltimaActualizacion" DESC""",
        tuple(params)
    )
    result = []
    for r in rows:
        result.append({
            "unidad_id": r["UnidadId"],
            "nombre_unidad": r["NombreUnidad"],
            "saldo": float(r["Saldo"])
        })
    return result


@router.get("/")
async def list_pagos(
    unidad_id: int = Query(None),
    periodo: str = Query(None),
    estado: str = Query(None),
    edificio_id: int = Query(None),
    user: dict = Depends(get_current_user)
):
    conditions = ['p."EstadoAuditoria" = TRUE']
    params = []
    if unidad_id:
        conditions.append('p."UnidadId" = %s')
        params.append(unidad_id)
    if periodo:
        conditions.append('p."FechaPago"::TEXT LIKE %s')
        params.append(f"{periodo}%")
    if edificio_id:
        conditions.append('u."EdificioId" = %s')
        params.append(edificio_id)

    where = " AND ".join(conditions)
    rows = fetch_all(
        f"""SELECT p."Id", p."UnidadId", p."ConceptoTipo", p."ConceptoDetalleId",
                   p."MontoPagado", p."MetodoPago", p."FechaPago", p."FechaAuditoria",
                   p."ReciboId", p."PagadoPorNombre", p."PagadoPorTipo",
                   u."NombreUnidad", u."Tipo" as "UnidadTipo",
                   COALESCE(pr."NombreCompleto", 'Desconocido') as "Propietario",
                   COALESCE(i."NombreCompleto", '-') as "Inquilino",
                   r."Id" as "ReciboId2", r."NumeroCorrelativo", r."RutaPdf",
                   CASE
                       WHEN p."ConceptoTipo" = 'expensa' THEN (SELECT ec."Nombre" FROM "expensas_detalle_unidad" edu2
                                                                 JOIN "expensas_periodo" ep2 ON ep2."Id" = edu2."ExpensaPeriodoId"
                                                                 JOIN "expensas_config" ec ON ec."Id" = ep2."ExpensaConfigId"
                                                                 WHERE edu2."Id" = p."ConceptoDetalleId")
                       WHEN p."ConceptoTipo" = 'cargo_extra' THEN (SELECT ce2."Concepto" FROM "cargos_extra_unidad" ceu2
                                                                     JOIN "cargos_extraordinarios" ce2 ON ce2."Id" = ceu2."CargoId"
                                                                     WHERE ceu2."Id" = p."ConceptoDetalleId")
                       WHEN p."ConceptoTipo" = 'servicios_basicos' THEN (SELECT sl2."TipoServicio" || ' - ' || sl2."Periodo"
                                                                           FROM "servicios_cargos" sc2
                                                                           JOIN "servicios_lecturas" sl2 ON sl2."Id" = sc2."LecturaId"
                                                                           WHERE sc2."Id" = p."ConceptoDetalleId")
                       WHEN p."ConceptoTipo" = 'alquiler' THEN 'Alquiler'
                       ELSE p."ConceptoTipo"
                   END as "ConceptoLabel",
                   CASE
                       WHEN p."ConceptoTipo" = 'expensa' THEN (SELECT ep3."Periodo" FROM "expensas_detalle_unidad" edu3
                                                                 JOIN "expensas_periodo" ep3 ON ep3."Id" = edu3."ExpensaPeriodoId"
                                                                 WHERE edu3."Id" = p."ConceptoDetalleId")
                       WHEN p."ConceptoTipo" = 'cargo_extra' THEN (SELECT ce3."PeriodoAplicacion" FROM "cargos_extraordinarios" ce3
                                                                     JOIN "cargos_extra_unidad" ceu3 ON ceu3."CargoId" = ce3."Id"
                                                                     WHERE ceu3."Id" = p."ConceptoDetalleId")
                       WHEN p."ConceptoTipo" = 'servicios_basicos' THEN (SELECT sl3."Periodo" FROM "servicios_cargos" sc3
                                                                           JOIN "servicios_lecturas" sl3 ON sl3."Id" = sc3."LecturaId"
                                                                           WHERE sc3."Id" = p."ConceptoDetalleId")
                       ELSE NULL
                   END as "PeriodoAplicacion"
            FROM "pagos" p
            JOIN "unidades" u ON u."Id" = p."UnidadId" AND u."EstadoAuditoria" = TRUE
            LEFT JOIN "propietarios" pr ON pr."Id" = u."PropietarioId" AND pr."EstadoAuditoria" = TRUE
            LEFT JOIN "inquilinos" i ON i."Id" = u."InquilinoId" AND i."EstadoAuditoria" = TRUE
            LEFT JOIN "recibos" r ON r."Id" = p."ReciboId" AND r."EstadoAuditoria" = TRUE
            WHERE {where}
            ORDER BY p."FechaAuditoria" DESC""",
        tuple(params) if params else None
    )
    for r in rows:
        r["MontoPagado"] = float(r["MontoPagado"]) if r["MontoPagado"] else 0
        r["ReciboId"] = r["ReciboId"] or r.pop("ReciboId2", None)
    return rows


@router.get("/recibos/{recibo_id}")
async def get_recibo_detalle(recibo_id: int, user: dict = Depends(get_current_user)):
    recibo = fetch_one(
        'SELECT "Id", "NumeroCorrelativo", "DetalleJson", "MontoTotal", "FechaEmision", "EdificioId" FROM "recibos" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (recibo_id,)
    )
    if not recibo:
        raise HTTPException(status_code=404, detail="Recibo no encontrado")
    detalle = recibo.get("DetalleJson")
    if isinstance(detalle, str):
        detalle = json.loads(detalle)
    edif_rec = fetch_one('SELECT "Nombre" FROM "edificios" WHERE "Id" = %s', (recibo["EdificioId"],))
    edif_nombre = edif_rec["Nombre"] if edif_rec else f"ID-{recibo['EdificioId']}"
    return {
        "id": recibo["Id"],
        "correlativo": f"{edif_nombre} REC-{recibo['NumeroCorrelativo']}",
        "detalle": detalle,
        "total": float(recibo["MontoTotal"]) if recibo["MontoTotal"] else 0,
        "fecha": recibo["FechaEmision"].isoformat() if recibo["FechaEmision"] else None
    }

@router.get("/recibos/{recibo_id}/download")
async def download_recibo(
    recibo_id: int,
    user: dict = Depends(get_current_user)
):
    recibo = fetch_one(
        'SELECT "Id", "RutaPdf", "NumeroCorrelativo", "DetalleJson", "MontoTotal", "FechaEmision", "EdificioId" FROM "recibos" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (recibo_id,)
    )
    if not recibo:
        raise HTTPException(status_code=404, detail="Recibo no encontrado")

    from jinja2 import Environment, FileSystemLoader
    template_dir = Path(__file__).resolve().parent.parent / "templates"
    env = Environment(loader=FileSystemLoader(str(template_dir)))
    template = env.get_template("recibo_template.html")

    pagos = fetch_all(
        'SELECT p."UnidadId", p."ConceptoTipo", p."MontoPagado", p."MetodoPago", p."FechaPago", '
        'u."NombreUnidad", u."Tipo" as "UnidadTipo", '
        'COALESCE(pr."NombreCompleto", \'Desconocido\') as "Propietario", '
        'e."Nombre" as "EdificioNombre", e."Direccion" '
        'FROM "pagos" p '
        'JOIN "unidades" u ON u."Id" = p."UnidadId" AND u."EstadoAuditoria" = TRUE '
        'JOIN "edificios" e ON e."Id" = u."EdificioId" '
        'LEFT JOIN "propietarios" pr ON pr."Id" = u."PropietarioId" AND pr."EstadoAuditoria" = TRUE '
        'WHERE p."ReciboId" = %s AND p."EstadoAuditoria" = TRUE '
        'ORDER BY p."Id"',
        (recibo_id,)
    )
    pago = pagos[0] if pagos else None
    seen_uids = set()
    unidades_list = []
    for p_ in pagos:
        uid = p_["UnidadId"]
        if uid not in seen_uids:
            seen_uids.add(uid)
            unidades_list.append({
                "nombre": p_["NombreUnidad"],
                "tipo": p_["UnidadTipo"],
                "propietario": p_["Propietario"],
                "inquilino": None
            })

    detalle_json = recibo.get("DetalleJson")
    conceptos = []
    saldo_aplicado_val = None
    saldo_favor_val = None
    if isinstance(detalle_json, str):
        parsed = json.loads(detalle_json)
        if isinstance(parsed, dict) and "items" in parsed:
            conceptos = parsed["items"]
            saldo_aplicado_val = parsed.get("saldo_aplicado")
            saldo_favor_val = parsed.get("saldo_favor")
        elif isinstance(parsed, list):
            conceptos = parsed
        else:
            conceptos = [parsed] if parsed else []
    elif isinstance(detalle_json, (list, dict)):
        if isinstance(detalle_json, dict) and "items" in detalle_json:
            conceptos = detalle_json["items"]
            saldo_aplicado_val = detalle_json.get("saldo_aplicado")
            saldo_favor_val = detalle_json.get("saldo_favor")
        else:
            conceptos = detalle_json if isinstance(detalle_json, list) else [detalle_json]

    if not conceptos and pago:
        conceptos = [{
            "concepto": pago.get("ConceptoTipo", ""),
            "periodo": "",
            "monto": f"Bs {float(pago['MontoPagado']):,.2f}" if pago.get("MontoPagado") else "Bs 0.00"
        }]

    # Look up saldo a favor for this recibo
    sf_row = fetch_one(
        'SELECT "Saldo" FROM "saldos_favor" WHERE "UnidadId" = %s AND "EdificioId" = %s AND "EstadoAuditoria" = TRUE',
        (pago["UnidadId"], recibo["EdificioId"])
    ) if pago else None
    saldo_favor_str = f"Bs {float(sf_row['Saldo']):,.2f}" if sf_row and sf_row["Saldo"] and float(sf_row["Saldo"]) > 0 else None

    datos = {
        "edificio_id": recibo["EdificioId"],
        "edificio_nombre": pago["EdificioNombre"] if pago else "",
        "edificio_direccion": pago.get("Direccion", "") if pago else "",
        "numero_correlativo": f"{pago['EdificioNombre'] if pago else ''} REC-{recibo['NumeroCorrelativo'] or recibo_id}",
        "correlativo_num": recibo["NumeroCorrelativo"] or recibo_id,
        "fecha_emision": recibo["FechaEmision"].strftime("%d/%m/%Y %H:%M") if recibo.get("FechaEmision") else datetime.now().strftime("%d/%m/%Y %H:%M"),
        "unidad_id": "",
        "unidad_tipo": "",
        "propietario": "",
        "inquilino": None,
        "unidades": unidades_list,
        "conceptos": conceptos,
        "monto_total": f"Bs {float(recibo['MontoTotal']):,.2f}" if recibo.get("MontoTotal") else "Bs 0.00",
        "metodo_pago": pago["MetodoPago"] if pago else "",
        "fecha_pago": pago["FechaPago"].strftime("%Y-%m-%d") if pago and pago.get("FechaPago") else "",
        "saldo_favor": f"Bs {float(saldo_favor_val):,.2f}" if saldo_favor_val and float(saldo_favor_val) > 0 else None,
        "saldo_aplicado": f"Bs {float(saldo_aplicado_val):,.2f}" if saldo_aplicado_val and float(saldo_aplicado_val) > 0 else None
    }

    # Intentar servir PDF existente o regenerar si falta
    pdf_path = None
    if recibo.get("RutaPdf"):
        p = Path(recibo["RutaPdf"])
        if p.exists() and p.suffix.lower() == ".pdf":
            pdf_path = p
    if not pdf_path:
        try:
            from utils import generar_recibo_pdf
            pdf_path = Path(generar_recibo_pdf(datos))
            execute('UPDATE "recibos" SET "RutaPdf" = %s WHERE "Id" = %s AND "EstadoAuditoria" = TRUE', (str(pdf_path), recibo_id))
        except Exception:
            pdf_path = None
    if pdf_path and pdf_path.exists():
        return FileResponse(str(pdf_path), media_type="application/pdf",
                            filename=f"recibo_{recibo['NumeroCorrelativo'] or recibo_id}.pdf")

    # Fallback: renderizar HTML
    html_content = template.render(**datos)
    return HTMLResponse(content=html_content, status_code=200,
                        headers={"Content-Disposition": f'attachment; filename="recibo_{recibo["NumeroCorrelativo"] or recibo_id}.html"'})


@router.get("/pendientes")
async def get_pendientes(
    edificio_id: int = Query(None),
    estado: str = Query(None),
    tipo: str = Query(None),
    periodo: str = Query(None),
    unidad_id: int = Query(None),
    combo_id: int = Query(None),
    user: dict = Depends(get_current_user)
):
    """
    Retorna UNION ALL de expensas pendientes, cargos_extra pendientes y servicios_cargos pendientes
    ordenado por periodo ASC.

    Nota: edificio_id se in-linea en el SQL (para evitar duplicación de %s en 3 subqueries).
    """
    # Read building config for vencimiento calculation
    dia_venc = 10
    if edificio_id:
        edf = fetch_one('SELECT "DiaVencimiento" FROM "edificios" WHERE "Id" = %s', (edificio_id,))
        if edf and edf.get("DiaVencimiento"):
            dia_venc = int(edf["DiaVencimiento"])

    venc_sql = f"""LEAST(
        DATE(tp."Periodo" || '-01') + INTERVAL '{dia_venc - 1} days',
        DATE_TRUNC('MONTH', DATE(tp."Periodo" || '-01')) + INTERVAL '1 MONTH - 1 DAY'
    )::DATE"""

    conds = []
    params = []

    if estado and estado != 'todos' and estado != 'en_mora':
        conds.append('t."EstadoPago" = %s')
        params.append(estado)
    if tipo:
        conds.append('t."ConceptoTipo" = %s')
        params.append(tipo)
    if periodo:
        conds.append('t."Periodo" = %s')
        params.append(periodo)
    if combo_id:
        conds.append('t."UnidadId" IN (SELECT "Id" FROM "unidades" WHERE "ComboId" = %s AND "EstadoAuditoria" = TRUE)')
        params.append(combo_id)
    elif unidad_id:
        conds.append('t."UnidadId" = %s')
        params.append(unidad_id)
    if estado == 'en_mora':
        conds.append('t."EstadoPago" = %s')
        params.append('pendiente')

    edificio_filter = f'u."EdificioId" = {int(edificio_id)}' if edificio_id else 'TRUE'
    outer_where = " AND ".join(conds) if conds else "TRUE"

    sql = f"""
    SELECT * FROM (
        -- Expensas
        SELECT
            edu."Id" as "Id",
            edu."UnidadId",
            'expensa' as "ConceptoTipo",
            ec."Nombre" as "ConceptoLabel",
            ep."Periodo",
            edu."MontoCargado" as "Monto",
            {venc_sql.replace('tp."Periodo"', 'ep."Periodo"')} as "FechaVencimiento",
            edu."EstadoPago",
            GREATEST(0, CURRENT_DATE - {venc_sql.replace('tp."Periodo"', 'ep."Periodo"')}::DATE) as "DiasVencido",
            u."NombreUnidad",
            COALESCE(p."NombreCompleto", '') as "Propietario",
            COALESCE(i."NombreCompleto", '-') as "Inquilino",
            COALESCE(i."Contacto", p."Contacto", '') as "Contacto"
        FROM "expensas_detalle_unidad" edu
        JOIN "expensas_periodo" ep ON ep."Id" = edu."ExpensaPeriodoId"
        JOIN "expensas_config" ec ON ec."Id" = ep."ExpensaConfigId"
        JOIN "unidades" u ON u."Id" = edu."UnidadId" AND u."EstadoAuditoria" = TRUE
        LEFT JOIN "propietarios" p ON p."Id" = u."PropietarioId" AND p."EstadoAuditoria" = TRUE
        LEFT JOIN "inquilinos" i ON i."Id" = u."InquilinoId" AND i."EstadoAuditoria" = TRUE
        WHERE edu."EstadoAuditoria" = TRUE
          AND {edificio_filter}

        UNION ALL

        -- Cargos extraordinarios
        SELECT
            ceu."Id" as "Id",
            ceu."UnidadId",
            'cargo_extra' as "ConceptoTipo",
            ce."Concepto" as "ConceptoLabel",
            ce."PeriodoAplicacion" as "Periodo",
            ce."Monto",
            {venc_sql.replace('tp."Periodo"', 'ce."PeriodoAplicacion"')} as "FechaVencimiento",
            ceu."EstadoPago",
            GREATEST(0, CURRENT_DATE - {venc_sql.replace('tp."Periodo"', 'ce."PeriodoAplicacion"')}::DATE) as "DiasVencido",
            u."NombreUnidad",
            COALESCE(p."NombreCompleto", '') as "Propietario",
            COALESCE(i."NombreCompleto", '-') as "Inquilino",
            COALESCE(i."Contacto", p."Contacto", '') as "Contacto"
        FROM "cargos_extra_unidad" ceu
        JOIN "cargos_extraordinarios" ce ON ce."Id" = ceu."CargoId"
        JOIN "unidades" u ON u."Id" = ceu."UnidadId" AND u."EstadoAuditoria" = TRUE
        LEFT JOIN "propietarios" p ON p."Id" = u."PropietarioId" AND p."EstadoAuditoria" = TRUE
        LEFT JOIN "inquilinos" i ON i."Id" = u."InquilinoId" AND i."EstadoAuditoria" = TRUE
        WHERE ceu."EstadoAuditoria" = TRUE
          AND {edificio_filter}

        UNION ALL

        -- Servicios básicos
        SELECT
            sc."Id" as "Id",
            sc."UnidadId",
            'servicio' as "ConceptoTipo",
            sl."TipoServicio" as "ConceptoLabel",
            sl."Periodo",
            sc."MontoCargado" as "Monto",
            {venc_sql.replace('tp."Periodo"', 'sl."Periodo"')} as "FechaVencimiento",
            sc."EstadoPago",
            GREATEST(0, CURRENT_DATE - {venc_sql.replace('tp."Periodo"', 'sl."Periodo"')}::DATE) as "DiasVencido",
            u."NombreUnidad",
            COALESCE(p."NombreCompleto", '') as "Propietario",
            COALESCE(i."NombreCompleto", '-') as "Inquilino",
            COALESCE(i."Contacto", p."Contacto", '') as "Contacto"
        FROM "servicios_cargos" sc
        JOIN "servicios_lecturas" sl ON sl."Id" = sc."LecturaId"
        JOIN "unidades" u ON u."Id" = sc."UnidadId" AND u."EstadoAuditoria" = TRUE
        LEFT JOIN "propietarios" p ON p."Id" = u."PropietarioId" AND p."EstadoAuditoria" = TRUE
        LEFT JOIN "inquilinos" i ON i."Id" = u."InquilinoId" AND i."EstadoAuditoria" = TRUE
        WHERE sc."EstadoAuditoria" = TRUE
          AND {edificio_filter}
    ) t
    WHERE {outer_where}
    ORDER BY t."Periodo" ASC NULLS LAST
    """
    rows = fetch_all(sql, tuple(params) if params else None)
    for r in rows:
        if r.get("Monto") is not None:
            r["Monto"] = float(r["Monto"])
        if r.get("DiasVencido") is not None:
            r["DiasVencido"] = int(r["DiasVencido"])
    return rows


@router.get("/resumen")
async def resumen_pagos(edificio_id: int = Query(None), user: dict = Depends(get_current_user)):
    from utils import calcular_morosidad
    mes_actual = datetime.now().strftime("%Y-%m")

    # Para master/administrador edificio_id es obligatorio
    if user["rol"] in ("master", "administrador") and not edificio_id:
        return {
            "total_pagado_mes": 0, "total_pendiente": 0,
            "cantidad_pendientes": 0, "total_mora": 0, "cantidad_morosos": 0
        }

    # Detectar unidades del usuario si es propietario/inquilino
    unidad_ids = None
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
        if prop:
            rows = fetch_all(
                'SELECT "Id", "EdificioId" FROM "unidades" WHERE "PropietarioId" = %s AND "EstadoAuditoria" = TRUE',
                (prop["Id"],)
            )
            if rows:
                unidad_ids = [r["Id"] for r in rows]
                if not edificio_id:
                    edificio_id = rows[0]["EdificioId"]
    elif user["rol"] == "inquilino":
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
        if inq:
            rows = fetch_all(
                """SELECT u."Id", u."EdificioId" FROM "unidades" u
                   WHERE u."Id" IN (
                        SELECT u."Id" FROM "unidades" u
                        WHERE u."InquilinoId" = %s AND u."EstadoAuditoria" = TRUE
                   ) AND u."EstadoAuditoria" = TRUE""",
                (inq["Id"],)
            )
            if rows:
                unidad_ids = [r["Id"] for r in rows]
                if not edificio_id:
                    edificio_id = rows[0]["EdificioId"]

    # Si aún no hay edificio_id, devolver ceros
    if not edificio_id:
        return {
            "total_pagado_mes": 0, "total_pendiente": 0,
            "cantidad_pendientes": 0, "total_mora": 0, "cantidad_morosos": 0
        }

    unidad_filter = ""
    params_extra = []
    if unidad_ids:
        placeholders = ",".join(["%s"] * len(unidad_ids))
        unidad_filter = f' AND u."Id" IN ({placeholders})'
        params_extra = unidad_ids

    total_pagado = fetch_one(
        f"""SELECT COALESCE(SUM(p."MontoPagado"), 0) as "TotalPagado"
           FROM "pagos" p
           JOIN "unidades" u ON u."Id" = p."UnidadId" AND u."EstadoAuditoria" = TRUE
           WHERE u."EdificioId" = %s
             AND p."FechaAuditoria"::TEXT LIKE %s
             AND p."EstadoAuditoria" = TRUE
             {unidad_filter}""",
        tuple([edificio_id, f"{mes_actual}%"] + params_extra)
    )

    pendientes = fetch_one(
        f"""SELECT COALESCE(SUM(sub."Monto"), 0) as "TotalPendiente",
                  COUNT(*) as "CantidadPendientes"
           FROM (
               SELECT edu."MontoCargado" as "Monto"
               FROM "expensas_detalle_unidad" edu
               JOIN "unidades" u ON u."Id" = edu."UnidadId" AND u."EstadoAuditoria" = TRUE
               WHERE u."EdificioId" = %s
                 AND edu."EstadoPago" = 'pendiente'
                 AND edu."EstadoAuditoria" = TRUE
                 {unidad_filter}
               UNION ALL
               SELECT ce."Monto" as "Monto"
               FROM "cargos_extra_unidad" ceu
               JOIN "cargos_extraordinarios" ce ON ce."Id" = ceu."CargoId"
               JOIN "unidades" u ON u."Id" = ceu."UnidadId" AND u."EstadoAuditoria" = TRUE
               WHERE u."EdificioId" = %s
                 AND ceu."EstadoPago" = 'pendiente'
                 AND ceu."EstadoAuditoria" = TRUE
                 AND ce."EstadoAuditoria" = TRUE
                 {unidad_filter}
               UNION ALL
               SELECT sc."MontoCargado" as "Monto"
               FROM "servicios_cargos" sc
               JOIN "servicios_lecturas" sl ON sl."Id" = sc."LecturaId"
               JOIN "unidades" u ON u."Id" = sc."UnidadId" AND u."EstadoAuditoria" = TRUE
               WHERE u."EdificioId" = %s
                 AND sc."EstadoPago" = 'pendiente'
                 AND sc."EstadoAuditoria" = TRUE
                 {unidad_filter}
           ) sub""",
        tuple(([edificio_id] + (params_extra or [])) * 3)
    )

    morosos = calcular_morosidad(edificio_id, datetime.now().strftime("%Y-%m-%d"), unidad_ids)
    total_mora = sum(float(r.get("Monto", 0)) for r in morosos) if morosos else 0

    return {
        "total_pagado_mes": float(total_pagado["TotalPagado"]) if total_pagado else 0,
        "total_pendiente": float(pendientes["TotalPendiente"]) if pendientes else 0,
        "cantidad_pendientes": pendientes["CantidadPendientes"] if pendientes else 0,
        "total_mora": total_mora,
        "cantidad_morosos": len(morosos) if morosos else 0
    }


@router.get("/reporte-recibos")
async def reporte_recibos(
    edificio_id: int = Query(...),
    periodo: Optional[str] = Query(None, pattern="^\\d{4}-\\d{2}$"),
    formato: Optional[str] = Query("json", pattern="^(json|pdf)$"),
    user: dict = Depends(get_current_user)
):
    from jinja2 import Environment, FileSystemLoader
    import subprocess
    import tempfile

    edificio = fetch_one(
        'SELECT "Id", "Nombre", "Direccion" FROM "edificios" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (edificio_id,)
    )
    if not edificio:
        raise HTTPException(status_code=404, detail="Edificio no encontrado")

    conditions = ['p."EstadoAuditoria" = TRUE', 'u."EdificioId" = %s']
    params = [edificio_id]

    if periodo:
        conditions.append('TO_CHAR(r."FechaEmision", \'YYYY-MM\') = %s')
        params.append(periodo)

    where = " AND ".join(conditions)

    rows = fetch_all(
        f"""SELECT r."Id" as "ReciboId", r."NumeroCorrelativo", r."FechaEmision",
                  r."DetalleJson", r."MontoTotal",
                  p."Id" as "PagoId", p."FechaPago", p."MontoPagado", p."ConceptoTipo",
                  p."MetodoPago", p."UnidadId",
                  u."NombreUnidad", u."Tipo" as "UnidadTipo",
                  COALESCE(pr."NombreCompleto", 'Desconocido') as "Propietario"
           FROM "recibos" r
           JOIN "pagos" p ON p."ReciboId" = r."Id" AND p."EstadoAuditoria" = TRUE
           JOIN "unidades" u ON u."Id" = p."UnidadId" AND u."EstadoAuditoria" = TRUE
           LEFT JOIN "propietarios" pr ON pr."Id" = u."PropietarioId" AND pr."EstadoAuditoria" = TRUE
           WHERE {where}
           ORDER BY r."Id" DESC, p."Id" ASC""",
        tuple(params)
    )

    if not rows:
        if formato == "pdf":
            raise HTTPException(status_code=404, detail="No hay recibos para exportar")
        return {"edificio_nombre": edificio["Nombre"], "recibos": [], "gran_total": 0}

    # Group by recibo
    recibos_map = {}
    for r in rows:
        rid = r["ReciboId"]
        if rid not in recibos_map:
            detalle = r.get("DetalleJson")
            if isinstance(detalle, str):
                try:
                    detalle = json.loads(detalle)
                except json.JSONDecodeError:
                    detalle = {}
            items = []
            if isinstance(detalle, dict) and "items" in detalle:
                items = detalle["items"]
            elif isinstance(detalle, list):
                items = detalle

            recibos_map[rid] = {
                "recibo_id": rid,
                "numero_correlativo": f"{edificio['Nombre']} REC-{r['NumeroCorrelativo']}",
                "fecha_emision": r["FechaEmision"].isoformat() if hasattr(r["FechaEmision"], 'isoformat') else str(r["FechaEmision"]),
                "monto_total": float(r["MontoTotal"]),
                "conceptos": [],
                "pagos": []
            }
        recibos_map[rid]["pagos"].append({
            "pago_id": r["PagoId"],
            "unidad_id": r["UnidadId"],
            "unidad_nombre": r["NombreUnidad"] or f"#{r['UnidadId']}",
            "unidad_tipo": r["UnidadTipo"],
            "propietario": r["Propietario"],
            "concepto_tipo": r["ConceptoTipo"],
            "monto": float(r["MontoPagado"]),
            "metodo_pago": r["MetodoPago"],
            "fecha_pago": r["FechaPago"].isoformat() if hasattr(r["FechaPago"], 'isoformat') else str(r["FechaPago"])
        })

    # Build conceptos from DetalleJson items
    for rid, rec in recibos_map.items():
        first_row = next((r for r in rows if r["ReciboId"] == rid), None)
        if first_row:
            detalle = first_row.get("DetalleJson")
            if isinstance(detalle, str):
                try:
                    detalle = json.loads(detalle)
                except json.JSONDecodeError:
                    detalle = {}
            items = []
            if isinstance(detalle, dict) and "items" in detalle:
                items = detalle["items"]
            elif isinstance(detalle, list):
                items = detalle
            rec["conceptos"] = items

    recibos_list = sorted(recibos_map.values(), key=lambda x: x["recibo_id"], reverse=True)
    gran_total = sum(rec["monto_total"] for rec in recibos_list)

    if formato == "pdf":
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        conceptos_pdf = []
        for rec in recibos_list:
            conceptos_pdf.append({
                "unidad_nombre": f"Recibo {rec['numero_correlativo']}",
                "concepto": f"{len(rec['pagos'])} pago(s)",
                "periodo": "",
                "monto": f"Bs {rec['monto_total']:,.2f}"
            })
        for pago in recibos_list[-1]["pagos"] if recibos_list else []:
            pass  # detailed breakdown per pago

        datos = {
            "edificio_id": edificio_id,
            "edificio_nombre": edificio["Nombre"],
            "edificio_direccion": edificio.get("Direccion", "") or "",
            "numero_correlativo": f"RECIBOS-{timestamp}",
            "correlativo_num": 0,
            "fecha_emision": datetime.now().strftime("%d/%m/%Y %H:%M"),
            "unidad_id": "-",
            "unidad_tipo": "REPORTE GENERAL DE RECIBOS",
            "propietario": "-",
            "inquilino": "-",
            "conceptos": conceptos_pdf,
            "monto_total": f"Bs {gran_total:,.2f}",
            "metodo_pago": "Varios",
            "fecha_pago": datetime.now().strftime("%Y-%m-%d")
        }

        filename = f"reporte_recibos_{edificio_id}_{timestamp}.pdf"
        try:
            template_dir = Path(__file__).resolve().parent.parent / "templates"
            env = Environment(loader=FileSystemLoader(str(template_dir)))
            template = env.get_template("recibo_template.html")
            html_content = template.render(**datos)

            reportes_dir = Path("storage/reportes").resolve()
            reportes_dir.mkdir(parents=True, exist_ok=True)
            filepath = reportes_dir / filename

            with tempfile.NamedTemporaryFile(suffix='.html', delete=False, mode='w', encoding='utf-8') as f:
                f.write(html_content)
                html_path = f.name

            try:
                from utils import CHROME_PATH
                subprocess.run(
                    [CHROME_PATH, '--headless', '--disable-gpu', f'--print-to-pdf={filepath}', html_path],
                    check=True, capture_output=True, timeout=30
                )
            finally:
                Path(html_path).unlink(missing_ok=True)

            ruta = str(filepath)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Error al generar PDF: {e}")

        rel_path = "storage/reportes/" + filename
        return {
            "success": True,
            "tipo": "pdf",
            "filename": filename,
            "ruta": rel_path,
            "registros": len(rows)
        }

    return {
        "edificio_nombre": edificio["Nombre"],
        "recibos": recibos_list,
        "gran_total": gran_total
    }


@router.get("/reporte-pendientes")
async def reporte_pendientes(
    edificio_id: int = Query(...),
    formato: str = Query("json", pattern="^(json|csv|pdf)$"),
    tipo: Optional[str] = Query(None, pattern="^(expensa|cargo_extra|servicio)$"),
    user: dict = Depends(get_current_user)
):
    from utils import exportar_csv
    from jinja2 import Environment, FileSystemLoader
    import subprocess
    import tempfile

    edificio = fetch_one(
        'SELECT "Id", "Nombre", "Direccion" FROM "edificios" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (edificio_id,)
    )
    if not edificio:
        raise HTTPException(status_code=404, detail="Edificio no encontrado")

    tipo_filter = ""
    params_t = []
    if tipo:
        tipo_filter = ' AND t."ConceptoTipo" = %s'
        params_t.append(tipo)

    sql = f"""
        SELECT t."Id", t."UnidadId", t."ConceptoTipo", t."ConceptoLabel",
               t."Periodo", t."Monto",
               t."NombreUnidad", t."Propietario", t."Inquilino", t."Contacto"
        FROM (
            -- Expensas
            SELECT
                edu."Id", edu."UnidadId",
                'expensa' as "ConceptoTipo",
                ec."Nombre" as "ConceptoLabel",
                ep."Periodo", edu."MontoCargado" as "Monto",
                u."NombreUnidad", COALESCE(p."NombreCompleto", '') as "Propietario",
                COALESCE(i."NombreCompleto", '-') as "Inquilino",
                COALESCE(i."Contacto", p."Contacto", '') as "Contacto"
            FROM "expensas_detalle_unidad" edu
            JOIN "expensas_periodo" ep ON ep."Id" = edu."ExpensaPeriodoId"
            JOIN "expensas_config" ec ON ec."Id" = ep."ExpensaConfigId"
            JOIN "unidades" u ON u."Id" = edu."UnidadId" AND u."EstadoAuditoria" = TRUE
            LEFT JOIN "propietarios" p ON p."Id" = u."PropietarioId" AND p."EstadoAuditoria" = TRUE
            LEFT JOIN "inquilinos" i ON i."Id" = u."InquilinoId" AND i."EstadoAuditoria" = TRUE
            WHERE edu."EstadoPago" = 'pendiente' AND edu."EstadoAuditoria" = TRUE
              AND u."EdificioId" = %s

            UNION ALL

            -- Cargos extra
            SELECT
                ceu."Id", ceu."UnidadId",
                'cargo_extra' as "ConceptoTipo",
                ce."Concepto" as "ConceptoLabel",
                ce."PeriodoAplicacion" as "Periodo",
                ce."Monto",
                u."NombreUnidad", COALESCE(p."NombreCompleto", '') as "Propietario",
                COALESCE(i."NombreCompleto", '-') as "Inquilino",
                COALESCE(i."Contacto", p."Contacto", '') as "Contacto"
            FROM "cargos_extra_unidad" ceu
            JOIN "cargos_extraordinarios" ce ON ce."Id" = ceu."CargoId"
            JOIN "unidades" u ON u."Id" = ceu."UnidadId" AND u."EstadoAuditoria" = TRUE
            LEFT JOIN "propietarios" p ON p."Id" = u."PropietarioId" AND p."EstadoAuditoria" = TRUE
            LEFT JOIN "inquilinos" i ON i."Id" = u."InquilinoId" AND i."EstadoAuditoria" = TRUE
            WHERE ceu."EstadoPago" = 'pendiente' AND ceu."EstadoAuditoria" = TRUE
              AND u."EdificioId" = %s

            UNION ALL

            -- Servicios
            SELECT
                sc."Id", sc."UnidadId",
                'servicio' as "ConceptoTipo",
                sl."TipoServicio" as "ConceptoLabel",
                sl."Periodo",
                sc."MontoCargado" as "Monto",
                u."NombreUnidad", COALESCE(p."NombreCompleto", '') as "Propietario",
                COALESCE(i."NombreCompleto", '-') as "Inquilino",
                COALESCE(i."Contacto", p."Contacto", '') as "Contacto"
            FROM "servicios_cargos" sc
            JOIN "servicios_lecturas" sl ON sl."Id" = sc."LecturaId"
            JOIN "unidades" u ON u."Id" = sc."UnidadId" AND u."EstadoAuditoria" = TRUE
            LEFT JOIN "propietarios" p ON p."Id" = u."PropietarioId" AND p."EstadoAuditoria" = TRUE
            LEFT JOIN "inquilinos" i ON i."Id" = u."InquilinoId" AND i."EstadoAuditoria" = TRUE
            WHERE sc."EstadoPago" = 'pendiente' AND sc."EstadoAuditoria" = TRUE
              AND u."EdificioId" = %s
        ) t
        WHERE 1=1 {tipo_filter}
        ORDER BY t."Periodo" ASC NULLS LAST, t."NombreUnidad" ASC
    """
    params = [edificio_id, edificio_id, edificio_id] + params_t
    rows = fetch_all(sql, tuple(params))

    for r in rows:
        if r.get("Monto") is not None:
            r["Monto"] = float(r["Monto"])

    if not rows:
        if formato == "json":
            return {"edificio_nombre": edificio["Nombre"], "pendientes": [], "total_pendiente": 0}
        raise HTTPException(status_code=404, detail="No hay deudas pendientes para exportar")

    total_pendiente = sum(r["Monto"] for r in rows)

    if formato == "json":
        return {
            "edificio_nombre": edificio["Nombre"],
            "pendientes": rows,
            "total_pendiente": total_pendiente
        }

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    if formato == "csv":
        campos = ["UnidadId", "NombreUnidad", "Propietario", "Inquilino", "ConceptoTipo", "ConceptoLabel", "Periodo", "Monto", "Contacto"]
        data_limpia = []
        for r in rows:
            data_limpia.append({k: r.get(k, "") for k in campos})
        filename = f"pendientes_{edificio_id}_{timestamp}.csv"
        ruta = exportar_csv(data_limpia, filename)

        rel_path = "storage/reportes/" + filename
        return {
            "success": True,
            "tipo": "csv",
            "filename": filename,
            "ruta": rel_path,
            "registros": len(rows),
            "total_pendiente": total_pendiente
        }

    if formato == "pdf":
        conceptos = []
        for r in rows:
            concepto_label = r.get("ConceptoLabel") or r["ConceptoTipo"]
            conceptos.append({
                "unidad_nombre": r.get("NombreUnidad") or f"#{r['UnidadId']}",
                "concepto": f"[{r['ConceptoTipo']}] {concepto_label}",
                "periodo": r.get("Periodo") or "—",
                "monto": f"Bs {r['Monto']:,.2f}"
            })

        datos = {
            "edificio_id": edificio_id,
            "edificio_nombre": edificio["Nombre"],
            "edificio_direccion": edificio.get("Direccion", "") or "",
            "numero_correlativo": f"PENDIENTES-{timestamp}",
            "correlativo_num": 0,
            "fecha_emision": datetime.now().strftime("%d/%m/%Y %H:%M"),
            "unidad_id": "-",
            "unidad_tipo": "REPORTE DE DEUDAS PENDIENTES",
            "propietario": "-",
            "inquilino": "-",
            "conceptos": conceptos,
            "monto_total": f"Bs {total_pendiente:,.2f}",
            "metodo_pago": "Pendiente",
            "fecha_pago": datetime.now().strftime("%Y-%m-%d")
        }

        filename = f"pendientes_{edificio_id}_{timestamp}.pdf"
        try:
            template_dir = Path(__file__).resolve().parent.parent / "templates"
            env = Environment(loader=FileSystemLoader(str(template_dir)))
            template = env.get_template("recibo_template.html")
            html_content = template.render(**datos)

            reportes_dir = Path("storage/reportes").resolve()
            reportes_dir.mkdir(parents=True, exist_ok=True)
            filepath = reportes_dir / filename

            with tempfile.NamedTemporaryFile(suffix='.html', delete=False, mode='w', encoding='utf-8') as f:
                f.write(html_content)
                html_path = f.name

            try:
                from utils import CHROME_PATH
                subprocess.run(
                    [CHROME_PATH, '--headless', '--disable-gpu', f'--print-to-pdf={filepath}', html_path],
                    check=True, capture_output=True, timeout=30
                )
            finally:
                Path(html_path).unlink(missing_ok=True)

            ruta = str(filepath)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Error al generar PDF: {e}")

        rel_path = "storage/reportes/" + filename
        return {
            "success": True,
            "tipo": "pdf",
            "filename": filename,
            "ruta": rel_path,
            "registros": len(rows),
            "total_pendiente": total_pendiente
        }
