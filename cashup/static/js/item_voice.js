(function (global) {
    'use strict';

    function initItemVoice(cfg) {
        const micBtn = document.getElementById('item-mic-btn');
        const status = document.getElementById('item-voice-status');
        const transcriptEl = document.getElementById('item-voice-transcript');
        const typed = document.getElementById('item-voice-typed');
        let mediaRecorder = null;
        let chunks = [];
        let recording = false;

        function setStatus(text) {
            if (status) status.textContent = text;
        }

        function fillForm(data) {
            const name = document.querySelector('#item-form [name="name"]');
            const unit = document.getElementById('unit');
            const pack = document.getElementById('pack-size');
            const cost = document.getElementById('cost-price');
            const sale = document.querySelector('#item-form [name="sale_price"]') || document.getElementById('sale-price');
            const countUnit = document.getElementById('count-unit');
            const category = document.querySelector('#item-form [name="category"]');
            if (data.name && name) name.value = data.name;
            if (data.unit && unit) {
                const opt = Array.from(unit.options).find(function (o) {
                    return o.value === data.unit;
                });
                if (opt) unit.value = data.unit;
            }
            if (data.pack_size != null && pack) pack.value = data.pack_size;
            if (data.cost_price != null && cost) {
                cost.value = data.cost_price;
                cost.dispatchEvent(new Event('input', { bubbles: true }));
            }
            const saleValue = data.sale_price != null ? data.sale_price : data.sale;
            if (saleValue != null && sale) {
                sale.value = saleValue;
                sale.dispatchEvent(new Event('input', { bubbles: true }));
            }
            if (data.count_unit && countUnit && !countUnit.value) countUnit.value = data.count_unit;
            if (data.category && category) {
                category.value = data.category;
                category.dispatchEvent(new Event('change', { bubbles: true }));
            }
            if (unit) unit.dispatchEvent(new Event('change', { bubbles: true }));
        }

        async function handleParsed(data) {
            if (transcriptEl) {
                transcriptEl.textContent = data.transcript ? ('Heard: “' + data.transcript + '”') : '';
            }
            if (!data.success && !data.name) {
                setStatus(data.message || 'Could not understand that. Type the item instead.');
                return;
            }
            fillForm(data);
            if (data.requires_clarification) {
                setStatus((data.message || 'Check the form.') + ' Fill any blanks, then save.');
            } else {
                setStatus('Filled from voice. Check the details, then Add Item.');
            }
        }

        async function parsePayload(formData) {
            setStatus('Transcribing…');
            const res = await fetch(cfg.parseUrl, { method: 'POST', body: formData });
            const data = await res.json();
            await handleParsed(data);
        }

        async function startRecording() {
            if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
                setStatus('This browser cannot record audio. Type the item instead.');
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
                    fd.append('audio', blob, 'item.webm');
                    try {
                        await parsePayload(fd);
                    } catch (err) {
                        setStatus(err.message || 'Could not process audio.');
                    }
                };
                mediaRecorder.start();
                recording = true;
                micBtn.classList.add('recording');
                micBtn.textContent = '■';
                setStatus('Listening… tap again when finished.');
            } catch (err) {
                setStatus('Microphone permission denied. Type the item instead.');
            }
        }

        function stopRecording() {
            recording = false;
            micBtn.classList.remove('recording');
            micBtn.textContent = '●';
            if (mediaRecorder && mediaRecorder.state !== 'inactive') mediaRecorder.stop();
        }

        if (micBtn) {
            micBtn.addEventListener('click', function () {
                if (recording) stopRecording();
                else startRecording();
            });
        }

        if (typed) {
            typed.addEventListener('submit', async function (e) {
                e.preventDefault();
                const input = document.getElementById('item-voice-input');
                const text = (input && input.value || '').trim();
                if (!text) return;
                const fd = new FormData();
                fd.append('transcript', text);
                try {
                    await parsePayload(fd);
                } catch (err) {
                    setStatus(err.message || 'Could not parse that.');
                }
            });
        }
    }

    global.initItemVoice = initItemVoice;
})(window);
