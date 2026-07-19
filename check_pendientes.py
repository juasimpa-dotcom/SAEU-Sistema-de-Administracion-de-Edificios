import sys, json, urllib.request, urllib.parse

BASE = "http://localhost:8000"
TIMEOUT = 5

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

def p(obj):
    print(json.dumps(obj, indent=2, default=str))

login_data = urllib.parse.urlencode({"username": "MASTER", "password": "admin123"}).encode()
r = urllib.request.Request(BASE + "/api/auth/login", data=login_data, method="POST")
with urllib.request.urlopen(r, timeout=TIMEOUT) as resp:
    login = json.loads(resp.read())
token = login["access_token"]
print("== LOGIN OK ==\n")

# Check all pending debts
print("=== PENDIENTES (estado=pendiente) ===")
code, data = req("GET", "/api/pagos/pendientes?edificio_id=1&estado=pendiente", token=token)
print(f"Status: {code}")
if code == 200:
    print(f"Total: {len(data)}")
    for d in data:
        print(f"  #{d.get('Id')}: Tipo={d.get('ConceptoTipo')} | Unidad={d.get('UnidadId')} | Desc={str(d.get('Descripcion',''))[:50]} | Monto={d.get('Monto')} | Venc={d.get('FechaVencimiento')} | Estado={d.get('EstadoPago')}")
else:
    p(data)

# Check pagos
print("\n=== PAGOS EXISTENTES ===")
code, data = req("GET", "/api/pagos", token=token)
print(f"Status: {code}")
if code == 200:
    print(f"Total: {len(data)}")
    for d in data[:5]:
        print(f"  #{d.get('Id')}: Unidad={d.get('UnidadId')} | Concepto={d.get('ConceptoTipo')} | Monto={d.get('Monto')} | Estado={d.get('Estado')}")
else:
    p(data)

# Check all cargos with more detail
print("\n=== ALL CARGOS ===")
for lid in [1, 2]:
    code, data = req("GET", f"/api/servicios/lecturas/{lid}/cargos", token=token)
    if code == 200:
        for c in data:
            print(f"  Lect#{lid} Cargo#{c['Id']}: Unidad={c.get('UnidadNombre')} | Monto={c.get('Monto')} | Estado={c.get('EstadoPago')} | TipoServicio={c.get('TipoServicio')} | Periodo={c.get('Periodo')}")
    else:
        print(f"  Lect#{lid}: {p(data)}")
