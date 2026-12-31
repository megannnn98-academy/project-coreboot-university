# Урок 6. Что прошивка рассказывает ОС: ACPI и SMBIOS

**Цель:** прочитать таблицы, по которым операционная система узнаёт о машине, добавить в них свою запись и найти настоящую ошибку в coreboot.

Прошивка нашла устройства, раздала адреса и скоро уйдёт со сцены. Но ОС всех этих трудов не видела. Где кнопка питания? Как усыпить машину? Сколько процессоров разбудить? PCI на такие вопросы не отвечает. Ответы прошивка оставляет в памяти, в виде таблиц.

!!! warning "Работаем только в эмуляторе"
    По таблицам ACPI ОС управляет питанием и температурой. На настоящей плате эксперименты с ними могут кончиться перегревом или зависанием. Здесь все правки остаются в QEMU.

## 1. Две записки для ОС

| | ACPI | SMBIOS |
| --- | --- | --- |
| Отвечает на вопрос | Как с этой машиной обращаться? | Что это за машина? |
| Что внутри | Процессоры, прерывания, таймеры, питание, описание устройств и даже код | Изготовитель, модель, версия прошивки, планки памяти |
| Кто читает | Ядро при загрузке | Чаще люди и утилиты |
| Посмотреть в Linux | `acpidump` | `dmidecode` |

SMBIOS — это наклейка на корпусе. ACPI — инструкция по эксплуатации.

## 2. Как ОС их находит

Таблиц много, и лежат они у верхней границы памяти. В старой доброй BIOS-загрузке поиск начинается с области 0xE0000–0xFFFFF: ОС идёт по ней шагом 16 байтов и ищет слова `RSD PTR ` и `_SM_`. Дальше — по указателям:

```mermaid
flowchart LR
    S["0xE0000–0xFFFFF"] --> P["RSDP"]
    P --> R["RSDT: список адресов"]
    R --> F["FADT: питание"]
    R --> A["MADT: процессоры и прерывания"]
    R --> H["HPET: таймер"]
    R --> T["SSDT: дополнения"]
    F --> D["DSDT: дерево устройств"]
    F --> C["FACS: связь с прошивкой"]
```

Подпись у FADT в памяти — `FACP`, а у MADT — `APIC`. Так сложилось исторически, просто запомни.

Почти у всех таблиц одинаковое начало: подпись, длина, контрольная сумма, кто сделал. Сумма устроена просто: складываем **все** байты таблицы, и младший байт результата должен быть нулём.

Нам искать ничего не придётся: адреса обеих записок coreboot кладёт в свои таблицы, а libpayload приносит их в `lib_sysinfo`.

## 3. Payload-читатель

Создай папку:

```bash
cd ~/firmware-labs/coreboot
mkdir payloads/lab6
```

`Makefile` такой же, как в [уроке 5](05-custom-payload.md), меняется одно имя:

```make
## SPDX-License-Identifier: GPL-2.0-only

obj    := build
OBJS   := $(obj)/main.o
TARGET := $(obj)/lab6.elf

all: $(TARGET)

include ../libpayload/Makefile.payload
```

`main.c`:

