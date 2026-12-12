"""Новый выпуск: параметры, предпросмотр и развёртывание собственного контракта облигации.

Ноды Quasar и кошелёк OrgonLink подменены. Код контракта — встроенный в страницу; его подмена проверяется на копии страницы.
.

Проверяется:
  * предпросмотр: цена при размещении, даты, объём, оценка комиссии;
  * развёртывание: в транзакцию уходит ровно эталонный код + закодированные параметры,
    лимит комиссии не выше предела сети, подписанная транзакция отправляется в выбранную сеть,
    адрес нового контракта попадает в «Мои выпуски», кнопка «Открыть» переключает консоль на него;
  * ошибки параметров (размещение дольше срока) не доходят до сборки транзакции;
  * подменённый нодой код или подменённый эталон до подписи не доходят.

Запуск: python3 test/e2e_new_issue.py (нужны Python 3 и Playwright с Chromium).
"""
import asyncio, hashlib, json, os, re, tempfile
from playwright.async_api import async_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(os.path.join(HERE, '..', 'OrgonBond_console.html'), encoding='utf-8').read()

INIT = re.search(r"init: '([0-9a-f]+)'", SRC).group(1)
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
        assert await pg.locator('#v-newbond').is_visible(), 'вкладка «Новый выпуск» не открылась'
        assert await pg.input_value('#nbPay') != '', 'стейблкоин по умолчанию не подставлен'
        await pg.fill('#nbPay', PAY)
        await pg.fill('#nbName', 'Облигация XYZ 5% 12.2027')
        await pg.fill('#nbSymbol', 'XYZDB27')
        await pg.fill('#nbFace', '1000')
        await pg.fill('#nbRate', '5')
        await pg.fill('#nbSupply', '10000')
        await pg.fill('#nbStart', '2027-01-15T10:00')

        # 1. ошибка параметров не доходит до сборки
        await pg.fill('#nbPlace', '400')
        await pg.click('#nbCheck')
        out = await wait_out(pg, '#nbOut', lambda t, c: 'err' in c or c.endswith('ok'))
        assert 'короче срока' in out, out
        await pg.fill('#nbPlace', '30')

        # 2. предпросмотр
        await pg.click('#nbCheck')
        out = await wait_out(pg, '#nbOut', lambda t, c: c.endswith('ok') or 'err' in c)
        assert 'корректны' in out, out
        prev = norm(await pg.locator('#nbPreview').inner_text())
        for want in ['XYZDB27', '1 000 TUSD', '10 000 шт.', '10 000 000 TUSD по номиналу', '95,238', '5% годовых']:
            assert want in prev, (want, prev)
        assert '≈' not in prev.split('Конец размещения')[1].split('\n')[1], prev
        cost = norm(await pg.locator('#nbCost').inner_text())
        assert 'лимит 1 000 ORGON' in cost, cost
        assert await pg.inner_text('#nbDeploy') == 'Развернуть в тестнете'

        # 3. без отметки «проверил параметры» — не разворачивает
        await pg.click('#nbDeploy')
        out = await wait_out(pg, '#nbDeployOut', lambda t, c: 'err' in c)
        assert 'Отметьте' in out and not S['deploy'], out

        # 4. нода подменила код — до подписи не доходит
        S['mode'] = 'nodeTamper'
        await pg.check('#nbAgree')
        await pg.click('#nbDeploy')
        out = await wait_out(pg, '#nbDeployOut', lambda t, c: 'err' in c or 'ok' in c)
        assert 'не совпадает с параметрами' in out and await pg.evaluate('window.__signs') == 0 and not S['broadcast'], out

        # 5. кошелёк вернул изменённую транзакцию — не отправляется
        S['mode'] = 'good'
        await pg.evaluate('window.__walletTamper = true')
        await pg.click('#nbDeploy')
        out = await wait_out(pg, '#nbDeployOut', lambda t, c: 'err' in c or 'ok' in c)
        assert 'Кошелёк вернул другую транзакцию' in out and not S['broadcast'], out
        await pg.evaluate('window.__walletTamper = false')

        # 6. успешное развёртывание
        S['deploy'].clear()
        await pg.click('#nbDeploy')
        out = await wait_out(pg, '#nbDeployOut', lambda t, c: c.endswith(' ok') or 'err' in c)
        assert 'Контракт развёрнут' in out, out
        d = S['deploy'][-1]
        start = await pg.evaluate("Math.floor(new Date('2027-01-15T10:00').getTime() / 1000)")
        args = await pg.evaluate('''([s, h]) => encodeTerms({ name: 'Облигация XYZ 5% 12.2027', symbol: 'XYZDB27', payHex: h, faceValue: 1000000000n, rateBps: 500n,
            issueDate: BigInt(s), termDays: 365n, placementDays: 30n, cutoffDays: 7n, maxSupply: 10000n })''', [start, '0159e242fad6b28a3dd7f05414e79d7a4078c3b2'])
        assert d['bytecode'] == INIT + args, 'в транзакцию ушёл не эталонный код с параметрами выпуска'
        assert d['fee_limit'] == 1000000000 and d['owner_address'] == 'oLpMZmrxykCpwUxwewrSnNMMbQMKYPyknc' and d['call_value'] == 0, d
        assert json.loads(d['abi'])[0]['type'] == 'Constructor'
        assert len(S['broadcast']) == 1 and S['broadcast'][0]['signature'], 'подписанная транзакция не отправлена в сеть'
        new_addr = await pg.evaluate("hex20ToAddr('%s')" % NEW_HEX)
        assert new_addr in out and '380,25 ORGON' in out, out
        issues = norm(await pg.locator('#nbIssues').inner_text())
        assert 'XYZDB27' in issues and 'развёрнут' in issues, issues
        log = await pg.evaluate('JSON.parse(localStorage.getItem("orgonBond.log"))[0]')
        assert log['status'] == 'выполнено' and log['net'] == 'testnet', log

        # 7. «Открыть выпуск в консоли» переключает консоль на новый контракт
        await pg.click('#nbDeployOut [data-open]')
        await pg.wait_for_timeout(300)
        cfg = await pg.evaluate('JSON.parse(localStorage.getItem("orgonBond.cfg"))')
        assert cfg['bond'] == new_addr and cfg['net'] == 'testnet', cfg
        assert await pg.locator('#v-overview').is_visible()

        # 8. подменённый эталонный код — развёртывание отменяется
        pg2 = await ctx.new_page()
        pg2.on('pageerror', lambda e: errs.append(str(e)))
        await pg2.goto('file://' + PAGE_BAD + '#newbond')
        await pg2.fill('#nbPay', PAY); await pg2.fill('#nbName', 'X'); await pg2.fill('#nbSymbol', 'X'); await pg2.fill('#nbSupply', '1')
        await pg2.click('#nbCheck')
        out = await wait_out(pg2, '#nbOut', lambda t, c: 'err' in c or c.endswith('ok'))
        assert 'SHA-256' in out, out

        await b.close()
    assert not errs, errs
    print('Выполнено: новый выпуск —', len(S['deploy']), 'сборок, 1 отправка, ошибки страницы:', errs)

asyncio.run(main())
