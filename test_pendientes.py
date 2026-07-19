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

# Test pendientes
print("=== PENDIENTES (no filter) ===")
code, data = req("GET", "/api/pagos/pendientes", token=token)
print(f"Status: {code}, Count: {len(data) if isinstance(data, list) else 'N/A'}")
if isinstance(data, list):
    for d in data[:10]:
        print(f"  #{d.get('Id')}: Tipo={d.get('ConceptoTipo')} | Unidad={d.get('UnidadId')} | Monto={d.get('Monto')} | Estado={d.get('EstadoPago')} | Venc={str(d.get('FechaVencimiento',''))[:10]} | Dias={d.get('DiasVencido')} | Unidad={d.get('NombreUnidad')} | Prop={d.get('Propietario')}")
else:
    print(json.dumps(data, indent=2, default=str)[:1000])

# Filter by edificio
print("\n=== PENDIENTES (edificio=1, estado=pendiente) ===")
code, data = req("GET", "/api/pagos/pendientes?edificio_id=1&estado=pendiente", token=token)
print(f"Status: {code}, Count: {len(data) if isinstance(data, list) else 'N/A'}")
if isinstance(data, list):
    for d in data:
        print(f"  #{d.get('Id')}: Tipo={d.get('ConceptoTipo')} | Unid={d.get('UnidadId')} | Monto={d.get('Monto')} | Estado={d.get('EstadoPago')}")
else:
    print(json.dumps(data, indent=2, default=str)[:1000])

# Test cargos
print("\n=== CARGOS for lectura #1 (agua) ===")
code, data = req("GET", "/api/servicios/lecturas/1/cargos", token=token)
if code == 200:
    for c in data:
        print(f"  #{c['Id']}: Unidad={c.get('NombreUnidad')} | Monto={c.get('MontoCargado')} | Estado={c.get('EstadoPago')}")
else:
    print(json.dumps(data, indent=2, default=str))

print("\n=== CARGOS for lectura #2 (luz) ===")
code, data = req("GET", "/api/servicios/lecturas/2/cargos", token=token)
if code == 200:
    for c in data:
        print(f"  #{c['Id']}: Unidad={c.get('NombreUnidad')} | Monto={c.get('MontoCargado')} | Estado={c.get('EstadoPago')}")
else:
    print(json.dumps(data, indent=2, default=str))
