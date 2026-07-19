from fastapi import APIRouter, Depends, HTTPException, status, Query, Request
from database import fetch_one, fetch_all, execute
from auth import get_current_user
from utils import log_auditoria
from utils import (
    calcular_expensa_por_personas,
    calcular_expensa_por_superficie,
    calcular_expensa_por_prorrateo,
    calcular_expensa_por_consumo,
    calcular_expensa_por_consumo_servicio,
)
from schemas import (
    ExpensaConfigCreate,
    ExpensaConfigUpdate,
    CalcularExpensaRequest,
    LecturaMedidorCreate,
    CargoExtraordinarioCreate,
)

router = APIRouter()

METODO_MAP = {
    "personas": calcular_expensa_por_personas,
    "superficie": calcular_expensa_por_superficie,
    "prorrateo": calcular_expensa_por_prorrateo,
    "consumo": calcular_expensa_por_consumo,
    "consumo_servicio": calcular_expensa_por_consumo_servicio,
}


# ==========================================
# CONFIGURACIÓN DE EXPENSAS
# ==========================================

@router.get("/config")
async def list_config(
    edificio_id: int = Query(None),
    user: dict = Depends(get_current_user)
):
    if edificio_id:
        rows = fetch_all(
            """SELECT "Id", "EdificioId", "Nombre", "MetodoCalculo",
                      "MontoTotalFijo", "PeriodoFrecuencia", "Activo", "TipoServicio", "FechaAuditoria"
               FROM "expensas_config"
               WHERE "EdificioId" = %s AND "EstadoAuditoria" = TRUE
               ORDER BY "Nombre" """,
            (edificio_id,)
        )
    else:
        rows = fetch_all(
            """SELECT "Id", "EdificioId", "Nombre", "MetodoCalculo",
                      "MontoTotalFijo", "PeriodoFrecuencia", "Activo", "TipoServicio", "FechaAuditoria"
               FROM "expensas_config"
               WHERE "EstadoAuditoria" = TRUE
               ORDER BY "EdificioId", "Nombre" """
        )
    for r in rows:
        r["MontoTotalFijo"] = float(r["MontoTotalFijo"]) if r["MontoTotalFijo"] else None
    return rows


@router.post("/config", status_code=status.HTTP_201_CREATED)
async def create_config(data: ExpensaConfigCreate, request: Request, user: dict = Depends(get_current_user)):
    edificio = fetch_one(
        'SELECT "Id", "MetodosCalculo" FROM "edificios" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (data.EdificioId,)
    )
    if not edificio:
        raise HTTPException(status_code=404, detail="Edificio no encontrado")

    metodos_permitidos = edificio.get("MetodosCalculo") or ["personas", "superficie", "prorrateo", "consumo"]
    if data.MetodoCalculo not in metodos_permitidos:
        raise HTTPException(status_code=400, detail=f"Método de cálculo '{data.MetodoCalculo}' no está habilitado para este edificio")

    new_id = execute(
        """INSERT INTO "expensas_config"
           ("EdificioId", "Nombre", "MetodoCalculo", "MontoTotalFijo", "PeriodoFrecuencia", "Activo",
            "TipoServicio", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
           VALUES (%s, %s, %s, %s, %s, %s, %s, TRUE, %s, NOW()) RETURNING "Id" """,
        (data.EdificioId, data.Nombre, data.MetodoCalculo, data.MontoTotalFijo,
         data.PeriodoFrecuencia, data.Activo, data.TipoServicio, user["username"]),
        return_id=True
    )
    if not new_id:
        raise HTTPException(status_code=500, detail="Error al crear configuración de expensa")

    ip = request.client.host if request.client else None
    log_auditoria("expensas_config", "CREATE", user["id"], user["username"], new_id, datos_nuevos=data.dict(), ip=ip)

    return fetch_one('SELECT * FROM "expensas_config" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE', (new_id,))


