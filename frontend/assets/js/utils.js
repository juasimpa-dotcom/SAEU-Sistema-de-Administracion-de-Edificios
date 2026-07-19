// utils.js - Utility functions
function todayLocal() {
    var d = new Date();
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
}

function formatCurrency(amount) {
    if (amount == null) return 'Bs 0,00';
    return 'Bs ' + Number(amount).toLocaleString('es-BO', {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2
    });
}

function formatDate(dateStr) {
    if (!dateStr) return '';
    var d;
    if (typeof dateStr === 'string' && /^\d{4}-\d{2}-\d{2}/.test(dateStr)) {
        var parts = dateStr.split('T')[0].split('-');
        d = new Date(parseInt(parts[0], 10), parseInt(parts[1], 10) - 1, parseInt(parts[2], 10));
    } else {
        d = new Date(dateStr);
    }
    return d.toLocaleDateString('es-BO', {
        year: 'numeric', month: '2-digit', day: '2-digit'
    });
}

function showFieldError(inputId, message) {
    var $input = $('#' + inputId);
    var $existing = $input.next('.field-error');
    if ($existing.length) $existing.remove();
    $input.css('border-color', '#dc2626');
    $input.after('<div class="field-error" style="color:#dc2626;font-size:12px;margin-top:2px;">' + message + '</div>');
}

function clearFieldError(inputId) {
    var $input = $('#' + inputId);
    $input.css('border-color', '');
    $input.next('.field-error').remove();
}

function showToast(message, type) {
    type = type || 'info';
    const colors = { info: '#2563eb', success: '#16a34a', error: '#dc2626', warning: '#d97706' };
    const $toast = $(`<div style="
        position:fixed;bottom:20px;right:20px;padding:12px 24px;
        background:${colors[type] || colors.info};color:white;
        border-radius:8px;box-shadow:0 4px 12px rgba(0,0,0,0.15);
        z-index:9999;font-size:14px;
    ">${message}</div>`);
    $('body').append($toast);
    setTimeout(() => $toast.fadeOut(300, () => $toast.remove()), 3000);
}
