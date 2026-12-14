# Решение урока 2

Не сравнивай хеш своего ROM с выдуманным эталоном. Зафиксируй результат своей сборки.

```bash
test -s build/coreboot.rom
git rev-parse HEAD
sha256sum build/coreboot.rom
make savedefconfig
build/cbfstool build/coreboot.rom print > cbfs.txt
qemu-system-x86_64 -machine pc -m 256M \
  -bios build/coreboot.rom -serial file:boot.log -net none
```

После появления coreinfo закрой эмулятор. Проверь:

```bash
test -s boot.log
grep -inE 'bootblock|romstage|postcar|ramstage|payload' boot.log || true
tail -c 16 build/coreboot.rom | od -An -tx1
```

Не обязательно найти все названия стадий: это зависит от уровня логирования и платформы. Проверь полный лог, если фильтр не дал ожидаемых совпадений.

## Ответы

1. Coreinfo.elf — исполняемый payload, а coreboot.rom — полный образ прошивки, включающий аппаратную инициализацию и payload.
2. Kconfig определяет варианты конфигурации и зависимости параметров.
3. QEMU и ASUS используют разные аппаратные платформы и требуют разной инициализации.
4. -bios.
5. Coreinfo предназначен для диагностики, а не загрузки ОС.
