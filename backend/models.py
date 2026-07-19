from sqlalchemy import Column, Integer, String, Boolean, DateTime, DECIMAL, Text, JSON, ForeignKey, ARRAY, Date
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from database import Base

# ==========================================
# MIXIN PARA AUDITORÍA (reutilizable)
# ==========================================
class AuditMixin:
    EstadoAuditoria = Column("EstadoAuditoria", Boolean, default=True)
    UsuarioAuditoria = Column("UsuarioAuditoria", String(100))
    FechaAuditoria = Column("FechaAuditoria", DateTime(timezone=True), server_default=func.now())

# ==========================================
# ROLES Y USUARIOS
# ==========================================
class Role(Base, AuditMixin):
    __tablename__ = "roles"
    Id = Column("Id", Integer, primary_key=True, index=True)
    Nombre = Column("Nombre", String(50), unique=True, nullable=False)
    Permisos = Column("Permisos", JSON, default={})
    usuarios = relationship("User", back_populates="rol")

class User(Base, AuditMixin):
    __tablename__ = "usuarios"
    Id = Column("Id", Integer, primary_key=True, index=True)
    RolId = Column("RolId", Integer, ForeignKey('"roles"."Id"'))
    Username = Column("Username", String(100), unique=True, nullable=False)
    PasswordHash = Column("PasswordHash", String(255), nullable=False)
    Telefono = Column("Telefono", String(50))
    EdificiosAcceso = Column("EdificiosAcceso", ARRAY(Integer), default=[])
    rol = relationship("Role", back_populates="usuarios")

# ==========================================
# EDIFICIOS Y UNIDADES
# ==========================================
class Edificio(Base, AuditMixin):
    __tablename__ = "edificios"
    Id = Column("Id", Integer, primary_key=True, index=True)
    Nombre = Column("Nombre", String(200), nullable=False)
    Direccion = Column("Direccion", Text)
    ConfigModulos = Column("ConfigModulos", JSON, default={})
    CorrelativoReciboActual = Column("CorrelativoReciboActual", Integer, default=0)
    DiasGracia = Column("DiasGracia", Integer, default=5)
    MontoMulta = Column("MontoMulta", DECIMAL(10,2), default=0)
    DiaVencimiento = Column("DiaVencimiento", Integer, default=10)
    AplicarMultas = Column("AplicarMultas", Boolean, default=False)
    unidades = relationship("Unidad", back_populates="edificio")
    expensas_config = relationship("ExpensaConfig", back_populates="edificio")
    recibos = relationship("Recibo", back_populates="edificio")

class Unidad(Base, AuditMixin):
    __tablename__ = "unidades"
    Id = Column("Id", Integer, primary_key=True, index=True)
    EdificioId = Column("EdificioId", Integer, ForeignKey('"edificios"."Id"'), nullable=False)
    PropietarioId = Column("PropietarioId", Integer, ForeignKey('"propietarios"."Id"'))
    InquilinoId = Column("InquilinoId", Integer, ForeignKey('"inquilinos"."Id"'))
    NombreUnidad = Column("NombreUnidad", String(100))
    Tipo = Column("Tipo", String(50), nullable=False)
    M2 = Column("M2", DECIMAL(10,2))
    NumHabitantes = Column("NumHabitantes", Integer)
    TieneMedidorAgua = Column("TieneMedidorAgua", Boolean, default=False)
    TieneMedidorLuz = Column("TieneMedidorLuz", Boolean, default=False)
    TieneMedidorGas = Column("TieneMedidorGas", Boolean, default=False)
    ParticipaExpensas = Column("ParticipaExpensas", Boolean, default=True)
    Estado = Column("Estado", String(20), default='disponible')
    edificio = relationship("Edificio", back_populates="unidades")
    propietario = relationship("Propietario", back_populates="unidades")
    pagos = relationship("Pago", back_populates="unidad")
    expensas_detalle = relationship("ExpensaDetalleUnidad", back_populates="unidad")

# ==========================================
# PERSONAS
# ==========================================
class Propietario(Base, AuditMixin):
    __tablename__ = "propietarios"
    Id = Column("Id", Integer, primary_key=True, index=True)
    UsuarioSistemaId = Column("UsuarioSistemaId", Integer, ForeignKey('"usuarios"."Id"'))
    NombreCompleto = Column("NombreCompleto", String(200), nullable=False)
    CiNit = Column("CiNit", String(50))
    Contacto = Column("Contacto", String(100))
    Email = Column("Email", String(150))
    unidades = relationship("Unidad", back_populates="propietario")

class Inquilino(Base, AuditMixin):
    __tablename__ = "inquilinos"
    Id = Column("Id", Integer, primary_key=True, index=True)
    UsuarioSistemaId = Column("UsuarioSistemaId", Integer, ForeignKey('"usuarios"."Id"'))
    NombreCompleto = Column("NombreCompleto", String(200), nullable=False)
    CiNit = Column("CiNit", String(50))
    Contacto = Column("Contacto", String(100))
    Email = Column("Email", String(150))

