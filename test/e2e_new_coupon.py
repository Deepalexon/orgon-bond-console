"""Новый выпуск: купонная облигация oRC-200R-CB (шаблон OrgonCouponBond).

Ноды Quasar и кошелёк OrgonLink подменены, как в e2e_new_issue.py.

Проверяется:
  * тип «Купонная облигация» показывает поля купона и прячет «Срок обращения» дисконтной облигации;
  * ошибки параметров (размещение длиннее купонного периода) не доходят до сборки;
  * предпросмотр: купон, календарь, срок, цена «номинал + НКД», оценка комиссии;
  * развёртывание: в транзакцию уходит эталонный код OrgonCouponBond + закодированная структура Terms;
    выпуск попадает в «Мои выпуски» как купонная облигация, с кнопкой «Открыть»;
  * подменённый эталон кода не доходит до развёртывания.

Запуск: python3 test/e2e_new_coupon.py (нужны Python 3 и Playwright с Chromium).
"""
import asyncio, hashlib, json, os, re, tempfile
from playwright.async_api import async_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(os.path.join(HERE, '..', 'OrgonBond_console.html'), encoding='utf-8').read()

INIT = re.search(r"const COUPON_TEMPLATE = \{[\s\S]*?init: '([0-9a-f]+)'", SRC).group(1)
TMP = tempfile.mkdtemp()
PAGE = os.path.join(TMP, 'console.html')
open(PAGE, 'w', encoding='utf-8').write(SRC)
# копия страницы с изменённым кодом контракта: SHA-256 не сойдётся
PAGE_BAD = os.path.join(TMP, 'console_bad.html')
open(PAGE_BAD, 'w', encoding='utf-8').write(SRC.replace("init: '" + INIT, "init: '" + INIT[:-6] + 'ff0033', 1))

MOCK = re.search(r'MOCK = r"""(.*?)"""', open(os.path.join(HERE, 'e2e_wallet_base58.py'), encoding='utf-8').read(), re.S).group(1)
MOCK = MOCK.replace("if (!localStorage.getItem('orgonBond.cfg')) localStorage.setItem('orgonBond.cfg', JSON.stringify({ build: 'wallet', v: 4 }));", '')
MOCK += r"""
window.__signs = 0;
window.__walletTamper = false;
window.tron.tronWeb.trx.sign = async t => {
  window.__signs++;
  const s = JSON.parse(JSON.stringify(t)); s.signature = ['11'.repeat(65)];
  if (window.__walletTamper) s.raw_data.contract[0].parameter.value.new_contract.bytecode += '00';
  return s;
};
"""

PAY = 'oGzWavE88hA7jJYPhp6c4Ws6m9P6dZNGih'
NEW_HEX = 'ab' * 20
S = {'mode': 'good', 'deploy': [], 'broadcast': []}


def enc_uint(v):
    return '%064x' % v


def enc_str(s):
    b = s.encode().hex()
    return enc_uint(32) + enc_uint(len(s.encode())) + b + '0' * ((64 - len(b) % 64) % 64)


