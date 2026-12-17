// Тесты шаблона ORC20Token (contracts/ORC20Token.sol) в локальной EVM (ganache).
// Собирает контракт компилятором solc 0.8.18 (оптимизатор 200, как для консоли), проверяет все
// варианты выпуска, отказы и то, что код совпадает со встроенным в OrgonBond_console.html.
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');
const solc = require('solc');
const ganache = require('ganache');
const { ethers } = require('ethers');

const ROOT = path.join(__dirname, '..');
let checks = 0;
const ok = (cond, what) => { assert.ok(cond, what); checks++; };
const eq = (a, b, what) => { assert.deepStrictEqual(a, b, what); checks++; };

function compile() {
  const input = {
    language: 'Solidity',
    sources: { 'contracts/ORC20Token.sol': { content: fs.readFileSync(path.join(ROOT, 'contracts/ORC20Token.sol'), 'utf8') } },
    settings: { optimizer: { enabled: true, runs: 200 }, outputSelection: { '*': { '*': ['abi', 'evm.bytecode.object'] } } }
  };
  const out = JSON.parse(solc.compile(JSON.stringify(input)));
  const errs = (out.errors || []).filter(e => e.severity === 'error');
  if (errs.length) throw new Error(errs.map(e => e.formattedMessage).join('\n'));
  const c = out.contracts['contracts/ORC20Token.sol'].ORC20Token;
  return { abi: c.abi, bytecode: '0x' + c.evm.bytecode.object };
}

function decode(e) {
  const d = e.data || (e.info && e.info.error && e.info.error.data) || (e.error && e.error.data);
  const hex = typeof d === 'string' ? d : d && (d.data || d.result);
  if (typeof hex === 'string' && hex.startsWith('0x08c379a0')) return ethers.AbiCoder.defaultAbiCoder().decode(['string'], '0x' + hex.slice(10))[0];
  return 'REVERT:' + (e.reason || e.shortMessage || e.message);
}
/** Причина отказа вызова (через симуляцию), null — вызов прошёл бы. */
async function why(c, fn, ...args) {
  try { await c[fn].staticCall(...args); return null; } catch (e) { return decode(e); }
}

