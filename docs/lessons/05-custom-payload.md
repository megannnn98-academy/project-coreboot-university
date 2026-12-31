# Урок 5. Пишем собственный payload

**Цель:** написать программу, которой coreboot передаёт управление, и прочитать всё, что прошивка успела узнать о машине.

До сих пор последнее слово оставалось за coreinfo. Теперь на его месте будет твоя программа. Она поздоровается, покажет карту памяти, прочитает сообщение из Flash и перезагрузит машину по нажатию клавиши.

![Экран собственного payload: карта памяти и сообщение из CBFS](../assets/05-payload.png)

!!! warning "Работаем только в эмуляторе"
    Payload из этого урока ничего не пишет ни на диск, ни во Flash. Но и загрузить ОС он не умеет, так что на настоящей плате ему делать нечего.

## 1. Что такое payload

Payload — обычная программа в формате ELF, только без операционной системы под ней. Coreboot находит её в CBFS, распаковывает в память и прыгает на точку входа. Обратно он управления не ждёт.

```text
[DEBUG]  Jumping to boot code at 0x00100000(0x0fe9d000)
```

Это последняя строка coreboot в логе. Первое число — точка входа. Второе — адрес **таблиц coreboot**, его прошивка передаёт payload через стек. В таблицах лежит всё, что стадии узнали о машине: карта памяти, название платы, где консоль, где CBFS.

Сравни с Linux: ядру нужны драйверы, файловая система, процессы. Payload живёт один, в 32-битном режиме, без виртуальной памяти, и видит всё железо сразу.

### libpayload

Совсем с нуля начинать не обязательно. В дереве coreboot есть библиотека **libpayload**: `printf`, `malloc`, чтение таблиц и CBFS, клавиатура, экран и UART. Это не полноценная libc, а набор самого нужного. Она же готовит стек и вызывает твою `main`.

## 2. Файлы

```bash
cd ~/firmware-labs/coreboot
mkdir payloads/lab5
```

`payloads/lab5/Makefile` короткий, всю работу делает готовый `Makefile.payload`:

```make
## SPDX-License-Identifier: GPL-2.0-only

obj    := build
OBJS   := $(obj)/main.o
TARGET := $(obj)/lab5.elf

all: $(TARGET)

include ../libpayload/Makefile.payload
```

`payloads/lab5/main.c`:

```c
/* SPDX-License-Identifier: GPL-2.0-only */

#include <cbfs.h>
#include <coreboot_tables.h>
#include <libpayload.h>
#include <sysinfo.h>

#define MESSAGE_FILE	"lab/message.txt"

extern char _start[], _end[];

static const char *type_name(unsigned int type)
{
	switch (type) {
	case CB_MEM_RAM:
		return "RAM";
	case CB_MEM_RESERVED:
		return "reserved";
	case CB_MEM_ACPI:
		return "ACPI";
	case CB_MEM_NVS:
		return "NVS";
	case CB_MEM_TABLE:
		return "coreboot tables";
	default:
		return "other";
	}
}

static void show_board(void)
{
	const struct cb_mainboard *board = phys_to_virt(lib_sysinfo.cb_mainboard);

	if (!lib_sysinfo.cb_mainboard) {
		printf("LAB: no mainboard record\n");
		return;
	}
	printf("LAB: board %s %s\n",
	       (const char *)board->strings + board->vendor_idx,
	       (const char *)board->strings + board->part_number_idx);
}

static void show_memory(void)
{
	const uintptr_t me = virt_to_phys(_start);
	unsigned long long ram = 0;

	for (int i = 0; i < lib_sysinfo.n_memranges; i++) {
		const struct memrange *r = &lib_sysinfo.memrange[i];

		if (r->type == CB_MEM_RAM)
			ram += r->size;
		printf("LAB: %08llx-%08llx %s%s\n", r->base, r->base + r->size - 1,
		       type_name(r->type),
		       me >= r->base && me < r->base + r->size ? " <- me" : "");
	}
	printf("LAB: usable RAM %llu KiB\n", ram / 1024);
	printf("LAB: payload %p-%p\n", _start, _end);
}

static void show_message(void)
{
	size_t size;
	char *text = cbfs_map(MESSAGE_FILE, &size);

	if (!text) {
		printf("LAB: no %s in CBFS\n", MESSAGE_FILE);
		return;
	}
	printf("LAB: message: %.*s\n", (int)size, text);
	cbfs_unmap(text);
}

/* libpayload only has a stub: how to reset depends on the board. */
void reboot(void)
{
	outb(0x02, 0xcf9);
	outb(0x06, 0xcf9);
	halt();
}

int main(void)
{
	printf("\nLAB: hello from payload\n");
	show_board();
	show_memory();
	show_message();

	printf("LAB: r - reboot, h - halt\n");
	while (1) {
		switch (getchar()) {
		case 'r':
			reboot();
		case 'h':
			printf("LAB: bye\n");
			halt();
		}
	}
}
```

