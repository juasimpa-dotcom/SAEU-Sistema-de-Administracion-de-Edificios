import sys
sys.path.insert(0, r'C:\Users\juasi\AdministracionEdificios\edificios\backend')
from database import fetch_all, fetch_one
users = fetch_all('SELECT "Id", "Username", "RolId" FROM "usuarios" WHERE "EstadoAuditoria" = TRUE')
print('Users:', [(u['Id'], u['Username'], u['RolId']) for u in users])
# check roles
roles = fetch_all('SELECT "Id", "Nombre" FROM "roles" WHERE "EstadoAuditoria" = TRUE')
print('Roles:', [(r['Id'], r['Nombre']) for r in roles])
# Check a specific user's password hash
admin = fetch_one('SELECT "Username", "PasswordHash" FROM "usuarios" WHERE "Username" = %s', ('admin',))
if admin:
    print('Admin hash:', admin['PasswordHash'][:50])