@router.put("/config/{config_id}")
async def update_config(config_id: int, data: ExpensaConfigUpdate, request: Request, user: dict = Depends(get_current_user)):
    old = fetch_one(
        'SELECT * FROM "expensas_config" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (config_id,)
    )
    if not old:
        raise HTTPException(status_code=404, detail="Configuración de expensa no encontrada")

    fields = []
    params = []
    if data.Nombre is not None:
        fields.append('"Nombre" = %s')
        params.append(data.Nombre)
    if data.MetodoCalculo is not None:
        edificio = fetch_one(
            'SELECT "MetodosCalculo" FROM "edificios" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
            (old["EdificioId"],)
        )
        metodos_permitidos = edificio.get("MetodosCalculo") or ["personas", "superficie", "prorrateo", "consumo"]
        if data.MetodoCalculo not in metodos_permitidos:
            raise HTTPException(status_code=400, detail=f"Método de cálculo '{data.MetodoCalculo}' no está habilitado para este edificio")
        fields.append('"MetodoCalculo" = %s')
        params.append(data.MetodoCalculo)
    if data.MontoTotalFijo is not None:
        fields.append('"MontoTotalFijo" = %s')
        params.append(data.MontoTotalFijo)
    if data.PeriodoFrecuencia is not None:
        fields.append('"PeriodoFrecuencia" = %s')
        params.append(data.PeriodoFrecuencia)
    if data.Activo is not None:
        fields.append('"Activo" = %s')
        params.append(data.Activo)
    if data.TipoServicio is not None:
        fields.append('"TipoServicio" = %s')
        params.append(data.TipoServicio)

    if not fields:
        raise HTTPException(status_code=400, detail="No hay campos para actualizar")

    fields.append('"UsuarioAuditoria" = %s')
    params.append(user["username"])
    fields.append('"FechaAuditoria" = NOW()')
    params.append(config_id)

    execute(
        f'UPDATE "expensas_config" SET {", ".join(fields)} WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        tuple(params)
    )

    ip = request.client.host if request.client else None
    log_auditoria("expensas_config", "UPDATE", user["id"], user["username"], config_id,
                  datos_previos=old, datos_nuevos=data.dict(exclude_none=True), ip=ip)

    return fetch_one('SELECT * FROM "expensas_config" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE', (config_id,))


@router.delete("/config/{config_id}")
async def delete_config(config_id: int, request: Request, user: dict = Depends(get_current_user)):
    old = fetch_one(
        'SELECT * FROM "expensas_config" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (config_id,)
    )
    if not old:
        raise HTTPException(status_code=404, detail="Configuración de expensa no encontrada")

    execute(
        'UPDATE "expensas_config" SET "EstadoAuditoria" = FALSE, "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW() WHERE "Id" = %s',
        (user["username"], config_id)
    )

    ip = request.client.host if request.client else None
    log_auditoria("expensas_config", "DELETE", user["id"], user["username"], config_id, datos_previos=old, ip=ip)

    return {"message": "Configuración de expensa eliminada", "id": config_id}


# ==========================================
# CÁLCULO MANUAL DE EXPENSAS
# ==========================================

@router.post("/calcular")
async def calcular_expensa(data: CalcularExpensaRequest, request: Request, user: dict = Depends(get_current_user)):
    config = fetch_one(
        'SELECT * FROM "expensas_config" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE AND "Activo" = TRUE',
        (data.expensa_config_id,)
    )
    if not config:
        raise HTTPException(status_code=404, detail="Configuración de expensa no encontrada o inactiva")

    if config["EdificioId"] != data.edificio_id:
        raise HTTPException(status_code=400, detail="La configuración no pertenece al edificio especificado")

    monto_total = float(data.monto_total or config.get("MontoTotalFijo") or 0)
    if not monto_total:
        raise HTTPException(status_code=400, detail="No se especificó monto total y la configuración no tiene un monto fijo")

    existing = fetch_one(
        'SELECT "Id" FROM "expensas_periodo" WHERE "ExpensaConfigId" = %s AND "Periodo" = %s AND "EstadoAuditoria" = TRUE',
        (data.expensa_config_id, data.periodo)
    )
    if existing:
        raise HTTPException(status_code=409, detail=f"Ya existe un cálculo para el periodo {data.periodo} en esta configuración")

    metodo = config["MetodoCalculo"]
    expensa_periodo_id = execute(
        """INSERT INTO "expensas_periodo"
           ("ExpensaConfigId", "Periodo", "MontoTotalAplicado", "MetodoUsado", "Estado",
            "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
           VALUES (%s, %s, %s, %s, 'pendiente', TRUE, %s, NOW()) RETURNING "Id" """,
        (data.expensa_config_id, data.periodo, monto_total, metodo, user["username"]),
        return_id=True
    )
    if not expensa_periodo_id:
        raise HTTPException(status_code=500, detail="Error al crear período de expensa")

    calculadora = METODO_MAP.get(metodo)
    if not calculadora:
        raise HTTPException(status_code=400, detail=f"Método de cálculo '{metodo}' no implementado")

    try:
        detalles = calculadora(
            expensa_config_id=data.expensa_config_id,
            expensa_periodo_id=expensa_periodo_id,
            periodo=data.periodo,
            monto_total=monto_total,
            edificio_id=data.edificio_id,
            username=user["username"]
        )
    except Exception as e:
        execute('UPDATE "expensas_periodo" SET "EstadoAuditoria" = FALSE WHERE "Id" = %s', (expensa_periodo_id,))
        raise HTTPException(status_code=400, detail=str(e))

    ip = request.client.host if request.client else None
    log_auditoria("expensas_calcular", "CALCULATE", user["id"], user["username"], expensa_periodo_id,
                  datos_nuevos={"edificio_id": data.edificio_id, "config_id": data.expensa_config_id,
                                "periodo": data.periodo, "metodo": metodo, "monto_total": monto_total}, ip=ip)

    return {
        "periodo_id": expensa_periodo_id,
        "unidades_afectadas": len(detalles),
        "monto_total": monto_total,
        "metodo": metodo,
        "periodo": data.periodo
    }