# ==========================================
# EXPENSAS
# ==========================================
class ExpensaConfig(Base, AuditMixin):
    __tablename__ = "expensas_config"
    Id = Column("Id", Integer, primary_key=True, index=True)
    EdificioId = Column("EdificioId", Integer, ForeignKey('"edificios"."Id"'), nullable=False)
    Nombre = Column("Nombre", String(150), nullable=False)
    MetodoCalculo = Column("MetodoCalculo", String(30), nullable=False)
    MontoTotalFijo = Column("MontoTotalFijo", DECIMAL(12,2))
    PeriodoFrecuencia = Column("PeriodoFrecuencia", String(30), default='mensual')
    Activo = Column("Activo", Boolean, default=True)
    TipoServicio = Column("TipoServicio", String(10))
    edificio = relationship("Edificio", back_populates="expensas_config")

class LecturaMedidor(Base, AuditMixin):
    __tablename__ = "lecturas_medidores"
    Id = Column("Id", Integer, primary_key=True, index=True)
    UnidadId = Column("UnidadId", Integer, ForeignKey('"unidades"."Id"'), nullable=False)
    ExpensaConfigId = Column("ExpensaConfigId", Integer, ForeignKey('"expensas_config"."Id"'), nullable=False)
    Periodo = Column("Periodo", String(7), nullable=False)
    LecturaActual = Column("LecturaActual", DECIMAL(12,2), nullable=False)
    ConsumoCalculado = Column("ConsumoCalculado", DECIMAL(12,2))
    TipoServicio = Column("TipoServicio", String(10))

class ExpensaPeriodo(Base, AuditMixin):
    __tablename__ = "expensas_periodo"
    Id = Column("Id", Integer, primary_key=True, index=True)
    ExpensaConfigId = Column("ExpensaConfigId", Integer, ForeignKey('"expensas_config"."Id"'), nullable=False)
    Periodo = Column("Periodo", String(7), nullable=False)
    MontoTotalAplicado = Column("MontoTotalAplicado", DECIMAL(12,2))
    MetodoUsado = Column("MetodoUsado", String(30), nullable=False)
    Estado = Column("Estado", String(20), default='pendiente')

class ExpensaDetalleUnidad(Base, AuditMixin):
    __tablename__ = "expensas_detalle_unidad"
    Id = Column("Id", Integer, primary_key=True, index=True)
    ExpensaPeriodoId = Column("ExpensaPeriodoId", Integer, ForeignKey('"expensas_periodo"."Id"'), nullable=False)
    UnidadId = Column("UnidadId", Integer, ForeignKey('"unidades"."Id"'), nullable=False)
    MontoCargado = Column("MontoCargado", DECIMAL(12,2), nullable=False)
    DesgloseCalculo = Column("DesgloseCalculo", JSON)
    EstadoPago = Column("EstadoPago", String(20), default='pendiente')
    unidad = relationship("Unidad", back_populates="expensas_detalle")

# ==========================================
# CARGOS EXTRAORDINARIOS
# ==========================================
class CargoExtraordinario(Base, AuditMixin):
    __tablename__ = "cargos_extraordinarios"
    Id = Column("Id", Integer, primary_key=True, index=True)
    EdificioId = Column("EdificioId", Integer, ForeignKey('"edificios"."Id"'), nullable=False)
    Concepto = Column("Concepto", String(200), nullable=False)
    Monto = Column("Monto", DECIMAL(12,2), nullable=False)
    Descripcion = Column("Descripcion", Text)
    PeriodoAplicacion = Column("PeriodoAplicacion", String(7))

class CargoExtraUnidad(Base, AuditMixin):
    __tablename__ = "cargos_extra_unidad"
    Id = Column("Id", Integer, primary_key=True, index=True)
    CargoId = Column("CargoId", Integer, ForeignKey('"cargos_extraordinarios"."Id"'), nullable=False)
    UnidadId = Column("UnidadId", Integer, ForeignKey('"unidades"."Id"'), nullable=False)
    EstadoPago = Column("EstadoPago", String(20), default='pendiente')

# ==========================================
# PAGOS Y RECIBOS
# ==========================================
class Pago(Base, AuditMixin):
    __tablename__ = "pagos"
    Id = Column("Id", Integer, primary_key=True, index=True)
    UnidadId = Column("UnidadId", Integer, ForeignKey('"unidades"."Id"'), nullable=False)
    ConceptoTipo = Column("ConceptoTipo", String(30), nullable=False)
    ConceptoDetalleId = Column("ConceptoDetalleId", Integer)
    MontoPagado = Column("MontoPagado", DECIMAL(12,2), nullable=False)
    MetodoPago = Column("MetodoPago", String(50), nullable=False)
    FechaPago = Column("FechaPago", Date, nullable=False)
    unidad = relationship("Unidad", back_populates="pagos")

