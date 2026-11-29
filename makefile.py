#!/usr/bin/env python3
# =============================================================================
# GnuChanImageViewer - build and install (Debian)
# -----------------------------------------------------------------------------
#     python3 makefile.py            build and install
#     python3 makefile.py build      compile only
#     python3 makefile.py test       build and run tests
#     python3 makefile.py run        compile and start on the current display
#     python3 makefile.py uninstall  remove what this installed
#
# GnuChanImageViewer is a GTK 3 / GdkPixbuf image viewer with libwebp support.
# It builds with g++, pkg-config, GTK 3, GdkPixbuf and libwebp.
#
# Debian only, on purpose: missing build/runtime dependencies are installed
# automatically with apt-get when possible.
#
# License: GPL3
# =============================================================================

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
PROGRAM = "GnuChanImageViewer"

PREFIX = Path(os.environ.get("PREFIX", "/usr/local"))
DESTDIR = Path(os.environ.get("DESTDIR", "/"))
BIN_DIR = DESTDIR / PREFIX.relative_to("/") / "bin"
APPS_DIR = DESTDIR / PREFIX.relative_to("/") / "share/applications"
SHARE_DIR = DESTDIR / PREFIX.relative_to("/") / "share/gnuchan-image-viewer"
DESKTOP_FILE = ROOT / "data/gnuchan-image-viewer.desktop"
CONFIG_FILE = ROOT / "src/config/config.conf"

C_SOURCES = ("src/gnuchan_lang.c",)
CXX_SOURCES = ("src/main.cpp", "src/image_core.cpp")
HEADERS = ("src/image_core.hpp", "src/gnuchan_lang.h")
TEST_SOURCES = ("tests/test_image_core.cpp", "src/image_core.cpp")

REQUIRED_APT_PACKAGES = [
    "build-essential",
    "pkg-config",
    "libgtk-3-dev",
    "libgdk-pixbuf-2.0-dev",
    "libwebp-dev",
    "libpng-dev",
]
OPTIONAL_APT_PACKAGES = [
    "xvfb",
    "librsvg2-common",
]

PKG_MODULES = ("gtk+-3.0", "gdk-pixbuf-2.0", "libwebp")
ELEVATED_VARIABLE = "GNUCHANIMAGEVIEWER_ELEVATED"


def step(message: str) -> None:
    print(f"==> {message}", flush=True)


def detail(message: str) -> None:
    print(f"    {message}", flush=True)


def note(message: str) -> None:
    print(message, flush=True)


def run(command: list[str], capture: bool = False,
        environment: dict | None = None, cwd: Path | None = None,
        check: bool = False):
    if capture:
        return subprocess.run(command, check=check, capture_output=True,
                              text=True, env=environment, cwd=cwd)
    return subprocess.run(command, check=check, text=True, env=environment,
                          cwd=cwd)


def apt_environment() -> dict:
    return {**os.environ, "DEBIAN_FRONTEND": "noninteractive"}


def is_root() -> bool:
    geteuid = getattr(os, "geteuid", None)
    return bool(geteuid is not None and geteuid() == 0)


def ensure_root() -> None:
    if is_root():
        return
    if os.environ.get(ELEVATED_VARIABLE) == "1":
        raise SystemExit("error: still not root after sudo")
    sudo = shutil.which("sudo")
    if sudo is None:
        raise SystemExit("error: this needs root for package installation/install; run as root")
    step("Needs root; re-running through sudo")
    environment = dict(os.environ)
    environment[ELEVATED_VARIABLE] = "1"
    os.execvpe(sudo, [sudo, sys.executable,
                      str(Path(__file__).resolve()), *sys.argv[1:]],
               environment)


def is_debian() -> bool:
    return shutil.which("apt-get") is not None and shutil.which("dpkg") is not None


def dpkg_installed(package: str) -> bool:
    result = run(["dpkg", "-s", package], capture=True)
    return result.returncode == 0


def missing_apt_packages() -> list[str]:
    if not is_debian():
        return []
    missing: list[str] = []
    for package in REQUIRED_APT_PACKAGES:
        if not dpkg_installed(package):
            missing.append(package)
    return missing


