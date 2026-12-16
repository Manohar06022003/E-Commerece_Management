(function () {
    'use strict';

    /* ===========================
       Quantity Stepper Controls
       =========================== */
    function initQuantitySteppers() {
        document.querySelectorAll('[data-qty-stepper]').forEach(function (stepper) {
            const input = stepper.querySelector('[data-qty-input]');
            const decBtn = stepper.querySelector('[data-qty-dec]');
            const incBtn = stepper.querySelector('[data-qty-inc]');
            if (!input || !decBtn || !incBtn) return;

            const minVal = parseInt(input.getAttribute('min') || '1', 10);
            const maxVal = parseInt(input.getAttribute('max') || '10', 10);

            function clamp(val) {
                if (Number.isNaN(val)) return minVal;
                return Math.max(minVal, Math.min(maxVal, val));
            }

            function sync() {
                const current = clamp(parseInt(input.value, 10));
                input.value = String(current);
                decBtn.disabled = input.disabled || current <= minVal;
                incBtn.disabled = input.disabled || current >= maxVal;
            }

            decBtn.addEventListener('click', function () {
                input.value = String(clamp(parseInt(input.value, 10) - 1));
                sync();
            });

            incBtn.addEventListener('click', function () {
                input.value = String(clamp(parseInt(input.value, 10) + 1));
                sync();
            });

            input.addEventListener('change', sync);
            sync();
        });
    }

    /* ===========================
       Live Search Suggestions
       =========================== */
    function initSearchSuggest() {
        document.querySelectorAll('[data-search-suggest]').forEach(function (wrapper) {
            const input = wrapper.querySelector('[data-search-input]');
            const menu = wrapper.querySelector('[data-search-menu]');
            const endpoint = wrapper.dataset.suggestUrl;
            if (!input || !menu || !endpoint) return;

            let debounceTimer = null;
            let controller = null;
            let activeIndex = -1;

            function closeMenu() {
                menu.classList.add('d-none');
                menu.innerHTML = '';
                activeIndex = -1;
                input.setAttribute('aria-expanded', 'false');
            }

            function updateActiveHighlight() {
                const links = menu.querySelectorAll('.search-suggest-item');
                links.forEach(function (el, idx) {
                    el.classList.toggle('is-active', idx === activeIndex);
                });
            }

            function renderSuggestions(results) {
                menu.innerHTML = '';
                activeIndex = -1;

                if (!Array.isArray(results) || results.length === 0) {
                    const empty = document.createElement('div');
                    empty.className = 'search-suggest-empty';
                    empty.textContent = 'No matching products found.';
                    menu.appendChild(empty);
                    menu.classList.remove('d-none');
                    input.setAttribute('aria-expanded', 'true');
                    return;
                }

                results.forEach(function (item) {
                    const link = document.createElement('a');
                    link.href = item.url;
                    link.className = 'search-suggest-item';
                    link.setAttribute('role', 'option');

                    const img = document.createElement('img');
                    img.src = item.image;
                    img.alt = item.name;
                    img.className = 'search-suggest-thumb';
                    img.loading = 'lazy';

                    const textWrap = document.createElement('div');
                    textWrap.className = 'flex-grow-1 min-w-0';

                    const title = document.createElement('div');
                    title.className = 'fw-semibold small text-truncate';
                    title.textContent = item.name;

                    const meta = document.createElement('div');
                    meta.className = 'search-suggest-meta text-truncate';
                    meta.textContent = item.category + ' · ' + item.brand;

                    textWrap.appendChild(title);
                    textWrap.appendChild(meta);

                    const price = document.createElement('span');
                    price.className = 'search-suggest-price';
                    price.textContent = item.price_display;

                    link.appendChild(img);
                    link.appendChild(textWrap);
                    link.appendChild(price);
                    menu.appendChild(link);
                });

                menu.classList.remove('d-none');
                input.setAttribute('aria-expanded', 'true');
            }

            function fetchSuggestions(query) {
                if (controller) {
                    controller.abort();
                }
                controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
                const url = endpoint + '?q=' + encodeURIComponent(query);
                const opts = controller ? { signal: controller.signal } : {};

                fetch(url, opts)
                    .then(function (resp) {
                        if (!resp.ok) throw new Error('Suggest failed');
                        return resp.json();
                    })
                    .then(function (data) {
                        if (input.value.trim() !== query) return;
                        renderSuggestions(data.results || []);
                    })
                    .catch(function (err) {
                        if (err && err.name === 'AbortError') return;
                        closeMenu();
                    });
            }

            input.addEventListener('input', function () {
                const query = input.value.trim();
                clearTimeout(debounceTimer);
                if (query.length < 1) {
                    closeMenu();
                    return;
                }
                debounceTimer = setTimeout(function () {
                    fetchSuggestions(query);
                }, 220);
            });

            input.addEventListener('keydown', function (e) {
                const links = menu.querySelectorAll('.search-suggest-item');
                if (e.key === 'Escape') {
                    closeMenu();
                    return;
                }
                if (menu.classList.contains('d-none') || !links.length) return;

                if (e.key === 'ArrowDown') {
                    e.preventDefault();
                    activeIndex = (activeIndex + 1) % links.length;
                    updateActiveHighlight();
                } else if (e.key === 'ArrowUp') {
                    e.preventDefault();
                    activeIndex = (activeIndex - 1 + links.length) % links.length;
                    updateActiveHighlight();
                } else if (e.key === 'Enter' && activeIndex >= 0 && links[activeIndex]) {
                    e.preventDefault();
                    window.location.href = links[activeIndex].href;
                }
            });

            document.addEventListener('click', function (e) {
                if (!wrapper.contains(e.target)) {
                    closeMenu();
                }
            });
        });
    }

    /* ===========================
       Double-Submit Protection
       =========================== */
    function initSubmitLocks() {
        document.querySelectorAll('form[data-submit-lock]').forEach(function (form) {
            form.addEventListener('submit', function () {
                const btn = form.querySelector('button[type="submit"]');
                if (btn && !btn.disabled) {
                    btn.disabled = true;
                }
            });
        });
    }

    document.addEventListener('DOMContentLoaded', function () {
        initQuantitySteppers();
        initSearchSuggest();
        initSubmitLocks();
    });
})();
