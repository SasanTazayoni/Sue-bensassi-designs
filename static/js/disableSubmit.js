/* jshint esversion: 11 */

// Stop the password-reset form being submitted twice.
// Listens for the form's own submit event, which only fires once the
// browser's built-in validation has passed (the old version called
// form.submit() from a click handler, which skipped that validation).
document.addEventListener("DOMContentLoaded", () => {
    const form = document.getElementById("resetForm");
    const submitButton = document.getElementById("submitButton");
    if (!form || !submitButton) {
        return;
    }

    form.addEventListener("submit", () => {
        submitButton.disabled = true;
        // Re-enable after a few seconds in case the request fails and the
        // user needs to try again.
        setTimeout(() => {
            submitButton.disabled = false;
        }, 5000);
    });
});
