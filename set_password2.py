import sys
sys.path.insert(0, r'C:\Users\juasi\AdministracionEdificios\edificios\backend')
from database import execute
from auth import get_password_hash

pw_hash = get_password_hash("admin123")
print("New hash:", pw_hash)
execute('UPDATE "usuarios" SET "PasswordHash" = %s WHERE "Id" = 1', (pw_hash,))
print("Password updated for MASTER")
