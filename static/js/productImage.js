/*
    Add/edit product: show the name of the image file that was picked.
    (The old inline script looked for #new-image, which doesn't exist,
    so this never worked.)
*/

/* jshint esversion: 11 */

const imageInput = document.getElementById('id_image');
const filenameLabel = document.getElementById('filename');

if (imageInput && filenameLabel) {
    imageInput.addEventListener('change', function() {
        const file = imageInput.files[0];
        // textContent, so a file name can't be treated as HTML
        filenameLabel.textContent = file ? `Image will be set to: ${file.name}` : '';
    });
}
