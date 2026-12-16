"""Управление купонной облигацией oRC-200R-CB в консоли.

Нода Quasar подменена: отвечает как контракт OrgonCouponBond (supportsInterface, параметры купонов,
начисления по адресам, реестр держателей и список адресов с невыплаченными купонами). Кошелёк OrgonLink
подменён: подписывает и «отправляет» транзакции.

Проверяется:
  * консоль распознаёт профиль CB: без предупреждения, строка «Стандарт: oRC-200R-CB/1»;
  * «Обзор»: цена «номинал + НКД», параметры купонов, календарь купонов со статусами, резерв
    и сумма к ближайшему купону (она же подставляется в «Внести средства»), начисленное в «Моём кошельке»;
  * формы под профиль: есть «Получить мои купоны», «Выплатить купоны пакетом», «НКД на дату»;
    нет «Цены на дату» и «Доходности» дисконтной облигации; описания про НКД и купоны;
  * реестр: столбец начислений, продавший с невыплаченными купонами, подстановка получателей купонов
    (без адресов без начислений и арестованных);
  * выплата купонов пакетом: в транзакцию уходят ровно подставленные адреса;
  * переключение на дисконтную облигацию возвращает её формы и прячет купонные.

Запуск: python3 test/e2e_cb_manage.py (нужны Python 3 и Playwright с Chromium).
"""
import asyncio, hashlib, json, os, tempfile, time
from playwright.async_api import async_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(os.path.join(HERE, '..', 'OrgonBond_console.html'), encoding='utf-8').read()
PAGE = os.path.join(tempfile.mkdtemp(), 'console.html')
open(PAGE, 'w', encoding='utf-8').write(SRC)

B58 = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'


def b58(hex20):
    raw = bytes.fromhex('73' + hex20)
    raw += hashlib.sha256(hashlib.sha256(raw).digest()).digest()[:4]
    n, out = int.from_bytes(raw, 'big'), ''
    while n:
        n, r = divmod(n, 58)
        out = B58[r] + out
    return out


def w(v):
    return '%064x' % v


def s(text):
    b = text.encode().hex()
    return w(32) + w(len(text.encode())) + b + '0' * ((64 - len(b) % 64) % 64)


ME_HEX, H2, H3, CR, PAYH, TREAS = '11' * 20, '22' * 20, '33' * 20, '44' * 20, '55' * 20, '11' * 20
CB_HEX, DB_HEX = 'c0' * 20, 'd0' * 20
ME, CB, DB, PAYA = b58(ME_HEX), b58(CB_HEX), b58(DB_HEX), b58(PAYH)
NOW = int(time.time())
D = 86400
PERIOD, COUPON = 2628000, 416666
ISSUE = NOW - 40 * D
BAL = {ME_HEX: 100, H2: 50, H3: 30, CR: 0}
DUE = {ME_HEX: 100 * COUPON, H2: 0, H3: 30 * COUPON, CR: 10 * COUPON}
FROZEN = {H3}
HOLDERS = [ME_HEX, H2, H3]
CREDITORS = [CR, ME_HEX]
LIAB = sum(DUE.values())
RESERVE = 50_000000
SUPPLY = 180
MODE = {'bond': 'cb'}
SENT = []

