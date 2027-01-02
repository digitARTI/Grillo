#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
# Builds liblouis.dylib for Apple silicon and Intel, from the official archive (see README.md), with Xcode's tools:
#   build_mac.sh <full path of liblouis-3.40.0.tar.gz> <full path of an empty folder> <full path of the dylib to write>
set -e
A="-arch arm64 -arch x86_64 -mmacosx-version-min=11.0"
tar -xzf "$1" -C "$2"; cd "$2/liblouis-3.40.0"
./configure --enable-ucs4 --without-yaml --disable-static --disable-dependency-tracking --prefix=/usr/local CFLAGS="$A -O2" LDFLAGS="$A" > ../log.txt 2>&1
make -j8 -C gnulib >> ../log.txt 2>&1; make -j8 -C liblouis >> ../log.txt 2>&1
cp liblouis/.libs/liblouis.20.dylib "$3"; strip -x "$3"; install_name_tool -id @rpath/liblouis.dylib "$3" 2>/dev/null; codesign --force --sign - "$3"
