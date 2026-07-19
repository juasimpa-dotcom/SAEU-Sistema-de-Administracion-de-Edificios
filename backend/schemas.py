import re
from pydantic import BaseModel, EmailStr, Field, field_validator
from typing import Optional, List
from datetime import date, datetime

# ==========================================
# VALIDATION CONSTANTS
# ==========================================
NOMBRE_RE = r"^[A-Za-zÁÉÍÓÚáéíóúÑñÜü\s\.\'-]{2,200}$"
TELEFONO_RE = r"^[\d\+\-\s]{7,20}$"
CINIT_RE = r"^[\d\-]{4,20}$"
USERNAME_RE = r"^[a-zA-Z][a-zA-Z0-9_.]{2,49}$"
PASSWORD_RE = r"^\d{6,}$"

def validar_password(v: Optional[str]) -> Optional[str]:
    if v is None:
        return v
    if not re.match(r'^\d{6,}$', v):
        raise ValueError('Debe contener al menos 6 dígitos numéricos')
    return v


# ==========================================
# AUTH
# ==========================================
class Token(BaseModel):
    access_token: str
    token_type: str
    user_id: int
    rol: str
    edificios: Optional[List[dict]] = None

class TokenData(BaseModel):
    username: Optional[str] = None
    user_id: Optional[int] = None
    rol: Optional[str] = None

# ==========================================
# EDIFICIOS
# ==========================================
class EdificioBase(BaseModel):
    Nombre: str = Field(..., min_length=3, max_length=200, pattern=NOMBRE_RE)
    Direccion: Optional[str] = Field(None, max_length=500)
    ConfigModulos: Optional[dict] = {}
    MetodosCalculo: Optional[list[str]] = Field(default=["personas", "superficie", "prorrateo", "consumo"])
    ServiciosConfig: Optional[dict] = Field(default={"agua": {"activo": True, "metodo": "individual"}, "luz": {"activo": True, "metodo": "general_ajuste"}, "gas": {"activo": True, "metodo": "general_ajuste"}})
    DiasGracia: Optional[int] = Field(default=5, ge=0)
    MontoMulta: Optional[float] = Field(default=0, ge=0)
    DiaVencimiento: Optional[int] = Field(default=10, ge=1, le=31)
    AplicarMultas: bool = False

class EdificioCreate(EdificioBase):
    pass

class EdificioResponse(EdificioBase):
    Id: int
    CorrelativoReciboActual: int
    EstadoAuditoria: bool
    FechaAuditoria: datetime
    class Config:
        from_attributes = True

class EdificioUpdate(BaseModel):
    Nombre: Optional[str] = Field(None, min_length=3, max_length=200)
    Direccion: Optional[str] = None
    ConfigModulos: Optional[dict] = None
    MetodosCalculo: Optional[list[str]] = None
    ServiciosConfig: Optional[dict] = None
    DiasGracia: Optional[int] = Field(None, ge=0)
    MontoMulta: Optional[float] = Field(None, ge=0)
    DiaVencimiento: Optional[int] = Field(None, ge=1, le=31)
    AplicarMultas: Optional[bool] = None

# ==========================================
# UNIDADES
# ==========================================
class UnidadBase(BaseModel):
    EdificioId: int
    PropietarioId: Optional[int] = None
    InquilinoId: Optional[int] = None
    NombreUnidad: Optional[str] = Field(None, max_length=100)
    Tipo: str = Field(..., pattern="^(baulera|parqueo|departamento|local)$")
    M2: Optional[float] = Field(None, ge=0, le=999999)
    NumHabitantes: Optional[int] = Field(None, ge=1, le=999)
    TieneMedidorAgua: bool = False
    TieneMedidorLuz: bool = False
    TieneMedidorGas: bool = False
    ParticipaExpensas: bool = True
    Estado: str = Field(default="disponible", pattern="^(disponible|ocupada|en_mora|mantenimiento)$")

class UnidadCreate(UnidadBase):
    ComboId: Optional[int] = None

class UnidadUpdate(BaseModel):
    PropietarioId: Optional[int] = None
    InquilinoId: Optional[int] = None
    NombreUnidad: Optional[str] = None
    Tipo: Optional[str] = Field(None, pattern="^(baulera|parqueo|departamento|local)$")
    M2: Optional[float] = Field(None, ge=0)
    NumHabitantes: Optional[int] = Field(None, ge=1)
    TieneMedidorAgua: Optional[bool] = None
    TieneMedidorLuz: Optional[bool] = None
    TieneMedidorGas: Optional[bool] = None
    ParticipaExpensas: Optional[bool] = None
    Estado: Optional[str] = Field(None, pattern="^(disponible|ocupada|en_mora|mantenimiento)$")
    ComboId: Optional[int] = None
    propietario_nuevo: Optional['PropietarioCreate'] = None
    usuario_propietario: Optional['CreacionUsuarioWizard'] = None

