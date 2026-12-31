# Урок 3. Читаем загрузку и вносим первую правку

**Цель:** увидеть первую инструкцию вживую, научиться по логу находить место, где загрузка остановилась, и добавить в coreboot собственный код.

В первом уроке мы вычислили reset vector на бумаге, во втором собрали ROM. Теперь соединим одно с другим: остановим процессор в момент сброса, пройдём за ним до C-кода, а потом нарочно всё сломаем.

!!! warning "Работаем только в эмуляторе"
    Сломанные образы из этого урока предназначены только для QEMU. Команд записи во Flash здесь нет, и добавлять их не нужно.

## 1. Подготовка

Понадобятся дерево coreboot 26.09 и рабочая сборка с coreinfo из [урока 2](02-build-and-run.md), а ещё GDB.

=== "Arch Linux"

    ```bash
    sudo pacman -S --needed gdb
    ```

=== "Debian/Ubuntu"

    ```bash
    sudo apt-get install gdb
    ```

Сохрани исправный образ: с ним будем сравнивать всё остальное.

```bash
cd ~/firmware-labs/coreboot
cp build/coreboot.rom good.rom
```

Запускать QEMU придётся много раз, поэтому заведём короткую функцию. Она работает без окна, пишет UART в файл и сама останавливает эмулятор через шесть секунд:

```bash
boot() {
  timeout 6 qemu-system-i386 -machine pc -m 256M \
    -bios "$1" -display none -serial "file:$2" -net none
  sed -i 's/\x1b\[[0-9;]*m//g' "$2"
}

boot good.rom good.log
```

Последняя строка функции убирает из лога коды цвета. В терминале они раскрашивают сообщения, а в файле только мешают.

Здесь `qemu-system-i386`, а не `qemu-system-x86_64`: прошивка у нас 32-битная, и GDB с таким вариантом работает без капризов.

## 2. Процессор на стоп-кадре

Ключ `-S` просит QEMU не запускать процессор, а `-s` открывает порт 1234 для GDB. В первом терминале:

```bash
qemu-system-i386 -machine pc -m 256M -bios good.rom \
  -display none -serial stdio -net none -S -s
```

В логе пусто: не выполнено ещё ни одной инструкции. Во втором терминале:

```bash
gdb build/cbfs/fallback/bootblock.debug
```

```text
(gdb) target remote :1234
(gdb) info registers eip cs
eip            0xfff0              0xfff0
cs             0xf000              61440
(gdb) x/16xb 0xfffffff0
0xfffffff0 <_start>:	0xe9	0x0d	0xf4	0x00	0x00	0x00	0x00	0x00
0xfffffff8:	0x00	0x00	0x00	0x00	0x2c	0x10	0xc0	0xff
```

Вот они, числа из первого урока: CS = 0xF000, EIP = 0xFFF0. А по адресу 0xFFFFFFF0 лежат те самые 16 байтов, которые ты смотрел командой `tail` в конце файла ROM. Flash и адресное пространство сошлись.

### Разбираем первую инструкцию руками

`E9` — это ближний переход. За ним идут два байта смещения, младший первым: `0D F4` → 0xF40D. Смещение отсчитывается от **следующей** инструкции, а вся команда занимает три байта:

```text
0xFFF0 + 3 + 0xF40D = 0x1F400
```

IP сейчас 16-битный, старший разряд отбрасывается, остаётся 0xF400. Скрытая база CS прежняя:

```text
0xFFFF0000 + 0xF400 = 0xFFFFF400
```

Проверим дизассемблером. Он должен знать, что код 16-битный:

```bash
objdump -d -M i8086 --start-address=0xfffffff0 --stop-address=0xfffffff3 \
  build/cbfs/fallback/bootblock.debug
```

```text
fffffff0:	e9 0d f4             	jmp    fffff400 <_start16bit>
```

Сошлось. Дизассемблеру самого GDB на этом участке не верь: он может разобрать 16-битный код как 32-битный и показать чепуху.

