from fastapi import APIRouter, Depends, HTTPException, status, Query, Request
from database import fetch_one, fetch_all, execute
from auth import get_current_user
from utils import log_auditoria
from schemas import InquilinoCreate, InquilinoUpdate, InquilinoResponse

router = APIRouter()


def _get_inquilino_or_404(inquilino_id: int):
    inq = fetch_one(
        '''SELECT i."Id", i."NombreCompleto", i."CiNit", i."Contacto", i."Email", i."UsuarioSistemaId",
                  i."EdificioId", i."FechaRegistro",
                  (SELECT u_sub."Username" FROM "usuarios" u_sub WHERE u_sub."Id" = i."UsuarioSistemaId") AS "UsuarioNombre",
                  CASE WHEN EXISTS (SELECT 1 FROM "unidades" u WHERE u."InquilinoId" = i."Id" AND u."EstadoAuditoria" = TRUE) THEN 'activo' ELSE NULL END AS "EstadoContrato"
           FROM "inquilinos" i WHERE i."Id" = %s AND i."EstadoAuditoria" = TRUE''',
        (inquilino_id,)
    )
    if not inq:
        raise HTTPException(status_code=404, detail="Inquilino no encontrado")
    return inq


@router.get("/")
async def list_inquilinos(
    search: str = Query(None),
    estado: str = Query(None),
    edificio_id: int = Query(None),
    user: dict = Depends(get_current_user)
):
    conditions = ['i."EstadoAuditoria" = TRUE']
    params = []

    if search:
        conditions.append('(i."NombreCompleto" ILIKE %s OR i."CiNit" ILIKE %s OR i."Contacto" ILIKE %s)')
        like_val = f"%{search}%"
        params.extend([like_val, like_val, like_val])

    if edificio_id:
        conditions.append('i."EdificioId" = %s')
        params.append(edificio_id)

    if estado == "sin_contrato":
        conditions.append('''i."Id" NOT IN (
            SELECT u."InquilinoId" FROM "unidades" u
            WHERE u."InquilinoId" IS NOT NULL AND u."EstadoAuditoria" = TRUE
        )''')
    elif estado == "con_contrato":
        conditions.append('''i."Id" IN (
            SELECT u."InquilinoId" FROM "unidades" u
            WHERE u."InquilinoId" IS NOT NULL AND u."EstadoAuditoria" = TRUE
        )''')

    where = " AND ".join(conditions)
    query = f'''
        SELECT i."Id", i."NombreCompleto", i."CiNit", i."Contacto", i."Email",
               i."UsuarioSistemaId", i."EdificioId", i."FechaRegistro",
               (SELECT u_sub."Username" FROM "usuarios" u_sub WHERE u_sub."Id" = i."UsuarioSistemaId") AS "UsuarioNombre",
               CASE WHEN EXISTS (SELECT 1 FROM "unidades" u WHERE u."InquilinoId" = i."Id" AND u."EstadoAuditoria" = TRUE) THEN 'activo' ELSE NULL END AS "EstadoContrato"
        FROM "inquilinos" i
        WHERE {where}
        ORDER BY i."NombreCompleto"
    '''
    return fetch_all(query, tuple(params) if params else None)


@router.get("/me/unidades")
async def get_mis_unidades(user: dict = Depends(get_current_user)):
    """Obtener unidades activas del inquilino actual"""
    inq = fetch_one(
        'SELECT "Id" FROM "inquilinos" WHERE "UsuarioSistemaId" = %s AND "EstadoAuditoria" = TRUE',
        (user["id"],)
    )
    if not inq:
        return []
    return fetch_all(
        '''SELECT u."Id" AS "UnidadId", u."NombreUnidad", u."Tipo" AS "UnidadTipo",
                  e."Nombre" AS "EdificioNombre", 'activo' AS "Estado"
           FROM "unidades" u
           JOIN "edificios" e ON e."Id" = u."EdificioId"
           WHERE u."InquilinoId" = %s AND u."EstadoAuditoria" = TRUE
           ORDER BY u."Id"''',
        (inq["Id"],)
    )


@router.get("/{inquilino_id}")
async def get_inquilino(inquilino_id: int, user: dict = Depends(get_current_user)):
    return _get_inquilino_or_404(inquilino_id)


