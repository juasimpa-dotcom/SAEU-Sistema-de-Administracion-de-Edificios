from typing import Optional, Any
from fastapi import APIRouter, Depends, HTTPException, status, Request
from pydantic import BaseModel, Field
from database import fetch_one, fetch_all, execute
from auth import get_current_user
from utils import validar_config_modulos, log_auditoria, calcular_morosidad, redondear_monto
from datetime import datetime
import json

router = APIRouter()


class ConfiguracionUpdate(BaseModel):
    ConfigModulos: Optional[dict] = None
    MetodosCalculo: Optional[list[str]] = None
    ServiciosConfig: Optional[dict] = None
    DiasGracia: Optional[int] = Field(None, ge=0)
    MontoMulta: Optional[float] = Field(None, ge=0)
    DiaVencimiento: Optional[int] = Field(None, ge=1, le=31)
    AplicarMultas: Optional[bool] = None


def _get_edificio_or_404(edificio_id: int):
    edificio = fetch_one(
        """SELECT "Id", "Nombre", "ConfigModulos", "MetodosCalculo", "ServiciosConfig",
                  "DiasGracia", "MontoMulta",
                  "DiaVencimiento", "AplicarMultas"
           FROM "edificios" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE""",
        (edificio_id,)
    )
    if not edificio:
        raise HTTPException(status_code=404, detail="Edificio no encontrado")
    return edificio


def _check_edificio_acceso(edificio_id: int, user: dict):
    if user["rol"] == "master":
        return True
    user_record = fetch_one(
        'SELECT "EdificiosAcceso" FROM "usuarios" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (user["id"],)
    )
    if user_record and user_record.get("EdificiosAcceso"):
        if edificio_id not in user_record["EdificiosAcceso"]:
            raise HTTPException(status_code=403, detail="No tiene acceso a este edificio")
    return True


@router.get("/{edificio_id}")
async def get_configuracion(edificio_id: int, user: dict = Depends(get_current_user)):
    _check_edificio_acceso(edificio_id, user)
    edificio = _get_edificio_or_404(edificio_id)
    return {
        "edificio_id": edificio["Id"],
        "nombre": edificio["Nombre"],
        "ConfigModulos": edificio.get("ConfigModulos") or {},
        "MetodosCalculo": edificio.get("MetodosCalculo") or ["personas", "superficie", "prorrateo", "consumo"],
        "ServiciosConfig": edificio.get("ServiciosConfig") or {"agua": {"activo": True, "metodo": "individual"}, "luz": {"activo": True, "metodo": "general_ajuste"}, "gas": {"activo": True, "metodo": "general_ajuste"}},
        "DiasGracia": edificio.get("DiasGracia") or 0,
        "MontoMulta": float(edificio.get("MontoMulta") or 0),
        "DiaVencimiento": edificio.get("DiaVencimiento") or 10,
        "AplicarMultas": edificio.get("AplicarMultas") or False,
    }


@router.put("/{edificio_id}")
async def update_configuracion(edificio_id: int, data: ConfiguracionUpdate, request: Request, user: dict = Depends(get_current_user)):
    if user["rol"] not in ("master", "administrador"):
        raise HTTPException(status_code=403, detail="Permiso denegado. Solo master/administrador puede modificar configuracion")

    _check_edificio_acceso(edificio_id, user)
    old = _get_edificio_or_404(edificio_id)

    set_clauses = []
    params = []
    nuevos = {}

    if data.ConfigModulos is not None:
        valido, msg = validar_config_modulos(data.ConfigModulos)
        if not valido:
            raise HTTPException(status_code=400, detail=msg)
        set_clauses.append('"ConfigModulos" = %s::jsonb')
        params.append(json.dumps(data.ConfigModulos))
        nuevos["ConfigModulos"] = data.ConfigModulos

    # Handle array/JSON fields
    if data.MetodosCalculo is not None:
        set_clauses.append('"MetodosCalculo" = %s::text[]')
        params.append(data.MetodosCalculo)
        nuevos["MetodosCalculo"] = data.MetodosCalculo

    if data.ServiciosConfig is not None:
        set_clauses.append('"ServiciosConfig" = %s::jsonb')
        params.append(json.dumps(data.ServiciosConfig))
        nuevos["ServiciosConfig"] = data.ServiciosConfig

    updates = [
        ("DiasGracia", data.DiasGracia),
        ("MontoMulta", data.MontoMulta),
        ("DiaVencimiento", data.DiaVencimiento),
        ("AplicarMultas", data.AplicarMultas),
    ]
    for col, val in updates:
        if val is not None:
            set_clauses.append(f'"{col}" = %s')
            params.append(val)
            nuevos[col] = val

    if not set_clauses:
        raise HTTPException(status_code=400, detail="No se proporcionaron campos para actualizar")

    set_clauses.append('"UsuarioAuditoria" = %s')
    params.append(user["username"])
    set_clauses.append('"FechaAuditoria" = NOW()')
    params.append(edificio_id)

    query = f'UPDATE "edificios" SET {", ".join(set_clauses)} WHERE "Id" = %s AND "EstadoAuditoria" = TRUE'
    execute(query, tuple(params))

    ip = request.client.host if request.client else None
    log_auditoria("edificios", "UPDATE_CONFIG", user["id"], user["username"], edificio_id,
                  datos_previos={k: old.get(k) for k in nuevos},
                  datos_nuevos=nuevos, ip=ip)

    edificio = _get_edificio_or_404(edificio_id)
    return {
        "edificio_id": edificio["Id"],
        "nombre": edificio["Nombre"],
        "ConfigModulos": edificio.get("ConfigModulos") or {},
        "MetodosCalculo": edificio.get("MetodosCalculo") or ["personas", "superficie", "prorrateo", "consumo"],
        "ServiciosConfig": edificio.get("ServiciosConfig") or {"agua": {"activo": True, "metodo": "individual"}, "luz": {"activo": True, "metodo": "general_ajuste"}, "gas": {"activo": True, "metodo": "general_ajuste"}},
        "DiasGracia": edificio.get("DiasGracia") or 0,
        "MontoMulta": float(edificio.get("MontoMulta") or 0),
        "DiaVencimiento": edificio.get("DiaVencimiento") or 10,
        "AplicarMultas": edificio.get("AplicarMultas") or False,
    }


