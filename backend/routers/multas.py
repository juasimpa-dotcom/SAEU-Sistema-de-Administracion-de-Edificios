from fastapi import APIRouter, Depends, HTTPException, status, Query, Request
from pydantic import BaseModel, Field
from typing import Optional
from database import fetch_one, fetch_all, execute
from auth import get_current_user
from utils import log_auditoria, redondear_monto
from schemas import NOMBRE_RE
from datetime import datetime


class CargoExtraCreate(BaseModel):
    concepto: str = Field(..., min_length=3, max_length=200)
    monto: float = Field(..., gt=0, le=999999.99)
    descripcion: Optional[str] = Field(None, max_length=500)
    es_multa: bool = False


class CargoExtraAsignar(BaseModel):
    unidad_ids: list[int] = Field(..., min_length=1)

router = APIRouter()


@router.get("/{edificio_id}")
async def list_cargos(
    edificio_id: int,
    periodo: str = Query(None),
    solo_multas: bool = Query(False),
    user: dict = Depends(get_current_user)
):
    conditions = ['ce."EstadoAuditoria" = TRUE', 'ce."EdificioId" = %s']
    params = [edificio_id]
    if solo_multas:
        conditions.append('ce."EsMulta" = TRUE')
    if periodo:
        conditions.append('ce."PeriodoAplicacion" = %s')
        params.append(periodo)

    where = " AND ".join(conditions)
    rows = fetch_all(
        f"""SELECT ce."Id", ce."Concepto", ce."Monto", ce."Descripcion",
                   ce."PeriodoAplicacion", ce."EsMulta", ce."FechaAuditoria",
                   COALESCE(
                       (SELECT jsonb_agg(jsonb_build_object(
                           'UnidadId', ceu."UnidadId",
                           'NombreUnidad', u."NombreUnidad",
                           'EstadoPago', ceu."EstadoPago",
                           'Tipo', u."Tipo"
                       ))
                       FROM "cargos_extra_unidad" ceu
                       LEFT JOIN "unidades" u ON u."Id" = ceu."UnidadId" AND u."EstadoAuditoria" = TRUE
                       WHERE ceu."CargoId" = ce."Id" AND ceu."EstadoAuditoria" = TRUE),
                   '[]'::jsonb) as "unidades"
            FROM "cargos_extraordinarios" ce
            WHERE {where}
            ORDER BY ce."FechaAuditoria" DESC""",
        tuple(params)
    )
    for r in rows:
        r["Monto"] = float(r["Monto"])
    return rows


@router.post("/{edificio_id}", status_code=status.HTTP_201_CREATED)
async def create_cargo(
    edificio_id: int,
    data: CargoExtraCreate,
    request: Request,
    user: dict = Depends(get_current_user)
):
    if user["rol"] not in ("master", "administrador"):
        raise HTTPException(status_code=403, detail="Permiso denegado")

    concepto = data.concepto.strip()
    monto = redondear_monto(data.monto)
    descripcion = data.descripcion.strip() if data.descripcion else None
    es_multa = data.es_multa
    periodo = datetime.now().strftime("%Y-%m")

    cargo_id = execute(
        """INSERT INTO "cargos_extraordinarios"
           ("EdificioId", "Concepto", "Monto", "Descripcion", "PeriodoAplicacion", "EsMulta",
            "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
           VALUES (%s, %s, %s, %s, %s, %s, TRUE, %s, NOW()) RETURNING "Id" """,
        (edificio_id, concepto, monto, descripcion, periodo, es_multa, user["username"]),
        return_id=True
    )
    if not cargo_id:
        raise HTTPException(status_code=500, detail="Error al crear cargo")

    ip = request.client.host if request.client else None
    log_auditoria("cargos_extraordinarios", "CREATE", user["id"], user["username"], cargo_id,
                  datos_nuevos={"edificio_id": edificio_id, "concepto": concepto, "monto": monto,
                                "periodo": periodo, "es_multa": es_multa}, ip=ip)

    return {"id": cargo_id, "concepto": concepto, "monto": monto, "periodo": periodo, "es_multa": es_multa}


@router.post("/{cargo_id}/asignar")
async def assign_cargo(
    cargo_id: int,
    data: CargoExtraAsignar,
    request: Request,
    user: dict = Depends(get_current_user)
):
    if user["rol"] not in ("master", "administrador"):
        raise HTTPException(status_code=403, detail="Permiso denegado")

    cargo = fetch_one(
        'SELECT "Id", "EdificioId" FROM "cargos_extraordinarios" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (cargo_id,)
    )
    if not cargo:
        raise HTTPException(status_code=404, detail="Cargo no encontrado")

    unidad_ids = data.unidad_ids

    for uid in unidad_ids:
        unidad = fetch_one(
            'SELECT "Id", "EdificioId" FROM "unidades" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
            (uid,)
        )
        if not unidad:
            raise HTTPException(status_code=400, detail=f"Unidad {uid} no encontrada")
        if unidad["EdificioId"] != cargo["EdificioId"]:
            raise HTTPException(status_code=400, detail=f"Unidad {uid} no pertenece al edificio del cargo")

        execute(
            """INSERT INTO "cargos_extra_unidad"
               ("CargoId", "UnidadId", "EstadoPago", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
               VALUES (%s, %s, 'pendiente', TRUE, %s, NOW())""",
            (cargo_id, uid, user["username"])
        )

    ip = request.client.host if request.client else None
    log_auditoria("cargos_extraordinarios", "UPDATE", user["id"], user["username"], cargo_id,
                  datos_nuevos={"accion": "asignar_unidades", "unidad_ids": unidad_ids}, ip=ip)

    return {"success": True, "mensaje": f"Cargo asignado a {len(unidad_ids)} unidades"}


@router.delete("/{cargo_id}")
async def delete_cargo(
    cargo_id: int,
    request: Request,
    user: dict = Depends(get_current_user)
):
    if user["rol"] not in ("master", "administrador"):
        raise HTTPException(status_code=403, detail="Permiso denegado")

    cargo = fetch_one(
        'SELECT "Id", "Concepto" FROM "cargos_extraordinarios" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (cargo_id,)
    )
    if not cargo:
        raise HTTPException(status_code=404, detail="Cargo no encontrado")

    pagada = fetch_one(
        'SELECT "Id" FROM "cargos_extra_unidad" WHERE "CargoId" = %s AND "EstadoAuditoria" = TRUE AND "EstadoPago" = %s LIMIT 1',
        (cargo_id, "pagado")
    )
    if pagada:
        raise HTTPException(status_code=400, detail="No se puede eliminar: una o más unidades ya pagaron este cargo")

    execute(
        'UPDATE "cargos_extraordinarios" SET "EstadoAuditoria" = FALSE, "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW() WHERE "Id" = %s',
        (user["username"], cargo_id)
    )
    execute(
        'UPDATE "cargos_extra_unidad" SET "EstadoAuditoria" = FALSE, "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW() WHERE "CargoId" = %s',
        (user["username"], cargo_id)
    )

    ip = request.client.host if request.client else None
    log_auditoria("cargos_extraordinarios", "DELETE", user["id"], user["username"], cargo_id,
                  datos_nuevos={"accion": "eliminar_cargo", "concepto": cargo["Concepto"]}, ip=ip)

    return {"success": True, "mensaje": "Cargo eliminado correctamente"}
