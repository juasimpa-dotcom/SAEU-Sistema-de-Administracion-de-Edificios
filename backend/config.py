# config.py - Versión compatible con Python 3.14 + Pydantic 2.x
from pathlib import Path
from dotenv import load_dotenv
import os

# 🔥 CARGA EXPLÍCITA del .env - PRIMERO que todo
BASE_DIR = Path(__file__).resolve().parent
env_path = BASE_DIR / ".env"

if env_path.exists():
    load_dotenv(dotenv_path=env_path, override=False)
    # print(f".env cargado: {env_path}")
else:
    raise FileNotFoundError(f"❌ Archivo .env no encontrado en: {env_path}")

# Clase simple de configuración (SIN Pydantic para evitar conflictos)
class Settings:
    """Configuración de la aplicación"""
    
    # === Campos obligatorios ===
    DATABASE_URL: str = os.getenv("DATABASE_URL")
    JWT_SECRET: str = os.getenv("JWT_SECRET")
    
    # === Campos opcionales con valores por defecto ===
    JWT_ALGORITHM: str = os.getenv("JWT_ALGORITHM", "HS256")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "60"))
    APP_ENV: str = os.getenv("APP_ENV", "development")
    DEBUG: bool = os.getenv("DEBUG", "True").lower() in ("true", "1", "yes", "on")
    FRONTEND_PATH: str = os.getenv("FRONTEND_PATH", "./frontend")
    WA_API_URL: str = os.getenv("WA_API_URL", "")
    WA_API_TOKEN: str = os.getenv("WA_API_TOKEN", "")
    
    # === Validación al inicializar ===
    def __post_init__(self):
        if not self.DATABASE_URL:
            raise ValueError("❌ DATABASE_URL es obligatorio en .env")
        if not self.JWT_SECRET:
            raise ValueError("❌ JWT_SECRET es obligatorio en .env")
        if len(self.JWT_SECRET) < 16:
            raise ValueError("❌ JWT_SECRET debe tener al menos 16 caracteres")
    
    # === Propiedades útiles ===
    @property
    def FRONTEND_ABSOLUTE_PATH(self) -> Path:
        """Ruta absoluta al frontend"""
        return (BASE_DIR / self.FRONTEND_PATH).resolve()
    
    @property
    def is_production(self) -> bool:
        return self.APP_ENV.lower() == "production"

# Instancia única (singleton)
settings = Settings()

# Ejecutar validaciones manualmente (ya que no usamos Pydantic)
if not settings.DATABASE_URL:
    raise RuntimeError("❌ ERROR: DATABASE_URL no está definida en .env")
if not settings.JWT_SECRET:
    raise RuntimeError("❌ ERROR: JWT_SECRET no está definida en .env")
if len(settings.JWT_SECRET) < 16:
    raise RuntimeError("[ERROR] JWT_SECRET debe tener minimo 16 caracteres para seguridad")

print(f"[OK] Configuracion cargada: DEBUG={settings.DEBUG}, ENV={settings.APP_ENV}")