@router.post("/{edificio_id}/generar-multas")
async def generar_multas(edificio_id: int, user: dict = Depends(get_current_user)):
    """Generar cargos por multa/mora para unidades en mora."""
    if user["rol"] not in ("master", "administrador"):
        raise HTTPException(status_code=403, detail="Permiso denegado")

    _check_edificio_acceso(edificio_id, user)
    edificio = _get_edificio_or_404(edificio_id)

    if not edificio.get("AplicarMultas"):
        raise HTTPException(status_code=400, detail="Las multas no estan habilitadas para este edificio (AplicarMultas = false)")

    monto_multa = float(edificio.get("MontoMulta") or 0)
    if monto_multa <= 0:
        raise HTTPException(status_code=400, detail="MontoMulta es 0, no hay multas que generar")

    fecha_corte = datetime.now().strftime("%Y-%m-%d")
    morosos = calcular_morosidad(edificio_id, fecha_corte)

    if not morosos:
        return {"mensaje": "No hay unidades en mora", "generadas": 0, "total_bs": 0}

    generadas = 0
    total_bs = 0

    for r in morosos:
        uid = r["UnidadId"]
        periodo = r["Periodo"]
        deuda_periodo = float(r["Monto"] or 0)

        # Check if multa already exists for this unidad+periodo
        existing = fetch_one(
            """SELECT ceu."Id" FROM "cargos_extra_unidad" ceu
               JOIN "cargos_extraordinarios" ce ON ce."Id" = ceu."CargoId"
               WHERE ceu."UnidadId" = %s AND ce."PeriodoAplicacion" = %s
                 AND ce."Concepto" ILIKE '%MULTA%' AND ceu."EstadoAuditoria" = TRUE""",
            (uid, periodo)
        )
        if existing:
            continue

        monto = redondear_monto(monto_multa)
        if monto <= 0:
            continue

        # Create/update cargo_extraordinario for this multa concept
        cargo = fetch_one(
            """SELECT "Id" FROM "cargos_extraordinarios"
               WHERE "EdificioId" = %s AND "Concepto" = 'Multa por Mora' AND "PeriodoAplicacion" = %s
                 AND "EstadoAuditoria" = TRUE""",
            (edificio_id, periodo)
        )
        if not cargo:
            cargo = fetch_one(
                """INSERT INTO "cargos_extraordinarios"
                   (                   "EdificioId", "Concepto", "Monto", "Descripcion", "PeriodoAplicacion", "EsMulta", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
                   VALUES (%s, 'Multa por Mora', %s, 'Multa generada automaticamente por mora', %s, TRUE, TRUE, %s, NOW())
                   RETURNING "Id" """,
                (edificio_id, monto, periodo, user["username"])
            )
        else:
            execute(
                'UPDATE "cargos_extraordinarios" SET "Monto" = %s, "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW() WHERE "Id" = %s',
                (monto, user["username"], cargo["Id"])
            )

        # Assign to unit
        execute(
            """INSERT INTO "cargos_extra_unidad" ("CargoId", "UnidadId", "EstadoPago", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
               VALUES (%s, %s, 'pendiente', TRUE, %s, NOW())""",
            (cargo["Id"], uid, user["username"])
        )
        generadas += 1
        total_bs += monto

    return {
        "mensaje": f"Se generaron {generadas} multas",
        "generadas": generadas,
        "total_bs": round(total_bs, 2)
    }
