#!/usr/bin/env bash

# gtk4-layer-shell for apt systems whose release does not package it
# (Ubuntu 24.04 and what is built on it: Pop!_OS 24.04 with COSMIC, Mint 22,
# Zorin 18). Sourced by install_layer_shell_overlay.sh when the typelib does
# not import after installing the distribution's packages.
#
# The library is the one newer Ubuntu releases ship (1.3.0-1); it needs only
# libc 2.34, GLib 2.80, GTK 4 and libwayland-client, which 24.04 has. The
# two .deb files come from the Ubuntu archive (or Launchpad, which keeps every
# version, once the archive has a newer one), are checked against the hashes
# below and unpacked into $LAYER_SHELL_BUNDLE_DIR (inside the program
# directory, so uninstall.sh removes it). No system package is changed.
# overlay/layer_shell.py finds the library and the typelib there.

source install_paths.sh

LAYER_SHELL_BUNDLE_VERSION="1.3.0-1"
LAYER_SHELL_BUNDLE_FALLBACK="https://launchpad.net/ubuntu/+archive/primary/+files"

# The Ubuntu archive per Debian architecture, then "package sha256" per file.
layer_shell_bundle_files() {
    case "$1" in
        amd64)
            echo "http://archive.ubuntu.com/ubuntu/pool/universe/g/gtk4-layer-shell"
            echo "libgtk4-layer-shell0 58d6703d687637a60ae7664062d00d66e63d27a35acd891e8c0c01cf19a6e9fe"
            echo "gir1.2-gtk4layershell-1.0 85a74155ac6422f3f90bf025b3473417275eb6d557232dbb963f888cecaa9ad2"
            ;;
        arm64)
            echo "http://ports.ubuntu.com/ubuntu-ports/pool/universe/g/gtk4-layer-shell"
            echo "libgtk4-layer-shell0 d675ce95ccacae5a827d95f5cc74c9daec6430fdbb081318d66edef1bf2f4e3a"
            echo "gir1.2-gtk4layershell-1.0 76d15d56dcbfe2667326cce9e2d751436f7cecb423d7e5f6b1001e1c783ba4b1"
            ;;
        *) return 1 ;;
    esac
}

download_file() {
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL --retry 3 -o "$2" "$1"
    elif command -v wget >/dev/null 2>&1; then
        wget -q -O "$2" "$1"
    else
        echo "Neither curl nor wget is installed."
        return 1
    fi
}

# Returns 0 when the library is unpacked and its typelib imports.
install_bundled_layer_shell() {
    command -v dpkg-deb >/dev/null 2>&1 || return 1
    local arch
    arch=$(dpkg --print-architecture 2>/dev/null) || return 1
    local -a files
    mapfile -t files < <(layer_shell_bundle_files "$arch") || true
    if [ "${#files[@]}" -eq 0 ]; then
        echo "No ready gtk4-layer-shell for the $arch architecture."
        return 1
    fi

    echo "This release does not package gtk4-layer-shell; installing Ubuntu's gtk4-layer-shell $LAYER_SHELL_BUNDLE_VERSION into $LAYER_SHELL_BUNDLE_DIR."
    local work
    work=$(mktemp -d) || return 1
    local base=${files[0]} line package sum deb
    for line in "${files[@]:1}"; do
        read -r package sum <<< "$line"
        deb="${package}_${LAYER_SHELL_BUNDLE_VERSION}_${arch}.deb"
        if ! download_file "$base/$deb" "$work/$deb" && ! download_file "$LAYER_SHELL_BUNDLE_FALLBACK/$deb" "$work/$deb"; then
            echo "Could not download $deb from $base or $LAYER_SHELL_BUNDLE_FALLBACK"
            rm -rf "$work"
            return 1
        fi
        if ! echo "$sum  $work/$deb" | sha256sum -c --quiet - >/dev/null 2>&1; then
            echo "$deb does not match its expected checksum; not using it."
            rm -rf "$work"
            return 1
        fi
        dpkg-deb -x "$work/$deb" "$work/root" || { rm -rf "$work"; return 1; }
    done

    local library typelib
    library=$(find "$work/root" -name 'libgtk4-layer-shell.so.*.*' -type f | head -n 1)
    typelib=$(find "$work/root" -name 'Gtk4LayerShell-1.0.typelib' -type f | head -n 1)
    if [ -z "$library" ] || [ -z "$typelib" ]; then
        echo "The downloaded packages do not hold the library and its typelib."
        rm -rf "$work"
        return 1
    fi
    sudo rm -rf "$LAYER_SHELL_BUNDLE_DIR"
    sudo install -D -m 644 "$library" "$LAYER_SHELL_BUNDLE_DIR/libgtk4-layer-shell.so.0"
    sudo install -D -m 644 "$typelib" "$LAYER_SHELL_BUNDLE_DIR/Gtk4LayerShell-1.0.typelib"
    rm -rf "$work"

    if ! layer_shell_bundle_imports; then
        echo "The bundled gtk4-layer-shell does not load on this system; removing it."
        sudo rm -rf "$LAYER_SHELL_BUNDLE_DIR"
        return 1
    fi
    echo "gtk4-layer-shell installed for the on-screen dial."
    return 0
}

layer_shell_bundle_imports() {
    GI_TYPELIB_PATH="$LAYER_SHELL_BUNDLE_DIR${GI_TYPELIB_PATH:+:$GI_TYPELIB_PATH}" \
    LD_PRELOAD="$LAYER_SHELL_BUNDLE_DIR/libgtk4-layer-shell.so.0" \
        "$PYTHON" -c 'import gi; gi.require_version("Gtk4LayerShell", "1.0"); from gi.repository import Gtk4LayerShell' >/dev/null 2>&1
}
