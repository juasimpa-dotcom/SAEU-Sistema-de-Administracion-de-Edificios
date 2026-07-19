from fastapi import APIRouter, Depends, HTTPException, status, Query, Request
from database import fetch_one, fetch_all
from auth import get_current_user
from utils import log_auditoria, calcular_morosidad, exportar_csv
from schemas import ExportarReporteRequest
from datetime import datetime

router = APIRouter()


@router.get("/morosidad")
async def get_morosidad(
    edificio_id: int = Query(...),
    fecha_corte: str = Query(...),
    user: dict = Depends(get_current_user)
):
    edificio = fetch_one(
        'SELECT "Id", "Nombre" FROM "edificios" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (edificio_id,)
    )
    if not edificio:
        raise HTTPException(status_code=404, detail="Edificio no encontrado")

    morosos = calcular_morosidad(edificio_id, fecha_corte)

    total_adeudado = sum(float(r.get("Monto", 0)) for r in morosos) if morosos else 0
    unidades_mora = list(set(r["UnidadId"] for r in morosos)) if morosos else []

    return {
        "edificio_id": edificio_id,
        "edificio_nombre": edificio["Nombre"],
        "fecha_corte": fecha_corte,
        "total_adeudado": total_adeudado,
        "cantidad_unidades_mora": len(unidades_mora),
        "cantidad_cargos_mora": len(morosos),
        "detalles": morosos
    }


@router.post("/exportar")
async def exportar_reporte(data: ExportarReporteRequest, request: Request, user: dict = Depends(get_current_user)):
    edificio = fetch_one(
        'SELECT "Id", "Nombre" FROM "edificios" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (data.edificio_id,)
    )
    if not edificio:
        raise HTTPException(status_code=404, detail="Edificio no encontrado")

    # Construir filtros
    conditions = ['p."EstadoAuditoria" = TRUE', 'u."EdificioId" = %s']
    params = [data.edificio_id]

    if data.periodo:
        conditions.append('p."FechaPago"::TEXT LIKE %s')
        params.append(f"{data.periodo}%")
    if data.fecha_hasta:
        conditions.append('p."FechaPago" <= %s')
        params.append(data.fecha_hasta)

    where = " AND ".join(conditions)
    pagos = fetch_all(
        f"""SELECT p."Id", p."UnidadId", p."ConceptoTipo", p."MontoPagado",
                   p."MetodoPago", p."FechaPago", p."FechaAuditoria",
                   u."Tipo" as "UnidadTipo",
                   COALESCE(pr."NombreCompleto", 'Desconocido') as "Propietario",
                   e."Nombre" as "EdificioNombre"
            FROM "pagos" p
            JOIN "unidades" u ON u."Id" = p."UnidadId" AND u."EstadoAuditoria" = TRUE
            JOIN "edificios" e ON e."Id" = u."EdificioId"
            LEFT JOIN "propietarios" pr ON pr."Id" = u."PropietarioId" AND pr."EstadoAuditoria" = TRUE
            WHERE {where}
            ORDER BY p."FechaPago" DESC""",
        tuple(params)
    )

    if not pagos:
        raise HTTPException(status_code=404, detail="No hay datos para exportar con los filtros especificados")

    for r in pagos:
        r["MontoPagado"] = float(r["MontoPagado"]) if r["MontoPagado"] else 0

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    if data.tipo == "csv":
        campos = ["Id", "UnidadId", "UnidadTipo", "Propietario", "ConceptoTipo", "MontoPagado", "MetodoPago", "FechaPago", "EdificioNombre"]
        data_limpia = [{k: r.get(k, "") for k in campos} for r in pagos]
        filename = f"reporte_pagos_{data.edificio_id}_{timestamp}.csv"
        ruta = exportar_csv(data_limpia, filename)

        ip = request.client.host if request.client else None
        log_auditoria("reportes", "EXPORT_CSV", user["id"], user["username"], data.edificio_id,
                      datos_nuevos={"edificio_id": data.edificio_id, "periodo": data.periodo, "archivo": filename}, ip=ip)

        # Construir ruta relativa para descarga vía /storage
        rel_path = "storage/reportes/" + filename
        return {
            "success": True,
            "tipo": "csv",
            "filename": filename,
            "ruta": rel_path,
            "registros": len(pagos)
        }

    elif data.tipo == "pdf":
        conceptos = []
        total = 0
        for p in pagos:
            conceptos.append({
                "concepto": f"{p['ConceptoTipo']} - Unidad #{p['UnidadId']}",
                "periodo": str(p["FechaPago"])[:7] if p["FechaPago"] else "",
                "monto": f"Bs {p['MontoPagado']:,.2f}"
            })
            total += p["MontoPagado"]

        datos = {
            "edificio_id": data.edificio_id,
            "edificio_nombre": edificio["Nombre"],
            "edificio_direccion": "",
            "numero_correlativo": f"CONSOLIDADO-{timestamp}",
            "correlativo_num": 0,
            "fecha_emision": datetime.now().strftime("%d/%m/%Y %H:%M"),
            "unidad_id": "-",
            "unidad_tipo": "CONSOLIDADO",
            "propietario": "-",
            "inquilino": "-",
            "conceptos": conceptos,
            "monto_total": f"Bs {total:,.2f}",
            "metodo_pago": "Varios",
            "fecha_pago": datetime.now().strftime("%Y-%m-%d")
        }

        filename = f"reporte_consolidado_{data.edificio_id}_{timestamp}.pdf"
        try:
            from utils import CHROME_PATH
            from jinja2 import Environment, FileSystemLoader
            from pathlib import Path
            import subprocess
            import tempfile

            template_dir = Path(__file__).resolve().parent.parent / "templates"
            env = Environment(loader=FileSystemLoader(str(template_dir)))
            template = env.get_template("recibo_template.html")
            html_content = template.render(**datos)

            reportes_dir = Path("storage/reportes").resolve()
            reportes_dir.mkdir(parents=True, exist_ok=True)
            filepath = reportes_dir / filename

            with tempfile.NamedTemporaryFile(suffix='.html', delete=False, mode='w', encoding='utf-8') as f:
                f.write(html_content)
                html_path = f.name

            try:
                subprocess.run(
                    [CHROME_PATH, '--headless', '--disable-gpu', f'--print-to-pdf={filepath}', html_path],
                    check=True, capture_output=True, timeout=30
                )
            finally:
                Path(html_path).unlink(missing_ok=True)

            ext = "pdf"
            ruta = str(filepath)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Error al generar reporte: {e}")

        ip = request.client.host if request.client else None
        log_auditoria("reportes", f"EXPORT_{ext.upper()}", user["id"], user["username"], data.edificio_id,
                      datos_nuevos={"edificio_id": data.edificio_id, "periodo": data.periodo, "archivo": filename}, ip=ip)

        rel_path = "storage/reportes/" + filename
        return {
            "success": True,
            "tipo": ext,
            "filename": filename,
            "ruta": rel_path,
            "registros": len(pagos)
        }

    raise HTTPException(status_code=400, detail="Tipo de exportación no válido. Use 'csv' o 'pdf'")
