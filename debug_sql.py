import sys, json, urllib.request, urllib.parse

BASE = "http://localhost:8000"
TIMEOUT = 10

def req(method, path, data=None, token=None):
    url = BASE + path
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if data is not None:
        body = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    else:
        body = None
    r = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(r, timeout=TIMEOUT) as resp:
            return resp.getcode(), json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return e.code, {"error": e.read().decode()}
    except Exception as e:
        return 0, {"error": str(e)}

login_data = urllib.parse.urlencode({"username": "MASTER", "password": "admin123"}).encode()
r = urllib.request.Request(BASE + "/api/auth/login", data=login_data, method="POST")
with urllib.request.urlopen(r, timeout=TIMEOUT) as resp:
    login = json.loads(resp.read())
token = login["access_token"]
print("== LOGIN OK ==\n")

# Direct SQL test - bypass endpoint, call DB directly
print("=== Direct DB query (servicios_cargos) ===")
import sys
sys.path.insert(0, r'C:\Users\juasi\AdministracionEdificios\edificios\backend')
from database import fetch_all

rows = fetch_all("""
    SELECT * FROM (
        SELECT
            sc."Id" as "Id",
            sc."UnidadId",
            'servicio' as "ConceptoTipo",
            sl."Periodo",
            sc."MontoCargado" as "Monto",
            sl."FechaVencimiento",
            sc."EstadoPago",
            (CURRENT_DATE - sl."FechaVencimiento") as "DiasVencido",
            u."NombreUnidad",
            COALESCE(p."NombreCompleto", '') as "Propietario"
        FROM "servicios_cargos" sc
        JOIN "servicios_lecturas" sl ON sl."Id" = sc."LecturaId"
        JOIN "unidades" u ON u."Id" = sc."UnidadId"
        LEFT JOIN "propietarios" p ON p."Id" = u."PropietarioId" AND p."EstadoAuditoria" = TRUE
        WHERE sc."EstadoAuditoria" = TRUE
          AND u."EdificioId" = 1
    ) t
    WHERE t."EstadoPago" = 'pendiente'
    ORDER BY t."FechaVencimiento" ASC NULLS LAST
""")
print(f"Rows: {len(rows)}")
for r in rows:
    print(f"  #{r['Id']}: Tipo={r['ConceptoTipo']} | Unidad={r['NombreUnidad']} | Monto={r['Monto']} | Estado={r['EstadoPago']}")

# Test with params
print("\n=== Test with params ===")
rows2 = fetch_all("""
    SELECT * FROM (
        SELECT
            sc."Id", sc."UnidadId",
            'servicio' as "ConceptoTipo",
            sl."Periodo", sc."MontoCargado" as "Monto",
            sl."FechaVencimiento", sc."EstadoPago",
            u."NombreUnidad"
        FROM "servicios_cargos" sc
        JOIN "servicios_lecturas" sl ON sl."Id" = sc."LecturaId"
        JOIN "unidades" u ON u."Id" = sc."UnidadId"
        WHERE sc."EstadoAuditoria" = TRUE
          AND u."EdificioId" = %s
    ) t
    WHERE t."EstadoPago" = %s
""", (1, 'pendiente'))
print(f"Rows: {len(rows2)}")
for r in rows2:
    print(f"  #{r['Id']}: Estado={r['EstadoPago']} | Monto={r['Monto']}")
