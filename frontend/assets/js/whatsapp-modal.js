// whatsapp-modal.js - Modal compartido de WhatsApp
// ==========================================

var _waData = null;

function abrirModalWhatsApp(unidadId) {
    if (!unidadId) { showToast('Sin unidad asociada', 'warning'); return; }
    _waData = null;
    $('#wa-form-error').text('');
    $('#wa-preview-group').hide();
    $('#wa-tipo').val('').trigger('change');
    $('#wa-contact-prompt').addClass('hidden');

    api.notificaciones.datosMensaje(unidadId).then(function(data) {
        _waData = data;
        $('#wa-unidad-id').val(unidadId);
        $('#wa-edificio-id').val(data.edificio_id || 0);
        $('#wa-inquilino-contacto').val(data.inquilino_contacto || '');
        $('#wa-propietario-contacto').val(data.propietario_contacto || '');

        var inqExiste = data.inquilino_nombre && data.inquilino_nombre.trim() !== '';
        var propExiste = data.propietario_nombre && data.propietario_nombre.trim() !== '';

        if (inqExiste && propExiste) {
            // Ambos existen: mostrar prompt antes de abrir el modal
            $('#wa-prompt-unidad').text('Unidad: ' + (data.unidad_label || ''));
            var propLabel = 'Propietario: ' + data.propietario_nombre;
            var inqLabel = 'Inquilino: ' + data.inquilino_nombre;
            if (data.propietario_contacto) {
                propLabel += ' (' + data.propietario_contacto + ')';
            } else {
                propLabel += ' (sin teléfono)';
            }
            if (data.inquilino_contacto) {
                inqLabel += ' (' + data.inquilino_contacto + ')';
            } else {
                inqLabel += ' (sin teléfono)';
            }
            $('#wa-pick-propietario').text(propLabel).data('choice', 'propietario');
            $('#wa-pick-inquilino').text(inqLabel).data('choice', 'inquilino');
            $('#wa-contact-prompt').removeClass('hidden');
        } else if (inqExiste) {
            _abrirModalConContacto(data, data.inquilino_contacto || data.contacto, data.inquilino_nombre);
        } else {
            _abrirModalConContacto(data, data.propietario_contacto || data.contacto, data.propietario_nombre || data.nombre_contacto);
        }
    }).catch(function(err) {
        showToast('Error al cargar datos: ' + err.message, 'error');
        cerrarModalWhatsApp();
    });
}

function _abrirModalConContacto(data, contacto, nombre) {
    $('#wa-contacto').val(contacto);
    $('#wa-nombre-contacto').val(nombre);
    $('#wa-unidad-label').text(
        data.unidad_label + (nombre ? ' \u2014 ' + nombre : '')
    );
    cargarPeriodos(data);
    cargarCargos(data);
    cargarRecibos(data);
    cargarDeudaResumen(data);
    $('#modal-whatsapp').removeClass('hidden');
}

function seleccionarContacto(choice) {
    var data = _waData;
    if (!data) return;
    var contacto, nombre;
    if (choice === 'inquilino') {
        contacto = data.inquilino_contacto || '';
        nombre = data.inquilino_nombre || '';
    } else {
        contacto = data.propietario_contacto || '';
        nombre = data.propietario_nombre || '';
    }
    if (!contacto) {
        showToast('El contacto seleccionado no tiene número de teléfono registrado', 'warning');
        return;
    }
    $('#wa-contact-prompt').addClass('hidden');
    _abrirModalConContacto(data, contacto, nombre);
}

function cerrarSeleccionContacto() {
    $('#wa-contact-prompt').addClass('hidden');
    cerrarModalWhatsApp();
}

function cerrarModalWhatsApp() {
    $('#modal-whatsapp').addClass('hidden');
    _waData = null;
}

