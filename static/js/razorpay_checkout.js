(function () {
    'use strict';

    function getCookie(name) {
        const value = '; ' + document.cookie;
        const parts = value.split('; ' + name + '=');
        if (parts.length === 2) {
            return decodeURIComponent(parts.pop().split(';').shift());
        }
        return '';
    }

    function getCsrfToken(container) {
        const cookieToken = getCookie('csrftoken');
        if (cookieToken) return cookieToken;
        const input = (container || document).querySelector('input[name="csrfmiddlewaretoken"]');
        return input ? input.value : '';
    }

    function extractErrorMessage(data, fallback) {
        if (!data) return fallback;
        if (typeof data.detail === 'string' && data.detail) return data.detail;
        if (typeof data.error === 'string' && data.error) return data.error;
        if (Array.isArray(data.errors) && data.errors.length) return data.errors.join(' ');
        if (typeof data === 'object') {
            const firstKey = Object.keys(data)[0];
            if (firstKey) {
                const val = data[firstKey];
                if (Array.isArray(val) && val.length) return String(val[0]);
                if (typeof val === 'string') return val;
            }
        }
        return fallback;
    }

    async function postJson(url, payload, csrfToken) {
        const resp = await fetch(url, {
            method: 'POST',
            credentials: 'same-origin',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': csrfToken,
                'X-Requested-With': 'XMLHttpRequest',
            },
            body: JSON.stringify(payload || {}),
        });
        let data = {};
        try {
            data = await resp.json();
        } catch (e) {
            data = {};
        }
        return { ok: resp.ok, status: resp.status, data: data };
    }

    function showBanner(box, type, message, actionUrl, actionLabel) {
        if (!box) return;
        box.className = 'alert alert-' + type + ' small mb-3';
        box.innerHTML = '';

        const textWrap = document.createElement('div');
        textWrap.className = 'd-flex flex-wrap align-items-center justify-content-between gap-2';

        const msgSpan = document.createElement('span');
        msgSpan.textContent = message;
        textWrap.appendChild(msgSpan);

        if (actionUrl && actionLabel) {
            const link = document.createElement('a');
            link.href = actionUrl;
            link.className = 'btn btn-sm btn-outline-dark flex-shrink-0';
            link.textContent = actionLabel;
            textWrap.appendChild(link);
        }

        box.appendChild(textWrap);
        box.classList.remove('d-none');
        box.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }

    function setButtonLoading(btn, isLoading, loadingText) {
        if (!btn) return;
        if (isLoading) {
            btn.dataset.originalHtml = btn.innerHTML;
            btn.disabled = true;
            btn.innerHTML =
                '<span class="spinner-border spinner-border-sm me-2" role="status" aria-hidden="true"></span>' +
                loadingText;
        } else {
            btn.disabled = false;
            if (btn.dataset.originalHtml) {
                btn.innerHTML = btn.dataset.originalHtml;
            }
        }
    }

    async function launchRazorpayModal(opts) {
        const orderId = opts.orderId;
        const csrfToken = opts.csrfToken;
        const createUrl = opts.createUrlTemplate.replace('/0/', '/' + orderId + '/');
        const verifyUrl = opts.verifyUrl;
        const failureUrl = opts.failureUrl;
        const orderDetailUrl = opts.orderDetailTemplate.replace('/0/', '/' + orderId + '/');
        const statusBox = opts.statusBox;
        const button = opts.button;

        const createRes = await postJson(createUrl, {}, csrfToken);
        if (!createRes.ok) {
            const errMsg = extractErrorMessage(
                createRes.data,
                'Unable to initiate Razorpay payment. You can retry from your order page.'
            );
            showBanner(statusBox, 'danger', errMsg, orderDetailUrl, 'View Order & Retry');
            setButtonLoading(button, false);
            return;
        }

        if (typeof window.Razorpay !== 'function') {
            showBanner(
                statusBox,
                'warning',
                'Razorpay checkout script could not load. Your order #' + orderId + ' was created — retry payment from your order page.',
                orderDetailUrl,
                'Open Order #' + orderId
            );
            setButtonLoading(button, false);
            return;
        }

        const rzpData = createRes.data;
        let outcomeHandled = false;

        async function recordFailure(paymentId, reason) {
            if (outcomeHandled) return;
            outcomeHandled = true;
            await postJson(
                failureUrl,
                {
                    razorpay_order_id: rzpData.razorpay_order_id,
                    razorpay_payment_id: paymentId || '',
                    reason: reason || 'Payment cancelled or failed.',
                },
                csrfToken
            );
            showBanner(
                statusBox,
                'warning',
                reason + ' Your order #' + orderId + ' is saved as Pending — you can retry payment anytime.',
                orderDetailUrl,
                'Retry Payment on Order #' + orderId
            );
            setButtonLoading(button, false);
        }

        const rzpOptions = {
            key: rzpData.key_id,
            amount: rzpData.amount,
            currency: rzpData.currency || 'INR',
            name: 'ECM Store',
            description: 'Order #' + orderId,
            order_id: rzpData.razorpay_order_id,
            prefill: rzpData.prefill || {},
            theme: { color: '#07131F' },
            handler: async function (response) {
                if (outcomeHandled) return;
                outcomeHandled = true;
                setButtonLoading(button, true, 'Verifying payment...');

                const verifyRes = await postJson(
                    verifyUrl,
                    {
                        razorpay_order_id: response.razorpay_order_id,
                        razorpay_payment_id: response.razorpay_payment_id,
                        razorpay_signature: response.razorpay_signature,
                    },
                    csrfToken
                );

                if (verifyRes.ok) {
                    window.location.href = orderDetailUrl + '?paid=1';
                } else {
                    const errMsg = extractErrorMessage(
                        verifyRes.data,
                        'Payment verification failed. Please review your order status.'
                    );
                    showBanner(statusBox, 'danger', errMsg, orderDetailUrl, 'View Order #' + orderId);
                    setButtonLoading(button, false);
                }
            },
            modal: {
                ondismiss: function () {
                    recordFailure('', 'Payment checkout was closed before completion.');
                },
            },
        };

        const rzp = new window.Razorpay(rzpOptions);
        rzp.on('payment.failed', function (failureResp) {
            const err = (failureResp && failureResp.error) || {};
            const meta = err.metadata || {};
            const desc = err.description || err.reason || 'Payment failed at gateway.';
            recordFailure(meta.payment_id || '', desc);
        });
        rzp.open();
    }

    function initCheckoutForm() {
        const form = document.querySelector('[data-checkout-form]');
        if (!form) return;

        const submitBtn = form.querySelector('[data-checkout-submit]');
        const statusBox = document.querySelector('[data-checkout-status]');

        function syncSubmitLabel() {
            const selectedMethod = form.querySelector('input[name="payment_method"]:checked');
            if (!submitBtn || !selectedMethod) return;
            if (selectedMethod.value === 'RAZORPAY') {
                submitBtn.innerHTML = '<i class="bi bi-shield-check me-1"></i>Pay Securely with Razorpay';
            } else {
                submitBtn.innerHTML = '<i class="bi bi-bag-check me-1"></i>Place COD Order';
            }
        }

        form.querySelectorAll('input[name="payment_method"]').forEach(function (radio) {
            radio.addEventListener('change', syncSubmitLabel);
        });
        syncSubmitLabel();

        form.addEventListener('submit', async function (e) {
            const selectedMethod = form.querySelector('input[name="payment_method"]:checked');
            const selectedAddress = form.querySelector('input[name="address_id"]:checked');

            if (!selectedAddress) {
                e.preventDefault();
                showBanner(statusBox, 'warning', 'Please select or add a shipping address before continuing.');
                return;
            }

            if (!selectedMethod || selectedMethod.value !== 'RAZORPAY') {
                // COD submits via standard Django POST form
                setButtonLoading(submitBtn, true, 'Placing order...');
                return;
            }

            e.preventDefault();
            if (statusBox) statusBox.classList.add('d-none');

            const csrfToken = getCsrfToken(form);
            setButtonLoading(submitBtn, true, 'Creating order...');

            try {
                const orderRes = await postJson(
                    form.dataset.createOrderApi,
                    {
                        address_id: parseInt(selectedAddress.value, 10),
                        payment_method: 'RAZORPAY',
                    },
                    csrfToken
                );

                if (!orderRes.ok) {
                    const errMsg = extractErrorMessage(
                        orderRes.data,
                        'Could not create your order. Please verify your cart and try again.'
                    );
                    showBanner(statusBox, 'danger', errMsg);
                    setButtonLoading(submitBtn, false);
                    return;
                }

                const orderId = orderRes.data.order_id;
                setButtonLoading(submitBtn, true, 'Opening Razorpay...');

                await launchRazorpayModal({
                    orderId: orderId,
                    csrfToken: csrfToken,
                    createUrlTemplate: form.dataset.rzpCreateTemplate,
                    verifyUrl: form.dataset.rzpVerifyUrl,
                    failureUrl: form.dataset.rzpFailureUrl,
                    orderDetailTemplate: form.dataset.orderDetailTemplate,
                    statusBox: statusBox,
                    button: submitBtn,
                });
            } catch (err) {
                showBanner(
                    statusBox,
                    'danger',
                    'A network error occurred while starting checkout. Please try again.'
                );
                setButtonLoading(submitBtn, false);
            }
        });
    }

    function initRetryButtons() {
        document.querySelectorAll('[data-razorpay-retry]').forEach(function (btn) {
            btn.addEventListener('click', async function () {
                const statusBox = document.querySelector('[data-razorpay-retry-status]');
                if (statusBox) statusBox.classList.add('d-none');

                const orderId = parseInt(btn.dataset.orderId, 10);
                const csrfToken = getCsrfToken(document);
                setButtonLoading(btn, true, 'Opening Razorpay...');

                try {
                    await launchRazorpayModal({
                        orderId: orderId,
                        csrfToken: csrfToken,
                        createUrlTemplate: btn.dataset.rzpCreateTemplate,
                        verifyUrl: btn.dataset.rzpVerifyUrl,
                        failureUrl: btn.dataset.rzpFailureUrl,
                        orderDetailTemplate: btn.dataset.orderDetailTemplate,
                        statusBox: statusBox,
                        button: btn,
                    });
                } catch (err) {
                    showBanner(
                        statusBox,
                        'danger',
                        'A network error occurred while starting Razorpay. Please try again.'
                    );
                    setButtonLoading(btn, false);
                }
            });
        });
    }

    document.addEventListener('DOMContentLoaded', function () {
        initCheckoutForm();
        initRetryButtons();
    });
})();
