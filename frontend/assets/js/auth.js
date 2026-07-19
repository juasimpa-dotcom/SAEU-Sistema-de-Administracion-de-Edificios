// auth.js - Login/logout logic
(function () {
    const auth = {
        async login(username, password) {
            const result = await api.login(username, password);
            api.setToken(result.access_token);
            localStorage.setItem('saeu_user', JSON.stringify({
                id: result.user_id,
                username: username,
                rol: result.rol
            }));
            localStorage.setItem('saeu_edificios', JSON.stringify(result.edificios || []));
            return result;
        },

        logout() {
            api.clearToken();
            localStorage.removeItem('saeu_user');
            localStorage.removeItem('saeu_edificios');
            localStorage.removeItem('saeu_edificio_actual');
            $('#login-section').removeClass('hidden');
            $('#dashboard-section').addClass('hidden');
            $('#login-error').text('');
        },

        isLoggedIn() {
            return !!api.getToken();
        },

        getCurrentUser() {
            try {
                return JSON.parse(localStorage.getItem('saeu_user'));
            } catch {
                return null;
            }
        }
    };

    window.auth = auth;

    // Handle login form submit
    $('#login-form').on('submit', async function (e) {
        e.preventDefault();
        const username = $('#username').val().trim();
        const password = $('#password').val();
        const $error = $('#login-error');
        $error.text('');

        if (!username || !password) {
            $error.text('Ingrese usuario y contrasena');
            return;
        }

        const $btn = $(this).find('button');
        $btn.prop('disabled', true).text('Ingresando...');

        try {
            const result = await auth.login(username, password);
            $('#login-section').addClass('hidden');
            $('#dashboard-section').removeClass('hidden');

            const edificios = result.edificios || [];
            const user = auth.getCurrentUser();

            if (edificios.length > 0 && (user.rol === 'master' || user.rol === 'administrador')) {
                app.mostrarSelectorEdificio();
            } else {
                if (edificios.length === 1) {
                    app.establecerEdificioActual(edificios[0].id, edificios[0].nombre);
                }
                app.initDashboard();
            }
        } catch (err) {
            $error.text(err.message || 'Error al iniciar sesion');
        } finally {
            $btn.prop('disabled', false).text('Ingresar');
        }
    });

    // Handle logout
    $(document).on('click', '#logout-btn', function () {
        auth.logout();
    });
})();
