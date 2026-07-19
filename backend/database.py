# database.py - Versión con psycopg2 directo (compatible Python 3.14)
import psycopg2
from psycopg2 import pool
from psycopg2.extras import RealDictCursor
from contextlib import contextmanager
from config import settings
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Pool de conexiones reutilizables
db_pool = None

def init_db_pool():
    """Inicializar el pool de conexiones"""
    global db_pool
    try:
        db_pool = psycopg2.pool.SimpleConnectionPool(
            minconn=1,
            maxconn=10,
            dsn=settings.DATABASE_URL,
            options="-c timezone=UTC"
        )
        logger.info("✅ Pool de conexiones PostgreSQL inicializado")
        return True
    except Exception as e:
        logger.error(f"❌ Error al inicializar pool DB: {e}")
        return False

@contextmanager
def get_db_cursor(commit=False):
    """
    Context manager para obtener cursor de DB.
    Uso: with get_db_cursor(commit=True) as cur: ...
    """
    if db_pool is None:
        init_db_pool()
    
    conn = db_pool.getconn()
    try:
        cur = conn.cursor(cursor_factory=RealDictCursor)
        try:
            yield cur
            if commit:
                conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()
    finally:
        db_pool.putconn(conn)

def verify_db_connection():
    """Verificar conexión a PostgreSQL"""
    try:
        with get_db_cursor() as cur:
            cur.execute("SELECT current_database(), version()")
            db_name, pg_version = cur.fetchone()
            logger.info(f"✅ Conexión exitosa: DB={db_name}, PostgreSQL={pg_version[:40]}...")
            return True
    except Exception as e:
        logger.error(f"❌ Error de conexión: {e}")
        return False

# Funciones utilitarias para queries comunes
def fetch_one(query: str, params: tuple = None):
    """Ejecutar query y retornar una fila como dict"""
    with get_db_cursor() as cur:
        cur.execute(query, params or ())
        row = cur.fetchone()
        if row:
            if isinstance(row, dict):
                return dict(row)
            cols = [desc[0] for desc in cur.description]
            return dict(zip(cols, row))
        return None

def fetch_all(query: str, params: tuple = None):
    """Ejecutar query y retornar todas las filas como lista de dicts"""
    with get_db_cursor() as cur:
        cur.execute(query, params or ())
        rows = cur.fetchall()
        if not rows:
            return []
        if isinstance(rows[0], dict):
            return [dict(r) for r in rows]
        cols = [desc[0] for desc in cur.description]
        return [dict(zip(cols, row)) for row in rows]

def execute(query: str, params: tuple = None, return_id: bool = False):
    """Ejecutar INSERT/UPDATE/DELETE.
       Si return_id=True y la query tiene RETURNING, retorna el ID obtenido con fetchone()"""
    with get_db_cursor(commit=True) as cur:
        cur.execute(query, params or ())
        if return_id:
            row = cur.fetchone()
            if row:
                return row[0] if not isinstance(row, dict) else list(row.values())[0]
            return None
        return cur.rowcount