```c
/* SPDX-License-Identifier: GPL-2.0-only */

#include <libpayload.h>
#include <sysinfo.h>

struct rsdp {
	char signature[8];
	u8 checksum;
	char oem_id[6];
	u8 revision;
	u32 rsdt;
} __packed;

struct acpi_header {
	char signature[4];
	u32 length;
	u8 revision;
	u8 checksum;
	char oem_id[6];
	char oem_table_id[8];
	u32 oem_revision;
	char creator[4];
	u32 creator_revision;
} __packed;

struct smbios_header {
	u8 type;
	u8 length;
	u16 handle;
} __packed;

/* All bytes of a table, its checksum included, must add up to 0. */
static bool sum_ok(const void *data, size_t size)
{
	const u8 *p = data;
	u8 sum = 0;

	while (size--)
		sum += *p++;
	return sum == 0;
}

static void show_table(const struct acpi_header *t)
{
	const bool facs = !memcmp(t->signature, "FACS", 4);

	/* FACS is special: it has no checksum and no OEM fields. */
	if (facs) {
		printf("LAB: %p FACS %5u\n", t, t->length);
		return;
	}
	printf("LAB: %p %.4s %5u %.6s %.8s sum %s\n", t, t->signature, t->length,
	       t->oem_id, t->oem_table_id, sum_ok(t, t->length) ? "ok" : "BAD");
}

static void show_acpi(void)
{
	const struct rsdp *rsdp = phys_to_virt(lib_sysinfo.acpi_rsdp);

	if (!lib_sysinfo.acpi_rsdp || memcmp(rsdp->signature, "RSD PTR ", 8)) {
		printf("LAB: no RSDP\n");
		return;
	}
	printf("LAB: RSDP %p rev %u sum %s\n", rsdp, rsdp->revision,
	       sum_ok(rsdp, sizeof(*rsdp)) ? "ok" : "BAD");

	const struct acpi_header *rsdt = phys_to_virt(rsdp->rsdt);
	const u32 *entry = (const u32 *)(rsdt + 1);
	const size_t count = (rsdt->length - sizeof(*rsdt)) / sizeof(*entry);

	show_table(rsdt);
	for (size_t i = 0; i < count; i++) {
		const struct acpi_header *t = phys_to_virt(entry[i]);

		show_table(t);
		if (!memcmp(t->signature, "FACP", 4)) {
			/* FADT: FACS at offset 36, DSDT at offset 40. */
			show_table(phys_to_virt(read32((const u8 *)t + 36)));
			show_table(phys_to_virt(read32((const u8 *)t + 40)));
		}
	}
}

/* Strings live after the structure and are numbered from 1. */
static const char *smbios_string(const struct smbios_header *h, u8 number)
{
	const char *s = (const char *)h + h->length;

	if (!number)
		return "-";
	while (--number && *s)
		s += strlen(s) + 1;
	return s;
}

static const struct smbios_header *smbios_next(const struct smbios_header *h)
{
	const char *s = (const char *)h + h->length;

	while (s[0] || s[1])
		s++;
	return (const struct smbios_header *)(s + 2);
}

static void show_smbios(void)
{
	const u8 *entry = phys_to_virt(lib_sysinfo.smbios);
	const struct smbios_header *h;

	if (!lib_sysinfo.smbios || memcmp(entry, "_SM_", 4)) {
		printf("LAB: no SMBIOS\n");
		return;
	}
	printf("LAB: SMBIOS %u.%u\n", entry[6], entry[7]);

	h = phys_to_virt(read32(entry + 0x18));
	for (int i = read16(entry + 0x1c); i > 0; i--, h = smbios_next(h)) {
		const u8 *raw = (const u8 *)h;

		printf("LAB: type %3u, %2u bytes", h->type, h->length);
		if (h->type == 0)
			printf(": %s %s", smbios_string(h, raw[4]), smbios_string(h, raw[5]));
		if (h->type == 1)
			printf(": %s %s", smbios_string(h, raw[4]), smbios_string(h, raw[5]));
		printf("\n");
	}
}

int main(void)
{
	printf("\n");
	show_acpi();
	show_smbios();
	halt();
}
```

На что посмотреть:

- **`__packed`.** Структуры описывают готовые байты в памяти. Без этого слова компилятор вправе вставить между полями пустоту.
- **Проверка подписи** идёт раньше всего остального. Указатель может оказаться любым, а мы собираемся верить длине из таблицы.
- **Строки SMBIOS** лежат сразу за структурой, а в ней самой только номера, начиная с единицы. Поэтому длина структуры не говорит, где следующая: надо пройти строки до двух нулей подряд.
- **FACS** — исключение: у неё нет ни контрольной суммы, ни автора.

Собери, замени payload и запусти. Функция `boot` — из [урока 4](04-devices-and-devicetree.md):

```bash
make -C payloads/lab6
cp build/coreboot.rom lab6.rom
build/cbfstool lab6.rom remove -n fallback/payload
build/cbfstool lab6.rom add-payload -n fallback/payload \
  -f payloads/lab6/build/lab6.elf -c lzma
boot lab6.rom lab6.log
grep -a LAB lab6.log
```

```text
LAB: RSDP 0xfe98040 rev 2 sum ok
LAB: 0xfe79c8c RSDT    56 BOCHS  BXPC     sum ok
LAB: 0xfe79b40 FACP   116 BOCHS  BXPC     sum ok
LAB: 0xfe78040 FACS    64
LAB: 0xfe78080 DSDT  6848 BOCHS  BXPC     sum ok
LAB: 0xfe79bb4 APIC   120 BOCHS  BXPC     sum ok
LAB: 0xfe79c2c HPET    56 BOCHS  BXPC     sum ok
LAB: 0xfe79c64 WAET    40 BOCHS  BXPC     sum ok
LAB: 0xfe98190 SSDT   208 COREv4 COREBOOT sum BAD
LAB: SMBIOS 3.1
LAB: type   0, 26 bytes: coreboot 26.09
LAB: type   1, 27 bytes: QEMU Standard PC (i440FX + PIIX, 1996)
LAB: type   3, 22 bytes
...
LAB: type 127,  4 bytes
```

