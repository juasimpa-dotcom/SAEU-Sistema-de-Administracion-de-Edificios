const app = {
    currentPage: null,

    getEdificioActual() {
        try {
            return JSON.parse(localStorage.getItem('saeu_edificio_actual'));
        } catch { return null; }
    },

    getEdificios() {
        try {
            return JSON.parse(localStorage.getItem('saeu_edificios')) || [];
        } catch { return []; }
    },

    mostrarBotonAdmin() {
        const user = auth.getCurrentUser();
        if (user && (user.rol === 'master' || user.rol === 'administrador')) {
            $('#btn-admin-edificios').show();
        } else {
            $('#btn-admin-edificios').hide();
        }
    },

    establecerEdificioActual(id, nombre) {
        if (!id) {
            localStorage.removeItem('saeu_edificio_actual');
            $('#nav-edificio-label').hide();
            $('#btn-admin-edificios').hide();
            return;
        }
        localStorage.setItem('saeu_edificio_actual', JSON.stringify({ id, nombre }));
        $('#nav-edificio-label').text('[' + nombre + ']').show();
        this.mostrarBotonAdmin();
    },

    mostrarSelectorEdificio() {
        const edificios = this.getEdificios();
        const $lista = $('#lista-edificios-modal');
        $lista.empty();
        edificios.forEach(function (e) {
            $lista.append(
                '<button type="button" class="btn-opcion-edificio" data-id="' + e.id + '" data-nombre="' + e.nombre + '" style="display:block;width:100%;padding:0.75rem 1rem;background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;cursor:pointer;font-size:0.9375rem;text-align:left;color:#1e293b;">' + e.nombre + '</button>'
            );
        });
        $('#modal-seleccionar-edificio').removeClass('hidden');
    },

    trySelectBuilding($sel) {
        const actual = this.getEdificioActual();
        if (actual && $sel && $sel.length) {
            $sel.val(actual.id);
            $sel.trigger('change');
            return true;
        }
        return false;
    },

    initDashboard() {
        const user = auth.getCurrentUser();
        console.log('[SAEU] initDashboard user:', user);
        if (!user) { console.warn('[SAEU] No user found'); return; }

        $('#user-name').text(user.username);
        $('#user-rol').text(user.rol);

        // Restore previous building selection
        const actual = this.getEdificioActual();
        const edificios = this.getEdificios();
        if (actual) {
            $('#nav-edificio-label').text(actual.nombre).show();
            this.mostrarBotonAdmin();
        } else if (edificios.length === 1) {
            this.establecerEdificioActual(edificios[0].id, edificios[0].nombre);
        } else if (edificios.length > 1) {
            this.mostrarBotonAdmin();
        }

        console.log('[SAEU] Building menu for role:', user.rol);
        this.buildMenu(user.rol);
        console.log('[SAEU] Loading dashboard page');
        this.loadPage('dashboard');
    },

    buildMenu(rol) {
        console.log('[SAEU] buildMenu called with rol:', JSON.stringify(rol));
        const menuItems = [];
        menuItems.push({ label: 'Dashboard', page: 'dashboard', icon: '📊' });

        if (rol === 'master' || rol === 'administrador') {
            console.log('[SAEU] Adding full admin menu');
            menuItems.push({ label: 'Edificios', page: 'edificios', icon: '🏢' });
            menuItems.push({ label: 'Unidades', page: 'unidades', icon: '🏠' });
            menuItems.push({ label: 'Propietarios', page: 'propietarios', icon: '👤' });
            menuItems.push({ label: 'Inquilinos', page: 'inquilinos', icon: '👥' });
            menuItems.push({ label: 'Expensas', page: 'expensas', icon: '💰' });
            menuItems.push({ label: 'Cargos Extra.', page: 'multas', icon: '⚠️' });
            menuItems.push({ label: 'Serv. Básicos', page: 'servicios', icon: '🔌' });
            menuItems.push({ label: 'Pagos', page: 'pagos', icon: '💳' });
            menuItems.push({ label: 'Historial', page: 'historial', icon: '📋' });
            menuItems.push({ label: 'Usuarios', page: 'usuarios', icon: '🔐' });
            menuItems.push({ label: 'Configuración', page: 'configuracion', icon: '⚙️' });
        }

        if (rol === 'propietario') {
            menuItems.push({ label: 'Mis Unidades', page: 'unidades', icon: '🏠' });
            menuItems.push({ label: 'Mis Pagos', page: 'pagos', icon: '💳' });
        }

        if (rol === 'inquilino') {
            menuItems.push({ label: 'Mi Unidad', page: 'unidades', icon: '🏠' });
            menuItems.push({ label: 'Mis Pagos', page: 'pagos', icon: '💳' });
        }

        console.log('[SAEU] Menu items to render:', menuItems.length, menuItems.map(m => m.label));
        const $menu = $('#menu');
        $menu.empty();
        menuItems.forEach(item => {
            $menu.append(`<li><a href="#" data-page="${item.page}">${item.icon} ${item.label}</a></li>`);
        });
        console.log('[SAEU] Menu rendered, items in DOM:', $menu.find('a').length);

        $menu.find('a').on('click', function (e) {
            e.preventDefault();
            const page = $(this).data('page');
            app.loadPage(page);
            $menu.find('a').removeClass('active');
            $(this).addClass('active');
        });
    },

    async loadPage(page) {
        console.log('[SAEU] loadPage called:', page, 'currentPage:', this.currentPage, 'building:', this.getEdificioActual()?.nombre);
        this.currentPage = page;

        const $content = $('#content-area');
        $content.html('<div class="loading">Cargando...</div>');

        try {
            console.log('[SAEU] Fetching /pages/' + page + '.html');
            const response = await fetch(`/pages/${page}.html?v=${Date.now()}`);
            if (!response.ok) throw new Error('Página no encontrada (' + response.status + ')');
            const html = await response.text();
            console.log('[SAEU] Page loaded, length:', html.length);

            const temp = document.createElement('div');
            temp.innerHTML = html;
            const scripts = [];
            const scriptEls = temp.querySelectorAll('script');
            scriptEls.forEach(function (s) {
                scripts.push({ content: s.textContent || '', src: s.src || null });
                s.remove();
            });
            $content.empty();
            while (temp.firstChild) {
                $content[0].appendChild(temp.firstChild);
            }
            scripts.forEach(function (s) {
                try {
                    var el = document.createElement('script');
                    if (s.src) { el.src = s.src; document.body.appendChild(el); }
                    else { el.textContent = s.content; document.body.appendChild(el); document.body.removeChild(el); }
                } catch (e) { console.warn('Script error:', e); }
            });
            console.log('[SAEU] Page', page, 'inserted into DOM');

            if (page === 'dashboard') {
                console.log('[SAEU] Calling cargarDashboardStats');
                this.cargarDashboardStats();
            }
        } catch (err) {
            console.error('[SAEU] loadPage error:', err);
            this.currentPage = null;
            $content.html(`<div class="error">Error al cargar: ${err.message}</div>`);
        }
    },

    async cargarDashboardStats() {
        try {
            const user = auth.getCurrentUser();
            const rol = user ? user.rol : '';
            console.log('[SAEU] cargarDashboardStats user.rol:', rol);

            // Show only the group matching the user's role, hide others
            const roleMap = { master: 'admin', administrador: 'admin', propietario: 'propietario', inquilino: 'inquilino' };
            const targetRole = roleMap[rol] || 'admin';
            console.log('[SAEU] targetRole:', targetRole, 'data-role elements found:', $('[data-role]').length);
            $('[data-role]').hide();
            const subtitleMap = { admin: 'Panel de control general', propietario: 'Resumen de sus propiedades', inquilino: 'Estado de su cuenta' };
            var eActual = app.getEdificioActual();
            if (eActual && targetRole === 'admin') {
                $('#dash-subtitle').text('Edificio: ' + eActual.nombre);
            } else {
                $('#dash-subtitle').text(subtitleMap[targetRole] || 'Bienvenido');
            }
            const $target = $(`[data-role="${targetRole}"]`);
            console.log('[SAEU] Target elements to show:', $target.length);
            if ($target.length === 0) {
                console.warn('[SAEU] No data-role elements found, dashboard HTML may not be loaded');
                $('#dash-subtitle').text('Error: No se pudo cargar el dashboard. Intente recargar la página.');
            }
            $target.show();

            if (rol === 'master' || rol === 'administrador') {
                const eActual = app.getEdificioActual();
                const filtro = eActual ? { edificio_id: eActual.id } : {};

                const [edificios, unidades, configs, propietarios, inquilinos] = await Promise.all([
                    api.getEdificios().catch(() => []),
                    api.getUnidades(filtro).catch(() => []),
                    api.expensas ? api.expensas.getConfig(filtro).catch(() => []) : Promise.resolve([]),
                    api.listPropietarios(filtro).catch(() => []),
                    api.inquilinos.list(filtro).catch(() => [])
                ]);

                const ocupadas = unidades.filter(u => u.Estado === 'ocupada').length;
                const disponibles = unidades.filter(u => u.Estado === 'disponible').length;
                const pctOcupacion = unidades.length > 0 ? Math.round((ocupadas / unidades.length) * 100) : 0;

                $('#dash-edificios').text(eActual ? 1 : (edificios.length || 0));
                $('#dash-unidades').text(unidades.length || 0);
                $('#dash-propietarios').text(propietarios.length || 0);
                $('#dash-inquilinos').text(inquilinos.length || 0);
                $('#dash-ocupacion').text(pctOcupacion + '%');
                $('#dash-disponibles').text(disponibles);

                const pagoParams = {};
                if (eActual) pagoParams.edificio_id = eActual.id;
                if (!eActual && edificios.length) pagoParams.edificio_id = edificios[0].Id;
                if (pagoParams.edificio_id) {
                    api.pagos.resumen(pagoParams).then(r => {
                        $('#dash-pendientes').text(r.cantidad_pendientes || 0);
                        $('#dash-mora').text('Bs ' + (r.total_mora || 0).toLocaleString('es-BO', {minimumFractionDigits: 2}));
                    }).catch(() => {});
                }
            } else if (rol === 'propietario') {
                const [unidades, pagos] = await Promise.all([
                    api.getUnidades({}).catch(() => []),
                    this._cargarPagosPropietario().catch(() => ({}))
                ]);
                $('#dash-mis-unidades').text(unidades.length || 0);
                $('#dash-mis-pagos').text(pagos.cantidad || 0);
                $('#dash-mis-deuda').text('Bs ' + (pagos.total_pendiente || 0).toLocaleString('es-BO', {minimumFractionDigits: 2}));
            } else if (rol === 'inquilino') {
                const [unidadesInq, pagos] = await Promise.all([
                    api.getUnidades({}).catch(() => []),
                    this._cargarPagosInquilino().catch(() => ({}))
                ]);
                $('#dash-contrato').text(unidadesInq && unidadesInq.length > 0 ? 'Activo' : 'Sin unidad');
                $('#dash-mi-deuda').text('Bs ' + (pagos.total_pendiente || 0).toLocaleString('es-BO', {minimumFractionDigits: 2}));
                $('#dash-mi-ultimo-pago').text(pagos.ultimo_pago || 'Ninguno');
            }

            this._addDashboardClickHandlers(rol);
        } catch (e) {
            console.error('Dashboard error:', e);
        }
    },

    async _cargarPagosPropietario() {
        try {
            const r = await api.pagos.resumen({});
            return { cantidad: r.cantidad_pendientes || 0, total_pendiente: r.total_pendiente || 0 };
        } catch { return {}; }
    },

    async _cargarPagosInquilino() {
        try {
            const r = await api.pagos.resumen({});
            return { total_pendiente: r.total_pendiente || 0, ultimo_pago: r.total_pagado_mes ? 'Bs ' + Number(r.total_pagado_mes).toLocaleString('es-BO', {minimumFractionDigits: 2}) : 'Ninguno' };
        } catch { return {}; }
    },

    _addDashboardClickHandlers(rol) {
        if (rol === 'master' || rol === 'administrador') {
            $('#dash-edificios').closest('.card').css('cursor', 'pointer').on('click', function () {
                $('#menu').find('a[data-page="edificios"]').click();
            });
            $('#dash-unidades').closest('.card').css('cursor', 'pointer').on('click', function () {
                $('#menu').find('a[data-page="unidades"]').click();
            });
            $('#dash-pendientes').closest('.card').css('cursor', 'pointer').on('click', function () {
                $('#menu').find('a[data-page="pagos"]').click();
            });
            $('#dash-propietarios').closest('.card').css('cursor', 'pointer').on('click', function () {
                $('#menu').find('a[data-page="propietarios"]').click();
            });
            $('#dash-inquilinos').closest('.card').css('cursor', 'pointer').on('click', function () {
                $('#menu').find('a[data-page="inquilinos"]').click();
            });
        }
    }
};

