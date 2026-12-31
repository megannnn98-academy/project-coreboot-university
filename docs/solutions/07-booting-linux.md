# Решение урока 7

Проверено на coreboot 26.09, SeaBIOS 1.17.0, QEMU 8.2.2 и ядре Ubuntu 6.17. SeaBIOS собран GCC 14.2 из Ubuntu, а не цепочкой coreboot. С ядром и пакетами Arch урок не прогонялся.

## 2. Доказательство

```text
HLT=1
pic0: irr=11 imr=b8 isr=00
LVT0     0x00010700 ... masked   ExtINT
```

- `irr`, бит 0 — запрос таймера ждёт обработки.
- `imr`, бит 0 равен нулю (0xB8 = 1011 1000) — сам PIC этот запрос не запрещает.
- `isr=00` — процессор за запросом не пришёл.
- LVT0 закрыт, а путь через IOAPIC на этой машине не работает.

## 3. Что видит Linux

| Что | Где | Значение |
| --- | --- | --- |
| Прошивка | `/sys/class/dmi/id/bios_version` | 26.09 |
| Карта памяти | `dmesg`, строки `BIOS-e820` | 7 областей при 512 МиБ |
| `edu` | `/sys/bus/pci/devices/0000:00:03.0/resource` | 0xfcf00000 |

## 4. SMBIOS

```text
Rocket
```

## 5. LAB0 и контрольная сумма

Код `lab_fill_ssdt` приведён в уроке. Исправление в `src/acpi/acpi.c` — из урока 6:

```c
		acpi_create_ssdt_generator(ssdt, NULL);
		ssdt->checksum = 0;
		ssdt->checksum = acpi_checksum((void *)ssdt, ssdt->length);
```

Длина SSDT выросла с 208 до 277 байтов:

```bash
ls -l /sys/firmware/acpi/tables/SSDT
```

## 6. Конец процесса номер один

```text
bye
Kernel panic - not syncing: Attempted to kill init! exitcode=0x00000000
```

Код выхода 0, то есть `init` завершился успешно. Ядру всё равно: без первого процесса система жить не может.

## Дополнительное задание

В `route_i8259_irq0` две строки

```c
	lapic_disable_extint();
	write_vector(ioapic_gsi0, 0, high, low);
```

замени на

```c
	write_vector(ioapic_gsi0, 0, high, low | INT_DISABLED);
	lapic_update32(LAPIC_LVT0, ~(LAPIC_LVT_MASKED | LAPIC_DELIVERY_MODE_MASK),
		       LAPIC_DELIVERY_MODE_EXTINT);
```

Теперь `info lapic` показывает LVT0 без `masked`, и `seabios-irq.elf` доходит до Linux.

Просто удалить вызов `lapic_disable_extint` мало, мы пробовали: LINT0 к этому моменту уже закрыт, и открыть его некому.

Это опыт для QEMU, а не готовое исправление coreboot. Функция общая для всех плат, и на настоящем железе дорога через IOAPIC может быть единственной рабочей.

## Почему не работает `acpi=off`

SeaBIOS пишет в логе `Using pmtimer, ioport 0xe408`, но в этом режиме `info pci` не показывает устройства 00:01.3, которому принадлежит этот порт. Мы проверили: если добавить в `.config` SeaBIOS строку `# CONFIG_PMTIMER is not set`, Linux загружается и с `acpi=off`, а все таблицы в `/sys/firmware/acpi/tables` пишет coreboot.

## Ответы

1. Ядро занимает около 16 МиБ, микросхема — 4 МиБ. С микросхемой побольше это возможно, coreboot умеет запускать Linux как payload.
2. Изображает BIOS: находит диски, запускает загрузочный сектор и отвечает на вызовы `int`.
3. Coreinfo опрашивает часы сам и прерываний не ждёт. SeaBIOS уснул до прерывания, которое не дошло.
4. Ядро читает таблицу MADT и настраивает LAPIC и IOAPIC заново.
5. В него попадает то, что становится известно только при загрузке: какие устройства нашлись и по каким адресам.
