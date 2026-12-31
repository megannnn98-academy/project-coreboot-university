# Урок 2. Собираем и запускаем coreboot

**Цель:** получить собственный ROM для QEMU, проверить загрузку и изучить содержимое бинарной прошивки.

**Методическая основа:** [TianoCore Platform Build Lab — OVMF Linux](https://github.com/tianocore-training/Platform_Build_Linux_Ovmf_Lab). Оригинал обучает сборке EDK II и запуску OVMF в QEMU. Здесь учебный сценарий перенесён на coreboot: другая система сборки, другой образ и другой payload. Команды написаны для coreboot.

!!! warning "Работаем только в эмуляторе"
    Файл coreboot.rom, созданный для QEMU i440FX, нельзя прошивать в физическую материнскую плату. В этой лабораторной не используется flashrom.

## 1. Что мы будем собирать

Вместо привычной схемы CMake + Ninja в coreboot используются Make и Kconfig. На выходе получаем образ ROM, а не программу для запуска в пользовательском Linux.

```mermaid
flowchart LR
    S["Исходники C и ASM"] --> M["Make + Kconfig"]
    T["Cross-toolchain"] --> M
    C[".config"] --> M
    M --> R["build/coreboot.rom"]
    P["Payload coreinfo.elf"] --> R
    R --> Q["QEMU i440FX"]
    Q --> L["UART log и экран coreinfo"]
```

Coreinfo — диагностический payload. Он показывает сведения о системе и содержимом CBFS, но не предназначен для загрузки Linux.

## 2. Установить инструменты

На Arch Linux:

```bash
sudo pacman -S --needed base-devel curl git gcc-ada ncurses zlib \
  openssl pkgconf python qemu-desktop
```

На Debian/Ubuntu:

```bash
sudo apt-get install bison build-essential curl flex git gnat \
  libncurses-dev libssl-dev zlib1g-dev pkgconf python-is-python3 \
  qemu-system-x86
```

Проверь инструменты:

```bash
git --version
make --version
gcc --version
qemu-system-x86_64 --version
```

## 3. Получить исходники

Если ты уже выполнил первый урок, переходи в его каталог coreboot.

```bash
mkdir -p ~/firmware-labs
cd ~/firmware-labs
git clone --branch 26.09 --single-branch https://review.coreboot.org/coreboot
cd coreboot
```

```bash
git describe --tags --always
git rev-parse HEAD
```

Запиши хеш коммита. Он позволяет установить, какие исходники использовались в лабораторной. Для последующих этапов можно сохранить конфигурацию вместе с этим хешем.

## 4. Собрать cross-toolchain

```bash
make crossgcc-i386 CPUS="$(nproc)"
```

Этот инструмент строит GCC и сопутствующие инструменты специально для прошивки, независимо от версии GCC хостовой системы. Если на ПК мало оперативной памяти, можно уменьшить CPUS до 2 или 4.

### Почему i386, если компьютер 64-битный?

Coreboot использует собственную x86-цепочку инструментов и на 64-битных x86-платформах. Процессор стартует не в long mode, а прошивка сама настраивает требуемую среду.

Дополнительные параметры можно посмотреть командой:

```bash
make help_toolchain
```

## 5. Собрать диагностический payload

```bash
make -C payloads/coreinfo olddefconfig
make -C payloads/coreinfo
test -s payloads/coreinfo/build/coreinfo.elf
```

ELF — ещё не BIOS ROM. Это отдельно скомпонованная исполняемая программа, которую coreboot загрузит в конце аппаратной инициализации.

## 6. Настроить coreboot

```bash
make menuconfig
```

В меню выбери:

| Раздел | Значение |
| --- | --- |
| Mainboard vendor | Emulation |
| Mainboard model | QEMU x86 i440fx/piix4 |
| Payload to add | An ELF executable payload |
| Payload path and filename | payloads/coreinfo/build/coreinfo.elf |

Сохрани конфигурацию при выходе. Если в каталоге уже была конфигурация для другого железа, сначала сохрани нужную конфигурацию отдельно и выполни `make distclean` перед настройкой новой платы. После этого при необходимости заново собери coreinfo.

```bash
make savedefconfig
cat defconfig
```

Файл defconfig содержит отличия от выбранных значений по умолчанию. Полный набор активных параметров можно изучить в .config.

## 7. Собрать ROM

```bash
make -j"$(nproc)"
test -s build/coreboot.rom
ls -lh build/coreboot.rom
sha256sum build/coreboot.rom
```

Ожидаемый артефакт — build/coreboot.rom. Размер зависит от настроек.

!!! tip "Артефакт и воспроизводимость"
    Сохрани defconfig, хеш коммита и SHA-256 образа. Это сведения о конкретной сборке, а не гарантия побитовой идентичности на любых компьютерах.

## 8. Запустить QEMU

```bash
qemu-system-x86_64 \
  -machine pc \
  -m 256M \
  -bios build/coreboot.rom \
  -serial stdio \
  -net none
```

Ты указываешь QEMU собственную прошивку через -bios. В противном случае эмулятор обычно использует поставляемую с ним BIOS-прошивку.

Ожидаемый результат: в терминале появится последовательность сообщений coreboot, а в графическом окне — интерфейс coreinfo. Если сообщения отсутствуют, проверь настройки последовательной консоли в menuconfig.

На Linux можно записать вывод UART в файл, заменив `-serial stdio` на `-serial file:boot.log`. Закрой окно QEMU после проверки, чтобы закончить эксперимент.

## 9. Исследовать ROM

Coreboot File System, или CBFS, позволяет хранить компоненты прошивки внутри образа. После сборки найди утилиту cbfstool:

```bash
find build -type f -name cbfstool -executable
```

Обычно это build/cbfstool. Если путь отличается — используй найденный:

```bash
build/cbfstool build/coreboot.rom print
```

Найди payload и доступные загрузочные стадии. Их имена, адреса и способ хранения могут отличаться по конфигурации. FMAP описывает области флеш-памяти, тогда как CBFS содержит именованные компоненты.

Посмотри последние 16 байтов файла:

```bash
tail -c 16 build/coreboot.rom | od -An -tx1
```

В учебной модели i440FX это область reset vector при отображении образа у верхней границы 4 ГиБ. Само содержимое зависит от версии и компоновки. Не требуется получить конкретную hex-строку; задача — связать упражнение с первым уроком.

## Лабораторная 2. От исходников до запуска

1. Собери coreboot 26.09 под QEMU i440FX с coreinfo.
2. Сохрани defconfig и хеш ROM.
3. Запусти QEMU и проверь, что coreinfo появляется на экране.
4. Сохрани UART-лог в boot.log. Найди сообщения о стадиях, которые реально присутствуют.
5. Получи таблицу CBFS и отметь payload.
6. Покажи последние 16 байтов ROM, вычисли их смещение (урок 1) и объясни его.

### Дополнительное задание: сравнение payload

Сохрани конфигурацию и ROM coreinfo отдельно:

```bash
cp defconfig defconfig.coreinfo
cp build/coreboot.rom coreinfo.rom
```

В menuconfig выбери SeaBIOS как primary payload, пересобери прошивку и повтори запуск. В QEMU без подключённого загрузочного диска SeaBIOS может сообщить, что не нашёл загрузочное устройство. Это нормальный результат.

Сопоставь назначение двух payload: один показывает сведения о платформе, другой предоставляет среду для дальнейшей загрузки ОС.

!!! success "Критерии приёмки"
    - Сборка завершилась успешно.
    - Образ ROM существует и имеет ненулевой размер.
    - QEMU запускает именно этот образ.
    - Coreinfo виден на экране.
    - UART-лог и список компонентов CBFS сохранены.
    - Ни одной операции записи в физическую Flash не выполнялось.

### Проверь себя

1. Чем coreinfo.elf отличается от coreboot.rom?
2. Для чего нужен Kconfig?
3. Почему ROM для QEMU нельзя использовать на ASUS M5A78L-M LX3?
4. Какой параметр QEMU выбирает прошивку?
5. Почему coreinfo не запускает Linux?

[Решение лабораторной](../solutions/02-build-and-run.md) · [Следующий урок](03-boot-log-and-first-change.md)

## Источники

- [coreboot: Starting from scratch](https://doc.coreboot.org/tutorial/part1.html)
- [coreboot 26.09](https://github.com/coreboot/coreboot/tree/26.09)
- [TianoCore Platform Build Lab](https://github.com/tianocore-training/Platform_Build_Linux_Ovmf_Lab)
- [QEMU System Emulation documentation](https://www.qemu.org/docs/master/system/)