Разберём то, что непривычно.

**`lib_sysinfo`** — структура, в которую libpayload сложила таблицы coreboot ещё до `main`. Отсюда берутся и карта памяти, и название платы.

**Сначала проверяем, есть ли запись.** Таблицы разные на разных платах, и поле может быть нулём.

**`_start` и `_end`** — не переменные. Это метки из скрипта компоновки, и смысл имеет только их адрес. По ним payload узнаёт, где лежит он сам.

**`%.*s`** печатает ровно `size` символов. Файл из CBFS — просто байты, нуля в конце там нет, и обычный `%s` убежал бы дальше по памяти.

**`reboot`** приходится писать самим. В libpayload есть только заглушка: как перезагрузить машину, зависит от платы. На нашей это порт 0xCF9: сначала просим вид сброса, потом даём команду. Уберёшь функцию — по клавише `r` увидишь `Reboot requested but not implemented`.

## 3. Собираем и кладём в образ

```bash
make -C payloads/lab5
ls -l payloads/lab5/build/lab5.elf
```

Пересобирать coreboot не нужно. Payload — отдельный файл в CBFS, его можно заменить в готовом образе:

```bash
cp build/coreboot.rom lab5.rom
build/cbfstool lab5.rom remove -n fallback/payload
build/cbfstool lab5.rom add-payload -n fallback/payload \
  -f payloads/lab5/build/lab5.elf -c lzma
build/cbfstool lab5.rom print | grep payload
```

```text
fallback/payload               0x1b740    simple elf      19199 none
```

ELF занимает около 64 КиБ, а в образе всего 19. Его сжали, а отладочное и служебное отбросили.

Функция `boot` из [урока 4](04-devices-and-devicetree.md) пригодится и здесь:

```bash
boot lab5.rom lab5.log
grep -a LAB lab5.log
```

```text
LAB: hello from payload
LAB: board Emulation QEMU x86 i440fx/piix4
LAB: 00000000-00000fff coreboot tables
LAB: 00001000-0009ffff RAM
LAB: 000a0000-000f5fff reserved
LAB: 000f6000-000f6fff coreboot tables
LAB: 000f7000-000fffff reserved
LAB: 00100000-0fe6ffff RAM <- me
LAB: 0fe70000-0fffffff coreboot tables
LAB: fec00000-fec00fff reserved
LAB: ff800000-ffffffff reserved
LAB: usable RAM 260156 KiB
LAB: payload 0x100000-0x20ef70
LAB: no lab/message.txt in CBFS
LAB: r - reboot, h - halt
```

Чтобы понажимать клавиши, запусти с последовательным портом в терминале:

```bash
qemu-system-i386 -machine pc -m 256M -bios lab5.rom -serial stdio -net none
```

