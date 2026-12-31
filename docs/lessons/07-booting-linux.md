# Урок 7. Грузим настоящий Linux

**Цель:** пройти весь путь от сброса процессора до командной строки Linux, разобраться, почему загрузка зависает, и увидеть свою прошивку глазами ядра.

Шесть уроков мы строили сцену, а актёры так и не вышли. Пора. Заодно узнаем, читает ли кто-нибудь таблицы, над которыми мы корпели.

!!! warning "Работаем только в эмуляторе"
    Образ диска и прошивка из этого урока — для QEMU. Не записывай их на флешку и тем более в микросхему BIOS.

## 1. Кто кого запускает

Ядро дистрибутива занимает около 16 МиБ, а вся наша микросхема — 4 МиБ. Значит, Linux придётся читать с диска. Coreboot этого не умеет и уметь не хочет: диски, меню и загрузчики — забота payload.

```mermaid
flowchart LR
    C["coreboot: память, PCI, таблицы"] --> S["SeaBIOS: диски и прерывания BIOS"]
    S --> G["GRUB: меню и файлы"]
    G --> L["Linux"]
    L --> I["init: наша программа"]
```

**SeaBIOS** изображает старый добрый BIOS. Он находит диск, читает с него загрузочный код по адресу 0x7C00 и прыгает туда. На жёстком диске это самый первый сектор, а на CD, с которого грузимся мы, SeaBIOS сначала ищет запись El Torito, где указано, что именно загружать. А ещё отвечает на вызовы вроде `int 13h`, которыми GRUB читает файлы. GRUB и не подозревает, что под ним coreboot.

Каждый в этой цепочке умеет ровно столько, чтобы запустить следующего.

## 2. Собираем SeaBIOS

Берём ту же версию, которую coreboot 26.09 ставит сам. Папку кладём рядом с coreboot, а не внутрь:

```bash
cd ~/firmware-labs
git clone --branch rel-1.17.0 --depth 1 https://github.com/coreboot/seabios
cd seabios
cat > .config <<'END'
CONFIG_COREBOOT=y
CONFIG_DEBUG_SERIAL=y
END
CROSS="$PWD/../coreboot/util/crossgcc/xgcc/bin/i386-elf-"
make olddefconfig CROSS_PREFIX="$CROSS"
make CROSS_PREFIX="$CROSS"
cp out/bios.bin.elf ../seabios-irq.elf
```

`CONFIG_COREBOOT` говорит, что запускать нас будет coreboot, а `CONFIG_DEBUG_SERIAL` включает лог в последовательный порт. Зачем в имени файла `irq`, узнаешь через десять минут.

## 3. Собираем диск

Нужны три файла: ядро, маленькая файловая система для него и настройки GRUB. Ядро возьмём из своей системы, собирать его незачем.

Понадобятся статический `busybox`, `grub-mkrescue`, `xorriso`, `mtools` и `cpio`. В Arch это пакеты `busybox`, `grub`, `libisoburn`, `mtools`, `cpio`; в Debian и Ubuntu — `busybox-static`, `grub-common`, `grub-pc-bin`, `xorriso`, `mtools`, `cpio`.

```bash
mkdir -p ../lab7/initrd/bin ../lab7/iso/boot/grub
cd ../lab7
cp /boot/vmlinuz-linux iso/boot/vmlinuz
cp "$(command -v busybox)" initrd/bin/busybox
```

В Ubuntu ядро называется иначе, и читать его может только root. Простая копия унаследует этот запрет, и диск не соберётся, поэтому вместо первого `cp` нужна такая команда:

```bash
sudo install -m 644 "/boot/vmlinuz-$(uname -r)" iso/boot/vmlinuz
```

Первая программа, которую запустит ядро, — `initrd/init`. Обычно на этом месте systemd, а у нас несколько строк:

```bash
cat > initrd/init <<'END'
#!/bin/busybox sh
/bin/busybox --install -s /bin
mkdir -p /proc /sys /dev
mount -t proc proc /proc
mount -t sysfs sys /sys
mount -t devtmpfs dev /dev
echo "LAB: Linux $(uname -r) is up"
exec sh
END
chmod +x initrd/init
(cd initrd && find . | cpio -o -H newc | gzip) > iso/boot/initrd.gz
```

