# Справочник по контрактам OrgonDiscountBond, OrgonCouponBond и OrgonShare

Дисконтная (бескупонная) облигация в сети Orgon (TVM, форк Tron). 1 токен = 1 облигация, `decimals = 0`.
Цена: `P(t) = N / (1 + r · D / 365)`, где N — номинал, r — ставка (`rateBps / 10000`), D — дней до погашения. База Actual/365, простая ставка.
В дату выпуска при 5% годовых цена равна 95,2381% номинала.

Конкретные значения выпуска (номинал, даты, объём, адреса, текущая цена) зависят от развёрнутого контракта. Брать их нужно из контекста страницы, а не из этого справочника.

## Роли

Хеши ролей: `keccak256("ADMIN_ROLE")`, `keccak256("REGISTRAR_ROLE")`, `keccak256("SETTLEMENT_ROLE")`, `keccak256("PAUSER_ROLE")`.
Функции `owner()` нет. Права владельца — у держателей ADMIN_ROLE; их может быть несколько.
Список держателей роли контракт не хранит: его восстанавливают по событиям `RoleGranted` / `RoleRevoked` в обозревателе.
При развёртывании все роли и казначейство получает адрес, с которого развёрнут контракт.

## Функции

| Функция | Кто вызывает | Условия и поведение |
| --- | --- | --- |
| `approve(address,uint256)` на контракте стейблкоина | Плательщик | Разрешает контракту облигации списать стейблкоин. Нужен перед `subscribe`, `placeDvP`, `settleDvP` (для покупателя) и `fundRedemption` |
| `subscribe(uint256 bonds)` | Инвестор | Только если `directSubscriptionEnabled`. Период размещения, не на паузе. Платит `currentPrice × bonds` на казначейство |
| `placeTo(address,uint256)` | REGISTRAR | Зачисление при размещении после оплаты вне сети. Период размещения, не на паузе |
| `placeDvP(address investor,uint256 bonds,uint256 payment)` | SETTLEMENT | Аукцион KASE: списывает `payment` у инвестора на казначейство и зачисляет облигации. `payment ≤ faceValue × bonds` |
| `settleDvP(seller,buyer,bonds,payment,tradeRef)` | SETTLEMENT | Сделка KASE: облигации продавец → покупатель, стейблкоин покупатель → продавец, атомарно. Работает и при выключенных свободных переводах |
| `settleFOP(seller,buyer,bonds,tradeRef)` | SETTLEMENT | Сделка KASE с оплатой через клиринг: только перевод облигаций |
| `transfer`, `transferFrom` | Держатель | Только если `freeTransfersEnabled` (по умолчанию включено) |
| `fundRedemption(uint256)` | Любой адрес (обычно оператор выпуска) | Вносит стейблкоин на контракт под погашение |
| `redeem()` | Держатель | После `maturityDate`: сжигает все облигации, выплачивает номинал. Работает и на паузе |
| `redeemBatch(address[])` | REGISTRAR | Погашение за держателей списком; арестованные пропускаются |
| `redeemFrozenTo(holder,payee,reason)` | REGISTRAR | Погашение арестованного пакета с выплатой на указанный адрес |
| `withdrawExcess(address)` | ADMIN | Выводит только излишек стейблкоина сверх обязательств |
| `setWhitelisted(address[],bool)` | REGISTRAR | Белый список (KYC) |
| `setFrozen(address,bool)` | REGISTRAR | Арест / снятие ареста |
| `forcedTransfer(from,to,bonds,reason)` | REGISTRAR | Принудительный перевод (суд, наследство, утеря ключей). Получатель в белом списке и без ареста. Работает и после закрытия торгов |
| `setIsin(string)` | ADMIN | Ровно 12 символов, задаётся один раз, изменить нельзя |
| `setTreasury(address)` | ADMIN | Счёт оператора выпуска для поступлений при размещении |
| `setDirectSubscription(bool)` | ADMIN | По умолчанию выключено |
| `setFreeTransfers(bool)` | ADMIN | По умолчанию включено |
| `cancelTreasuryBonds(uint256)` | ADMIN | Сжигает облигации на счёте казначейства |
| `pause()` | PAUSER | Останавливает размещение и переводы. Погашение продолжает работать |
| `unpause()` | ADMIN | Снимает паузу (не PAUSER) |
| `grantRole(bytes32,address)` / `revokeRole(bytes32,address)` | ADMIN | Свою роль ADMIN отозвать нельзя |
| `rescueToken(token,to,amount)` | ADMIN | Возврат случайно присланных токенов; стейблкоин погашения и сами облигации так не вывести |

