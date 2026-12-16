"""Распознавание стандарта контракта на вкладке «Обзор».

Нода Quasar подменена: отвечает как облигация версии 2 (supportsInterface + standard()),
как облигация версии 1 (supportsInterface нет), как токен oRC-200R другого профиля или как токен oRC-20.

Проверяется:
  * версия 2 — строка «Стандарт: oRC-200R-DB/1», предупреждения нет;
  * версия 1 — «oRC-200R-DB · версия 0», предупреждения нет;
  * неизвестный профиль — предупреждение «неизвестного консоли профиля»;
  * токен oRC-20 — предупреждение «токен oRC-20, а не ценная бумага»;
  * купонная облигация — «oRC-200R-CB/1», без предупреждения.

Запуск: python3 test/e2e_standard.py (нужны Python 3 и Playwright с Chromium).
"""
import asyncio, json, os, tempfile
from playwright.async_api import async_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(os.path.join(HERE, '..', 'OrgonBond_console.html'), encoding='utf-8').read()
PAGE = os.path.join(tempfile.mkdtemp(), 'console.html')
open(PAGE, 'w', encoding='utf-8').write(SRC)

BOND = 'oN417Aw3UvTPH2ABBSweiSHaunYj1B2gV5'
PAYHEX = 'b9ade5ff6c127c508e0d6a3d1380af0702f8cb11'
IID = {'01ffc9a7': 'erc165', '36372b07': 'orc20', '2a2e6d37': 'core', 'b4322d52': 'db', '59fde4b2': 'cb'}
SUPPORTS = {'v2': ('erc165', 'orc20', 'core', 'db'), 'eq': ('erc165', 'orc20', 'core'), 'orc20': ('erc165', 'orc20'), 'cb': ('erc165', 'orc20', 'core', 'cb')}
MODE = {'m': 'v2'}


def w(v):
    return '%064x' % v


def s(text):
    b = text.encode().hex()
    return w(32) + w(len(text.encode())) + b + '0' * ((64 - len(b) % 64) % 64)


OK = lambda h: {'result': {'result': True}, 'constant_result': [h]}
REVERT = {'result': {'result': True}, 'transaction': {'ret': [{'ret': 'FAILED'}]}, 'constant_result': ['']}

UINT = {'paymentDecimals()': 6, 'faceValue()': 1000000000, 'rateBps()': 500, 'issueDate()': 1797093000, 'maturityDate()': 1828629000,
        'placementEndDate()': 1799685000, 'tradingCutoffDate()': 1828024200, 'maxSupply()': 1000, 'totalSupply()': 0, 'totalRedeemed()': 0,
        'totalCancelled()': 0, 'currentPrice()': 952380952, 'redemptionLiability()': 0, 'redemptionReserve()': 0, 'holdersCount()': 0}
DB_ONLY = {'faceValue()', 'rateBps()', 'issueDate()', 'maturityDate()', 'placementEndDate()', 'tradingCutoffDate()', 'totalRedeemed()', 'currentPrice()',
           'redemptionLiability()', 'redemptionReserve()', 'directSubscriptionEnabled()', 'FACE_CURRENCY()', 'totalCancelled()'}


def answer(body):
    sel, par, target = body.get('function_selector'), body.get('parameter', ''), body.get('contract_address')
    m = MODE['m']
    if target != BOND:  # стейблкоин
        return OK(s('TUSD')) if sel == 'symbol()' else OK(w(6))
    if sel == 'supportsInterface(bytes4)':
        if m == 'v1':
            return REVERT
        kind = IID.get(par[:8])
        return OK(w(1 if kind in SUPPORTS[m] else 0))
    if sel == 'standard()':
        return REVERT if m == 'v1' else OK(s({'v2': 'oRC-200R-DB/1', 'eq': 'oRC-200R-EQ/1', 'orc20': 'oRC-20', 'cb': 'oRC-200R-CB/1'}[m]))
    if m == 'orc20' and sel not in ('name()', 'symbol()', 'totalSupply()', 'paused()'):
        return REVERT
    if m == 'cb' and sel == 'rateBps()':
        return REVERT
    if m == 'eq' and sel in DB_ONLY:
        return REVERT
    if sel in ('name()', 'symbol()', 'isin()', 'FACE_CURRENCY()'):
        return OK(s({'name()': 'Proba bond', 'symbol()': 'PDB', 'isin()': '', 'FACE_CURRENCY()': 'USD'}[sel]))
    if sel in ('paymentToken()', 'treasury()'):
        return OK('0' * 24 + PAYHEX)
    if sel in ('paused()', 'directSubscriptionEnabled()', 'freeTransfersEnabled()'):
        return OK(w(1 if sel == 'freeTransfersEnabled()' else 0))
    if sel.endswith('_ROLE()'):
        return OK('ab' * 32)
    return OK(w(UINT.get(sel, 0)))


async def on_node(route):
    path = route.request.url.rsplit('/', 1)[1]
    body = json.loads(route.request.post_data or '{}')
    res = answer(body) if path == 'triggerconstantcontract' else {}
    await route.fulfill(status=200, content_type='application/json', headers={'Access-Control-Allow-Origin': '*'}, body=json.dumps(res))


async def overview(ctx):
    pg = await ctx.new_page()
    errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)))
    await pg.goto('file://' + PAGE)
    for _ in range(100):
        upd = await pg.locator('#lastUpd').inner_text()
        note = await pg.locator('#globalNote').inner_text()
        if 'Обновлено' in upd or note.strip():
            break
        await pg.wait_for_timeout(100)
    params = (await pg.locator('#params').inner_text()).replace('\xa0', ' ')
    note = await pg.locator('#globalNote').inner_text()
    await pg.close()
    return params, note, errs


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context()
        await ctx.route('https://quasargate.orgon.space/wallet/*', on_node)
        out = {}
        for m in ('v2', 'v1', 'eq', 'orc20', 'cb'):
            MODE['m'] = m
            out[m] = await overview(ctx)
        await b.close()
    params, note, errs = out['v2']
    assert 'oRC-200R-DB/1' in params and not note.strip() and not errs, ('v2', params, note, errs)
    params, note, errs = out['v1']
    assert 'oRC-200R-DB · версия 0' in params and not note.strip() and not errs, ('v1', params, note, errs)
    params, note, errs = out['eq']
    assert 'неизвестного консоли профиля' in note and not errs, ('eq', note, errs)
    params, note, errs = out['orc20']
    assert 'токен oRC-20, а не ценная бумага' in note and not errs, ('orc20', note, errs)
    params, note, errs = out['cb']
    assert 'oRC-200R-CB/1' in params and not note.strip() and not errs, ('cb', params, note, errs)
    print('Выполнено: стандарт распознаётся — v2:', 'oRC-200R-DB/1', '· v1: версия 0 · CB: oRC-200R-CB/1 · другой профиль и oRC-20: предупреждение')

asyncio.run(main())
