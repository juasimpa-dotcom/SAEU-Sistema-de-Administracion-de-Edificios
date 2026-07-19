# Script para resetear la contraseña de MASTER a 12345678
import bcrypt
import psycopg2

DB_CONFIG = dict(
    host="localhost", port=5432, database="DBEdificios",
    user="postgres", password="Edificios12345678!",
)

new_password = "12345678"
hashed = bcrypt.hashpw(new_password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

conn = psycopg2.connect(**DB_CONFIG)
cur = conn.cursor()
cur.execute(
    'UPDATE "usuarios" SET "PasswordHash" = %s WHERE "Username" = %s',
    (hashed, "MASTER")
)
if cur.rowcount:
    conn.commit()
    print(f"OK - Contrasena de MASTER actualizada a: {new_password}")
    print(f"   Hash: {hashed}")
else:
    print("ERROR - No se encontro el usuario MASTER")
    conn.rollback()
cur.close()
conn.close()
