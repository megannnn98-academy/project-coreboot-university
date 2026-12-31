# Решение урока 6

Проверено на coreboot 26.09 и QEMU 8.2.2. Адреса и длины в других версиях могут отличаться.

## 1. Два набора таблиц

| | Готовые от QEMU | `acpi=off` |
| --- | --- | --- |
| Автор | BOCHS, SSDT от COREv4 | COREv4 |
| Есть только здесь | WAET | MCFG, SPCR |
| DSDT | 6848 байтов | 4073 байта |

RSDT, FACP, FACS, DSDT, APIC, HPET и SSDT есть в обоих.

WAET — подсказка гостевым ОС внутри виртуальной машины. SPCR описывает последовательную консоль.

## 3. Устройство LAB0

```bash
build/cbfstool build/coreboot.rom extract -n fallback/dsdt.aml -f dsdt.aml
iasl -d dsdt.aml
grep -A 8 LAB0 dsdt.dsl
```

В памяти таблицу видно по длине: с `acpi=off` payload покажет `DSDT  4141` вместо 4073.

## 4. SMBIOS

```text
LAB: type   1, 27 bytes: ACME Rocket
```

Длина структуры осталась прежней, 27 байтов: строки в неё не входят.

## 5. Контрольная сумма

Причина и исправление разобраны в уроке. Проверка: в обоих режимах ни одной строки `sum BAD`.

```bash
grep -a 'sum BAD' lab6.log own.log
```

## 6 и дополнительное задание

| Процессоров | Длина APIC |
| --- | --- |
| 1 | 120 |
| 2 | 128 |
| 4 | 144 |

На каждый процессор 8 байтов.

```c
/* MADT: records of the form {type, length, ...} start at offset 44. */
static void count_cpus(const struct acpi_header *madt)
{
	const u8 *p = (const u8 *)madt + 44;
	const u8 *end = (const u8 *)madt + madt->length;
	int cpus = 0;

	while (p + 2 <= end && p[1] >= 2) {
		/* Type 0 is a local APIC, bit 0 of its flags means "enabled". */
		if (p[0] == 0 && (p[4] & 1))
			cpus++;
		p += p[1];
	}
	printf("LAB: %d CPU(s)\n", cpus);
}
```

Вызови её из цикла в `show_acpi`, сразу после `show_table(t)`:

```c
		if (!memcmp(t->signature, "APIC", 4))
			count_cpus(t);
```

Условие `p[1] >= 2` защищает от вечного цикла: у испорченной записи длина может оказаться нулевой, и указатель перестанет двигаться.

## Ответы

1. PCI расскажет только о своих устройствах. Про питание, сон, кнопки, прерывания, процессоры и устройства не на PCI говорит ACPI.
2. QEMU передаёт прошивке готовые таблицы, coreboot их забирает. Свои он делает, когда готовых нет.
3. Пропустить структуру по её длине, затем строки до двух нулевых байтов подряд.
4. Поле входит в сумму. Если в нём осталось старое значение, результат будет неверным.
5. Особенности платы описаны в таблицах ACPI, в том числе кодом в DSDT и SSDT. Ядро читает их при загрузке.
