#!/bin/sh
# Code Runner for Zed: compile and run a single C or C++ source file.
#
# Usage: code-runner.sh <source-file> [program-arguments...]

set -u
set -f

usage() {
    cat <<'EOF'
Usage: code-runner.sh <source-file> [program-arguments...]

Compile and run a single C or C++ source file.

Supported extensions:
  C:    .c
  C++:  .cc, .cpp, .cxx, .c++, .C

Environment variables:
  CC / CXX         compiler (default: cc / c++)
  CFLAGS/CXXFLAGS  compiler flags (default: -O0 -g -Wall -Wextra)
EOF
}

if [ "$#" -lt 1 ] || [ -z "$1" ]; then
    usage >&2
    exit 2
fi

src_arg=$1
shift

if [ ! -f "$src_arg" ]; then
    printf 'code-runner: file not found: %s\n' "$src_arg" >&2
    exit 2
fi

# Split directory and file name without relying on dirname/basename, so paths
# with spaces work and macOS is supported too.
case $src_arg in
    */*)
        src_dir_part=${src_arg%/*}
        src_name=${src_arg##*/}
        [ -n "$src_dir_part" ] || src_dir_part=/
        ;;
    *)
        src_dir_part=.
        src_name=$src_arg
        ;;
esac

if ! src_dir=$(CDPATH= cd -- "$src_dir_part" 2>/dev/null && pwd); then
    printf 'code-runner: could not access the directory of: %s\n' "$src_arg" >&2
    exit 2
fi
src="$src_dir/$src_name"

case $src_name in
    *.*) ext=${src_name##*.} ;;
    *) ext= ;;
esac

case $ext in
    c)
        compiler=${CC:-cc}
        if [ "${CFLAGS+x}" = x ]; then
            flags=$CFLAGS
        else
            flags="-O0 -g -Wall -Wextra"
        fi
        ;;
    cc|cpp|cxx|c++|C)
        compiler=${CXX:-c++}
        if [ "${CXXFLAGS+x}" = x ]; then
            flags=$CXXFLAGS
        else
            flags="-O0 -g -Wall -Wextra"
        fi
        ;;
    *)
        if [ -n "$ext" ]; then
            printf "code-runner: unsupported extension '.%s' (file: %s).\n" "$ext" "$src_name" >&2
        else
            printf 'code-runner: unsupported file without an extension: %s\n' "$src_name" >&2
        fi
        printf 'Use a C (.c) or C++ (.cc, .cpp, .cxx, .c++, .C) source file.\n' >&2
        exit 2
        ;;
esac

case $compiler in
    */*)
        if [ ! -x "$compiler" ]; then
            printf "code-runner: compiler not found or not executable: %s\n" "$compiler" >&2
            exit 127
        fi
        ;;
    *)
        if ! command -v "$compiler" >/dev/null 2>&1; then
            printf "code-runner: compiler not found in PATH: %s\n" "$compiler" >&2
            printf 'Install a C/C++ compiler (gcc, clang) or set CC/CXX.\n' >&2
            exit 127
        fi
        ;;
esac

tmpdir=$(mktemp -d "${TMPDIR:-/tmp}/zed-code-runner.XXXXXX") || {
    printf 'code-runner: could not create a temporary directory.\n' >&2
    exit 1
}
bin="$tmpdir/program"

cleanup() {
    rm -rf -- "$tmpdir"
}
trap cleanup EXIT
trap 'cleanup; exit 129' HUP
trap 'cleanup; exit 130' INT
trap 'cleanup; exit 143' TERM

"$compiler" $flags -o "$bin" "$src" || exit $?

"$bin" "$@"
exit $?