??? question "А что за четыре байта в самом конце?"
    `2C 10 C0 FF` — это адрес 0xFFC0102C, записанный младшим байтом вперёд. По последним четырём байтам образа программы находят заголовок CBFS. Переведи адрес в смещение внутри файла по формуле из первого урока и посмотри, что там лежит: `od -A x -t x1z -j 0x102c -N 16 good.rom`.

### До первой функции на C

`_start16bit` находится в файле `src/cpu/x86/entry16.S`. Он переводит процессор в защищённый режим. Дальше 32-битный код готовит место под стек, и только потом вызывается C. Поставим точку останова на первой функции общего C-кода:

```text
(gdb) hbreak bootblock_main_with_basetime
(gdb) continue
Breakpoint 1, bootblock_main_with_basetime (...) at src/lib/bootblock.c:73
(gdb) info registers eip esp cs
eip            0xffffd403          0xffffd403 <bootblock_main_with_basetime>
esp            0x13fec             0x13fec
cs             0x8                 8
```

Нужна именно `hbreak`, аппаратная точка: код лежит в ROM, и вписать туда программную точку останова нельзя.

Посмотри на два адреса. EIP по-прежнему у верхней границы 4 ГиБ, код исполняется прямо из Flash. А ESP уже указывает на обычную память, около 0x14000. На этой плате там область `DCACHE_RAM_BASE` = 0x10000. На настоящем железе на её месте работал бы Cache-as-RAM, а QEMU просто даёт готовую память.

Выйди из GDB командой `quit`, а QEMU останови через Ctrl+C.

## 3. Лог по стадиям

```bash
grep -n 'starting (' good.log
```

```text
3:[NOTE ]  coreboot-26.09 ... x86_32 bootblock starting (log level: 7)...
15:[NOTE ]  coreboot-26.09 ... x86_32 romstage starting (log level: 7)...
33:[NOTE ]  coreboot-26.09 ... x86_32 postcar starting (log level: 7)...
43:[NOTE ]  coreboot-26.09 ... x86_32 ramstage starting (log level: 7)...
```

Каждая стадия представляется сама. Перед этим предыдущая находит её в CBFS:

```text
[INFO ]  CBFS: Found 'fallback/romstage' @0x80 size 0x4bf0 ...
```

Теперь сравни, **куда** стадии попадают:

| Стадия | Откуда исполняется | Как это видно |
| --- | --- | --- |
| bootblock | прямо из Flash | EIP около 0xFFFFxxxx |
| romstage | прямо из Flash | сообщения о загрузке в память нет |
| postcar | из DRAM | `Loading module at 0x0ffd1000` |
| ramstage | из DRAM | `Loading module at 0x0fea6000` |
| payload | из DRAM | `Loading Segment: addr: 0x00100000` |

256 МиБ — это 0x10000000, так что postcar и ramstage разместились у самой верхней границы памяти. Romstage так не может: пока он работает, DRAM ещё не считается готовой. Вот зачем нужны отдельные стадии.

Метка в квадратных скобках — важность сообщения. И вот ловушка для новичка:

```text
[ERROR]  No more variable MTRRs: 0
```

Страшно? Загрузка спокойно пошла дальше. В QEMU это безвредно: у процессора, который QEMU изображает по умолчанию, регистров MTRR для настройки кеша нет вообще, об этом и говорит ноль в конце. Поэтому ищи не первое слово ERROR, а **последнюю строку** перед остановкой.

## 4. Ломаем нарочно

Лучший способ научиться читать аварийный лог — устроить аварию самому. Удалим из копии образа ramstage:

```bash
cp good.rom no-ramstage.rom
build/cbfstool no-ramstage.rom remove -n fallback/ramstage
boot no-ramstage.rom no-ramstage.log
tail -n 3 no-ramstage.log
```

```text
[INFO ]  Booting from COREBOOT region
[WARN ]  CBFS: 'fallback/ramstage' not found.
[EMERG]  Ramstage was not loaded!
```

Лог сам назвал виновника. Но обрати внимание, **кто** это сказал: последней представилась стадия postcar. О пропаже всегда сообщает не тот, кто пропал, а тот, кто его искал.

