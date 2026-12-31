# Урок 4. Устройства, PCI и devicetree

**Цель:** понять, откуда coreboot знает, что стоит на плате, как он раздаёт устройствам адреса, и написать драйвер для PCI-устройства.

В прошлом уроке мы заметили в логе строчку `PCI: 00:00:00.0 [8086/1237] enabled`. Кто-то нашёл мост, узнал его и включил. Теперь разберёмся кто и заодно научим coreboot работать с устройством, о котором он раньше не слышал.

!!! warning "Работаем только в эмуляторе"
    Всё происходит в QEMU. На настоящей плате ошибка в описании устройств может оставить её без загрузки, и чинить придётся программатором.

## 1. Два источника знаний

Железо бывает двух видов.

**Само о себе расскажет.** У PCI-устройства есть конфигурационное пространство: стандартные регистры с кодами изготовителя и модели. Достаточно обойти шину и всех спросить.

**Промолчит.** Как разведены прерывания, что подключено к ножкам GPIO, нужен ли этой плате второй канал IDE? Спросить не у кого. Это знает тот, кто плату рисовал.

Поэтому у coreboot два источника: обход шины и файл `devicetree.cb`, который пишет человек.

```mermaid
flowchart LR
    D["devicetree.cb"] -->|"sconfig при сборке"| S["static.c"]
    S --> T["Дерево устройств"]
    P["Обход шины PCI при загрузке"] --> T
    T --> R["Раздача адресов"]
    R --> I["Включение и init"]
    I --> O["Таблицы для ОС"]
```

!!! note "Не путай с Linux и Zephyr"
    Там devicetree — это файлы `.dts`, и в Linux готовое дерево попадает к ядру при загрузке. У coreboot формат свой, `.cb`, и превращается он в обычный код на C ещё при сборке. По духу ближе Zephyr: там дерево тоже исчезает во время компиляции.

## 2. Читаем devicetree.cb

```bash
cd ~/firmware-labs/coreboot
cat src/mainboard/emulation/qemu-i440fx/devicetree.cb
```

```text
chip mainboard/emulation/qemu-i440fx
	device cpu_cluster 0 on	end
	device domain 0 on
		device pci 0.0 on ops nb_operations end		# northbridge (i440fx)
		chip southbridge/intel/i82371eb # southbridge
			device pci 01.0 on end	# ISA bridge
			device pci 01.1 on end	# IDE
			device pci 01.3 on end	# ACPI
			register "ide0_enable" = "true"
			register "ide1_enable" = "true"
			register "gpo" = "0x7fffbbff"
		end
	end
end
```

| Слово | Что значит |
| --- | --- |
| `chip` | Микросхема: папка в `src`, где лежит её код |
| `device` | Узел дерева: процессоры, домен PCI или устройство по адресу `слот.функция` |
| `on` / `off` | Включать или нет |
| `register` | Настройка микросхемы. Регистр железа тут ни при чём, это поле структуры на C |

Последнее легко проверить. Открой `src/southbridge/intel/i82371eb/chip.h`:

```c
struct southbridge_intel_i82371eb_config {
	bool ide0_enable;
	...
	bool ide1_enable;
	...
	u32 gpo; /* gpio output default */
```

А вот во что файл превратился после сборки:

```bash
grep -A 5 'chip configs' build/mainboard/emulation/qemu-i440fx/static.c
```

```c
/* chip configs */
STORAGE struct southbridge_intel_i82371eb_config southbridge_intel_i82371eb_info_1 = {
	.gpo = 0x7fffbbff,
	.ide0_enable = true,
	.ide1_enable = true,
};
```

Никакой магии. Отсюда приятное следствие: опечатку поймает компилятор. Напиши `ide1_enabel`, и сборка остановится:

```text
error: '...i82371eb_config' has no member named 'ide1_enabel'; did you mean 'ide1_enable'?
```

## 3. Правим дерево

Подготовим функцию запуска. Она почти как в прошлом уроке, но умеет передавать QEMU дополнительные ключи:

```bash
boot() {
  timeout 6 qemu-system-i386 -machine pc -m 256M \
    -bios "$1" -display none -serial "file:$2" -net none "${@:3}"
  sed -i 's/\x1b\[[0-9;]*m//g' "$2"
}

boot build/coreboot.rom good.log
grep 'IDE:' good.log
```