Нажми `r`, и лог начнётся сначала, с bootblock. Нажимать можно и в терминале, и в окне QEMU: libpayload слушает оба.

## 4. Читаем карту памяти

Всего у машины 256 МиБ, это 262144 КиБ. А нам отдали 260156. Куда делся остаток?

| Область | Чем занята |
| --- | --- |
| 0x00000000–0x00000FFF | Указатель на таблицы coreboot |
| 0x000A0000–0x000FFFFF | Историческая дыра: видеопамять и место под BIOS |
| 0x0FE70000–0x0FFFFFFF | Таблицы ACPI и SMBIOS, лог, рабочая память coreboot |

Рядом с концом 4 ГиБ — старые знакомые из урока 4: IOAPIC и Flash. Это вообще не память, а устройства по адресам.

Эту же карту получит от payload операционная система. Если прошивка забудет пометить занятое, ОС однажды запишет туда свои данные, и таблицы ACPI тихо испортятся.

Payload живёт с адреса 0x100000 и занимает чуть больше мегабайта, хотя файл маленький. Почти всё это куча, её размер задан в настройках libpayload:

```bash
grep -E 'BASE_ADDRESS|HEAP_SIZE|STACK_SIZE' payloads/lab5/.lp.config
```

```text
CONFIG_LP_BASE_ADDRESS=0x00100000
CONFIG_LP_HEAP_SIZE=1048576
CONFIG_LP_STACK_SIZE=16384
```

Стек — 16 КиБ, как у задачи в RTOS. Большие массивы внутри функций лучше не заводить.

## 5. Данные отдельно от кода

Программа ищет в CBFS файл `lab/message.txt`. Положим его туда:

```bash
echo 'Hello from CBFS' > message.txt
build/cbfstool lab5.rom add -n lab/message.txt -f message.txt -t raw
boot lab5.rom lab5.log
grep -a 'message:' lab5.log
```

```text
LAB: message: Hello from CBFS
```

Ни coreboot, ни payload мы не собирали заново. Так в прошивках хранят настройки, заставки, шрифты и меню загрузчика.

Напиши сообщение по-русски — в UART оно придёт как надо, а на экране вместо букв будут белые прямоугольники. Последовательный порт просто передаёт байты, а на экране рисует шрифт libpayload, и кириллицы в нём нет.

!!! tip "Не доверяй тому, что прочитал"
    Файл в CBFS мог испортиться или оказаться не того размера. Проверяй размер и содержимое, прежде чем что-то по ним решать. На серьёзных платформах содержимое Flash ещё и подписывают.

## 6. Ломаем

### Адрес, которого нет

Соберём payload для адреса 512 МиБ, хотя памяти всего 256:

```bash
sed -i 's/^CONFIG_LP_BASE_ADDRESS=.*/CONFIG_LP_BASE_ADDRESS=0x20000000/' \
  payloads/lab5/.lp.config
make -C payloads/lab5
```

Замени payload в копии образа, как в разделе 3, и запусти:

```text
[ERROR]  SELF segment doesn't target RAM: 0x20000000, 1109872 bytes
...
[EMERG]  Payload not loaded.
```

Coreboot сверил программу с картой памяти и отказался её грузить. А ведь мог бы скопировать в никуда и прыгнуть. Посмотри на строку `EMERG`: в уроке 3 она была такой же, но payload тогда просто отсутствовал. Одинаковый конец, разные причины, и отличает их строка **выше**.

Верни адрес:

```bash
rm payloads/lab5/.lp.config
make -C payloads/lab5
```

### Запись по нулевому адресу

В `main` сразу после `show_board();` добавь

```c
	*(volatile int *)0 = 1;
```

Собери, запусти. Что произошло? Ничего. Программа спокойно работает дальше.

В Linux за такое убивают с segfault. Здесь защищать некому: нулевой адрес — обычная память, и ты только что записал в неё, прямо в область с пометкой «coreboot tables». Поэтому ошибка с указателем в прошивке может проявиться намного позже и совсем в другом месте.

