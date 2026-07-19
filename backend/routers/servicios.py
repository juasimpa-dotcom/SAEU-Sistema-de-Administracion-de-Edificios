from fastapi import APIRouter, Depends, HTTPException, status, Query, Request
from database import fetch_one, fetch_all, execute, get_db_cursor
from auth import get_current_user
from utils import log_auditoria, redondear_monto
from schemas import (
    ServicioLecturaCreate, ServicioLecturaUpdate,
    ServicioLecturaUnidadCreate, ServicioUnidadParticipacionUpdate,
    ServicioCargoRegistrarPago, ConfirmarComunRequest,
    ServicioConfigUpdate, ServicioParticipacionUpdate,
    BatchParticipacionUpdate, ServicioPagoMultiple,
    CalcularCargosRequest
)
import logging
from decimal import Decimal
from datetime import datetime
import json

logger = logging.getLogger(__name__)

router = APIRouter()

TIPO_SERVICIOS = ("agua", "luz", "gas")
METODOS_CARGO = ("medidores_individuales", "prorrateo_unidades", "prorrateo_personas")


def _check_edificio(edificio_id: int):
    ed = fetch_one(
        'SELECT "Id", "Nombre" FROM "edificios" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (edificio_id,)
    )
    if not ed:
        raise HTTPException(status_code=404, detail="Edificio no encontrado")
    return ed


def _check_lectura_or_404(lectura_id: int):
    lect = fetch_one(
        'SELECT * FROM "servicios_lecturas" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (lectura_id,)
    )
    if not lect:
        raise HTTPException(status_code=404, detail="Lectura no encontrada")
    return lect


# ==========================================
# CONFIGURACIÓN POR EDIFICIO
# ==========================================

@router.get("/config/{edificio_id}")
async def get_config(edificio_id: int, user: dict = Depends(get_current_user)):
    _check_edificio(edificio_id)
    rows = fetch_all(
        'SELECT "TipoServicio", "Activo" FROM "servicios_config" WHERE "EdificioId" = %s AND "EstadoAuditoria" = TRUE',
        (edificio_id,)
    )
    config_map = {r["TipoServicio"]: {"activo": r["Activo"]} for r in rows}
    for t in TIPO_SERVICIOS:
        if t not in config_map:
            config_map[t] = {"activo": True}

    # Get building's ServiciosConfig for method configuration
    edificio = fetch_one(
        'SELECT "ServiciosConfig", "MetodosCalculo" FROM "edificios" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (edificio_id,)
    )
    servicios_config = edificio.get("ServiciosConfig") or {}
    metodos_calculo = edificio.get("MetodosCalculo") or ["personas", "superficie", "prorrateo", "consumo"]

    # Merge method config into each service
    for t in TIPO_SERVICIOS:
        sc = servicios_config.get(t, {})
        config_map[t]["metodo"] = sc.get("metodo", "individual")
        config_map[t]["activo"] = sc.get("activo", True)

    tiene_medidores = fetch_one(
        """SELECT COUNT(*) as cnt FROM "unidades"
           WHERE "EdificioId" = %s AND "EstadoAuditoria" = TRUE
             AND ("TieneMedidorAgua" = TRUE OR "TieneMedidorLuz" = TRUE OR "TieneMedidorGas" = TRUE)""",
        (edificio_id,)
    )
    return {
        "edificio_id": edificio_id,
        "servicios": config_map,
        "metodos_calculo": metodos_calculo,
        "tiene_unidades_con_medidor": (tiene_medidores["cnt"] if tiene_medidores else 0) > 0
    }


@router.put("/config/{edificio_id}")
async def update_config(edificio_id: int, data: ServicioConfigUpdate, user: dict = Depends(get_current_user)):
    _check_edificio(edificio_id)
    for tipo, cfg in data.servicios.items():
        if tipo not in TIPO_SERVICIOS:
            continue
        execute(
            """INSERT INTO "servicios_config" ("EdificioId", "TipoServicio", "Activo", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
               VALUES (%s, %s, %s, TRUE, %s, NOW())
               ON CONFLICT ("EdificioId", "TipoServicio")
               DO UPDATE SET "Activo" = %s, "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW()""",
            (edificio_id, tipo, cfg.get("activo", True), user["username"],
             cfg.get("activo", True), user["username"])
        )
    return {"success": True}


# ==========================================
# LECTURAS DEL EDIFICIO
# ==========================================

@router.get("/lecturas")
async def list_lecturas(
    edificio_id: int = Query(None),
    tipo_servicio: str = Query(None),
    periodo: str = Query(None),
    user: dict = Depends(get_current_user)
):
    conditions = ['sl."EstadoAuditoria" = TRUE']
    params = []
    if edificio_id:
        conditions.append('sl."EdificioId" = %s')
        params.append(edificio_id)
    if tipo_servicio:
        conditions.append('sl."TipoServicio" = %s')
        params.append(tipo_servicio)
    if periodo:
        conditions.append('sl."Periodo" = %s')
        params.append(periodo)

    where = " AND ".join(conditions)
    rows = fetch_all(
        f"""SELECT sl."Id", sl."EdificioId", sl."TipoServicio", sl."Periodo",
                   sl."LecturaAnterior", sl."LecturaActual", sl."ConsumoTotal",
                   sl."MontoTotal", sl."TarifaCalculada", sl."MetodoCargo",
                   sl."Estado", sl."FechaAuditoria",
                   e."Nombre" as "EdificioNombre"
            FROM "servicios_lecturas" sl
            JOIN "edificios" e ON e."Id" = sl."EdificioId"
            WHERE {where}
            ORDER BY sl."Periodo" DESC, sl."TipoServicio" """,
        tuple(params) if params else None
    )
    for r in rows:
        for k in ("LecturaAnterior", "LecturaActual", "ConsumoTotal", "MontoTotal", "TarifaCalculada"):
            if r.get(k) is not None:
                r[k] = float(r[k])
    return rows


