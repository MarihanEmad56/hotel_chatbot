from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_chat_form_submits_input_and_prevents_page_navigation():
    source = (ROOT / "app/web/assets/chat.js").read_text(encoding="utf-8")
    html = (ROOT / "app/web/index.html").read_text(encoding="utf-8")

    assert 'form.addEventListener(\'submit\'' in source
    assert "event.preventDefault();" in source
    assert "submit(input.value).catch(error =>" in source
    assert '<form id="chat-form"' in html
    assert 'id="send" class="send" aria-label="Send message" type="submit"' in html
    assert 'id="message" rows="1" maxlength="4000"' in html


def test_enter_submits_once_and_shift_enter_keeps_multiline_behavior():
    source = (ROOT / "app/web/assets/chat.js").read_text(encoding="utf-8")

    assert "input.addEventListener('keydown'" in source
    assert "event.key === 'Enter' && !event.shiftKey" in source
    assert "event.preventDefault(); if (!busy) form.requestSubmit();" in source


def test_frontend_posts_schema_payload_and_displays_success_and_failures():
    source = (ROOT / "app/web/assets/chat.js").read_text(encoding="utf-8")

    assert "fetchWithTimeout('/chat/'" in source
    assert "method: 'POST'" in source
    assert "'Content-Type': 'application/json'" in source
    assert "JSON.stringify({ message: question, conversation_id: conversationId })" in source
    assert "if (!response.ok)" in source
    assert "response.status === 404 && conversationId" in source
    assert "errorMessage(error)" in source
    assert "if (!data || typeof data.reply !== 'string')" in source
    assert "addMessage(data.reply, 'assistant')" in source
    assert "finally {\n      typing?.remove();" in source
    assert "requestGeneration === conversationGeneration" in source
    assert "setBusy(false);" in source


def test_busy_state_only_disables_controls_during_request():
    source = (ROOT / "app/web/assets/chat.js").read_text(encoding="utf-8")

    assert "if (busy || !text.trim()) return;" in source
    assert "const question = text;" in source
    assert "setBusy(true);" in source
    assert "send.disabled = isBusy;" in source
    assert "input.disabled = isBusy;" in source
    assert "setBusy(false);" in source


def test_language_update_after_intro_is_removed_does_not_break_submission():
    source = (ROOT / "app/web/assets/chat.js").read_text(encoding="utf-8")
    html = (ROOT / "app/web/index.html").read_text(encoding="utf-8")

    assert "const skipIntroButton = document.querySelector('#skip-intro');" in source
    assert "if (skipIntroButton) skipIntroButton.textContent = t.skip;" in source
    assert "/assets/chat.js?v=20261127.1" in html


def test_exact_text_is_displayed_and_posted_and_failure_releases_controls():
    source = (ROOT / "app/web/assets/chat.js").read_text(encoding="utf-8")
    backend = (ROOT / "app/services/chat_service.py").read_text(encoding="utf-8")
    assert "addMessage(question, 'user');" in source
    assert "JSON.stringify({ message: question, conversation_id: conversationId })" in source
    assert "addMessage(errorMessage(error), 'assistant')" in source
    assert "finally {\n      typing?.remove();" in source
    assert "requestGeneration === conversationGeneration" in source
    assert "message = message.strip()" not in backend
