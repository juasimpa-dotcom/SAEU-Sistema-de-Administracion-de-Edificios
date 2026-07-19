const API_BASE = '/api';

const api = {
    token: null,
    
    setToken(token) {
        this.token = token;
        localStorage.setItem('saeu_token', token);
    },
    
    getToken() {
        return this.token || localStorage.getItem('saeu_token');
    },
    
    clearToken() {
        this.token = null;
        localStorage.removeItem('saeu_token');
    },
    
    async request(endpoint, options = {}) {
        const headers = {
            'Content-Type': 'application/json',
            ...options.headers
        };
        
        if (this.getToken()) {
            headers['Authorization'] = `Bearer ${this.getToken()}`;
        }
        
        try {
            const response = await fetch(`${API_BASE}${endpoint}`, {
                ...options,
                headers
            });
            
            if (response.status === 401) {
                this.clearToken();
                window.location.href = '/';
                throw new Error('Sesión expirada');
            }
            
            if (!response.ok) {
                const error = await response.json().catch(() => ({}));
                let detail = error.detail;
                if (Array.isArray(detail)) {
                    detail = detail.map(e => e.msg).join('; ');
                }
                throw new Error(detail || 'Error en la petición');
            }
            
            return await response.json();
        } catch (error) {
            console.error('API Error:', error);
            throw error;
        }
    },
    
    // Auth
    login(username, password) {
        const formData = new URLSearchParams();
        formData.append('username', username);
        formData.append('password', password);
        return this.request('/auth/login', {
            method: 'POST',
            headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
            body: formData.toString()
        });
    },
    
    // Edificios
    getEdificios() {
        return this.request('/edificios/');
    },
    
    getEdificio(id) {
        return this.request(`/edificios/${id}`);
    },
    
    createEdificio(data) {
        return this.request('/edificios/', {
            method: 'POST',
            body: JSON.stringify(data)
        });
    },
    
    updateEdificio(id, data) {
        return this.request(`/edificios/${id}`, {
            method: 'PUT',
            body: JSON.stringify(data)
        });
    },
    
    deleteEdificio(id) {
        return this.request(`/edificios/${id}`, {
            method: 'DELETE'
        });
    },
    
    // Unidades
    getUnidades(params) {
        const qs = params ? '?' + new URLSearchParams(params).toString() : '';
        return this.request(`/unidades/${qs}`);
    },
    
    getUnidad(id) {
        return this.request(`/unidades/${id}`);
    },
    getComboDeudas(unidadId) {
        return this.request(`/unidades/${unidadId}/combo-deudas`);
    },
    
    createUnidad(data) {
        return this.request('/unidades/', {
            method: 'POST',
            body: JSON.stringify(data)
        });
    },
    
    updateUnidad(id, data) {
        return this.request(`/unidades/${id}`, {
            method: 'PUT',
            body: JSON.stringify(data)
        });
    },
    
    deleteUnidad(id) {
        return this.request(`/unidades/${id}`, {
            method: 'DELETE'
        });
    },
    
    toggleParticipaExpensas(id, participa) {
        return this.request(`/unidades/${id}/participa-expensas`, {
            method: 'PUT',
            body: JSON.stringify({ participa })
        });
    },

    // Propietarios
    getPropietarios() {
        return this.request('/propietarios/');
    },

    listPropietarios(params) {
        const qs = params ? '?' + new URLSearchParams(params).toString() : '';
        return this.request(`/propietarios/${qs}`);
    },

    getPropietario(id) {
        return this.request(`/propietarios/${id}`);
    },

    createPropietario(data) {
        return this.request('/propietarios/', {
            method: 'POST',
            body: JSON.stringify(data)
        });
    },

    updatePropietario(id, data) {
        return this.request(`/propietarios/${id}`, {
            method: 'PUT',
            body: JSON.stringify(data)
        });
    },

    deletePropietario(id) {
        return this.request(`/propietarios/${id}`, {
            method: 'DELETE'
        });
    },

    getPropietarioUnidades(id) {
        return this.request(`/propietarios/${id}/unidades`);
    },

    // Inquilinos
    inquilinos: {
        list: (params) => {
            const qs = params ? '?' + new URLSearchParams(params).toString() : '';
            return api.request(`/inquilinos/${qs}`);
        },
        get: (id) => api.request(`/inquilinos/${id}`),
        create: (data) => api.request('/inquilinos/', {method:'POST', body:JSON.stringify(data)}),
        update: (id, data) => api.request(`/inquilinos/${id}`, {method:'PUT', body:JSON.stringify(data)}),
        delete: (id) => api.request(`/inquilinos/${id}`, {method:'DELETE'}),
        getContrato: (id) => api.request(`/inquilinos/${id}/contrato`)
    },

    // Notificaciones
    notificaciones: {
        sendWhatsApp: (data) => api.request('/notificaciones/whatsapp', {method:'POST', body:JSON.stringify(data)}),
        datosMensaje: (unidadId) => api.request(`/notificaciones/datos-mensaje/${unidadId}`)
    },

    // Usuarios
    usuarios: {
        list: (params) => {
            const qs = params ? '?' + new URLSearchParams(params).toString() : '';
            return api.request(`/usuarios/${qs}`);
        },
        create: (data) => api.request('/usuarios/', {method:'POST', body:JSON.stringify(data)}),
        update: (id, data) => api.request(`/usuarios/${id}`, {method:'PUT', body:JSON.stringify(data)}),
        delete: (id) => api.request(`/usuarios/${id}`, {method:'DELETE'}),
        resetPassword: (id, data) => api.request(`/usuarios/${id}/password`, {method:'PUT', body:JSON.stringify(data)})
    },
        // Roles
    roles: {
        list: () => api.request('/roles')  // GET /api/roles - retorna roles activos
    },


    // Configuracion
    configuracion: {
        get: (edificioId) => api.request(`/configuracion/${edificioId}`),
        update: (edificioId, data) => api.request(`/configuracion/${edificioId}`, {method:'PUT', body:JSON.stringify(data)}),
        generarMultas: (edificioId) => api.request(`/configuracion/${edificioId}/generar-multas`, {method:'POST'})
    },

    // Multas / Cargos Extraordinarios
    multas: {
        list: (params) => { const q = {}; if (params.periodo) q.periodo = params.periodo; if (params.solo_multas) q.solo_multas = 'true'; return api.request('/multas/' + params.edificio_id + '?' + new URLSearchParams(q)); },
        create: (edificioId, data) => api.request('/multas/' + edificioId, { method: 'POST', body: JSON.stringify(data) }),
        assign: (cargoId, unidadIds) => api.request('/multas/' + cargoId + '/asignar', { method: 'POST', body: JSON.stringify({ unidad_ids: unidadIds }) }),
        delete: (id) => api.request('/multas/' + id, { method: 'DELETE' })
    },
    
    // Expensas
    expensas: {
        getConfig: (params) => api.request('/expensas/config?' + new URLSearchParams(params)),
        createConfig: (data) => api.request('/expensas/config', { method: 'POST', body: JSON.stringify(data) }),
        updateConfig: (id, data) => api.request(`/expensas/config/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
        deleteConfig: (id) => api.request(`/expensas/config/${id}`, { method: 'DELETE' }),
        calcular: (data) => api.request('/expensas/calcular', { method: 'POST', body: JSON.stringify(data) }),
        getPeriodos: (params) => api.request('/expensas/periodos?' + new URLSearchParams(params)),
        getDetallePeriodo: (id) => api.request(`/expensas/periodo/${id}/detalle`),
        getLecturas: (params) => api.request('/expensas/lecturas?' + new URLSearchParams(params)),
        saveLectura: (data) => api.request('/expensas/lecturas', { method: 'POST', body: JSON.stringify(data) }),
        createExtraordinario: (data) => api.request('/expensas/extraordinarios', { method: 'POST', body: JSON.stringify(data) }),
        getExtraordinarios: (params) => api.request('/expensas/extraordinarios?' + new URLSearchParams(params)),
    },
    
    // Pagos
    pagos: {
        crear(data) {
            return api.request('/pagos', { method: 'POST', body: JSON.stringify(data) });
        },
        pagarMultiple(data) {
            return api.request('/pagos/pagar-multiple', { method: 'POST', body: JSON.stringify(data) });
        },
        saldos(params) {
            return api.request('/pagos/saldos?' + new URLSearchParams(params));
        },
        resumen: (params) => api.request('/pagos/resumen?' + new URLSearchParams(params)),
        pendientes: (params) => api.request('/pagos/pendientes?' + new URLSearchParams(params)),
        listar(params) {
            return api.request('/pagos?' + new URLSearchParams(params));
        },
        reciboDetalle(reciboId) {
            return api.request('/pagos/recibos/' + reciboId);
        },
        descargarRecibo(reciboId) {
            var url = API_BASE + '/pagos/recibos/' + reciboId + '/download';
            var headers = { 'Authorization': 'Bearer ' + api.getToken() };
            fetch(url, { headers: headers })
                .then(function(r) {
                    if (!r.ok) throw new Error('Error ' + r.status);
                    var disp = r.headers.get('Content-Disposition') || '';
                    var filename = 'recibo_' + reciboId + '.pdf';
                    var match = disp.match(/filename="?(.+?)"?$/);
                    if (match) filename = match[1];
                    return r.blob().then(function(blob) {
                        var a = document.createElement('a');
                        a.href = URL.createObjectURL(blob);
                        a.download = filename;
                        document.body.appendChild(a);
                        a.click();
                        a.remove();
                        URL.revokeObjectURL(a.href);
                    });
                })
                .catch(function(err) {
                    alert('Error al descargar recibo: ' + err.message);
                });
        },
        reporteRecibos(params) {
            return api.request('/pagos/reporte-recibos?' + new URLSearchParams(params));
        },
        reportePendientes(params) {
            return api.request('/pagos/reporte-pendientes?' + new URLSearchParams(params));
        }
    },

    // Reportes
    reportes: {
        morosidad: (params) => api.request('/reportes/morosidad?' + new URLSearchParams(params)),
        exportar: (data) => api.request('/reportes/exportar', {method:'POST', body:JSON.stringify(data)})
    },

    // Historial / Estado de Cuenta
    historial: {
        estadoCuenta: (params) => api.request('/historial/estado-cuenta?' + new URLSearchParams(params)),
        morosidad: (params) => api.request('/historial/morosidad?' + new URLSearchParams(params)),
        transacciones: (params) => api.request('/historial/transacciones?' + new URLSearchParams(params))
    },

    // Servicios Básicos
    servicios: {
        getConfig: (edificioId) => api.request(`/servicios/config/${edificioId}`),
        updateConfig: (edificioId, data) => api.request(`/servicios/config/${edificioId}`, {method:'PUT', body:JSON.stringify(data)}),
        listLecturas: (params) => api.request('/servicios/lecturas?' + new URLSearchParams(params)),
        getLectura: (id) => api.request(`/servicios/lecturas/${id}`),
        createLectura: (data) => api.request('/servicios/lecturas', {method:'POST', body:JSON.stringify(data)}),
        updateLectura: (id, data) => api.request(`/servicios/lecturas/${id}`, {method:'PUT', body:JSON.stringify(data)}),
        deleteLectura: (id) => api.request(`/servicios/lecturas/${id}`, {method:'DELETE'}),
        getLecturaUnidades: (lecturaId) => api.request(`/servicios/lecturas/${lecturaId}/unidades`),
        saveLecturaUnidades: (lecturaId, data) => api.request(`/servicios/lecturas/${lecturaId}/unidades`, {method:'POST', body:JSON.stringify(data)}),
        calcularCargos: (lecturaId, data) => api.request(`/servicios/lecturas/${lecturaId}/calcular`, {method:'POST', body: data ? JSON.stringify(data) : undefined}),
        getCargos: (lecturaId) => api.request(`/servicios/lecturas/${lecturaId}/cargos`),
        pagarCargo: (cargoId, data) => api.request(`/servicios/cargos/${cargoId}/pagar`, {method:'POST', body:JSON.stringify(data)}),
        pagarCargosMultiples: (data) => api.request('/servicios/cargos/pagar-multiple', {method:'POST', body:JSON.stringify(data)}),
        getUnidadesParaServicio: (edificioId, tipoServicio) => api.request(`/servicios/unidades-por-edificio/${edificioId}?tipo_servicio=${tipoServicio}`),
        getUnidadParticipacion: (unidadId) => api.request(`/servicios/unidades/${unidadId}/participacion`),
        updateUnidadParticipacion: (unidadId, data) => api.request(`/servicios/unidades/${unidadId}/participacion`, {method:'PUT', body:JSON.stringify(data)}),
        batchUpdateParticipacion: (data) => api.request('/servicios/unidades/participacion/batch', {method:'PUT', body:JSON.stringify(data)}),
        resetParticipacion: (edificioId, tipoServicio) => api.request(`/servicios/unidades/participacion/${edificioId}/${tipoServicio}`, {method:'DELETE'})
    },

    // Deprecated
    descargarReporte(tipo, params) {
        const qs = new URLSearchParams(params).toString();
        window.open(`${API_BASE}/reportes/${tipo}?${qs}&token=${this.getToken()}`, '_blank');
    }
};

window.api = api;
