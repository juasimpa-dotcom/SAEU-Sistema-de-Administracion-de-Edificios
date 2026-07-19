import psycopg2
conn = psycopg2.connect(host="localhost", port=5432, database="DBEdificios", user="postgres", password="Edificios12345678!")
cur = conn.cursor()
cur.execute('SELECT "Id", "Nombre" FROM "roles" WHERE "EstadoAuditoria" = TRUE')
for row in cur.fetchall():
    print(f'Id={row[0]}, Nombre="{row[1]}"')
cur.close()
conn.close()
