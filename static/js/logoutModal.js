/* jshint esversion: 11, jquery: true */

// Every "Logout" link (desktop and mobile header) opens the confirmation
// modal, which logs out with a POST. Without JavaScript the link still works:
// it opens the logout confirmation page.
document.querySelectorAll('[data-logout-link]').forEach(link => {
    link.addEventListener('click', e => {
        e.preventDefault();
        $('#logoutConfirmationModal').modal('show');
    });
});
