/* TWIGGY GENIE - VOICE V2 */

(function () {
    "use strict";

    const composer = document.getElementById("chatForm");
    const message = document.getElementById("message");

    if (!composer || !message ||
        document.getElementById("genieVoiceToolbar")) return;

    const Recognition =
        window.SpeechRecognition ||
        window.webkitSpeechRecognition;

    const canSpeak =
        "speechSynthesis" in window &&
        "SpeechSynthesisUtterance" in window;

    let activeRecognition = null;
    let autoSpeak = false;
    let lastReply = "";
    let currentSpeech = null;

    // ==========================================
    // VOICE INTERFACE DESIGN
    // ==========================================

    const style = document.createElement("style");

    style.textContent = `
        #genieVoiceToolbar {
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            gap: 8px;
            margin: 0 0 10px;
        }

        #genieVoiceToolbar .voice-mic {
            display: flex;
            align-items: center;
            gap: 10px;
            min-height: 56px;
            padding: 8px 16px;
            border: 0;
            border-radius: 28px;
            background: #274c37;
            color: white;
            font-weight: 750;
            font-size: 14px;
            cursor: pointer;
            transition: background .2s, transform .2s;
        }

        #genieVoiceToolbar .voice-mic:hover {
            background: #376b4d;
            transform: translateY(-1px);
        }

        #genieVoiceToolbar .mic-icon {
            font-size: 27px;
            line-height: 1;
        }

        #genieVoiceToolbar .voice-mic.listening {
            background: #ce3e36;
            animation: genieVoicePulse 1.4s infinite;
        }

        @keyframes genieVoicePulse {
            0% {
                box-shadow: 0 0 0 0 #ce3e3650;
            }
            100% {
                box-shadow: 0 0 0 12px #ce3e3600;
            }
        }

        #genieVoiceToolbar select,
        #genieVoiceToolbar input {
            border: 1px solid #dce0d5;
            background: #fff;
            border-radius: 10px;
            font-size: 13px;
            padding: 10px;
            min-height: 42px;
            max-width: 100%;
            color: #24352a;
        }

        #genieVoiceToolbar button:focus-visible,
        #genieVoiceToolbar select:focus-visible,
        #genieVoiceToolbar input:focus-visible {
            outline: 3px solid #99bc9f;
            outline-offset: 2px;
        }

        #genieVoiceToolbar button:disabled {
            opacity: .5;
            cursor: not-allowed;
            animation: none;
        }

        #genieVoiceToolbar .voice-status {
            flex-basis: 100%;
            font-size: 12px;
            color: #68766b;
            overflow-wrap: anywhere;
        }

        @media(max-width: 600px) {
            #genieVoiceToolbar .voice-mic {
                min-height: 52px;
                padding: 8px 12px;
            }

            #genieVoiceToolbar select {
                flex: 1;
                min-width: 120px;
            }
        }

        @media(prefers-reduced-motion: reduce) {
            #genieVoiceToolbar .voice-mic {
                animation: none !important;
                transition: none !important;
            }
        }
    `;

    document.head.append(style);

    // ==========================================
    // CREATE VOICE TOOLBAR
    // ==========================================

    const toolbar = document.createElement("div");
    toolbar.id = "genieVoiceToolbar";

    const status = document.createElement("span");

    status.className = "voice-status";
    status.setAttribute("aria-live", "polite");

    status.textContent = Recognition
        ? "Tap the microphone to speak. Your browser may use an online speech service."
        : "Voice input is unavailable. You can still type.";

    // ==========================================
    // MULTILINGUAL VOICE INPUT
    // ==========================================

    const language = document.createElement("select");

    language.setAttribute(
        "aria-label",
        "Voice input language"
    );

    const languages = [
        ["en-IN", "English / Hinglish"],
        ["hi-IN", "Hindi — हिन्दी"],
        ["pa-IN", "Punjabi — ਪੰਜਾਬੀ"],
        ["bn-IN", "Bengali — বাংলা"],
        ["mr-IN", "Marathi — मराठी"],
        ["gu-IN", "Gujarati — ગુજરાતી"],
        ["ta-IN", "Tamil — தமிழ்"],
        ["te-IN", "Telugu — తెలుగు"],
        ["kn-IN", "Kannada — ಕನ್ನಡ"],
        ["ml-IN", "Malayalam — മലയാളം"],
        ["ur-IN", "Urdu — اردو"],
        ["or-IN", "Odia"],
        ["ne-NP", "Nepali"],
        ["en-US", "English (US)"],
        ["fr-FR", "French"],
        ["es-ES", "Spanish"],
        ["de-DE", "German"],
        ["ar-SA", "Arabic"],
        ["zh-CN", "Chinese"],
        ["ja-JP", "Japanese"],
        ["ko-KR", "Korean"],
        ["ru-RU", "Russian"],
        ["pt-BR", "Portuguese"],
        ["other", "Other language…"]
    ];

    for (const [value, label] of languages) {

        const option = document.createElement("option");

        option.value = value;
        option.textContent = label;

        language.append(option);
    }

    // Custom language option.

    const customLanguage = document.createElement("input");

    customLanguage.type = "text";

    customLanguage.placeholder =
        "Language code (e.g. it-IT)";

    customLanguage.setAttribute(
        "aria-label",
        "Custom language code"
    );

    customLanguage.hidden = true;

    language.addEventListener("change", () => {

        customLanguage.hidden =
            language.value !== "other";

        if (!customLanguage.hidden) {
            customLanguage.focus();
        }
    });

    // ==========================================
    // CREATE BUTTONS
    // ==========================================

    function control(label, action) {

        const b = document.createElement("button");

        b.type = "button";
        b.className = "outline-button";
        b.textContent = label;

        b.addEventListener("click", action);

        return b;
    }

    const listen = control("", toggleListening);

    listen.className = "voice-mic";

    const icon = document.createElement("span");

    icon.className = "mic-icon";
    icon.textContent = "🎙";
    icon.setAttribute("aria-hidden", "true");

    const micLabel = document.createElement("span");

    micLabel.textContent = "Tap to speak";

    listen.append(icon, micLabel);

    listen.setAttribute("aria-pressed", "false");

    const speaker = control(
        "Speak replies: Off",
        toggleSpeech
    );

    speaker.setAttribute("aria-pressed", "false");

    const read = control("Read reply", () => {

        if (currentSpeech) {
            stopSpeech();
        } else {
            speak(lastReply);
        }
    });

    listen.disabled = !Recognition;
    language.disabled = !Recognition;
    speaker.disabled = !canSpeak;
    read.disabled = true;

    toolbar.append(
        listen,
        language,
        customLanguage,
        speaker,
        read,
        status
    );

    composer.insertAdjacentElement(
        "beforebegin",
        toolbar
    );

    // ==========================================
    // MICROPHONE ANIMATION
    // ==========================================

    function setListening(active, label) {

        listen.classList.toggle("listening", active);

        listen.setAttribute(
            "aria-pressed",
            String(active)
        );

        micLabel.textContent = label ||
            (active ? "Stop listening" : "Tap to speak");

        language.disabled = active || !Recognition;
        customLanguage.disabled = active;

        read.disabled =
            active || !canSpeak || !lastReply;
    }

    // ==========================================
    // STOP SPOKEN RESPONSES
    // ==========================================

    function stopSpeech() {

        currentSpeech = null;

        if (canSpeak) {
            window.speechSynthesis.cancel();
        }

        read.textContent = "Read reply";

        read.disabled =
            !!activeRecognition ||
            !canSpeak ||
            !lastReply;
    }

    // ==========================================
    // DETECT REPLY SCRIPT FOR VOICE OUTPUT
    // ==========================================

    function replyLanguage(text) {

        const scripts = [
            [/\p{Script=Gurmukhi}/u, "pa-IN"],
            [/\p{Script=Bengali}/u, "bn-IN"],
            [/\p{Script=Gujarati}/u, "gu-IN"],
            [/\p{Script=Tamil}/u, "ta-IN"],
            [/\p{Script=Telugu}/u, "te-IN"],
            [/\p{Script=Kannada}/u, "kn-IN"],
            [/\p{Script=Malayalam}/u, "ml-IN"],
            [/\p{Script=Oriya}/u, "or-IN"],
            [/\p{Script=Hangul}/u, "ko-KR"],
            [
                /[\p{Script=Hiragana}\p{Script=Katakana}]/u,
                "ja-JP"
            ],
            [/\p{Script=Han}/u, "zh-CN"],
            [/\p{Script=Cyrillic}/u, "ru-RU"],
            [
                /\p{Script=Arabic}/u,
                language.value === "ur-IN"
                    ? "ur-IN"
                    : "ar-SA"
            ],
            [
                /\p{Script=Devanagari}/u,
                ["mr-IN", "ne-NP"].includes(language.value)
                    ? language.value
                    : "hi-IN"
            ]
        ];

        for (const [pattern, locale] of scripts) {

            if (pattern.test(text)) {
                return locale;
            }
        }

        return "en-IN";
    }

    // ==========================================
    // TEXT TO SPEECH
    // ==========================================

    function speak(text) {

        if (!canSpeak || !text || activeRecognition) {
            return;
        }

        stopSpeech();

        const spoken = text
            .replace(
                /ORD-[A-Za-z0-9_-]+/g,
                "order reference shown on screen"
            )
            .replace(
                /₹\s*(\d+)/g,
                "$1 rupees"
            );

        const utterance =
            new SpeechSynthesisUtterance(spoken);

        utterance.lang = replyLanguage(spoken);
        utterance.rate = 0.95;

        const voices =
            window.speechSynthesis.getVoices();

        const locale = utterance.lang.toLowerCase();

        const voice = voices.find(
            v => v.lang.toLowerCase() === locale
        ) || voices.find(
            v => v.lang.toLowerCase().split("-")[0] ===
                locale.split("-")[0]
        );

        if (voice) {
            utterance.voice = voice;
        }

        currentSpeech = utterance;

        read.textContent = "Stop voice";
        read.disabled = false;

        function finished() {

            if (currentSpeech === utterance) {

                currentSpeech = null;

                read.textContent = "Read reply";
            }
        }

        utterance.onend = finished;
        utterance.onerror = finished;

        try {

            window.speechSynthesis.speak(utterance);

        } catch (_) {

            finished();

            status.textContent =
                "Voice reply unavailable. Please read the reply.";
        }
    }

    // ==========================================
    // AUTO SPEAK ON / OFF
    // ==========================================

    function toggleSpeech() {

        if (!canSpeak) return;

        autoSpeak = !autoSpeak;

        speaker.textContent =
            "Speak replies: " +
            (autoSpeak ? "On" : "Off");

        speaker.setAttribute(
            "aria-pressed",
            String(autoSpeak)
        );

        if (!autoSpeak) {
            stopSpeech();
        }
    }

    // ==========================================
    // ABORT MICROPHONE INPUT
    // ==========================================

    function abortListening() {

        if (!activeRecognition) return;

        const old = activeRecognition;

        activeRecognition = null;

        try {
            old.abort();
        } catch (_) {}

        setListening(false);

        status.textContent = "Voice input stopped.";
    }

    // ==========================================
    // SPEECH TO TEXT
    // ==========================================

    function toggleListening() {

        if (!Recognition) return;

        if (activeRecognition) {

            try {

                activeRecognition.stop();

                status.textContent =
                    "Finishing transcript…";

            } catch (_) {

                abortListening();
            }

            return;
        }

        if (!guard()) return;

        let locale = language.value;

        if (locale === "other") {

            try {

                locale = Intl.getCanonicalLocales(
                    customLanguage.value.trim()
                )[0];

                if (!locale) {
                    throw new Error("Empty language");
                }

            } catch (_) {

                status.textContent =
                    "Enter a valid language code, such as it-IT.";

                return;
            }
        }

        stopSpeech();

        const recognition = new Recognition();

        recognition.lang = locale;
        recognition.continuous = false;
        recognition.interimResults = true;

        let finalText = "";

        activeRecognition = recognition;

        setListening(true, "Starting…");

        status.textContent =
            "Allow microphone access if requested.";

        recognition.onstart = () => {

            if (activeRecognition !== recognition) return;

            setListening(true);

            status.textContent =
                "Listening… Speak now.";
        };

        recognition.onresult = event => {

            if (activeRecognition !== recognition) return;

            const results = Array.from(event.results);

            finalText = results
                .filter(r => r.isFinal)
                .map(r => r[0].transcript)
                .join(" ");

            const interim = results
                .filter(r => !r.isFinal)
                .map(r => r[0].transcript)
                .join(" ");

            status.textContent =
                (finalText + " " + interim).trim() ||
                "Listening…";
        };

        recognition.onerror = event => {

            if (activeRecognition !== recognition) return;

            activeRecognition = null;

            setListening(false);

            status.textContent =
                event.error === "not-allowed"
                    ? "Microphone permission denied. Allow access or type."
                    : "Voice input unavailable (" +
                        event.error +
                        "). Try typing.";
        };

        recognition.onend = () => {

            if (activeRecognition !== recognition) return;

            activeRecognition = null;

            setListening(false);

            if (finalText.trim()) {

                
const transcript = [
    message.value.trim(),
    finalText.trim()
].filter(Boolean).join(" ");

message.value = (
    locale.toLowerCase().startsWith("en-") ||
    /^translate\s*:/i.test(transcript)
) ? transcript : "Translate: " + transcript;


                message.dispatchEvent(
                    new Event("input", {
                        bubbles: true
                    })
                );

                message.focus();

                status.textContent =
                    "Review the transcript, then press Send.";

            } else {

                status.textContent =
                    "No speech detected. Try again or type.";
            }
        };

        try {

            recognition.start();

        } catch (_) {

            abortListening();

            status.textContent =
                "Microphone could not start. Try typing.";
        }
    }

    // ==========================================
    // CONNECT VOICE WITH GENIE CHATBOT
    // ==========================================

    const previousStream = stream;

    stream = async function(path, options, onEvent) {

        if (path === "/api/chat") {

            abortListening();

            stopSpeech();
        }

        return previousStream(
            path,
            options,
            event => {

                onEvent(event);

                if (
                    path === "/api/chat" &&
                    event.type === "done"
                ) {

                    lastReply = String(
                        event.result?.reply || ""
                    );

                    read.disabled =
                        !canSpeak || !lastReply;

                    if (autoSpeak) {
                        speak(lastReply);
                    }
                }
            }
        );
    };

    // ==========================================
    // CLEANUP
    // ==========================================

    window.addEventListener("pagehide", () => {

        abortListening();

        stopSpeech();
    });

    console.log(
        "Twiggy Genie voice V2 loaded successfully."
    );

})();


/* TWIGGY MULTILINGUAL V1 */

(function () {

    "use strict";

    const previous = stream;

    stream = async function(path, options, onEvent) {

        let translated = "";

        const result = await previous(
            path,
            options,
            event => {

                onEvent(event);

                if (
                    path === "/api/chat" &&
                    event.type === "done"
                ) {
                    translated =
                        event.result?.translated_text || "";
                }
            }
        );

        if (translated) {

            const input =
                document.getElementById("message");

            if (input && !input.value.trim()) {

                input.value = translated;

                input.dispatchEvent(
                    new Event("input", {
                        bubbles: true
                    })
                );

                input.focus();
            }
        }

        return result;
    };

})();
