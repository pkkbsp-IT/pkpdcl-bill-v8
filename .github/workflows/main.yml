name: Build PKPDCL APK

on:
  push:
    branches:
      - main
  workflow_dispatch:

permissions:
  contents: read

jobs:
  build:
    runs-on: ubuntu-22.04
    timeout-minutes: 120

    steps:
      - name: Checkout code
        uses: actions/checkout@v4

      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: "3.11"

      - name: Set up Java
        uses: actions/setup-java@v5
        with:
          distribution: temurin
          java-version: "17"

      - name: Cache Buildozer SDK, NDK and packages
        uses: actions/cache@v4
        with:
          path: |
            ~/.buildozer
            .buildozer/android/platform/build-*/packages
          key: buildozer-cache-v9-${{ runner.os }}-py3.11-${{ hashFiles('buildozer.spec', 'recipes/**') }}
          restore-keys: |
            buildozer-cache-v9-${{ runner.os }}-py3.11-

      - name: Install system dependencies
        env:
          DEBIAN_FRONTEND: noninteractive
        run: |
          sudo apt-get update
          sudo apt-get install -y --no-install-recommends \
            git zip unzip file ant \
            build-essential ccache \
            autoconf automake libtool \
            pkg-config \
            zlib1g-dev \
            libffi-dev libssl-dev \
            libltdl-dev \
            libjpeg-dev libpng-dev libfreetype6-dev

      - name: Install Buildozer and Cython
        run: |
          python -m pip install --upgrade pip
          python -m pip install --user \
            buildozer==1.5.0 \
            cython==3.0.11 \
            setuptools wheel

      - name: Check project files
        run: |
          echo "Checking project..."
          ls -la
          test -f buildozer.spec
          echo "Buildozer spec found!"

      - name: Clean stale build folders
        run: |
          rm -rf .buildozer/android/platform/build-* || true
          rm -rf .buildozer/android/app/_python_bundle || true

      - name: Build Android APK
        shell: bash
        run: |
          export PATH="$HOME/.local/bin:$PATH"
          export CFLAGS="${CFLAGS:-} -Wno-error=incompatible-function-pointer-types -Wno-incompatible-function-pointer-types"

          set +e
          yes | buildozer android debug 2>&1 | tee build.log
          EXIT_CODE=${PIPESTATUS[0]}
          set -e

          if [ "$EXIT_CODE" -ne 0 ]; then
            {
              echo "APK BUILD FAILED! EXIT_CODE=$EXIT_CODE"
              echo "=== REAL ERROR LINES ==="
              grep -iE "(^|[[:space:]])(fatal error:|error:|clang.*error|undefined reference|no such file or directory|modulenotfounderror|importerror|failed building wheel|dependency for .* not resolved)" build.log | grep -v "performance hint:" | tail -n 40 || true
              echo ""
              echo "=== AROUND FIRST config.pxi (-25 to +25) ==="
              FIRST_LINE=$(grep -n "config.pxi" build.log | head -n 1 | cut -d: -f1 || true)
              if [ -n "$FIRST_LINE" ]; then
                START=$((FIRST_LINE - 25))
                END=$((FIRST_LINE + 25))
                [ "$START" -lt 1 ] && START=1
                sed -n "${START},${END}p" build.log || true
              fi
              echo ""
              echo "=== 35 LINES BEFORE COMMAND FAILED ==="
              grep -n -B 35 -A 5 "Command failed:" build.log | tail -n 80 || true
            } | tee error_summary.txt
            exit "$EXIT_CODE"
          fi

          echo "APK BUILD SUCCESSFUL!"

      - name: Check and strip x86_64 .so from fontTools in build bundle
        id: strip_so
        run: |
          REMOVED=0
          echo "Checking for x86_64 shared libraries in fontTools..."
          while IFS= read -r -d '' sofile; do
            INFO=$(file "$sofile" || true)
            echo "$sofile -> $INFO"
            if echo "$INFO" | grep -qiE "x86-64|x86_64"; then
              echo "Removing x86_64 binary: $sofile"
              rm -f "$sofile"
              REMOVED=1
            fi
          done < <(find .buildozer -path "*fontTools*" -name "*.so" -print0 2>/dev/null || true)
          echo "removed=$REMOVED" >> "$GITHUB_OUTPUT"

      - name: Rebuild APK if x86_64 .so was removed
        if: steps.strip_so.outputs.removed == '1'
        run: |
          export PATH="$HOME/.local/bin:$PATH"
          export CFLAGS="${CFLAGS:-} -Wno-error=incompatible-function-pointer-types -Wno-incompatible-function-pointer-types"
          yes | buildozer android debug 2>&1 | tee -a build.log

      - name: Upload APK
        if: success()
        uses: actions/upload-artifact@v4
        with:
          name: PKPDCL-Bill-Calculator-APK
          path: bin/*.apk
          if-no-files-found: error
          retention-days: 30

      - name: Upload Build Log
        if: always()
        uses: actions/upload-artifact@v4
        with:
          name: PKPDCL-Build-Log
          path: |
            build.log
            error_summary.txt
          if-no-files-found: ignore
          retention-days: 7
