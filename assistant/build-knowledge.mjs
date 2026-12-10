// Собирает базу знаний помощника в модуль knowledge.generated.js:
// справку для пользователей (../docs/user-guide.md) и справочник контракта (knowledge/contract.md).
// Запускается автоматически перед `wrangler deploy` / `wrangler dev` и перед тестами.
import { readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const read = p => readFileSync(join(here, p), 'utf8');

// Mermaid-схема в справке модели не нужна: этапы описаны текстом ниже неё.
const guide = read('../docs/user-guide.md').replace(/```mermaid[\s\S]*?```\n*/g, '');
const contract = read('knowledge/contract.md');

writeFileSync(join(here, 'knowledge.generated.js'),
  '// Сгенерировано build-knowledge.mjs — не редактировать вручную.\n' +
  `export const GUIDE = ${JSON.stringify(guide)};\n` +
  `export const CONTRACT = ${JSON.stringify(contract)};\n`);

console.log(`knowledge.generated.js: справка ${guide.length} симв., контракт ${contract.length} симв.`);
