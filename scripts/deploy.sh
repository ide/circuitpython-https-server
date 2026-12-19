#!/usr/bin/env bash

set -euo pipefail

script_directory="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
project_directory="$(cd "$script_directory/.." && pwd)"

usage() {
  echo "Usage: $(basename "$0") [--skip-deps]"
  echo 'Deploys src/ to a connected CIRCUITPY drive and installs requirements.txt with circup.'
  echo 'Set CIRCUITPY_DEVICE_PATH to specify the CIRCUITPY mount point explicitly.'
}

install_dependencies=true
while [ "$#" -gt 0 ]; do
  case "$1" in
    --skip-deps)
      install_dependencies=false
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
  shift
done

if ! command -v rsync &> /dev/null; then
  echo 'rsync is not installed on this computer. rsync is used to copy the application code to your device. Install it using the package manager you use with your OS.' >&2
  exit 1
fi

if [ "$install_dependencies" = true ] && ! command -v circup &> /dev/null; then
  echo 'circup is not installed on this computer. circup is used to install CircuitPython dependencies on your device. Install it by following the instructions in the circup repository at: https://github.com/adafruit/circup' >&2
  exit 1
fi

echo 'Detecting your CircuitPython device...'
if [ -n "${CIRCUITPY_DEVICE_PATH:-}" ]; then
  device_path="$CIRCUITPY_DEVICE_PATH"
  if [ ! -d "$device_path" ]; then
    echo "Could not find CircuitPython device at CIRCUITPY_DEVICE_PATH: $device_path. Make sure the drive is mounted or update CIRCUITPY_DEVICE_PATH." >&2
    exit 1
  fi
elif [[ "$OSTYPE" == "darwin"* ]]; then
  device_path='/Volumes/CIRCUITPY'
  if [ ! -d "$device_path" ]; then
    echo 'Could not detect a connected CircuitPython device at /Volumes/CIRCUITPY. Make sure your device is flashed with CircuitPython and connected to your computer with a USB data cable, or set CIRCUITPY_DEVICE_PATH.' >&2
    exit 1
  fi
elif [[ "$OSTYPE" == "linux"* ]]; then
  user_name="${USER:-$(id -un)}"
  device_path="/media/$user_name/CIRCUITPY"
  if [ ! -d "$device_path" ]; then
    device_path="/run/media/$user_name/CIRCUITPY"
    if [ ! -d "$device_path" ]; then
      echo "Could not detect a connected CircuitPython device at /media/$user_name/CIRCUITPY or /run/media/$user_name/CIRCUITPY. Make sure your device is flashed with CircuitPython and connected to your computer with a USB data cable, or set CIRCUITPY_DEVICE_PATH." >&2
      exit 1
    fi
  fi
else
  echo "Unsupported operating system: $OSTYPE. Set CIRCUITPY_DEVICE_PATH to the mounted CIRCUITPY drive." >&2
  exit 1
fi
echo "Found device at $device_path"

if [ "$install_dependencies" = true ]; then
  echo 'Installing dependencies...'
  circup --path "$device_path" install --requirement "$project_directory/requirements.txt"
  echo 'Finished installing dependencies'
fi

echo 'Copying application code...'
rsync_excludes=(
  --include='/._*' --exclude='/.*'
  --exclude='/boot_out.txt' --exclude='/lib/'
  --exclude='/log.txt'
)
# Exclude settings.toml only when the repository does not provide one
if [ ! -f "$project_directory/src/settings.toml" ]; then
  rsync_excludes+=(--exclude='/settings.toml')
  echo 'Preserving existing settings.toml on device (src/settings.toml not found in repository)'
else
  echo 'Overwriting settings.toml on device with src/settings.toml from repository'
fi

rsync --verbose --recursive --delete --checksum \
  "${rsync_excludes[@]}" \
  "$project_directory/src/" "$device_path/"
echo 'Finished copying application code'
