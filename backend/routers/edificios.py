# routers/edificios.py - CRUD completo de edificios
from fastapi import APIRouter, Depends, HTTPException, status, Request
from database import fetch_one, fetch_all, execute
from auth import get_current_user
from utils import validar_config_modulos, log_auditoria
from schemas import EdificioCreate, EdificioResponse

router = APIRouter()

def _get_edificio_or_404(edificio_id: int):
    """Obtener edificio activo o lanzar 404"""
    edificio = fetch_one(
        'SELECT "Id", "Nombre", "Direccion", "ConfigModulos", "MetodosCalculo", "ServiciosConfig", "CorrelativoReciboActual", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria" FROM "edificios" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (edificio_id,)
    )
    if not edificio:
        raise HTTPException(status_code=404, detail="Edificio no encontrado")
    return edificio

def _check_edificio_acceso(edificio_id: int, user: dict):
    """Verificar si el usuario tiene acceso al edificio (master siempre, admin por lista)"""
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

@router.get("/")
async def list_edificios(user: dict = Depends(get_current_user)):
    """Listar edificios. Master ve todos. Admin ve los asignados o todos si no tiene restricción."""
    if user["rol"] == "master":
        edificios = fetch_all(
            'SELECT "Id", "Nombre", "Direccion", "ConfigModulos", "CorrelativoReciboActual", "FechaAuditoria" FROM "edificios" WHERE "EstadoAuditoria" = TRUE ORDER BY "Nombre"'
        )
    else:
        user_record = fetch_one(
            'SELECT "EdificiosAcceso" FROM "usuarios" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
            (user["id"],)
        )
        accesos = user_record.get("EdificiosAcceso") if user_record else []
        if accesos:
            placeholders = ",".join(["%s"] * len(accesos))
            edificios = fetch_all(
                f'SELECT "Id", "Nombre", "Direccion", "ConfigModulos", "CorrelativoReciboActual", "FechaAuditoria" FROM "edificios" WHERE "EstadoAuditoria" = TRUE AND "Id" IN ({placeholders}) ORDER BY "Nombre"',
                tuple(accesos)
            )
        else:
            edificios = fetch_all(
                'SELECT "Id", "Nombre", "Direccion", "ConfigModulos", "CorrelativoReciboActual", "FechaAuditoria" FROM "edificios" WHERE "EstadoAuditoria" = TRUE ORDER BY "Nombre"'
            )
    return edificios

@router.get("/{edificio_id}")
async def get_edificio(edificio_id: int, user: dict = Depends(get_current_user)):
    """Obtener detalle de un edificio"""
    _check_edificio_acceso(edificio_id, user)
    return _get_edificio_or_404(edificio_id)

@router.post("/", status_code=status.HTTP_201_CREATED)
async def create_edificio(data: EdificioCreate, request: Request, user: dict = Depends(get_current_user)):
    """Crear un nuevo edificio (master/administrador)"""
    if user["rol"] not in ("master", "administrador"):
        raise HTTPException(status_code=403, detail="Permiso denegado. Solo master/administrador puede crear edificios")

    if data.ConfigModulos:
        valido, msg = validar_config_modulos(data.ConfigModulos)
        if not valido:
            raise HTTPException(status_code=400, detail=msg)

    import json
    config_json_str = json.dumps(data.ConfigModulos or {})
    metodos_calculo = data.MetodosCalculo or ["personas", "superficie", "prorrateo", "consumo"]
    servicios_config = json.dumps(data.ServiciosConfig or {"agua": {"activo": True, "metodo": "individual"}, "luz": {"activo": True, "metodo": "general_ajuste"}, "gas": {"activo": True, "metodo": "general_ajuste"}})

    new_id = execute(
        """INSERT INTO "edificios" ("Nombre", "Direccion", "ConfigModulos", "MetodosCalculo", "ServiciosConfig", "DiasGracia", "MontoMulta", "DiaVencimiento", "AplicarMultas", "CorrelativoReciboActual", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
           VALUES (%s, %s, %s::jsonb, %s::text[], %s::jsonb, %s, %s, %s, %s, 0, TRUE, %s, NOW()) RETURNING "Id" """,
        (data.Nombre, data.Direccion, config_json_str, metodos_calculo, servicios_config, data.DiasGracia or 5, data.MontoMulta or 0, data.DiaVencimiento or 10, data.AplicarMultas or False, user["username"]),
        return_id=True
    )

    if not new_id:
        raise HTTPException(status_code=500, detail="Error al crear edificio")

    ip = request.client.host if request.client else None
    log_auditoria("edificios", "CREATE", user["id"], user["username"], new_id, datos_nuevos=data.dict(), ip=ip)

    return fetch_one(
        'SELECT "Id", "Nombre", "Direccion", "ConfigModulos", "MetodosCalculo", "ServiciosConfig", "CorrelativoReciboActual" FROM "edificios" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (new_id,)
    )

@router.put("/{edificio_id}")
async def update_edificio(edificio_id: int, data: EdificioCreate, request: Request, user: dict = Depends(get_current_user)):
    """Actualizar un edificio (master/administrador)"""
    if user["rol"] not in ("master", "administrador"):
        raise HTTPException(status_code=403, detail="Permiso denegado")

    _check_edificio_acceso(edificio_id, user)
    old = _get_edificio_or_404(edificio_id)

    if data.ConfigModulos:
        valido, msg = validar_config_modulos(data.ConfigModulos)
        if not valido:
            raise HTTPException(status_code=400, detail=msg)

    import json
    config_json_str = json.dumps(data.ConfigModulos or {})
    metodos_calculo = data.MetodosCalculo or ["personas", "superficie", "prorrateo", "consumo"]
    servicios_config = json.dumps(data.ServiciosConfig or {"agua": {"activo": True, "metodo": "individual"}, "luz": {"activo": True, "metodo": "general_ajuste"}, "gas": {"activo": True, "metodo": "general_ajuste"}})

    execute(
        """UPDATE "edificios" SET "Nombre" = %s, "Direccion" = %s, "ConfigModulos" = %s::jsonb, "MetodosCalculo" = %s::text[], "ServiciosConfig" = %s::jsonb, "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW()
           WHERE "Id" = %s AND "EstadoAuditoria" = TRUE""",
        (data.Nombre, data.Direccion, config_json_str, metodos_calculo, servicios_config, user["username"], edificio_id)
    )

    ip = request.client.host if request.client else None
    log_auditoria("edificios", "UPDATE", user["id"], user["username"], edificio_id, datos_previos=old, datos_nuevos=data.dict(), ip=ip)

    return _get_edificio_or_404(edificio_id)


@router.delete("/{edificio_id}")
async def delete_edificio(edificio_id: int, request: Request, user: dict = Depends(get_current_user)):
    """Eliminación lógica de un edificio (master/administrador)"""
    if user["rol"] not in ("master", "administrador"):
        raise HTTPException(status_code=403, detail="Permiso denegado")

    _check_edificio_acceso(edificio_id, user)
    old = _get_edificio_or_404(edificio_id)

    execute(
        'UPDATE "edificios" SET "EstadoAuditoria" = FALSE, "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW() WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (user["username"], edificio_id)
    )

    ip = request.client.host if request.client else None
    log_auditoria("edificios", "DELETE", user["id"], user["username"], edificio_id, datos_previos=old, ip=ip)

    return {"message": "Edificio eliminado correctamente", "id": edificio_id}