`exec` здесь важен: оболочка занимает место `init`. Если процесс номер один завершится, ядро упадёт в панику, и это не шутка, а `Kernel panic - not syncing: Attempted to kill init!`.

Осталось меню:

```bash
cat > iso/boot/grub/grub.cfg <<'END'
serial --unit=0 --speed=115200
terminal_input serial console
terminal_output serial console
set timeout=3
menuentry "Coreboot University" {
	linux /boot/vmlinuz console=ttyS0,115200
	initrd /boot/initrd.gz
}
END
grub-mkrescue -d /usr/lib/grub/i386-pc -o lab7.iso iso
```

Последовательный порт настроен дважды: для GRUB и для ядра. Это разные программы, и настройки друг друга они не знают.

## 4. Запускаем… и зависаем

Образ coreboot нужен собранный из чистых исходников. Если после урока 6 ты их ещё не вернул и не пересобрал, сделай это сейчас: иначе в разделе 7 не будет предупреждения, которое мы ищем, а версия окажется с хвостом `-dirty`.

```bash
cd ../coreboot
cp build/coreboot.rom lab7.rom
build/cbfstool lab7.rom remove -n fallback/payload
build/cbfstool lab7.rom add-payload -n fallback/payload \
  -f ../seabios-irq.elf -c lzma

linux() {
  qemu-system-x86_64 -machine pc -m 512M -bios "$1" \
    -cdrom ../lab7/lab7.iso -net none -nographic "${@:2}"
}
linux lab7.rom
```

Эмулятор теперь `x86_64`: ядро дистрибутива 64-битное. Выйти из QEMU — `Ctrl+A`, затем `X`.

```text
SeaBIOS (version rel-1.17.0-0-gb52ca86)
...
Press ESC for boot menu.

```

И тишина. Меню должно подождать пару секунд и уступить место загрузке, но не уступает никогда. Ошибки нет, просто всё замерло.

## 5. Расследование: кто украл время

Спросим у QEMU, чем занят процессор. Последовательный порт отключаем, вместо него включаем монитор:

```bash
qemu-system-x86_64 -machine pc -m 512M -bios lab7.rom \
  -net none -display none -serial null -monitor stdio
```

Подожди секунд десять и введи `info registers`, `info pic` и `info lapic`. Самое важное из ответов:

```text
EIP=0000b960 ... HLT=1
pic0: irr=11 imr=b8 isr=00 ...
LVT0     0x00010700 active-hi edge  masked   ExtINT (vec 0)
  pin 0  0x0000000000000700 dest=0 vec=0   active-hi edge         extINT physical
```

Читаем как детектив:

1. **`HLT=1`** — процессор спит и ждёт прерывания. SeaBIOS решил вздремнуть, пока идёт отсчёт.
2. **`irr=11`** — запрос от таймера есть. В этом числе бит 0 — как раз IRQ0. Старый контроллер **PIC** поднял руку и ждёт, когда его спросят.
3. **`masked`** у LVT0 — а вот и перерезанный провод.

От PIC до процессора сигнал может идти двумя дорогами:

```mermaid
flowchart LR
    T["Таймер"] --> P["PIC"]
    P --> L["LAPIC, вход LINT0"]
    P -.-> A["IOAPIC, вход 0"]
    A -.-> L2["LAPIC"]
    L --> C["Процессор"]
    L2 -.-> C
```

Coreboot 26.09 выбирает вторую, через IOAPIC, а вход LINT0 закрывает. Об этом есть строка в логе:

```text
IOAPIC: Enabling virtual-wire ExtINT on fec00000, BSP LAPIC = 0x00
```

Но на этой машине в QEMU сигнал PIC через IOAPIC до процессора не доходит. Рабочую дорогу закрыли, открыли нерабочую. Таймер звонит, трубку никто не берёт.

Почему же coreinfo и наши payload работали? Они прерываниями не пользуются: libpayload опрашивает часы сам.

