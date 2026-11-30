/* jshint esversion: 11 */

/*
    Quantity +/- buttons, shared by the product detail page and the cart.

    Expected markup inside each element with [data-quantity-stepper]:
      - button[data-decrement]
      - input[type="number"] with min and max set
      - button[data-increment]

    A button gets the "disabled" class when the quantity is at its
    min/max limit. If the stock has dropped below the quantity already in
    the cart, decrement still works and increment stays disabled.
*/

document.addEventListener('DOMContentLoaded', () => {
    const readInt = (value, fallback) => {
        const number = parseInt(value, 10);
        return Number.isNaN(number) ? fallback : number;
    };

    document.querySelectorAll('[data-quantity-stepper]').forEach(stepper => {
        const input = stepper.querySelector('input[type="number"]');
        const decrementButton = stepper.querySelector('[data-decrement]');
        const incrementButton = stepper.querySelector('[data-increment]');

        if (!input || !decrementButton || !incrementButton) {
            return;
        }

        const min = () => readInt(input.min, 1);
        const max = () => readInt(input.max, Infinity);
        const current = () => readInt(input.value, min());

        const updateButtonState = () => {
            decrementButton.classList.toggle('disabled', current() <= min());
            incrementButton.classList.toggle('disabled', current() >= max());
        };

        decrementButton.addEventListener('click', e => {
            e.preventDefault();
            if (current() > min()) {
                input.value = current() - 1;
                updateButtonState();
            }
        });

        incrementButton.addEventListener('click', e => {
            e.preventDefault();
            if (current() < max()) {
                input.value = current() + 1;
                updateButtonState();
            }
        });

        input.addEventListener('input', updateButtonState);

        updateButtonState();
    });
});