class Recibo(Base, AuditMixin):
    __tablename__ = "recibos"
    Id = Column("Id", Integer, primary_key=True, index=True)
    EdificioId = Column("EdificioId", Integer, ForeignKey('"edificios"."Id"'), nullable=False)
    NumeroCorrelativo = Column("NumeroCorrelativo", Integer, nullable=False)
    FechaEmision = Column("FechaEmision", DateTime(timezone=True), server_default=func.now())
    DetalleJson = Column("DetalleJson", JSON, nullable=False)
    MontoTotal = Column("MontoTotal", DECIMAL(12,2), nullable=False)
    RutaPdf = Column("RutaPdf", String(500))
    edificio = relationship("Edificio", back_populates="recibos")

# ==========================================
# AUDITORÍA
# ==========================================
class AuditoriaSistema(Base, AuditMixin):
    __tablename__ = "auditoria_sistema"
    Id = Column("Id", Integer, primary_key=True, index=True)
    UsuarioId = Column("UsuarioId", Integer, ForeignKey('"usuarios"."Id"'))
    Accion = Column("Accion", String(100), nullable=False)
    TablaAfectada = Column("TablaAfectada", String(100), nullable=False)
    RegistroId = Column("RegistroId", Integer)
    IpOrigen = Column("IpOrigen", String(45))
    DatosPrevios = Column("DatosPrevios", JSON)
    DatosNuevos = Column("DatosNuevos", JSON)

# ==========================================
# SERVICIOS BÁSICOS
# ==========================================
class ServicioConfig(Base, AuditMixin):
    __tablename__ = "servicios_config"
    Id = Column("Id", Integer, primary_key=True, index=True)
    EdificioId = Column("EdificioId", Integer, ForeignKey('"edificios"."Id"'), nullable=False)
    TipoServicio = Column("TipoServicio", String(20), nullable=False)
    Activo = Column("Activo", Boolean, default=True)

class ServicioLectura(Base, AuditMixin):
    __tablename__ = "servicios_lecturas"
    Id = Column("Id", Integer, primary_key=True, index=True)
    EdificioId = Column("EdificioId", Integer, ForeignKey('"edificios"."Id"'), nullable=False)
    TipoServicio = Column("TipoServicio", String(20), nullable=False)
    Periodo = Column("Periodo", String(7), nullable=False)
    LecturaAnterior = Column("LecturaAnterior", DECIMAL(12,2))
    LecturaActual = Column("LecturaActual", DECIMAL(12,2))
    ConsumoTotal = Column("ConsumoTotal", DECIMAL(12,2))
    MontoTotal = Column("MontoTotal", DECIMAL(12,2), nullable=False)
    TarifaCalculada = Column("TarifaCalculada", DECIMAL(12,2))
    MetodoCargo = Column("MetodoCargo", String(30), nullable=False)
    Estado = Column("Estado", String(20), default='pendiente')

class ServicioUnidadConfig(Base, AuditMixin):
    __tablename__ = "servicios_unidad_config"
    Id = Column("Id", Integer, primary_key=True, index=True)
    UnidadId = Column("UnidadId", Integer, ForeignKey('"unidades"."Id"'), nullable=False)
    TipoServicio = Column("TipoServicio", String(20), nullable=False)
    ParticipaProrrateo = Column("ParticipaProrrateo", Boolean, default=False)

class ServicioLecturaUnidad(Base, AuditMixin):
    __tablename__ = "servicios_lecturas_unidad"
    Id = Column("Id", Integer, primary_key=True, index=True)
    LecturaId = Column("LecturaId", Integer, ForeignKey('"servicios_lecturas"."Id"'), nullable=False)
    UnidadId = Column("UnidadId", Integer, ForeignKey('"unidades"."Id"'), nullable=False)
    LecturaAnterior = Column("LecturaAnterior", DECIMAL(12,2))
    LecturaActual = Column("LecturaActual", DECIMAL(12,2))
    FechaLecturaActual = Column("FechaLecturaActual", Date)

class ServicioCargo(Base, AuditMixin):
    __tablename__ = "servicios_cargos"
    Id = Column("Id", Integer, primary_key=True, index=True)
    LecturaId = Column("LecturaId", Integer, ForeignKey('"servicios_lecturas"."Id"'), nullable=False)
    UnidadId = Column("UnidadId", Integer, ForeignKey('"unidades"."Id"'), nullable=False)
    MontoCargado = Column("MontoCargado", DECIMAL(12,2), nullable=False)
    EstadoPago = Column("EstadoPago", String(20), default='pendiente')
    PagoId = Column("PagoId", Integer, ForeignKey('"pagos"."Id"'))