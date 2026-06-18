const statusIndicator = document.getElementById('status-indicator');
const statusText = document.getElementById('status-text');
const muteBtn = document.getElementById('mute-btn');
const muteText = document.getElementById('mute-text');
const muteIcon = document.getElementById('mute-icon');

const translationFinal = document.getElementById('last-translation');
const translationPartial = document.getElementById('partial-translation');
const sourceText = document.getElementById('source-text');
const transcriptList = document.getElementById('transcript-list');
const heartbeatInfo = document.getElementById('heartbeat-info');
const backendInfo = document.getElementById('backend-info');
const purposeCopyPrimary = document.getElementById('purpose-copy-primary');
const purposeCopySecondary = document.getElementById('purpose-copy-secondary');

const inputSelect = document.getElementById('input-device');
const outputSelect = document.getElementById('output-device');
const voiceSelect = document.getElementById('voice-select');
const sourceLangSelect = document.getElementById('source-lang');
const targetLangSelect = document.getElementById('target-lang');

let ws;
let isMuted = false;
let pingInterval;
let lastConfigSignature = '';
let idleHintTimer;

const LANGUAGE_LABELS = {
    'es-ES': 'Spanish',
    'pt-BR': 'Portuguese',
    'en-US': 'English'
};

function languageLabel(code) {
    return LANGUAGE_LABELS[code] || code;
}

function isSameBaseLanguage(sourceCode, targetCode) {
    return sourceCode.split('-')[0] === targetCode.split('-')[0];
}

function voicePriority(voiceName) {
    if (voiceName.includes('Standard')) return 0;
    if (voiceName.includes('Neural2')) return 1;
    if (voiceName.includes('Wavenet')) return 2;
    return 3;
}

function setLiveText(element, text, state) {
    element.textContent = text;
    element.dataset.state = state;
}

function updateFinalTextSize(text) {
    translationFinal.classList.remove('size-large', 'size-medium', 'size-small', 'size-compact');

    const length = (text || '').trim().length;
    if (length > 240) {
        translationFinal.classList.add('size-compact');
    } else if (length > 160) {
        translationFinal.classList.add('size-small');
    } else if (length > 95) {
        translationFinal.classList.add('size-medium');
    } else {
        translationFinal.classList.add('size-large');
    }
}

function scheduleIdleHint() {
    clearTimeout(idleHintTimer);
    idleHintTimer = setTimeout(() => {
        if (isMuted) {
            return;
        }
        translationPartial.textContent = `Listening for the next ${languageLabel(sourceLangSelect.value)} phrase...`;
    }, 2200);
}

function resetLiveDisplay() {
    const sourceName = languageLabel(sourceLangSelect.value);
    const targetName = languageLabel(targetLangSelect.value);
    const introCopy = isSameBaseLanguage(sourceLangSelect.value, targetLangSelect.value)
        ? `Speak now. I will play it back naturally in ${targetName}.`
        : `Speak now. I will translate and voice it in ${targetName}.`;

    translationPartial.textContent = introCopy;
    setLiveText(translationFinal, 'Ready for your first phrase.', 'placeholder');
    updateFinalTextSize('Ready for your first phrase.');
    setLiveText(sourceText, `Waiting for your first ${sourceName} phrase.`, 'placeholder');
    clearTimeout(idleHintTimer);
}

function updatePurposeCopy() {
    const sourceName = languageLabel(sourceLangSelect.value);
    const targetName = languageLabel(targetLangSelect.value);
    purposeCopyPrimary.textContent = `Everything you say in ${sourceName} is transcribed, translated into ${targetName}, and spoken back with a natural voice.`;
    purposeCopySecondary.textContent = 'Use it for interviews, meetings, support, sales, and bilingual work when you need fast spoken translation.';
}

function refreshRouteCopy({ resetLive = false } = {}) {
    updatePurposeCopy();
    if (resetLive || translationFinal.dataset.state !== 'result') {
        resetLiveDisplay();
    }
}

