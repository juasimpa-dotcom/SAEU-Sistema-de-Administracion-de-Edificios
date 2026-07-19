# routers/notificaciones.py - Envío manual de notificaciones WhatsApp
from fastapi import APIRouter, Depends, HTTPException, status, Request
from database import fetch_one, fetch_all, execute
from auth import get_current_user
from utils import log_auditoria
from schemas import NotificacionWhatsAppRequest
from typing import Optional
from config import settings
import requests
import json
import logging

logger = logging.getLogger(__name__)

router = APIRouter()

DEFAULT_TEMPLATES = [
    {"id": 1, "nombre": "Recordatorio de Pago",
     "contenido": "Estimado {{nombre}}, le recordamos que su pago de {{monto}} correspondiente al periodo {{periodo}} del edificio {{edificio}} (unidad {{unidad}}) esta pendiente. Por favor realice el pago a la brevedad."},
    {"id": 2, "nombre": "Recibo Disponible",
     "contenido": "Estimado {{nombre}}, su recibo {{recibo}} por {{monto}} del periodo {{periodo}} del edificio {{edificio}} (unidad {{unidad}}) ya esta disponible."},
    {"id": 3, "nombre": "Cargo Registrado",
     "contenido": "Estimado {{nombre}}, se ha registrado un nuevo cargo en su unidad {{unidad}} del edificio {{edificio}} por {{monto}}."},
    {"id": 4, "nombre": "Mensaje Generico",
     "contenido": "{{mensaje}}"},
]


def _get_plantillas(edificio_id: int) -> list:
    return list(DEFAULT_TEMPLATES)