class UnidadResponse(UnidadBase):
    Id: int
    ComboId: Optional[int] = None
    EstadoAuditoria: bool
    FechaAuditoria: datetime
    class Config:
        from_attributes = True

class ToggleParticipaExpensas(BaseModel):
    participa: bool

# ==========================================
# PROPIETARIOS / INQUILINOS
# ==========================================
class PersonaBase(BaseModel):
    NombreCompleto: str = Field(..., min_length=2, max_length=200, pattern=NOMBRE_RE)
    CiNit: Optional[str] = Field(None, max_length=20, pattern=CINIT_RE)
    Contacto: Optional[str] = Field(None, max_length=20, pattern=TELEFONO_RE)
    Email: Optional[EmailStr] = Field(None, max_length=255)

class PropietarioCreate(PersonaBase):
    UsuarioSistemaId: Optional[int] = None
    EdificioId: Optional[int] = None

class PropietarioUpdate(BaseModel):
    NombreCompleto: Optional[str] = Field(None, min_length=2, max_length=200, pattern=NOMBRE_RE)
    CiNit: Optional[str] = Field(None, max_length=20, pattern=CINIT_RE)
    Contacto: Optional[str] = Field(None, max_length=20, pattern=TELEFONO_RE)
    Email: Optional[EmailStr] = Field(None, max_length=255)
    UsuarioSistemaId: Optional[int] = None
    EdificioId: Optional[int] = None

class InquilinoCreate(PersonaBase):
    UsuarioSistemaId: Optional[int] = None
    EdificioId: Optional[int] = None

class InquilinoUpdate(BaseModel):
    NombreCompleto: Optional[str] = Field(None, min_length=2, max_length=200, pattern=NOMBRE_RE)
    CiNit: Optional[str] = Field(None, max_length=20, pattern=CINIT_RE)
    Contacto: Optional[str] = Field(None, max_length=20, pattern=TELEFONO_RE)
    Email: Optional[EmailStr] = Field(None, max_length=255)
    UsuarioSistemaId: Optional[int] = None
    EdificioId: Optional[int] = None

class InquilinoResponse(PersonaBase):
    Id: int
    UsuarioSistemaId: Optional[int] = None
    EdificioId: Optional[int] = None
    FechaRegistro: Optional[date] = None
    EstadoAuditoria: bool
    FechaAuditoria: Optional[datetime] = None
    class Config:
        from_attributes = True

# ==========================================
# WIZARD: Creacion Completa de Unidad
# ==========================================
class CreacionUsuarioWizard(BaseModel):
    username: str = Field(..., min_length=3, max_length=50, pattern=USERNAME_RE)
    password: str = Field(..., min_length=6, pattern=PASSWORD_RE)

    _validar_password = field_validator('password')(validar_password)

class SubUnidadData(BaseModel):
    unidad: UnidadCreate
    tiene_inquilino: bool = False
    inquilino_nuevo: Optional[InquilinoCreate] = None
    inquilino_existente_id: Optional[int] = None
    usuario_inquilino: Optional[CreacionUsuarioWizard] = None
    usuario_inquilino_existente_id: Optional[int] = None
    mismo_inquilino_ppal: bool = False

class CreacionCompletaRequest(BaseModel):
    edificio_id: int
    unidad: UnidadCreate
    propietario_existente_id: Optional[int] = None
    propietario_nuevo: Optional[PropietarioCreate] = None
    usuario_propietario: Optional[CreacionUsuarioWizard] = None
    tiene_baulera: bool = False
    datos_baulera: Optional[SubUnidadData] = None
    tiene_parqueo: bool = False
    datos_parqueo: Optional[SubUnidadData] = None
    tiene_local: bool = False
    datos_local: Optional[SubUnidadData] = None
    tiene_inquilino: bool = False
    inquilino_nuevo: Optional[InquilinoCreate] = None
    inquilino_existente_id: Optional[int] = None
    usuario_inquilino: Optional[CreacionUsuarioWizard] = None
    usuario_inquilino_existente_id: Optional[int] = None

# ==========================================
# NOTIFICACIONES
# ==========================================
class NotificacionWhatsAppRequest(BaseModel):
    unidad_id: int
    tipo: Optional[str] = "personalizado"
    template_id: Optional[int] = None
    mensaje_personalizado: Optional[str] = Field(None, max_length=1000)
    monto: Optional[float] = None
    periodo: Optional[str] = None
    recibo: Optional[str] = None

