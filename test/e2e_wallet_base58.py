import asyncio, json, os, sys
from playwright.async_api import async_playwright

MOCK = r"""
(() => {
  const now = Math.floor(Date.now()/1000), D = 86400;
  const PAY = '0159e242fad6b28a3dd7f05414e79d7a4078c3b2';
  const H1 = '1111111111111111111111111111111111111111', H2 = '2222222222222222222222222222222222222222';
  const V = {
    'name()':['string','Orgon Discount Bond 5% 12.2027'], 'symbol()':['string','ODB27'], 'isin()':['string',''], 'FACE_CURRENCY()':['string','USD'],
    'paymentToken()':['address',PAY], 'paymentDecimals()':['uint256',6n], 'faceValue()':['uint256',1000000000n], 'rateBps()':['uint256',500n],
    'issueDate()':['uint256',BigInt(now-10*D)], 'maturityDate()':['uint256',BigInt(now+355*D)], 'placementEndDate()':['uint256',BigInt(now+20*D)],
    'tradingCutoffDate()':['uint256',BigInt(now+350*D)], 'maxSupply()':['uint256',100000n], 'totalSupply()':['uint256',1500n],
    'totalRedeemed()':['uint256',0n], 'totalCancelled()':['uint256',0n], 'treasury()':['address',H1], 'paused()':['bool',false],
    'directSubscriptionEnabled()':['bool',true], 'freeTransfersEnabled()':['bool',true], 'currentPrice()':['uint256',953640000n],
    'redemptionLiability()':['uint256',1500000000000n], 'redemptionReserve()':['uint256',400000000000n], 'holdersCount()':['uint256',2n],
    'ADMIN_ROLE()':['bytes32','a'.repeat(64)], 'REGISTRAR_ROLE()':['bytes32','b'.repeat(64)], 'SETTLEMENT_ROLE()':['bytes32','c'.repeat(64)], 'PAUSER_ROLE()':['bytes32','d'.repeat(64)],
    'balanceOf(address)':['uint256',1000n], 'whitelisted(address)':['bool',true], 'frozen(address)':['bool',false],
    'allowance(address,address)':['uint256',0n], 'hasRole(bytes32,address)':['bool',true], 'holderAt(uint256)':['address',H2],
    'priceAt(uint256)':['uint256',952380952n], 'canTransfer(address,address,uint256)':['uint256',3n]
  };
  window.__calls = [];
  // этот тест проверяет сборку через кошелёк (формы адресов для разных версий OrgonLink)
  if (!localStorage.getItem('orgonBond.cfg')) localStorage.setItem('orgonBond.cfg', JSON.stringify({ build: 'wallet', v: 4 }));
  const enc = (t,v) => t==='string' ? abiEncode([{type:'string',value:v}]) : t==='address' ? v.padStart(64,'0') : t==='bool' ? (v?'1':'0').padStart(64,'0') : t==='bytes32' ? v : v.toString(16).padStart(64,'0');
  const tb = {
    async triggerConstantContract(target, sig, o, params) {
      const owner = (o && o.ownerAddress) || 'oNTy9Kxxxxxxxxxxxxxxxxxxxxxxxxxxxx';
      const bad = 'class org.tron.core.services.http.JsonFormat$ParseException : 1:18: INVALID base58 String, Illegal character 0 at 22';
      if (!/^o/.test(owner) || !/^o/.test(target)) throw bad;
      if (typeof params !== 'string') throw bad;
      if (sig === 'balanceOf(address)') window.__balParam = params;
      if (target === 'oGzWavE88hA7jJYPhp6c4Ws6m9P6dZNGih' && sig === 'symbol()') return {result:{result:true}, constant_result:[enc('string','LUSD')]};
      const v = V[sig];
      if (!v) { window.__calls.push({sim:sig, params}); return {result:{result:true}, constant_result:['']}; }
      return {result:{result:true}, constant_result:[enc(v[0], v[1])]};
    },
    async triggerSmartContract(target, sig, opts, params) { const owner = opts.ownerAddress; if (!/^o/.test(owner||'') || typeof params !== 'string') return {Error:'class org.tron.core.services.http.JsonFormat$ParseException : 1:18: INVALID base58 String, Illegal character 0 at 22'}; window.__calls.push({target, sig, opts, params, owner}); const data = 'deadbeef' + params, raw = '0a02' + data; const id = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', new Uint8Array(raw.match(/../g).map(x => parseInt(x, 16))))), b => b.toString(16).padStart(2, '0')).join(''); return {result:{result:true}, transaction:{txID:id, raw_data_hex:raw, raw_data:{contract:[{type:'TriggerSmartContract', parameter:{value:{data, owner_address:owner, contract_address:target}}}]}}}; }
  };
  const ow = { defaultAddress:{base58:'oLpMZmrxykCpwUxwewrSnNMMbQMKYPyknc'}, transactionBuilder: tb,
    trx: { async sign(t){return t;}, async sendRawTransaction(t){return {result:true, txid:t.txID};}, async getTransactionInfo(id){return {id, receipt:{result:'SUCCESS'}};} },
    on(){} , async requestAccess(){} };
  window.tron = { tronWeb: ow, async request(){ return ['ok']; } };
})();
"""

