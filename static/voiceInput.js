export default class VoiceInput {
  constructor(options) {
    this.buttonElement = options.buttonElement;
    this.lang = options.lang || 'tr-TR';
    this.onText = options.onText || (() => {});
    this.onInterimText = options.onInterimText || (() => {});
    
    this.isRecording = false;
    this.recognition = null;

    this.initRecognition();
    this.bindEvents();
  }

  initRecognition() {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
      console.warn("Tarayıcınız SpeechRecognition API'sini desteklemiyor.");
      if (this.buttonElement) {
        this.buttonElement.style.display = 'none';
      }
      return;
    }

    this.recognition = new SpeechRecognition();
    this.recognition.continuous = false;
    this.recognition.interimResults = true;
    this.recognition.lang = this.lang;

    this.recognition.onresult = (event) => {
      let interimTranscript = '';
      let finalTranscript = '';

      for (let i = event.resultIndex; i < event.results.length; ++i) {
        if (event.results[i].isFinal) {
          finalTranscript += event.results[i][0].transcript;
        } else {
          interimTranscript += event.results[i][0].transcript;
        }
      }

      if (interimTranscript) this.onInterimText(interimTranscript);
      if (finalTranscript) {
        this.onText(finalTranscript);
        this.stop();
      }
    };

    this.recognition.onerror = (event) => {
      console.error('Ses tanıma hatası:', event.error);
      this.stop();
    };

    this.recognition.onend = () => {
      this.stop();
    };
  }

  bindEvents() {
    if (!this.buttonElement || !this.recognition) return;
    
    this.buttonElement.addEventListener('click', () => {
      if (this.isRecording) {
        this.stop();
      } else {
        this.start();
      }
    });
  }

  start() {
    if (!this.recognition) return;
    this.isRecording = true;
    this.buttonElement.classList.add('is-recording');
    this.recognition.start();
  }

  stop() {
    if (!this.recognition) return;
    this.isRecording = false;
    if (this.buttonElement) {
      this.buttonElement.classList.remove('is-recording');
    }
    try {
      this.recognition.stop();
    } catch(e) {}
  }
}