```text
[DEBUG]  IDE: Primary interface: on
[DEBUG]  IDE: Secondary interface: on
[DEBUG]  IDE: Access to legacy IDE ports: off
```

**Опыт 1.** Поменяй `ide1_enable` на `"false"`, собери, запусти. Вторая строка станет `Secondary interface: off`. Ни одной строчки на C, а поведение драйвера другое.

**Опыт 2.** Верни как было и выключи устройство целиком: `device pci 01.1 off end`. Теперь в логе

```text
[DEBUG]  PCI: 00:00:01.1 [8086/7010] disabled
```

и ни одной строки `IDE:`. Устройство никуда не делось, его нашли и опознали, но адресов не дали и драйвер не запустили.

**Опыт 3.** Верни и это, а рядом с мостом опиши то, чего нет: `device pci 05.0 on end`.

```text
[INFO ]  PCI: Static device PCI: 00:00:05.0 not found, disabling it.
```

Coreboot не упал, а поверил шине. Запомни эту строчку: на настоящей плате она часто значит, что устройство ещё спит, его не включили или в файле перепутан адрес.

Верни исходный файл:

```bash
git checkout src/mainboard/emulation/qemu-i440fx/devicetree.cb
make -j"$(nproc)"
```

## 4. Незнакомец на шине

У QEMU есть учебное устройство `edu`. Дисков и сети в нём нет, зато есть несколько простых регистров, а ещё оно считает факториал. Подключим его, ничего не пересобирая:

```bash
boot build/coreboot.rom edu.log -device edu
grep '03\.0' edu.log
```

```text
[DEBUG]  PCI: 00:00:03.0 [1234/11e8] enabled
[DEBUG]    PCI: 00:00:03.0 10 *  [0xfcf00000 - 0xfcffffff] limit: fcffffff mem
[DEBUG]  PCI: 00:00:03.0 10 <- [0x00000000fcf00000 - 0x00000000fcffffff] size 0x00100000 gran 0x14 mem
[DEBUG]  PCI: 00:00:03.0 cmd <- 02
[DEBUG]  Assigning IRQ 11 to PCI: 00:00:03.0
[DEBUG]  PCI: 00:00:03.0 init
[DEBUG]  PCI: 00:00:03.0 init finished in 0 msecs
```

В `devicetree.cb` его нет, но coreboot нашёл устройство, дал ему мегабайт адресов и включил. Со стандартной частью PCI справляются общие функции.

Разберём по шагам, что произошло.

**Нашли.** Обход шины прочитал коды: изготовитель 0x1234, модель 0x11E8.

**Узнали размер.** Устройству нужно окно в адресном пространстве, его описывает регистр BAR. Число 10 в логе — смещение BAR0 в конфигурационном пространстве. Размер узнают хитростью: записывают в BAR единицы и смотрят, какие биты не поддались. Здесь их 20 (`gran 0x14`), то есть 2^20 = 1 МиБ.

**Дали адрес.** Со звёздочкой — решение, со стрелкой — запись в устройство. Окно обязано начинаться с адреса, кратного своему размеру: 0xFCF00000 делится на 0x100000 без остатка.

**Включили.** `cmd <- 02` — это командный регистр PCI, бит 1 разрешает устройству отвечать по адресам памяти. До этого BAR записан, но устройство молчит.

Состояния из прошлого урока теперь встают на места:

| Состояние | Что делает |
| --- | --- |
| `BS_DEV_ENUMERATE` | Обходит шину и сверяет с devicetree |
| `BS_DEV_RESOURCES` | Собирает заявки и раздаёт адреса |
| `BS_DEV_ENABLE` | Пишет командные регистры |
| `BS_DEV_INIT` | Зовёт `init` каждого драйвера |

Спросим у самого QEMU, дошли ли адреса до устройства:

```bash
qemu-system-i386 -machine pc -m 256M -bios build/coreboot.rom \
  -display none -serial null -net none -device edu -monitor stdio
```

```text
(qemu) info pci
...
  Bus  0, device   3, function 0:
    Class 0255: PCI device 1234:11e8
      BAR0: 32 bit memory at 0xfcf00000 [0xfcffffff].
```

## 5. Как делят адреса

Посмотри, что стало с остальными:

```bash
grep '\*  \[' good.log edu.log
```