# ==========================================
# USUARIOS
# ==========================================
class UsuarioCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=50, pattern=USERNAME_RE)
    password: str = Field(..., min_length=6, pattern=PASSWORD_RE)
    rol: str = Field(..., pattern="^(master|administrador|propietario|inquilino)$")
    edificios_acceso: Optional[List[int]] = None

    _validar_password = field_validator('password')(validar_password)

class UsuarioUpdate(BaseModel):
    username: Optional[str] = Field(None, min_length=3, max_length=50, pattern=USERNAME_RE)
    password: Optional[str] = Field(None, min_length=6)
    edificios_acceso: Optional[List[int]] = None
    rol: Optional[str] = Field(None, pattern="^(master|administrador|propietario|inquilino)$")

    _validar_password = field_validator('password')(validar_password)

class UsuarioResponse(BaseModel):
    Id: int
    Username: str
    RolNombre: str
    EdificiosAcceso: Optional[List[int]] = None

# ==========================================
# EXPENSAS
# ==========================================
class ExpensaConfigBase(BaseModel):
    EdificioId: int
    Nombre: str = Field(..., min_length=3)
    MetodoCalculo: str = Field(..., pattern="^(personas|superficie|prorrateo|consumo|consumo_servicio)$")
    MontoTotalFijo: Optional[float] = Field(None, ge=0)
    PeriodoFrecuencia: str = Field(default="mensual")
    Activo: bool = True
    TipoServicio: Optional[str] = Field(None, pattern="^(agua|luz|gas)?$")

class ExpensaConfigCreate(ExpensaConfigBase):
    pass

class ExpensaConfigUpdate(BaseModel):
    Nombre: Optional[str] = Field(None, min_length=3)
    MetodoCalculo: Optional[str] = Field(None, pattern="^(personas|superficie|prorrateo|consumo|consumo_servicio)$")
    MontoTotalFijo: Optional[float] = Field(None, ge=0)
    PeriodoFrecuencia: Optional[str] = None
    Activo: Optional[bool] = None
    TipoServicio: Optional[str] = Field(None, pattern="^(agua|luz|gas)?$")

class CalcularExpensaRequest(BaseModel):
    edificio_id: int
    expensa_config_id: int
    periodo: str = Field(..., pattern="^\d{4}-\d{2}$")
    monto_total: Optional[float] = Field(None, gt=0)

class LecturaMedidorCreate(BaseModel):
    unidad_id: int
    expensa_config_id: int
    periodo: str = Field(..., pattern="^\d{4}-\d{2}$")
    lectura_actual: float = Field(..., gt=0)

class CargoExtraordinarioCreate(BaseModel):
    edificio_id: int
    concepto: str = Field(..., min_length=3, max_length=200)
    monto: float = Field(..., gt=0, le=999999.99)
    descripcion: Optional[str] = Field(None, max_length=500)
    periodo_aplicacion: str = Field(..., pattern="^\d{4}-\d{2}$")
    unidades_asignadas: List[int]

# ==========================================
# PAGOS
# ==========================================
class PagoCreate(BaseModel):
    unidad_id: int
    concepto_tipo: str = Field(..., pattern="^(expensa|alquiler|cargo_extra|servicios_basicos)$")
    concepto_detalle_id: Optional[int] = None
    monto_pagado: float = Field(..., gt=0, le=999999.99)
    metodo_pago: str = Field(..., pattern="^(qr|efectivo|transferencia|cheque)$")
    fecha_pago: str = Field(..., pattern="^\d{4}-\d{2}-\d{2}$")
    pagado_por_nombre: Optional[str] = Field(None, max_length=200, pattern=NOMBRE_RE)
    pagado_por_tipo: Optional[str] = Field(None, pattern="^(propietario|inquilino|otro)$")
    incluir_combo: bool = False
    saldo_favor_aplicado: Optional[float] = Field(None, ge=0, le=999999.99)

class PagoItem(BaseModel):
    detalle_id: int
    concepto_tipo: str
    unidad_id: int
    monto: float
    concepto_label: Optional[str] = None
    periodo: Optional[str] = None

class PagoMultipleCreate(BaseModel):
    unidad_ids: list[int] = Field(..., min_length=1)
    items: list[PagoItem] = Field(..., min_length=1)
    monto_pagado: float = Field(..., gt=0, le=999999.99)
    metodo_pago: str = Field(..., pattern="^(qr|efectivo|transferencia|cheque)$")
    fecha_pago: str = Field(..., pattern="^\d{4}-\d{2}-\d{2}$")
    pagado_por_nombre: Optional[str] = Field(None, max_length=200, pattern=NOMBRE_RE)
    pagado_por_tipo: Optional[str] = Field(None, pattern="^(propietario|inquilino|otro)$")
    saldo_favor_aplicado: Optional[float] = Field(None, ge=0, le=999999.99)