@router.post("/lecturas", status_code=status.HTTP_201_CREATED)
async def create_lectura(data: ServicioLecturaCreate, request: Request, user: dict = Depends(get_current_user)):
    edificio = _check_edificio(data.edificio_id)

    # Validate service is active in building config
    edificio_full = fetch_one(
        'SELECT "ServiciosConfig" FROM "edificios" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (data.edificio_id,)
    )
    servicios_config = edificio_full.get("ServiciosConfig") or {}
    svc_cfg = servicios_config.get(data.tipo_servicio, {})
    if not svc_cfg.get("activo", True):
        raise HTTPException(status_code=400, detail=f"El servicio '{data.tipo_servicio}' no está activo en este edificio")

    tiene_general = data.lectura_anterior is not None and data.lectura_actual is not None
    if tiene_general:
        if data.lectura_actual < data.lectura_anterior:
            raise HTTPException(status_code=400, detail="La lectura actual no puede ser menor a la anterior")
        consumo = round(data.lectura_actual - data.lectura_anterior, 2)
        if consumo < 0:
            raise HTTPException(status_code=400, detail="La lectura actual no puede ser menor a la anterior")
        tarifa = redondear_monto(data.monto_total / consumo) if consumo > 0 else 0
    else:
        if data.lectura_anterior is not None or data.lectura_actual is not None:
            raise HTTPException(status_code=400, detail="Debe proporcionar ambas lecturas o ninguna")
        consumo = None
        tarifa = None

    existing = fetch_one(
        'SELECT "Id", "EstadoAuditoria" FROM "servicios_lecturas" WHERE "EdificioId" = %s AND "TipoServicio" = %s AND "Periodo" = %s',
        (data.edificio_id, data.tipo_servicio, data.periodo)
    )
    if existing:
        if not existing["EstadoAuditoria"]:
            raise HTTPException(status_code=409, detail=f"Ya existe un registro eliminado de {data.tipo_servicio} para {data.periodo}. Restáurelo o seleccione otro período.")
        raise HTTPException(status_code=409, detail=f"Ya existe una lectura de {data.tipo_servicio} para {data.periodo}")

    new_id = execute(
        """INSERT INTO "servicios_lecturas"
           ("EdificioId", "TipoServicio", "Periodo", "LecturaAnterior", "LecturaActual",
            "ConsumoTotal", "MontoTotal", "TarifaCalculada", "MetodoCargo",
            "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE, %s, NOW()) RETURNING "Id" """,
        (data.edificio_id, data.tipo_servicio, data.periodo,
         data.lectura_anterior, data.lectura_actual, consumo, data.monto_total,
         tarifa, data.metodo_cargo, user["username"]),
        return_id=True
    )

    ip = request.client.host if request.client else None
    log_auditoria("servicios_lecturas", "CREATE", user["id"], user["username"], new_id,
                  datos_nuevos=data.dict(), ip=ip)

    result = fetch_one('SELECT * FROM "servicios_lecturas" WHERE "Id" = %s', (new_id,))
    for k in ("LecturaAnterior", "LecturaActual", "ConsumoTotal", "MontoTotal", "TarifaCalculada"):
        if result.get(k) is not None:
            result[k] = float(result[k])
    return result


@router.get("/lecturas/{lectura_id}")
async def get_lectura(lectura_id: int, user: dict = Depends(get_current_user)):
    result = _check_lectura_or_404(lectura_id)
    for k in ("LecturaAnterior", "LecturaActual", "ConsumoTotal", "MontoTotal", "TarifaCalculada"):
        if result.get(k) is not None:
            result[k] = float(result[k])
    return result


@router.put("/lecturas/{lectura_id}")
async def update_lectura(lectura_id: int, data: ServicioLecturaUpdate, request: Request, user: dict = Depends(get_current_user)):
    old = _check_lectura_or_404(lectura_id)

    fields = []
    params = []

    la = old["LecturaAnterior"]
    lc = old["LecturaActual"]
    mt = old["MontoTotal"]
    mc = old["MetodoCargo"]

    if data.lectura_anterior is not None:
        la = data.lectura_anterior
        fields.append('"LecturaAnterior" = %s')
        params.append(la)
    if data.lectura_actual is not None:
        lc = data.lectura_actual
        fields.append('"LecturaActual" = %s')
        params.append(lc)
    if data.monto_total is not None:
        mt = data.monto_total
        fields.append('"MontoTotal" = %s')
        params.append(mt)
    if data.metodo_cargo is not None:
        mc = data.metodo_cargo
        fields.append('"MetodoCargo" = %s')
        params.append(mc)

    if not fields:
        raise HTTPException(status_code=400, detail="No hay campos para actualizar")

    tiene_general = la is not None and lc is not None
    if tiene_general:
        if lc < la:
            raise HTTPException(status_code=400, detail="La lectura actual no puede ser menor a la anterior")
        consumo = round(lc - la, 2)
        tarifa = redondear_monto(mt / consumo) if consumo > 0 else 0
        fields.append('"ConsumoTotal" = %s')
        params.append(consumo)
        fields.append('"TarifaCalculada" = %s')
        params.append(tarifa)
    else:
        fields.append('"ConsumoTotal" = NULL')
        fields.append('"TarifaCalculada" = NULL')
    fields.append('"UsuarioAuditoria" = %s')
    params.append(user["username"])
    fields.append('"FechaAuditoria" = NOW()')

    query = f'UPDATE "servicios_lecturas" SET {", ".join(fields)} WHERE "Id" = %s AND "EstadoAuditoria" = TRUE'
    params.append(lectura_id)
    execute(query, tuple(params))

    ip = request.client.host if request.client else None
    log_auditoria("servicios_lecturas", "UPDATE", user["id"], user["username"], lectura_id,
                  datos_previos={k: float(old[k]) if isinstance(old[k], Decimal) else old[k] for k in ("LecturaAnterior", "LecturaActual", "MontoTotal", "MetodoCargo")},
                  datos_nuevos=data.dict(exclude_none=True), ip=ip)

    result = fetch_one('SELECT * FROM "servicios_lecturas" WHERE "Id" = %s', (lectura_id,))
    for k in ("LecturaAnterior", "LecturaActual", "ConsumoTotal", "MontoTotal", "TarifaCalculada"):
        if result.get(k) is not None:
            result[k] = float(result[k])
    return result