function connect() {
    ws = new WebSocket('ws://127.0.0.1:8888');

    ws.onopen = () => {
        lastConfigSignature = '';
        statusIndicator.classList.add('online');
        statusText.textContent = 'CONNECTED';
        statusText.style.color = 'var(--success)';
        heartbeatInfo.textContent = 'Signal: Excellent';

        ws.send(JSON.stringify({ action: 'get_devices' }));
        requestVoices(targetLangSelect.value);
        refreshRouteCopy();

        pingInterval = setInterval(() => {
            if (ws.readyState === WebSocket.OPEN) {
                ws.send(JSON.stringify({ action: 'ping' }));
            }
        }, 5000);
    };

    ws.onmessage = (event) => {
        const msg = JSON.parse(event.data);

        if (msg.type === 'devices') {
            populateDevices(msg.data);
        } else if (msg.type === 'voices') {
            populateVoices(msg.data, msg.language_code);
        } else if (msg.type === 'translation') {
            handleTranslation(msg.data);
        } else if (msg.type === 'log') {
            handleBackendLog(msg);
        } else if (msg.type === 'status') {
            isMuted = msg.muted;
            updateMuteUI();
        } else if (msg.action === 'pong') {
            heartbeatInfo.textContent = 'Signal: Excellent';
        }
    };

    ws.onclose = () => {
        statusIndicator.classList.remove('online');
        statusText.textContent = 'DISCONNECTED';
        statusText.style.color = 'var(--danger)';
        heartbeatInfo.textContent = 'Reconnecting...';
        clearInterval(pingInterval);
        setTimeout(connect, 3000);
    };
}

function populateDevices(devices) {
    const currentIn = inputSelect.value;
    const currentOut = outputSelect.value;
    const preferredInput = devices.input.find((device) => !device.name.includes('Mapeador de som da Microsoft'))
        || devices.input[0];
    const preferredOutput = devices.output.find((device) => device.name.includes('CABLE Input'))
        || devices.output.find((device) => !device.name.includes('Mapeador de som da Microsoft'))
        || devices.output[0];

    inputSelect.innerHTML = '';
    outputSelect.innerHTML = '';

    devices.input.forEach((device) => {
        const option = new Option(device.name, device.index);
        inputSelect.add(option);
        if (device.index == currentIn) {
            option.selected = true;
        } else if (!currentIn && preferredInput && device.index === preferredInput.index) {
            option.selected = true;
        }
    });

    devices.output.forEach((device) => {
        const option = new Option(device.name, device.index);
        outputSelect.add(option);
        if (device.index == currentOut) {
            option.selected = true;
        } else if (!currentOut && preferredOutput && device.index === preferredOutput.index) {
            option.selected = true;
        }
    });

    if (!currentIn || !currentOut) {
        updateConfig();
    }
}

function requestVoices(languageCode) {
    if (ws && ws.readyState === WebSocket.OPEN) {
        voiceSelect.dataset.previousValue = voiceSelect.value;
        voiceSelect.innerHTML = '';
        voiceSelect.add(new Option(`Loading ${languageLabel(languageCode)} voices...`, ''));
        ws.send(JSON.stringify({ action: 'get_voices', language_code: languageCode }));
    }
}

function populateVoices(voices, languageCode) {
    const currentVoice = voiceSelect.dataset.previousValue || voiceSelect.value;
    const targetName = languageLabel(languageCode);
    const sortedVoices = [...voices].sort((left, right) => {
        const priorityDifference = voicePriority(left.name) - voicePriority(right.name);
        return priorityDifference || left.name.localeCompare(right.name);
    });

    voiceSelect.innerHTML = '';
    voiceSelect.add(new Option(`Automatic voice for ${targetName}`, ''));

    if (!sortedVoices.length) {
        delete voiceSelect.dataset.previousValue;
        if (currentVoice) {
            updateConfig();
        }
        return;
    }

    const preferredVoice = sortedVoices.find((voice) => voice.name.includes('Standard'))
        || sortedVoices.find((voice) => voice.name.includes('Neural2'))
        || sortedVoices.find((voice) => voice.name.includes('Wavenet'))
        || sortedVoices[0];

    sortedVoices.forEach((voice) => {
        const label = `${voice.name} - ${voice.gender}`;
        voiceSelect.add(new Option(label, voice.name));
    });

    if (sortedVoices.some((voice) => voice.name === currentVoice)) {
        voiceSelect.value = currentVoice;
    } else if (preferredVoice) {
        voiceSelect.value = preferredVoice.name;
    }

    if (voiceSelect.value !== currentVoice) {
        updateConfig();
    }

    delete voiceSelect.dataset.previousValue;
}

