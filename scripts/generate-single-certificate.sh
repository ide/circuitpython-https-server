#!/usr/bin/env bash

set -euo pipefail

script_directory="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
project_directory="$(cd "$script_directory/.." && pwd)"

usage() {
  echo "Usage: $(basename "$0") [HOSTNAME [OUTPUT_DIRECTORY]]"
  echo 'Generates a self-signed ECDSA P-384 TLS certificate and private key.'
  echo 'Defaults: HOSTNAME=picow.local, OUTPUT_DIRECTORY=src/certificates'
}

if [[ "${1:-}" == '-h' || "${1:-}" == '--help' ]]; then
  usage
  exit 0
fi

if [ "$#" -gt 2 ]; then
  usage >&2
  exit 1
fi

if ! command -v openssl &> /dev/null; then
  echo 'openssl is not installed on this computer. Install OpenSSL to generate TLS certificates.' >&2
  exit 1
fi

hostname="${1:-picow.local}"
output_directory="${2:-$project_directory/src/certificates}"

if [[ ! "$hostname" =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$ ]]; then
  echo "Invalid hostname: $hostname. Start and end with a letter or digit, and use only letters, digits, hyphens, and periods." >&2
  exit 1
fi

mkdir -p "$output_directory"

openssl req -new -newkey ec \
  -pkeyopt ec_paramgen_curve:secp384r1 \
  -pkeyopt ec_param_enc:named_curve \
  -x509 -sha384 -days 365 -nodes \
  -subj "/CN=${hostname}" \
  -addext "subjectAltName=DNS:${hostname}" \
  -addext 'basicConstraints=critical,CA:FALSE' \
  -addext 'keyUsage=critical,digitalSignature' \
  -addext 'extendedKeyUsage=serverAuth' \
  -out "$output_directory/certificate-chain.pem" \
  -keyout "$output_directory/key.pem"