@router.delete("/lecturas/{lectura_id}")
async def delete_lectura(lectura_id: int, request: Request, user: dict = Depends(get_current_user)):
    old = _check_lectura_or_404(lectura_id)
    execute(
        'UPDATE "servicios_lecturas" SET "EstadoAuditoria" = FALSE, "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW() WHERE "Id" = %s',
        (user["username"], lectura_id)
    )
    ip = request.client.host if request.client else None
    log_auditoria("servicios_lecturas", "DELETE", user["id"], user["username"], lectura_id, ip=ip)
    return {"message": "Lectura eliminada", "id": lectura_id}


# ==========================================
# LECTURAS INDIVIDUALES POR UNIDAD
# ==========================================

@router.get("/lecturas/{lectura_id}/unidades")
async def get_lectura_unidades(lectura_id: int, user: dict = Depends(get_current_user)):
    lectura = _check_lectura_or_404(lectura_id)

    unidades = fetch_all(
        """SELECT u."Id", u."NombreUnidad", u."Tipo", u."TieneMedidorAgua", u."TieneMedidorLuz", u."TieneMedidorGas", u."NumHabitantes",
                  COALESCE(p."NombreCompleto", '') as "Propietario",
                  slu."Id" as "LecturaUnidadId", slu."LecturaAnterior", slu."LecturaActual",
                  slu."FechaLecturaActual",
                  suc."ParticipaProrrateo"
           FROM "unidades" u
           LEFT JOIN "propietarios" p ON p."Id" = u."PropietarioId" AND p."EstadoAuditoria" = TRUE
           LEFT JOIN "servicios_lecturas_unidad" slu ON slu."LecturaId" = %s AND slu."UnidadId" = u."Id" AND slu."EstadoAuditoria" = TRUE
           LEFT JOIN "servicios_unidad_config" suc ON suc."UnidadId" = u."Id"
               AND suc."TipoServicio" = %s AND suc."EstadoAuditoria" = TRUE
           WHERE u."EdificioId" = %s AND u."EstadoAuditoria" = TRUE
           ORDER BY u."Id" """,
        (lectura_id, lectura["TipoServicio"], lectura["EdificioId"])
    )

    previous_readings = fetch_all(
        """SELECT slu."UnidadId", slu."LecturaActual", slu."FechaLecturaActual"
           FROM "servicios_lecturas_unidad" slu
           JOIN "servicios_lecturas" sl ON sl."Id" = slu."LecturaId"
           WHERE sl."TipoServicio" = %s AND sl."EdificioId" = %s
             AND sl."Periodo" < %s AND sl."EstadoAuditoria" = TRUE
             AND slu."EstadoAuditoria" = TRUE AND slu."LecturaActual" IS NOT NULL
           ORDER BY sl."Periodo" DESC""",
        (lectura["TipoServicio"], lectura["EdificioId"], lectura["Periodo"])
    )
    prev_map = {}
    prev_date_map = {}
    for r in previous_readings:
        uid = r["UnidadId"]
        if uid not in prev_map:
            prev_map[uid] = float(r["LecturaActual"])
        if uid not in prev_date_map and r.get("FechaLecturaActual"):
            prev_date_map[uid] = str(r["FechaLecturaActual"])

    for u in unidades:
        for k in ("LecturaAnterior", "LecturaActual"):
            if u.get(k) is not None:
                u[k] = float(u[k])
        if u.get("FechaLecturaActual"):
            u["FechaLecturaActual"] = str(u["FechaLecturaActual"])
        u["ParticipaProrrateo"] = u["ParticipaProrrateo"] or False
        if u.get("LecturaAnterior") is None:
            u["LecturaAnterior"] = prev_map.get(u["Id"], None)
        u["FechaLecturaAnterior"] = prev_date_map.get(u["Id"], None)
    return unidades


@router.post("/lecturas/{lectura_id}/unidades")
async def save_lectura_unidades(lectura_id: int, data_list: list[ServicioLecturaUnidadCreate], request: Request, user: dict = Depends(get_current_user)):
    lectura = _check_lectura_or_404(lectura_id)

    for item in data_list:
        existe = fetch_one(
            'SELECT "Id" FROM "servicios_lecturas_unidad" WHERE "LecturaId" = %s AND "UnidadId" = %s AND "EstadoAuditoria" = TRUE',
            (lectura_id, item.unidad_id)
        )
        fecha = item.fecha_lectura_actual
        if existe:
            execute(
                """UPDATE "servicios_lecturas_unidad"
                   SET "LecturaAnterior" = %s, "LecturaActual" = %s,
                       "FechaLecturaActual" = %s, "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW()
                   WHERE "Id" = %s""",
                (item.lectura_anterior, item.lectura_actual, fecha, user["username"], existe["Id"])
            )
        else:
            execute(
                """INSERT INTO "servicios_lecturas_unidad"
                   ("LecturaId", "UnidadId", "LecturaAnterior", "LecturaActual", "FechaLecturaActual",
                    "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
                   VALUES (%s, %s, %s, %s, %s, TRUE, %s, NOW())""",
                (lectura_id, item.unidad_id, item.lectura_anterior, item.lectura_actual, fecha, user["username"])
            )

    ip = request.client.host if request.client else None
    log_auditoria("servicios_lecturas_unidad", "BATCH_UPSERT", user["id"], user["username"], lectura_id,
                  datos_nuevos={"count": len(data_list)}, ip=ip)

    return {"success": True, "actualizados": len(data_list)}