class SaldoFavorResponse(BaseModel):
    unidad_id: int
    nombre_unidad: Optional[str] = None
    saldo: float

class ExportarReporteRequest(BaseModel):
    tipo: str = Field(..., pattern="^(csv|pdf)$")
    edificio_id: int
    periodo: Optional[str] = Field(None, pattern="^\d{4}-\d{2}$")
    fecha_hasta: Optional[str] = Field(None, pattern="^\d{4}-\d{2}-\d{2}$")

class ReciboResponse(BaseModel):
    Id: int
    EdificioId: int
    NumeroCorrelativo: int
    FechaEmision: datetime
    MontoTotal: float
    RutaPdf: Optional[str]
    class Config:
        from_attributes = True

# ==========================================
# HISTORIAL / ESTADO DE CUENTA
# ==========================================
class UnidadEstadoCuenta(BaseModel):
    unidad_id: int
    nombre_unidad: Optional[str] = None
    tipo: Optional[str] = None
    combo_id: Optional[int] = None
    propietario: Optional[str] = None
    estado: str  # "al_dia" | "saldo_favor" | "deuda_pendiente" | "mora"
    total_deuda: float = 0
    saldo_favor: float = 0

class HistorialEstadoCuentaResponse(BaseModel):
    edificio_id: int
    edificio_nombre: str
    unidades: list[UnidadEstadoCuenta]

class HistorialMorosidadRequest(BaseModel):
    edificio_id: int
    unidad_id: Optional[int] = None
    fecha_corte: str
    periodo_desde: Optional[str] = Field(None, pattern="^\d{4}-\d{2}$")
    periodo_hasta: Optional[str] = Field(None, pattern="^\d{4}-\d{2}$")

# ==========================================
# SERVICIOS BÁSICOS (Agua, Luz, Gas)
# ==========================================
class ServicioLecturaCreate(BaseModel):
    edificio_id: int
    tipo_servicio: str = Field(..., pattern="^(agua|luz|gas)$")
    periodo: str = Field(..., pattern="^\\d{4}-\\d{2}$")
    lectura_anterior: Optional[float] = Field(None, ge=0)
    lectura_actual: Optional[float] = Field(None, ge=0)
    monto_total: float = Field(..., gt=0)
    metodo_cargo: str = Field(..., pattern="^(medidores_individuales|prorrateo_unidades|prorrateo_personas)$")

class ServicioLecturaUpdate(BaseModel):
    lectura_anterior: Optional[float] = Field(None, ge=0)
    lectura_actual: Optional[float] = Field(None, ge=0)
    monto_total: Optional[float] = Field(None, gt=0)
    metodo_cargo: Optional[str] = Field(None, pattern="^(medidores_individuales|prorrateo_unidades|prorrateo_personas)$")

class ServicioLecturaUnidadCreate(BaseModel):
    unidad_id: int
    lectura_anterior: Optional[float] = Field(None, ge=0)
    lectura_actual: Optional[float] = Field(None, ge=0)
    fecha_lectura_actual: Optional[str] = None

class CalcularCargosRequest(BaseModel):
    metodo_ajuste: Optional[str] = Field(None, pattern="^(prorrateo|personas|superficie|consumo_servicio)$")

class ConfirmarComunRequest(BaseModel):
    metodo_distribucion: str = Field(..., pattern="^(prorrateo|personas|superficie|consumo_servicio)$")

class ServicioUnidadParticipacionUpdate(BaseModel):
    participa_prorrateo: bool

class ServicioCargoRegistrarPago(BaseModel):
    cargo_id: int
    metodo_pago: str = Field(..., pattern="^(qr|efectivo|transferencia|cheque)$")
    fecha_pago: str = Field(..., pattern="^\\d{4}-\\d{2}-\\d{2}$")

class ServicioConfigUpdate(BaseModel):
    servicios: dict

class ServicioParticipacionUpdate(BaseModel):
    participacion: dict

class BatchParticipacionUpdate(BaseModel):
    edificio_id: int
    tipo_servicio: str = Field(..., pattern="^(agua|luz|gas)$")
    unidades: list[dict] = Field(default_factory=list)

class ServicioPagoMultiple(BaseModel):
    cargo_ids: list[int] = Field(..., min_length=1)
    metodo_pago: str = Field(..., pattern="^(qr|efectivo|transferencia|cheque)$")
    fecha_pago: str = Field(..., pattern="^\\d{4}-\\d{2}-\\d{2}$")