function fmt(n) {
    return Number(n || 0).toLocaleString('es-BO', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

// ==============================
// CARGAR DROPDOWNS
// ==============================

function cargarPeriodos(data) {
    var $sel = $('#wa-recordatorio-periodo');
    $sel.empty().append('<option value="">Seleccione periodo...</option>');
    var periodos = {};
    (data.deudas || []).forEach(function(d) {
        if (d.periodo) periodos[d.periodo] = true;
    });
    var keys = Object.keys(periodos).sort().reverse();
    if (keys.length) {
        $sel.append('<option value="__all__">Todos los periodos</option>');
        keys.forEach(function(p) { $sel.append('<option value="' + p + '">' + p + '</option>'); });
    } else {
        $sel.append('<option value="">Sin deudas pendientes</option>');
    }
}

function cargarCargos(data) {
    var $cont = $('#wa-cargo-list');
    $cont.empty();
    if (data.cargos_extra && data.cargos_extra.length) {
        var html = '<label style="display:flex;align-items:center;gap:0.35rem;margin-bottom:0.5rem;font-size:0.85rem;cursor:pointer">'
            + '<input type="checkbox" class="wa-cargo-all" checked> '
            + '<strong>Todos los cargos pendientes</strong></label>';
        data.cargos_extra.forEach(function(c) {
            var checked = 'checked';
            html += '<label style="display:flex;align-items:center;gap:0.35rem;margin-left:1.25rem;margin-bottom:0.25rem;font-size:0.85rem;cursor:pointer">'
                + '<input type="checkbox" class="wa-cargo-item" value="' + c.Id + '" ' + checked
                + ' data-monto="' + (c.Monto || 0) + '" data-concepto="' + (c.Concepto || '') + '" data-periodo="' + (c.periodo || '') + '">'
                + (c.Concepto || '') + ' \u2014 Bs ' + fmt(c.Monto)
                + (c.periodo ? ' (' + c.periodo + ')' : '')
                + '</label>';
        });
        $cont.html(html);

        // "Todos" toggle
        $cont.off('change', '.wa-cargo-all').on('change', '.wa-cargo-all', function() {
            var checked = $(this).prop('checked');
            $cont.find('.wa-cargo-item').prop('checked', checked);
            actualizarPreview();
        });
        $cont.off('change', '.wa-cargo-item').on('change', '.wa-cargo-item', function() {
            var all = $cont.find('.wa-cargo-item').length === $cont.find('.wa-cargo-item:checked').length;
            $cont.find('.wa-cargo-all').prop('checked', all);
            actualizarPreview();
        });
    } else {
        $cont.html('<span style="font-size:0.85rem;color:#64748b">No hay cargos pendientes</span>');
    }
}

function cargarRecibos(data) {
    var $sel = $('#wa-recibo-select');
    $sel.empty().append('<option value="">Seleccionar recibo...</option>');
    if (data.recibos && data.recibos.length) {
        data.recibos.forEach(function(r) {
            $sel.append('<option value="' + r.Id + '" data-monto="' + (r.MontoTotal || 0) + '">'
                + 'REC-' + (r.NumeroCorrelativo || r.Id) + ' \u2014 Bs ' + fmt(r.MontoTotal)
                + '</option>');
        });
    } else {
        $sel.append('<option value="">No hay recibos disponibles</option>');
    }
}

function cargarDeudaResumen(data) {
    var $cont = $('#wa-deuda-resumen');
    if (!data.deudas || !data.deudas.length) {
        $cont.html('<p style="color:#16a34a;font-weight:600">\u2705 No hay deudas pendientes</p>');
        return;
    }
    var html = '<table class="data-table" style="font-size:0.8rem"><thead><tr>'
        + '<th>Concepto</th><th>Periodo</th><th>Monto</th>'
        + '</tr></thead><tbody>';
    data.deudas.forEach(function(d) {
        var tipoLabel = d.tipo === 'expensa' ? 'Expensa' : (d.tipo === 'cargo_extra' ? 'Cargo' : 'Servicio');
        html += '<tr><td>' + tipoLabel + ': ' + (d.concepto || '') + '</td>'
            + '<td>' + (d.periodo || '') + '</td>'
            + '<td style="color:#dc2626;font-weight:600">Bs ' + fmt(d.monto) + '</td></tr>';
    });
    html += '</tbody><tfoot><tr><th colspan="2">Total</th><th style="color:#dc2626">Bs '
        + fmt(data.total_deuda) + '</th></tr></tfoot></table>';
    $cont.html(html);
}

// ==============================
// CONSTRUIR MENSAJE FORMAL
// ==============================

function estadoCuentaFormal(edificio, unidad, nombre, periodo, deudas, total) {
    var sep = '\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501';
    var lines = [];
    lines.push('\u{1F3E2} *ESTADO DE CUENTA \u2013 ' + edificio + '* \u{1F3E2}');
    lines.push(sep);
    lines.push('');
    lines.push('\u{1F6AA} *UNIDAD:* ' + unidad);
    lines.push('\u{1F464} *CONTACTO:* ' + (nombre || ''));
    if (periodo) lines.push('\u{1F4C5} *PERIODO:* ' + periodo);
    lines.push('');
    lines.push(sep);
    lines.push('\u{1F4DD} *DETALLE POR CONCEPTO*');
    lines.push(sep);
    lines.push('');

    // Determinar si hay multiples periodos (para mostrar periodo por item)
    var periodosUnicos = {};
    deudas.forEach(function(d) { if (d.periodo) periodosUnicos[d.periodo] = true; });
    var multiPeriodo = Object.keys(periodosUnicos).length > 1;

    // Agrupar por tipo
    var grupos = {};
    deudas.forEach(function(d) {
        var key = d.tipo === 'expensa' ? 'Expensas' : (d.tipo === 'cargo_extra' ? 'Cargos Extraordinarios' : 'Servicios B\u00e1sicos');
        if (!grupos[key]) grupos[key] = [];
        grupos[key].push(d);
    });

    Object.keys(grupos).forEach(function(g, idx) {
        if (idx > 0) lines.push('');
        lines.push('\u{1F539} *' + g + ':*');
        grupos[g].forEach(function(d) {
            var item = '\u2022 ' + (d.concepto || '') + ': Bs ' + fmt(d.monto);
            if (multiPeriodo && d.periodo) item += ' (' + d.periodo + ')';
            lines.push(item);
        });
    });

    lines.push('');
    lines.push(sep);
    lines.push('\u{1F4A1} *RESUMEN TOTAL:*');
    lines.push('\u{1F4B0} *Total Cargos: Bs ' + fmt(total) + '*');
    lines.push('');
    lines.push(sep);
    lines.push('');

    if (total > 0) {
        lines.push('\u2757\u2757 *Por favor regularice su situaci\u00f3n a la brevedad.*');
    } else {
        lines.push('\u2705 *Su estado de cuenta se encuentra totalmente saneado.*');
        lines.push('\u00a1Muchas gracias por su puntualidad!');
    }

    lines.push('');
    lines.push('\u2728 *Administraci\u00f3n ' + edificio + '*');
    return lines.join('\n');
}

function construirMensaje() {
    var tipo = $('#wa-tipo').val();
    var data = _waData;
    if (!data || !tipo) return '';
    var nombre = $('#wa-nombre-contacto').val() || data.nombre_contacto || '';
    var edificio = data.edificio || '';
    var unidad = data.unidad_label || '';

    switch (tipo) {
        case 'recordatorio': {
            var periodo = $('#wa-recordatorio-periodo').val();
            if (!periodo) return '';
            var deudasPeriodo;
            if (periodo === '__all__') {
                deudasPeriodo = data.deudas || [];
            } else {
                deudasPeriodo = (data.deudas || []).filter(function(d) { return d.periodo === periodo; });
            }
            var total = deudasPeriodo.reduce(function(s, d) { return s + (d.monto || 0); }, 0);

            if (!deudasPeriodo.length || total === 0) {
                return estadoCuentaFormal(edificio, unidad, nombre, periodo === '__all__' ? null : periodo, [], 0);
            }
            return estadoCuentaFormal(edificio, unidad, nombre, periodo === '__all__' ? null : periodo, deudasPeriodo, total);
        }

        case 'deuda': {
            var deudas = data.deudas || [];
            var total = data.total_deuda || 0;

            if (!deudas.length || total === 0) {
                return estadoCuentaFormal(edificio, unidad, nombre, null, [], 0);
            }
            return estadoCuentaFormal(edificio, unidad, nombre, null, deudas, total);
        }

        case 'cargo': {
            var $checked = $('#wa-cargo-list .wa-cargo-item:checked');
            if (!$checked.length) return '';

            var lines = [];
            lines.push('\u{1F4E2} *NUEVO CARGO(S) REGISTRADO(S) \u2013 ' + edificio + '* \u{1F4E2}');
            lines.push('\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501');
            lines.push('');
            lines.push('\u{1F6AA} *UNIDAD:* ' + unidad);
            lines.push('\u{1F464} *CONTACTO:* ' + (nombre || ''));
            lines.push('');

            var totalCargos = 0;
            $checked.each(function() {
                var $c = $(this);
                var cConcepto = $c.data('concepto') || '';
                var cMonto = $c.data('monto') || 0;
                var cPeriodo = $c.data('periodo') || '';
                lines.push('\u{1F539} *' + cConcepto + '*');
                lines.push('\u{1F4B0} *Monto: Bs ' + fmt(cMonto) + '*');
                if (cPeriodo) lines.push('\u{1F4C5} *Periodo:* ' + cPeriodo);
                lines.push('');
                totalCargos += cMonto;
            });

            if ($checked.length > 1) {
                lines.push('\u{1F4B0} *Total cargos: Bs ' + fmt(totalCargos) + '*');
                lines.push('');
            }

            lines.push('\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501');
            lines.push('');
            lines.push('\u{1F4B3} *Pagadero a la brevedad.*');
            lines.push('');
            lines.push('\u2728 *Administraci\u00f3n ' + edificio + '*');
            return lines.join('\n');
        }

        case 'recibo': {
            var $recibo = $('#wa-recibo-select option:selected');
            var reciboLabel = $recibo.text();
            var reciboMonto = $recibo.data('monto');
            if ($recibo.val() === '') return '';

            var lines = [];
            lines.push('\u{1F9FE} *RECIBO DISPONIBLE \u2013 ' + edificio + '* \u{1F9FE}');
            lines.push('\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501');
            lines.push('');
            lines.push('\u{1F6AA} *UNIDAD:* ' + unidad);
            lines.push('\u{1F464} *CONTACTO:* ' + (nombre || ''));
            lines.push('');
            lines.push('\u{1F4C4} *' + reciboLabel + '*');
            lines.push('\u{1F4B0} *Monto: Bs ' + fmt(reciboMonto) + '*');
            lines.push('');
            lines.push('\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501');
            lines.push('');
            lines.push('\u{1F517} Puede descargarlo desde el sistema.');
            lines.push('');
            lines.push('\u2728 *Administraci\u00f3n ' + edificio + '*');
            return lines.join('\n');
        }

        case 'personalizado': {
            return $('#wa-personalizado-texto').val().trim();
        }
    }
    return '';
}

function actualizarPreview() {
    var msg = construirMensaje();
    if (msg) {
        $('#wa-preview').text(msg);
        $('#wa-preview-group').show();
    } else {
        $('#wa-preview-group').hide();
    }
}

// ==============================
// EVENTOS
// ==============================

$(document).ready(function() {
    $('#btn-cancel-whatsapp, #modal-whatsapp .modal-close').on('click', cerrarModalWhatsApp);
    $('#modal-whatsapp .modal-backdrop').on('click', cerrarModalWhatsApp);

    $('#wa-tipo').on('change', function() {
        var val = $(this).val();
        $('.wa-section').addClass('hidden');
        if (val) {
            var sectionId = '#wa-section-' + val;
            if ($(sectionId).length) $(sectionId).removeClass('hidden');
        }
        actualizarPreview();
    });

    $(document).on('change', '.wa-dependent', actualizarPreview);

    $('#wa-recordatorio-periodo').on('change', actualizarPreview);

    $('#wa-pick-propietario').on('click', function() { seleccionarContacto('propietario'); });
    $('#wa-pick-inquilino').on('click', function() { seleccionarContacto('inquilino'); });

    $('#form-whatsapp').on('submit', function(e) {
        e.preventDefault();
        var tipo = $('#wa-tipo').val();
        if (!tipo) { $('#wa-form-error').text('Seleccione un tipo de mensaje'); return; }

        var msg = construirMensaje();
        if (!msg) { $('#wa-form-error').text('Complete los campos requeridos'); return; }

        var telefono = $('#wa-contacto').val();
        if (!telefono) { $('#wa-form-error').text('No hay n\u00famero de contacto para esta unidad'); return; }

        var numero = telefono.replace(/\D/g, '');
        if (numero.length < 7) { $('#wa-form-error').text('N\u00famero de contacto inv\u00e1lido'); return; }

        var url = 'https://api.whatsapp.com/send/?phone=591' + numero + '&text=' + encodeURIComponent(msg) + '&type=phone_number&app_absent=0';
        window.open(url, '_blank');
        showToast('WhatsApp abierto en una nueva ventana', 'success');
        cerrarModalWhatsApp();
    });
});