# ==========================================
# LECTURAS DE MEDIDORES
# ==========================================

@router.get("/lecturas")
async def list_lecturas(
    unidad_id: int = Query(None),
    periodo: str = Query(None),
    user: dict = Depends(get_current_user)
):
    conditions = ['lm."EstadoAuditoria" = TRUE']
    params = []
    if unidad_id:
        conditions.append('lm."UnidadId" = %s')
        params.append(unidad_id)
    if periodo:
        conditions.append('lm."Periodo" = %s')
        params.append(periodo)

    where = " AND ".join(conditions)
    rows = fetch_all(
        f"""SELECT lm."Id", lm."UnidadId", lm."ExpensaConfigId", lm."Periodo",
                   lm."LecturaActual", lm."ConsumoCalculado", lm."TipoServicio", lm."FechaAuditoria",
                   u."Tipo" as "UnidadTipo"
            FROM "lecturas_medidores" lm
            JOIN "unidades" u ON u."Id" = lm."UnidadId" AND u."EstadoAuditoria" = TRUE
            WHERE {where}
            ORDER BY lm."Periodo" DESC, lm."UnidadId" """,
        tuple(params) if params else None
    )
    for r in rows:
        r["LecturaActual"] = float(r["LecturaActual"]) if r["LecturaActual"] else None
        r["ConsumoCalculado"] = float(r["ConsumoCalculado"]) if r["ConsumoCalculado"] else None
    return rows


@router.post("/lecturas", status_code=status.HTTP_201_CREATED)
async def create_lectura(data: LecturaMedidorCreate, request: Request, user: dict = Depends(get_current_user)):
    config = fetch_one(
        'SELECT "TipoServicio" FROM "expensas_config" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (data.expensa_config_id,)
    )
    if not config:
        raise HTTPException(status_code=404, detail="Configuración de expensa no encontrada")
    tipo_servicio = config.get("TipoServicio")

    unidad = fetch_one(
        'SELECT "Id", "TieneMedidorAgua", "TieneMedidorLuz", "TieneMedidorGas", "EdificioId" FROM "unidades" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (data.unidad_id,)
    )
    if not unidad:
        raise HTTPException(status_code=404, detail="Unidad no encontrada")

    if tipo_servicio == "luz":
        tiene_medidor = unidad["TieneMedidorLuz"]
    elif tipo_servicio == "gas":
        tiene_medidor = unidad["TieneMedidorGas"]
    else:
        tiene_medidor = unidad["TieneMedidorAgua"]

    if not tiene_medidor:
        raise HTTPException(status_code=400, detail="La unidad no tiene medidor habilitado para este servicio")

    existing = fetch_one(
        'SELECT "Id" FROM "lecturas_medidores" WHERE "UnidadId" = %s AND "ExpensaConfigId" = %s AND "Periodo" = %s AND "EstadoAuditoria" = TRUE',
        (data.unidad_id, data.expensa_config_id, data.periodo)
    )
    if existing:
        execute(
            'UPDATE "lecturas_medidores" SET "LecturaActual" = %s, "ConsumoCalculado" = NULL, "TipoServicio" = %s, "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW() WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
            (data.lectura_actual, tipo_servicio, user["username"], existing["Id"])
        )
        ip = request.client.host if request.client else None
        log_auditoria("lecturas_medidores", "UPDATE", user["id"], user["username"], existing["Id"],
                      datos_nuevos=data.dict(), ip=ip)
        return fetch_one('SELECT * FROM "lecturas_medidores" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE', (existing["Id"],))

    new_id = execute(
        """INSERT INTO "lecturas_medidores"
           ("UnidadId", "ExpensaConfigId", "Periodo", "LecturaActual", "TipoServicio", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
           VALUES (%s, %s, %s, %s, %s, TRUE, %s, NOW()) RETURNING "Id" """,
        (data.unidad_id, data.expensa_config_id, data.periodo, data.lectura_actual, tipo_servicio, user["username"]),
        return_id=True
    )
    if not new_id:
        raise HTTPException(status_code=500, detail="Error al registrar lectura")

    ip = request.client.host if request.client else None
    log_auditoria("lecturas_medidores", "CREATE", user["id"], user["username"], new_id, datos_nuevos=data.dict(), ip=ip)

    return fetch_one('SELECT * FROM "lecturas_medidores" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE', (new_id,))