function handleTranslation(data) {
    scheduleIdleHint();

    if (data.is_final) {
        const text = data.text.trim();
        if (!text) return;

        setLiveText(translationFinal, text, 'result');
        updateFinalTextSize(text);
        translationPartial.textContent = '';
        if (data.transcript) {
            setLiveText(sourceText, data.transcript, 'result');
        }
        addTranscriptEntry(data);
        return;
    }

    translationPartial.textContent = `${data.text}...`;
    if (data.transcript) {
        setLiveText(sourceText, data.transcript, 'result');
    }
}

function handleBackendLog(msg) {
    const noisyMessages = [
        'Capturando voz...',
        'Nuevo cliente conectado.',
        'Cliente desconectado.'
    ];

    if (noisyMessages.some((text) => msg.data.includes(text))) {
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
        backendInfo.style.color = 'var(--text-dim)';
    }
}

function addTranscriptEntry(data) {
    const entry = document.createElement('div');
    entry.className = 'transcript-entry';

    const time = document.createElement('div');
    time.className = 'ts-time';
    time.textContent = `${new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })} | ${languageLabel(data.source)} -> ${languageLabel(data.target)}`;

    const translatedText = document.createElement('div');
    translatedText.className = 'ts-text';
    translatedText.textContent = data.text;

    entry.append(time, translatedText);

    if (data.transcript) {
        const sourceLine = document.createElement('div');
        sourceLine.className = 'ts-source';
        sourceLine.textContent = `Heard: ${data.transcript}`;
        entry.append(sourceLine);
    }

    transcriptList.prepend(entry);

    if (transcriptList.children.length > 50) {
        transcriptList.removeChild(transcriptList.lastChild);
    }
}

function updateConfig({ force = false } = {}) {
    if (!(ws && ws.readyState === WebSocket.OPEN)) {
        return;
    }

    const config = {
        input_device: parseInt(inputSelect.value, 10),
        output_device: parseInt(outputSelect.value, 10),
        tts_voice_name: voiceSelect.value,
        source_lang: sourceLangSelect.value,
        target_lang: targetLangSelect.value
    };

    if (Number.isNaN(config.input_device) || Number.isNaN(config.output_device)) {
        return;
    }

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
        clearTimeout(idleHintTimer);
        muteBtn.classList.add('muted');
        muteText.textContent = 'LISTENING PAUSED';
        muteIcon.textContent = 'OFF';
        translationPartial.textContent = 'Listening paused.';
    } else {
        muteBtn.classList.remove('muted');
        muteText.textContent = 'LIVE TRANSLATION ON';
        muteIcon.textContent = 'MIC';
        scheduleIdleHint();
    }
}

inputSelect.onchange = () => updateConfig();
outputSelect.onchange = () => updateConfig();
voiceSelect.onchange = () => updateConfig();
sourceLangSelect.onchange = () => {
    refreshRouteCopy({ resetLive: true });
    updateConfig();
};
targetLangSelect.onchange = () => {
    refreshRouteCopy({ resetLive: true });
    requestVoices(targetLangSelect.value);
    updateConfig();
};

muteBtn.onclick = toggleMute;

window.onkeydown = (event) => {
    if (event.code === 'Space') {
        event.preventDefault();
        toggleMute();
    }
};

refreshRouteCopy({ resetLive: true });
updateMuteUI();
connect();