COMMON = {
    'name()': s('Proba Coupon 5%'), 'symbol()': s('PCB27'), 'isin()': s(''), 'FACE_CURRENCY()': s('USD'), 'paymentToken()': '0' * 24 + PAYH,
    'paymentDecimals()': w(6), 'faceValue()': w(100_000000), 'issueDate()': w(ISSUE), 'placementEndDate()': w(ISSUE + 30 * D),
    'maxSupply()': w(1_000_000), 'totalSupply()': w(SUPPLY), 'totalRedeemed()': w(0), 'totalCancelled()': w(0), 'treasury()': '0' * 24 + TREAS,
    'paused()': w(0), 'directSubscriptionEnabled()': w(1), 'freeTransfersEnabled()': w(1), 'redemptionReserve()': w(RESERVE),
    'holdersCount()': w(len(HOLDERS)), 'ADMIN_ROLE()': 'a' * 64, 'REGISTRAR_ROLE()': 'b' * 64, 'SETTLEMENT_ROLE()': 'c' * 64, 'PAUSER_ROLE()': 'd' * 64,
}
CBV = {
    'maturityDate()': w(ISSUE + 4 * PERIOD), 'tradingCutoffDate()': w(ISSUE + 4 * PERIOD - 7 * D), 'couponRateBps()': w(500), 'couponsPerYear()': w(12),
    'couponCount()': w(4), 'couponPeriod()': w(PERIOD), 'couponAmount()': w(COUPON), 'couponsPassed()': w(1), 'nextCouponDate()': w(ISSUE + 2 * PERIOD),
    'accruedInterest()': w(COUPON * (NOW - ISSUE - PERIOD) // PERIOD), 'couponLiability()': w(LIAB), 'totalLiability()': w(SUPPLY * 100_000000 + LIAB),
    'totalCouponsPaid()': w(0), 'creditorsCount()': w(len(CREDITORS)), 'isMatured()': w(0), 'standard()': s('oRC-200R-CB/1'),
    'currentPrice()': w(100_000000 + COUPON * (NOW - ISSUE - PERIOD) // PERIOD), 'redemptionLiability()': w(SUPPLY * 100_000000),
}
DBV = {
    'maturityDate()': w(ISSUE + 365 * D), 'tradingCutoffDate()': w(ISSUE + 358 * D), 'rateBps()': w(500), 'standard()': s('oRC-200R-DB/1'),
    'currentPrice()': w(95_500000), 'redemptionLiability()': w(SUPPLY * 100_000000),
}
IIDS = {'cb': {'01ffc9a7', '36372b07', '2a2e6d37', '59fde4b2'}, 'db': {'01ffc9a7', '36372b07', '2a2e6d37', 'b4322d52'}}
OK = lambda h: {'result': {'result': True}, 'constant_result': [h]}
REVERT = {'result': {'result': False, 'message': '524556455254'}, 'constant_result': ['']}


def const(body):
    sel, par, target = body.get('function_selector'), body.get('parameter', ''), body.get('contract_address')
    if target == PAYA:
        return OK(s('TUSD') if sel == 'symbol()' else w(6) if sel == 'decimals()' else w(1_000_000000))
    m = MODE['bond']
    V = dict(COMMON, **(CBV if m == 'cb' else DBV))
    if sel == 'supportsInterface(bytes4)':
        return OK(w(1 if par[:8] in IIDS[m] else 0))
    if sel in V:
        return OK(V[sel])
    a = par[24:64]
    if sel == 'balanceOf(address)':
        return OK(w(BAL.get(a, 0)))
    if sel == 'whitelisted(address)':
        return OK(w(1))
    if sel == 'frozen(address)':
        return OK(w(1 if a in FROZEN else 0))
    if sel == 'couponsDue(address)':
        return OK(w(DUE.get(a, 0))) if m == 'cb' else REVERT
    if sel == 'holderAt(uint256)':
        return OK('0' * 24 + HOLDERS[int(par, 16)])
    if sel == 'creditorAt(uint256)':
        return OK('0' * 24 + CREDITORS[int(par, 16)])
    if sel in ('allowance(address,address)',):
        return OK(w(0))
    if sel == 'hasRole(bytes32,address)':
        return OK(w(1))
    if sel.endswith(')') and m == 'db' and sel in CBV:
        return REVERT
    return OK('')  # симуляция отправляемых вызовов


def handle(path, body):
    if path == 'triggerconstantcontract':
        return const(body)
    if path == 'triggersmartcontract':
        SENT.append(body)
        data = '00000000' + body['parameter']
        raw = '0a02' + data
        v = {'data': data, 'owner_address': body['owner_address'], 'contract_address': body['contract_address']}
        return {'result': {'result': True}, 'transaction': {'txID': hashlib.sha256(bytes.fromhex(raw)).hexdigest(), 'raw_data_hex': raw,
                'raw_data': {'contract': [{'type': 'TriggerSmartContract', 'parameter': {'value': v}}]}}}
    if path == 'getchainparameters':
        return {'chainParameter': [{'key': 'getEnergyFee', 'value': 100}, {'key': 'getTransactionFee', 'value': 1000}, {'key': 'getMaxFeeLimit', 'value': 1000000000}]}
    return {}


async def on_node(route):
    path = route.request.url.rsplit('/', 1)[1]
    body = json.loads(route.request.post_data or '{}')
    await route.fulfill(status=200, content_type='application/json', headers={'Access-Control-Allow-Origin': '*'}, body=json.dumps(handle(path, body)))


WALLET = r"""
localStorage.setItem('orgonBond.cfg', JSON.stringify({ v: 4, net: 'testnet', bond: '%s', read: 'node', build: 'node', ai: '' }));
window.__signed = [];
window.tron = { async request() { return ['ok']; }, tronWeb: {
  defaultAddress: { base58: '%s' }, on() {}, async requestAccess() {}, transactionBuilder: {},
  trx: { async sign(t) { window.__signed.push(t.raw_data.contract[0].parameter.value.data); return Object.assign({}, t, { signature: ['11'.repeat(65)] }); },
         async sendRawTransaction(t) { return { result: true, txid: t.txID }; },
         async getTransactionInfo(id) { return { id, receipt: { result: 'SUCCESS' } }; } } } };
""" % (CB, ME)


def norm(t):
    return t.replace(' ', ' ').replace('\xa0', ' ')


async def wait(pg, cond, what, n=100):
    for _ in range(n):
        if await pg.evaluate(cond):
            return
        await pg.wait_for_timeout(100)
    raise AssertionError('не дождались: ' + what)


async def main():
    errs = []
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context()
        await ctx.route('https://quasargate.orgon.space/wallet/*', on_node)
        await ctx.add_init_script(WALLET)
        pg = await ctx.new_page()
        pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.goto('file://' + PAGE)
        await pg.click('#connectBtn')
        await wait(pg, "document.querySelector('#mine').textContent.includes('Начислено купонов')", 'обзор с кошельком')

        # 1. обзор
        params = norm(await pg.locator('#params').inner_text())
        note = await pg.locator('#globalNote').inner_text()
        assert not note.strip(), note
        for want in ['oRC-200R-CB/1', 'Ставка купона', '5% годовых', '0,416666 TUSD · 12 раз в год', '1 наступило из 4', 'Следующий купон', 'НКД сейчас',
                     'Начислено, не выплачено\n58,33324 TUSD']:
            assert want in params, (want, params)
        assert 'Доходность' not in params
        assert 'номинал + НКД' in await pg.locator('#sPricePct').inner_text()
        assert 'купонов наступило 1 из 4' in await pg.locator('#phase').inner_text()
        assert await pg.locator('#cbCard').is_visible()
        rows = [norm(r) for r in await pg.locator('#cbBody tr').all_inner_texts()]
        assert len(rows) == 4 and 'наступил' in rows[0] and '—' in rows[0] and 'ближайший' in rows[1] and '75 TUSD' in rows[1].replace('74,99988', '75') and 'погашение' in rows[3], rows
        assert '74,99988 TUSD' in rows[1], rows
        assert 'Резерв на купоны и погашение' in await pg.locator('#fundTitle').inner_text()
        fnext = norm(await pg.locator('#fNext').inner_text())
        assert '83,33312 TUSD' in fnext, fnext   # 58,33324 начислено + 180 × 0,416666 − 50 в резерве
        assert norm(await pg.locator('#fLiab').inner_text()).startswith('18 058,33324'), await pg.locator('#fLiab').inner_text()
        mine = norm(await pg.locator('#mine').inner_text())
        assert 'Начислено купонов\n41,6666 TUSD' in mine and 'Стоимость по номиналу + НКД' in mine, mine

        # 2. формы под профиль
        await pg.click('.tab[data-t=investor]')
        assert await pg.locator('form.fn', has_text='Получить мои купоны').is_visible()
        assert 'НКД' in await pg.locator('form.fn', has_text='Купить облигации').inner_text()
        assert 'невыплаченными купонами' in await pg.locator('form.fn', has_text='Погасить мои облигации').inner_text()
        assert await pg.locator('form.fn', has_text='НКД на дату').is_visible()
        assert not await pg.locator('form.fn', has_text='Цена на дату').is_visible()
        assert not await pg.locator('form.fn', has_text='Доходность при цене').is_visible()
        await pg.click('.tab[data-t=issuer]')
        fund = pg.locator('#f-fund')
        assert 'Внести средства на купоны и погашение' in await fund.inner_text()
        assert (await fund.locator('input').input_value()).replace(',', '.') == '83.33312', await fund.locator('input').input_value()

        # 3. реестр и подстановка получателей купонов
        await pg.click('.tab[data-t=registrar]')
        assert await pg.locator('#f-payCoupons').is_visible() and await pg.locator('#regDueTh').is_visible()
        await pg.click('#regToCoupons')
        await wait(pg, "document.querySelector('#f-payCoupons textarea').value.length > 0", 'список получателей')
        lst = (await pg.locator('#f-payCoupons textarea').input_value()).split('\n')
        assert lst == [ME, b58(CR)], lst
        reg = norm(await pg.locator('#regBody').inner_text())
        assert 'продал, купоны не получены' in reg and '41,6666 TUSD' in reg and '12,49998 TUSD' in reg, reg
        info = norm(await pg.locator('#regInfo').inner_text())
        assert 'Держателей: 3' in info and 'продавших с невыплаченными купонами: 1' in info and 'к выплате купонов: 2' in info, info

        # 4. выплата купонов пакетом
        await pg.locator('#f-payCoupons button[type=submit]').click()
        await wait(pg, "document.querySelector('#f-payCoupons .out').textContent.startsWith('Выполнено')", 'выплата купонов', 200)
        sent = [x for x in SENT if x['function_selector'] == 'payCoupons(address[])']
        assert len(sent) == 1, SENT
        par = sent[0]['parameter']
        assert par == w(32) + w(2) + '0' * 24 + ME_HEX + '0' * 24 + CR, par
        signed = await pg.evaluate('window.__signed')
        assert signed and signed[-1].endswith(par), signed

        # 5. обратно на дисконтную облигацию
        MODE['bond'] = 'db'
        await pg.click('.tab[data-t=settings]')
        await pg.fill('#cBond', DB)
        await pg.click('#cSave')
        await wait(pg, "document.querySelector('#params').textContent.includes('oRC-200R-DB/1')", 'обзор дисконтной')
        assert not await pg.locator('#cbCard').is_visible()
        assert not await pg.locator('#fNextRow').is_visible(), 'строка «к ближайшему купону» скрыта'
        assert 'Доходность' in await pg.locator('#params').inner_text()
        assert 'Обеспечение погашения' in await pg.locator('#fundTitle').inner_text()
        await pg.click('.tab[data-t=registrar]')
        assert not await pg.locator('#f-payCoupons').is_visible() and not await pg.locator('#regToCoupons').is_visible()
        await pg.click('.tab[data-t=investor]')
        assert not await pg.locator('form.fn', has_text='Получить мои купоны').is_visible()
        assert await pg.locator('form.fn', has_text='Цена на дату').is_visible()
        assert 'НКД' not in await pg.locator('form.fn', has_text='Купить облигации').inner_text()
        await b.close()
    assert not errs, errs
    print('Выполнено: управление купонной облигацией — обзор, календарь, резерв, формы, реестр, выплата пакетом; ошибки страницы:', errs)

asyncio.run(main())