# ==========================================
# PARTICIPACIÓN DE UNIDADES
# ==========================================

@router.get("/unidades/{unidad_id}/participacion")
async def get_unidad_participacion(unidad_id: int, user: dict = Depends(get_current_user)):
    unidad = fetch_one(
        'SELECT "Id", "NombreUnidad", "EdificioId" FROM "unidades" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (unidad_id,)
    )
    if not unidad:
        raise HTTPException(status_code=404, detail="Unidad no encontrada")

    rows = fetch_all(
        'SELECT "TipoServicio", "ParticipaProrrateo" FROM "servicios_unidad_config" WHERE "UnidadId" = %s AND "EstadoAuditoria" = TRUE',
        (unidad_id,)
    )
    config_map = {r["TipoServicio"]: r["ParticipaProrrateo"] for r in rows}
    result = {}
    for t in TIPO_SERVICIOS:
        result[t] = config_map.get(t, False)
    return {"unidad_id": unidad_id, "participacion": result}


@router.put("/unidades/{unidad_id}/participacion")
async def update_unidad_participacion(unidad_id: int, data: ServicioParticipacionUpdate, request: Request, user: dict = Depends(get_current_user)):
    unidad = fetch_one(
        'SELECT "Id", "EdificioId" FROM "unidades" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (unidad_id,)
    )
    if not unidad:
        raise HTTPException(status_code=404, detail="Unidad no encontrada")

    for tipo, participa in data.participacion.items():
        if tipo not in TIPO_SERVICIOS:
            continue
        execute(
            """INSERT INTO "servicios_unidad_config" ("UnidadId", "TipoServicio", "ParticipaProrrateo", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
               VALUES (%s, %s, %s, TRUE, %s, NOW())
               ON CONFLICT ("UnidadId", "TipoServicio")
               DO UPDATE SET "ParticipaProrrateo" = %s, "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW()""",
            (unidad_id, tipo, participa, user["username"], participa, user["username"])
        )

    ip = request.client.host if request.client else None
    log_auditoria("servicios_unidad_config", "UPDATE", user["id"], user["username"], unidad_id,
                  datos_nuevos={"participacion": data.get("participacion", {})}, ip=ip)

    return {"success": True}


@router.put("/unidades/participacion/batch")
async def batch_update_participacion(data: BatchParticipacionUpdate, user: dict = Depends(get_current_user)):
    edificio_id = data.edificio_id
    tipo_servicio = data.tipo_servicio
    unidades = data.unidades

    for item in unidades:
        unidad_id = item.get("unidad_id")
        participa = item.get("participa", False)
        if not unidad_id:
            continue
        execute(
            """INSERT INTO "servicios_unidad_config" ("UnidadId", "TipoServicio", "ParticipaProrrateo", "UsuarioAuditoria", "FechaAuditoria")
               VALUES (%s, %s, %s, %s, CURRENT_TIMESTAMP)
               ON CONFLICT ("UnidadId", "TipoServicio")
               DO UPDATE SET "ParticipaProrrateo" = %s, "UsuarioAuditoria" = %s, "FechaAuditoria" = CURRENT_TIMESTAMP""",
            (unidad_id, tipo_servicio, participa, user["username"], participa, user["username"])
        )

    return {"success": True, "actualizados": len(unidades)}


@router.delete("/unidades/participacion/{edificio_id}/{tipo_servicio}")
async def reset_participacion(edificio_id: int, tipo_servicio: str, user: dict = Depends(get_current_user)):
    if tipo_servicio not in TIPO_SERVICIOS:
        raise HTTPException(status_code=400, detail=f"Tipo servicio inválido")
    _check_edificio(edificio_id)
    execute(
        """UPDATE "servicios_unidad_config" SET "EstadoAuditoria" = FALSE, "UsuarioAuditoria" = %s, "FechaAuditoria" = CURRENT_TIMESTAMP
           WHERE "UnidadId" IN (SELECT "Id" FROM "unidades" WHERE "EdificioId" = %s AND "EstadoAuditoria" = TRUE)
             AND "TipoServicio" = %s AND "EstadoAuditoria" = TRUE""",
        (user["username"], edificio_id, tipo_servicio)
    )
    return {"success": True, "mensaje": "Participación restablecida a valores por defecto"}


# ==========================================
# CÁLCULO DE CARGOS
# ==========================================

