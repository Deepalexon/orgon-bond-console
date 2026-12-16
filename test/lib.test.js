// Тесты адресов Orgon и ABI-кодирования. Библиотека берётся прямо из OrgonBond_console.html
// (первый <script>), результат сверяется с эталонной реализацией ethers.
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');
const { ethers } = require('ethers');

const html = fs.readFileSync(path.join(__dirname, '..', 'OrgonBond_console.html'), 'utf8');
const libSrc = html.match(/<script>([\s\S]*?)<\/script>/)[1];
const ctx = vm.createContext({ TextEncoder, TextDecoder, crypto: globalThis.crypto });
vm.runInContext(libSrc + '\n;globalThis.L = { addrToHex20, hex20ToAddr, abiEncode, abiDecode, decodeRevert, toBytes32, parseUnits, formatUnits, encodeTerms, termsProblem, encodeTokenArgs, tokenProblem, TOKEN_TEMPLATE, COUPON_TEMPLATE, encodeCouponTerms, couponTermsProblem, couponSchedule, SHARE_TEMPLATE, encodeShareTerms, shareTermsProblem, bondSchedule, bondPrice, deployProblem, BOND_TEMPLATE };', ctx);
const L = ctx.L;

(async () => {
  const coder = ethers.AbiCoder.defaultAbiCoder();
  // Стейблкоин выпуска: oGzWavE88hA7jJYPhp6c4Ws6m9P6dZNGih <-> 0x0159e242fad6b28a3dd7f05414e79d7a4078c3b2
  const h = await L.addrToHex20('oGzWavE88hA7jJYPhp6c4Ws6m9P6dZNGih');
  assert.strictEqual(h, '0159e242fad6b28a3dd7f05414e79d7a4078c3b2');
  assert.strictEqual(await L.hex20ToAddr(h), 'oGzWavE88hA7jJYPhp6c4Ws6m9P6dZNGih');
  const bond = await L.addrToHex20('oLpMZmrxykCpwUxwewrSnNMMbQMKYPyknc');
  assert.strictEqual(await L.hex20ToAddr(bond), 'oLpMZmrxykCpwUxwewrSnNMMbQMKYPyknc');
  await assert.rejects(L.addrToHex20('oGzWavE88hA7jJYPhp6c4Ws6m9P6dZNGiX')); // опечатка в адресе

  const a1 = '0x' + h, a2 = '0x' + bond;
  const cases = [
    [['address', 'uint256'], [{ type: 'address', value: h }, { type: 'uint256', value: 123456789n }], [a1, 123456789n]],
    [['address[]', 'bool'], [{ type: 'address[]', value: [h, bond] }, { type: 'bool', value: true }], [[a1, a2], true]],
    [['string'], [{ type: 'string', value: 'KZ2P00012345' }], ['KZ2P00012345']],
    [['string'], [{ type: 'string', value: '' }], ['']],
    [['address', 'address', 'uint256', 'uint256', 'bytes32'],
      [{ type: 'address', value: h }, { type: 'address', value: bond }, { type: 'uint256', value: 5n }, { type: 'uint256', value: 4761905000n }, { type: 'bytes32', value: L.toBytes32('KASE-123') }],
      [a1, a2, 5n, 4761905000n, ethers.encodeBytes32String('KASE-123')]],
    [['address[]'], [{ type: 'address[]', value: [] }], [[]]],
  ];
  for (const [types, mine, theirs] of cases) {
    assert.strictEqual(L.abiEncode(mine), coder.encode(types, theirs).slice(2), types.join(','));
  }
  assert.strictEqual(L.abiDecode('string', coder.encode(['string'], ['Orgon Bond 5%']).slice(2)), 'Orgon Bond 5%');
  assert.strictEqual(L.abiDecode('uint256', coder.encode(['uint256'], [952381n]).slice(2)), 952381n);
  assert.strictEqual(L.abiDecode('address', coder.encode(['address'], [a2]).slice(2)), bond);
  assert.strictEqual(L.decodeRevert('08c379a0' + coder.encode(['string'], ['Bond: missing role']).slice(2)), 'Bond: missing role');
  assert.strictEqual(L.parseUnits('1 000,5', 6), 1000500000n);
  assert.strictEqual(L.formatUnits(1000500000n, 6), '1 000,5');
  assert.throws(() => L.toBytes32('x'.repeat(33)));

  // ---- новый выпуск: встроенный код контракта ----
  const T0 = L.BOND_TEMPLATE;
  assert.strictEqual(require('crypto').createHash('sha256').update(Buffer.from(T0.init, 'hex')).digest('hex'), T0.sha256, 'SHA-256 встроенного кода');
  assert.ok(T0.init.endsWith('64736f6c63430008120033'), 'код развёртывания целиком, метаданные solc 0.8.18 в конце');
  assert.ok(T0.abi.some(e => e.type === 'Constructor' && e.inputs[0].type === 'tuple'), 'конструктор принимает Terms');
  for (const sig of ['grantRole', 'placeDvP', 'settleDvP', 'redeemBatch', 'priceAt']) assert.ok(T0.abi.some(e => e.name === sig), 'в ABI есть ' + sig);
  assert.strictEqual(T0.standard, 'oRC-200R-DB/1', 'версия 2: профиль oRC-200R-DB/1');
  for (const sig of ['supportsInterface', 'standard']) assert.ok(T0.abi.some(e => e.name === sig), 'версия 2: в ABI есть ' + sig);
  assert.strictEqual(T0.abi.length, 90, 'ABI версии 2: 88 записей версии 1 + 2 новые функции');
  // ---- новый выпуск: аргумент конструктора (структура Terms) ----
  // Эталон — аргументы реального развёртывания oN417Aw3UvTPH2ABBSweiSHaunYj1B2gV5 на Quasar.
  const REF_ARGS = '0000000000000000000000000000000000000000000000000000000000000020' +
    '0000000000000000000000000000000000000000000000000000000000000140' +
    '0000000000000000000000000000000000000000000000000000000000000180' +
    '000000000000000000000000b9ade5ff6c127c508e0d6a3d1380af0702f8cb11' +
    '0000000000000000000000000000000000000000000000000000000005f5e100' +
    '00000000000000000000000000000000000000000000000000000000000001f4' +
    '0000000000000000000000000000000000000000000000000000000000000000' +
    '000000000000000000000000000000000000000000000000000000000000016d' +
    '000000000000000000000000000000000000000000000000000000000000001e' +
    '0000000000000000000000000000000000000000000000000000000000000007' +
    '00000000000000000000000000000000000000000000000000000000000003e8' +
    '0000000000000000000000000000000000000000000000000000000000000010' +
    '6f626c69676174696f6e20546f6b656e00000000000000000000000000000000' +
    '0000000000000000000000000000000000000000000000000000000000000002' +
    '4f54000000000000000000000000000000000000000000000000000000000000';
  const ref = { name: 'obligation Token', symbol: 'OT', payHex: 'b9ade5ff6c127c508e0d6a3d1380af0702f8cb11', faceValue: 100000000n, rateBps: 500n, issueDate: 0n, termDays: 365n, placementDays: 30n, cutoffDays: 7n, maxSupply: 1000n };
  assert.strictEqual(L.encodeTerms(ref), REF_ARGS, 'Terms как в развёртывании на Quasar');
  const T = '(string,string,address,uint256,uint256,uint256,uint256,uint256,uint256,uint256)';
  const cyr = Object.assign({}, ref, { name: 'Облигация XYZ 5% 12.2027', symbol: 'XYZDB27', issueDate: 1798761600n, maxSupply: 250000n });
  assert.strictEqual(L.encodeTerms(cyr), coder.encode([T], [[cyr.name, cyr.symbol, '0x' + cyr.payHex, cyr.faceValue, cyr.rateBps, cyr.issueDate, cyr.termDays, cyr.placementDays, cyr.cutoffDays, cyr.maxSupply]]).slice(2), 'Terms против ethers');
  assert.strictEqual(L.termsProblem(ref), '');
  assert.match(L.termsProblem(Object.assign({}, ref, { placementDays: 365n })), /короче срока/);
  assert.match(L.termsProblem(Object.assign({}, ref, { cutoffDays: 335n })), /после окончания размещения/);
  assert.strictEqual(L.termsProblem(Object.assign({}, ref, { cutoffDays: 334n })), '');
  assert.match(L.termsProblem(Object.assign({}, ref, { rateBps: 10000n })), /меньше 100%/);
  assert.match(L.termsProblem(Object.assign({}, ref, { name: ' ' })), /название/);
  const sch = L.bondSchedule(ref, 1000n);
  assert.deepStrictEqual([sch.placementEnd, sch.cutoff, sch.maturity], [1000n + 30n * 86400n, 1000n + 358n * 86400n, 1000n + 365n * 86400n]);
  assert.strictEqual(L.bondPrice(100000000n, 500n, sch.issue, sch.maturity, 0n), 95238095n); // 95,2381% номинала
  assert.strictEqual(L.bondPrice(100000000n, 500n, sch.issue, sch.maturity, sch.maturity), 100000000n);
  // ---- новый выпуск: токен oRC-20 ----
  const TK = L.TOKEN_TEMPLATE;
  assert.strictEqual(require('crypto').createHash('sha256').update(Buffer.from(TK.init, 'hex')).digest('hex'), TK.sha256, 'SHA-256 кода токена');
  assert.ok(TK.init.endsWith('64736f6c63430008120033') && TK.init.includes('a26474726f6e5822'), 'код токена собран tron-solc 0.8.18');
  assert.strictEqual(TK.standard, 'oRC-20');
  for (const sig of ['transfer', 'approve', 'transferFrom', 'mint', 'burn', 'burnFrom', 'pause', 'unpause', 'finishMinting', 'supportsInterface', 'standard', 'transferOwnership', 'renounceOwnership'])
    assert.ok(TK.abi.some(e => e.name === sig && e.type === 'Function'), 'в ABI токена есть ' + sig);
  const ctor = TK.abi.find(e => e.type === 'Constructor');
  assert.deepStrictEqual(Array.from(ctor.inputs, i => i.type), ['string', 'string', 'uint8', 'uint256', 'uint256', 'bool', 'bool', 'bool'], 'конструктор токена');
  const tk = { name: 'Токен XYZ', symbol: 'XYZ', decimals: 6, supply: 1000000000000n, cap: 5000000000000n, mint: true, burn: false, pause: true };
  const TT = ['string', 'string', 'uint8', 'uint256', 'uint256', 'bool', 'bool', 'bool'];
  assert.strictEqual(L.encodeTokenArgs(tk), coder.encode(TT, [tk.name, tk.symbol, 6, tk.supply, tk.cap, true, false, true]).slice(2), 'аргументы токена против ethers');
  assert.strictEqual(L.encodeTokenArgs(Object.assign({}, tk, { mint: false })), coder.encode(TT, [tk.name, tk.symbol, 6, tk.supply, 0n, false, false, true]).slice(2), 'без довыпуска cap = 0');
  assert.strictEqual(L.tokenProblem(tk), '');
  assert.match(L.tokenProblem(Object.assign({}, tk, { cap: 1n })), /меньше начального/);
  assert.match(L.tokenProblem(Object.assign({}, tk, { cap: 0n })), /максимальный объём/);
  assert.strictEqual(L.tokenProblem(Object.assign({}, tk, { supply: 0n })), '', 'с довыпуском начальный объём может быть 0');
  assert.match(L.tokenProblem(Object.assign({}, tk, { mint: false, supply: 0n })), /больше нуля/);
  assert.match(L.tokenProblem(Object.assign({}, tk, { decimals: 19 })), /от 0 до 18/);
  assert.match(L.tokenProblem(Object.assign({}, tk, { symbol: '' })), /тикер/);
  // ---- новый выпуск: купонная облигация ----
  const CBT = L.COUPON_TEMPLATE, sha = h => require('crypto').createHash('sha256').update(Buffer.from(h, 'hex')).digest('hex');
  assert.strictEqual(sha(CBT.init), CBT.sha256, 'SHA-256 кода купонной облигации');
  assert.strictEqual(sha(L.BOND_TEMPLATE.init), L.BOND_TEMPLATE.sha256, 'SHA-256 кода дисконтной облигации');
  assert.strictEqual(CBT.standard, 'oRC-200R-CB/1');
  for (const f of ['claimCoupons', 'payCoupons', 'couponsDue', 'accruedInterest', 'couponDate', 'redeem', 'fundRedemption', 'supportsInterface'])
    assert.ok(CBT.abi.some(e => e.name === f && e.type === 'Function'), 'в ABI купонной есть ' + f);
  const cbt = { name: 'Купонная XYZ 8% 2029', symbol: 'XYZCB29', payHex: 'b9ade5ff6c127c508e0d6a3d1380af0702f8cb11', faceValue: 1000000000n, rateBps: 800n,
    couponsPerYear: 2n, couponCount: 4n, issueDate: 1800000000n, placementDays: 30n, cutoffDays: 7n, maxSupply: 10000n };
  const CT = '(string,string,address,uint256,uint256,uint256,uint256,uint256,uint256,uint256,uint256)';
  assert.strictEqual(L.encodeCouponTerms(cbt), coder.encode([CT], [[cbt.name, cbt.symbol, '0x' + cbt.payHex, cbt.faceValue, cbt.rateBps, cbt.couponsPerYear, cbt.couponCount, cbt.issueDate, cbt.placementDays, cbt.cutoffDays, cbt.maxSupply]]).slice(2), 'Terms купонной против ethers');
  assert.strictEqual(L.couponTermsProblem(cbt), '');
  const cbx = o => L.couponTermsProblem(Object.assign({}, cbt, o));
  assert.match(cbx({ couponsPerYear: 3n }), /1, 2, 4 или 12/);
  assert.match(cbx({ couponCount: 0n }), /от 1 до 600/);
  assert.match(cbx({ placementDays: 183n }), /не позже первого купона/);
  assert.strictEqual(cbx({ placementDays: 182n }), '');
  assert.match(cbx({ cutoffDays: 183n }), /последнем купонном периоде/);
  assert.match(cbx({ couponCount: 1n, placementDays: 100n, cutoffDays: 90n }), /после окончания размещения/);
  assert.match(cbx({ faceValue: 100n, rateBps: 1n }), /округляется до нуля/);
  assert.match(cbx({ rateBps: 10000n }), /меньше 100%/);
  const cs = L.couponSchedule(cbt, 1800000000n);
  assert.strictEqual(cs.period, 15768000n, 'полугодие = 182,5 дня');
  assert.strictEqual(cs.coupon, 40000000n, 'купон 40');
  assert.strictEqual(cs.dates.length, 4);
  assert.strictEqual(cs.maturity, 1800000000n + 4n * 15768000n);
  assert.strictEqual(cs.cutoff, cs.maturity - 7n * 86400n);
  // ---- новый выпуск: акция ----
  const SH = L.SHARE_TEMPLATE;
  assert.strictEqual(sha(SH.init), SH.sha256, 'SHA-256 кода акции');
  assert.strictEqual(SH.standard, 'oRC-200R-EQ/1');
  for (const f of ['declareDividend', 'fundDividend', 'claimDividend', 'payDividendBatch', 'balanceOfAt', 'dividendInfo', 'accountAt', 'cancelTreasuryShares'])
    assert.ok(SH.abi.some(e => e.name === f && e.type === 'Function'), 'в ABI акции есть ' + f);
  const sht = { name: 'XYZ JSC', symbol: 'XYZ', payHex: 'b9ade5ff6c127c508e0d6a3d1380af0702f8cb11', maxSupply: 1000000n };
  assert.strictEqual(L.encodeShareTerms(sht), coder.encode(['(string,string,address,uint256)'], [[sht.name, sht.symbol, '0x' + sht.payHex, sht.maxSupply]]).slice(2), 'Terms акции против ethers');
  assert.strictEqual(L.shareTermsProblem(sht), '');
  assert.match(L.shareTermsProblem(Object.assign({}, sht, { maxSupply: 0n })), /больше нуля/);
  assert.match(L.shareTermsProblem(Object.assign({}, sht, { symbol: ' ' })), /тикер/);
  console.log('Все тесты пройдены');
})().catch(e => { console.error(e); process.exit(1); });