@router.get("/{inquilino_id}/contrato")
async def get_inquilino_contrato(inquilino_id: int, user: dict = Depends(get_current_user)):
    """Obtener la unidad activa de un inquilino"""
    _get_inquilino_or_404(inquilino_id)
    unidad = fetch_one(
        '''SELECT u."Id" AS "UnidadId", u."NombreUnidad", u."Tipo" AS "UnidadTipo",
                  'activo' AS "Estado", u."InquilinoId"
           FROM "unidades" u
           WHERE u."InquilinoId" = %s AND u."EstadoAuditoria" = TRUE
           LIMIT 1''',
        (inquilino_id,)
    )
    return unidad

@router.get("/{inquilino_id}/unidades")
async def get_inquilino_unidades(inquilino_id: int, user: dict = Depends(get_current_user)):
    _get_inquilino_or_404(inquilino_id)
    return fetch_all(
        '''SELECT u."Id", u."NombreUnidad", u."Tipo", u."M2", u."Estado", u."EdificioId",
                  COALESCE(e."Nombre", 'Sin edificio') AS "EdificioNombre"
           FROM "unidades" u
           LEFT JOIN "edificios" e ON e."Id" = u."EdificioId" AND e."EstadoAuditoria" = TRUE
           WHERE u."InquilinoId" = %s AND u."EstadoAuditoria" = TRUE
           ORDER BY u."Id"''',
        (inquilino_id,)
    )


@router.post("/", status_code=status.HTTP_201_CREATED)
async def create_inquilino(data: InquilinoCreate, request: Request, user: dict = Depends(get_current_user)):
    if user["rol"] not in ("master", "administrador"):
        raise HTTPException(status_code=403, detail="Permiso denegado. Solo master/administrador puede crear inquilinos")

    new_id = execute(
        '''INSERT INTO "inquilinos" ("NombreCompleto", "CiNit", "Contacto", "Email", "UsuarioSistemaId", "EdificioId", "FechaRegistro", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
           VALUES (%s, %s, %s, %s, %s, %s, NOW(), TRUE, %s, NOW()) RETURNING "Id"''',
        (data.NombreCompleto, data.CiNit, data.Contacto, data.Email, data.UsuarioSistemaId, data.EdificioId, user["username"]),
        return_id=True
    )

    if not new_id:
        raise HTTPException(status_code=500, detail="Error al crear inquilino")

    ip = request.client.host if request.client else None
    log_auditoria("inquilinos", "CREATE", user["id"], user["username"], new_id, datos_nuevos=data.dict(), ip=ip)

    return _get_inquilino_or_404(new_id)


@router.put("/{inquilino_id}")
async def update_inquilino(inquilino_id: int, data: InquilinoUpdate, request: Request, user: dict = Depends(get_current_user)):
    if user["rol"] not in ("master", "administrador"):
        raise HTTPException(status_code=403, detail="Permiso denegado")

    old = _get_inquilino_or_404(inquilino_id)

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

    if data.EdificioId is not None:
        fields.append('"EdificioId" = %s')
        params.append(data.EdificioId)

    if not fields:
        raise HTTPException(status_code=400, detail="No hay campos para actualizar")

    fields.append('"UsuarioAuditoria" = %s')
    params.append(user["username"])
    fields.append('"FechaAuditoria" = NOW()')

    query = f'UPDATE "inquilinos" SET {", ".join(fields)} WHERE "Id" = %s AND "EstadoAuditoria" = TRUE'
    params.append(inquilino_id)
    execute(query, tuple(params))

    ip = request.client.host if request.client else None
    log_auditoria("inquilinos", "UPDATE", user["id"], user["username"], inquilino_id,
                  datos_previos=old, datos_nuevos=data.dict(exclude_none=True), ip=ip)

    return _get_inquilino_or_404(inquilino_id)


@router.delete("/{inquilino_id}")
async def delete_inquilino(inquilino_id: int, request: Request, user: dict = Depends(get_current_user)):
    if user["rol"] not in ("master", "administrador"):
        raise HTTPException(status_code=403, detail="Permiso denegado")

    old = _get_inquilino_or_404(inquilino_id)

    execute(
        'UPDATE "inquilinos" SET "EstadoAuditoria" = FALSE, "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW() WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (user["username"], inquilino_id)
    )

    ip = request.client.host if request.client else None
    log_auditoria("inquilinos", "DELETE", user["id"], user["username"], inquilino_id, datos_previos=old, ip=ip)

    return {"message": "Inquilino eliminado correctamente", "id": inquilino_id}