Без `edu` два небольших окна видеокарты стояли на 0xFCFF0000 и 0xFCFEF000. С ним они сдвинулись ниже, на 0xFCEF0000 и 0xFCEEF000. Раздатчик идёт сверху вниз и сначала пристраивает большие окна, как грузчик, который начинает с дивана: мелочь потом войдёт в щели.

Перед этим он обходит занятое. Такие строки начинаются с `avoid_fixed_resources`: оперативная память, область VGA, IOAPIC по адресу 0xFEC00000 и последние 8 МиБ под Flash, где живёт сама прошивка. Забудь объявить занятое — раздатчик честно посадит туда устройство, и искать это ты будешь долго.

Отсюда правило: **никогда не зашивай в код адрес, который видел в логе.** Воткнут ещё одну карту, и он уедет. Адрес спрашивают у ресурса.

## 6. Пишем драйвер

Общие функции адрес раздали, но что устройство умеет, они не знают. Нужен драйвер. По [описанию edu](https://www.qemu.org/docs/master/specs/edu.html) нам хватит четырёх регистров по 32 бита:

| Смещение | Что делает |
| --- | --- |
| 0x00 | Опознавательный номер, для чтения |
| 0x04 | Возвращает записанное число, вывернув все биты |
| 0x08 | Записал n — прочитал n! |
| 0x20 | Состояние: бит 0 горит, пока идёт счёт |

Создай файл `src/mainboard/emulation/qemu-i440fx/edu.c`:

```c
/* SPDX-License-Identifier: GPL-2.0-only */

#include <console/console.h>
#include <device/device.h>
#include <device/mmio.h>
#include <device/pci.h>
#include <timer.h>

#define EDU_ID		0x00
#define EDU_LIVENESS	0x04
#define EDU_FACTORIAL	0x08
#define EDU_STATUS	0x20
#define EDU_BUSY	1

static void edu_init(struct device *dev)
{
	const struct resource *res = probe_resource(dev, PCI_BASE_ADDRESS_0);

	if (!res || !res->base) {
		printk(BIOS_ERR, "LAB: edu has no BAR0\n");
		return;
	}

	u8 *regs = res2mmio(res, 0, 0);

	printk(BIOS_INFO, "LAB: edu id %08x at %p\n", read32(regs + EDU_ID), regs);

	write32(regs + EDU_LIVENESS, 0x12345678);
	printk(BIOS_INFO, "LAB: edu liveness %08x\n", read32(regs + EDU_LIVENESS));

	write32(regs + EDU_FACTORIAL, 5);
	if (!wait_ms(100, !(read32(regs + EDU_STATUS) & EDU_BUSY))) {
		printk(BIOS_ERR, "LAB: edu timeout\n");
		return;
	}
	printk(BIOS_INFO, "LAB: edu 5! = %u\n", read32(regs + EDU_FACTORIAL));
}

static struct device_operations edu_ops = {
	.read_resources   = pci_dev_read_resources,
	.set_resources    = pci_dev_set_resources,
	.enable_resources = pci_dev_enable_resources,
	.init             = edu_init,
};

static const struct pci_driver edu_driver __pci_driver = {
	.ops    = &edu_ops,
	.vendor = 0x1234,
	.device = 0x11e8,
};
```

И добавь его в сборку, в `Makefile.mk` той же папки:

```make
ramstage-y += edu.c
```

На что обратить внимание:

- **Четыре функции — четыре шага** из раздела 4. Первые три берём готовые, своя только `init`.
- **Адрес** приходит из ресурса, чисел из лога в коде нет.
- **`read32` и `write32`**, а не разыменование указателя: компилятор не выбросит и не переставит обращение к железу.
- **`wait_ms`** ограничивает ожидание. Бесконечный цикл в прошивке ты уже искал в уроке 3, повторять не хочется.
- **`__pci_driver`** кладёт структуру в особую секцию, тот же приём, что у `BOOT_STATE_INIT_ENTRY`. Нигде больше драйвер вписывать не надо.

```bash
make -j"$(nproc)"
boot build/coreboot.rom edu.log -device edu
grep LAB edu.log
```

```text
[INFO ]  LAB: edu id 010000ed at 0xfcf00000
[INFO ]  LAB: edu liveness edcba987
[INFO ]  LAB: edu 5! = 120
```

Прошивка поговорила с устройством ещё до всякой операционной системы. 0xEDCBA987 — это 0x12345678 с вывернутыми битами.

Запусти без `-device edu`: сообщений LAB нет, и ничего не сломалось. Драйвер ждёт свои коды, а не место. Воткни устройство в другой слот, `-device edu,addr=5`, и он сработает там.

## 7. Драйвер, который врёт

Сломаем нарочно. Замени в `edu_ops` одну строку:

```c
	.enable_resources = noop_set_resources,
```

`noop_set_resources` — готовая функция, которая ничего не делает. Собери и запусти:

```text
[INFO ]  LAB: edu id 00000000 at 0xfcf00000
[INFO ]  LAB: edu liveness 00000000
[INFO ]  LAB: edu 5! = 0
```

Адрес на месте, ошибок нет, драйвер бодро сообщает, что 5! = 0. А в логе пропала строка `cmd <- 02` для устройства 03.0: ему так и не разрешили отвечать.

Самое неприятное тут — ожидание. Бит занятости прочитался как 0, и драйвер решил, что счёт окончен. Поэтому сначала проверяют опознавательный номер и, если он чужой, уходят. В QEMU отключённое устройство даёт нули, на настоящей шине чаще увидишь 0xFFFFFFFF. Оба значения означают «там никого нет».

Верни `pci_dev_enable_resources`. Проверку номера допишешь сам, это задание 5.

## Лабораторная 4

1. Повтори три опыта с `devicetree.cb` и запиши, какая строка лога изменилась в каждом.
2. Подключи `edu` и заполни таблицу: коды, BAR, размер окна, адрес, IRQ. Сверь адрес с `info pci`.
3. Подключи два устройства: `-device edu -device edu`. Объясни, почему адреса именно такие.
4. Напиши драйвер из раздела 6 и получи 120.
5. Добавь проверку номера: младший байт должен быть 0xED. Сломай включение, как в разделе 7, и убедись, что драйвер теперь честно сообщает об ошибке.
6. Выключи `edu` через `devicetree.cb`, не трогая драйвер.

### Дополнительное задание

Регистр 0x08 хранит 32 бита. Найди самое большое n, для которого n! ещё помещается, и заставь драйвер отказываться от чисел побольше.

!!! success "Критерии приёмки"
    - Ты можешь сказать про любую строку `PCI: ...` в логе, к какому из четырёх шагов она относится.
    - Драйвер работает в любом слоте и не мешает загрузке, когда устройства нет.
    - Сломанное включение драйвер замечает, а не докладывает об успехе.
    - В коде нет ни одного адреса, списанного из лога.
    - Правка сохранена, исходники возвращены в исходное состояние.

Сохранить и вернуть, как в прошлый раз. Новый файл `git diff` сам не увидит, поэтому сначала его отмечают:

```bash
git add -N src/mainboard/emulation/qemu-i440fx/edu.c
git diff src/mainboard/emulation/qemu-i440fx > lab4.patch
git reset -q src/mainboard/emulation/qemu-i440fx/edu.c
git checkout src/mainboard/emulation/qemu-i440fx
rm src/mainboard/emulation/qemu-i440fx/edu.c
make -j"$(nproc)"
```

### Проверь себя

1. Почему coreboot нашёл `edu`, хотя в `devicetree.cb` его нет?
2. Зачем тогда вообще нужен `devicetree.cb`?
3. Чем `register "ide1_enable"` отличается от регистра микросхемы?
4. BAR записан, а устройство не отвечает. Что проверить первым?
5. Почему адрес из лога нельзя вписать в драйвер?

[Решение лабораторной](../solutions/04-devices-and-devicetree.md) · [Следующий урок](05-custom-payload.md) · [К началу курса](../index.md)

## Источники

- [coreboot: Devicetree](https://doc.coreboot.org/getting_started/devicetree.html)
- [QEMU: EDU device](https://www.qemu.org/docs/master/specs/edu.html)
- Исходники coreboot 26.09: [pci_device.c](https://github.com/coreboot/coreboot/blob/26.09/src/device/pci_device.c), [resource_allocator_v4.c](https://github.com/coreboot/coreboot/blob/26.09/src/device/resource_allocator_v4.c), [bochs.c](https://github.com/coreboot/coreboot/blob/26.09/src/drivers/emulation/qemu/bochs.c) — настоящий драйвер видеокарты QEMU, устроенный так же, как наш
