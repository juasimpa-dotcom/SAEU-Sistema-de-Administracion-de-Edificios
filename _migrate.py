# encoding: utf-8
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

sys.path.insert(0, 'backend')
from database import execute

try:
    execute('ALTER TABLE "edificios" ADD COLUMN IF NOT EXISTS "MontoMulta" DECIMAL(10,2) DEFAULT 0')
    print("Columna MontoMulta agregada correctamente")
except Exception as e:
    print(f"Error: {e}")

try:
    execute('ALTER TABLE "usuarios" DROP COLUMN IF EXISTS "Activo"')
    print("Columna Activo eliminada de usuarios correctamente")
except Exception as e:
    print(f"Error: {e}")

try:
    execute('ALTER TABLE "unidades" ADD COLUMN IF NOT EXISTS "ComboId" INTEGER DEFAULT NULL')
    print("Columna ComboId agregada a unidades correctamente")
except Exception as e:
    print(f"Error: {e}")

try:
    execute('ALTER TABLE "pagos" ADD COLUMN IF NOT EXISTS "PagadoPorNombre" VARCHAR(200) DEFAULT NULL')
    execute('ALTER TABLE "pagos" ADD COLUMN IF NOT EXISTS "PagadoPorTipo" VARCHAR(20) DEFAULT NULL')
    print("Columnas PagadoPor agregadas a pagos correctamente")
except Exception as e:
    print(f"Error: {e}")

try:
    execute("""
        CREATE TABLE IF NOT EXISTS "saldos_favor" (
            "Id" SERIAL PRIMARY KEY,
            "UnidadId" INTEGER REFERENCES "unidades"("Id") NOT NULL,
            "EdificioId" INTEGER REFERENCES "edificios"("Id") NOT NULL,
            "Saldo" DECIMAL(12,2) NOT NULL DEFAULT 0,
            "FechaCreacion" TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            "UltimaActualizacion" TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            "EstadoAuditoria" BOOLEAN DEFAULT TRUE,
            "UsuarioAuditoria" VARCHAR(100),
            "FechaAuditoria" TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    print("Tabla saldos_favor creada correctamente")
except Exception as e:
    print(f"Error creando saldos_favor: {e}")
