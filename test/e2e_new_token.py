"""Новый выпуск: токен oRC-20 (шаблон ORC20Token).

Ноды Quasar и кошелёк OrgonLink подменены, как в e2e_new_issue.py.

Проверяется:
  * выбор типа «Токен oRC-20» прячет поля облигации и показывает поля токена;
    поле «Максимальный объём» видно только при включённом довыпуске;
  * ошибки параметров (максимум меньше начального объёма) не доходят до сборки;
  * предпросмотр: объём, довыпуск, владелец, код контракта, оценка комиссии;
  * развёртывание: в транзакцию уходит ровно эталонный код ORC20Token + закодированные аргументы,
    токен попадает в «Мои выпуски» без кнопки «Открыть»;
  * токен без довыпуска и паузы — без владельца;
  * подменённый эталон кода не доходит до развёртывания.

Запуск: python3 test/e2e_new_token.py (нужны Python 3 и Playwright с Chromium).
"""
import asyncio, hashlib, json, os, re, tempfile
from playwright.async_api import async_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(os.path.join(HERE, '..', 'OrgonBond_console.html'), encoding='utf-8').read()

INIT = re.search(r"const TOKEN_TEMPLATE = \{[\s\S]*?init: '([0-9a-f]+)'", SRC).group(1)
TMP = tempfile.mkdtemp()
PAGE = os.path.join(TMP, 'console.html')
open(PAGE, 'w', encoding='utf-8').write(SRC)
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

        # 1. переключение типа выпуска
        assert await pg.locator('#nbPay').is_visible() and not await pg.locator('#tkSupply').is_visible()
        await pg.select_option('#nbKind', 'token')
        assert not await pg.locator('#nbPay').is_visible() and not await pg.locator('#nbFace').is_visible(), 'поля облигации видны у токена'
        assert await pg.locator('#tkSupply').is_visible() and await pg.locator('#tkBurn').is_visible()
        assert not await pg.locator('#tkCap').is_visible(), 'максимальный объём виден без довыпуска'
        await pg.check('#tkMint')
        assert await pg.locator('#tkCap').is_visible(), 'максимальный объём не появился'

        await pg.fill('#nbName', 'Токен XYZ')
        await pg.fill('#nbSymbol', 'XYZ')
        await pg.fill('#tkDec', '6')
        await pg.fill('#tkSupply', '1 000 000')

        # 2. ошибка параметров не доходит до сборки
        await pg.fill('#tkCap', '10')
        await pg.click('#nbCheck')
        out = await wait_out(pg, '#nbOut', lambda t, c: 'err' in c or c.endswith('ok'))
        assert 'меньше начального' in out, out
        await pg.fill('#tkCap', '5 000 000')
        await pg.check('#tkPause')

        # 3. предпросмотр
        await pg.click('#nbCheck')
        out = await wait_out(pg, '#nbOut', lambda t, c: c.endswith('ok') or 'err' in c)
        assert 'корректны' in out, out
        prev = norm(await pg.locator('#nbPreview').inner_text())
        for want in ['Токен oRC-20', 'Токен XYZ', '1 000 000 XYZ', 'до 5 000 000 XYZ', 'oLpMZmrxykCpwUxwewrSnNMMbQMKYPyknc', 'ORC20Token · oRC-20', 'Сжигание\nнет']:
            assert want in prev, (want, prev)
        cost = norm(await pg.locator('#nbCost').inner_text())
        assert 'Комиссия ≈ 140' in cost and 'лимит 1 000 ORGON' in cost, cost

        # 4. развёртывание
        await pg.check('#nbAgree')
        await pg.click('#nbDeploy')
        out = await wait_out(pg, '#nbDeployOut', lambda t, c: c.endswith(' ok') or 'err' in c)
        assert 'Токен развёрнут' in out, out
        d = S['deploy'][-1]
        args = await pg.evaluate("""() => encodeTokenArgs({ name: 'Токен XYZ', symbol: 'XYZ', decimals: 6, supply: 1000000000000n, cap: 5000000000000n, mint: true, burn: false, pause: true })""")
        assert d['bytecode'] == INIT + args, 'в транзакцию ушёл не эталонный код токена с аргументами'
        assert d['name'] == 'ORC20Token' and d['fee_limit'] == 1000000000 and d['call_value'] == 0, d
        assert any(e.get('name') == 'mint' for e in json.loads(d['abi']))
        assert len(S['broadcast']) == 1 and S['broadcast'][0]['signature']
        assert not await pg.locator('#nbDeployOut [data-open]').count(), 'у токена не должно быть «Открыть в консоли»'
        issues = norm(await pg.locator('#nbIssues').inner_text())
        assert 'XYZ' in issues and 'токен oRC-20' in issues and 'развёрнут' in issues, issues
        assert not await pg.locator('#nbIssues [data-open]').count()
        rec = await pg.evaluate('JSON.parse(localStorage.getItem("orgonBond.issues"))[0]')
        assert rec['kind'] == 'token', rec

        # 5. без довыпуска и паузы — без владельца
        await pg.uncheck('#tkMint'); await pg.uncheck('#tkPause'); await pg.check('#tkBurn')
        assert not await pg.locator('#tkCap').is_visible()
        await pg.click('#nbCheck')
        out = await wait_out(pg, '#nbOut', lambda t, c: c.endswith('ok') or 'err' in c)
        prev = norm(await pg.locator('#nbPreview').inner_text())
        assert 'нет, объём фиксирован' in prev and 'никто не может изменить' in prev and 'Сжигание\nда' in prev, prev

        # 6. обратно к облигации
        await pg.select_option('#nbKind', 'bond')
        assert await pg.locator('#nbPay').is_visible() and not await pg.locator('#tkSupply').is_visible()
        assert 'Нажмите' in await pg.locator('#nbPreview').inner_text(), 'предпросмотр не сброшен'

        # 7. подменённый эталонный код токена — развёртывание отменяется
        pg2 = await ctx.new_page()
        pg2.on('pageerror', lambda e: errs.append(str(e)))
        await pg2.goto('file://' + PAGE_BAD + '#newbond')
        await pg2.select_option('#nbKind', 'token')
        await pg2.fill('#nbName', 'X'); await pg2.fill('#nbSymbol', 'X'); await pg2.fill('#tkSupply', '1')
        await pg2.click('#nbCheck')
        out = await wait_out(pg2, '#nbOut', lambda t, c: 'err' in c or c.endswith('ok'))
        assert 'SHA-256' in out, out

        await b.close()
    assert not errs, errs
    print('Выполнено: новый токен oRC-20 — развёрнут, предпросмотр и проверки работают, ошибки страницы:', errs)

asyncio.run(main())
