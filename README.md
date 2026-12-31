# Coreboot University

**[Открыть онлайн-учебник →](https://megannnn98-academy.github.io/project-coreboot-university/)**

Русскоязычный практический курс разработки системных прошивок x86.

Уроки используют coreboot 26.09 и QEMU i440FX. Реальное оборудование не требуется. Это не перевод курса TianoCore: лабораторная работа №2 самостоятельно адаптирована по учебному сценарию Platform Build Lab (EDK II / OVMF).

## Локальный запуск учебника

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
mkdocs serve
```

Открой http://127.0.0.1:8000. Для статической сборки: `mkdocs build --strict`.

## Уроки

1. [От подачи питания до первой инструкции](docs/lessons/01-reset-vector.md).
2. [Собираем и запускаем coreboot](docs/lessons/02-build-and-run.md).
3. [Читаем загрузку и вносим первую правку](docs/lessons/03-boot-log-and-first-change.md).
4. [Устройства, PCI и devicetree](docs/lessons/04-devices-and-devicetree.md).
5. [Пишем собственный payload](docs/lessons/05-custom-payload.md).
6. [Что прошивка рассказывает ОС: ACPI и SMBIOS](docs/lessons/06-acpi-and-smbios.md).
7. [Грузим настоящий Linux](docs/lessons/07-booting-linux.md).

Решения вынесены отдельно. Исходники сторонних проектов загружаются из их официальных репозиториев и не перепубликуются в этом проекте.

## Проверка

Образ coreboot 26.09 с coreinfo собран и запущен в QEMU 8.2.2: coreinfo появляется на экране, вывод в уроках 3–7 взят из запусков этой сборки. В уроке 7 использованы SeaBIOS 1.17.0 и ядро Ubuntu 6.17; с ядром Arch загрузка не проверялась. Собирали компилятором GCC 14.2 из Ubuntu (`CONFIG_ANY_TOOLCHAIN`), а не цепочкой coreboot, поэтому команда `make crossgcc-i386` из урока 2 и меню `menuconfig` не проверялись. Адреса и размеры в твоей сборке могут отличаться. Платформа упражнения — эмулятор, не ASUS M5A78L-M LX3.

Всё это запускалось на компьютере с ARM64, где QEMU изображает x86. Отладка из урока 3 там шла через `gdb-multiarch`; на обычном x86-компьютере с `gdb` она не проверялась.