@router.get("/datos-mensaje/{unidad_id}")
async def get_datos_mensaje(unidad_id: int, user: dict = Depends(get_current_user)):
    """Retorna datos necesarios para construir el mensaje WhatsApp en el frontend"""

    unidad = fetch_one(
        '''SELECT u."Id", u."EdificioId", u."Tipo", u."NombreUnidad",
                  e."Nombre" as "EdificioNombre"
           FROM "unidades" u
           JOIN "edificios" e ON e."Id" = u."EdificioId"
           WHERE u."Id" = %s AND u."EstadoAuditoria" = TRUE''',
        (unidad_id,)
    )
    if not unidad:
        raise HTTPException(status_code=404, detail="Unidad no encontrada")

    edificio_id = unidad["EdificioId"]
    unidad_label = f"{unidad['Tipo']} {unidad['NombreUnidad'] or '#' + str(unidad_id)}"

    # Contactos: inquilino activo y propietario (ambos por separado)
    telefono = None
    nombre_contacto = None

    inquilino = fetch_one(
        '''SELECT i."Contacto", i."NombreCompleto" FROM "unidades" u
           INNER JOIN "inquilinos" i ON i."Id" = u."InquilinoId" AND i."EstadoAuditoria" = TRUE
           WHERE u."Id" = %s AND u."EstadoAuditoria" = TRUE AND u."InquilinoId" IS NOT NULL''',
        (unidad_id,)
    )

    propietario = fetch_one(
        '''SELECT p."Contacto", p."NombreCompleto" FROM "propietarios" p
           INNER JOIN "unidades" u ON u."PropietarioId" = p."Id"
           WHERE u."Id" = %s AND u."EstadoAuditoria" = TRUE AND p."EstadoAuditoria" = TRUE''',
        (unidad_id,)
    )

    inquilino_existe = inquilino is not None
    propietario_existe = propietario is not None
    inquilino_ok = inquilino_existe and inquilino.get("Contacto")
    propietario_ok = propietario_existe and propietario.get("Contacto")

    # Por defecto: inquilino → propietario (para no romper comportamiento existente)
    if inquilino_ok:
        telefono = inquilino["Contacto"]
        nombre_contacto = inquilino["NombreCompleto"]
    elif propietario_ok:
        telefono = propietario["Contacto"]
        nombre_contacto = propietario["NombreCompleto"]

    # Deudas pendientes
    deudas = fetch_all(f"""
        SELECT 'expensa' as tipo, ep."Periodo" as periodo,
               ec."Nombre" as concepto, edu."MontoCargado" as monto
        FROM "expensas_detalle_unidad" edu
        JOIN "expensas_periodo" ep ON ep."Id" = edu."ExpensaPeriodoId"
        JOIN "expensas_config" ec ON ec."Id" = ep."ExpensaConfigId"
        WHERE edu."UnidadId" = %s AND edu."EstadoPago" = 'pendiente' AND edu."EstadoAuditoria" = TRUE
        UNION ALL
        SELECT 'cargo_extra' as tipo, ce."PeriodoAplicacion" as periodo,
               ce."Concepto" as concepto, ce."Monto" as monto
        FROM "cargos_extra_unidad" ceu
        JOIN "cargos_extraordinarios" ce ON ce."Id" = ceu."CargoId"
        WHERE ceu."UnidadId" = %s AND ceu."EstadoPago" = 'pendiente' AND ceu."EstadoAuditoria" = TRUE
        UNION ALL
        SELECT 'servicio' as tipo, sl."Periodo" as periodo,
               sl."TipoServicio" as concepto, sc."MontoCargado" as monto
        FROM "servicios_cargos" sc
        JOIN "servicios_lecturas" sl ON sl."Id" = sc."LecturaId"
        WHERE sc."UnidadId" = %s AND sc."EstadoPago" = 'pendiente' AND sc."EstadoAuditoria" = TRUE
    """, (unidad_id, unidad_id, unidad_id))

    for d in deudas:
        if d.get("monto") is not None:
            d["monto"] = float(d["monto"])

    total_deuda = sum(d["monto"] for d in deudas if d.get("monto"))

    # Cargos extra disponibles para seleccionar (DISTINCT por si el mismo cargo se recargó varias veces)
    cargos_extra = fetch_all(
        '''SELECT DISTINCT ce."Id", ce."Concepto", ce."Monto", ce."PeriodoAplicacion" as "periodo",
                  ce."Descripcion"
           FROM "cargos_extraordinarios" ce
           JOIN "cargos_extra_unidad" ceu ON ceu."CargoId" = ce."Id"
           WHERE ceu."UnidadId" = %s AND ceu."EstadoPago" = 'pendiente'
             AND ce."EstadoAuditoria" = TRUE AND ceu."EstadoAuditoria" = TRUE
           ORDER BY ce."PeriodoAplicacion" DESC''',
        (unidad_id,)
    )
    for c in cargos_extra:
        if c.get("Monto") is not None:
            c["Monto"] = float(c["Monto"])

    # Recibos recientes
    recibos = fetch_all(
        '''SELECT r."Id", r."NumeroCorrelativo", r."MontoTotal", r."FechaEmision",
                  r."NumeroCorrelativo" || '-' || r."Id" as "label"
           FROM "recibos" r
           JOIN "pagos" p ON p."ReciboId" = r."Id"
           WHERE p."UnidadId" = %s AND r."EstadoAuditoria" = TRUE
           ORDER BY r."FechaEmision" DESC LIMIT 10''',
        (unidad_id,)
    )
    for r in recibos:
        if r.get("MontoTotal") is not None:
            r["MontoTotal"] = float(r["MontoTotal"])

    # Deudas agrupadas por periodo para los dropdowns de recordatorio
    expensas_periodos = fetch_all(
        '''SELECT DISTINCT ep."Periodo" FROM "expensas_detalle_unidad" edu
           JOIN "expensas_periodo" ep ON ep."Id" = edu."ExpensaPeriodoId"
           WHERE edu."UnidadId" = %s AND edu."EstadoPago" = 'pendiente'
             AND edu."EstadoAuditoria" = TRUE
           ORDER BY ep."Periodo" DESC''',
        (unidad_id,)
    )

    conceptos_por_periodo = {}
    for p in expensas_periodos:
        conceptos_por_periodo[p["Periodo"]] = fetch_all(
            '''SELECT ec."Nombre", edu."Id", edu."MontoCargado"
               FROM "expensas_detalle_unidad" edu
               JOIN "expensas_periodo" ep ON ep."Id" = edu."ExpensaPeriodoId"
               JOIN "expensas_config" ec ON ec."Id" = ep."ExpensaConfigId"
               WHERE edu."UnidadId" = %s AND ep."Periodo" = %s
                 AND edu."EstadoPago" = 'pendiente' AND edu."EstadoAuditoria" = TRUE''',
            (unidad_id, p["Periodo"])
        )

    return {
        "contacto": telefono or "",
        "nombre_contacto": nombre_contacto or "",
        "inquilino_contacto": (inquilino["Contacto"] if inquilino_ok else "") or "",
        "inquilino_nombre": (inquilino["NombreCompleto"] if inquilino_existe else "") or "",
        "propietario_contacto": (propietario["Contacto"] if propietario_ok else "") or "",
        "propietario_nombre": (propietario["NombreCompleto"] if propietario_existe else "") or "",
        "edificio_id": edificio_id,
        "edificio": unidad["EdificioNombre"],
        "unidad_label": unidad_label,
        "total_deuda": total_deuda,
        "deudas": deudas,
        "cargos_extra": cargos_extra,
        "recibos": recibos,
        "expensas_periodos": [p["Periodo"] for p in expensas_periodos],
        "conceptos_por_periodo": conceptos_por_periodo,
    }


