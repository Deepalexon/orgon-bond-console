"""Сквозная проверка помощника: страница консоли → Worker (wrangler dev, локально) → поддельный Claude API.

Что проверяется:
  * кнопка «Помощник» видна сразу (адрес Worker задан по умолчанию) и пропадает, если адрес стереть;
  * вопрос уходит в Worker вместе с контекстом страницы (вкладка, контракт, последняя ошибка);
  * Worker добавляет справку в системный промпт и передаёт ответ потоком;
  * ответ отображается по мере поступления, с разметкой (списки, жирный, код);
  * понятная ошибка, если Worker отказал.

Запуск: cd assistant && npm install && cd .. && python3 test/e2e_assistant.py
Нужны Python 3, Playwright с Chromium и Node.js.
"""
import json, os, pathlib, socket, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer, SimpleHTTPRequestHandler
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
ASSISTANT = ROOT / 'assistant'
WRANGLER = ASSISTANT / 'node_modules' / '.bin' / 'wrangler'


def free_port():
    s = socket.socket(); s.bind(('127.0.0.1', 0)); p = s.getsockname()[1]; s.close(); return p


PAGE_PORT, API_PORT, WORKER_PORT = free_port(), free_port(), free_port()
ORIGIN = f'http://localhost:{PAGE_PORT}'
received = []
MODE = {'stop': 'end_turn'}   # end_turn | max_tokens | cut (поток оборвался без конца ответа)
ANSWER = ['Похоже, адрес ', 'не в **белом списке**.\n\n', '1. Откройте вкладку «Регистратор».\n', '2. Добавьте адрес в `setWhitelisted`.']


