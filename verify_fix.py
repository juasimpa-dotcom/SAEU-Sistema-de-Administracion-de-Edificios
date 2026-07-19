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

# 1. Probar pendientes con diferentes filtros (como lo haria el frontend)
print("=== 1. PENDIENTES estado=pendiente ===")
code, data = req("GET", "/api/pagos/pendientes?edificio_id=1&estado=pendiente", token=token)
print(f"Status: {code}, Count: {len(data) if isinstance(data, list) else 'N/A'}")
if isinstance(data, list):
    for d in data:
        print(f"  #{d['Id']}: Tipo={d['ConceptoTipo']} | Unidad={d.get('NombreUnidad')} | Monto={d.get('Monto')} | Estado={d['EstadoPago']}")

print("\n=== 2. PENDIENTES estado=en_mora ===")
code, data = req("GET", "/api/pagos/pendientes?edificio_id=1&estado=en_mora", token=token)
print(f"Status: {code}, Count: {len(data) if isinstance(data, list) else 'N/A'}")
if isinstance(data, list):
    for d in data:
        print(f"  #{d['Id']}: Tipo={d['ConceptoTipo']} | Estado={d['EstadoPago']}")
else:
    print(data)

print("\n=== 3. PENDIENTES estado=pagado ===")
code, data = req("GET", "/api/pagos/pendientes?edificio_id=1&estado=pagado", token=token)
print(f"Status: {code}, Count: {len(data) if isinstance(data, list) else 'N/A'}")
if isinstance(data, list):
    for d in data:
        print(f"  #{d['Id']}: Tipo={d['ConceptoTipo']} | Estado={d['EstadoPago']}")

print("\n=== 4. PENDIENTES con periodo ===")
code, data = req("GET", "/api/pagos/pendientes?edificio_id=1&estado=pendiente&periodo=2026-06", token=token)
print(f"Status: {code}, Count: {len(data) if isinstance(data, list) else 'N/A'}")
if isinstance(data, list):
    for d in data:
        print(f"  #{d['Id']}: Tipo={d['ConceptoTipo']} | Periodo={d.get('Periodo')} | Estado={d['EstadoPago']}")

print("\n=== 5. PAGOS listar (sin filtro) ===")
code, data = req("GET", "/api/pagos?edificio_id=1", token=token)
print(f"Status: {code}, Count: {len(data) if isinstance(data, list) else 'N/A'}")
if isinstance(data, list) and len(data) > 0:
    for d in data[:3]:
        print(f"  #{d['Id']}: Concepto={d['ConceptoTipo']} | Monto={d.get('MontoPagado')}")
