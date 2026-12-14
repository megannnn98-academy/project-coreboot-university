#!/usr/bin/env python3
"""Compute reset vector file offset for top-of-4-GiB ROM mapping."""
import argparse

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("mib", type=int, help="ROM size in MiB")
args = parser.parse_args()
size = args.mib * 1024 * 1024
if not 16 <= size <= 2**32:
    parser.error("ROM size must be positive and no larger than 4 GiB")
base = 2**32 - size
offset = 0xFFFFFFF0 - base
print(f"base:   0x{base:08X}")
print(f"offset: 0x{offset:08X}")
