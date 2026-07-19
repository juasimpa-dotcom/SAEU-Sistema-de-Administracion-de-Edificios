import sys
sys.path.insert(0, r'C:\Users\juasi\AdministracionEdificios\edificios\backend')
from database import fetch_all
users = fetch_all('SELECT "Username", "PasswordHash" FROM "usuarios" WHERE "EstadoAuditoria" = TRUE')
for u in users:
    print(u['Username'], '->', repr(u['PasswordHash'][:80]))
