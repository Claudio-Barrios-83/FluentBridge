const statusIndicator = document.getElementById('status-indicator');
const statusText = document.getElementById('status-text');
const heartbeatInfo = document.getElementById('heartbeat-info');
const backendInfo = document.getElementById('backend-info');
const muteBtn = document.getElementById('mute-btn');
const muteIcon = document.getElementById('mute-icon');
const muteText = document.getElementById('mute-text');
const transcriptList = document.getElementById('transcript-list');
const diagnosticsList = document.getElementById('diagnostics-list');
const brandCopy = document.getElementById('brand-copy');
const meetingSummary = document.getElementById('meeting-summary');
const routeCopy = document.getElementById('route-copy');
const footerRoute = document.getElementById('footer-route');
const outgoingKpi = document.getElementById('outgoing-kpi');
const incomingKpi = document.getElementById('incoming-kpi');
const callFeedKpi = document.getElementById('call-feed-kpi');
const monitorFeedKpi = document.getElementById('monitor-feed-kpi');

const yourInputSelect = document.getElementById('your-input-device');
const remoteInputSelect = document.getElementById('remote-input-device');
const sendOutputSelect = document.getElementById('send-output-device');
const monitorOutputSelect = document.getElementById('monitor-output-device');
const yourLanguageSelect = document.getElementById('your-language');
const theirLanguageSelect = document.getElementById('their-language');
const sendVoiceSelect = document.getElementById('send-voice-select');
const monitorVoiceSelect = document.getElementById('monitor-voice-select');

const routeEls = {
    outbound: {
        partial: document.getElementById('outbound-partial'),
        final: document.getElementById('outbound-final'),
        source: document.getElementById('outbound-source'),
        status: document.getElementById('outbound-status'),
        badge: document.getElementById('outbound-badge')
    },
    inbound: {
        partial: document.getElementById('inbound-partial'),
        final: document.getElementById('inbound-final'),
        source: document.getElementById('inbound-source'),
        status: document.getElementById('inbound-status'),
        badge: document.getElementById('inbound-badge')
    }
};

const LANGUAGE_LABELS = {
    'es-ES': 'Spanish',
    'pt-BR': 'Portuguese',
    'en-US': 'English'
};

let ws;
let isMuted = false;
let pingInterval;
let lastConfigSignature = '';
let lastState = null;
let lastVoiceLanguages = { send: '', monitor: '' };
const idleTimers = { outbound: null, inbound: null };

function languageLabel(code) {
    return LANGUAGE_LABELS[code] || code || 'Unknown';
}

function isSameBaseLanguage(left, right) {
    if (!left || !right) {
        return false;
    }
    return left.split('-')[0] === right.split('-')[0];
}

function parseNullableInt(value) {
    if (value === '' || value === null || value === undefined) {
        return null;
    }
    const parsed = Number.parseInt(value, 10);
    return Number.isNaN(parsed) ? null : parsed;
}

function setSelectOptions(select, devices, selectedValue, blankLabel, formatter) {
    const currentValue = selectedValue ?? select.value;
    select.innerHTML = '';

    if (blankLabel) {
        select.add(new Option(blankLabel, ''));
    }

    devices.forEach((device) => {
        const option = new Option(formatter(device), String(device.index));
        select.add(option);
    });

    if (currentValue !== null && currentValue !== undefined && currentValue !== '') {
        select.value = String(currentValue);
    }
}

function deviceLabel(device) {
    const tags = [];
    if ((device.roles || []).includes('loopback')) {
        tags.push('Loopback');
    }
    if ((device.roles || []).includes('virtual_output')) {
        tags.push('Virtual');
    }
    return tags.length ? `${device.name} [${tags.join(', ')}]` : device.name;
}

function voicePriority(voiceName) {
    if (voiceName.includes('Standard')) return 0;
    if (voiceName.includes('Neural2')) return 1;
    if (voiceName.includes('Wavenet')) return 2;
    return 3;
}

function setVoiceOptions(select, voices, languageCode, selectedVoice) {
    const previousValue = selectedVoice ?? select.value;
    select.innerHTML = '';
    select.add(new Option(`Automatic voice for ${languageLabel(languageCode)}`, ''));

    const sortedVoices = [...voices].sort((left, right) => {
        const leftPriority = voicePriority(left.name);
        const rightPriority = voicePriority(right.name);
        return leftPriority - rightPriority || left.name.localeCompare(right.name);
    });

    sortedVoices.forEach((voice) => {
        select.add(new Option(`${voice.name} - ${voice.gender}`, voice.name));
    });

    if (previousValue && sortedVoices.some((voice) => voice.name === previousValue)) {
        select.value = previousValue;
        return false;
    }

    const preferredVoice = sortedVoices.find((voice) => voice.name.includes('Standard'))
        || sortedVoices.find((voice) => voice.name.includes('Neural2'))
        || sortedVoices.find((voice) => voice.name.includes('Wavenet'))
        || sortedVoices[0];

    if (preferredVoice) {
        select.value = preferredVoice.name;
        return previousValue !== preferredVoice.name;
    }

    select.value = '';
    return previousValue !== '';
}

