# auth.py - Funciones de seguridad JWT (compatible con psycopg2)
from datetime import datetime, timedelta
from jose import JWTError, jwt
import bcrypt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from config import settings
from database import fetch_one
from schemas import Token, TokenData
import logging

logger = logging.getLogger(__name__)

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")

def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verificar contraseña contra hash bcrypt"""
    try:
        return bcrypt.checkpw(plain_password.encode('utf-8'), hashed_password.encode('utf-8'))
    except Exception:
        return False

def get_password_hash(password: str) -> str:
    """Generar hash bcrypt para contraseña"""
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode('utf-8'), salt).decode('utf-8')

def create_access_token(data: dict, expires_delta: timedelta | None = None) -> str:
    """Generar token JWT con expiración"""
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=15))
    to_encode.update({"exp": expire, "iat": datetime.utcnow()})
    return jwt.encode(to_encode, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)

async def get_current_user(token: str = Depends(oauth2_scheme)):
    """
    Dependencia para obtener usuario actual desde token JWT
    Retorna dict con datos del usuario (no objeto ORM)
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Credenciales inválidas o sesión expirada",
        headers={"WWW-Authenticate": "Bearer"},
    )
    
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM], options={"verify_exp": False})
        username: str = payload.get("sub")
        user_id: int = payload.get("user_id")
        rol: str = payload.get("rol")
        
        if username is None or user_id is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception
    
    # Consultar usuario en DB usando psycopg2
    user = fetch_one(
        'SELECT "Id", "Username", "RolId" FROM "usuarios" WHERE "Username" = %s AND "Id" = %s AND "EstadoAuditoria" = TRUE',
        (username, user_id)
    )
    
    if user is None:
        raise credentials_exception
    
    # Obtener nombre del rol
    role = fetch_one('SELECT "Nombre" FROM "roles" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE', (user["RolId"],))
    
    if not role:
        raise credentials_exception
    
    return {
        "id": user["Id"],
        "username": user["Username"],
        "rol": role["Nombre"]
    }

def require_role(*allowed_roles: str):
    """
    Dependencia para restringir acceso por rol
    Uso: dependencies=[Depends(require_role('master', 'administrador'))]
    """
    def role_checker(current_user: dict = Depends(get_current_user)):
        if current_user["rol"] not in allowed_roles and 'master' not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Permiso denegado. Roles requeridos: {', '.join(allowed_roles)}"
            )
        return current_user
    return role_checker