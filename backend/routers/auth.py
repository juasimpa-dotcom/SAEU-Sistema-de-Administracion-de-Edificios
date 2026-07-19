# routers/auth.py - Login con psycopg2
from datetime import timedelta
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from database import fetch_one, fetch_all
from auth import verify_password, create_access_token, get_current_user
from config import settings
from schemas import Token

router = APIRouter()

@router.get("/me")
async def get_me(user: dict = Depends(get_current_user)):
    """Retornar datos del usuario autenticado"""
    return user

@router.post("/login", response_model=Token)
async def login(form_data: OAuth2PasswordRequestForm = Depends()):
    """
    Autenticacion de usuario - Retorna token JWT
    Uso: POST /api/auth/login con form-data: username, password
    """
    # Buscar usuario activo
    user = fetch_one(
        'SELECT "Id", "Username", "PasswordHash", "RolId" FROM "usuarios" WHERE "Username" = %s AND "EstadoAuditoria" = TRUE',
        (form_data.username,)
    )

    # Validar credenciales
    if not user or not verify_password(form_data.password, user["PasswordHash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuario o contrasena incorrectos",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Obtener nombre del rol
    role = fetch_one('SELECT "Nombre" FROM "roles" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE', (user["RolId"],))

    if not role:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Rol de usuario no valido"
        )

    # Obtener edificios accesibles
    user_row = fetch_one('SELECT "EdificiosAcceso" FROM "usuarios" WHERE "Id" = %s', (user["Id"],))
    acceso_ids = user_row.get("EdificiosAcceso") if user_row else None
    edificios = []
    rol_nombre = role["Nombre"]

    if rol_nombre in ("master", "administrador"):
        if rol_nombre == "administrador" and acceso_ids and len(acceso_ids) > 0:
            placeholders = ",".join(["%s"] * len(acceso_ids))
            raw = fetch_all(
                f'SELECT "Id", "Nombre" FROM "edificios" WHERE "Id" IN ({placeholders}) AND "EstadoAuditoria" = TRUE ORDER BY "Nombre"',
                tuple(acceso_ids)
            )
        else:
            raw = fetch_all(
                'SELECT "Id", "Nombre" FROM "edificios" WHERE "EstadoAuditoria" = TRUE ORDER BY "Nombre"'
            )
        edificios = [{"id": r["Id"], "nombre": r["Nombre"]} for r in raw]
    else:
        # Para propietario/inquilino: edificios donde tiene unidades
        raw = fetch_all(
            """SELECT DISTINCT e."Id", e."Nombre" FROM "edificios" e
               JOIN "unidades" u ON u."EdificioId" = e."Id"
               WHERE (u."PropietarioId" IN (SELECT "Id" FROM "propietarios" WHERE "UsuarioSistemaId" = %s)
                  OR u."InquilinoId" IN (SELECT "Id" FROM "inquilinos" WHERE "UsuarioSistemaId" = %s))
               AND e."EstadoAuditoria" = TRUE
               ORDER BY e."Nombre" """,
            (user["Id"], user["Id"])
        )
        edificios = [{"id": r["Id"], "nombre": r["Nombre"]} for r in raw]

    # Crear token de acceso
    access_token = create_access_token(
        data={
            "sub": user["Username"],
            "user_id": user["Id"],
            "rol": rol_nombre
        },
        expires_delta=timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user_id": user["Id"],
        "rol": rol_nombre,
        "edificios": edificios
    }