Чтение без комиссии: `priceAt(ts)`, `currentPrice()`, `currentPricePercent()`, `yieldBps(price, ts)`, `redemptionLiability()`, `redemptionReserve()`, `isFullyFunded()`, `isMatured()`, `holdersCount()`, `holderAt(i)`, `hasRole(role, addr)`, `whitelisted(addr)`, `frozen(addr)`, `canTransfer(from, to, amount)`.

`canTransfer` возвращает код: 0 — можно переводить, 1 — пауза, 2 — торги закрыты, 3 — адрес не в белом списке, 4 — адрес арестован, 5 — недостаточно облигаций, 6 — недопустимый получатель.

## Сроки

- `issueDate` — начало размещения; `placementEndDate` — конец размещения.
- `tradingCutoffDate` — закрытие торгов (фиксация реестра): после неё переводы и расчёты оператора торгов отклоняются, принудительный перевод возможен.
- `maturityDate` — погашение.

## Сообщения об отказе (revert)

| Сообщение | Причина |
| --- | --- |
| Bond: missing role | У адреса нет нужной роли |
| Bond: paused | Обращение на паузе |
| Bond: reentrant call | Повторный вход в функцию (защита) |
| Bond: transfers via KASE only | Свободные переводы выключены |
| Bond: spender frozen | Адрес, тратящий разрешение, арестован |
| Bond: allowance exceeded | Не хватает разрешения на перевод облигаций |
| Bond: direct subscription disabled | Прямая покупка выключена |
| Bond: price above par | В `placeDvP` оплата выше `faceValue × bonds` |
| Bond: bad price / Bond: matured | Неверные параметры `yieldBps` |
| Bond: not frozen | `redeemFrozenTo` для адреса без ареста |
| Bond: zero payee / Bond: zero address | Пустой адрес |
| Bond: no excess | Нет излишка для вывода |
| Bond: bad recipient | Получатель — нулевой адрес, сам контракт, или (в `forcedTransfer`) не в белом списке / арестован |
| Bond: ISIN already set / Bond: ISIN must be 12 chars | ISIN уже задан или неверной длины |
| Bond: cannot revoke own admin | Попытка отозвать свою роль ADMIN |
| Bond: use withdrawExcess / Bond: cannot rescue bonds | Через `rescueToken` нельзя вывести стейблкоин погашения и облигации |
| Bond: trading closed (record date) | Наступила дата закрытия торгов |
| Bond: self transfer | Отправитель и получатель совпадают |
| Bond: not whitelisted | Один из адресов не в белом списке |
| Bond: account frozen | Один из адресов арестован |
| Bond: placement not started / Bond: placement ended | Вне периода размещения |
| Bond: zero amount | Количество равно нулю |
| Bond: investor not eligible | Инвестор не в белом списке или арестован |
| Bond: exceeds issue size | Превышен объём выпуска |
| Bond: not matured | Дата погашения не наступила |
| Bond: nothing to redeem | У адреса нет облигаций |
| Bond: redemption not funded | На контракте не хватает стейблкоина для выплаты |
| Bond: insufficient balance | Не хватает облигаций |
| TRC20: transferFrom reverted / TRC20: transferFrom not received | Не удалось списать стейблкоин: нет разрешения (`approve`) или баланса |
| TRC20: transfer reverted / TRC20: transfer not received | Не удалось выплатить стейблкоин |
| TRC20: self transfer | Плательщик и получатель стейблкоина совпадают |

## Купонная облигация OrgonCouponBond (oRC-200R-CB/1)