@router.post("/lecturas/{lectura_id}/calcular")
async def calcular_cargos(lectura_id: int, body: CalcularCargosRequest = None, request: Request = None, user: dict = Depends(get_current_user)):
    lectura = _check_lectura_or_404(lectura_id)
    metodo = lectura["MetodoCargo"]
    monto_total = float(lectura["MontoTotal"])
    tipo_servicio = lectura["TipoServicio"]
    edificio_id = lectura["EdificioId"]
    metodo_ajuste = body.metodo_ajuste if body else None

    if lectura["Estado"] == "calculado":
        raise HTTPException(status_code=409, detail="Esta lectura ya tiene cargos calculados")

    if metodo == "medidores_individuales":
        result = _calcular_medidores_individuales(lectura_id, edificio_id, tipo_servicio, monto_total, metodo_ajuste, user)
        return await _finalizar_calculo(lectura_id, result, metodo, monto_total, request, user)
    elif metodo == "prorrateo_unidades":
        cargos = _calcular_prorrateo_unidades(lectura_id, edificio_id, tipo_servicio, monto_total, user)
        return await _finalizar_calculo(lectura_id, {"cargos": cargos, "guardar": True}, metodo, monto_total, request, user)
    elif metodo == "prorrateo_personas":
        cargos = _calcular_prorrateo_personas(lectura_id, edificio_id, tipo_servicio, monto_total, user)
        return await _finalizar_calculo(lectura_id, {"cargos": cargos, "guardar": True}, metodo, monto_total, request, user)
    else:
        raise HTTPException(status_code=400, detail=f"Método '{metodo}' no implementado")


def _obtener_o_crear_config_comun(edificio_id: int, tipo_servicio: str, user: dict) -> dict:
    nombres = {"agua": "Agua Común", "luz": "Luz Común", "gas": "Gas Común"}
    config = fetch_one(
        """SELECT "Id", "Nombre", "MetodoCalculo", "TipoServicio"
           FROM "expensas_config"
           WHERE "EdificioId" = %s AND "TipoServicio" = %s AND "EstadoAuditoria" = TRUE""",
        (edificio_id, tipo_servicio)
    )
    if config:
        return config

    # Auto-create
    nombre = nombres.get(tipo_servicio, f"{tipo_servicio.capitalize()} Común")
    new_id = execute(
        """INSERT INTO "expensas_config"
           ("EdificioId", "Nombre", "MetodoCalculo", "PeriodoFrecuencia", "Activo",
            "TipoServicio", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
           VALUES (%s, %s, 'prorrateo', 'mensual', TRUE, %s, TRUE, %s, NOW()) RETURNING "Id" """,
        (edificio_id, nombre, tipo_servicio, user["username"]),
        return_id=True
    )
    return fetch_one(
        'SELECT "Id", "Nombre", "MetodoCalculo", "TipoServicio" FROM "expensas_config" WHERE "Id" = %s',
        (new_id,)
    )


async def _finalizar_calculo(lectura_id: int, result: dict, metodo: str, monto_total: float, request: Request, user: dict):
    if not result.get("guardar", False):
        # Check if there are comun configs available
        edificio_id = None
        config_comun = None
        try:
            lectura = _check_lectura_or_404(lectura_id)
            edificio_id = lectura["EdificioId"]
            tipo_servicio = lectura["TipoServicio"]
            config_comun = _obtener_o_crear_config_comun(edificio_id, tipo_servicio, user)
        except:
            pass

        ip = request.client.host if request and request.client else None
        log_auditoria("servicios_calcular", "CALCULATE_PHASE1", user["id"], user["username"], lectura_id,
                      datos_nuevos={"metodo": metodo, "diferencia": True}, ip=ip)
        return {
            "success": True,
            "lectura_id": lectura_id,
            "diferencia": True,
            "diferencia_m3": result.get("diferencia_m3"),
            "diferencia_monto": result.get("diferencia_monto"),
            "total_consumo_unidades": result.get("total_consumo_unidades"),
            "consumo_general": result.get("consumo_general"),
            "cargos_base": result.get("cargos_base"),
            "config_comun": config_comun
        }

    cargos = result["cargos"]
    for c in cargos:
        execute(
            """INSERT INTO "servicios_cargos" ("LecturaId", "UnidadId", "MontoCargado", "EstadoPago", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
               VALUES (%s, %s, %s, 'pendiente', TRUE, %s, NOW())
               ON CONFLICT ("LecturaId", "UnidadId")
               DO UPDATE SET "MontoCargado" = %s, "EstadoPago" = 'pendiente', "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW()""",
            (lectura_id, c["unidad_id"], c["monto"], user["username"], c["monto"], user["username"])
        )

    # If there's a pending diferencia, create comun expensa
    expensa_comun = None
    if result.get("diferencia") and result.get("diferencia_monto", 0) > 0:
        try:
            lectura = _check_lectura_or_404(lectura_id)
            edificio_id = lectura["EdificioId"]
            tipo_servicio = lectura["TipoServicio"]
            periodo = lectura["Periodo"]
            diferencia_monto = result["diferencia_monto"]
            metodo_distribucion = result.get("metodo_distribucion", "prorrateo")

            config_comun = _obtener_o_crear_config_comun(edificio_id, tipo_servicio, user)

            # Validate method against building config
            edificio_b = fetch_one(
                'SELECT "MetodosCalculo" FROM "edificios" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
                (edificio_id,)
            )
            metodos_permitidos = edificio_b.get("MetodosCalculo") or ["personas", "superficie", "prorrateo", "consumo"]
            if metodo_distribucion not in metodos_permitidos:
                raise HTTPException(status_code=400, detail=f"Método '{metodo_distribucion}' no está habilitado en el edificio")

            # Update config method to the chosen one
            execute(
                'UPDATE "expensas_config" SET "MetodoCalculo" = %s, "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW() WHERE "Id" = %s',
                (metodo_distribucion, user["username"], config_comun["Id"])
            )

            # Create expensa period
            expensa_periodo_id = execute(
                """INSERT INTO "expensas_periodo" ("ExpensaConfigId", "Periodo", "MontoTotalAplicado", "MetodoUsado", "Estado", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
                   VALUES (%s, %s, %s, %s, 'pendiente', TRUE, %s, NOW()) RETURNING "Id" """,
                (config_comun["Id"], periodo, diferencia_monto, metodo_distribucion, user["username"]),
                return_id=True
            )

            # Call the calculator
            from utils import (
                calcular_expensa_por_prorrateo,
                calcular_expensa_por_personas,
                calcular_expensa_por_superficie,
                calcular_expensa_por_consumo_servicio,
            )
            calc_map = {
                "prorrateo": calcular_expensa_por_prorrateo,
                "personas": calcular_expensa_por_personas,
                "superficie": calcular_expensa_por_superficie,
                "consumo_servicio": calcular_expensa_por_consumo_servicio,
            }
            calculadora = calc_map.get(metodo_distribucion)
            if calculadora:
                detalles = calculadora(
                    config_comun["Id"], expensa_periodo_id, periodo,
                    diferencia_monto, edificio_id, user["username"]
                )
                expensa_comun = {
                    "expensa_config_id": config_comun["Id"],
                    "expensa_periodo_id": expensa_periodo_id,
                    "nombre": config_comun["Nombre"],
                    "monto_total": diferencia_monto,
                    "metodo": metodo_distribucion,
                    "unidades": len(detalles) if detalles else 0
                }

            # Update servicios_lecturas with diferencia info
            execute(
                'UPDATE "servicios_lecturas" SET "DiferenciaMonto" = %s, "ComunGenerado" = TRUE, "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW() WHERE "Id" = %s',
                (diferencia_monto, user["username"], lectura_id)
            )
        except Exception as e:
            logger.warning(f"Error al crear expensa comun: {e}")

    execute(
        'UPDATE "servicios_lecturas" SET "Estado" = \'calculado\', "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW() WHERE "Id" = %s',
        (user["username"], lectura_id)
    )

    ip = request.client.host if request and request.client else None
    log_auditoria("servicios_calcular", "CALCULATE", user["id"], user["username"], lectura_id,
                  datos_nuevos={"metodo": metodo, "total_cargos": len(cargos), "unidades": cargos}, ip=ip)

    # Re-fetch cargos from DB to get proper column names (MontoCargado, Id, etc.)
    cargos = fetch_all(
        """SELECT sc."Id", sc."UnidadId", sc."MontoCargado", sc."EstadoPago",
                  u."NombreUnidad", u."Tipo" as "UnidadTipo",
                  COALESCE(p."NombreCompleto", '') as "Propietario"
           FROM "servicios_cargos" sc
           JOIN "unidades" u ON u."Id" = sc."UnidadId" AND u."EstadoAuditoria" = TRUE
           LEFT JOIN "propietarios" p ON p."Id" = u."PropietarioId" AND p."EstadoAuditoria" = TRUE
           WHERE sc."LecturaId" = %s AND sc."EstadoAuditoria" = TRUE
           ORDER BY u."Id" """,
        (lectura_id,)
    )
    for c in cargos:
        c["MontoCargado"] = float(c["MontoCargado"]) if c["MontoCargado"] else 0

    response = {
        "success": True,
        "lectura_id": lectura_id,
        "metodo": metodo,
        "total_monto": monto_total,
        "unidades_cargadas": len(cargos),
        "cargos": cargos
    }
    if expensa_comun:
        response["expensa_comun"] = expensa_comun
    return response