function setPlaceholderRouteCopy() {
    const yourLanguage = languageLabel(yourLanguageSelect.value);
    const theirLanguage = languageLabel(theirLanguageSelect.value);

    const outboundLive = isSameBaseLanguage(yourLanguageSelect.value, theirLanguageSelect.value)
        ? `Speak now. FluentBridge will relay your ${yourLanguage} voice cleanly into the call.`
        : `Speak now. FluentBridge will translate your ${yourLanguage} speech into ${theirLanguage}.`;
    const inboundLive = isSameBaseLanguage(yourLanguageSelect.value, theirLanguageSelect.value)
        ? `Listening for the remote speaker in ${theirLanguage}.`
        : `Listening for the remote speaker. Their ${theirLanguage} audio will come back in ${yourLanguage}.`;

    if (routeEls.outbound.final.dataset.state !== 'result') {
        routeEls.outbound.partial.textContent = outboundLive;
        routeEls.outbound.final.textContent = 'Your translated outgoing speech will appear here.';
        routeEls.outbound.final.dataset.state = 'placeholder';
        routeEls.outbound.final.classList.add('placeholder');
        routeEls.outbound.source.textContent = 'Waiting for microphone audio.';
        routeEls.outbound.source.dataset.state = 'placeholder';
        routeEls.outbound.source.classList.add('placeholder');
    }

    if (routeEls.inbound.final.dataset.state !== 'result') {
        routeEls.inbound.partial.textContent = inboundLive;
        routeEls.inbound.final.textContent = 'Their translated incoming speech will appear here.';
        routeEls.inbound.final.dataset.state = 'placeholder';
        routeEls.inbound.final.classList.add('placeholder');
        routeEls.inbound.source.textContent = 'Waiting for remote audio input.';
        routeEls.inbound.source.dataset.state = 'placeholder';
        routeEls.inbound.source.classList.add('placeholder');
    }
}

function renderNarrative(config) {
    const yourLanguage = languageLabel(config.your_language);
    const theirLanguage = languageLabel(config.their_language);

    brandCopy.textContent = `Two live translation lanes for real calls: your ${yourLanguage} microphone goes to the other person in ${theirLanguage}, and their ${theirLanguage} voice comes back to you in ${yourLanguage}.`;
    meetingSummary.textContent = `You speak ${yourLanguage}. The other person speaks ${theirLanguage}. FluentBridge mirrors both directions automatically.`;
    routeCopy.textContent = `Outgoing route: capture your ${yourLanguage} microphone, translate it to ${theirLanguage}, and send the rendered voice into the call. Incoming route: capture the remote ${theirLanguage} audio feed, translate it to ${yourLanguage}, and play it back to you.`;
    outgoingKpi.textContent = `${yourLanguage} -> ${theirLanguage}`;
    incomingKpi.textContent = `${theirLanguage} -> ${yourLanguage}`;
    footerRoute.textContent = `Live meeting route: You speak ${yourLanguage}, they speak ${theirLanguage}.`;
    setPlaceholderRouteCopy();
}

function renderDiagnostics(diagnostics) {
    diagnosticsList.innerHTML = '';

    diagnostics.forEach((item) => {
        const entry = document.createElement('div');
        entry.className = `diagnostic ${item.level || 'info'}`;
        entry.textContent = item.message;
        diagnosticsList.appendChild(entry);
    });
}

function renderRouteStatuses(routes) {
    routes.forEach((route) => {
        const routeUi = routeEls[route.id];
        if (!routeUi) {
            return;
        }

        const captureName = route.capture_device_name || 'No input selected';
        const outputName = route.output_device_name || 'No output selected';
        routeUi.status.textContent = `${languageLabel(route.source_lang)} -> ${languageLabel(route.target_lang)} | In: ${captureName} | Out: ${outputName}`;

        routeUi.badge.classList.remove('live', 'waiting');
        if (route.running) {
            routeUi.badge.textContent = 'Live';
            routeUi.badge.classList.add('live');
        } else {
            routeUi.badge.textContent = 'Waiting';
            routeUi.badge.classList.add('waiting');
        }
    });
}

function updateKpiRouting(devices, config) {
    const deviceLookup = {};
    [...devices.input, ...devices.output].forEach((device) => {
        deviceLookup[device.index] = device;
    });

    callFeedKpi.textContent = deviceLookup[config.send_output_device]?.name || 'No call output selected';
    monitorFeedKpi.textContent = deviceLookup[config.monitor_output_device]?.name || 'No monitor output selected';
}

