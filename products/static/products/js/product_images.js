(function () {
    'use strict';

    const ALLOWED_EXTENSIONS = new Set(['.jpg', '.jpeg', '.png', '.webp']);

    function getExtension(filename) {
        const idx = filename.lastIndexOf('.');
        return idx >= 0 ? filename.slice(idx).toLowerCase() : '';
    }

    function formatBytes(bytes) {
        if (!bytes) return '0 B';
        if (bytes < 1024) return bytes + ' B';
        if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
        return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
    }

    function initImageUploader(container) {
        const minImages = parseInt(container.dataset.minImages || '2', 10);
        const maxImages = parseInt(container.dataset.maxImages || '10', 10);
        const form = container.closest('form');
        const fileInput = container.querySelector('[data-image-input]');
        const dropzone = container.querySelector('[data-image-dropzone]');
        const newGrid = container.querySelector('[data-new-image-grid]');
        const existingGrid = container.querySelector('[data-existing-image-grid]');
        const counterBadge = container.querySelector('[data-image-counter]');
        const clientAlert = container.querySelector('[data-image-client-alert]');

        if (!fileInput || !newGrid) {
            return;
        }

        let selectedFiles = [];
        let previewUrls = [];

        function showAlert(message) {
            if (!clientAlert) return;
            if (!message) {
                clientAlert.classList.add('d-none');
                clientAlert.textContent = '';
                return;
            }
            clientAlert.textContent = message;
            clientAlert.classList.remove('d-none');
        }

        function getExistingCards() {
            if (!existingGrid) return [];
            return Array.from(existingGrid.querySelectorAll('[data-existing-card]'));
        }

        function getActiveExistingCards() {
            return getExistingCards().filter(function (card) {
                const checkbox = card.querySelector('[data-delete-checkbox]');
                return !(checkbox && checkbox.checked);
            });
        }

        function syncInputFiles() {
            if (typeof DataTransfer === 'undefined') return;
            const dt = new DataTransfer();
            selectedFiles.forEach(function (file) {
                dt.items.add(file);
            });
            fileInput.files = dt.files;
        }

        function getSelectedPrimaryValue() {
            const checked = container.querySelector('input[name="primary_image"]:checked:not(:disabled)');
            return checked ? checked.value : '';
        }

        function ensureValidPrimarySelection() {
            const checked = container.querySelector('input[name="primary_image"]:checked:not(:disabled)');
            if (checked) {
                updatePrimaryCardHighlights(checked.value);
                return;
            }
            const firstEnabled = container.querySelector('input[name="primary_image"]:not(:disabled)');
            if (firstEnabled) {
                firstEnabled.checked = true;
                updatePrimaryCardHighlights(firstEnabled.value);
            } else {
                updatePrimaryCardHighlights('');
            }
        }

        function updatePrimaryCardHighlights(primaryVal) {
            container.querySelectorAll('.product-image-card').forEach(function (card) {
                const radio = card.querySelector('input[name="primary_image"]');
                const badge = card.querySelector('[data-primary-badge]');
                const isPrimary = Boolean(radio && !radio.disabled && radio.value === primaryVal);
                card.classList.toggle('is-primary', isPrimary);
                if (badge) {
                    badge.classList.toggle('d-none', !isPrimary);
                }
            });
        }

        function updateCounter() {
            const total = getActiveExistingCards().length + selectedFiles.length;
            if (counterBadge) {
                counterBadge.textContent = total + ' / ' + maxImages + ' images (min ' + minImages + ')';
                counterBadge.classList.remove('text-bg-success', 'text-bg-danger', 'text-bg-warning');
                if (total >= minImages && total <= maxImages) {
                    counterBadge.classList.add('text-bg-success');
                } else {
                    counterBadge.classList.add('text-bg-danger');
                }
            }
            return total;
        }

        function renderNewPreviews(preferredPrimaryVal) {
            previewUrls.forEach(function (url) {
                URL.revokeObjectURL(url);
            });
            previewUrls = [];
            newGrid.innerHTML = '';

            if (selectedFiles.length === 0) {
                newGrid.classList.add('d-none');
            } else {
                newGrid.classList.remove('d-none');
            }

            selectedFiles.forEach(function (file, index) {
                const objectUrl = URL.createObjectURL(file);
                previewUrls.push(objectUrl);

                const value = 'new:' + index;
                const card = document.createElement('div');
                card.className = 'product-image-card';

                const media = document.createElement('div');
                media.className = 'product-image-card-media';

                const img = document.createElement('img');
                img.src = objectUrl;
                img.alt = file.name;

                const primaryBadge = document.createElement('span');
                primaryBadge.className = 'product-primary-pill d-none';
                primaryBadge.setAttribute('data-primary-badge', '');
                primaryBadge.textContent = 'Primary';

                media.appendChild(img);
                media.appendChild(primaryBadge);

                const body = document.createElement('div');
                body.className = 'product-image-card-body';

                const filenameEl = document.createElement('div');
                filenameEl.className = 'product-image-filename';
                filenameEl.title = file.name;
                filenameEl.textContent = file.name + ' (' + formatBytes(file.size) + ')';

                const controls = document.createElement('div');
                controls.className = 'd-flex align-items-center justify-content-between gap-1';

                const radioLabel = document.createElement('label');
                radioLabel.className = 'form-check form-check-inline m-0 d-flex align-items-center gap-1 small';

                const radio = document.createElement('input');
                radio.type = 'radio';
                radio.name = 'primary_image';
                radio.value = value;
                radio.className = 'form-check-input m-0';
                if (preferredPrimaryVal === value) {
                    radio.checked = true;
                }
                radio.addEventListener('change', function () {
                    updatePrimaryCardHighlights(radio.value);
                });

                const radioText = document.createElement('span');
                radioText.textContent = 'Primary';
                radioLabel.appendChild(radio);
                radioLabel.appendChild(radioText);

                const removeBtn = document.createElement('button');
                removeBtn.type = 'button';
                removeBtn.className = 'btn btn-outline-danger btn-sm py-0 px-1';
                removeBtn.setAttribute('aria-label', 'Remove ' + file.name);
                removeBtn.innerHTML = '<i class="bi bi-x-lg"></i>';
                removeBtn.addEventListener('click', function () {
                    const currentPrimary = getSelectedPrimaryValue();
                    let nextPrimary = currentPrimary;
                    if (currentPrimary === value) {
                        nextPrimary = '';
                    } else if (currentPrimary.startsWith('new:')) {
                        const oldIdx = parseInt(currentPrimary.split(':')[1], 10);
                        if (oldIdx > index) {
                            nextPrimary = 'new:' + (oldIdx - 1);
                        }
                    }
                    selectedFiles.splice(index, 1);
                    syncInputFiles();
                    renderNewPreviews(nextPrimary);
                    showAlert('');
                });

                controls.appendChild(radioLabel);
                controls.appendChild(removeBtn);

                body.appendChild(filenameEl);
                body.appendChild(controls);

                card.appendChild(media);
                card.appendChild(body);
                newGrid.appendChild(card);
            });

            ensureValidPrimarySelection();
            updateCounter();
        }

        function addFiles(fileList) {
            const incoming = Array.from(fileList || []);
            if (!incoming.length) return;

            const currentPrimary = getSelectedPrimaryValue();
            const rejectedNames = [];
            let limitExceeded = false;

            incoming.forEach(function (file) {
                const ext = getExtension(file.name);
                if (!ALLOWED_EXTENSIONS.has(ext)) {
                    rejectedNames.push(file.name);
                    return;
                }
                const currentTotal = getActiveExistingCards().length + selectedFiles.length;
                if (currentTotal >= maxImages) {
                    limitExceeded = true;
                    return;
                }
                selectedFiles.push(file);
            });

            const messages = [];
            if (rejectedNames.length) {
                messages.push(
                    'Skipped unsupported file(s): ' + rejectedNames.join(', ') + '. Only JPG, JPEG, PNG, and WEBP are allowed.'
                );
            }
            if (limitExceeded) {
                messages.push('Maximum ' + maxImages + ' images allowed per product.');
            }
            showAlert(messages.join(' '));

            syncInputFiles();
            renderNewPreviews(currentPrimary);
        }

        fileInput.addEventListener('change', function () {
            addFiles(fileInput.files);
        });

        if (dropzone) {
            dropzone.addEventListener('click', function (e) {
                if (e.target !== fileInput) {
                    fileInput.click();
                }
            });
            dropzone.addEventListener('dragover', function (e) {
                e.preventDefault();
                dropzone.classList.add('is-dragover');
            });
            dropzone.addEventListener('dragleave', function () {
                dropzone.classList.remove('is-dragover');
            });
            dropzone.addEventListener('drop', function (e) {
                e.preventDefault();
                dropzone.classList.remove('is-dragover');
                if (e.dataTransfer && e.dataTransfer.files) {
                    addFiles(e.dataTransfer.files);
                }
            });
        }

        // Bind existing image card controls (Edit page)
        getExistingCards().forEach(function (card) {
            const radio = card.querySelector('input[name="primary_image"]');
            const deleteCheckbox = card.querySelector('[data-delete-checkbox]');
            const deleteBtn = card.querySelector('[data-delete-toggle-btn]');

            if (radio) {
                radio.addEventListener('change', function () {
                    updatePrimaryCardHighlights(radio.value);
                });
            }

            function syncDeleteState() {
                const isDeleted = Boolean(deleteCheckbox && deleteCheckbox.checked);
                card.classList.toggle('is-marked-delete', isDeleted);
                if (radio) {
                    radio.disabled = isDeleted;
                    if (isDeleted && radio.checked) {
                        radio.checked = false;
                    }
                }
                if (deleteBtn) {
                    if (isDeleted) {
                        deleteBtn.classList.remove('btn-outline-danger');
                        deleteBtn.classList.add('btn-secondary');
                        deleteBtn.innerHTML = '<i class="bi bi-arrow-counterclockwise"></i> Undo';
                    } else {
                        deleteBtn.classList.remove('btn-secondary');
                        deleteBtn.classList.add('btn-outline-danger');
                        deleteBtn.innerHTML = '<i class="bi bi-trash"></i> Remove';
                    }
                }
                ensureValidPrimarySelection();
                updateCounter();
            }

            if (deleteBtn && deleteCheckbox) {
                deleteBtn.addEventListener('click', function () {
                    deleteCheckbox.checked = !deleteCheckbox.checked;
                    syncDeleteState();
                    showAlert('');
                });
            }
        });

        if (form) {
            form.addEventListener('submit', function (e) {
                const total = updateCounter();
                if (total < minImages) {
                    e.preventDefault();
                    showAlert('Please ensure the product has at least ' + minImages + ' images before saving.');
                } else if (total > maxImages) {
                    e.preventDefault();
                    showAlert('A product can have at most ' + maxImages + ' images.');
                }
            });
        }

        ensureValidPrimarySelection();
        updateCounter();
    }

    function initDetailGallery() {
        const stageImg = document.querySelector('[data-gallery-stage-img]');
        const stageBadge = document.querySelector('[data-gallery-stage-primary]');
        const thumbButtons = document.querySelectorAll('[data-gallery-thumb]');

        if (!stageImg || !thumbButtons.length) return;

        thumbButtons.forEach(function (btn) {
            btn.addEventListener('click', function () {
                const src = btn.dataset.imageUrl;
                const isPrimary = btn.dataset.isPrimary === 'true';
                if (src) {
                    stageImg.src = src;
                }
                if (stageBadge) {
                    stageBadge.classList.toggle('d-none', !isPrimary);
                }
                thumbButtons.forEach(function (other) {
                    other.classList.remove('active');
                });
                btn.classList.add('active');
            });
        });
    }

    document.addEventListener('DOMContentLoaded', function () {
        document.querySelectorAll('[data-product-image-manager]').forEach(initImageUploader);
        initDetailGallery();
    });
})();
