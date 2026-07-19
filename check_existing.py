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

# List all lecturas
print("=== ALL LECTURAS ===")
code, data = req("GET", "/api/servicios/lecturas", token=token)
print(f"Status: {code}")
if code == 200:
    print(f"Total: {len(data)}")
    for l in data:
        print(f"  #{l['Id']}: Edif={l['EdificioId']} | Tipo={l['TipoServicio']} | Periodo={l['Periodo']} | Metodo={l['MetodoCargo']} | Estado={l.get('Estado', 'N/A')}")
else:
    p(data)

# Check lecturas_unidad for existing lecturas
if code == 200 and len(data) > 0:
    for l in data[:1]:
        lid = l['Id']
        print(f"\n=== UNIDADES for lectura #{lid} ===")
        code2, data2 = req("GET", f"/api/servicios/lecturas/{lid}/unidades", token=token)
        print(f"Status: {code2}")
        if code2 == 200:
            for u in data2:
                print(f"  Unidad #{u.get('UnidadId')}: LectAnt={u.get('LecturaAnterior')} | LectAct={u.get('LecturaActual')} | Consumo={u.get('Consumo')}")
        else:
            p(data2)

        print(f"\n=== CARGOS for lectura #{lid} ===")
        code3, data3 = req("GET", f"/api/servicios/lecturas/{lid}/cargos", token=token)
        print(f"Status: {code3}")
        if code3 == 200:
            for c in data3:
                print(f"  Cargo #{c['Id']}: Unidad={c.get('UnidadNombre')} | Monto={c.get('Monto')} | Estado={c.get('EstadoPago')}")
        else:
            p(data3)