def _calcular_medidores_individuales(lectura_id: int, edificio_id: int, tipo_servicio: str,
                                     monto_total: float, metodo_ajuste: str, user: dict) -> dict:
    lectura = _check_lectura_or_404(lectura_id)
    tiene_general = lectura["LecturaAnterior"] is not None and lectura["LecturaActual"] is not None

    unidades_lectura = fetch_all(
        """SELECT slu."UnidadId", slu."LecturaAnterior", slu."LecturaActual",
                  u."TieneMedidorAgua", u."TieneMedidorLuz", u."TieneMedidorGas", u."NumHabitantes", COALESCE(u."M2", 0) as "M2"
           FROM "servicios_lecturas_unidad" slu
           JOIN "unidades" u ON u."Id" = slu."UnidadId"
           WHERE slu."LecturaId" = %s AND slu."EstadoAuditoria" = TRUE
             AND u."EdificioId" = %s AND u."EstadoAuditoria" = TRUE""",
        (lectura_id, edificio_id)
    )

    unidades_con_consumo = []
    for u in unidades_lectura:
        if u["LecturaAnterior"] is not None and u["LecturaActual"] is not None:
            consumo = float(u["LecturaActual"]) - float(u["LecturaAnterior"])
            if consumo > 0:
                unidades_con_consumo.append({
                    "unidad_id": u["UnidadId"],
                    "consumo": consumo,
                    "habitantes": u["NumHabitantes"] or 0,
                    "m2": float(u["M2"]) if u["M2"] else 0
                })

    if not unidades_con_consumo:
        raise HTTPException(status_code=400, detail="No hay lecturas individuales válidas para calcular")

    total_consumo = sum(u["consumo"] for u in unidades_con_consumo)

    # --- MODO 1: SIN LECTURA GENERAL (solo individual) ---
    if not tiene_general:
        tarifa = redondear_monto(monto_total / total_consumo)
        execute(
            'UPDATE "servicios_lecturas" SET "ConsumoTotal" = %s, "TarifaCalculada" = %s WHERE "Id" = %s',
            (total_consumo, tarifa, lectura_id)
        )
        cargos = []
        for u in unidades_con_consumo:
            cargo = redondear_monto(u["consumo"] * tarifa)
            cargos.append({"unidad_id": u["unidad_id"], "monto": cargo, "consumo": u["consumo"]})
        return {"cargos": cargos, "guardar": True}

    # --- MODO 2: CON LECTURA GENERAL ---
    consumo_general = float(lectura["ConsumoTotal"])
    tarifa = float(lectura["TarifaCalculada"]) if lectura["TarifaCalculada"] else redondear_monto(monto_total / consumo_general)

    # Calcular cargos base (proporcional al consumo)
    cargos = []
    for u in unidades_con_consumo:
        cargo = redondear_monto((u["consumo"] / total_consumo) * monto_total)
        cargos.append({
            "unidad_id": u["unidad_id"],
            "monto": cargo,
            "consumo": u["consumo"],
            "habitantes": u["habitantes"],
            "m2": u["m2"]
        })

    # Distribuir resto proporcionalmente entre unidades con medidor
    total_cargado = sum(c["monto"] for c in cargos)
    resto = redondear_monto(monto_total - total_cargado)
    if resto != 0:
        for i, c in enumerate(cargos):
            extra = redondear_monto((c["consumo"] / total_consumo) * resto)
            if i == 0:
                ajuste = redondear_monto(resto - sum(redondear_monto((cc["consumo"] / total_consumo) * resto) for cc in cargos))
                extra = redondear_monto(extra + ajuste)
            c["monto"] = redondear_monto(c["monto"] + extra)

    # Verificar diferencia con consumo general
    diferencia_m3 = round(consumo_general - total_consumo, 2)
    if diferencia_m3 > 0:
        diferencia_monto = redondear_monto(diferencia_m3 * tarifa)

        if metodo_ajuste is None:
            return {
                "guardar": False,
                "diferencia_m3": diferencia_m3,
                "diferencia_monto": diferencia_monto,
                "total_consumo_unidades": total_consumo,
                "consumo_general": consumo_general,
                "cargos_base": cargos
            }

        return {"cargos": cargos, "guardar": True, "diferencia": True, "diferencia_monto": diferencia_monto, "metodo_distribucion": metodo_ajuste}

    return {"cargos": cargos, "guardar": True}


