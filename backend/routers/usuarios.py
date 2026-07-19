import re
from fastapi import APIRouter, Depends, HTTPException, status, Query, Request
from database import fetch_one, fetch_all, execute
from auth import get_current_user, get_password_hash
from utils import log_auditoria
from schemas import UsuarioCreate, UsuarioUpdate, UsuarioResponse
from typing import List

router = APIRouter()


def _get_usuario_or_404(usuario_id: int):
    user = fetch_one(
        '''SELECT u."Id", u."Username",
                  u."EdificiosAcceso", r."Nombre" as "RolNombre"
           FROM "usuarios" u
           JOIN "roles" r ON r."Id" = u."RolId"
           WHERE u."Id" = %s AND u."EstadoAuditoria" = TRUE''',
        (usuario_id,)
    )
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    return user


@router.get("/", response_model=List[UsuarioResponse])
async def list_usuarios(
    edificio_id: int = Query(None),
    search: str = Query(None),
    rol: str = Query(None),
    user: dict = Depends(get_current_user)
):
    conditions = ['u."EstadoAuditoria" = TRUE']
    params = []

    if edificio_id:
        conditions.append('%s = ANY(u."EdificiosAcceso")')
        params.append(edificio_id)

    if search:
        conditions.append('u."Username" ILIKE %s')
        params.append(f'%{search}%')

    if rol:
        conditions.append('r."Nombre" = %s')
        params.append(rol)

    where = " AND ".join(conditions)
    query = f'''
        SELECT u."Id", u."Username",
               u."EdificiosAcceso", r."Nombre" as "RolNombre"
        FROM "usuarios" u
        JOIN "roles" r ON r."Id" = u."RolId"
        WHERE {where}
        ORDER BY u."Username"
    '''
    return fetch_all(query, tuple(params) if params else None)


@router.post("/", status_code=status.HTTP_201_CREATED, response_model=UsuarioResponse)
async def create_usuario(data: UsuarioCreate, request: Request, user: dict = Depends(get_current_user)):
    if user["rol"] not in ("master", "administrador"):
        raise HTTPException(status_code=403, detail="Permiso denegado. Solo master/administrador puede crear usuarios")

    if data.rol in ("master", "administrador") and user["rol"] != "master":
        raise HTTPException(status_code=403, detail="Permiso denegado. Solo master puede crear usuarios con rol master/administrador")

    rol = fetch_one('SELECT "Id" FROM "roles" WHERE "Nombre" = %s AND "EstadoAuditoria" = TRUE', (data.rol,))
    if not rol:
        raise HTTPException(status_code=400, detail=f"Rol '{data.rol}' no válido")

    existing = fetch_one('SELECT "Id" FROM "usuarios" WHERE "Username" = %s AND "EstadoAuditoria" = TRUE', (data.username,))
    if existing:
        raise HTTPException(status_code=400, detail="El nombre de usuario ya existe")

    password_hash = get_password_hash(data.password)

    edificios_acceso = data.edificios_acceso if data.edificios_acceso else None

    new_id = execute(
        '''INSERT INTO "usuarios" ("Username", "PasswordHash", "RolId", "EdificiosAcceso", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
           VALUES (%s, %s, %s, %s, TRUE, %s, NOW()) RETURNING "Id"''',
        (data.username, password_hash, rol["Id"], edificios_acceso, user["username"]),
        return_id=True
    )

    if not new_id:
        raise HTTPException(status_code=500, detail="Error al crear usuario")

    ip = request.client.host if request.client else None
    log_auditoria("usuarios", "CREATE", user["id"], user["username"], new_id, datos_nuevos=data.dict(), ip=ip)

    return _get_usuario_or_404(new_id)


