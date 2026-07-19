import sys, json, urllib.request, urllib.parse
from datetime import datetime, date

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

# 1. Get unidades for the building
print("=== STEP 1: Get unidades for edificio 1 ===")
code, data = req("GET", "/api/servicios/unidades-por-edificio/1", token=token)
print(f"Status: {code}")
if code == 200:
    for u in data:
        print(f"  #{u['Id']}: {u['NombreUnidad']} | Medidor={u['TieneMedidor']} | Hab={u['NumHabitantes']} | ParticipaProrrateo={u.get('ParticipaProrrateo')} | InquilinoId={u.get('InquilinoId')}")
else:
    p(data)

print("\n=== STEP 2: Create a building lectura for 'agua' ===")
today = date.today().isoformat()
periodo = f"{today[:7]}"  # YYYY-MM
lectura_data = {
    "edificio_id": 1,
    "tipo_servicio": "agua",
    "periodo": periodo,
    "lectura_anterior": 1000,
    "lectura_actual": 1500,
    "monto_total": 2000.00,
    "metodo_cargo": "medidores_individuales"
}
code, data = req("POST", "/api/servicios/lecturas", data=lectura_data, token=token)
print(f"Status: {code}")
if code == 201:
    lectura_id = data.get("Id") or data.get("id")
    print(f"Lectura created: Id={lectura_id}")
    p(data)
else:
    p(data)
    sys.exit(1)

print("\n=== STEP 3: Get lectura details ===")
code, data = req("GET", f"/api/servicios/lecturas/{lectura_id}", token=token)
print(f"Status: {code}")
if code == 200:
    p(data)
else:
    p(data)

print(f"\n=== STEP 4: Save unidad readings for lectura {lectura_id} ===")
# All 4 units have TieneMedidor=True, so we need readings for all
unidad_readings = [
    {"unidad_id": 1, "lectura_actual": 120, "consumo": 120},
    {"unidad_id": 2, "lectura_actual": 80, "consumo": 80},
    {"unidad_id": 3, "lectura_actual": 150, "consumo": 150},
    {"unidad_id": 4, "lectura_actual": 100, "consumo": 100},
]
total_consumo = sum(u["consumo"] for u in unidad_readings)
print(f"Total consumption: {total_consumo}")
code, data = req("POST", f"/api/servicios/lecturas/{lectura_id}/unidades", data=unidad_readings, token=token)
print(f"Status: {code}")
if code == 200:
    p(data)
else:
    p(data)

print(f"\n=== STEP 5: Calculate charges for lectura {lectura_id} ===")
code, data = req("POST", f"/api/servicios/lecturas/{lectura_id}/calcular", token=token)
print(f"Status: {code}")
if code == 200:
    p(data)
else:
    p(data)

print(f"\n=== STEP 6: Get cargos for lectura {lectura_id} ===")
code, data = req("GET", f"/api/servicios/lecturas/{lectura_id}/cargos", token=token)
print(f"Status: {code}")
if code == 200:
    for c in data:
        print(f"  Cargo #{c['Id']}: Unidad={c.get('UnidadNombre')} | Monto={c.get('Monto')} | Estado={c.get('EstadoPago')}")
else:
    p(data)

print("\n=== STEP 7: Check pending debts via /api/pagos/pendientes ===")
code, data = req("GET", "/api/pagos/pendientes?edificio_id=1&estado=pendiente", token=token)
print(f"Status: {code}")
if code == 200:
    print(f"Total pendientes: {len(data)}")
    for d in data[:10]:
        print(f"  {d.get('ConceptoTipo')}: Unidad={d.get('UnidadId')} | {d.get('Descripcion','')} | Monto={d.get('Monto')} | Estado={d.get('EstadoPago')}")
else:
    p(data)