def missing_pkg_modules() -> list[str]:
    pkg_config = shutil.which("pkg-config")
    if pkg_config is None:
        return list(PKG_MODULES)
    missing: list[str] = []
    for module in PKG_MODULES:
        result = run([pkg_config, "--exists", module], capture=True)
        if result.returncode != 0:
            missing.append(module)
    return missing


def apt_install(packages: list[str], reinstall: bool = False) -> None:
    if not packages:
        return
    if not is_debian():
        raise SystemExit(
            "error: missing dependencies " + ", ".join(packages)
            + " and automatic install is only supported on Debian/apt systems"
        )
    ensure_root()
    step("Installing dependencies")
    detail("packages: " + ", ".join(packages))
    run(["apt-get", "update", "-o", "Acquire::Retries=3"],
        capture=True, environment=apt_environment())
    command = ["apt-get", "install", "-y", "--no-install-recommends"]
    if reinstall:
        command.append("--reinstall")
    command.extend(packages)
    detail("running: " + " ".join(command))
    result = run(command, environment=apt_environment())
    if result.returncode != 0:
        raise SystemExit("error: apt-get could not install: " + ", ".join(packages))


def pkg_config_flags(*modules: str) -> tuple[list[str], list[str]]:
    pkg_config = shutil.which("pkg-config")
    if pkg_config is None:
        return ([], [])
    cflags = run([pkg_config, "--cflags", *modules], capture=True)
    libs = run([pkg_config, "--libs", *modules], capture=True)
    if cflags.returncode != 0 or libs.returncode != 0:
        return ([], [])
    return cflags.stdout.split(), libs.stdout.split()


def gdk_pixbuf_query_loaders() -> list[str]:
    candidates = [
        shutil.which("gdk-pixbuf-query-loaders"),
        "/usr/lib/x86_64-linux-gnu/gdk-pixbuf-2.0/gdk-pixbuf-query-loaders",
        "/usr/lib/gdk-pixbuf-2.0/gdk-pixbuf-query-loaders",
    ]
    return [candidate for candidate in candidates if candidate and Path(candidate).exists()]


def png_supported() -> bool:
    python = shutil.which("python3")
    if python:
        result = run([
            python, "-c",
            "from gi.repository import GdkPixbuf; "
            "names=[f.get_name().lower() for f in GdkPixbuf.Pixbuf.get_formats()]; "
            "raise SystemExit(0 if 'png' in names else 1)",
        ], capture=True)
        if result.returncode == 0:
            return True

    for query in gdk_pixbuf_query_loaders():
        result = run([query], capture=True)
        if result.returncode == 0 and "png" in result.stdout.lower():
            return True

    pkg_config = shutil.which("pkg-config")
    if pkg_config:
        libdir = run([pkg_config, "--variable=libdir", "gdk-pixbuf-2.0"], capture=True)
        if libdir.returncode == 0:
            lib = Path(libdir.stdout.strip()) / "libgdk_pixbuf-2.0.so.0"
            if lib.exists():
                ldd = run(["ldd", str(lib)], capture=True)
                if ldd.returncode == 0 and "libpng" in ldd.stdout:
                    return True
    return False


def ensure_png_support() -> None:
    if png_supported():
        return
    step("PNG decoder missing in GDK Pixbuf; fixing")
    if not is_debian():
        raise SystemExit(
            "error: PNG decoder not available in GDK Pixbuf; "
            "install libgdk-pixbuf and libpng packages for your distribution"
        )
    apt_install(["libgdk-pixbuf-2.0-0", "libpng16-16", "libpng-dev"], reinstall=True)
    for query in gdk_pixbuf_query_loaders():
        run([query, "--update-cache"], capture=True)
        sudo = shutil.which("sudo")
        if not is_root() and sudo:
            run([sudo, query, "--update-cache"], capture=True)
        elif is_root():
            run([query, "--update-cache"], capture=True)
    if not png_supported():
        raise SystemExit("error: PNG decoder is still unavailable after repair attempt")


