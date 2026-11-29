(function (global) {
    'use strict';

    function setStatus(state, text, mode) {
        const box = document.getElementById('voice-status');
        const label = document.getElementById('voice-status-text');
        const modeEl = document.getElementById('voice-status-mode');
        if (!box) return;
        box.dataset.state = state;
        if (label) label.textContent = text;
        if (modeEl) modeEl.textContent = mode || state;
    }

    function fmtQty(value) {
        const n = Number(value);
        if (Number.isNaN(n)) return '';
        return String(n);
    }

    function initVoiceStock(cfg) {
        const list = document.getElementById('entry-list');
        const countedN = document.getElementById('counted-n');
        const transcriptDisplay = document.getElementById('transcript-display');
        const confirmBox = document.getElementById('confirm-box');
        const micBtn = document.getElementById('mic-btn');
        const micHint = document.getElementById('mic-hint');
        let entries = cfg.entries || [];
        let lastSavedId = entries.length ? entries[0].id : null;
        let mediaRecorder = null;
        let chunks = [];
        let recording = false;
        let pendingItems = [];
        let lastTranscript = '';
        let ignoreClicksUntil = 0;
        let saveTimer = null;
        let savingBatch = false;

        function renderEntries() {
            if (countedN) countedN.textContent = String(entries.length);
            if (!list) return;
            if (!entries.length) {
                list.innerHTML = '<li class="muted">No items counted yet.</li>';
                return;
            }
            list.innerHTML = entries.map(function (row) {
                const method = row.input_method === 'voice' ? 'Voice' : 'Manual';
                const undo = cfg.locked ? '' : (
                    '<div class="btn-row justify-content-end">' +
                    '<button type="button" class="btn btn-sm btn-outline-dark" data-edit="' + row.id + '">Edit qty</button>' +
                    '<button type="button" class="btn btn-sm btn-outline-danger" data-del="' + row.id + '">Remove</button>' +
                    '</div>'
                );
                return '<li>' +
                    '<div><strong>' + escapeHtml(row.name) + '</strong> — ' + fmtQty(row.quantity) + ' ' + escapeHtml(row.unit) +
                    '<div class="meta">' + method + (row.transcription ? ' · “' + escapeHtml(row.transcription) + '”' : '') + '</div></div>' +
                    undo + '</li>';
            }).join('');
        }

        function escapeHtml(value) {
            return String(value || '').replace(/[&<>"']/g, function (ch) {
                return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch];
            });
        }

        async function refreshEntries() {
            const res = await fetch(cfg.entriesUrl);
            const data = await res.json();
            if (data.success) {
                entries = data.entries || [];
                renderEntries();
            }
        }

        async function saveItem(item, duplicateAction) {
            const body = {
                product_id: item.matched_product_id || item.product_id,
                quantity: item.quantity,
                unit: item.unit || null,
                input_method: item.input_method || 'voice',
                transcription: lastTranscript || item.product_name || '',
                duplicate_action: duplicateAction || (pendingItems.length > 1 ? 'add' : null)
            };
            const res = await fetch(cfg.entriesUrl, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(body)
            });
            const data = await res.json();
            if (data.duplicate) {
                const choice = window.confirm(
                    data.message + '\n\nOK = add to the existing count. Cancel = replace it.'
                );
                return saveItem(item, choice ? 'add' : 'replace');
            }
            if (!data.success) {
                throw new Error(data.message || 'Could not save');
            }
            entries = data.entries || entries;
            if (data.entry) lastSavedId = data.entry.id;
            renderEntries();
            return data;
        }

        function itemReady(item) {
            const qty = Number(item && item.quantity);
            return !!(item && item.chosen && (item.matched_product_id || item.product_id) && !Number.isNaN(qty));
        }

        function lineCandidates(item) {
            if (item.candidates && item.candidates.length) return item.candidates;
            if (item.matched_product_id) {
                return [{ id: item.matched_product_id, name: item.matched_product_name || item.product_name || '' }];
            }
            return [];
        }

        function autoSelectUniques(items) {
            items.forEach(function (item) {
                const candidates = lineCandidates(item);
                if (candidates.length === 1) {
                    item.chosen = true;
                    item.matched_product_id = Number(candidates[0].id);
                    item.product_id = Number(candidates[0].id);
                    item.matched_product_name = candidates[0].name;
                }
            });
            return items;
        }

        function showConfirm(items, message) {
            if (items) pendingItems = items;
            confirmBox.classList.remove('d-none');
            const readyN = pendingItems.filter(itemReady).length;
            const blocks = pendingItems.map(function (item, idx) {
                const qty = fmtQty(item.quantity);
                const unit = item.unit || '';
                const candidates = lineCandidates(item);
                const chosenId = item.matched_product_id || item.product_id || '';
                let choices;
                if (!candidates.length) {
                    choices = '<div class="small muted">No catalogue match for “' +
                        escapeHtml(item.product_name || '') + '”.</div>';
                } else {
                    choices = candidates.map(function (c) {
                        const on = item.chosen && String(c.id) === String(chosenId);
                        return '<label class="candidate-btn' + (on ? ' selected' : '') + '">' +
                            '<input type="checkbox" data-line="' + idx + '" value="' + c.id +
                            '" data-name="' + escapeHtml(c.name) + '"' + (on ? ' checked' : '') + '> ' +
                            escapeHtml(c.name) + '</label>';
                    }).join('');
                }
                return '<fieldset class="mb-3 pb-2 confirm-line" data-line="' + idx + '">' +
                    '<legend class="mb-1">' + (idx + 1) + '. ' + escapeHtml(item.product_name || 'Unknown') + '</legend>' +
                    '<div class="d-flex align-items-center gap-2 mb-2">' +
                    '<label class="small mb-0">Qty</label>' +
                    '<input type="number" class="form-control form-control-sm" data-qty="' + idx +
                    '" step="any" min="0" value="' + escapeHtml(qty) + '" style="max-width:7rem;border-radius:0;">' +
                    '<span class="small muted">' + escapeHtml(unit) + '</span></div>' +
                    choices + '</fieldset>';
            }).join('');
            confirmBox.innerHTML =
                '<div class="confirm-toolbar mb-2">' +
                '<button type="button" class="btn btn-outline-dark btn-sm" id="confirm-cancel">Cancel</button>' +
                '<button type="button" class="btn btn-dark btn-sm" id="confirm-save-all"' +
                (readyN ? '' : ' disabled') + '>' +
                'Save selected (' + readyN + ')</button>' +
                '</div>' +
                '<div class="mb-2">' + escapeHtml(message || 'Tick each product, check the quantity, then save.') +
                ' <span class="small muted" data-ready-count>' + readyN + ' of ' + pendingItems.length + ' selected</span></div>' +
                blocks;
        }

        function hideConfirm() {
            if (saveTimer) {
                clearTimeout(saveTimer);
                saveTimer = null;
            }
            pendingItems = [];
            savingBatch = false;
            confirmBox.classList.add('d-none');
            confirmBox.innerHTML = '';
        }

        function refreshConfirmFooter() {
            const readyN = pendingItems.filter(itemReady).length;
            const summary = confirmBox.querySelector('[data-ready-count]');
            const allBtn = document.getElementById('confirm-save-all');
            if (summary) summary.textContent = readyN + ' of ' + pendingItems.length + ' selected';
            if (allBtn) {
                allBtn.disabled = readyN === 0;
                allBtn.textContent = 'Save selected (' + readyN + ')';
            }
        }

        async function saveAllReady() {
            if (savingBatch) return;
            const batch = pendingItems.filter(itemReady);
            if (!batch.length) return;
            savingBatch = true;
            setStatus('processing', 'Saving ' + batch.length + ' counts…', 'Saving');
            try {
                for (let i = 0; i < batch.length; i += 1) {
                    await saveItem(batch[i], 'add');
                }
                hideConfirm();
                setStatus('saved', 'Saved ' + batch.length + ' counts.', 'Saved');
            } catch (err) {
                savingBatch = false;
                setStatus('error', err.message, 'Error');
            }
        }

        function assignProduct(idx, id, name, checked) {
            const item = pendingItems[idx];
            if (!item || savingBatch) return;
            const row = confirmBox.querySelector('[data-line="' + idx + '"]');
            if (!checked) {
                item.chosen = false;
                if (row) {
                    row.querySelectorAll('.candidate-btn').forEach(function (label) {
                        const input = label.querySelector('input');
                        if (input && String(input.value) === String(id)) {
                            label.classList.remove('selected');
                            input.checked = false;
                        }
                    });
                }
                refreshConfirmFooter();
                setStatus('confirm', 'Tick the products you want to save.', 'Confirmation');
                return;
            }
            item.matched_product_id = Number(id);
            item.product_id = Number(id);
            item.matched_product_name = name || '';
            item.match_status = 'matched';
            item.chosen = true;
            if (row) {
                row.querySelectorAll('.candidate-btn').forEach(function (label) {
                    const input = label.querySelector('input');
                    const on = input && String(input.value) === String(id);
                    label.classList.toggle('selected', !!on);
                    if (input) input.checked = !!on;
                });
            }
            refreshConfirmFooter();
            const readyN = pendingItems.filter(itemReady).length;
            setStatus('confirm', readyN + ' selected. Tick the others, then Save selected.', 'Confirmation');
        }

        async function handleParsed(data) {
            lastTranscript = data.transcript || lastTranscript;
            if (transcriptDisplay) transcriptDisplay.textContent = lastTranscript || '—';
            if (!data.success) {
                setStatus('error', data.message || 'Voice failed. Enter the count manually.', 'Error');
                return;
            }
            const items = data.items || [];
            if (!items.length) {
                setStatus('confirm', data.message || 'Could not understand that count.', 'Confirmation');
                return;
            }
            items.forEach(function (item) {
                if (item.match_status === 'matched' && item.matched_product_id) {
                    item.product_id = item.matched_product_id;
                    item.chosen = true;
                } else {
                    item.chosen = false;
                    item.matched_product_id = null;
                    item.product_id = null;
                }
            });
            autoSelectUniques(items);
            if (items.length === 1 && items.every(itemReady)) {
                pendingItems = items.slice();
                await saveAllReady();
                return;
            }
            setStatus('confirm', 'Tick each product and save.', 'Confirmation');
            showConfirm(items, items.length > 1
                ? ('Heard ' + items.length + ' products. Tick each one (quantities stay with that line), then Save selected.')
                : 'Confirm the product, then save.');
        }

        async function parsePayload(formData) {
            setStatus('processing', 'Transcribing and matching products…', 'Processing');
            const res = await fetch(cfg.parseUrl, { method: 'POST', body: formData });
            const data = await res.json();
            await handleParsed(data);
        }

        async function startRecording() {
            if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
                setStatus('error', 'This browser cannot record audio. Type the count instead.', 'Unsupported');
                return;
            }
            try {
                const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
                chunks = [];
                mediaRecorder = new MediaRecorder(stream);
                mediaRecorder.ondataavailable = function (ev) {
                    if (ev.data && ev.data.size) chunks.push(ev.data);
                };
                mediaRecorder.onstop = async function () {
                    stream.getTracks().forEach(function (t) { t.stop(); });
                    const blob = new Blob(chunks, { type: mediaRecorder.mimeType || 'audio/webm' });
                    const fd = new FormData();
                    fd.append('audio', blob, 'count.webm');
                    try {
                        await parsePayload(fd);
                    } catch (err) {
                        setStatus('error', err.message || 'Could not process audio.', 'Error');
                    }
                };
                mediaRecorder.start();
                recording = true;
                micBtn.classList.add('recording');
                micBtn.textContent = '■';
                if (micHint) micHint.textContent = 'Recording — tap to stop';
                setStatus('recording', 'Listening… tap the button when you have finished speaking.', 'Recording');
            } catch (err) {
                setStatus('error', 'Microphone permission denied. Type the count instead.', 'Permission');
            }
        }

        function stopRecording() {
            recording = false;
            micBtn.classList.remove('recording');
            micBtn.textContent = '●';
            if (micHint) micHint.textContent = 'Tap to record';
            if (mediaRecorder && mediaRecorder.state !== 'inactive') {
                mediaRecorder.stop();
            }
        }

        if (micBtn && !cfg.locked) {
            micBtn.addEventListener('click', function () {
                if (recording) stopRecording();
                else startRecording();
            });
        }

        const typed = document.getElementById('typed-transcript');
        if (typed) {
            typed.addEventListener('submit', async function (e) {
                e.preventDefault();
                const input = document.getElementById('transcript-input');
                const text = (input.value || '').trim();
                if (!text) return;
                lastTranscript = text;
                const fd = new FormData();
                fd.append('transcript', text);
                try {
                    await parsePayload(fd);
                } catch (err) {
                    setStatus('error', err.message || 'Could not parse that.', 'Error');
                }
            });
        }

        confirmBox.addEventListener('change', function (e) {
            const qtyInput = e.target.closest('[data-qty]');
            if (qtyInput) {
                const idx = Number(qtyInput.getAttribute('data-qty'));
                if (pendingItems[idx]) pendingItems[idx].quantity = qtyInput.value;
                refreshConfirmFooter();
                return;
            }
            const box = e.target.closest('input[data-line]');
            if (box && box.type === 'checkbox') {
                assignProduct(
                    Number(box.getAttribute('data-line')),
                    box.value,
                    box.getAttribute('data-name') || '',
                    box.checked
                );
            }
        });

        confirmBox.addEventListener('click', function (e) {
            if (savingBatch) {
                e.preventDefault();
                return;
            }
            const t = e.target.closest('button');
            if (!t || !confirmBox.contains(t)) return;
            if (t.id === 'confirm-cancel') {
                hideConfirm();
                setStatus('idle', 'Cancelled. Nothing was saved from that count.', 'Idle');
                return;
            }
            if (t.id === 'confirm-save-all') {
                saveAllReady().catch(function (err) {
                    setStatus('error', err.message, 'Error');
                });
            }
        });

        function makeManualSearch(select) {
            if (!select || select.dataset.searchable) return;
            select.dataset.searchable = '1';
            const wrap = document.createElement('div');
            wrap.className = 'item-search';
            select.parentNode.insertBefore(wrap, select);
            wrap.appendChild(select);
            select.classList.add('item-search-native');
            select.tabIndex = -1;

            const input = document.createElement('input');
            input.type = 'search';
            input.id = 'manual-item-search';
            input.className = 'item-search-input';
            input.placeholder = 'Search product';
            input.autocomplete = 'off';
            input.setAttribute('aria-label', 'Search product');
            const list = document.createElement('div');
            list.className = 'item-search-list';
            list.hidden = true;
            wrap.insertBefore(input, select);
            wrap.appendChild(list);

            const options = Array.from(select.options).filter(function (opt) { return opt.value; }).map(function (opt) {
                return { value: opt.value, name: opt.textContent };
            });
            let active = 0;

            function selectedName() {
                const opt = select.options[select.selectedIndex];
                return opt && opt.value ? opt.textContent : '';
            }

            function highlight() {
                const buttons = Array.from(list.querySelectorAll('.item-search-option'));
                buttons.forEach(function (btn, index) {
                    btn.classList.toggle('is-active', index === active);
                });
                if (buttons[active]) buttons[active].scrollIntoView({ block: 'nearest' });
            }

            function render(query) {
                const needle = (query || '').trim().toLowerCase();
                const matches = options.filter(function (item) {
                    return !needle || item.name.toLowerCase().indexOf(needle) !== -1;
                });
                list.innerHTML = '';
                if (!matches.length) {
                    const empty = document.createElement('div');
                    empty.className = 'item-search-empty';
                    empty.textContent = 'No matching products';
                    list.appendChild(empty);
                    active = -1;
                    return;
                }
                const selected = matches.findIndex(function (item) { return item.value === select.value; });
                active = selected >= 0 ? selected : 0;
                matches.slice(0, 80).forEach(function (item, index) {
                    const btn = document.createElement('button');
                    btn.type = 'button';
                    btn.className = 'item-search-option' + (item.value === select.value ? ' is-selected' : '');
                    btn.textContent = item.name;
                    btn.dataset.value = item.value;
                    btn.addEventListener('mousedown', function (ev) {
                        ev.preventDefault();
                        choose(item.value);
                    });
                    if (index === active) btn.classList.add('is-active');
                    list.appendChild(btn);
                });
            }

            function openList() {
                render(input.value === selectedName() ? '' : input.value);
                list.hidden = false;
            }

            function closeList() {
                list.hidden = true;
                input.value = selectedName();
            }

            function choose(value) {
                select.value = value;
                input.value = selectedName();
                list.hidden = true;
            }

            select._clearSearch = function () {
                select.value = '';
                input.value = '';
            };

            input.addEventListener('focus', function () {
                input.select();
                openList();
            });
            input.addEventListener('input', function () {
                if (select.value && input.value !== selectedName()) select.value = '';
                openList();
            });
            input.addEventListener('blur', function () {
                setTimeout(closeList, 150);
            });
            input.addEventListener('keydown', function (event) {
                const buttons = Array.from(list.querySelectorAll('.item-search-option'));
                if (event.key === 'ArrowDown') {
                    event.preventDefault();
                    if (list.hidden) openList();
                    active = Math.min(active + 1, buttons.length - 1);
                    highlight();
                } else if (event.key === 'ArrowUp') {
                    event.preventDefault();
                    active = Math.max(active - 1, 0);
                    highlight();
                } else if (event.key === 'Enter') {
                    if (!list.hidden && buttons[active]) {
                        event.preventDefault();
                        choose(buttons[active].dataset.value);
                    }
                } else if (event.key === 'Escape') {
                    closeList();
                }
            });
        }

        const manual = document.getElementById('manual-form');
        if (manual) {
            makeManualSearch(document.getElementById('manual-item'));
            manual.addEventListener('submit', async function (e) {
                e.preventDefault();
                const sel = document.getElementById('manual-item');
                const itemId = sel && sel.value;
                const qty = document.getElementById('manual-qty').value;
                if (!itemId) {
                    setStatus('error', 'Search and select a product first.', 'Error');
                    const search = document.getElementById('manual-item-search');
                    if (search) search.focus();
                    return;
                }
                lastTranscript = '';
                try {
                    await saveItem({
                        matched_product_id: Number(itemId),
                        quantity: qty,
                        unit: null,
                        input_method: 'manual'
                    });
                    document.getElementById('manual-qty').value = '';
                    if (sel._clearSearch) sel._clearSearch();
                    setStatus('saved', 'Manual count saved.', 'Saved');
                } catch (err) {
                    setStatus('error', err.message, 'Error');
                }
            });
        }

        list.addEventListener('click', async function (e) {
            const del = e.target.dataset.del;
            const edit = e.target.dataset.edit;
            if (del) {
                const url = cfg.entryUrl.replace(/\/0$/, '/' + del);
                const res = await fetch(url, { method: 'DELETE' });
                const data = await res.json();
                if (!data.success) {
                    setStatus('error', data.message, 'Error');
                    return;
                }
                await refreshEntries();
            }
            if (edit) {
                const row = entries.find(function (x) { return String(x.id) === String(edit); });
                const next = window.prompt('New quantity in ' + (row && row.unit ? row.unit : 'count units'), row ? row.quantity : '');
                if (next == null || next === '') return;
                const url = cfg.entryUrl.replace(/\/0$/, '/' + edit);
                const res = await fetch(url, {
                    method: 'PUT',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ quantity: next })
                });
                const data = await res.json();
                if (!data.success) {
                    setStatus('error', data.message, 'Error');
                    return;
                }
                await refreshEntries();
            }
        });

        const undo = document.getElementById('undo-btn');
        if (undo) {
            undo.addEventListener('click', async function () {
                if (!lastSavedId) {
                    setStatus('error', 'Nothing to undo.', 'Error');
                    return;
                }
                const url = cfg.entryUrl.replace(/\/0$/, '/' + lastSavedId);
                await fetch(url, { method: 'DELETE' });
                lastSavedId = null;
                await refreshEntries();
                setStatus('saved', 'Last entry removed.', 'Undo');
            });
        }

        renderEntries();
        if (!cfg.voiceConfigured) {
            setStatus('idle', 'Voice transcription is not configured. Type a sentence or enter counts manually.', 'Manual only');
        }
    }

    global.initVoiceStock = initVoiceStock;
})(window);