Тут сразу две странности: почти все таблицы подписал не coreboot, а какой-то BOCHS, и у одной не сошлась сумма. Разберём по очереди.

## 4. Кто на самом деле писал таблицы

В логе есть подсказка:

```text
[DEBUG]  QEMU: found ACPI tables in fw_cfg.
```

QEMU сам знает, какую машину изображает, и держит для прошивки готовые таблицы. Coreboot их забирает и дописывает одну свою, SSDT. Это особенность эмулятора: на настоящей плате готового никто не принесёт.

Попросим QEMU таблиц не давать:

```bash
timeout 6 qemu-system-i386 -machine pc,acpi=off -m 256M \
  -bios lab6.rom -display none -serial file:own.log -net none
grep -a LAB own.log
```

```text
LAB: RSDP 0xfe78000 rev 2 sum ok
LAB: 0xfe78030 RSDT    60 COREv4 COREBOOT sum ok
LAB: 0xfe79270 FACP   276 COREv4 COREBOOT sum ok
LAB: 0xfe78240 FACS    64
LAB: 0xfe78280 DSDT  4073 COREv4 COREBOOT sum ok
LAB: 0xfe79390 SSDT   208 COREv4 COREBOOT sum ok
LAB: 0xfe79460 MCFG    44 COREv4 COREBOOT sum ok
LAB: 0xfe79490 APIC    90 COREv4 COREBOOT sum ok
LAB: 0xfe794f0 SPCR    88 COREv4 COREBOOT sum ok
LAB: 0xfe79550 HPET    56 COREv4 COREBOOT sum ok
```

Вот теперь всё своё. Именно этот путь работает на железе, и здесь суммы сходятся все.

## 5. DSDT: код внутри таблицы

DSDT — таблица особенная. В ней лежит программа на языке **ASL**, скомпилированная в байт-код AML. ОС выполняет её встроенным интерпретатором: например, спрашивает у метода `_STA`, на месте ли устройство. Одно ядро работает на тысячах плат именно потому, что особенности платы описаны здесь, а не в ядре.

DSDT собирается вместе с прошивкой и лежит в CBFS. Достанем и прочитаем. Дизассемблер `iasl` есть в пакете `acpica` (Arch) или `acpica-tools` (Debian, Ubuntu):

```bash
build/cbfstool build/coreboot.rom extract -n fallback/dsdt.aml -f dsdt.aml
iasl -d dsdt.aml
less dsdt.dsl
```

Исходник этого файла — `src/mainboard/emulation/qemu-i440fx/dsdt.asl`. Добавим своё устройство. Самая последняя скобка в файле закрывает всю таблицу, вставь **перед ней**:

```text
	Scope(\_SB) {
		Device(LAB0) {
			Name(_HID, "LAB0001")
			Name(_DDN, "Coreboot University lab")
			Method(_STA, 0, NotSerialized) {
				Return (0x0f)
			}
		}
	}
```

`_SB` — системная шина, где живут устройства. По имени `_HID` ОС подбирает драйвер, как по кодам PCI. `_STA` возвращает 0x0F: устройство есть, включено, видно и исправно.

Пересобери, достань таблицу ещё раз и найди в ней `LAB0`. Затем замени payload и запусти с `acpi=off`: DSDT подрастёт с 4073 до 4141 байта. А без `acpi=off` длина останется прежней, 6848, ведь там таблица не наша.

## 6. Наклейка на корпусе

SMBIOS собран из двух источников: структуру типа 0, о прошивке, пишет coreboot, остальное здесь даёт QEMU. Поменяем наклейку:

```bash
boot lab6.rom lab6.log -smbios type=1,manufacturer=ACME,product=Rocket
grep -a 'type   1' lab6.log
```

```text
LAB: type   1, 27 bytes: ACME Rocket
```

На настоящей плате эти строки задают в `menuconfig`: SMBIOS Manufacturer и SMBIOS Product name. Мелочь? Linux по ним включает обходные пути для конкретных моделей, а программы лицензирования привязываются к серийному номеру.

## 7. Расследование: неверная сумма

Вернёмся к строке

```text
LAB: 0xfe98190 SSDT   208 COREv4 COREBOOT sum BAD
```

Первая мысль — ошибка у нас. Но та же функция честно проверила шесть других таблиц. Значит, стоит смотреть на SSDT, тем более что подписал её coreboot и встречается беда только на пути с готовыми таблицами QEMU.

