"""Сборка транзакций и проверка перед подписью.

Воспроизводит ошибку OrgonLink 0.21.x: transactionBuilder.triggerSmartContract теряет
параметры вызова (в data остаётся только селектор функции), а подпись ставится на любой txID.

Проверяется:
  * по умолчанию транзакция собирается через ноду, параметры доходят до подписи;
  * если выбран сборщик «через кошелёк» и он потерял параметры — страница пересобирает через ноду;
  * подменённые параметры или txID, не совпадающий с телом, до подписи не доходят.

Запуск: python3 test/e2e_build_check.py (нужны Python 3 и Playwright с Chromium).
"""
import asyncio, hashlib, json, os, re
from playwright.async_api import async_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
MOCK = re.search(r'MOCK = r"""(.*?)"""', open(os.path.join(HERE, 'e2e_wallet_base58.py'), encoding='utf-8').read(), re.S).group(1)
MOCK = MOCK.replace("if (!localStorage.getItem('orgonBond.cfg')) localStorage.setItem('orgonBond.cfg', JSON.stringify({ build: 'wallet', v: 4 }));", '')
MOCK += r"""
window.__signed = [];
window.__mkTx = async (target, owner, data) => {
  const raw = '0a02' + data;
  const id = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', new Uint8Array(raw.match(/../g).map(x => parseInt(x, 16))))), b => b.toString(16).padStart(2, '0')).join('');
  return { result: { result: true }, transaction: { txID: id, raw_data_hex: raw, raw_data: { contract: [{ type: 'TriggerSmartContract', parameter: { value: { data, owner_address: owner, contract_address: target } } }] } } };
};
// кошелёк с ошибкой: параметры теряются, тело и txID согласованы
window.tron.tronWeb.transactionBuilder.triggerSmartContract = async (target, sig, opts) => { window.__calls.push({ wallet: sig }); return window.__mkTx(target, opts.ownerAddress, 'deadbeef'); };
(() => { const t = window.tron.tronWeb.trx; const s = t.sign; t.sign = async x => { window.__signed.push(x.raw_data.contract[0].parameter.value.data); return s(x); }; })();
"""

MODE = {'v': 'good'}
node_calls = []


def node_tx(body):
    data = 'deadbeef' + body['parameter']
    if MODE['v'] == 'tamper':
        data = data[:-1] + ('0' if data[-1] != '0' else '1')
    raw = '0a02' + data
    txid = hashlib.sha256(bytes.fromhex(raw)).hexdigest()
    if MODE['v'] == 'badid':
        txid = '00' * 32
    v = {'data': data, 'owner_address': body['owner_address'], 'contract_address': body['contract_address']}
    return {'result': {'result': True}, 'transaction': {'txID': txid, 'raw_data_hex': raw, 'raw_data': {'contract': [{'type': 'TriggerSmartContract', 'parameter': {'value': v}}]}}}


async def on_node(route):
    body = json.loads(route.request.post_data)
    node_calls.append(body)
    await route.fulfill(status=200, content_type='application/json', headers={'Access-Control-Allow-Origin': '*'}, body=json.dumps(node_tx(body)))


async def grant(pg):
    await pg.click('.tab[data-t=issuer]')
    f = pg.locator('form.fn', has_text='Выдать роль')
    await f.locator('input').fill('oGzWavE88hA7jJYPhp6c4Ws6m9P6dZNGih')
    await f.locator('button[type=submit]').click()
    for _ in range(80):
        out = await f.locator('.out').inner_text()
        if out.startswith(('Выполнено', 'Собранная', 'Контракт', 'Транзакция', 'Отправлено (')) or 'class="out err' in await f.locator('.out').evaluate('e => e.outerHTML'):
            break
        await pg.wait_for_timeout(100)
    await pg.wait_for_timeout(200)
    return await f.locator('.out').inner_text()


async def main():
    path = 'file://' + os.path.join(HERE, '..', 'OrgonBond_console.html')
    errs = []
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context()
        await ctx.route('https://quasargate.orgon.space/wallet/triggersmartcontract', on_node)
        await ctx.route('https://quasargate.orgon.space/wallet/getchainparameters', lambda r: r.fulfill(status=200, content_type='application/json', headers={'Access-Control-Allow-Origin': '*'}, body='{"chainParameter":[{"key":"getMaxFeeLimit","value":15000000000}]}'))
        await ctx.add_init_script(MOCK)

        async def page(cfg=None):
            pg = await ctx.new_page()
            pg.on('pageerror', lambda e: errs.append(str(e)))
            await pg.goto(path)
            await pg.evaluate('c => c ? localStorage.setItem("orgonBond.cfg", JSON.stringify(c)) : localStorage.removeItem("orgonBond.cfg")', cfg)
            await pg.reload()
            await pg.wait_for_timeout(1200)
            return pg

        role = 'a' * 64
        want = role + '0' * 24 + '0159e242fad6b28a3dd7f05414e79d7a4078c3b2'  # ADMIN_ROLE + адрес oGzWav…

        # 1. по умолчанию — сборка через ноду
        pg = await page()
        assert await pg.evaluate("document.getElementById('cBuild').value") == 'node'
        out = await grant(pg)
        assert out.startswith('Выполнено'), out
        assert node_calls[-1]['parameter'] == want and node_calls[-1]['visible'] is True, node_calls[-1]
        assert await pg.evaluate('window.__signed') == ['deadbeef' + want]
        assert not [c for c in await pg.evaluate('window.__calls') if 'wallet' in c], 'сборщик кошелька не должен вызываться'
        await pg.close()

        # 2. старые сохранённые настройки (v3, build: wallet) переводятся на ноду
        pg = await page({'net': 'testnet', 'bond': 'oN417Aw3UvTPH2ABBSweiSHaunYj1B2gV5', 'build': 'wallet', 'fee': '15000', 'read': 'auto', 'wparam': 'abi', 'waddr': 'auto', 'fmt': '0x', 'pre': True, 'v': 3})
        assert await pg.evaluate("document.getElementById('cBuild').value") == 'node'
        await pg.close()

        # 3. выбран сборщик кошелька, он теряет параметры — пересборка через ноду
        n = len(node_calls)
        pg = await page({'build': 'wallet', 'v': 4})
        out = await grant(pg)
        assert out.startswith('Выполнено'), out
        assert [c for c in await pg.evaluate('window.__calls') if 'wallet' in c], 'должна быть попытка сборки кошельком'
        assert len(node_calls) == n + 1
        assert await pg.evaluate('window.__signed') == ['deadbeef' + want], 'подписана транзакция без параметров'
        await pg.close()

        # 4. нода вернула подменённые параметры — до подписи не доходит
        for mode, why in (('tamper', 'параметры вызова потеряны или изменены'), ('badid', 'txID не совпадает с телом транзакции')):
            MODE['v'] = mode
            pg = await page()
            out = await grant(pg)
            assert 'Подпись отменена' in out and why in out, out
            assert await pg.evaluate('window.__signed') == [], mode
            await pg.close()
        await b.close()
    assert not errs, errs
    print('errors: []')
    print('Сборка и проверка перед подписью: все проверки пройдены')

asyncio.run(main())
