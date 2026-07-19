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

# Pay the 3 remaining cargos
payments = [
    (6, 2, 1058.82),
    (7, 3, 1411.76),
    (8, 4, 2117.65),
]

for cargo_id, unidad_id, monto in payments:
    pay_data = {
        "unidad_id": unidad_id,
        "concepto_tipo": "servicios_basicos",
        "concepto_detalle_id": cargo_id,
        "monto_pagado": monto,
        "metodo_pago": "transferencia",
        "fecha_pago": "2026-06-02"
    }
    code, data = req("POST", "/api/pagos/", data=pay_data, token=token)
    if code == 201:
        print(f"PAID cargo #{cargo_id}: OK (pago_id={data.get('pago_id')})")
    else:
        print(f"PAID cargo #{cargo_id}: FAIL {data.get('error', '')[:100]}")

# Verify all paid
print("\n=== VERIFY all cargos ===")
code, data = req("GET", "/api/servicios/lecturas/2/cargos", token=token)
if code == 200:
    for c in data:
        if c['Id'] in (5, 6, 7, 8):
            print(f"  #{c['Id']}: Unidad={c.get('NombreUnidad')} | Monto={c.get('MontoCargado')} | Estado={c.get('EstadoPago')} | PagoId={c.get('PagoId')}")

# Check no pending debts remain
print("\n=== PENDIENTES (estado=pendiente) ===")
code, data = req("GET", "/api/pagos/pendientes?estado=pendiente", token=token)
if code == 200:
    print(f"Count: {len(data)} (expected: 0)")
    for d in data:
        print(f"  #{d.get('Id')}: Tipo={d.get('ConceptoTipo')} | Estado={d.get('EstadoPago')}")

# Check pagos list
print("\n=== ALL PAGOS ===")
code, data = req("GET", "/api/pagos", token=token)
if code == 200:
    print(f"Total pagos: {len(data)}")
    for d in data:
        print(f"  #{d.get('Id')}: Unidad={d.get('UnidadId')} | Concepto={d.get('ConceptoTipo')} | DetalleId={d.get('ConceptoDetalleId')} | Monto={d.get('MontoPagado')} | EstadoPago=?")