@router.put("/{usuario_id}", response_model=UsuarioResponse)
async def update_usuario(usuario_id: int, data: UsuarioUpdate, request: Request, user: dict = Depends(get_current_user)):
    if user["rol"] not in ("master", "administrador"):
        raise HTTPException(status_code=403, detail="Permiso denegado")

    old = _get_usuario_or_404(usuario_id)

    fields = []
    params = []

    if data.username is not None:
        existing = fetch_one('SELECT "Id" FROM "usuarios" WHERE "Username" = %s AND "Id" != %s AND "EstadoAuditoria" = TRUE', (data.username, usuario_id))
        if existing:
            raise HTTPException(status_code=400, detail="El nombre de usuario ya está en uso")
        fields.append('"Username" = %s')
        params.append(data.username)

    if data.password is not None:
        fields.append('"PasswordHash" = %s')
        params.append(get_password_hash(data.password))

    if data.edificios_acceso is not None:
        fields.append('"EdificiosAcceso" = %s')
        params.append(data.edificios_acceso)

    if data.rol is not None:
        if data.rol in ("master", "administrador") and user["rol"] != "master":
            raise HTTPException(status_code=403, detail="Solo master puede asignar rol master/administrador")
        rol_row = fetch_one('SELECT "Id" FROM "roles" WHERE "Nombre" = %s AND "EstadoAuditoria" = TRUE', (data.rol,))
        if not rol_row:
            raise HTTPException(status_code=400, detail=f"Rol '{data.rol}' no válido")
        fields.append('"RolId" = %s')
        params.append(rol_row["Id"])

    if not fields:
        raise HTTPException(status_code=400, detail="No hay campos para actualizar")

    fields.append('"UsuarioAuditoria" = %s')
    params.append(user["username"])
    fields.append('"FechaAuditoria" = NOW()')

    query = f'UPDATE "usuarios" SET {", ".join(fields)} WHERE "Id" = %s AND "EstadoAuditoria" = TRUE'
    params.append(usuario_id)
    execute(query, tuple(params))

    ip = request.client.host if request.client else None
    log_auditoria("usuarios", "UPDATE", user["id"], user["username"], usuario_id,
                  datos_previos=old, datos_nuevos=data.dict(exclude_none=True), ip=ip)

    return _get_usuario_or_404(usuario_id)


@router.delete("/{usuario_id}")
async def delete_usuario(usuario_id: int, request: Request, user: dict = Depends(get_current_user)):
    if user["rol"] != "master":
        raise HTTPException(status_code=403, detail="Permiso denegado. Solo master puede eliminar usuarios")

    old = _get_usuario_or_404(usuario_id)

    if old["RolNombre"] == "master":
        raise HTTPException(status_code=400, detail="No se puede eliminar un usuario master")

    execute(
        'UPDATE "usuarios" SET "EstadoAuditoria" = FALSE, "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW() WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (user["username"], usuario_id)
    )

    ip = request.client.host if request.client else None
    log_auditoria("usuarios", "DELETE", user["id"], user["username"], usuario_id, datos_previos=old, ip=ip)

    return {"message": "Usuario eliminado correctamente", "id": usuario_id}


@router.put("/{usuario_id}/password")
async def reset_password(usuario_id: int, data: UsuarioUpdate, request: Request, user: dict = Depends(get_current_user)):
    if user["rol"] not in ("master", "administrador"):
        raise HTTPException(status_code=403, detail="Permiso denegado")

    target = _get_usuario_or_404(usuario_id)

    if target["RolNombre"] == "master" and user["rol"] != "master":
        raise HTTPException(status_code=403, detail="No tienes permiso para resetear la contraseña de un usuario master")

    if not data.password:
        raise HTTPException(status_code=400, detail="Debe proporcionar una nueva contraseña")
    if not re.match(r'^\d{6,}$', data.password):
        raise HTTPException(status_code=400, detail="La contraseña debe tener al menos 6 dígitos numéricos")

    password_hash = get_password_hash(data.password)

    execute(
        'UPDATE "usuarios" SET "PasswordHash" = %s, "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW() WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (password_hash, user["username"], usuario_id)
    )

    ip = request.client.host if request.client else None
    log_auditoria("usuarios", "PASSWORD_RESET", user["id"], user["username"], usuario_id, ip=ip)

    return {"message": "Contraseña actualizada correctamente", "id": usuario_id}