## 6. Обходной путь

Раз прерывания не доходят, попросим SeaBIOS обойтись без них. Для таких плат у него есть настройка:

```bash
cd ../seabios
cat > .config <<'END'
CONFIG_COREBOOT=y
CONFIG_DEBUG_SERIAL=y
# CONFIG_HARDWARE_IRQ is not set
END
make olddefconfig CROSS_PREFIX="$CROSS"
make CROSS_PREFIX="$CROSS"
cp out/bios.bin.elf ../seabios-noirq.elf
cd ../coreboot
build/cbfstool lab7.rom remove -n fallback/payload
build/cbfstool lab7.rom add-payload -n fallback/payload \
  -f ../seabios-noirq.elf -c lzma
linux lab7.rom
```

Строка с решёткой — не комментарий. В формате Kconfig именно так записывают «выключено». Если собираешь SeaBIOS через `menuconfig` самого coreboot, тот же пункт называется Hardware Interrupts.

```text
Press ESC for boot menu.
...
Booting from DVD/CD...
Booting from 0000:7c00
GNU GRUB  version 2.12
...
[    0.000000] DMI: QEMU Standard PC (i440FX + PIIX, 1996), BIOS 26.09 09/24/2026
...
LAB: Linux 6.17.0-42-generic is up
~ #
```

Работает! Без ускорения KVM загрузка заняла у нас примерно полминуты, это нормально. Решётка внизу — командная строка Linux, который запустила твоя прошивка.

Linux этой беды не замечает: он настраивает прерывания заново, по-своему.

## 7. Прошивка глазами ядра

Теперь проверим, дошло ли до ОС то, что мы делали раньше.

**Наклейка из [урока 6](06-acpi-and-smbios.md):**

```bash
cat /sys/class/dmi/id/bios_vendor /sys/class/dmi/id/bios_version
```

```text
coreboot
26.09
```

**Карта памяти из [урока 5](05-custom-payload.md):**

```bash
dmesg | grep BIOS-e820
```

```text
BIOS-e820: [mem 0x0000000000000000-0x000000000009fbff] usable
BIOS-e820: [mem 0x000000000009fc00-0x000000000009ffff] reserved
BIOS-e820: [mem 0x00000000000f0000-0x00000000000fffff] reserved
BIOS-e820: [mem 0x0000000000100000-0x000000001fe6ffff] usable
BIOS-e820: [mem 0x000000001fe70000-0x000000001fffffff] reserved
...
```

Память у верхней границы, куда coreboot положил таблицы, помечена `reserved`. Ядро её не тронет.

**Адреса из [урока 4](04-devices-and-devicetree.md).** Запусти `linux lab7.rom -device edu`:

```bash
cat /sys/bus/pci/devices/0000:00:03.0/device
head -1 /sys/bus/pci/devices/0000:00:03.0/resource
```

```text
0x11e8
0x00000000fcf00000 0x00000000fcffffff 0x0000000000040200
```

Адрес раздал coreboot, а Linux согласился и оставил как есть.

**Ошибка из урока 6:**

```bash
dmesg | grep -i 'checksum in'
```

```text
ACPI BIOS Warning (bug): Incorrect checksum in table [SSDT] - 0x88, should be 0xFFFFFF9E
```

Узнаёшь? Это та самая сумма, посчитанная слишком рано. Ядро нашло её независимо от нас и вежливо назвало багом BIOS. Теперь ты знаешь, в какой строке он живёт.

## 8. Своё устройство в Linux

В уроке 6 мы добавили `LAB0` в DSDT, но с готовыми таблицами QEMU наш DSDT в память не попадает. А с `acpi=off` SeaBIOS останавливается на поиске дисков: вместе с таблицами QEMU убирает устройство 00:01.3, где живёт таймер PM, а SeaBIOS меряет время именно по нему и ждёт вечно. Опять украли время, только другое.

Зато SSDT в любом случае пишет coreboot. Значит, опишем устройство на C, а байт-код за нас составит библиотека **acpigen**. В `src/mainboard/emulation/qemu-i440fx/mainboard.c` добавь заголовки:

```c
#include <acpi/acpi.h>
#include <acpi/acpigen.h>
```

Перед `nb_operations` — функцию:

```c
static void lab_fill_ssdt(const struct device *dev)
{
	acpigen_write_scope("\\_SB");
	acpigen_write_device("LAB0");
	acpigen_write_name_string("_HID", "LAB0001");
	acpigen_write_name_string("_DDN", "Coreboot University lab");
	acpigen_write_STA(ACPI_STATUS_DEVICE_ALL_ON);
	acpigen_write_device_end();
	acpigen_write_scope_end();
}
```

И строку в саму `nb_operations`:

```c
	.acpi_fill_ssdt   = lab_fill_ssdt,
```

Сравни с текстом на ASL из прошлого урока: слова те же. Только таблица теперь рождается при загрузке, и в неё можно записать то, что выяснилось лишь на ходу.

Заодно верни исправление суммы из урока 6. Пересобери coreboot, вставь `seabios-noirq.elf`, загрузи Linux:

```bash
cat /sys/bus/acpi/devices/LAB0001:00/path
cat /sys/bus/acpi/devices/LAB0001:00/status
dmesg | grep -i 'checksum in'
```

```text
\_SB_.LAB0
15
```

Ядро прочитало таблицу, узнало состояние из `_STA` и получило 15, то есть 0x0F. А предупреждение пропало: последняя команда молчит.

## Лабораторная 7

1. Собери оба варианта SeaBIOS и добейся сначала зависания, потом загрузки.
2. В зависшей машине найди доказательство, что таймер работает, а прерывание не доходит.
3. Из Linux найди версию прошивки, карту памяти и адрес устройства `edu`.
4. Запусти машину с `-smbios type=1,manufacturer=ACME,product=Rocket` и прочитай `/sys/class/dmi/id/product_name`.
5. Добавь `LAB0` через acpigen, почини сумму и покажи и то и другое из Linux.
6. Замени в `init` последнюю строку на `echo bye`, пересобери диск и посмотри, что скажет ядро.

### Дополнительное задание

Докажи причину зависания с другой стороны: почини не SeaBIOS, а coreboot. В `src/arch/x86/ioapic.c`, в функции `route_i8259_irq0`, закрой вход 0 у IOAPIC и открой LINT0. После этого должен загрузиться и `seabios-irq.elf`.

!!! success "Критерии приёмки"
    - Ты можешь назвать, кто передаёт управление кому от reset vector до `init`.
    - По `info pic` и `info lapic` ты объясняешь, где потерялось прерывание.
    - Linux показывает `coreboot` в поле изготовителя BIOS.
    - `LAB0001:00` видно в `/sys`, предупреждения о сумме нет.
    - Правки сохранены, исходники coreboot возвращены в исходное состояние.

```bash
git diff src > lab7.patch
git checkout src
make -j"$(nproc)"
```

### Проверь себя

1. Почему Linux не положили прямо в образ прошивки?
2. Чем занимается SeaBIOS, если память и PCI уже настроил coreboot?
3. Почему coreinfo работал, а SeaBIOS завис?
4. Почему Linux не страдает от закрытого LINT0?
5. Зачем писать SSDT при загрузке, если DSDT можно собрать заранее?

[Решение лабораторной](../solutions/07-booting-linux.md) · [К началу курса](../index.md)

## Источники

- [Документация SeaBIOS](https://www.seabios.org/SeaBIOS)
- [Руководство GRUB](https://www.gnu.org/software/grub/manual/grub/grub.html)
- [initramfs в документации ядра](https://docs.kernel.org/filesystems/ramfs-rootfs-initramfs.html)
- Исходники coreboot 26.09: [ioapic.c](https://github.com/coreboot/coreboot/blob/26.09/src/arch/x86/ioapic.c), [lapic.c](https://github.com/coreboot/coreboot/blob/26.09/src/cpu/x86/lapic/lapic.c), [Kconfig для SeaBIOS](https://github.com/coreboot/coreboot/blob/26.09/payloads/external/SeaBIOS/Kconfig)
