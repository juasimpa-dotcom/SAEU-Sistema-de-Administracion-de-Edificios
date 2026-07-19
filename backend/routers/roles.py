# backend/routers/roles.py
from fastapi import APIRouter, Depends, HTTPException, status
from database import fetch_all, fetch_one
from auth import require_role

router = APIRouter()

@router.get("/")
async def list_roles(current_user: dict = Depends(require_role('master', 'administrador'))):
    """Listar roles activos para asignación en usuarios"""
    roles = fetch_all(
        'SELECT "Id", "Nombre", "Permisos" FROM "roles" WHERE "EstadoAuditoria" = TRUE ORDER BY "Id"'
    )
    # Retornar solo lo necesario para el frontend
    return [{"id": r["Id"], "nombre": r["Nombre"], "permisos": r["Permisos"]} for r in roles]