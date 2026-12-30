document.addEventListener('DOMContentLoaded', () => {
    const launcher = document.getElementById('hms-chatbot-toggle');
    const panel = document.getElementById('hms-chatbot-panel');
    const closeBtn = document.getElementById('hms-chatbot-close');
    const clearBtn = document.getElementById('hms-chatbot-clear');
    const expandBtn = document.getElementById('hms-chatbot-expand');
    const messagesBox = document.getElementById('hms-chatbot-messages');
    const form = document.getElementById('hms-chatbot-form');
    const inputEl = document.getElementById('hms-chatbot-input');
    const sendBtn = document.getElementById('hms-chatbot-send');
    const micBtn = document.getElementById('hms-chatbot-mic');
    const statusEl = document.getElementById('hms-voice-status');
    const langSelect = document.getElementById('hms-voice-lang');
    const voiceReplyToggle = document.getElementById('hms-voice-reply-toggle');
    const autoNavToggle = document.getElementById('hms-autonav-toggle');

    if (!launcher || !panel || !messagesBox || !form || !inputEl || !sendBtn) return;

    const apiUrl = panel.dataset.apiUrl;
    let isSending = false;
    let recognition = null;
    let isListening = false;
    let isStartingRecognition = false;
    let hasRecognitionError = false;
    let hasRecognitionResult = false;
    let recognitionStartTimer = null;
    let recognitionBaseText = '';
    let typingIndicator = null;

    const getCsrfToken = () => {
        const match = document.cookie.match(/csrftoken=([^;]+)/);
        return match ? decodeURIComponent(match[1]) : (panel.dataset.csrf || '');
    };

    const languageName = () => {
        const names = {
            'en-IN': 'English',
            'gu-IN': 'Gujarati',
            'hi-IN': 'Hindi',
        };
        return names[langSelect ? langSelect.value : 'en-IN'] || 'English';
    };

    const localizedStatus = (key, value = '') => {
        const messages = {
            'en-IN': {
                noVoice: 'No matching English voice is installed. Install an English speech voice to hear replies.',
                listening: 'Listening in English… speak now.',
                requestingMic: 'Requesting microphone access…',
                micDenied: 'Microphone access is blocked. Allow it in your browser site settings, then try again.',
                noSpeech: 'No speech detected. Try speaking a little louder.',
                noMic: 'No microphone was found. Connect a microphone or type your message.',
                heard: (text) => `Heard: “${text}”. Review it, then press Send.`,
            },
            'gu-IN': {
                noVoice: 'આ ઉપકરણમાં ગુજરાતી અવાજ ઇન્સ્ટોલ નથી. જવાબ સાંભળવા ગુજરાતી speech voice ઇન્સ્ટોલ કરો.',
                listening: 'ગુજરાતીમાં સાંભળી રહ્યો છું… હવે બોલો.',
                requestingMic: 'માઇક્રોફોનની મંજૂરી માગી રહ્યો છું…',
                micDenied: 'માઇક્રોફોનની મંજૂરી બંધ છે. Browserની site settingsમાં Microphone Allow કરો અને ફરી પ્રયાસ કરો.',
                noSpeech: 'અવાજ સંભળાયો નથી. થોડું સ્પષ્ટ અને ઊંચા અવાજે બોલો.',
                noMic: 'માઇક્રોફોન મળ્યો નથી. માઇક્રોફોન જોડો અથવા message લખો.',
                heard: (text) => `આ સાંભળ્યું: “${text}”. ચકાસીને Send દબાવો.`,
            },
            'hi-IN': {
                noVoice: 'इस डिवाइस में हिन्दी की आवाज़ इंस्टॉल नहीं है। जवाब सुनने के लिए हिन्दी speech voice इंस्टॉल करें।',
                listening: 'हिन्दी में सुन रहा हूँ… अब बोलें।',
                requestingMic: 'माइक्रोफ़ोन की अनुमति माँगी जा रही है…',
                micDenied: 'माइक्रोफ़ोन की अनुमति बंद है। Browser की site settings में Microphone को Allow करें और फिर कोशिश करें।',
                noSpeech: 'आवाज़ सुनाई नहीं दी। थोड़ा स्पष्ट और ऊँची आवाज़ में बोलें।',
                noMic: 'माइक्रोफ़ोन नहीं मिला। माइक्रोफ़ोन जोड़ें या संदेश टाइप करें।',
                heard: (text) => `यह सुना: “${text}”. जाँचकर Send दबाएँ।`,
            },
        };
        const language = langSelect ? langSelect.value : 'en-IN';
        const message = messages[language][key];
        return typeof message === 'function' ? message(value) : message;
    };

    const setStatus = (message) => {
        if (statusEl) statusEl.textContent = message;
    };

    const updateSendButton = () => {
        sendBtn.disabled = isSending || !inputEl.value.trim();
    };

    const setBusy = (busy) => {
        isSending = busy;
        if (clearBtn) clearBtn.disabled = busy;
        document.querySelectorAll('.hms-quick-chip').forEach((chip) => {
            chip.disabled = busy;
        });
        if (micBtn) micBtn.disabled = busy || !recognition;
        updateSendButton();
    };

    const speakText = (text) => {
        if (!voiceReplyToggle || !voiceReplyToggle.checked) return '';
        if (!('speechSynthesis' in window) || !window.SpeechSynthesisUtterance) {
            return 'Spoken replies are not supported in this browser; the text reply is available.';
        }

        const selectedLanguage = langSelect ? langSelect.value : 'en-IN';
        const languagePrefix = selectedLanguage.split('-')[0].toLowerCase();
        const voices = window.speechSynthesis.getVoices();
        const voice = voices.find((item) => item.lang.toLowerCase() === selectedLanguage.toLowerCase())
            || voices.find((item) => item.lang.toLowerCase().startsWith(`${languagePrefix}-`))
            || voices.find((item) => item.lang.toLowerCase() === languagePrefix);
        if (!voice) {
            return localizedStatus('noVoice');
        }

        window.speechSynthesis.cancel();
        const utterance = new SpeechSynthesisUtterance(text);
        utterance.voice = voice;
        utterance.lang = voice.lang;
        utterance.rate = 0.96;
        window.speechSynthesis.speak(utterance);
        return '';
    };

    const appendMessage = (text, sender, actions = []) => {
        const row = document.createElement('div');
        row.className = `hms-chat-message-row ${sender}`;

        const avatar = document.createElement('span');
        avatar.className = 'hms-chat-message-avatar';
        avatar.setAttribute('aria-hidden', 'true');
        const avatarIcon = document.createElement('i');
        avatarIcon.className = sender === 'user' ? 'bi bi-person-fill' : 'bi bi-robot';
        avatar.appendChild(avatarIcon);

        const content = document.createElement('div');
        content.className = 'hms-chat-message-content';

        const meta = document.createElement('div');
        meta.className = 'hms-chat-message-meta';
        const name = document.createElement('span');
        name.textContent = sender === 'user' ? 'You' : 'CarePlus AI';
        const time = document.createElement('time');
        time.dateTime = new Date().toISOString();
        time.textContent = new Intl.DateTimeFormat(undefined, {
            hour: 'numeric',
            minute: '2-digit',
        }).format(new Date());
        meta.append(name, time);

        const bubble = document.createElement('div');
        bubble.className = 'hms-chat-bubble';
        bubble.textContent = text;
        content.append(meta, bubble);

        const validActions = Array.isArray(actions)
            ? actions.filter((action) => action && typeof action.label === 'string' && typeof action.url === 'string')
            : [];
        if (validActions.length && sender !== 'user') {
            const actionRow = document.createElement('div');
            actionRow.className = 'd-flex flex-wrap gap-2 mt-2';
            validActions.forEach((action) => {
                const url = new URL(action.url, window.location.origin);
                if (url.origin !== window.location.origin) return;
                const link = document.createElement('a');
                link.href = url.href;
                link.className = 'hms-chatbot-action';
                link.innerHTML = '<i class="bi bi-arrow-up-right"></i>';
                link.append(document.createTextNode(action.label));
                actionRow.appendChild(link);
            });
            if (actionRow.children.length) content.appendChild(actionRow);
        }

        row.append(avatar, content);
        messagesBox.appendChild(row);
        messagesBox.scrollTop = messagesBox.scrollHeight;
        return row;
    };

    const removeTypingIndicator = () => {
        if (typingIndicator) typingIndicator.remove();
        typingIndicator = null;
    };

    const showTypingIndicator = () => {
        typingIndicator = appendMessage('', 'bot');
        const bubble = typingIndicator.querySelector('.hms-chat-bubble');
        bubble.setAttribute('aria-label', 'Assistant is typing');
        bubble.innerHTML = '<span class="hms-chatbot-typing"><span></span><span></span><span></span></span>';
    };

    const greetingForLanguage = () => {
        const greetings = {
            'gu-IN': 'નમસ્તે! હું CarePlus Assistant છું. લક્ષણો, એપોઇન્ટમેન્ટ, ડૉક્ટર, બિલ અથવા હોસ્પિટલ સેવાઓ વિશે પૂછો.',
            'hi-IN': 'नमस्ते! मैं CarePlus Assistant हूँ। लक्षण, अपॉइंटमेंट, डॉक्टर, बिल या अस्पताल सेवाओं के बारे में पूछें।',
            'en-IN': 'Hi! I’m your CarePlus Assistant. Tell me your symptoms or ask about appointments, doctors, bills or hospital services.',
        };
        return greetings[langSelect ? langSelect.value : 'en-IN'] || greetings['en-IN'];
    };

    const resetConversation = () => {
        messagesBox.replaceChildren();
        appendMessage(greetingForLanguage(), 'bot');
        setStatus('For emergencies, call +91 79 4000 9111.');
    };

    const sendQuery = async (rawText) => {
        const query = (rawText || '').trim();
        if (!query || isSending) return;

        appendMessage(query, 'user');
        inputEl.value = '';
        inputEl.style.height = '';
        setBusy(true);
        setStatus('CarePlus AI is thinking…');
        showTypingIndicator();

        try {
            const response = await fetch(apiUrl, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': getCsrfToken(),
                },
                body: JSON.stringify({
                    message: query,
                    lang: langSelect ? langSelect.value : 'en-IN',
                }),
            });
            if (!response.ok) {
                const errorPayload = await response.json();
                const requestError = new Error(`Assistant request failed with status ${response.status}`);
                requestError.code = errorPayload.code;
                throw requestError;
            }

            const data = await response.json();
            if (typeof data.reply !== 'string' || !data.reply.trim()) {
                throw new Error('Assistant returned an empty reply');
            }
            removeTypingIndicator();
            appendMessage(data.reply, 'bot', data.actions);
            const speechStatus = speakText(data.reply);
            setStatus(speechStatus || 'For emergencies, call +91 79 4000 9111.');

            if (data.navigate_url && autoNavToggle && autoNavToggle.checked) {
                const target = new URL(data.navigate_url, window.location.origin);
                if (target.origin === window.location.origin && target.href !== window.location.href) {
                    setStatus('Opening the requested page…');
                    window.setTimeout(() => window.location.assign(target.href), 1400);
                }
            }
        } catch (error) {
            console.error('CarePlus assistant request failed:', error);
            removeTypingIndicator();
            const language = langSelect ? langSelect.value : 'en-IN';
            const errorMessages = {
                llm_not_configured: {
                    'gu-IN': 'AI જવાબો હજી સેટ નથી. Server પર OPENAI_API_KEY configure કરીને restart કરો.',
                    'hi-IN': 'AI जवाब अभी सेट नहीं हैं। Server पर OPENAI_API_KEY configure करके restart करें।',
                    'en-IN': 'AI answers are not configured. Set OPENAI_API_KEY on the server and restart it.',
                },
                rate_limited: {
                    'gu-IN': 'ઘણા પ્રશ્નો મોકલાયા છે. એક મિનિટ પછી ફરી પ્રયાસ કરો.',
                    'hi-IN': 'बहुत अधिक प्रश्न भेजे गए हैं। एक मिनट बाद फिर कोशिश करें।',
                    'en-IN': 'Too many questions were sent. Please wait a minute and try again.',
                },
                default: {
                    'gu-IN': 'કનેક્શન થઈ શક્યું નથી. કૃપા કરીને ફરી પ્રયાસ કરો.',
                    'hi-IN': 'कनेक्शन नहीं हो पाया। कृपया फिर से कोशिश करें।',
                    'en-IN': 'I couldn’t connect just now. Please try again.',
                },
            };
            const errorType = error && errorMessages[error.code] ? error.code : 'default';
            const localizedMessages = errorMessages[errorType];
            const localizedError = localizedMessages[language] || localizedMessages['en-IN'];
            appendMessage(localizedError, 'bot');
            setStatus(
                errorType === 'llm_not_configured' || errorType === 'rate_limited'
                    ? localizedError
                    : 'Assistant unavailable — please try again.',
            );
        } finally {
            setBusy(false);
            inputEl.focus();
        }
    };

    const closePanel = () => {
        panel.classList.add('d-none');
        launcher.setAttribute('aria-expanded', 'false');
        launcher.focus();
    };

    const openPanel = () => {
        panel.classList.remove('d-none');
        launcher.setAttribute('aria-expanded', 'true');
        if (messagesBox.children.length === 0) resetConversation();
        inputEl.focus();
    };

    launcher.addEventListener('click', () => {
        if (panel.classList.contains('d-none')) openPanel();
        else closePanel();
    });

    if (closeBtn) closeBtn.addEventListener('click', closePanel);
    if (clearBtn) clearBtn.addEventListener('click', resetConversation);

    if (expandBtn) {
        expandBtn.addEventListener('click', () => {
            const expanded = panel.classList.toggle('is-expanded');
            expandBtn.setAttribute('aria-pressed', String(expanded));
            expandBtn.setAttribute('aria-label', expanded ? 'Restore chat size' : 'Expand chat');
            expandBtn.title = expanded ? 'Restore chat size' : 'Expand chat';
            expandBtn.innerHTML = expanded
                ? '<i class="bi bi-arrows-angle-contract"></i>'
                : '<i class="bi bi-arrows-angle-expand"></i>';
        });
    }

    form.addEventListener('submit', (event) => {
        event.preventDefault();
        sendQuery(inputEl.value);
    });

    inputEl.addEventListener('input', () => {
        inputEl.style.height = 'auto';
        inputEl.style.height = `${Math.min(inputEl.scrollHeight, 100)}px`;
        updateSendButton();
    });

    inputEl.addEventListener('keydown', (event) => {
        if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
            event.preventDefault();
            sendQuery(inputEl.value);
        }
    });

    document.querySelectorAll('.hms-quick-chip').forEach((chip) => {
        chip.addEventListener('click', () => {
            if (chip.dataset.action === 'voice') {
                if (micBtn && !micBtn.disabled) micBtn.click();
                return;
            }
            if (chip.dataset.action === 'language') {
                if (langSelect) langSelect.focus();
                return;
            }
            sendQuery(chip.dataset.query);
        });
    });

    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape' && !panel.classList.contains('d-none')) closePanel();
    });

    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (SpeechRecognition && micBtn) {
        recognition = new SpeechRecognition();
        recognition.interimResults = true;
        recognition.maxAlternatives = 1;

        recognition.onstart = () => {
            isStartingRecognition = false;
            hasRecognitionError = false;
            hasRecognitionResult = false;
            if (recognitionStartTimer) window.clearTimeout(recognitionStartTimer);
            recognitionStartTimer = null;
            isListening = true;
            micBtn.classList.add('listening');
            setStatus(localizedStatus('listening'));
        };

        recognition.onresult = (event) => {
            const spokenText = Array.from(event.results, (result) => result[0].transcript)
                .join(' ')
                .replace(/\s+/g, ' ')
                .trim();
            if (!spokenText) return;

            const transcript = [recognitionBaseText, spokenText].filter(Boolean).join(' ');
            hasRecognitionResult = true;
            inputEl.value = transcript;
            inputEl.style.height = 'auto';
            inputEl.style.height = `${Math.min(inputEl.scrollHeight, 100)}px`;
            updateSendButton();
            const lastResult = event.results[event.results.length - 1];
            setStatus(lastResult.isFinal
                ? localizedStatus('heard', transcript)
                : localizedStatus('listening'));
            inputEl.focus();
        };

        recognition.onerror = (event) => {
            isStartingRecognition = false;
            hasRecognitionError = true;
            if (recognitionStartTimer) window.clearTimeout(recognitionStartTimer);
            recognitionStartTimer = null;
            const errorStatus = {
                'not-allowed': 'micDenied',
                'service-not-allowed': 'micDenied',
                'no-speech': 'noSpeech',
                'audio-capture': 'noMic',
            };
            setStatus(localizedStatus(errorStatus[event.error] || 'micDenied'));
        };

        recognition.onend = () => {
            isListening = false;
            isStartingRecognition = false;
            micBtn.classList.remove('listening');
            if (!hasRecognitionError && !hasRecognitionResult) {
                setStatus(localizedStatus('noSpeech'));
            }
        };

        micBtn.addEventListener('click', () => {
            if ('speechSynthesis' in window) window.speechSynthesis.cancel();
            if (isListening) {
                recognition.stop();
                return;
            }
            if (isStartingRecognition) return;
            isStartingRecognition = true;
            hasRecognitionError = false;
            hasRecognitionResult = false;
            recognitionBaseText = inputEl.value.trim();
            recognition.lang = langSelect ? langSelect.value : 'en-IN';
            setStatus(localizedStatus('requestingMic'));
            try {
                recognition.start();
                recognitionStartTimer = window.setTimeout(() => {
                    if (!isStartingRecognition) return;
                    isStartingRecognition = false;
                    setStatus(localizedStatus('micDenied'));
                }, 6000);
            } catch (error) {
                isStartingRecognition = false;
                console.error('CarePlus microphone could not start:', error);
                setStatus(error.name === 'NotFoundError'
                    ? localizedStatus('noMic')
                    : localizedStatus('micDenied'));
            }
        });
        if (langSelect) {
            langSelect.addEventListener('change', () => {
                recognition.lang = langSelect.value;
                setStatus(`${languageName()} selected for voice input and replies.`);
            });
        }
    } else if (micBtn) {
        micBtn.disabled = true;
        micBtn.title = 'Voice input is not supported in this browser';
        setStatus('Voice input is unavailable in this browser. You can type your message.');
    }

    if (langSelect && !recognition) {
        langSelect.addEventListener('change', () => {
            setStatus(`${languageName()} selected. Replies will use this language when available.`);
        });
    }

    updateSendButton();
});