function syncControlsFromState(state) {
    const { config, devices } = state;

    setSelectOptions(
        yourInputSelect,
        devices.input,
        config.your_input_device,
        'Select your microphone',
        deviceLabel
    );
    setSelectOptions(
        remoteInputSelect,
        devices.input,
        config.remote_input_device,
        'Select loopback / remote input',
        deviceLabel
    );
    setSelectOptions(
        sendOutputSelect,
        devices.output,
        config.send_output_device,
        'No call output',
        deviceLabel
    );
    setSelectOptions(
        monitorOutputSelect,
        devices.output,
        config.monitor_output_device,
        'No monitor output',
        deviceLabel
    );

    yourLanguageSelect.value = config.your_language;
    theirLanguageSelect.value = config.their_language;
}

function requestVoices(languageCode, requestTag) {
    if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({
            action: 'get_voices',
            language_code: languageCode,
            request_tag: requestTag
        }));
    }
}

function syncVoiceRequests(config) {
    if (lastVoiceLanguages.send !== config.their_language) {
        lastVoiceLanguages.send = config.their_language;
        requestVoices(config.their_language, 'send');
    }

    if (lastVoiceLanguages.monitor !== config.your_language) {
        lastVoiceLanguages.monitor = config.your_language;
        requestVoices(config.your_language, 'monitor');
    }
}

function populateVoices(voices, languageCode, requestTag) {
    const config = lastState?.config || {};
    let changedSelection = false;

    if (requestTag === 'send') {
        changedSelection = setVoiceOptions(sendVoiceSelect, voices, languageCode, config.send_voice_name || '');
    } else if (requestTag === 'monitor') {
        changedSelection = setVoiceOptions(monitorVoiceSelect, voices, languageCode, config.monitor_voice_name || '');
    }

    if (changedSelection) {
        updateConfig();
    }
}

function handleState(state) {
    lastState = state;
    isMuted = Boolean(state.config?.muted);
    lastConfigSignature = JSON.stringify({
        your_input_device: state.config.your_input_device,
        remote_input_device: state.config.remote_input_device,
        send_output_device: state.config.send_output_device,
        monitor_output_device: state.config.monitor_output_device,
        your_language: state.config.your_language,
        their_language: state.config.their_language,
        send_voice_name: state.config.send_voice_name || '',
        monitor_voice_name: state.config.monitor_voice_name || ''
    });

    syncControlsFromState(state);
    renderNarrative(state.config);
    renderDiagnostics(state.diagnostics || []);
    renderRouteStatuses(state.routes || []);
    updateKpiRouting(state.devices, state.config);
    updateMuteUI();
    syncVoiceRequests(state.config);
}

function scheduleIdleHint(routeId) {
    clearTimeout(idleTimers[routeId]);
    idleTimers[routeId] = setTimeout(() => {
        if (isMuted || !lastState) {
            return;
        }

        if (routeId === 'outbound') {
            routeEls.outbound.partial.textContent = `Waiting for your next ${languageLabel(lastState.config.your_language)} phrase...`;
        } else {
            routeEls.inbound.partial.textContent = `Listening for remote ${languageLabel(lastState.config.their_language)} audio...`;
        }
    }, 2200);
}

function setRouteText(element, text, state) {
    element.textContent = text;
    element.dataset.state = state;
    if (state === 'result') {
        element.classList.remove('placeholder');
    } else {
        element.classList.add('placeholder');
    }
}

function handleTranslation(data) {
    const routeUi = routeEls[data.route_id];
    if (!routeUi) {
        return;
    }

    scheduleIdleHint(data.route_id);

    if (data.is_final) {
        const text = (data.text || '').trim();
        if (!text) {
            return;
        }

        setRouteText(routeUi.final, text, 'result');
        routeUi.partial.textContent = '';
        if (data.transcript) {
            setRouteText(routeUi.source, data.transcript, 'result');
        }
        addTranscriptEntry(data);
        return;
    }

    routeUi.partial.textContent = `${data.text}...`;
    if (data.transcript) {
        setRouteText(routeUi.source, data.transcript, 'result');
    }
}

function addTranscriptEntry(data) {
    const entry = document.createElement('div');
    entry.className = 'transcript-entry';

    const head = document.createElement('div');
    head.className = 'ts-head';

    const route = document.createElement('div');
    route.className = 'ts-route';
    route.textContent = data.route_label;

    const time = document.createElement('div');
    time.className = 'ts-time';
    time.textContent = `${new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })} | ${languageLabel(data.source)} -> ${languageLabel(data.target)}`;

    head.append(route, time);

    const translatedText = document.createElement('div');
    translatedText.className = 'ts-text';
    translatedText.textContent = data.text;

    entry.append(head, translatedText);

    if (data.transcript) {
        const sourceLine = document.createElement('div');
        sourceLine.className = 'ts-source';
        sourceLine.textContent = `Heard: ${data.transcript}`;
        entry.appendChild(sourceLine);
    }

    transcriptList.prepend(entry);
    if (transcriptList.children.length > 80) {
        transcriptList.removeChild(transcriptList.lastChild);
    }
}