На настоящей плате так выглядит, например, повреждённый или обрезанный образ. Экран чёрный, а в последовательном порту — точный ответ. Поэтому UART подключают раньше, чем начинают что-то менять.

## 5. Своя строка в romstage

Открой файл платы:

```bash
nvim src/mainboard/emulation/qemu-i440fx/romstage.c
```

Добавь заголовок и одну строку:

```c
#include <arch/romstage.h>
#include <cbmem.h>
#include <console/console.h>

void mainboard_romstage_entry(void)
{
	printk(BIOS_INFO, "LAB: hello from romstage\n");

	cbmem_recovery(false);
}
```

`printk` в прошивке устроен почти как `printf`, только первым идёт уровень важности. Собери и запусти:

```bash
make -j"$(nproc)"
boot build/coreboot.rom lab.log
grep -n -E 'LAB|starting \(' lab.log
```

```text
15:[NOTE ]  coreboot-26.09-dirty ... romstage starting (log level: 7)...
16:[INFO ]  LAB: hello from romstage
```

Это твой код, и выполняется он до инициализации основной памяти. Заодно появилось слово `-dirty`: сборка видит, что дерево отличается от выпуска 26.09. Встретишь его в чужом логе — знай, что перед тобой не чистая версия.

## 6. Свой шаг в ramstage

В romstage мы просто дописали строчку в готовую функцию. Ramstage устроен интереснее: это цепочка состояний, и к любому можно подцепить свою функцию, не трогая чужой код. Список состояний лежит в `src/include/bootstate.h`, а те, на которые ушло время, видны в логе:

```bash
grep 'BS: BS_' good.log
```

Спросим у северного моста, кто он такой, как раз перед загрузкой payload. В `src/mainboard/emulation/qemu-i440fx/mainboard.c` добавь два заголовка к имеющимся:

```c
#include <bootstate.h>
#include <console/console.h>
```

А в конец файла — функцию:

```c
static void lab_report(void *unused)
{
	const struct device *dev = pcidev_on_root(0, 0);

	if (!dev) {
		printk(BIOS_ERR, "LAB: host bridge not found\n");
		return;
	}

	printk(BIOS_INFO, "LAB: host bridge %04x:%04x\n",
	       pci_read_config16(dev, PCI_VENDOR_ID),
	       pci_read_config16(dev, PCI_DEVICE_ID));
}

BOOT_STATE_INIT_ENTRY(BS_PAYLOAD_LOAD, BS_ON_ENTRY, lab_report, NULL);
```

Никто не вызывает `lab_report` явно. Макрос кладёт указатель на неё в особую секцию, компоновщик собирает такие указатели вместе, а ramstage проходит по списку. Похоже на `SYS_INIT` в Zephyr.

После сборки в логе появится:

```text
[INFO ]  LAB: host bridge 8086:1237
```

8086 — код Intel, 1237 — мост 440FX. То же число уже встречалось раньше, в строке `PCI: 00:00:00.0 [8086/1237] enabled`, только теперь его прочитал ты.

## 7. Зависание без единого слова

Удалённая стадия хотя бы жалуется. Хуже, когда код просто остановился. Изобразим: в `romstage.c` сразу после своего `printk` добавь

```c
	while (1)
		;
```

Собери и запусти. Лог обрывается на твоей строке, и ни одной ошибки:

```text
[NOTE ]  coreboot-26.09-dirty ... romstage starting (log level: 7)...
[INFO ]  LAB: hello from romstage
```

Из лога ясно, что беда **после** этой строки, но где? Спросим у процессора. Запусти QEMU с монитором вместо последовательного порта:

```bash
qemu-system-i386 -machine pc -m 256M -bios build/coreboot.rom \
  -display none -serial null -net none -monitor stdio
```

```text
(qemu) info registers
EIP=ffc04a7a EFL=00000006 ...
```

У тебя адрес может быть другим, поэтому важен способ. Адрес лежит в области Flash, значит, это bootblock или romstage. Узнаем, куда отображён romstage:

```bash
build/cbfstool build/coreboot.rom print -v | grep -A1 fallback/romstage
```