Открой `src/acpi/acpi.c`, функцию `write_acpi_tables`, и найди комментарий `Special case for qemu`. Ближе к концу этой ветки:

```c
		/* (Re)calculate length and checksum. */
		ssdt->length = current - (unsigned long)ssdt;
		ssdt->checksum = acpi_checksum((void *)ssdt, ssdt->length);

		acpi_create_ssdt_generator(ssdt, NULL);

		acpi_add_table(rsdp, ssdt);
```

Прочитай ещё раз и подумай, что не так. Не спеши дальше.

??? success "Разгадка"
    Сумму посчитали, а **потом** `acpi_create_ssdt_generator` записала таблицу заново, с другой длиной и другим содержимым. Старая сумма к новой таблице не подходит. Сама эта функция сумму не считает: на обычном пути её вычисляют после вызова.

    Исправление — перенести подсчёт вниз:

    ```c
		/* (Re)calculate length and checksum. */
		ssdt->length = current - (unsigned long)ssdt;

		acpi_create_ssdt_generator(ssdt, NULL);
		ssdt->checksum = 0;
		ssdt->checksum = acpi_checksum((void *)ssdt, ssdt->length);

		acpi_add_table(rsdp, ssdt);
    ```

    Обнулить поле перед подсчётом обязательно: оно само входит в сумму.

    Пересобери и убедись, что стало `sum ok`.

Это не учебная заготовка, а настоящая ошибка в выпуске 26.09. В более свежем коде coreboot этот участок уже переписан, и сумма считается последней. Живёт такое долго, потому что ничего не ломается: ОС обычно ограничивается предупреждением, а на железе эта ветка кода не выполняется вовсе.

Отсюда два вывода. Проверяй то, что записал, **последним действием**, а не где-то посередине. И не бойся подозревать чужой код, если твоя проверка надёжна.

## Лабораторная 6

1. Собери payload и сравни таблицы в двух режимах: с готовыми от QEMU и с `acpi=off`. Каких таблиц нет в каждом из них?
2. Достань DSDT из образа, дизассемблируй и найди описание PCI-шины `PCI0`.
3. Добавь устройство `LAB0` и докажи, что оно попало в память, а не только в файл.
4. Поменяй в SMBIOS изготовителя и модель.
5. Найди и исправь ошибку с контрольной суммой.
6. Запусти машину с `-smp 1`, `-smp 2` и `-smp 4`. Как меняется длина таблицы APIC? Сколько байтов приходится на процессор?

### Дополнительное задание

Научи payload считать процессоры. В MADT с 44-го байта идут записи: байт типа, байт длины, содержимое. Тип 0 — процессор, и бит 0 в его четвёртом байте, считая с нуля, говорит, что он включён.

!!! success "Критерии приёмки"
    - Ты можешь объяснить путь от `RSD PTR ` до DSDT.
    - `LAB0` видно в таблице, прочитанной из образа, и длина DSDT в памяти выросла.
    - После исправления все суммы сходятся в обоих режимах.
    - По столбцу с автором ты определяешь, кто сделал таблицу.
    - Правки сохранены, исходники возвращены в исходное состояние.

Сохранить, вернуть и пересобрать:

```bash
git diff src/acpi/acpi.c src/mainboard/emulation/qemu-i440fx > lab6.patch
git checkout src/acpi/acpi.c src/mainboard/emulation/qemu-i440fx
make -j"$(nproc)"
```

### Проверь себя

1. Зачем нужен ACPI, если устройства и так находятся обходом PCI?
2. Почему в QEMU таблицы подписаны BOCHS, а не COREv4?
3. Как найти следующую структуру SMBIOS?
4. Почему поле контрольной суммы обнуляют перед подсчётом?
5. Почему Linux не нужно пересобирать под каждую материнскую плату?

[Решение лабораторной](../solutions/06-acpi-and-smbios.md) · [Следующий урок](07-booting-linux.md) · [К началу курса](../index.md)

## Источники

- [Спецификация ACPI](https://uefi.org/specifications)
- [Спецификация SMBIOS](https://www.dmtf.org/standards/smbios)
- [ACPICA](https://www.acpica.org/) — компилятор и дизассемблер `iasl`
- Исходники coreboot 26.09: [acpi.c](https://github.com/coreboot/coreboot/blob/26.09/src/acpi/acpi.c), [dsdt.asl](https://github.com/coreboot/coreboot/blob/26.09/src/mainboard/emulation/qemu-i440fx/dsdt.asl)