Тот же набор ролей, белый список, аресты, размещение и расчёты оператора торгов. Отличия:
- Параметры: `couponRateBps` (ставка, фиксированная), `couponsPerYear` (1, 2, 4, 12), `couponCount`, `couponPeriod` = 365 дней / `couponsPerYear`, `couponAmount` = номинал × ставка / `couponsPerYear` (округление вниз). Дата купона k — `issueDate + k · couponPeriod`; последний купон — в дату погашения.
- НКД: доля купона текущего периода, линейно по секундам (`accruedInterest()`, `accruedInterestAt(t)`). `currentPrice()` = номинал + НКД; по этой цене работает `subscribe`, а `placeDvP` не принимает оплату выше неё.
- Купон получает тот, кто держит облигации в момент даты купона; торги перед купонами не останавливаются. Продавший после даты купона всё равно получает этот купон.
- `couponsDue(address)` — начислено и не выплачено адресу; `couponLiability()` — всем; `totalLiability()` = номинал в обращении + начисленные купоны.
- Резерв общий для купонов и номинала: `fundRedemption(amount)` после `approve`. `claimCoupons()` — держатель получает свои купоны; `payCoupons(address[])` — регистратор пакетом (пропускает арестованных и адреса без начислений); `payCouponsFrozenTo(holder, payee, reason)` — по решению для арестованного. `creditorsCount()` / `creditorAt(i)` — адреса с невыплаченными купонами, в том числе продавшие облигации.
- Погашение (`redeem`, `redeemBatch`, `redeemFrozenTo`) выплачивает номинал вместе со всеми невыплаченными купонами. Пауза не блокирует купоны и погашение. `withdrawExcess` выводит только сверх `totalLiability()`.

| Сообщение | Причина |
| --- | --- |
| Bond: no coupons due | Начисленных купонов нет (купон ещё не наступил или уже выплачен) |
| Bond: coupon not funded | В резерве не хватает стейблкоина на выплату купонов |
| Bond: price above par plus accrued | Оплата при размещении выше номинала + НКД |
| Bond: no such coupon | Номер купона вне 1..couponCount |

## Акция OrgonShare (oRC-200R-EQ/1)

Те же роли, белый список, аресты, принудительный перевод, пауза и расчёты оператора торгов. Сообщения ядра начинаются с `Bond:`, профиля — с `Share:`.
- `maxSupply` — объявленные акции. Размещение (`placeTo`, `placeDvP`) — в любое время, пока размещённые + аннулированные не превысят объявленные; цену контракт не ограничивает. Срока погашения и закрытия торгов нет.
- `balanceOfAt(адрес, t)` — сколько акций было у адреса непосредственно перед моментом t (реестр для собраний и дивидендов). `outstandingShares()` — в обращении без казначейства. `accountsCount()` / `accountAt(i)` — все адреса, у которых когда-либо были акции.
- Дивиденд: `declareDividend(на акцию, дата фиксации, дата выплаты)` (ADMIN; фиксация в будущем и не раньше предыдущей, выплата не раньше фиксации). Получают держатели на дату фиксации, кроме казначейства (адрес на момент объявления). Число участвующих акций фиксируется на дату фиксации.
- После фиксации `fundDividend(id)` вносит ровно недостающую сумму (нужен `approve`). С даты выплаты: `claimDividend(id)` — сам держатель, `payDividendBatch(id, адреса)` — регистратор (пропускает арестованных и получивших), `payDividendFrozenTo(id, holder, payee, reason)` — по решению. Пауза выплаты не блокирует.
- Невостребованные дивиденды хранятся бессрочно; `withdrawExcess` выводит только сверх `dividendReserve()`. `cancelTreasuryShares(n)` аннулирует выкупленные акции, повторно они не размещаются.
- Состояние: `dividendCount()`, `dividendInfo(id)` (на акцию, фиксация, выплата, участвующие акции, сумма, внесено, выплачено), `dividendDue(id, адрес)`, `dividendPaid(id, адрес)`.

| Сообщение | Причина |
| --- | --- |
| Share: record date must be in the future | Дата фиксации уже прошла |
| Share: record date before previous | Дата фиксации раньше, чем у предыдущего дивиденда |
| Share: pay date before record date | Дата выплаты раньше даты фиксации |
| Share: record date not reached | Внести дивиденд можно только после даты фиксации |
| Share: dividend fully funded | Дивиденд уже внесён полностью |
| Share: pay date not reached | Выплата ещё не началась |
| Share: dividend not funded | Оператор выпуска ещё не внёс дивиденд |
| Share: nothing to pay | Нечего выплачивать: уже получено, адрес не участвует (казначейство) или акций на дату фиксации не было |
| Share: account frozen | Адрес арестован — только «Выплатить дивиденд арестованного» |
| Share: no such dividend | Нет дивиденда с таким номером |
| Bond: exceeds issue size | Размещение превысило бы объявленные акции |
