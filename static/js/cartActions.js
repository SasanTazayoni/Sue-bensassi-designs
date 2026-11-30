/* jshint esversion: 11 */

/*
    Cart page "Update" and "Remove" links.

    Each cart row's form contains the CSRF token. Remove links carry their
    endpoint in data-remove-url (rendered with {% url %}), so nothing here
    hardcodes a URL or parses ids out of element attributes.
*/

document.addEventListener('DOMContentLoaded', () => {
    // Update: submit the row's form only if the quantity actually changed.
    document.querySelectorAll('[data-update]').forEach(link => {
        link.addEventListener('click', e => {
            e.preventDefault();
            const form = link.closest('form');
            const input = form.querySelector('input[name="quantity"]');

            if (input.value !== input.defaultValue) {
                form.submit();
            }
        });
    });

    // Remove: POST to the row's remove URL, then reload so the cart, the
    // header total and the Django message all refresh.
    document.querySelectorAll('[data-remove-url]').forEach(link => {
        link.addEventListener('click', e => {
            e.preventDefault();
            const form = link.closest('form');
            const csrfToken = form.querySelector(
                'input[name="csrfmiddlewaretoken"]'
            ).value;

            fetch(link.dataset.removeUrl, {
                method: 'POST',
                headers: { 'X-CSRFToken': csrfToken },
                credentials: 'same-origin',
            }).finally(() => window.location.reload());
        });
    });
});
