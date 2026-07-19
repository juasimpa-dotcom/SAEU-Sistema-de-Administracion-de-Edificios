# main.py - Versión compatible con psycopg2 (database.py actual)
from fastapi import FastAPI, Request, HTTPException, Depends, status, BackgroundTasks
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import OAuth2PasswordRequestForm
from pathlib import Path
import os

# ✅ Imports locales (sin prefijo 'backend.')
from config import settings
from database import init_db_pool, verify_db_connection, get_db_cursor, fetch_one, fetch_all, execute
from auth import require_role, get_current_user
from utils import init_storage
from routers import roles 

# Routers
from routers import auth, edificios, unidades, expensas, pagos, reportes, propietarios, inquilinos, notificaciones, usuarios, configuracion, servicios, historial, multas

# ==========================================
# INICIALIZACIÓN
# ==========================================

# Inicializar pool de conexiones PostgreSQL
if not init_db_pool():
    raise RuntimeError("❌ No se pudo conectar a PostgreSQL. Verifica credenciales en .env")

# Verificar conexión
if not verify_db_connection():
    raise RuntimeError("❌ Falló la verificación de conexión a DB")

# Inicializar directorios de almacenamiento
init_storage()

# ==========================================
# APP FASTAPI
# ==========================================

app = FastAPI(
    title="SAEU - Sistema de Administración de Edificios",
    version="1.0.0",
    docs_url="/api/docs" if settings.DEBUG else None,
    redoc_url="/api/redoc" if settings.DEBUG else None
)

# CORS - Más permisivo en desarrollo
if settings.DEBUG:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

# ==========================================
# FRONTEND ESTÁTICO
# ==========================================

frontend_path = settings.FRONTEND_ABSOLUTE_PATH

if frontend_path.exists():
    app.mount("/assets", StaticFiles(directory=str(frontend_path / "assets")), name="assets")
else:
    print(f"⚠️ Advertencia: Frontend no encontrado en {frontend_path}")

# Montar almacenamiento de recibos/reportes
storage_path = (Path(__file__).parent / "storage").resolve()
if storage_path.exists():
    app.mount("/storage", StaticFiles(directory=str(storage_path)), name="storage")

@app.get("/")
async def serve_frontend():
    """Sirve el index.html como punto de entrada"""
    index_path = frontend_path / "index.html"
    if index_path.exists():
        return FileResponse(str(index_path))
    return JSONResponse({
        "message": "🚀 SAEU API - Backend activo", 
        "docs": "/api/docs" if settings.DEBUG else None,
        "health": "/api/health"
    })

@app.get("/pages/{page_name}.html")
async def serve_page(page_name: str):
    """Sirve páginas internas del frontend"""
    path = frontend_path / "pages" / f"{page_name}.html"
    if path.exists():
        return FileResponse(str(path))
    raise HTTPException(status_code=404, detail="Página no encontrada")

import psycopg2

@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception):
    if isinstance(exc, psycopg2.Error):
        msg = str(exc).strip()
        if "violates unique constraint" in msg:
            return JSONResponse(status_code=409, content={"detail": "Ya existe un registro con esa misma combinación de Edificio, Tipo de Servicio y Período"})
        return JSONResponse(status_code=400, content={"detail": f"Error en la base de datos: {msg[:200]}"})
    raise exc

# ==========================================
# API ROUTERS
# ==========================================

app.include_router(auth.router, prefix="/api/auth", tags=["Autenticación"])
app.include_router(edificios.router, prefix="/api/edificios", tags=["Edificios"])
app.include_router(unidades.router, prefix="/api/unidades", tags=["Unidades"])
app.include_router(expensas.router, prefix="/api/expensas", tags=["Expensas"], dependencies=[Depends(require_role('master', 'administrador'))])
app.include_router(pagos.router, prefix="/api/pagos", tags=["Pagos"], dependencies=[Depends(require_role('master', 'administrador'))])
app.include_router(reportes.router, prefix="/api/reportes", tags=["Reportes"], dependencies=[Depends(require_role('master', 'administrador'))])
app.include_router(propietarios.router, prefix="/api/propietarios", tags=["Propietarios"])
app.include_router(inquilinos.router, prefix="/api/inquilinos", tags=["Inquilinos"])
app.include_router(notificaciones.router, prefix="/api/notificaciones", tags=["Notificaciones"])
app.include_router(usuarios.router, prefix="/api/usuarios", tags=["Usuarios"])
app.include_router(configuracion.router, prefix="/api/configuracion", tags=["Configuración"])
app.include_router(roles.router, prefix="/api/roles", tags=["Roles"])
app.include_router(servicios.router, prefix="/api/servicios", tags=["Servicios Básicos"])
app.include_router(historial.router, prefix="/api/historial", tags=["Historial"])
app.include_router(multas.router, prefix="/api/multas", tags=["Multas"], dependencies=[Depends(require_role('master', 'administrador'))])

# ==========================================
# ENDPOINTS UTILITARIOS
# ==========================================

@app.get("/api/health")
async def health_check():
    """Health check para monitoreo"""
    return {"status": "ok", "database": "connected", "env": settings.APP_ENV}

# ==========================================
# ENTRY POINT
# ==========================================

if __name__ == "__main__":
    import uvicorn
    # host="0.0.0.0" permite acceso desde LAN (mismo router)
    uvicorn.run(
        "main:app", 
        host="0.0.0.0", 
        port=8000, 
        reload=settings.DEBUG,
        log_level="info" if settings.DEBUG else "warning"
    )