window.app = app;

$(function () {
    if (auth.isLoggedIn()) {
        $('#login-section').addClass('hidden');
        $('#dashboard-section').removeClass('hidden');
        app.initDashboard();

        var user = auth.getCurrentUser();
        var edificios = app.getEdificios();
        var actual = app.getEdificioActual();
        if (user && (user.rol === 'master' || user.rol === 'administrador') && !actual && edificios.length > 0) {
            app.mostrarSelectorEdificio();
        }
    }
});

// Building selection modal: click on a building
$(document).on('click', '.btn-opcion-edificio', function () {
    const id = parseInt($(this).data('id'), 10);
    const nombre = $(this).data('nombre');
    app.establecerEdificioActual(id, nombre);
    $('#modal-seleccionar-edificio').addClass('hidden');
    app.initDashboard();
});

// Building selection modal: Saltar (show all)
$(document).on('click', '#btn-saltar-edificio', function () {
    app.establecerEdificioActual(null, null);
    $('#modal-seleccionar-edificio').addClass('hidden');
    app.initDashboard();
});

// Administrar Edificios button: re-open the modal
$(document).on('click', '#btn-admin-edificios', function () {
    app.mostrarSelectorEdificio();
});

// Close building selection modal on backdrop click → init dashboard
$(document).on('click', '#modal-seleccionar-edificio .modal-backdrop', function () {
    $('#modal-seleccionar-edificio').addClass('hidden');
    app.initDashboard();
});

