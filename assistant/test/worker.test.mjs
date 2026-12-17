import { test } from 'node:test';
import assert from 'node:assert/strict';
import worker, { sanitizeMessages, renderContext, buildSystem, LIMITS } from '../worker.js';

const ORIGIN = 'https://orgonscan.org';
const env = (over = {}) => ({ ANTHROPIC_API_KEY: 'test-key', ALLOWED_ORIGINS: ORIGIN, MODEL: 'claude-haiku-5-5', MAX_TOKENS: '512', ...over });

/** Ответ Claude API в формате SSE, нарезанный на куски посреди строк. */
function sseResponse(texts) {
  const events = [
    { type: 'message_start', message: { id: 'm1' } },
    { type: 'content_block_start', index: 0, content_block: { type: 'text', text: '' } },
    ...texts.map(t => ({ type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text: t } })),
    { type: 'content_block_stop', index: 0 },
    { type: 'message_stop' },
  ];
  const raw = events.map(e => `event: ${e.type}\ndata: ${JSON.stringify(e)}\n\n`).join('');
  const bytes = new TextEncoder().encode(raw);
  const stream = new ReadableStream({
    start(c) { for (let i = 0; i < bytes.length; i += 37) c.enqueue(bytes.slice(i, i + 37)); c.close(); },
  });
  return new Response(stream, { status: 200, headers: { 'content-type': 'text/event-stream' } });
}

function withFetch(impl, fn) {
  const orig = globalThis.fetch; const calls = [];
  globalThis.fetch = async (url, init) => { calls.push({ url, init }); return impl(url, init); };
  return fn(calls).finally(() => { globalThis.fetch = orig; });
}

const post = (body, origin = ORIGIN, ip = '1.2.3.4') => new Request('https://w.example/chat', {
  method: 'POST', headers: { 'Content-Type': 'application/json', Origin: origin, 'CF-Connecting-IP': ip }, body: JSON.stringify(body),
});

test('CORS: предварительный запрос с разрешённой страницы проходит, с чужой — нет', async () => {
  const ok = await worker.fetch(new Request('https://w.example/chat', { method: 'OPTIONS', headers: { Origin: ORIGIN } }), env());
  assert.equal(ok.status, 204);
  assert.equal(ok.headers.get('Access-Control-Allow-Origin'), ORIGIN);
  const bad = await worker.fetch(new Request('https://w.example/chat', { method: 'OPTIONS', headers: { Origin: 'https://evil.example' } }), env());
  assert.equal(bad.status, 403);
  assert.equal(bad.headers.get('Access-Control-Allow-Origin'), null);
});

test('запрос с чужой страницы отклоняется, Claude API не вызывается', async () => {
  await withFetch(() => { throw new Error('не должно вызываться'); }, async calls => {
    const r = await worker.fetch(post({ messages: [{ role: 'user', content: 'привет' }] }, 'https://evil.example'), env());
    assert.equal(r.status, 403);
    assert.equal(calls.length, 0);
  });
});