### Недопустимая инструкция

Теперь замени эту строку на

```c
	__asm__("ud2");
```

`ud2` — инструкция, которая нарочно ничего не значит. Вот тут процессор возмутится:

```text
LAB: board Emulation QEMU x86 i440fx/piix4
Invalid Opcode Exception
Error code: n/a
REG_IP:    0x00102727
REG_FLAGS: 0x00000006
...
```

Обработчик исключений поставила libpayload. Адрес из `REG_IP` переводим в имя функции. У тебя он может быть другим:

```bash
addr2line -f -e payloads/lab5/build/lab5.bin 0x00102727
```

```text
main
??:?
```

В уроке 3 мы пересчитывали адреса вручную, потому что romstage переносили. Payload загружен ровно туда, для чего скомпонован, и считать ничего не надо. Номера строк нет, потому что собирали без отладочной информации. Хочешь видеть строки, добавь `CFLAGS += -g` в конец `Makefile` и собери заново.

Убери испорченную строку.

## 7. Постоянная прописка

Менять образ через `cbfstool` удобно, пока пробуешь. Чтобы payload попадал в образ при каждой сборке, укажи его в `make menuconfig`, как coreinfo в уроке 2:

| Раздел | Значение |
| --- | --- |
| Payload to add | An ELF executable payload |
| Payload path and filename | payloads/lab5/build/lab5.elf |

Сам payload coreboot при этом не собирает. Изменил код — сначала `make -C payloads/lab5`, потом `make`.

## Лабораторная 5

1. Собери payload и замени им coreinfo в готовом образе. Проверь, что клавиша `r` запускает загрузку сначала.
2. Запусти образ с `-m 64M` и `-m 1024M`. Какие строки карты изменились, а какие нет?
3. Посчитай, сколько килобайтов из 256 МиБ не досталось payload, и сверь с `usable RAM`.
4. Положи в CBFS своё сообщение. Затем замени его, не пересобирая ничего.
5. Повтори три поломки. Для каждой запиши, кто заметил ошибку: coreboot, процессор или никто.
6. Добавь клавишу `m`, по которой карта памяти печатается ещё раз.

### Дополнительное задание

Добавь клавишу `t`, которая показывает, сколько миллисекунд прошло с начала `main`. В libpayload есть `timer_us(base)`: она возвращает время в микросекундах, прошедшее с отметки `base`.

!!! success "Критерии приёмки"
    - На экране и в UART видно приветствие твоего payload.
    - Ты можешь объяснить каждую строку карты памяти.
    - Сообщение меняется без пересборки coreboot и payload.
    - Перезагрузка работает по клавише.
    - По строкам перед `Payload not loaded.` ты отличаешь пропавший payload от собранного не для того адреса.

### Проверь себя

1. Как payload узнаёт, сколько в машине памяти?
2. Почему файл payload весит 64 КиБ, а в памяти занимает больше мегабайта?
3. Почему запись по нулевому адресу не вызвала ошибку?
4. Зачем в `printf` писать `%.*s` вместо `%s`?
5. Чем payload отличается от ramstage?

[Решение лабораторной](../solutions/05-custom-payload.md) · [Следующий урок](06-acpi-and-smbios.md) · [К началу курса](../index.md)

## Источники

- Исходники coreboot 26.09: [libpayload](https://github.com/coreboot/coreboot/tree/26.09/payloads/libpayload), [его README](https://github.com/coreboot/coreboot/blob/26.09/payloads/libpayload/README), [coreinfo](https://github.com/coreboot/coreboot/tree/26.09/payloads/coreinfo)
- [selfboot.c](https://github.com/coreboot/coreboot/blob/26.09/src/lib/selfboot.c) — как coreboot загружает payload и проверяет адреса
- [coreboot: Payloads](https://doc.coreboot.org/payloads.html)