// Crear Nuevo Edificio button: close modal and navigate to edificios page
$(document).on('click', '#btn-crear-edificio', function () {
    $('#modal-seleccionar-edificio').addClass('hidden');
    app.loadPage('edificios');
});

// ===== Sidebar Toggle (responsive) =====
$(function () {
    const $sidebar = $('.sidebar');
    const $overlay = $('#sidebar-overlay');

    function closeSidebar() {
        $sidebar.removeClass('open');
        $overlay.removeClass('open');
    }

    function toggleSidebar() {
        $sidebar.toggleClass('open');
        $overlay.toggleClass('open');
    }

    $(document).on('click', '#sidebar-toggle', toggleSidebar);

    $(document).on('click', '#sidebar-overlay', closeSidebar);

    $(document).on('click', '.sidebar a', function () {
        if ($(window).width() <= 768) {
            closeSidebar();
        }
    });

    $(window).on('resize', function () {
        if ($(window).width() > 768) {
            closeSidebar();
        }
    });

    // Uppercase conversion for all text inputs
    $(document).on('input', 'input[type="text"], input[type="email"], input[type="tel"], input[type="search"], input[type="url"], textarea', function () {
        var start = this.selectionStart;
        var end = this.selectionEnd;
        this.value = this.value.toUpperCase();
        this.setSelectionRange(start, end);
    });
});
