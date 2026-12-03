/*
    Core logic/payment flow for this comes from here:
    https://stripe.com/docs/payments/accept-a-payment

    CSS from here: 
    https://stripe.com/docs/stripe-js
*/

/* jshint esversion: 11, jquery: true */

// json_script output is JSON, so parse it (handles any escaped characters).
const stripePublicKey = JSON.parse(document.getElementById('id_stripe_public_key').textContent);
const clientSecret = JSON.parse(document.getElementById('id_client_secret').textContent);
const stripe = Stripe(stripePublicKey);
const elements = stripe.elements();


const style = {
    base: {
        color: '#000',
        fontFamily: '"Helvetica Neue", Helvetica, sans-serif',
        fontSmoothing: 'antialiased',
        fontSize: '16px',
        '::placeholder': {
            color: '#aab7c4'
        }
    },
    invalid: {
        color: '#dc3545',
        iconColor: '#dc3545'
    }
};

const card = elements.create('card', {style: style});
card.mount('#card-element');

const errorDiv = document.getElementById('card-errors');

/*
    Stripe's messages say what went wrong ("Your card has been declined.")
    but not what happens next, so add one plain sentence telling the
    shopper they haven't been paid and what to try. Codes are listed at
    https://docs.stripe.com/declines/codes and
    https://docs.stripe.com/error-codes
*/
const NOT_CHARGED = 'You have not been charged.';
const DECLINE_HINTS = {
    insufficient_funds: 'Please use a different card, or contact your bank.',
    lost_card: 'Please use a different card.',
    stolen_card: 'Please use a different card.',
};
const ERROR_HINTS = {
    expired_card: 'Please check the expiry date, or use a different card.',
    incorrect_cvc: 'Please check the 3-digit security code on the back of your card.',
    invalid_cvc: 'Please check the 3-digit security code on the back of your card.',
    incorrect_number: 'Please check the card number.',
    invalid_number: 'Please check the card number.',
    processing_error: 'Something went wrong on our side. Please try again in a moment.',
    payment_intent_authentication_failure:
        "We couldn't confirm the payment with your bank. Please try again, or use a different card.",
};
const DEFAULT_HINT =
    'Please check your card details and try again, use a different card, ' +
    'or contact your bank for more information.';

function paymentHint(error) {
    const hint = DECLINE_HINTS[error.decline_code] || ERROR_HINTS[error.code] || DEFAULT_HINT;
    return `${NOT_CHARGED} ${hint}`;
}

/*
    Show an error under the card field. Built with textContent rather than
    HTML so nothing in a message can be treated as markup. #card-errors
    already has role="alert", so screen readers announce it.
*/
function showCardError(message, hint) {
    const icon = document.createElement('i');
    icon.className = 'fas fa-times me-1';
    icon.setAttribute('aria-hidden', 'true');
    const text = document.createElement('span');
    text.textContent = message;
    const line = document.createElement('p');
    line.className = 'mb-1 fw-bold';
    line.append(icon, text);
    errorDiv.replaceChildren(line);
    if (hint) {
        const help = document.createElement('p');
        help.className = 'mb-0';
        help.textContent = hint;
        errorDiv.append(help);
    }
}

// Handle realtime validation errors on the card element
card.addEventListener('change', function(e) {
    if (e.error) {
        showCardError(e.error.message);
    } else {
        errorDiv.replaceChildren();
    }
});

// Handle form submit
const form = document.getElementById('payment-form');

form.addEventListener('submit', function(e) {
    e.preventDefault();
    card.update({ 'disabled': true });
    $('#submit-button').attr('disabled', true);
    $('#payment-form').fadeToggle(100);
    $('#loading-overlay').fadeToggle(100);

    // .is(':checked') reads the box's current state (.attr('checked') only
    // read the initial HTML, so unticking it was ignored). Sent as the
    // string "true"/"false"; the server only treats "true" as yes.
    const saveInfo = $('#id-save-info').is(':checked') ? 'true' : 'false';
    const csrfToken = $('input[name="csrfmiddlewaretoken"]').val();
    const postData = {
        'csrfmiddlewaretoken': csrfToken,
        'client_secret': clientSecret,
        'save_info': saveInfo,
    };
    const url = form.dataset.cacheUrl;

    $.post(url, postData).done(function() {
        stripe.confirmCardPayment(clientSecret, {
            payment_method: {
                card: card,
                billing_details: {
                    name: $.trim(form.full_name.value),
                    phone: $.trim(form.phone_number.value),
                    email: $.trim(form.email.value),
                    address:{
                        line1: $.trim(form.street_address1.value),
                        line2: $.trim(form.street_address2.value),
                        city: $.trim(form.town_or_city.value),
                        state: $.trim(form.county.value),
                    }
                }
            },
            shipping: {
                name: $.trim(form.full_name.value),
                phone: $.trim(form.phone_number.value),
                address:{
                    line1: $.trim(form.street_address1.value),
                    line2: $.trim(form.street_address2.value),
                    city: $.trim(form.town_or_city.value),
                    state: $.trim(form.county.value),
                    postal_code: $.trim(form.postcode.value),
                }
            }
        }).then(function(result) {
            if (result.error) {
                showCardError(result.error.message, paymentHint(result.error));
                $('#payment-form').fadeToggle(100);
                $('#loading-overlay').fadeToggle(100);
                card.update({ 'disabled': false });
                $('#submit-button').attr('disabled', false);
                errorDiv.scrollIntoView({ behavior: 'smooth', block: 'center' });
            } else {
                // Let the server check the payment's status with Stripe and
                // decide (it only creates the order if it succeeded), rather
                // than leaving the spinner up for any other status.
                form.submit();
            }
        });
    }).fail(function() {
        // just reload the page, the error will be in django messages
        location.reload();
    });
});