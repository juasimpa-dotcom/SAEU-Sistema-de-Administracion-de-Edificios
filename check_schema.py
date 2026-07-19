import sys
sys.path.insert(0, r'C:\Users\juasi\AdministracionEdificios\edificios\backend')
from database import fetch_all
rows = fetch_all("SELECT column_name, data_type FROM information_schema.columns WHERE table_name = 'servicios_lecturas' ORDER BY ordinal_position")
for r in rows:
    print(r['column_name'], r['data_type'])