@router.post("/whatsapp")
async def send_whatsapp(
    data: NotificacionWhatsAppRequest,
    request: Request,
    user: dict = Depends(get_current_user)
):
    """Enviar notificación WhatsApp al inquilino/propietario de una unidad"""

    # 1. Validar unidad
    unidad = fetch_one(
        '''SELECT "Id", "EdificioId", "Tipo" FROM "unidades" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE''',
        (data.unidad_id,)
    )
    if not unidad:
        raise HTTPException(status_code=404, detail="Unidad no encontrada")

    edificio_id = unidad["EdificioId"]

    # 2. Obtener edificio
    edificio = fetch_one(
        '''SELECT "Id", "Nombre" FROM "edificios" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE''',
        (edificio_id,)
    )
    if not edificio:
        raise HTTPException(status_code=404, detail="Edificio no encontrado")

    nombre_edificio = edificio["Nombre"]
    unidad_label = f"{unidad['Tipo']} #{unidad['Id']}"

    # 3. Buscar contacto
    telefono = None
    contacto_origen = None

    inquilino = fetch_one(
        '''SELECT i."Contacto", i."NombreCompleto" FROM "unidades" u
           INNER JOIN "inquilinos" i ON i."Id" = u."InquilinoId" AND i."EstadoAuditoria" = TRUE
           WHERE u."Id" = %s AND u."EstadoAuditoria" = TRUE AND u."InquilinoId" IS NOT NULL''',
        (data.unidad_id,)
    )
    if inquilino and inquilino.get("Contacto"):
        telefono = inquilino["Contacto"]
        contacto_origen = "inquilino"
        nombre_contacto = inquilino.get("NombreCompleto", "")

    if not telefono:
        propietario = fetch_one(
            '''SELECT p."Contacto", p."NombreCompleto" FROM "propietarios" p
               INNER JOIN "unidades" u ON u."PropietarioId" = p."Id"
               WHERE u."Id" = %s AND u."EstadoAuditoria" = TRUE AND p."EstadoAuditoria" = TRUE''',
            (data.unidad_id,)
        )
        if propietario and propietario.get("Contacto"):
            telefono = propietario["Contacto"]
            contacto_origen = "propietario"
            nombre_contacto = propietario.get("NombreCompleto", "")

    if not telefono:
        raise HTTPException(
            status_code=404,
            detail="No hay numero de contacto para esta unidad"
        )

    # 4. Construir mensaje con plantilla
    plantillas = _get_plantillas(edificio_id)
    plantilla = None
    if data.template_id:
        for p in plantillas:
            if p["id"] == data.template_id:
                plantilla = p
                break

    if not plantilla:
        if data.mensaje_personalizado:
            plantilla = {"nombre": "Personalizado", "contenido": data.mensaje_personalizado}
        else:
            plantilla = {"nombre": "Mensaje Generico", "contenido": "{{mensaje}}"}

    monto_str = f"Bs {data.monto:,.2f}" if data.monto else ""
    mensaje_final = plantilla["contenido"]
    mensaje_final = mensaje_final.replace("{{edificio}}", nombre_edificio)
    mensaje_final = mensaje_final.replace("{{unidad}}", unidad_label)
    mensaje_final = mensaje_final.replace("{{nombre}}", nombre_contacto)
    mensaje_final = mensaje_final.replace("{{monto}}", monto_str)
    mensaje_final = mensaje_final.replace("{{periodo}}", data.periodo or "")
    mensaje_final = mensaje_final.replace("{{recibo}}", data.recibo or "")
    mensaje_final = mensaje_final.replace("{{mensaje}}", data.mensaje_personalizado or mensaje_final)

    # 5. Enviar
    simulado = False
    warning = None

    if not settings.WA_API_URL:
        simulado = True
        logger.info(f"[SIMULACION] WhatsApp a {telefono}: {mensaje_final}")
    else:
        try:
            resp = requests.post(
                settings.WA_API_URL,
                json={
                    "phone": telefono,
                    "message": mensaje_final,
                    "token": settings.WA_API_TOKEN,
                },
                headers={"Content-Type": "application/json"},
                timeout=10
            )
            if not resp.ok:
                logger.error(f"Error al enviar WhatsApp: {resp.status_code} {resp.text}")
                warning = f"El proveedor WhatsApp respondio con error: {resp.status_code}"
        except requests.exceptions.Timeout:
            logger.error("Timeout al enviar WhatsApp")
            warning = "Tiempo de espera agotado al enviar WhatsApp"
        except requests.exceptions.ConnectionError:
            logger.error("Error de conexion al enviar WhatsApp")
            warning = "No se pudo conectar con el proveedor WhatsApp"
        except Exception as e:
            logger.exception(f"Error inesperado al enviar WhatsApp: {e}")
            warning = f"Error inesperado al enviar WhatsApp: {str(e)}"

    # 6. Auditoria
    ip = request.client.host if request.client else None
    log_auditoria(
        tabla="notificaciones",
        accion="WHATSAPP_SEND",
        usuario_id=user["id"],
        username=user["username"],
        registro_id=data.unidad_id,
        datos_nuevos={
            "unidad_id": data.unidad_id,
            "edificio_id": edificio_id,
            "template": plantilla["nombre"] if plantilla else "N/A",
            "telefono": telefono,
            "contacto_origen": contacto_origen,
            "simulado": simulado,
            "warning": warning,
        },
        ip=ip
    )

    if simulado:
        return {
            "success": True,
            "simulado": True,
            "telefono": telefono,
            "mensaje": "Modo simulacion: WhatsApp no configurado. Mensaje registrado en auditoria.",
            "mensaje_final": mensaje_final
        }

    result = {
        "success": True,
        "simulado": False,
        "telefono": telefono,
        "mensaje": mensaje_final,
        "template_usado": plantilla["nombre"] if plantilla else None,
    }
    if warning:
        result["warning"] = warning

    return result
