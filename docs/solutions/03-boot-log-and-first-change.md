# Решение урока 3

Адреса, размеры и номера строк ниже получены в одной конкретной сборке: coreboot 26.09, QEMU 8.2.2, GCC 14.2 из Ubuntu вместо собственной цепочки coreboot. У тебя они могут отличаться. Совпасть должны рассуждения и сообщения.

## 1. Первый переход

Байты `E9 0D F4`:

```text
смещение       = 0xF40D
следующий IP   = 0xFFF0 + 3 = 0xFFF3
новый IP       = (0xFFF3 + 0xF40D) mod 0x10000 = 0xF400
адрес          = 0xFFFF0000 + 0xF400 = 0xFFFFF400  → _start16bit
```

## 2. Стадии

| Стадия | Строка лога | Адрес |
| --- | --- | --- |
| bootblock | 3 | 0xFFFFD403 — первая функция общего C-кода |
| romstage | 15 | 0xFFC010E0, из Flash |
| postcar | 33 | 0x0FFD1000 |
| ramstage | 43 | 0x0FEA6000 |
| payload | — | 0x00100000 |

## 3. Испорченные образы

```bash
for part in romstage postcar ramstage payload; do
  cp good.rom "no-$part.rom"
  build/cbfstool "no-$part.rom" remove -n "fallback/$part"
  boot "no-$part.rom" "no-$part.log"
  echo "== $part"
  grep 'starting (' "no-$part.log" | tail -n 1
  tail -n 2 "no-$part.log"
done
```

| Удалили | Последней представилась | Чем закончилось |
| --- | --- | --- |
| romstage | bootblock | `Couldn't load romstage.` |
| postcar | romstage | `Failed to load after CAR program.` |
| ramstage | postcar | `Ramstage was not loaded!` |
| payload | ramstage | `Payload not loaded.` |

Во всех случаях перед последней строкой стоит `CBFS: 'fallback/...' not found.`

## 4. Состояния ramstage

`BS_ON_ENTRY` срабатывает до работы состояния, `BS_ON_EXIT` — после неё. Для `BS_DEV_ENUMERATE` это видно по соседним строкам: сообщение на входе появится перед `Enumerating buses...`, а на выходе — после перечисления устройств PCI.

Мост нашёлся даже на входе, до обхода шины: он описан в файле `devicetree.cb`, и coreboot знает о нём заранее. Устройство, которого там нет, до обхода шины не найдётся. Поэтому в `lab_report` есть проверка `if (!dev)`, а в уроке выбрано позднее состояние.

## 5. Зависание

```text
EIP                          = 0xFFC04A7A
начало romstage (load)       = 0xFFC010E0
смещение                     = 0x399A
начало в файле с символами   = 0x02000000
адрес символа                = 0x0200399A
mainboard_romstage_entry     = 0x02003986
```

Адрес на 0x14 байтов дальше начала функции, то есть внутри неё.

## Ответы

1. Обычная точка останова заменяет байт инструкции, а ROM так не изменить. Аппаратная использует регистры отладки процессора.
2. Romstage готовит основную память и не может на неё рассчитывать. К моменту запуска ramstage память уже работает.
3. Postcar: именно он ищет ramstage в CBFS и передаёт ему управление. На платформах без отдельной стадии postcar это делал бы другой код.
4. Нет. В нашем логе `No more variable MTRRs` помечена как ERROR, но загрузка продолжается. Причину ищи в последних строках.
5. Чужой код остаётся нетронутым, порядок задан явно, а обновлять дерево проще: меньше конфликтов.