def handle(path, body):
    if path == 'getcontract':
        if body.get('value') == PAY:
            return {'bytecode': '6080', 'abi': {}}
        return {}
    if path == 'triggerconstantcontract':
        sel = body.get('function_selector')
        if sel == 'decimals()':
            return {'result': {'result': True}, 'constant_result': [enc_uint(6)]}
        if sel == 'symbol()':
            return {'result': {'result': True}, 'constant_result': [enc_str('TUSD')]}
        return {'result': {'result': True}, 'constant_result': [enc_uint(0)]}
    if path == 'getchainparameters':
        return {'chainParameter': [{'key': 'getEnergyFee', 'value': 100}, {'key': 'getMaxFeeLimit', 'value': 1000000000}, {'key': 'getTransactionFee', 'value': 10}]}
    if path == 'getaccount':
        return {'balance': 5000000000}
    if path == 'getaccountresource':
        return {}
    if path == 'deploycontract':
        S['deploy'].append(body)
        code = body['bytecode']
        if S['mode'] == 'nodeTamper':
            code = code[:-2] + ('00' if code[-2:] != '00' else '01')
        raw = '0a02' + code
        nc = {'bytecode': code, 'origin_address': body['owner_address'], 'name': body['name'], 'consume_user_resource_percent': 100, 'origin_energy_limit': 10000000}
        return {'visible': True, 'txID': hashlib.sha256(bytes.fromhex(raw)).hexdigest(), 'contract_address': '73' + NEW_HEX, 'raw_data_hex': raw,
                'raw_data': {'fee_limit': body['fee_limit'], 'contract': [{'type': 'CreateSmartContract', 'parameter': {'value': {'owner_address': body['owner_address'], 'new_contract': nc}}}]}}
    if path == 'broadcasttransaction':
        S['broadcast'].append(body)
        return {'result': True, 'txid': body['txID']}
    if path == 'gettransactioninfobyid':
        return {'id': body['value'], 'contract_address': '41' + NEW_HEX, 'fee': 380250000, 'receipt': {'result': 'SUCCESS', 'energy_fee': 380000000, 'net_fee': 250000}}
    return {}


async def on_node(route):
    path = route.request.url.rsplit('/', 1)[1]
    body = json.loads(route.request.post_data or '{}')
    await route.fulfill(status=200, content_type='application/json', headers={'Access-Control-Allow-Origin': '*'}, body=json.dumps(handle(path, body)))


def norm(t):
    return t.replace('\u202f', ' ').replace('\xa0', ' ')


async def wait_out(pg, sel, done):
    for _ in range(300):
        t = await pg.locator(sel).inner_text()
        cls = await pg.locator(sel).get_attribute('class')
        if done(t, cls):
            return norm(t)
        await pg.wait_for_timeout(100)
    return norm(await pg.locator(sel).inner_text())