# ==========================================
# CARGOS EXTRAORDINARIOS / MULTAS
# ==========================================

@router.post("/extraordinarios", status_code=status.HTTP_201_CREATED)
async def create_extraordinario(data: CargoExtraordinarioCreate, request: Request, user: dict = Depends(get_current_user)):
    if not data.unidades_asignadas:
        raise HTTPException(status_code=400, detail="Debe asignar al menos una unidad")

    edificio = fetch_one(
        'SELECT "Id" FROM "edificios" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (data.edificio_id,)
    )
    if not edificio:
        raise HTTPException(status_code=404, detail="Edificio no encontrado")

    for uid in data.unidades_asignadas:
        unidad = fetch_one(
            'SELECT "Id", "EdificioId" FROM "unidades" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
            (uid,)
        )
        if not unidad:
            raise HTTPException(status_code=400, detail=f"Unidad {uid} no encontrada")
        if unidad["EdificioId"] != data.edificio_id:
            raise HTTPException(status_code=400, detail=f"Unidad {uid} no pertenece al edificio especificado")

    cargo_id = execute(
        """INSERT INTO "cargos_extraordinarios"
           ("EdificioId", "Concepto", "Monto", "Descripcion", "PeriodoAplicacion",
            "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
           VALUES (%s, %s, %s, %s, %s, TRUE, %s, NOW()) RETURNING "Id" """,
        (data.edificio_id, data.concepto, data.monto, data.descripcion,
         data.periodo_aplicacion, user["username"]),
        return_id=True
    )
    if not cargo_id:
        raise HTTPException(status_code=500, detail="Error al crear cargo extraordinario")

    for uid in data.unidades_asignadas:
        execute(
            """INSERT INTO "cargos_extra_unidad"
               ("CargoId", "UnidadId", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
               VALUES (%s, %s, TRUE, %s, NOW())""",
            (cargo_id, uid, user["username"])
        )

    ip = request.client.host if request.client else None
    log_auditoria("cargos_extraordinarios", "CREATE", user["id"], user["username"], cargo_id,
                  datos_nuevos=data.dict(), ip=ip)

    return {
        "id": cargo_id,
        "concepto": data.concepto,
        "monto": data.monto,
        "periodo_aplicacion": data.periodo_aplicacion,
        "unidades_asignadas": data.unidades_asignadas
    }


