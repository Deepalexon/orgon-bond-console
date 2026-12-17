"""Управление акцией oRC-200R-EQ в консоли.

Нода Quasar подменена: отвечает как контракт OrgonShare (supportsInterface, акции, три дивиденда в разных
состояниях, дивиденды к получению по адресам, реестр держателей и список всех адресов). Кошелёк OrgonLink
подменён: подписывает и «отправляет» транзакции.

Проверяется:
  * консоль распознаёт профиль EQ: «Стандарт: oRC-200R-EQ/1», без предупреждения;
  * «Обзор»: акции в обращении и на казначействе, объявленные, блок «Дивиденды» со статусами,
    резерв дивидендов и сумма «не внесено» (номер дивиденда подставляется во «Внести дивиденд»),
    «Мой кошелёк»: дивиденды к получению;
  * формы под профиль: «Получить дивиденд», «Объявить дивиденд», «Внести дивиденд», «Аннулировать выкупленные акции»,
    «Акций на дату»; нет покупки, погашения, купонов; «облигации» в подписях заменены на «акции»;
  * реестр: дивиденд к получению, продавший после фиксации, подстановка получателей дивиденда
    (без арестованных, казначейства и получивших);
  * выплата дивиденда пакетом: в транзакцию уходят номер дивиденда и ровно подставленные адреса.

Запуск: python3 test/e2e_eq_manage.py (нужны Python 3 и Playwright с Chromium).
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


ME_HEX, H2, H3, SOLD, PAYH, TREAS = '11' * 20, '22' * 20, '33' * 20, '44' * 20, '55' * 20, '66' * 20
EQ_HEX = 'e0' * 20
ME, EQ, PAYA = b58(ME_HEX), b58(EQ_HEX), b58(PAYH)
NOW = int(time.time())
D = 86400
U = 1_000000
BAL = {ME_HEX: 100, H2: 50, H3: 30, TREAS: 20, SOLD: 0}
FROZEN = {H3}
HOLDERS = [ME_HEX, H2, H3, TREAS]
ACCOUNTS = [ME_HEX, H2, H3, TREAS, SOLD]
# дивиденды: на акцию, фиксация, выплата, участвует акций, внесено, выплачено
DIVS = [
    (1 * U, NOW - 20 * D, NOW - 18 * D, 190, 190 * U, 50 * U),
    (2 * U, NOW - 2 * D, NOW + 1 * D, 185, 0, 0),
    (U // 2, NOW + 10 * D, NOW + 12 * D, 0, 0, 0),
]
DUE = {0: {ME_HEX: 100 * U, H3: 30 * U, SOLD: 10 * U}, 1: {ME_HEX: 200 * U, H2: 100 * U, H3: 60 * U, SOLD: 10 * U}, 2: {}}
SENT = []
TIMEOUTS = [1]   # сколько раз пробный вызов выплаты упадёт по таймауту узла (OutOfTime)
TIMEOUT_MSG = 'class org.tron.core.vm.program.Program$OutOfTimeException : CPU timeout for \'MLOAD\' operation executing'.encode().hex()
V = {
    'name()': s('XYZ JSC'), 'symbol()': s('XYZ'), 'isin()': s(''), 'paymentToken()': '0' * 24 + PAYH, 'paymentDecimals()': w(6),
    'maxSupply()': w(1000), 'totalSupply()': w(200), 'totalCancelled()': w(5), 'outstandingShares()': w(180), 'treasury()': '0' * 24 + TREAS,
    'paused()': w(0), 'freeTransfersEnabled()': w(1), 'holdersCount()': w(len(HOLDERS)), 'dividendCount()': w(len(DIVS)),
    'dividendReserve()': w(140 * U), 'accountsCount()': w(len(ACCOUNTS)), 'standard()': s('oRC-200R-EQ/1'),
    'ADMIN_ROLE()': 'a' * 64, 'REGISTRAR_ROLE()': 'b' * 64, 'SETTLEMENT_ROLE()': 'c' * 64, 'PAUSER_ROLE()': 'd' * 64,
}
IIDS = {'01ffc9a7', '36372b07', '2a2e6d37', '85d4218d'}
OK = lambda h: {'result': {'result': True}, 'constant_result': [h]}
REVERT = {'result': {'result': False, 'message': '524556455254'}, 'constant_result': ['']}


def const(body):
    sel, par, target = body.get('function_selector'), body.get('parameter', ''), body.get('contract_address')
    if target == PAYA:
        return OK(s('TUSD') if sel == 'symbol()' else w(6) if sel == 'decimals()' else w(1_000_000000))
    if sel == 'payDividendBatch(uint256,address[])' and TIMEOUTS[0] > 0:
        TIMEOUTS[0] -= 1
        return {'result': {'code': 'OTHER_ERROR', 'message': TIMEOUT_MSG}}
    if sel == 'supportsInterface(bytes4)':
        return OK(w(1 if par[:8] in IIDS else 0))
    if sel in V:
        return OK(V[sel])
    if sel == 'dividendInfo(uint256)':
        ps, rd, pd, el, fu, pa = DIVS[int(par, 16)]
        return OK(w(ps) + w(rd) + w(pd) + w(el) + w(el * ps) + w(fu) + w(pa))
    if sel == 'dividendDue(uint256,address)':
        return OK(w(DUE[int(par[:64], 16)].get(par[88:128], 0)))
    a = par[24:64]
    if sel == 'balanceOf(address)':
        return OK(w(BAL.get(a, 0)))
    if sel == 'whitelisted(address)':
        return OK(w(1))
    if sel == 'frozen(address)':
        return OK(w(1 if a in FROZEN else 0))
    if sel == 'holderAt(uint256)':
        return OK('0' * 24 + HOLDERS[int(par, 16)])
    if sel == 'accountAt(uint256)':
        return OK('0' * 24 + ACCOUNTS[int(par, 16)])
    if sel == 'allowance(address,address)':
        return OK(w(0))
    if sel == 'hasRole(bytes32,address)':
        return OK(w(1))
    if sel.split('(')[0] in ('faceValue', 'rateBps', 'couponRateBps', 'currentPrice', 'issueDate', 'maturityDate'):
        return REVERT
    return OK('')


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
""" % (EQ, ME)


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
        await wait(pg, "document.querySelector('#mine').textContent.includes('Дивиденды к получению')", 'обзор с кошельком')

        # 1. обзор
        params = norm(await pg.locator('#params').inner_text())
        assert not (await pg.locator('#globalNote').inner_text()).strip()
        for want in ['oRC-200R-EQ/1', 'Объявленные акции\n1 000 шт.', 'В обращении без казначейства\n180 шт.', 'На казначействе\n20 шт.',
                     'Можно разместить ещё\n795 шт.', 'Дивидендов объявлено\n3', 'Резерв дивидендов\n140 TUSD']:
            assert want in params, (want, params)
        assert 'Номинал' not in params and 'Погашение' not in params
        assert await pg.locator('#sPriceT').inner_text() == 'Акций в обращении' and await pg.locator('#sPrice').inner_text() == '180'
        assert 'следующая фиксация' in await pg.locator('#sMat').inner_text()
        assert await pg.locator('#eqCard').is_visible() and not await pg.locator('#cbCard').is_visible()
        rows = [norm(r) for r in await pg.locator('#eqBody tr').all_inner_texts()]
        assert len(rows) == 3, rows
        assert 'выплачивается' in rows[0] and '190 TUSD' in rows[0] and '50 TUSD' in rows[0], rows[0]
        assert 'зафиксирован — внесите 370 TUSD' in rows[1], rows[1]
        assert 'объявлен, ждёт фиксации' in rows[2] and '0,5 TUSD' in rows[2], rows[2]
        assert await pg.locator('#fundTitle').inner_text() == 'Резерв дивидендов'
        assert not await pg.locator('#fNextRow').is_visible(), 'строка «к ближайшему купону» скрыта'
        assert norm(await pg.locator('#fLiab').inner_text()) == '510 TUSD'   # (190 − 50) + 370
        assert norm(await pg.locator('#fGap').inner_text()) == '370 TUSD'
        assert 'не внесено 370 TUSD' in norm(await pg.locator('#fundFlag').inner_text())
        mine = norm(await pg.locator('#mine').inner_text())
        assert 'Акций\n100' in mine and '№0: 100 TUSD' in mine and '№1: 200 TUSD (с ' in mine, mine

        # 2. формы
        await pg.click('.tab[data-t=investor]')
        vis = lambda t: pg.locator('form.fn', has_text=t).first.is_visible()
        assert await vis('Получить дивиденд') and await vis('Акций на дату') and await vis('Дивиденд к получению')
        assert await vis('Перевести акции'), 'подпись «Перевести акции»'
        for hidden in ['Купить облигации', 'Погасить мои облигации', 'Получить мои купоны', 'Цена на дату', 'Доходность при цене', 'НКД на дату']:
            assert not await pg.locator('form.fn', has_text=hidden).count() or not await vis(hidden), hidden
        lbl = norm(await pg.locator('form.fn', has_text='Перевести акции').first.inner_text())
        assert 'облигац' not in lbl.lower(), lbl
        await pg.click('.tab[data-t=issuer]')
        assert await vis('Объявить дивиденд') and await vis('Внести дивиденд') and await vis('Аннулировать выкупленные акции')
        assert not await pg.locator('#f-fund').is_visible() and not await vis('Прямая покупка инвесторами')
        assert await pg.locator('#f-fundDiv input').input_value() == '1', 'номер дивиденда для внесения'
        assert 'дивиденд' in (await pg.locator('form.fn', has_text='Вывести излишек').first.inner_text())
        await pg.click('.tab[data-t=kase]')
        assert 'контракт её не ограничивает' in await pg.locator('form.fn', has_text='Размещение на аукционе').first.inner_text()

        # 3. реестр и подстановка получателей дивиденда
        await pg.click('.tab[data-t=registrar]')
        assert await pg.locator('#f-payDividend').is_visible() and await pg.locator('#regToDividend').is_visible() and not await pg.locator('#regToCoupons').is_visible()
        assert await pg.locator('#regDueTh').inner_text() == 'Дивиденд к получению'
        await pg.click('#regToDividend')
        await wait(pg, "document.querySelector('#f-payDividend textarea').value.length > 0", 'список получателей')
        assert await pg.locator('#f-payDividend input').input_value() == '1'
        lst = (await pg.locator('#f-payDividend textarea').input_value()).split('\n')
        assert lst == [ME, b58(H2), b58(SOLD)], lst
        reg = norm(await pg.locator('#regBody').inner_text())
        assert 'продал после фиксации, дивиденд не получен' in reg and '200 TUSD' in reg and '60 TUSD' in reg, reg
        info = norm(await pg.locator('#regInfo').inner_text())
        assert 'Держателей: 4' in info and 'дивиденд №1' in info and 'к выплате 3' in info, info

        # 4. выплата дивиденда пакетом
        await pg.locator('#f-payDividend button[type=submit]').click()
        await wait(pg, "document.querySelector('#f-payDividend .out').textContent.startsWith('Выполнено')", 'выплата дивиденда', 200)
        sent = [x for x in SENT if x['function_selector'] == 'payDividendBatch(uint256,address[])']
        assert len(sent) == 1, SENT
        par = sent[0]['parameter']
        assert par == w(1) + w(64) + w(3) + '0' * 24 + ME_HEX + '0' * 24 + H2 + '0' * 24 + SOLD, par
        signed = await pg.evaluate('window.__signed')
        assert signed and signed[-1].endswith(par), signed
        assert TIMEOUTS[0] == 0, 'первый пробный вызов упал по таймауту узла, консоль повторила его сама'

        # узел стабильно не успевает — понятное сообщение, транзакция не отправляется
        TIMEOUTS[0] = 10
        n = len(SENT)
        await pg.locator('#f-payDividend button[type=submit]').click()
        await wait(pg, "document.querySelector('#f-payDividend .out').textContent.includes('Узел сети не успел')", 'сообщение о таймауте узла', 200)
        out = await pg.locator('#f-payDividend .out').inner_text()
        assert 'не отказ контракта' in out and 'Контракт отклонит' not in out, out
        assert len(SENT) == n and TIMEOUTS[0] == 7, (len(SENT), TIMEOUTS)
        await b.close()
    assert not errs, errs
    print('Выполнено: управление акцией — обзор, дивиденды, резерв, формы, реестр, выплата пакетом; ошибки страницы:', errs)

asyncio.run(main())
