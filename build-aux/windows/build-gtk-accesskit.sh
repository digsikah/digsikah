#!/bin/bash
# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

# D-542: the GTK of MSYS2 is built without AccessKit, and without it Narrator, NVDA and the other
# screen readers of Windows see nothing of Souldigger (GTK only talks to UI Automation through
# AccessKit, since GTK 4.18). This builds the same GTK package of MSYS2 with -Daccesskit=enabled
# and installs it. When GTK is built with it, it is the backend that Windows uses on its own.
#
# Usage (MSYS2 shell): build-aux/windows/build-gtk-accesskit.sh <folder for the built package>
# If the folder already has a package for the current PKGBUILD (from the cache), it's only installed.

set -euo pipefail

OUT_DIR=$(realpath -m "${1:-gtk-accesskit}")
WORK_DIR=$(mktemp -d)
mkdir -p "$OUT_DIR"

# The MSYS2 of the workflow doesn't come with git (nor with the tools to build packages)
pacman --noconfirm -S --needed base-devel git

git clone --quiet --depth 1 --filter=blob:none --sparse https://github.com/msys2/MINGW-packages "$WORK_DIR/repo"
git -C "$WORK_DIR/repo" sparse-checkout set mingw-w64-gtk4
cd "$WORK_DIR/repo/mingw-w64-gtk4"

PKGVER=$(sed -n 's/^pkgver=//p' PKGBUILD)
PKGREL=$(sed -n 's/^pkgrel=//p' PKGBUILD)
PACKAGE=$(ls "$OUT_DIR"/${MINGW_PACKAGE_PREFIX}-gtk4-${PKGVER}-${PKGREL}*-any.pkg.tar.zst 2>/dev/null | head -n 1 || true)

if [ -z "$PACKAGE" ]; then
  # The two changes: the build option, and the library it needs
  sed -i 's/^\(\s*\)-Dwin32-backend=true \\$/&\n\1-Daccesskit=enabled \\/' PKGBUILD
  sed -i 's/^depends=($/&\n  "${MINGW_PACKAGE_PREFIX}-accesskit-c"/' PKGBUILD
  grep -q -- "-Daccesskit=enabled" PKGBUILD || { echo "The PKGBUILD of gtk4 changed: -Daccesskit not added"; exit 1; }
  grep -q -- "-accesskit-c\"" PKGBUILD || { echo "The PKGBUILD of gtk4 changed: accesskit-c not added"; exit 1; }

  pacman --noconfirm -S --needed "${MINGW_PACKAGE_PREFIX}-accesskit-c"
  MINGW_ARCH="${MSYSTEM,,}" makepkg-mingw --syncdeps --noconfirm --nocheck --skippgpcheck

  rm -f "$OUT_DIR"/*.pkg.tar.zst
  cp ${MINGW_PACKAGE_PREFIX}-gtk4-${PKGVER}-${PKGREL}*-any.pkg.tar.zst "$OUT_DIR"/
  PACKAGE=$(ls "$OUT_DIR"/${MINGW_PACKAGE_PREFIX}-gtk4-${PKGVER}-${PKGREL}*-any.pkg.tar.zst | head -n 1)
fi

pacman --noconfirm -S --needed "${MINGW_PACKAGE_PREFIX}-accesskit-c"
pacman --noconfirm -U "$PACKAGE"

# It must really be there: GTK links to the library of AccessKit
if ! ldd "${MINGW_PREFIX}/bin/libgtk-4-1.dll" | grep -qi accesskit; then
  echo "libgtk-4-1.dll doesn't use AccessKit"
  exit 1
fi

echo "GTK ${PKGVER} with AccessKit: installed"