function handleBackendLog(msg) {
    const noisyFragments = [
        'Capturando voz...',
        'Nuevo cliente conectado.',
        'Cliente desconectado.'
    ];

    if (noisyFragments.some((text) => msg.data.includes(text))) {
        return;
    }

    backendInfo.textContent = msg.data;
    if (msg.level === 'ERROR') {
        backendInfo.style.color = 'var(--danger)';
    } else if (msg.level === 'WARNING') {
        backendInfo.style.color = 'var(--warning)';
    } else if (msg.level === 'SUCCESS') {
        backendInfo.style.color = 'var(--success)';
    } else {
        backendInfo.style.color = 'var(--text-soft)';
    }
}

function updateConfig({ force = false } = {}) {
    if (!(ws && ws.readyState === WebSocket.OPEN)) {
        return;
    }

    const config = {
        your_input_device: parseNullableInt(yourInputSelect.value),
        remote_input_device: parseNullableInt(remoteInputSelect.value),
        send_output_device: parseNullableInt(sendOutputSelect.value),
        monitor_output_device: parseNullableInt(monitorOutputSelect.value),
        your_language: yourLanguageSelect.value,
        their_language: theirLanguageSelect.value,
        send_voice_name: sendVoiceSelect.value,
        monitor_voice_name: monitorVoiceSelect.value
    };

    const signature = JSON.stringify(config);
    if (!force && signature === lastConfigSignature) {
        return;
    }

    lastConfigSignature = signature;
    ws.send(JSON.stringify({ action: 'update_config', config }));
}

function toggleMute() {
    const action = isMuted ? 'unmute' : 'mute';
    if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ action }));
    }
}

function updateMuteUI() {
    if (isMuted) {
        muteBtn.classList.add('muted');
        muteText.textContent = 'Listening Paused';
        muteIcon.textContent = 'Off';
    } else {
        muteBtn.classList.remove('muted');
        muteText.textContent = 'Live Translation On';
        muteIcon.textContent = 'Mic';
    }
}

function connect() {
    ws = new WebSocket('ws://127.0.0.1:8888');

    ws.onopen = () => {
        statusIndicator.classList.add('online');
        statusText.textContent = 'Connected';
        heartbeatInfo.textContent = 'Signal: Excellent';
        backendInfo.textContent = '';
        ws.send(JSON.stringify({ action: 'get_state' }));

        clearInterval(pingInterval);
        pingInterval = setInterval(() => {
            if (ws.readyState === WebSocket.OPEN) {
                ws.send(JSON.stringify({ action: 'ping' }));
            }
        }, 5000);
    };

    ws.onmessage = (event) => {
        const msg = JSON.parse(event.data);

        if (msg.type === 'state') {
            handleState(msg.data);
        } else if (msg.type === 'voices') {
            populateVoices(msg.data, msg.language_code, msg.request_tag);
        } else if (msg.type === 'translation') {
            handleTranslation(msg.data);
        } else if (msg.type === 'log') {
            handleBackendLog(msg);
        } else if (msg.type === 'status') {
            isMuted = Boolean(msg.muted);
            updateMuteUI();
        } else if (msg.action === 'pong') {
            heartbeatInfo.textContent = 'Signal: Excellent';
        }
    };

    ws.onclose = () => {
        statusIndicator.classList.remove('online');
        statusText.textContent = 'Disconnected';
        heartbeatInfo.textContent = 'Reconnecting...';
        clearInterval(pingInterval);
        setTimeout(connect, 3000);
    };
}

yourInputSelect.onchange = () => updateConfig();
remoteInputSelect.onchange = () => updateConfig();
sendOutputSelect.onchange = () => updateConfig();
monitorOutputSelect.onchange = () => updateConfig();
yourLanguageSelect.onchange = () => {
    setPlaceholderRouteCopy();
    requestVoices(yourLanguageSelect.value, 'monitor');
    updateConfig();
};
theirLanguageSelect.onchange = () => {
    setPlaceholderRouteCopy();
    requestVoices(theirLanguageSelect.value, 'send');
    updateConfig();
};
sendVoiceSelect.onchange = () => updateConfig();
monitorVoiceSelect.onchange = () => updateConfig();
muteBtn.onclick = toggleMute;

window.onkeydown = (event) => {
    if (event.code === 'Space') {
        event.preventDefault();
        toggleMute();
    }
};

setPlaceholderRouteCopy();
updateMuteUI();
connect();
