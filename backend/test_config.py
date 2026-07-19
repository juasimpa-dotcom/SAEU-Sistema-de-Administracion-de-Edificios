# test_db_simple.py
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

print("🔍 Probando conexión con psycopg2 directo...\n")

try:
    from database import verify_db_connection, fetch_one, fetch_all
    
    if verify_db_connection():
        print("✅ Conexión a PostgreSQL exitosa")
        
        # Probar consulta simple
        result = fetch_one('SELECT COUNT(*) as total FROM "roles" WHERE "EstadoAuditoria" = TRUE')
        print(f"✅ Roles activos en DB: {result['total']}")
        
        result = fetch_one('SELECT "Username" FROM "usuarios" WHERE "Username" = %s', ('MASTER',))
        if result:
            print(f"✅ Usuario master encontrado: {result['Username']}")
    else:
        print("❌ Fallo en conexión")
        
except Exception as e:
    print(f"❌ Error: {type(e).__name__}: {e}")
    import traceback
    traceback.print_exc()