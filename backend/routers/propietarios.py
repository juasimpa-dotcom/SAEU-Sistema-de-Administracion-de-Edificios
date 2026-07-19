# routers/propietarios.py - CRUD completo de propietarios
from fastapi import APIRouter, Depends, HTTPException, status, Query, Request
from database import fetch_one, fetch_all, execute
from auth import get_current_user
from utils import log_auditoria
from schemas import PropietarioCreate, PropietarioUpdate

router = APIRouter()


def _get_propietario_or_404(propietario_id: int):
    prop = fetch_one(
        '''SELECT p."Id", p."NombreCompleto", p."CiNit", p."Contacto", p."Email", p."UsuarioSistemaId", p."EdificioId",
                  p."EstadoAuditoria", p."UsuarioAuditoria", p."FechaAuditoria",
                  (SELECT u_sub."Username" FROM "usuarios" u_sub WHERE u_sub."Id" = p."UsuarioSistemaId") AS "UsuarioNombre"
           FROM "propietarios" p WHERE p."Id" = %s AND p."EstadoAuditoria" = TRUE''',
        (propietario_id,)
    )
    if not prop:
        raise HTTPException(status_code=404, detail="Propietario no encontrado")
    return prop


@router.get("/")
async def list_propietarios(
    search: str = Query(None),
    edificio_id: int = Query(None),
    user: dict = Depends(get_current_user)
):
    conditions = ['p."EstadoAuditoria" = TRUE']
    params = []

    if search:
        conditions.append('(p."NombreCompleto" ILIKE %s OR p."CiNit" ILIKE %s)')
        like_val = f"%{search}%"
        params.append(like_val)
        params.append(like_val)

    if edificio_id:
        conditions.append('p."EdificioId" = %s')
        params.append(edificio_id)

    where = " AND ".join(conditions)
    query = f'''
        SELECT p."Id", p."NombreCompleto", p."CiNit", p."Contacto", p."Email", p."FechaAuditoria",
               p."UsuarioSistemaId", p."EdificioId",
               (SELECT u_sub."Username" FROM "usuarios" u_sub WHERE u_sub."Id" = p."UsuarioSistemaId") AS "UsuarioNombre",
               (SELECT e_sub."Nombre" FROM "edificios" e_sub WHERE e_sub."Id" = p."EdificioId") AS "EdificioNombre",
               (SELECT COUNT(*) FROM "unidades" WHERE "PropietarioId" = p."Id" AND "EstadoAuditoria" = TRUE) AS "UnidadesCount"
        FROM "propietarios" p
        WHERE {where}
        ORDER BY p."NombreCompleto"
    '''
    return fetch_all(query, tuple(params) if params else None)


@router.get("/{propietario_id}")
async def get_propietario(propietario_id: int, user: dict = Depends(get_current_user)):
    return _get_propietario_or_404(propietario_id)


@router.get("/{propietario_id}/unidades")
async def get_propietario_unidades(propietario_id: int, user: dict = Depends(get_current_user)):
    _get_propietario_or_404(propietario_id)

    return fetch_all(
        '''SELECT u."Id",
                  COALESCE(u."NombreUnidad", '') AS "NombreUnidad",
                  u."Tipo",
                  COALESCE(i."NombreCompleto", '') AS "InquilinoNombre",
                  CASE WHEN i."Id" IS NOT NULL THEN 'CON INQUILINO' ELSE 'SIN INQUILINO' END AS "EstadoInquilino",
                  COALESCE(
                      (SELECT SUM(edu."MontoCargado") FROM "expensas_detalle_unidad" edu
                       WHERE edu."UnidadId" = u."Id" AND edu."EstadoPago" = 'pendiente' AND edu."EstadoAuditoria" = TRUE), 0
                  ) + COALESCE(
                      (SELECT SUM(ce."Monto") FROM "cargos_extra_unidad" ceu
                       JOIN "cargos_extraordinarios" ce ON ce."Id" = ceu."CargoId" AND ce."EstadoAuditoria" = TRUE
                       WHERE ceu."UnidadId" = u."Id" AND ceu."EstadoPago" = 'pendiente' AND ceu."EstadoAuditoria" = TRUE), 0
                  ) + COALESCE(
                      (SELECT SUM(sc."MontoCargado") FROM "servicios_cargos" sc
                       WHERE sc."UnidadId" = u."Id" AND sc."EstadoPago" = 'pendiente' AND sc."EstadoAuditoria" = TRUE), 0
                  ) AS "DeudaTotal"
           FROM "unidades" u
           LEFT JOIN "inquilinos" i ON i."Id" = u."InquilinoId" AND i."EstadoAuditoria" = TRUE
           WHERE u."PropietarioId" = %s AND u."EstadoAuditoria" = TRUE
           ORDER BY u."Id"''',
        (propietario_id,)
    )