def _calcular_prorrateo_unidades(lectura_id: int, edificio_id: int, tipo_servicio: str, monto_total: float, user: dict) -> list:
    unidades = fetch_all(
        """SELECT u."Id"
           FROM "unidades" u
           LEFT JOIN "servicios_unidad_config" suc ON suc."UnidadId" = u."Id"
               AND suc."TipoServicio" = %s AND suc."EstadoAuditoria" = TRUE
           WHERE u."EdificioId" = %s AND u."EstadoAuditoria" = TRUE
             AND (suc."ParticipaProrrateo" = TRUE OR suc."Id" IS NULL)""",
        (tipo_servicio, edificio_id)
    )

    if not unidades:
        raise HTTPException(status_code=400, detail="No hay unidades participantes para prorrateo")

    count = len(unidades)
    por_unidad = redondear_monto(monto_total / count)
    cargos = []
    for i, u in enumerate(unidades):
        monto = por_unidad
        if i == 0:
            ajuste = redondear_monto(monto_total - por_unidad * count)
            monto = redondear_monto(por_unidad + ajuste)
        cargos.append({"unidad_id": u["Id"], "monto": monto})

    return cargos


def _calcular_prorrateo_personas(lectura_id: int, edificio_id: int, tipo_servicio: str, monto_total: float, user: dict) -> list:
    unidades = fetch_all(
        """SELECT u."Id", COALESCE(u."NumHabitantes", 0) as "Habitantes"
           FROM "unidades" u
           LEFT JOIN "servicios_unidad_config" suc ON suc."UnidadId" = u."Id"
               AND suc."TipoServicio" = %s AND suc."EstadoAuditoria" = TRUE
           WHERE u."EdificioId" = %s AND u."EstadoAuditoria" = TRUE
             AND (suc."ParticipaProrrateo" = TRUE OR suc."Id" IS NULL)""",
        (tipo_servicio, edificio_id)
    )

    unidades_con_personas = [u for u in unidades if u["Habitantes"] > 0]
    if not unidades_con_personas:
        raise HTTPException(status_code=400, detail="No hay unidades con habitantes registrados para prorrateo por personas")

    total_habitantes = sum(u["Habitantes"] for u in unidades_con_personas)
    cargos = []
    for u in unidades_con_personas:
        cargo = redondear_monto((u["Habitantes"] / total_habitantes) * monto_total)
        cargos.append({"unidad_id": u["Id"], "monto": cargo, "habitantes": u["Habitantes"]})

    return cargos


# ==========================================
# CARGOS CALCULADOS
# ==========================================

@router.get("/lecturas/{lectura_id}/cargos")
async def get_cargos(lectura_id: int, user: dict = Depends(get_current_user)):
    _check_lectura_or_404(lectura_id)

    cargos = fetch_all(
        """SELECT sc."Id", sc."UnidadId", sc."MontoCargado", sc."EstadoPago",
                  sc."PagoId", sc."FechaAuditoria",
                  u."NombreUnidad", u."Tipo" as "UnidadTipo",
                  COALESCE(p."NombreCompleto", '') as "Propietario"
           FROM "servicios_cargos" sc
           JOIN "unidades" u ON u."Id" = sc."UnidadId" AND u."EstadoAuditoria" = TRUE
           LEFT JOIN "propietarios" p ON p."Id" = u."PropietarioId" AND p."EstadoAuditoria" = TRUE
           WHERE sc."LecturaId" = %s AND sc."EstadoAuditoria" = TRUE
           ORDER BY u."Id" """,
        (lectura_id,)
    )
    for c in cargos:
        c["MontoCargado"] = float(c["MontoCargado"]) if c["MontoCargado"] else 0
    return cargos