def ensure_build_dependencies() -> None:
    missing_packages = missing_apt_packages()
    missing_modules = missing_pkg_modules()
    if missing_packages or missing_modules:
        if missing_packages:
            detail("missing packages: " + ", ".join(missing_packages))
        if missing_modules:
            detail("missing pkg-config modules: " + ", ".join(missing_modules))
        apt_install(missing_packages)
        missing_modules = missing_pkg_modules()
        if missing_modules:
            apt_install(missing_apt_packages())
            missing_modules = missing_pkg_modules()
        if missing_modules:
            raise SystemExit(
                "error: pkg-config modules still missing: " + ", ".join(missing_modules)
            )
    ensure_png_support()


def check_sources() -> None:
    needed = [*C_SOURCES, *CXX_SOURCES, *HEADERS, str(DESKTOP_FILE.relative_to(ROOT)),
              str(CONFIG_FILE.relative_to(ROOT))]
    missing = [name for name in needed if not (ROOT / name).exists()]
    if missing:
        raise SystemExit("error: missing source files: " + ", ".join(missing))


def compile_c_object() -> Path:
    BUILD.mkdir(parents=True, exist_ok=True)
    obj = BUILD / "gnuchan_lang.o"
    cc = shutil.which(os.environ.get("CC", "cc")) or shutil.which("gcc")
    if cc is None:
        raise SystemExit("error: no C compiler found")
    command = [cc, "-std=c99", "-O2", "-g", "-I", "src", "-c",
               str(ROOT / "src/gnuchan_lang.c"), "-o", str(obj)]
    detail("compiling C: " + " ".join(command))
    result = run(command, cwd=ROOT)
    if result.returncode != 0:
        raise SystemExit("error: failed to compile src/gnuchan_lang.c")
    return obj


def build() -> Path:
    check_sources()
    ensure_build_dependencies()
    BUILD.mkdir(parents=True, exist_ok=True)

    cflags, libs = pkg_config_flags(*PKG_MODULES)
    if not cflags or not libs:
        ensure_build_dependencies()
        cflags, libs = pkg_config_flags(*PKG_MODULES)
    if not cflags or not libs:
        raise SystemExit("error: pkg-config flags for GTK/GdkPixbuf/WebP unavailable")

    obj = compile_c_object()
    output = BUILD / PROGRAM
    cxx = shutil.which(os.environ.get("CXX", "g++"))
    if cxx is None:
        raise SystemExit("error: no C++ compiler found")

    command = [
        cxx, "-std=c++17", "-O2", "-g", "-Wall", "-Wextra", "-Wpedantic",
        "-I", "src",
        *cflags,
        str(ROOT / "src/main.cpp"),
        str(ROOT / "src/image_core.cpp"),
        str(obj),
        "-o", str(output),
        *libs,
    ]
    step("Building")
    detail("command: " + " ".join(command))
    result = run(command, cwd=ROOT)
    if result.returncode != 0:
        raise SystemExit("error: the build failed")
    detail(f"built {output}")
    return output


def build_tests() -> Path:
    check_sources()
    ensure_build_dependencies()
    BUILD.mkdir(parents=True, exist_ok=True)
    cflags, libs = pkg_config_flags(*PKG_MODULES)
    cxx = shutil.which(os.environ.get("CXX", "g++"))
    if cxx is None:
        raise SystemExit("error: no C++ compiler found")
    output = BUILD / "image_core_tests"
    command = [
        cxx, "-std=c++17", "-O2", "-g", "-Wall", "-Wextra", "-Wpedantic",
        "-I", "src", *cflags,
        str(ROOT / "tests/test_image_core.cpp"),
        str(ROOT / "src/image_core.cpp"),
        "-o", str(output), *libs,
    ]
    step("Building tests")
    result = run(command, cwd=ROOT)
    if result.returncode != 0:
        raise SystemExit("error: failed to build tests")
    return output


