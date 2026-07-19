# crud.py - Funciones CRUD genéricas para reutilización
# Este archivo provee operaciones comunes sobre la base de datos.
# Los routers individuales (edificios.py, unidades.py, etc.) importan
# directamente desde database.py (fetch_one, fetch_all, execute) y
# definen sus propias operaciones específicas.
#
# Para mantener la consistencia, cualquier nueva operación CRUD que
# sea reutilizable entre múltiples routers debe agregarse aquí.

from database import fetch_one, fetch_all, execute
from typing import Optional, Any

def get_by_id(table: str, id: int, columns: str = "*") -> Optional[dict]:
    """Obtener un registro por su ID"""
    return fetch_one(
        f'SELECT {columns} FROM "{table}" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (id,)
    )

def list_all(table: str, columns: str = "*", order_by: str = "Id") -> list:
    """Listar todos los registros activos"""
    return fetch_all(
        f'SELECT {columns} FROM "{table}" WHERE "EstadoAuditoria" = TRUE ORDER BY "{order_by}"'
    )

def soft_delete(table: str, id: int, username: str) -> bool:
    """Eliminación lógica de un registro"""
    rows = execute(
        f'UPDATE "{table}" SET "EstadoAuditoria" = FALSE, "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW() WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (username, id)
    )
    return rows > 0
