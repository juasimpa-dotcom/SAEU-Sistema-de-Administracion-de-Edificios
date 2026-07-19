import sys
sys.path.insert(0, r'C:\Users\juasi\AdministracionEdificios\edificios\backend')
from database import fetch_all
for tbl in ['expensas_detalle_unidad', 'cargos_extra_unidad', 'servicios_lecturas']:
    print(f"\n=== {tbl} ===")
    rows = fetch_all(f"SELECT column_name, data_type FROM information_schema.columns WHERE table_name = '{tbl}' ORDER BY ordinal_position")
    for r in rows:
        print(f"  {r['column_name']} ({r['data_type']})")
