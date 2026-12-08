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
vm.runInContext(libSrc + '\n;globalThis.L = { addrToHex20, hex20ToAddr, abiEncode, abiDecode, decodeRevert, toBytes32, parseUnits, formatUnits };', ctx);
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
  console.log('Все тесты пройдены');
})().catch(e => { console.error(e); process.exit(1); });