async def main():
    errs = []
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context()
        await ctx.route('https://quasargate.orgon.space/wallet/*', on_node)
        await ctx.add_init_script(MOCK)
        pg = await ctx.new_page()
        pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.goto('file://' + PAGE)
        await pg.evaluate('localStorage.removeItem("orgonBond.issues")')
        await pg.reload()
        await pg.click('#connectBtn')
        await pg.wait_for_timeout(600)
        await pg.click('.tab[data-t=newbond]')

        # 1. поля по типу
        assert await pg.locator('#nbTerm').is_visible() and not await pg.locator('#cbFreq').is_visible()
        await pg.select_option('#nbKind', 'coupon')
        assert not await pg.locator('#nbTerm').is_visible(), 'срок обращения DB виден у купонной'
        assert await pg.locator('#cbFreq').is_visible() and await pg.locator('#cbCount').is_visible() and await pg.locator('#nbPay').is_visible()
        assert 'Ставка купона' in await pg.locator('#nbRateLbl').inner_text()
        await pg.fill('#nbPay', PAY)
        await pg.fill('#nbName', 'Купонная XYZ 8% 2029')
        await pg.fill('#nbSymbol', 'XYZCB29')
        await pg.fill('#nbFace', '1000')
        await pg.fill('#nbRate', '8')
        await pg.fill('#nbSupply', '10000')
        await pg.fill('#nbStart', '2027-01-15T10:00')
        await pg.select_option('#cbFreq', '2')
        await pg.fill('#cbCount', '4')

        # 2. ошибка: размещение длиннее купонного периода (182,5 дня)
        await pg.fill('#nbPlace', '183')
        await pg.click('#nbCheck')
        out = await wait_out(pg, '#nbOut', lambda t, c: 'err' in c or c.endswith('ok'))
        assert 'не позже первого купона' in out, out
        await pg.fill('#nbPlace', '30')
        await pg.fill('#nbCutoff', '183')
        await pg.click('#nbCheck')
        out = await wait_out(pg, '#nbOut', lambda t, c: 'err' in c or c.endswith('ok'))
        assert 'последнем купонном периоде' in out, out
        await pg.fill('#nbCutoff', '7')

        # 3. предпросмотр
        await pg.click('#nbCheck')
        out = await wait_out(pg, '#nbOut', lambda t, c: c.endswith('ok') or 'err' in c)
        assert 'корректны' in out, out
        prev = norm(await pg.locator('#nbPreview').inner_text())
        for want in ['Купонная облигация oRC-200R-CB', '8% годовых', '40 TUSD · 2 раза в год, период 182,5 дн.', '4 купона · 2 г.',
                     'от 1 000 TUSD в начале до 1 006,575342 TUSD в конце размещения', '15 янв. 2027 г., 10:00', '16 июл. 2027 г., 22:00 · 15 янв. 2028 г., 10:00', '14 янв. 2029 г., 10:00 — номинал и последний купон', 'держателям на момент даты купона',
                     'OrgonCouponBond · oRC-200R-CB/1', '1 600 000 TUSD за весь срок']:
            assert want in prev, (want, prev)
        cost = norm(await pg.locator('#nbCost').inner_text())
        assert 'Комиссия ≈ 44' in cost, cost

        # 4. развёртывание
        await pg.check('#nbAgree')
        await pg.click('#nbDeploy')
        out = await wait_out(pg, '#nbDeployOut', lambda t, c: c.endswith(' ok') or 'err' in c)
        assert 'Купонная облигация развёрнута' in out, out
        d = S['deploy'][-1]
        start = await pg.evaluate("() => Math.floor(new Date('2027-01-15T10:00').getTime() / 1000)")
        payhex = await pg.evaluate("addrToHex20('%s')" % PAY)
        args = await pg.evaluate("""([h, st]) => encodeCouponTerms({ name: 'Купонная XYZ 8% 2029', symbol: 'XYZCB29', payHex: h, faceValue: 1000000000n, rateBps: 800n,
            couponsPerYear: 2n, couponCount: 4n, issueDate: BigInt(st), placementDays: 30n, cutoffDays: 7n, maxSupply: 10000n })""", [payhex, start])
        assert d['bytecode'] == INIT + args, 'в транзакцию ушёл не эталонный код купонной облигации с параметрами'
        assert d['name'] == 'OrgonCouponBond' and d['fee_limit'] == 1000000000, d
        assert any(e.get('name') == 'claimCoupons' for e in json.loads(d['abi']))
        assert await pg.locator('#nbDeployOut [data-open]').count() == 1, 'у купонной облигации есть «Открыть выпуск в консоли»'
        issues = norm(await pg.locator('#nbIssues').inner_text())
        assert 'XYZCB29' in issues and 'купонная облигация' in issues, issues
        rec = await pg.evaluate('JSON.parse(localStorage.getItem("orgonBond.issues"))[0]')
        assert rec['kind'] == 'coupon', rec
        assert await pg.locator('#nbIssues [data-open]').count() == 1, 'в «Моих выпусках» есть «Открыть»'

        # 5. ежемесячный купон: календарь сворачивается
        await pg.select_option('#cbFreq', '12')
        await pg.fill('#cbCount', '24')
        await pg.click('#nbCheck')
        await wait_out(pg, '#nbOut', lambda t, c: c.endswith('ok') or 'err' in c)
        prev = norm(await pg.locator('#nbPreview').inner_text())
        assert '(всего 24)' in prev and '12 раз в год, период 30,417 дн.' in prev and '24 купона · 2 г.' in prev, prev

        # 6. подменённый эталон
        pg2 = await ctx.new_page()
        pg2.on('pageerror', lambda e: errs.append(str(e)))
        await pg2.goto('file://' + PAGE_BAD + '#newbond')
        await pg2.select_option('#nbKind', 'coupon')
        await pg2.fill('#nbPay', PAY); await pg2.fill('#nbName', 'X'); await pg2.fill('#nbSymbol', 'X'); await pg2.fill('#nbSupply', '1')
        await pg2.click('#nbCheck')
        out = await wait_out(pg2, '#nbOut', lambda t, c: 'err' in c or c.endswith('ok'))
        assert 'SHA-256' in out, out
        await b.close()
    assert not errs, errs
    print('Выполнено: новая купонная облигация — развёрнута, предпросмотр и проверки работают, ошибки страницы:', errs)

asyncio.run(main())