@router.post("/", status_code=status.HTTP_201_CREATED)
async def create_propietario(data: PropietarioCreate, request: Request, user: dict = Depends(get_current_user)):
    if user["rol"] not in ("master", "administrador"):
        raise HTTPException(status_code=403, detail="Permiso denegado. Solo master/administrador puede crear propietarios")

    new_id = execute(
        '''INSERT INTO "propietarios" ("NombreCompleto", "CiNit", "Contacto", "Email", "UsuarioSistemaId", "EdificioId", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
           VALUES (%s, %s, %s, %s, %s, %s, TRUE, %s, NOW()) RETURNING "Id"''',
        (data.NombreCompleto, data.CiNit, data.Contacto, data.Email, data.UsuarioSistemaId, data.EdificioId, user["username"]),
        return_id=True
    )

    if not new_id:
        raise HTTPException(status_code=500, detail="Error al crear propietario")

    ip = request.client.host if request.client else None
    log_auditoria("propietarios", "CREATE", user["id"], user["username"], new_id, datos_nuevos=data.dict(), ip=ip)

    return _get_propietario_or_404(new_id)


@router.put("/{propietario_id}")
async def update_propietario(propietario_id: int, data: PropietarioUpdate, request: Request, user: dict = Depends(get_current_user)):
    if user["rol"] not in ("master", "administrador"):
        raise HTTPException(status_code=403, detail="Permiso denegado")

    old = _get_propietario_or_404(propietario_id)

    fields = []
    params = []

    if data.NombreCompleto is not None:
        fields.append('"NombreCompleto" = %s')
        params.append(data.NombreCompleto)

    if data.CiNit is not None:
        fields.append('"CiNit" = %s')
        params.append(data.CiNit)

    if data.Contacto is not None:
        fields.append('"Contacto" = %s')
        params.append(data.Contacto)

    if data.Email is not None:
        fields.append('"Email" = %s')
        params.append(data.Email)

    if data.UsuarioSistemaId is not None:
        fields.append('"UsuarioSistemaId" = %s')
        params.append(data.UsuarioSistemaId)

    if 'EdificioId' in data.model_fields_set:
        fields.append('"EdificioId" = %s')
        params.append(data.EdificioId)

    if not fields:
        raise HTTPException(status_code=400, detail="No hay campos para actualizar")

    fields.append('"UsuarioAuditoria" = %s')
    params.append(user["username"])
    fields.append('"FechaAuditoria" = NOW()')

    query = f'UPDATE "propietarios" SET {", ".join(fields)} WHERE "Id" = %s AND "EstadoAuditoria" = TRUE'
    params.append(propietario_id)
    execute(query, tuple(params))

    ip = request.client.host if request.client else None
    log_auditoria("propietarios", "UPDATE", user["id"], user["username"], propietario_id,
                  datos_previos=old, datos_nuevos=data.dict(exclude_none=True), ip=ip)

    return _get_propietario_or_404(propietario_id)


@router.delete("/{propietario_id}")
async def delete_propietario(propietario_id: int, request: Request, user: dict = Depends(get_current_user)):
    if user["rol"] not in ("master", "administrador"):
        raise HTTPException(status_code=403, detail="Permiso denegado")

    old = _get_propietario_or_404(propietario_id)

    execute(
        'UPDATE "propietarios" SET "EstadoAuditoria" = FALSE, "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW() WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (user["username"], propietario_id)
    )

    ip = request.client.host if request.client else None
    log_auditoria("propietarios", "DELETE", user["id"], user["username"], propietario_id, datos_previos=old, ip=ip)

    return {"message": "Propietario eliminado correctamente", "id": propietario_id}