(async () => {
  console.log('solc', solc.version());
  const { abi, bytecode } = compile();
  const provider = new ethers.BrowserProvider(ganache.provider({ logging: { quiet: true }, wallet: { mnemonic: 'test test test test test test test test test test test junk' }, chain: { vmErrorsOnRPCResponse: true } }));
  const [A, B, C] = await Promise.all([0, 1, 2].map(i => provider.getSigner(i)));
  const [a, b, c] = await Promise.all([A, B, C].map(s => s.getAddress()));
  const F = new ethers.ContractFactory(abi, bytecode, A);
  const U = n => ethers.parseUnits(String(n), 6);
  const deploy = (o = {}) => F.deploy(o.name ?? 'Test Token', o.symbol ?? 'TST', o.dec ?? 6, o.supply ?? U(1000), o.cap ?? 0, !!o.mint, !!o.burn, !!o.pause).then(x => x.waitForDeployment());
  const deployReason = async o => { const tx = await F.getDeployTransaction(o.name ?? 'Test Token', o.symbol ?? 'TST', o.dec ?? 6, o.supply ?? U(1000), o.cap ?? 0, !!o.mint, !!o.burn, !!o.pause); try { await provider.call({ ...tx, from: a }); return null; } catch (e) { return decode(e); } };
  const ZERO = ethers.ZeroAddress;

  // ---- конструктор ----
  eq(await deployReason({ name: '' }), 'oRC20: empty name', 'пустое название');
  eq(await deployReason({ symbol: '' }), 'oRC20: empty symbol', 'пустой тикер');
  eq(await deployReason({ dec: 19 }), 'oRC20: decimals above 18', 'decimals > 18');
  eq(await deployReason({ supply: 0 }), 'oRC20: zero supply', 'нулевой объём без довыпуска');
  eq(await deployReason({ mint: true, cap: U(10), supply: U(11) }), 'oRC20: cap below initial supply', 'cap < объёма');
  eq(await deployReason({ mint: true, cap: 0, supply: 0 }), 'oRC20: cap below initial supply', 'cap = 0 при довыпуске');

  // ---- фиксированный объём: без владельца ----
  let t = await deploy();
  eq(await t.name(), 'Test Token', 'name'); eq(await t.symbol(), 'TST', 'symbol'); eq(await t.decimals(), 6n, 'decimals');
  eq(await t.totalSupply(), U(1000), 'totalSupply'); eq(await t.balanceOf(a), U(1000), 'весь объём оператору выпуска');
  eq(await t.cap(), U(1000), 'cap = объём'); eq(await t.owner(), ZERO, 'владельца нет');
  eq([await t.mintable(), await t.burnable(), await t.pausable()], [false, false, false], 'флаги');
  eq(await t.standard(), 'oRC-20', 'standard()');
  for (const [id, want] of [['0x01ffc9a7', true], ['0x36372b07', true], ['0x2a2e6d37', false], ['0xffffffff', false], ['0x00000000', false]]) eq(await t.supportsInterface(id), want, 'supportsInterface ' + id);
  const iface = new ethers.Interface(abi);
  const x = ['totalSupply()', 'balanceOf(address)', 'transfer(address,uint256)', 'allowance(address,address)', 'approve(address,uint256)', 'transferFrom(address,address,uint256)']
    .map(s => BigInt(iface.getFunction(s).selector)).reduce((p, q) => p ^ q, 0n);
  eq('0x' + x.toString(16).padStart(8, '0'), '0x36372b07', 'идентификатор oRC-20 = XOR селекторов');
  eq(await why(t, 'mint', a, 1), 'oRC20: caller is not the owner', 'mint без владельца');
  eq(await why(t, 'pause'), 'oRC20: caller is not the owner', 'pause без владельца');
  eq(await why(t, 'burn', 1), 'oRC20: burning disabled', 'burn выключен');
  eq(await why(t.connect(B), 'burnFrom', a, 1), 'oRC20: burning disabled', 'burnFrom выключен');
  // переводы и разрешения
  let r = await (await t.transfer(b, U(100))).wait();
  eq(r.logs.length, 1, 'одно событие Transfer'); eq(iface.parseLog(r.logs[0]).name, 'Transfer', 'Transfer');
  eq(await t.balanceOf(b), U(100), 'перевод'); eq(await t.balanceOf(a), U(900), 'остаток');
  eq(await why(t.connect(C), 'transfer', a, 1), 'oRC20: insufficient balance', 'нет баланса');
  eq(await why(t, 'transfer', ZERO, 1), 'oRC20: transfer to zero address', 'перевод на нулевой адрес');
  eq(await why(t, 'approve', ZERO, 1), 'oRC20: approve to zero address', 'разрешение нулевому адресу');
  await (await t.approve(c, U(50))).wait();
  eq(await t.allowance(a, c), U(50), 'allowance');
  eq(await why(t.connect(C), 'transferFrom', a, c, U(51)), 'oRC20: insufficient allowance', 'больше разрешённого');
  await (await t.connect(C).transferFrom(a, c, U(20))).wait();
  eq(await t.allowance(a, c), U(30), 'allowance уменьшился'); eq(await t.balanceOf(c), U(20), 'transferFrom');
  await (await t.increaseAllowance(c, U(5))).wait(); eq(await t.allowance(a, c), U(35), 'increaseAllowance');
  await (await t.decreaseAllowance(c, U(35))).wait(); eq(await t.allowance(a, c), 0n, 'decreaseAllowance');
  eq(await why(t, 'decreaseAllowance', c, 1), 'oRC20: allowance below zero', 'decreaseAllowance ниже нуля');
  await (await t.approve(c, ethers.MaxUint256)).wait();
  await (await t.connect(C).transferFrom(a, b, U(1))).wait();
  eq(await t.allowance(a, c), ethers.MaxUint256, 'бесконечное разрешение не уменьшается');
  await (await t.transfer(a, 0)).wait(); ok(true, 'перевод нуля разрешён');
  eq(await t.totalSupply(), U(1000), 'объём не изменился');

  // ---- сжигание ----
  t = await deploy({ burn: true });
  eq(await t.owner(), ZERO, 'только сжигание — владельца нет');
  await (await t.burn(U(10))).wait();
  eq(await t.totalSupply(), U(990), 'burn уменьшил объём'); eq(await t.balanceOf(a), U(990), 'burn уменьшил баланс');
  eq(await why(t.connect(B), 'burn', 1), 'oRC20: insufficient balance', 'сжечь больше баланса');
  eq(await why(t.connect(B), 'burnFrom', a, 1), 'oRC20: insufficient allowance', 'burnFrom без разрешения');
  await (await t.approve(b, U(5))).wait();
  r = await (await t.connect(B).burnFrom(a, U(5))).wait();
  eq(await t.totalSupply(), U(985), 'burnFrom'); eq(await t.allowance(a, b), 0n, 'burnFrom тратит разрешение');
  ok(r.logs.map(l => iface.parseLog(l)).some(e => e.name === 'Transfer' && e.args.to === ZERO), 'Transfer на нулевой адрес при сжигании');
  eq(await t.cap(), U(1000), 'cap фиксирован начальным объёмом');

  // ---- довыпуск ----
  t = await deploy({ mint: true, cap: U(1500), supply: 0 });
  eq(await t.totalSupply(), 0n, 'нулевой начальный объём при довыпуске допустим');
  eq(await t.owner(), a, 'владелец — оператор выпуска'); eq(await t.cap(), U(1500), 'cap');
  eq(await why(t.connect(B), 'mint', b, 1), 'oRC20: caller is not the owner', 'mint не владельцем');
  await (await t.mint(b, U(1000))).wait(); eq(await t.balanceOf(b), U(1000), 'mint');
  eq(await why(t, 'mint', b, U(501)), 'oRC20: cap exceeded', 'выше cap');
  await (await t.mint(c, U(500))).wait(); eq(await t.totalSupply(), U(1500), 'ровно cap');
  eq(await why(t, 'mint', ZERO, 0), 'oRC20: mint to zero address', 'mint на нулевой адрес');
  eq(await why(t, 'pause'), 'oRC20: pausing disabled', 'пауза выключена');
  eq(await why(t, 'burn', 0), 'oRC20: burning disabled', 'сжигание выключено');
  t = await deploy({ mint: true, cap: U(2000) });
  await (await t.mint(b, U(1))).wait();
  eq(await why(t.connect(B), 'finishMinting'), 'oRC20: caller is not the owner', 'finishMinting не владельцем');
  r = await (await t.finishMinting()).wait(); eq(iface.parseLog(r.logs[0]).name, 'MintingFinished', 'событие MintingFinished');
  eq(await t.mintingFinished(), true, 'mintingFinished');
  eq(await why(t, 'mint', b, 1), 'oRC20: minting finished', 'mint после закрытия');
  eq(await why(t, 'finishMinting'), 'oRC20: minting finished', 'повторное закрытие');
  // передача и отказ от владения
  t = await deploy({ mint: true, cap: U(2000) });
  eq(await why(t, 'transferOwnership', ZERO), 'oRC20: zero address', 'владелец — нулевой адрес');
  await (await t.transferOwnership(b)).wait(); eq(await t.owner(), b, 'transferOwnership');
  eq(await why(t, 'mint', a, 1), 'oRC20: caller is not the owner', 'прежний владелец не может выпускать');
  await (await t.connect(B).mint(c, 7)).wait(); eq(await t.balanceOf(c), 7n, 'новый владелец выпускает');
  await (await t.connect(B).renounceOwnership()).wait(); eq(await t.owner(), ZERO, 'renounceOwnership');
  eq(await why(t.connect(B), 'mint', c, 1), 'oRC20: caller is not the owner', 'после отказа выпуск невозможен');
  eq(await deployReason({ mint: false, cap: U(5) }), null, 'cap без довыпуска игнорируется');
  t = await deploy({ mint: false, cap: U(5) }); eq(await t.cap(), U(1000), 'cap = объём без довыпуска');

  // ---- пауза ----
  t = await deploy({ pause: true, burn: true });
  eq(await t.owner(), a, 'пауза — есть владелец');
  eq(await why(t.connect(B), 'pause'), 'oRC20: caller is not the owner', 'пауза не владельцем');
  eq(await why(t, 'unpause'), 'oRC20: not paused', 'снять паузу без паузы');
  await (await t.transfer(b, U(10))).wait();
  await (await t.approve(c, U(10))).wait();
  await (await t.pause()).wait(); eq(await t.paused(), true, 'paused');
  eq(await why(t, 'pause'), 'oRC20: paused', 'повторная пауза');
  eq(await why(t.connect(B), 'transfer', a, 1), 'oRC20: paused', 'перевод на паузе');
  eq(await why(t.connect(C), 'transferFrom', a, c, 1), 'oRC20: paused', 'transferFrom на паузе');
  eq(await why(t, 'burn', 1), 'oRC20: paused', 'сжигание на паузе');
  await (await t.approve(c, U(3))).wait(); eq(await t.allowance(a, c), U(3), 'approve на паузе разрешён');
  eq(await why(t, 'renounceOwnership'), 'oRC20: paused', 'нельзя отказаться от владения на паузе');
  eq(await why(t, 'mint', a, 1), 'oRC20: minting disabled', 'mint без довыпуска');
  await (await t.unpause()).wait(); eq(await t.paused(), false, 'unpause');
  await (await t.connect(B).transfer(a, 1)).wait(); ok(true, 'перевод после снятия паузы');
  // всё вместе
  t = await deploy({ mint: true, burn: true, pause: true, cap: ethers.parseUnits('5000', 18), dec: 18, supply: ethers.parseUnits('1', 18) });
  eq(await t.decimals(), 18n, 'decimals 18');
  await (await t.pause()).wait();
  eq(await why(t, 'mint', b, 1), 'oRC20: paused', 'mint на паузе');
  await (await t.unpause()).wait(); await (await t.mint(b, 1)).wait(); ok(true, 'mint после паузы');

  // ---- совпадение со встроенным в консоль кодом ----
  const html = fs.readFileSync(path.join(ROOT, 'OrgonBond_console.html'), 'utf8');
  const lib = html.match(/<script>([\s\S]*?)<\/script>/)[1];
  const ctx = vm.createContext({ TextEncoder, TextDecoder, crypto: globalThis.crypto });
  vm.runInContext(lib + '\n;globalThis.T = typeof TOKEN_TEMPLATE === "undefined" ? null : TOKEN_TEMPLATE;', ctx);
  if (ctx.T) {
    const names = new Set(ctx.T.abi.filter(e => e.name).map(e => e.name + '/' + e.type.toLowerCase()));
    const mine = new Set(abi.filter(e => e.name).map(e => e.name + '/' + e.type));
    eq([...names].sort(), [...mine].sort(), 'ABI шаблона в консоли = ABI исходника');
    ok(ctx.T.init.length > 1000, 'в консоли есть код шаблона');
  }
  console.log('ORC20Token: проверок ' + checks + ', все пройдены');
})().catch(e => { console.error(e); process.exit(1); });
