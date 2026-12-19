import errno
import os
import time
import traceback

import mdns
import socketpool
import supervisor
import wifi

from adafruit_httpserver import Response, Server

HOSTNAME = "picow"
CERTIFICATE_PATH = "certificates/certificate-chain.pem"
PRIVATE_KEY_PATH = "certificates/key.pem"
RECOVERABLE_POLL_ERRNOS = tuple(
    code
    for code in (
        getattr(errno, "EPIPE", None),
        getattr(errno, "ECONNRESET", None),
        getattr(errno, "ETIMEDOUT", None),
    )
    if code is not None
)


def main() -> None:
    ssid, password = load_wifi_credentials()

    print("Connecting to the local Wi-Fi network...")
    wifi.radio.hostname = HOSTNAME
    wifi.radio.connect(ssid, password)
    print("Connected to the local network")
    print(f"  IP address = {wifi.radio.ipv4_address}")
    print(f"  Router     = {wifi.radio.ipv4_gateway}")
    print(f"  DNS server = {wifi.radio.ipv4_dns}")

    mdns_server = mdns.Server(wifi.radio)
    mdns_server.hostname = HOSTNAME
    mdns_server.advertise_service(service_type="_http", protocol="_tcp", port=80)
    mdns_server.advertise_service(service_type="_https", protocol="_tcp", port=443)

    host = str(wifi.radio.ipv4_address)
    pool = socketpool.SocketPool(wifi.radio)

    http_server = Server(pool)
    http_server.route("/")(index)
    http_server.start(host, port=80)

    https_server = Server(
        pool,
        https=True,
        certfile=CERTIFICATE_PATH,
        keyfile=PRIVATE_KEY_PATH,
    )
    https_server.route("/")(index)
    https_server.start(host, port=443)

    print()
    print("The web server is listening on:")
    print(f"  http://{host}")
    print(f"  https://{host}")
    print(f"  http://{mdns_server.hostname}.local")
    print(f"  https://{mdns_server.hostname}.local")
    print()

    while True:
        poll_server(http_server, "HTTP")
        poll_server(https_server, "HTTPS")


def index(request):
    system = os.uname()
    return Response(
        request,
        body=f"Hello from {system.machine} running CircuitPython {system.version}!\n",
        content_type="text/plain",
    )


def load_wifi_credentials():
    ssid = os.getenv("CIRCUITPY_WIFI_SSID")
    password = os.getenv("CIRCUITPY_WIFI_PASSWORD")
    missing = [
        name
        for name, value in (
            ("CIRCUITPY_WIFI_SSID", ssid),
            ("CIRCUITPY_WIFI_PASSWORD", password),
        )
        if not value
    ]
    if missing:
        verb = "is" if len(missing) == 1 else "are"
        raise ValueError(
            f"Cannot connect to Wi-Fi because {' and '.join(missing)} {verb} not set. "
            "Add CIRCUITPY_WIFI_SSID and CIRCUITPY_WIFI_PASSWORD to settings.toml "
            "on the CIRCUITPY drive, then reload the board."
        )
    return ssid, password


def poll_server(server, label):
    try:
        server.poll()
    except OSError as error:
        if not is_recoverable_poll_error(error):
            raise
        details = []
        if error.strerror:
            details.append(error.strerror)
        if error.errno is not None:
            details.append(f"errno {error.errno}")
        print(f"Ignoring transient {label} error: {', '.join(details)}")


def is_recoverable_poll_error(error):
    error_code = error.errno
    if error_code in RECOVERABLE_POLL_ERRNOS:
        return True
    # Treat negative error codes as recoverable because CircuitPython surfaces
    # mbedTLS failures as negative OSError errnos and may leave strerror as None
    if isinstance(error_code, int) and error_code < 0:
        return True
    error_message = error.strerror
    return isinstance(error_message, str) and error_message.startswith("MBEDTLS_ERR_")


if __name__ == "__main__":
    try:
        main()
    except Exception as exception:
        print("".join(traceback.format_exception(exception, limit=8)))
        print("Reloading in 3 seconds...")
        time.sleep(3)
        supervisor.reload()