@router.get("/extraordinarios")
async def list_extraordinarios(
    edificio_id: int = Query(None),
    periodo: str = Query(None),
    incluir_multas: bool = Query(False),
    user: dict = Depends(get_current_user)
):
    conditions = ['ce."EstadoAuditoria" = TRUE']
    params = []
    if not incluir_multas:
        conditions.append('(ce."EsMulta" IS NULL OR ce."EsMulta" = FALSE)')
    if edificio_id:
        conditions.append('ce."EdificioId" = %s')
        params.append(edificio_id)
    if periodo:
        conditions.append('ce."PeriodoAplicacion" = %s')
        params.append(periodo)

    where = " AND ".join(conditions)
    rows = fetch_all(
        f"""SELECT ce."Id", ce."EdificioId", ce."Concepto", ce."Monto",
                   ce."Descripcion", ce."PeriodoAplicacion", ce."FechaAuditoria",
                    COALESCE(
                        (SELECT jsonb_agg(jsonb_build_object('UnidadId', ceu."UnidadId", 'NombreUnidad', u."NombreUnidad", 'EstadoPago', ceu."EstadoPago"))
                         FROM "cargos_extra_unidad" ceu
                         LEFT JOIN "unidades" u ON u."Id" = ceu."UnidadId" AND u."EstadoAuditoria" = TRUE
                         WHERE ceu."CargoId" = ce."Id" AND ceu."EstadoAuditoria" = TRUE),
                    '[]'::jsonb) as "unidades"
            FROM "cargos_extraordinarios" ce
            WHERE {where}
            ORDER BY ce."FechaAuditoria" DESC """,
        tuple(params) if params else None
    )
    for r in rows:
        r["Monto"] = float(r["Monto"]) if r["Monto"] else None
    return rows


# ==========================================
# DETALLE DE PERÍODO
# ==========================================

@router.get("/periodo/{periodo_id}/detalle")
async def get_periodo_detalle(periodo_id: int, user: dict = Depends(get_current_user)):
    periodo = fetch_one(
        """SELECT "Id", "ExpensaConfigId", "Periodo",
                  "MontoTotalAplicado" as "MontoTotal",
                  "MetodoUsado", "Estado",
                  "FechaAuditoria" as "FechaCalculo"
           FROM "expensas_periodo"
           WHERE "Id" = %s AND "EstadoAuditoria" = TRUE""",
        (periodo_id,)
    )
    if not periodo:
        raise HTTPException(status_code=404, detail="Período no encontrado")

    if periodo.get("MontoTotal"):
        periodo["MontoTotal"] = float(periodo["MontoTotal"])

    detalles = fetch_all(
        """SELECT edu."Id", edu."UnidadId", edu."MontoCargado", edu."EstadoPago", edu."FechaAuditoria",
                  u."Tipo" as "UnidadTipo",
                  COALESCE(u."NombreUnidad", '#' || edu."UnidadId"::text) as "NombreUnidad",
                  COALESCE(p."NombreCompleto", 'Desconocido') as "Propietario"
           FROM "expensas_detalle_unidad" edu
           JOIN "unidades" u ON u."Id" = edu."UnidadId" AND u."EstadoAuditoria" = TRUE
           LEFT JOIN "propietarios" p ON p."Id" = u."PropietarioId" AND p."EstadoAuditoria" = TRUE
           WHERE edu."ExpensaPeriodoId" = %s AND edu."EstadoAuditoria" = TRUE
           ORDER BY u."Id" """,
        (periodo_id,)
    )
    for d in detalles:
        d["MontoCargado"] = float(d["MontoCargado"]) if d["MontoCargado"] else None

    return {
        "periodo": periodo,
        "detalles": detalles
    }


# ==========================================
# ÚLTIMOS PERÍODOS CALCULADOS
# ==========================================

@router.get("/periodos")
async def list_periodos(
    edificio_id: int = Query(None),
    user: dict = Depends(get_current_user)
):
    conditions = ['ep."EstadoAuditoria" = TRUE']
    params = []
    if edificio_id:
        conditions.append('ec."EdificioId" = %s')
        params.append(edificio_id)

    where = " AND ".join(conditions)
    rows = fetch_all(
        f"""SELECT ep."Id", ep."ExpensaConfigId", ep."Periodo", ep."MontoTotalAplicado" as "MontoTotal",
                   ep."MetodoUsado", ep."Estado", ep."FechaAuditoria" as "FechaCalculo",
                   ec."Nombre" as "ConfigNombre", ec."MetodoCalculo", ec."EdificioId"
            FROM "expensas_periodo" ep
            JOIN "expensas_config" ec ON ec."Id" = ep."ExpensaConfigId" AND ec."EstadoAuditoria" = TRUE
            WHERE {where}
            ORDER BY ep."FechaAuditoria" DESC """,
        tuple(params) if params else None
    )
    for r in rows:
        r["MontoTotal"] = float(r["MontoTotal"]) if r["MontoTotal"] else None
    return rows
