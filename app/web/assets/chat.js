(() => {
  const form = document.querySelector('#chat-form');
  const input = document.querySelector('#message');
  const messages = document.querySelector('#messages');
  const suggestions = document.querySelector('#suggestions');
  const status = document.querySelector('#status');
  const send = document.querySelector('#send');
  const languageToggle = document.querySelector('#language-toggle');
  const intro = document.querySelector('#intro-screen');
  const key = 'rixos-concierge-conversation';
  const languageKey = 'rixos-concierge-language';
  let conversationId = localStorage.getItem(key);
  let uiLanguage = localStorage.getItem(languageKey) || 'en';
  let busy = false;
  let activeController = null;
  let conversationGeneration = 0;
  const REQUEST_TIMEOUT_MS = 90000;
  const copy = {
    en: {
      skip: 'Skip animation', online: 'HERE TO HELP', newChat: 'New conversation', guide: 'YOUR PERSONAL GUIDE',
      title: 'Guest Concierge', subtitle: 'Ask us anything about your Rixos stay.',
      storyEyebrow: 'YOUR STAY, THOUGHTFULLY CONSIDERED', storyTitle: 'Discover a stay<br>that stays with you.',
      storyIntro: 'From the Mediterranean coast to the Red Sea, find the details that make your next escape exceptional.',
      ornament: 'A WARM WELCOME', storyFoot: 'THE RIXOS EXPERIENCE', messageLabel: 'Your message',
      placeholder: '???????? ???????????????', send: '?????????? ??????????????', disclaimer: '\u064a\u0633\u0627\u0639\u062f\u0643 \u0627\u0644\u0645\u0631\u0627\u0641\u0642 \u0641\u064a \u0645\u0639\u0644\u0648\u0645\u0627\u062a \u0627\u0644\u0641\u0646\u0627\u062f\u0642 \u0648\u0627\u0644\u063a\u0631\u0641 \u0648\u0627\u0644\u062e\u062f\u0645\u0627\u062a \u0648\u0627\u0644\u0623\u0633\u0639\u0627\u0631 \u0627\u0644\u0623\u0633\u0627\u0633\u064a\u0629 \u0627\u0644\u0627\u0633\u062a\u0631\u0634\u0627\u062f\u064a\u0629.',
      welcome: "Welcome. I'm your Rixos Guest Concierge. I can help you explore our hotels in Egypt, discover rooms and facilities, and ask about indicative base prices. How may I help you today?",
      typing: 'Finding the right information', timeout: 'The concierge is taking longer than expected. Please try again.',
      network: 'Connection unavailable. Please check your connection and try again.', generic: "I couldn't complete that request just now. Please try again shortly.",
      invalid: 'The concierge returned an invalid response.'
    },
    ar: {
      skip: 'تخطي المقدمة', online: 'نحن هنا لمساعدتك', newChat: 'محادثة جديدة', guide: 'مساعدك الشخصي',
      title: 'مساعد النزلاء', subtitle: 'اسألنا عن إقامتك في ريكسوس.',
      storyEyebrow: 'إقامة مدروسة بعناية', storyTitle: 'اكتشف إقامةً<br>تبقى في ذاكرتك.',
      storyIntro: 'من ساحل البحر المتوسط إلى البحر الأحمر، اكتشف التفاصيل التي تجعل عطلتك القادمة استثنائية.',
      ornament: 'أهلًا وسهلًا', storyFoot: 'تجربة ريكسوس', messageLabel: 'رسالتك',
      placeholder: '???????? ???????????????', send: '?????????? ??????????????', disclaimer: '\u064a\u0633\u0627\u0639\u062f\u0643 \u0627\u0644\u0645\u0631\u0627\u0641\u0642 \u0641\u064a \u0645\u0639\u0644\u0648\u0645\u0627\u062a \u0627\u0644\u0641\u0646\u0627\u062f\u0642 \u0648\u0627\u0644\u063a\u0631\u0641 \u0648\u0627\u0644\u062e\u062f\u0645\u0627\u062a \u0648\u0627\u0644\u0623\u0633\u0639\u0627\u0631 \u0627\u0644\u0623\u0633\u0627\u0633\u064a\u0629 \u0627\u0644\u0627\u0633\u062a\u0631\u0634\u0627\u062f\u064a\u0629.',
      welcome: '\u0645\u0631\u062d\u0628\u064b\u0627\u060c \u064a\u0645\u0643\u0646\u0646\u064a \u0645\u0633\u0627\u0639\u062f\u062a\u0643 \u0641\u064a \u0627\u0633\u062a\u0643\u0634\u0627\u0641 \u0641\u0646\u0627\u062f\u0642\u0646\u0627 \u0648\u0627\u0644\u062a\u0639\u0631\u0641 \u0639\u0644\u0649 \u0627\u0644\u063a\u0631\u0641 \u0648\u0627\u0644\u0645\u0631\u0627\u0641\u0642 \u0648\u0627\u0644\u062e\u062f\u0645\u0627\u062a \u0648\u0627\u0644\u0623\u0633\u0639\u0627\u0631 \u0627\u0644\u0623\u0633\u0627\u0633\u064a\u0629 \u0627\u0644\u0627\u0633\u062a\u0631\u0634\u0627\u062f\u064a\u0629. \u0643\u064a\u0641 \u0623\u0633\u0627\u0639\u062f\u0643 \u0627\u0644\u064a\u0648\u0645\u061f',
      typing: 'أبحث عن المعلومات المناسبة', timeout: 'استغرق الرد وقتًا أطول من المتوقع. يرجى المحاولة مجددًا.',
      network: 'الاتصال غير متاح. تحقق من اتصالك ثم حاول مجددًا.', generic: 'تعذر إكمال طلبك الآن. يرجى المحاولة بعد قليل.',
      invalid: 'وصل رد غير صالح من المرافق.'
    }
  };
  const direction = text => /[\u0600-\u06ff]/.test(text) ? 'rtl' : 'ltr';
  const labels = (lang = uiLanguage) => copy[lang];

  function setLanguage(lang, { updateDirection = true } = {}) {
    uiLanguage = lang === 'ar' ? 'ar' : 'en';
    localStorage.setItem(languageKey, uiLanguage);
    const t = labels();
    document.documentElement.lang = uiLanguage;
    document.documentElement.dir = uiLanguage === 'ar' ? 'rtl' : 'ltr';
    const skipIntroButton = document.querySelector('#skip-intro');
    if (skipIntroButton) skipIntroButton.textContent = t.skip;
    document.querySelector('#online-label').textContent = t.online;
    document.querySelector('#new-chat-label').textContent = t.newChat;
    document.querySelector('#new-chat').title = t.newChat;
    document.querySelector('#language-toggle').textContent = uiLanguage === 'ar' ? 'English' : 'العربية';
    document.querySelector('#language-toggle').setAttribute('aria-label', uiLanguage === 'ar' ? 'Switch interface to English' : 'تغيير لغة الواجهة إلى الإنجليزية');
    document.querySelector('#guide-label').textContent = t.guide;
    document.querySelector('#chat-title').textContent = t.title;
    document.querySelector('#chat-subtitle').textContent = t.subtitle;
    document.querySelector('#story-eyebrow').textContent = t.storyEyebrow;
    document.querySelector('#story-title').innerHTML = t.storyTitle;
    document.querySelector('#story-intro').textContent = t.storyIntro;
    document.querySelector('#welcome-ornament').textContent = t.ornament;
    document.querySelector('#story-foot-label').textContent = t.storyFoot;
    document.querySelector('#message-label').textContent = t.messageLabel;
    input.placeholder = t.placeholder;
    send.setAttribute('aria-label', t.send);
    document.querySelector('#disclaimer').textContent = t.disclaimer;
    suggestions.querySelectorAll('button').forEach(button => { button.textContent = button.dataset[uiLanguage]; });
    if (updateDirection) {
      input.dir = uiLanguage === 'ar' ? 'rtl' : 'ltr';
      document.querySelector('.concierge').dir = uiLanguage === 'ar' ? 'rtl' : 'ltr';
    }
    const introTitle = intro.querySelector('.intro-title');
    const introCaption = intro.querySelector('.intro-caption');
    introTitle.textContent = introTitle.dataset[uiLanguage];
    introCaption.textContent = introCaption.dataset[uiLanguage];
  }

  function scrollToLatest() {
    requestAnimationFrame(() => { messages.scrollTop = messages.scrollHeight; });
  }

  function addMessage(text, who) {
    const bubble = document.createElement('article');
    bubble.className = `message ${who}`;
    bubble.dir = direction(text);
    if (who === 'assistant') {
      const label = document.createElement('div');
      label.className = 'label';
      label.textContent = uiLanguage === 'ar' ? 'مساعد النزلاء' : 'GUEST CONCIERGE';
      const body = document.createElement('p');
      body.textContent = text;
      bubble.append(label, body);
    } else {
      bubble.textContent = text;
    }
    messages.append(bubble);
    scrollToLatest();
    return bubble;
  }

  function setBusy(isBusy) {
    busy = isBusy;
    send.disabled = isBusy;
    input.disabled = isBusy;
    form.setAttribute('aria-busy', String(isBusy));
  }

  function welcome() { addMessage(labels().welcome, 'assistant'); }

  function dismissIntro() {
    if (!intro || intro.classList.contains('dismissed')) return;
    intro.classList.add('dismissed');
    sessionStorage.setItem('rixos-concierge-intro-seen', '1');
    window.setTimeout(() => intro.remove(), 850);
  }

  async function fetchWithTimeout(url, options = {}, timeoutMs = REQUEST_TIMEOUT_MS) {
    if (activeController) { try { activeController.abort(); } catch (_) {} }
    const controller = new AbortController();
    activeController = controller;
    const timer = window.setTimeout(() => controller.abort(), timeoutMs);
    try { return await fetch(url, { ...options, signal: controller.signal }); }
    finally {
      window.clearTimeout(timer);
      if (activeController === controller) activeController = null;
    }
  }

  async function restore() {
    if (!conversationId) return welcome();
    const restoreGeneration = conversationGeneration;
    try {
      const response = await fetchWithTimeout(`/chat/${encodeURIComponent(conversationId)}/messages`, {}, 15000);
      if (!response.ok) throw new Error('restore-failed');
      const data = await response.json();
      if (restoreGeneration !== conversationGeneration) return;
      if (!data.messages?.length) return welcome();
      data.messages.forEach(item => {
        if (item.sender_type === 'CUSTOMER') setLanguage(direction(item.content) === 'rtl' ? 'ar' : 'en');
        addMessage(item.content, item.sender_type === 'CUSTOMER' ? 'user' : 'assistant');
      });
    } catch (error) {
      console.error('Unable to restore chat history', error);
      if (restoreGeneration !== conversationGeneration) return;
      localStorage.removeItem(key);
      conversationId = null;
      welcome();
    }
  }

  function errorMessage(error) {
    if (error?.name === 'AbortError') return labels().timeout;
    if (error?.message === 'Failed to fetch' || error?.message === 'NetworkError when attempting to fetch resource.') return labels().network;
    if (typeof error?.message === 'string' && error.message.trim() && error.message !== 'restore-failed') return error.message;
    return labels().generic;
  }

  async function submit(text) {
    if (busy || !text.trim()) return;
    // Preserve the exact textarea contents in the request and in the chat.
    const question = text;
    const requestGeneration = conversationGeneration;
    setBusy(true);
    let typing = null;
    try {
      setLanguage(direction(question) === 'rtl' ? 'ar' : 'en');
      dismissIntro();
      status.textContent = '';
      suggestions.hidden = true;
      addMessage(question, 'user');
      input.value = '';
      input.style.height = 'auto';
      typing = document.createElement('div');
      typing.className = 'typing';
      typing.dir = document.documentElement.dir;
      typing.textContent = labels().typing;
      messages.append(typing);
      scrollToLatest();

      let response = await fetchWithTimeout('/chat/', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: question, conversation_id: conversationId })
      });
      if (response.status === 404 && conversationId) {
        conversationId = null;
        localStorage.removeItem(key);
        response = await fetchWithTimeout('/chat/', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ message: question, conversation_id: null })
        });
      }
      let data = null;
      try { data = await response.json(); } catch (_) { data = null; }
      if (!response.ok) {
        const detail = typeof data?.detail === 'string' ? data.detail : labels().generic;
        throw new Error(detail);
      }
      if (!data || typeof data.reply !== 'string') throw new Error(labels().invalid);
      if (requestGeneration !== conversationGeneration) return;
      conversationId = data.conversation_id;
      localStorage.setItem(key, conversationId);
      addMessage(data.reply, 'assistant');
    } catch (error) {
      console.error('Chat request failed', error);
      if (requestGeneration === conversationGeneration) {
        try { addMessage(errorMessage(error), 'assistant'); }
        catch (renderError) { console.error('Unable to display chat error', renderError); }
        status.textContent = error?.name === 'AbortError' ? labels().timeout : '';
      }
    } finally {
      typing?.remove();
      if (requestGeneration === conversationGeneration) {
        setBusy(false);
        try { input.focus(); } catch (focusError) { console.error('Unable to focus chat input', focusError); }
      }
    }
  }

  form.addEventListener('submit', event => {
    event.preventDefault();
    void submit(input.value).catch(error => {
      console.error('Unexpected chat submission failure', error);
      status.textContent = errorMessage(error);
      setBusy(false);
    });
  });
  input.addEventListener('input', () => { input.style.height = 'auto'; input.style.height = `${Math.min(input.scrollHeight, 120)}px`; });
  input.addEventListener('keydown', event => {
    if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); if (!busy) form.requestSubmit(); }
  });
  suggestions.addEventListener('click', event => { if (event.target.tagName === 'BUTTON') submit(event.target.textContent); });
  languageToggle.addEventListener('click', () => setLanguage(uiLanguage === 'ar' ? 'en' : 'ar'));
  document.querySelector('#skip-intro').addEventListener('click', dismissIntro);
  document.querySelector('#new-chat').addEventListener('click', () => {
    conversationGeneration += 1;
    if (activeController) { try { activeController.abort(); } catch (_) {} }
    localStorage.removeItem(key);
    conversationId = null;
    messages.replaceChildren();
    suggestions.hidden = false;
    status.textContent = '';
    setBusy(false);
    welcome();
  });
  setLanguage(uiLanguage);
  if (sessionStorage.getItem('rixos-concierge-intro-seen')) dismissIntro();
  else window.setTimeout(dismissIntro, 3200);
  restore();
})();
