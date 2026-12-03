/* jshint esversion: 11 */
/* globals bootstrap */

// Every "Logout" link (desktop and mobile header) opens the confirmation
// modal, which logs out with a POST. Without JavaScript the link still works:
// it opens the logout confirmation page.
document.querySelectorAll('[data-logout-link]').forEach(link => {
    link.addEventListener('click', e => {
        e.preventDefault();
        const modal = document.getElementById('logoutConfirmationModal');
        bootstrap.Modal.getOrCreateInstance(modal).show();
    });
});