def test() -> int:
    build()
    test_bin = build_tests()
    step("Running image_core tests")
    result = run([str(test_bin)], cwd=ROOT)
    if result.returncode != 0:
        return result.returncode

    test_config = BUILD / "test-config"
    conf_dir = test_config / "GnuChanImageViewer"
    conf_dir.mkdir(parents=True, exist_ok=True)
    conf_file = conf_dir / "config.conf"
    if conf_file.exists():
        conf_file.unlink()

    env = dict(os.environ)
    env["XDG_CONFIG_HOME"] = str(test_config.resolve())
    exe = str((BUILD / PROGRAM).resolve())

    checks = [
        (None, "Config OK: 1100 x 760"),
        ("[General]\nWindowWidth=1280\nWindowHeight=900\n", "Config OK: 1280 x 900"),
    ]
    for content, expected in checks:
        if content is None:
            if conf_file.exists():
                conf_file.unlink()
        else:
            conf_file.write_text(content, encoding="utf-8")
        out = run([exe, "--check-config"], capture=True, environment=env)
        got = (out.stdout or "").strip()
        if got != expected:
            print(f"error: expected {expected!r}, got {got!r}", file=sys.stderr)
            return 1

    conf_file.write_text("[General]\nWindowWidth=400\nWindowHeight=900\n", encoding="utf-8")
    bad = run([exe, "--check-config"], capture=True, environment=env)
    if bad.returncode == 0:
        print("error: invalid config should fail", file=sys.stderr)
        return 1

    conf_file.write_text("[General]\nWindowWidth=1100\nWindowHeight=760\n", encoding="utf-8")

    xvfb = shutil.which("xvfb-run")
    step("Running GUI smoke test")
    if xvfb:
        smoke = run([xvfb, "-a", exe, "--smoke-test"], environment=env)
    elif os.environ.get("DISPLAY"):
        smoke = run([exe, "--smoke-test"], environment=env)
    else:
        print("error: xvfb-run or an active DISPLAY is required for the GUI smoke test", file=sys.stderr)
        return 1
    return smoke.returncode


def install_file(source: Path, target: Path, mode: int) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    os.chmod(target, mode)
    detail(f"installed {target}")


def install() -> int:
    binary = build()
    if not is_root():
        # installing to system paths needs root
        target_bin = BIN_DIR / PROGRAM
        if str(target_bin).startswith("/usr") or str(target_bin).startswith("/opt"):
            ensure_root()
    step("Installing")
    install_file(binary, BIN_DIR / PROGRAM, 0o755)
    install_file(DESKTOP_FILE, APPS_DIR / "gnuchan-image-viewer.desktop", 0o644)
    install_file(CONFIG_FILE, SHARE_DIR / "config.conf", 0o644)
    note("GnuChanImageViewer installed.")
    return 0


def uninstall() -> int:
    if not is_root():
        ensure_root()
    step("Uninstalling")
    for path in [
        BIN_DIR / PROGRAM,
        APPS_DIR / "gnuchan-image-viewer.desktop",
        SHARE_DIR / "config.conf",
    ]:
        if path.exists():
            path.unlink()
            detail(f"removed {path}")
    if SHARE_DIR.exists() and not any(SHARE_DIR.iterdir()):
        SHARE_DIR.rmdir()
        detail(f"removed {SHARE_DIR}")
    note("GnuChanImageViewer uninstalled.")
    return 0


def run_program(args: list[str]) -> int:
    binary = build()
    step("Running")
    result = run([str(binary), *args], cwd=ROOT)
    return result.returncode


def main() -> int:
    command = sys.argv[1] if len(sys.argv) > 1 else "install"
    known = {"build", "install", "test", "run", "uninstall", "deps"}
    if command not in known:
        print("usage: python3 makefile.py [build|install|test|run|uninstall|deps]",
              file=sys.stderr)
        return 2
    if command == "build":
        build()
        return 0
    if command == "install":
        return install()
    if command == "test":
        return test()
    if command == "run":
        return run_program(sys.argv[2:])
    if command == "deps":
        ensure_build_dependencies()
        note("Dependencies OK.")
        return 0
    if command == "uninstall":
        return uninstall()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