```text
fallback/romstage              0x80       stage           18128 none
    entry: 0xffc01111, load: 0xffc010e0, memlen: 18128
```

Начало 0xFFC010E0, длина 18128 байтов. EIP попадает внутрь: завис именно romstage. Осталось найти функцию. В файле с символами romstage начинается с другого адреса, 0x02000000: на место его переносят при сборке образа. Пересчитаем:

```text
0xFFC04A7A - 0xFFC010E0 = 0x399A        смещение от начала romstage
0x02000000 + 0x399A     = 0x0200399A    адрес в файле с символами
```

```bash
grep mainboard_romstage_entry build/cbfs/fallback/romstage.map
```

```text
02003986 T mainboard_romstage_entry
```

0x0200399A чуть дальше начала функции. Попался! То же самое скажет `addr2line`:

```bash
addr2line -f -e build/cbfs/fallback/romstage.debug 0x0200399a
```

Номеру строки верь с осторожностью: после оптимизации он бывает на пару строк мимо. У меня вместо `while` показана соседняя строка с `printk`.

На плате без QEMU адрес пришлось бы добывать отладчиком или по POST-кодам, но расчёт был бы тот же.

Когда закончишь, верни исходники в прежнее состояние. Команда выбросит правки в этой папке, поэтому сначала сохрани их, если они нужны:

```bash
git diff src/mainboard/emulation/qemu-i440fx > lab3.patch
git checkout src/mainboard/emulation/qemu-i440fx
make -j"$(nproc)"
```

Последняя команда не лишняя: `git checkout` возвращает только исходники, а в `build/coreboot.rom` до пересборки лежит зависший образ.

## Лабораторная 3

1. Останови процессор на сбросе и вычисли цель первого перехода по байтам **своей** сборки. Проверь себя через `objdump`.
2. Составь таблицу: стадия, номер строки в логе, адрес, по которому она исполняется.
3. Сделай четыре испорченных образа: без romstage, postcar, ramstage и payload. Для каждого запиши, какая стадия представилась последней и каким сообщением всё закончилось.
4. Добавь `lab_report` и повесь её на другое состояние, например `BS_DEV_ENUMERATE`. Попробуй `BS_ON_ENTRY` и `BS_ON_EXIT`. Объясни разницу по логу.
5. Устрой зависание в `mainboard_romstage_entry` и найди его по EIP, не подглядывая в исходник.

### Дополнительное задание

Попроси кого-нибудь испортить образ или исходник, не говоря, что именно он сделал. Найди причину только по логу и EIP.

!!! success "Критерии приёмки"
    - Цель первого перехода вычислена вручную и совпала с дизассемблером.
    - По логу любого из четырёх образов ты за минуту называешь пропавшую стадию.
    - В логе есть твои сообщения из romstage и из ramstage.
    - Место зависания найдено по адресу.
    - Исходники возвращены в исходное состояние, правка сохранена в `lab3.patch`.

### Проверь себя

1. Почему для кода в ROM нужна `hbreak`, а не `break`?
2. Почему romstage исполняется из Flash, а ramstage — из DRAM?
3. Ramstage пропал. Какая стадия об этом сообщит и почему?
4. Всегда ли строка с меткой ERROR объясняет, почему загрузка остановилась?
5. Чем удобен `BOOT_STATE_INIT_ENTRY` по сравнению с правкой чужой функции?

[Решение лабораторной](../solutions/03-boot-log-and-first-change.md) · [Следующий урок](04-devices-and-devicetree.md) · [К началу курса](../index.md)

## Источники

- Исходники coreboot 26.09: [entry16.S](https://github.com/coreboot/coreboot/blob/26.09/src/cpu/x86/entry16.S), [bootblock.c](https://github.com/coreboot/coreboot/blob/26.09/src/lib/bootblock.c), [bootstate.h](https://github.com/coreboot/coreboot/blob/26.09/src/include/bootstate.h)
- [coreboot architecture](https://doc.coreboot.org/getting_started/architecture.html)
- [QEMU: GDB usage](https://www.qemu.org/docs/master/system/gdb.html)