async def main():
    path = 'file://' + os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'OrgonBond_console.html')
    async with async_playwright() as p:
        b = await p.chromium.launch()
        pg = await b.new_page(viewport={'width': 1280, 'height': 900})
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.on('console', lambda m: m.type == 'error' and errs.append(m.text))
        # параметры сети: страница не ставит лимит комиссии выше предела сети
        await pg.route('https://quasargate.orgon.space/wallet/getchainparameters', lambda r: r.fulfill(status=200, content_type='application/json', headers={'Access-Control-Allow-Origin': '*'}, body='{"chainParameter":[{"key":"getMaxFeeLimit","value":15000000000}]}'))
        await pg.add_init_script(MOCK)
        await pg.goto(path)
        await pg.wait_for_timeout(1500)
        print('phase:', await pg.text_content('#phase'))
        print('price:', await pg.text_content('#sPrice'), await pg.text_content('#sPricePct'))
        print('gap:', await pg.text_content('#fGap'))
        print('note:', await pg.inner_text('#globalNote'))
        await pg.screenshot(path='/tmp/shot_overview.png', full_page=True)
        # registrar: whitelist two addresses
        await pg.click('.tab[data-t=registrar]')
        form = pg.locator('form.fn', has_text='Белый список (KYC)')
        await form.locator('textarea').fill('oGzWavE88hA7jJYPhp6c4Ws6m9P6dZNGih\noLpMZmrxykCpwUxwewrSnNMMbQMKYPyknc')
        await form.locator('button[type=submit]').click()
        await pg.wait_for_timeout(4000)
        print('out:', await form.locator('.out').inner_text())
        # kase settleDvP
        await pg.click('.tab[data-t=kase]')
        f2 = pg.locator('form.fn', has_text='Расчёт сделки (DvP)')
        ins = f2.locator('input')
        for i, v in enumerate(['oGzWavE88hA7jJYPhp6c4Ws6m9P6dZNGih', 'oLpMZmrxykCpwUxwewrSnNMMbQMKYPyknc', '5', '4 768,2', 'KASE-0001']):
            await ins.nth(i).fill(v)
        await f2.locator('button[type=submit]').click()
        await pg.wait_for_timeout(4000)
        print('out2:', await f2.locator('.out').inner_text())
        # bad address validation
        await pg.click('.tab[data-t=investor]')
        f3 = pg.locator('form.fn', has_text='Перевести облигации').first
        await f3.locator('input').nth(0).fill('oGzWavE88hA7jJYPhp6c4Ws6m9P6dZNGiX')
        await f3.locator('input').nth(1).fill('1')
        await f3.locator('button[type=submit]').click()
        await pg.wait_for_timeout(500)
        print('out3:', await f3.locator('.out').inner_text())
        q = pg.locator('form.fn', has_text='Цена на дату')
        await q.locator('button').click(); await pg.wait_for_timeout(500)
        print('q:', await q.locator('.out').inner_text())
        await pg.screenshot(path='/tmp/shot_investor.png', full_page=False)
        calls = await pg.evaluate('window.__calls')
        print(json.dumps([c for c in calls if 'sig' in c], ensure_ascii=False, indent=1))
        await pg.set_viewport_size({'width': 390, 'height': 844})
        await pg.click('.tab[data-t=overview]')
        await pg.screenshot(path='/tmp/shot_mobile.png', full_page=False)
        print('balParam:', await pg.evaluate('window.__balParam'))
        print('mine:', await pg.inner_text('#mine'))
        print('errors:', errs)
        await b.close()

asyncio.run(main())