@router.post("/cargos/{cargo_id}/pagar")
async def registrar_pago_cargo(cargo_id: int, data: ServicioCargoRegistrarPago, request: Request, user: dict = Depends(get_current_user)):
    cargo = fetch_one(
        'SELECT * FROM "servicios_cargos" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (cargo_id,)
    )
    if not cargo:
        raise HTTPException(status_code=404, detail="Cargo no encontrado")
    if cargo["EstadoPago"] == "pagado":
        raise HTTPException(status_code=400, detail="Este cargo ya fue pagado")

    lectura = fetch_one(
        'SELECT "EdificioId", "TipoServicio", "Periodo" FROM "servicios_lecturas" WHERE "Id" = %s',
        (cargo["LecturaId"],)
    )

    monto = float(cargo["MontoCargado"])

    with get_db_cursor(commit=True) as cur:
        cur.execute('SELECT "fn_obtener_correlativo_recibo"(%s)', (lectura["EdificioId"],))
        correlativo = cur.fetchone()["fn_obtener_correlativo_recibo"]

        cur.execute(
            """INSERT INTO "pagos" ("UnidadId", "ConceptoTipo", "ConceptoDetalleId", "MontoPagado",
               "MetodoPago", "FechaPago", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
               VALUES (%s, %s, %s, %s, %s, %s, TRUE, %s, NOW()) RETURNING "Id" """,
            (cargo["UnidadId"], "servicio", cargo_id, monto, data.metodo_pago, data.fecha_pago, user["username"])
        )
        pago_id = cur.fetchone()["Id"]

        detalle_json = json.dumps([{
            "concepto": f"Servicio {lectura['TipoServicio']} - {lectura['Periodo']}",
            "periodo": lectura["Periodo"],
            "monto": monto
        }])

        cur.execute(
            """INSERT INTO "recibos" ("EdificioId", "NumeroCorrelativo", "FechaEmision",
               "DetalleJson", "MontoTotal", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
               VALUES (%s, %s, NOW(), %s::jsonb, %s, TRUE, %s, NOW()) RETURNING "Id" """,
            (lectura["EdificioId"], correlativo, detalle_json, monto, user["username"])
        )
        recibo_id = cur.fetchone()["Id"]
        cur.execute('UPDATE "pagos" SET "ReciboId" = %s WHERE "Id" = %s', (recibo_id, pago_id))

    execute(
        'UPDATE "servicios_cargos" SET "EstadoPago" = \'pagado\', "PagoId" = %s, "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW() WHERE "Id" = %s',
        (pago_id, user["username"], cargo_id)
    )

    ip = request.client.host if request.client else None
    log_auditoria("servicios_cargos", "PAGO", user["id"], user["username"], cargo_id,
                  datos_nuevos={"pago_id": pago_id, "monto": monto, "metodo_pago": data.metodo_pago}, ip=ip)

    edif_sv = fetch_one('SELECT "Nombre" FROM "edificios" WHERE "Id" = %s', (lectura["EdificioId"],))
    edif_nombre_sv = edif_sv["Nombre"] if edif_sv else f"ID-{lectura['EdificioId']}"
    return {
        "success": True,
        "cargo_id": cargo_id,
        "pago_id": pago_id,
        "recibo_id": recibo_id,
        "numero_correlativo": f"{edif_nombre_sv} REC-{correlativo}"
    }


@router.post("/cargos/pagar-multiple")
async def pagar_cargos_multiples(data: ServicioPagoMultiple, user: dict = Depends(get_current_user)):
    cargo_ids = data.cargo_ids
    metodo_pago = data.metodo_pago
    fecha_pago = data.fecha_pago

    resultados = []
    for cid in cargo_ids:
        try:
            req = ServicioCargoRegistrarPago(cargo_id=cid, metodo_pago=metodo_pago, fecha_pago=fecha_pago)
            result = await registrar_pago_cargo(cid, req, user)
            resultados.append({"cargo_id": cid, "success": True, "pago_id": result["pago_id"]})
        except HTTPException as e:
            resultados.append({"cargo_id": cid, "success": False, "error": e.detail})
        except Exception as e:
            resultados.append({"cargo_id": cid, "success": False, "error": str(e)})

    return {"success": True, "resultados": resultados}


# ==========================================
# UNIDADES DEL EDIFICIO CON PARTICIPACIÓN
# ==========================================

@router.get("/unidades-por-edificio/{edificio_id}")
async def get_unidades_para_servicio(
    edificio_id: int,
    tipo_servicio: str = Query(None),
    user: dict = Depends(get_current_user)
):
    _check_edificio(edificio_id)
    condiciones = ['u."EdificioId" = %s', 'u."EstadoAuditoria" = TRUE']
    params = [edificio_id]

    where = " AND ".join(condiciones)
    unidades = fetch_all(
        f"""SELECT u."Id", u."NombreUnidad", u."Tipo", u."TieneMedidorAgua", u."TieneMedidorLuz", u."TieneMedidorGas", u."NumHabitantes",
                   COALESCE(p."NombreCompleto", '') as "Propietario",
                   COALESCE(suc."ParticipaProrrateo", TRUE) as "ParticipaProrrateo"
            FROM "unidades" u
            LEFT JOIN "propietarios" p ON p."Id" = u."PropietarioId" AND p."EstadoAuditoria" = TRUE
            LEFT JOIN "servicios_unidad_config" suc ON suc."UnidadId" = u."Id"
                AND suc."TipoServicio" = COALESCE(%s, 'agua') AND suc."EstadoAuditoria" = TRUE
            WHERE {where}
            ORDER BY u."Id" """,
        tuple([tipo_servicio or 'agua'] + params)
    )
    for u in unidades:
        u["ParticipaProrrateo"] = bool(u["ParticipaProrrateo"])
    return unidades