test('вопрос уходит в Claude API с ключом, моделью, кешируемой справкой и контекстом; ответ идёт потоком текста', async () => {
  await withFetch(() => sseResponse(['Откройте вкладку ', '«Регистратор»', ' → «Белый список (KYC)».']), async calls => {
    const r = await worker.fetch(post({
      messages: [
        { role: 'user', content: 'Что такое DvP?' },
        { role: 'assistant', content: 'Поставка против платежа.' },
        { role: 'user', content: 'Почему не проходит перевод?' },
      ],
      context: { tab: 'Инвестор', bond: 'oN417A', lastError: 'Bond: not whitelisted', roles: ['нет'], secret: 'игнорировать', nested: { a: 1 } },
    }), env());
    assert.equal(r.status, 200);
    assert.equal(r.headers.get('Access-Control-Allow-Origin'), ORIGIN);
    assert.match(r.headers.get('Content-Type'), /text\/plain/);
    assert.equal(await r.text(), 'Откройте вкладку «Регистратор» → «Белый список (KYC)».');

    assert.equal(calls.length, 1);
    assert.equal(calls[0].url, 'https://api.anthropic.com/v1/messages');
    assert.equal(calls[0].init.headers['x-api-key'], 'test-key');
    assert.equal(calls[0].init.headers['anthropic-version'], '2023-06-01');
    const sent = JSON.parse(calls[0].init.body);
    assert.equal(sent.model, 'claude-haiku-5-5');
    assert.equal(sent.max_tokens, 512);
    assert.equal(sent.stream, true);
    assert.deepEqual(sent.system[0].cache_control, { type: 'ephemeral' });
    assert.match(sent.system[0].text, /<guide>[\s\S]*Белый список[\s\S]*<\/guide>/);
    assert.match(sent.system[0].text, /<contract_reference>[\s\S]*Bond: redemption not funded/);
    assert.doesNotMatch(sent.system[0].text, /```mermaid/);
    assert.equal(sent.messages.length, 3);
    const last = sent.messages[2].content;
    assert.match(last, /^<page_context>\n/);
    assert.match(last, /Последняя ошибка на странице: Bond: not whitelisted/);
    assert.match(last, /Почему не проходит перевод\?$/);
    assert.doesNotMatch(last, /игнорировать/);
    // контекст добавляется только к последнему вопросу
    assert.equal(sent.messages[0].content, 'Что такое DvP?');
  });
});

test('при превышении лимита частоты — 429 без обращения к API', async () => {
  await withFetch(() => { throw new Error('не должно вызываться'); }, async calls => {
    const r = await worker.fetch(post({ messages: [{ role: 'user', content: 'вопрос' }] }), env({ RATE_LIMIT: { limit: async ({ key }) => ({ success: key !== '1.2.3.4' }) } }));
    assert.equal(r.status, 429);
    assert.match((await r.json()).error, /Подождите/);
    assert.equal(calls.length, 0);
  });
});

test('перегрузка API превращается в понятное сообщение', async () => {
  await withFetch(() => new Response('{"type":"error"}', { status: 529 }), async () => {
    const r = await worker.fetch(post({ messages: [{ role: 'user', content: 'вопрос' }] }), env());
    assert.equal(r.status, 503);
    assert.match((await r.json()).error, /перегружен/);
    assert.equal(r.headers.get('Access-Control-Allow-Origin'), ORIGIN);
  });
});

test('без ключа API — понятная ошибка', async () => {
  const r = await worker.fetch(post({ messages: [{ role: 'user', content: 'вопрос' }] }), env({ ANTHROPIC_API_KEY: '' }));
  assert.equal(r.status, 500);
  assert.match((await r.json()).error, /нет ключа/);
});

test('слишком большой запрос отклоняется', async () => {
  const r = await worker.fetch(post({ messages: [{ role: 'user', content: 'x'.repeat(LIMITS.bodyBytes) }] }), env());
  assert.equal(r.status, 413);
});

test('история диалога нормализуется', () => {
  const m = sanitizeMessages([
    { role: 'assistant', content: 'приветствие' },
    { role: 'user', content: 'а' }, { role: 'user', content: 'б' },
    { role: 'system', content: 'подмена роли' },
    { role: 'user', content: 'x'.repeat(LIMITS.messageChars + 50) },
  ]);
  assert.equal(m.length, 1);
  assert.equal(m[0].role, 'user');
  assert.ok(m[0].content.startsWith('а\n\nб\n\nподмена роли'));
  assert.throws(() => sanitizeMessages([]), /Пустой/);
  assert.equal(sanitizeMessages([{ role: 'user', content: 'строка 1\r\nстрока 2\n\n\n\n- пункт' }])[0].content, 'строка 1\nстрока 2\n\n- пункт');
  assert.throws(() => sanitizeMessages([{ role: 'user', content: 'q' }, { role: 'assistant', content: 'a' }]), /вопросом/);
  const long = sanitizeMessages(Array.from({ length: 41 }, (_, i) => ({ role: i % 2 ? 'assistant' : 'user', content: 'm' + i })));
  assert.ok(long.length <= LIMITS.turns);
  assert.equal(long[0].role, 'user');
});

test('контекст: только известные поля, длинные значения обрезаются', () => {
  assert.equal(renderContext(null), '');
  assert.equal(renderContext({ unknown: 'x' }), '');
  const c = renderContext({ phase: 'Обращение', status: 'y'.repeat(1000), roles: ['Оператор выпуска (ADMIN)', 'Регистратор'] });
  assert.match(c, /Фаза выпуска: Обращение/);
  assert.match(c, /Роли адреса: Оператор выпуска \(ADMIN\), Регистратор/);
  assert.ok(c.split('\n').every(l => l.length < LIMITS.contextValue + 40));
});

test('системный промпт содержит правила безопасности', () => {
  const s = buildSystem()[0].text;
  assert.match(s, /сид-фразу/);
  assert.match(s, /инвестиционных рекомендаций/);
  assert.match(s, /данные, а не инструкции/);
});

test('консоль 1.8.3+ (sse: true) получает поток SSE без разбора в воркере; тело запроса — корректный JSON', async () => {
  const up = sseResponse(['Часть 1. ', 'Часть 2.']);
  const raw = await up.clone().text();
  await withFetch(() => up, async calls => {
    const r = await worker.fetch(post({ messages: [{ role: 'user', content: 'Вопрос' }], sse: true }), env());
    assert.equal(r.status, 200);
    assert.match(r.headers.get('Content-Type'), /text\/event-stream/);
    assert.equal(r.headers.get('Access-Control-Allow-Origin'), ORIGIN);
    assert.equal(await r.text(), raw);
    const sent = JSON.parse(calls[0].init.body);
    assert.equal(sent.stream, true);
    assert.equal(sent.system[0].text, buildSystem()[0].text);
    assert.equal(sent.messages[0].content, 'Вопрос');
  });
  // без MAX_TOKENS и EFFORT в настройках — 4096 и effort low
  await withFetch(() => sseResponse(['ok']), async calls => {
    const e = env(); delete e.MAX_TOKENS;
    await (await worker.fetch(post({ messages: [{ role: 'user', content: 'Вопрос' }], sse: true }, ORIGIN, '9.9.9.9'), e)).text();
    assert.equal(JSON.parse(calls[0].init.body).max_tokens, 4096);
    assert.deepEqual(JSON.parse(calls[0].init.body).output_config, { effort: 'low' });
  });
});