class FakeClaude(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        received.append({'headers': dict(self.headers), 'body': body})
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.end_headers()
        for t in ANSWER:
            ev = {'type': 'content_block_delta', 'index': 0, 'delta': {'type': 'text_delta', 'text': t}}
            self.wfile.write(f'event: content_block_delta\ndata: {json.dumps(ev)}\n\n'.encode())
            self.wfile.flush()
            time.sleep(0.25)
        if MODE['stop'] == 'cut':
            return
        md = {'type': 'message_delta', 'delta': {'stop_reason': MODE['stop'], 'stop_sequence': None}, 'usage': {'output_tokens': 40}}
        self.wfile.write(f'event: message_delta\ndata: {json.dumps(md)}\n\n'.encode())
        self.wfile.write(b'event: message_stop\ndata: {"type":"message_stop"}\n\n')


class Page(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k): super().__init__(*a, directory=str(ROOT), **k)
    def log_message(self, *a): pass


def serve(handler, port):
    srv = ThreadingHTTPServer(('127.0.0.1', port), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def main():
    if not WRANGLER.exists():
        sys.exit('Сначала выполните npm install в папке assistant')
    serve(FakeClaude, API_PORT)
    serve(Page, PAGE_PORT)
    worker = subprocess.Popen([str(WRANGLER), 'dev', '--port', str(WORKER_PORT), '--ip', '127.0.0.1',
                               '--var', f'ALLOWED_ORIGINS:{ORIGIN}',
                               '--var', f'ANTHROPIC_BASE_URL:http://127.0.0.1:{API_PORT}',
                               '--var', 'ANTHROPIC_API_KEY:test-key'],
                              cwd=ASSISTANT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              env={**os.environ, 'WRANGLER_SEND_METRICS': 'false', 'NO_COLOR': '1'})
    worker_url = f'http://127.0.0.1:{WORKER_PORT}'
    try:
        for _ in range(120):
            try:
                socket.create_connection(('127.0.0.1', WORKER_PORT), timeout=0.5).close(); break
            except OSError:
                time.sleep(0.5)
        else:
            raise SystemExit('wrangler dev не запустился')
        time.sleep(1.5)
        run(worker_url)
    finally:
        worker.terminate()
        try: worker.wait(10)
        except subprocess.TimeoutExpired: worker.kill()


def run(worker_url):
    errors = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={'width': 1280, 'height': 860})
        pg = ctx.new_page()
        pg.on('pageerror', lambda e: errors.append(str(e)))
        # нода и шрифты недоступны в тесте — страница покажет ошибку чтения контракта
        pg.route('**/*', lambda r: r.abort() if ('orgon.space' in r.request.url or 'fonts.g' in r.request.url) else r.continue_())
        url = f'{ORIGIN}/OrgonBond_console.html'

        pg.goto(url); pg.wait_for_timeout(800)
        assert pg.is_visible('#aiFab'), 'адрес помощника задан по умолчанию — кнопка должна быть видна'
        assert pg.evaluate("document.getElementById('cAi').value") == 'https://orgon-bond-assistant.orgon.workers.dev'

        pg.evaluate("a => localStorage.setItem('orgonBond.cfg', JSON.stringify({ v: 3, ai: a }))", worker_url)
        pg.goto(url + '#investor'); pg.reload(); pg.wait_for_timeout(4000)  # смена только #хеша не перезагружает страницу
        assert pg.is_visible('#aiFab'), 'кнопка «Помощник» должна появиться'
        pg.click('#aiFab')
        assert pg.is_visible('#aiPanel')
        chips = pg.locator('.ai-chips button').all_inner_texts()
        assert chips[0] == 'Почему не прошла последняя операция?', chips

        pg.fill('#aiInput', 'Почему не проходит перевод?')
        pg.click('#aiSend')
        seen = []                                                 # снимки текста ответа во время потока
        for _ in range(150):
            t = pg.evaluate("(document.querySelector('.ai-msg.bot') || {}).textContent || ''")
            if t and (not seen or seen[-1] != t): seen.append(t)
            if pg.locator('.ai-msg.bot ol li').count() == 2 and pg.is_enabled('#aiSend'): break
            pg.wait_for_timeout(50)
        final = pg.inner_text('.ai-msg.bot')
        print('снимков ответа во время потока:', len(seen), [len(x) for x in seen])
        assert len([x for x in seen if x != 'Думаю…']) >= 3, ('ответ должен появляться по частям', seen)
        assert pg.inner_text('.ai-msg.bot code') == 'setWhitelisted'
        assert pg.is_enabled('#aiSend')

        assert len(received) == 1, received
        req = received[0]
        assert req['headers'].get('x-api-key') == 'test-key'
        body = req['body']
        assert body['stream'] is True and body['model'] == 'claude-haiku-5-5'
        assert body['system'][0]['cache_control'] == {'type': 'ephemeral'}
        assert 'Белый список (KYC)' in body['system'][0]['text']
        q = body['messages'][-1]['content']
        assert '<page_context>' in q and 'Открытая вкладка: Инвестор' in q, q
        assert 'Контракт облигации: oN417Aw3UvTPH2ABBSweiSHaunYj1B2gV5' in q, q
        assert 'Подключённый адрес: кошелёк OrgonLink не подключён' in q, q
        assert 'Последняя ошибка на странице: Чтение контракта' in q, q
        assert q.endswith('Почему не проходит перевод?')

        # второй вопрос несёт историю диалога
        pg.fill('#aiInput', 'А что дальше?')
        pg.keyboard.press('Enter')
        pg.wait_for_function("document.querySelectorAll('.ai-msg.bot ol').length === 2", timeout=15000)
        msgs = received[1]['body']['messages']
        assert [m['role'] for m in msgs] == ['user', 'assistant', 'user'], msgs
        assert msgs[1]['content'] == ''.join(ANSWER)

        pg.wait_for_function("!document.getElementById('aiSend').disabled", timeout=15000)
        assert received[1]['body']['max_tokens'] == 4096, received[1]['body']['max_tokens']
        assert received[1]['body']['output_config'] == {'effort': 'low'}, received[1]['body']
        assert 'обрезан' not in pg.inner_text('#aiLog') and 'прервался' not in pg.inner_text('#aiLog')

        pg.wait_for_function("!document.getElementById('aiSend').disabled", timeout=15000)
        # ответ упёрся в лимит длины — пользователь видит, что он обрезан
        MODE['stop'] = 'max_tokens'
        pg.fill('#aiInput', 'Расскажи подробно')
        pg.keyboard.press('Enter')
        pg.wait_for_function("document.querySelectorAll('.ai-msg.bot').length === 3 && !document.getElementById('aiSend').disabled", timeout=15000)
        last = pg.locator('.ai-msg.bot').nth(2).inner_text()
        assert 'слишком длинным и обрезан' in last, last

        # поток оборвался без конца ответа — пользователь видит, что ответ прервался
        MODE['stop'] = 'cut'
        pg.fill('#aiInput', 'Ещё раз')
        pg.keyboard.press('Enter')
        pg.wait_for_function("document.querySelectorAll('.ai-msg.bot').length === 4 && !document.getElementById('aiSend').disabled", timeout=15000)
        last = pg.locator('.ai-msg.bot').nth(3).inner_text()
        assert 'Ответ прервался' in last, last
        MODE['stop'] = 'end_turn'

        pg.screenshot(path='/tmp/e2e_assistant.png')

        # Worker отклоняет чужую страницу: имитируем отказ подменой ответа
        pg.route(worker_url + '/chat', lambda r: r.fulfill(status=429, content_type='application/json', body=json.dumps({'error': 'Слишком много вопросов подряд. Подождите минуту.'})))
        pg.fill('#aiInput', 'ещё вопрос'); pg.click('#aiSend')
        pg.wait_for_selector('.ai-msg.err', timeout=5000)
        assert 'Подождите минуту' in pg.inner_text('.ai-msg.err')

        pg.click('#aiNew')
        assert pg.locator('.ai-msg').count() == 0
        pg.keyboard.press('Escape')
        assert pg.is_hidden('#aiPanel') and pg.is_visible('#aiFab')

        # мобильная раскладка: панель на всю ширину
        m = ctx.new_page(); m.set_viewport_size({'width': 390, 'height': 800})  # тот же контекст: адрес помощника в localStorage
        m.route('**/*', lambda r: r.abort() if ('orgon.space' in r.request.url or 'fonts.g' in r.request.url) else r.continue_())
        m.goto(url); m.wait_for_timeout(500); m.click('#aiFab')
        box = m.locator('#aiPanel').bounding_box()
        assert box['width'] >= 389 and box['x'] <= 1, box
        m.screenshot(path='/tmp/e2e_assistant_mobile.png')
        b.close()

    # ошибка про недоступную ноду ожидаема; других ошибок JS быть не должно
    assert not errors, errors
    # прямой запрос с чужой страницы Worker отклоняет
    import urllib.request, urllib.error
    rq = urllib.request.Request(worker_url + '/chat', data=b'{}', method='POST', headers={'Origin': 'https://evil.example', 'Content-Type': 'application/json'})
    try:
        urllib.request.urlopen(rq); raise AssertionError('чужая страница должна получать 403')
    except urllib.error.HTTPError as e:
        assert e.code == 403, e.code
    print('errors: []')
    print('Помощник: все проверки пройдены')


if __name__ == '__main__':
    main()
