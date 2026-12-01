#!/bin/bash
# Release build of the DuckDB v2.0.0 iceberg extension with concurrent MERGE actions, linux_arm64.
# Runs inside amazonlinux:2023 (arm64), mirroring the linux_amd64 build (AL2023, gcc 14, vcpkg, ninja).
# Source: github.com/vrajat-hevo/duckdb-iceberg branch hevo/v2.0.0-mergepar (e6980311): duckdb-iceberg
# 4c0c0874 + patch, duckdb submodule at v2.0.0, EXTENSION_VERSION 4c0c0874c4-mergepar.
set -euxo pipefail
SOURCE_COMMIT=e69803114b434312a60ba50be433483d9a6dbda8
WORK=${WORK:-/work}
OUT=${OUT:-/out}
if [ -z "${SKIP_DNF:-}" ]; then
  dnf install -y --setopt=retries=20 --setopt=timeout=120 gcc14 gcc14-c++ cmake ninja-build git \
    openssl-devel perl zip unzip tar pkgconf-pkg-config autoconf automake libtool kernel-headers \
    python3 make findutils which diffutils patch
fi
mkdir -p "$WORK"
cd "$WORK"
[ -d vcpkg ] || git clone https://github.com/microsoft/vcpkg.git
./vcpkg/bootstrap-vcpkg.sh -disableMetrics
[ -d duckdb-iceberg ] || git clone https://github.com/vrajat-hevo/duckdb-iceberg.git
cd duckdb-iceberg
git fetch origin "$SOURCE_COMMIT"
git checkout --detach "$SOURCE_COMMIT"
test "$(git rev-parse HEAD)" = "$SOURCE_COMMIT"
# Full clones of duckdb dropped mid-transfer; fetch only the pinned commits, with retries.
for attempt in 1 2 3 4 5; do
  git submodule update --init --depth 1 duckdb extension-ci-tools && break
  echo "submodule fetch attempt $attempt failed"; rm -rf duckdb extension-ci-tools .git/modules/duckdb .git/modules/extension-ci-tools
  git submodule init duckdb extension-ci-tools; sleep 20
done
git log -1 --format='%H %s'
git submodule status
test "$(git -C duckdb rev-parse HEAD)" = d54cbbe3df17e8e5ce68312f483b4155836112aa
test "$(git -C extension-ci-tools rev-parse HEAD)" = 969bc76276acec1c0a3922ff500d2ec3a1a3b037
grep -n "EXTENSION_VERSION" extension_config.cmake
export VCPKG_ROOT=$WORK/vcpkg VCPKG_TOOLCHAIN_PATH=$WORK/vcpkg/scripts/buildsystems/vcpkg.cmake GEN=ninja
export CMAKE_BUILD_PARALLEL_LEVEL=4 VCPKG_MAX_CONCURRENCY=4 CC=gcc14-gcc CXX=gcc14-g++ OVERRIDE_GIT_DESCRIBE=v2.0.0
# vcpkg needs a non-x86 hint on arm64 hosts
export VCPKG_FORCE_SYSTEM_BINARIES=1
make release
E=build/release/extension/iceberg/iceberg.duckdb_extension
ls -la $E
sha256sum $E
tail -c 512 $E | strings -n 2
mkdir -p "$OUT"
cp $E "$OUT"/iceberg.duckdb_extension
git -C "$WORK"/vcpkg rev-parse HEAD > "$OUT"/vcpkg_commit.txt
git submodule status > "$OUT"/submodules.txt
git log -1 --format=%H > "$OUT"/iceberg_commit.txt
echo BUILD_DONE
