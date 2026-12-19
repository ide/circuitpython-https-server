import pathlib
import socket
import ssl
import subprocess
import tempfile
import threading
import unittest

REPOSITORY_ROOT = pathlib.Path(__file__).resolve().parent.parent
CERTIFICATES_DIRECTORY = REPOSITORY_ROOT / "src" / "certificates"
GENERATE_SCRIPT = REPOSITORY_ROOT / "scripts" / "generate-single-certificate.sh"


def inspect_valid_certificate(certificate_path: pathlib.Path) -> str:
    result = subprocess.run(
        ["openssl", "x509", "-in", str(certificate_path), "-text", "-noout", "-checkend", "0"],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


def run_tls_handshake(
    certificate_path: pathlib.Path,
    private_key_path: pathlib.Path,
    server_hostname: str,
) -> bytes:
    server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_context.load_cert_chain(str(certificate_path), str(private_key_path))

    client_context = ssl.create_default_context(cafile=str(certificate_path))

    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.settimeout(5)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]

    server_errors = []
    ready = threading.Event()

    def serve_once():
        ready.set()
        try:
            connection, _ = listener.accept()
            with connection:
                with server_context.wrap_socket(connection, server_side=True) as tls_connection:
                    tls_connection.recv(1024)
                    tls_connection.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nOK")
        except Exception as error:
            server_errors.append(error)
        finally:
            listener.close()

    thread = threading.Thread(target=serve_once)
    thread.start()
    ready.wait(timeout=5)
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=5) as raw_socket:
            with client_context.wrap_socket(raw_socket, server_hostname=server_hostname) as tls_client:
                tls_client.sendall(f"GET / HTTP/1.1\r\nHost: {server_hostname}\r\n\r\n".encode())
                response = tls_client.recv(1024)
    finally:
        thread.join(timeout=5)

    if server_errors:
        raise server_errors[0]
    return response


class TestCertificates(unittest.TestCase):
    def assert_valid_ecdsa_p384_certificate(self, certificate_path: pathlib.Path, hostname: str):
        certificate_text = inspect_valid_certificate(certificate_path)
        self.assertIn("Version: 3", certificate_text)
        self.assertIn("Public Key Algorithm: id-ecPublicKey", certificate_text)
        self.assertIn("ASN1 OID: secp384r1", certificate_text)
        self.assertIn("NIST CURVE: P-384", certificate_text)
        self.assertIn("Signature Algorithm: ecdsa-with-SHA384", certificate_text)
        self.assertIn(f"CN={hostname}", certificate_text)
        self.assertIn("X509v3 Subject Alternative Name:", certificate_text)
        self.assertIn(f"DNS:{hostname}", certificate_text)
        self.assertIn("X509v3 Basic Constraints: critical", certificate_text)
        self.assertIn("CA:FALSE", certificate_text)
        self.assertIn("X509v3 Key Usage: critical", certificate_text)
        self.assertIn("Digital Signature", certificate_text)
        self.assertIn("X509v3 Extended Key Usage:", certificate_text)
        self.assertIn("TLS Web Server Authentication", certificate_text)

    def test_bundled_certificate_is_valid_ecdsa_p384_and_completes_tls_handshake(self):
        certificate_path = CERTIFICATES_DIRECTORY / "certificate-chain.pem"
        private_key_path = CERTIFICATES_DIRECTORY / "key.pem"

        self.assert_valid_ecdsa_p384_certificate(certificate_path, "picow.local")

        response = run_tls_handshake(certificate_path, private_key_path, "picow.local")
        self.assertTrue(response.endswith(b"OK"))

        with self.assertRaises(ssl.SSLCertVerificationError):
            run_tls_handshake(certificate_path, private_key_path, "wrong-host.example")

    def test_generate_single_certificate_script_for_custom_hostname_and_validation(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            output_directory = pathlib.Path(temporary_directory) / "certificates"
            result = subprocess.run(
                [str(GENERATE_SCRIPT), "test-pico.example", str(output_directory)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)

            certificate_path = output_directory / "certificate-chain.pem"
            private_key_path = output_directory / "key.pem"
            self.assert_valid_ecdsa_p384_certificate(certificate_path, "test-pico.example")

            response = run_tls_handshake(certificate_path, private_key_path, "test-pico.example")
            self.assertTrue(response.endswith(b"OK"))

        help_result = subprocess.run(
            [str(GENERATE_SCRIPT), "--help"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(help_result.returncode, 0)
        self.assertIn("ECDSA P-384", help_result.stdout)

        for invalid_hostname in ("bad/hostname", "-leading-hyphen.example"):
            with self.subTest(invalid_hostname=invalid_hostname):
                invalid = subprocess.run(
                    [str(GENERATE_SCRIPT), invalid_hostname],
                    capture_output=True,
                    text=True,
                )
                self.assertNotEqual(invalid.returncode, 0)
                self.assertIn("Invalid hostname", invalid.stderr)


if __name__ == "__main__":
    unittest.main()
