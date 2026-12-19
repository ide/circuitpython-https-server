import errno
import importlib.util
import io
import os
import pathlib
import sys
import types
import unittest
from contextlib import redirect_stdout
from unittest import mock

REPOSITORY_ROOT = pathlib.Path(__file__).resolve().parent.parent
CODE_PATH = REPOSITORY_ROOT / "src" / "code.py"


def load_code_module():
    stubs = make_circuitpython_stubs()
    spec = importlib.util.spec_from_file_location("circuitpython_code_under_test", CODE_PATH)
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, stubs):
        spec.loader.exec_module(module)
    return module, stubs


def make_circuitpython_stubs():
    class FakeRadio:
        def __init__(self):
            self.hostname = None
            self.connected_with = None
            self.ipv4_address = "192.0.2.10"
            self.ipv4_gateway = "192.0.2.1"
            self.ipv4_dns = "192.0.2.1"

        def connect(self, ssid, password):
            self.connected_with = (ssid, password)

    class FakeMDNSServer:
        instances = []

        def __init__(self, radio):
            self.radio = radio
            self.hostname = None
            self.advertised_services = []
            FakeMDNSServer.instances.append(self)

        def advertise_service(self, *, service_type, protocol, port):
            self.advertised_services.append((service_type, protocol, port))

    class FakeSocketPool:
        def __init__(self, radio):
            self.radio = radio

    class FakeResponse:
        def __init__(self, request, body="", *, content_type=None):
            self.request = request
            self.body = body
            self.content_type = content_type

    class FakeServer:
        instances = []

        def __init__(self, pool, root_path=None, *, https=False, certfile=None, keyfile=None):
            self.pool = pool
            self.root_path = root_path
            self.https = https
            self.certfile = certfile
            self.keyfile = keyfile
            self.routes = {}
            self.started_on = None
            self.poll_actions = []
            FakeServer.instances.append(self)

        def route(self, path):
            def decorator(handler):
                self.routes[path] = handler
                return handler

            return decorator

        def start(self, host, port=5000):
            self.started_on = (host, port)

        def poll(self):
            if self.poll_actions:
                action = self.poll_actions.pop(0)
                if isinstance(action, BaseException):
                    raise action
                return action
            return "no_request"

    wifi_module = types.ModuleType("wifi")
    wifi_module.radio = FakeRadio()

    mdns_module = types.ModuleType("mdns")
    mdns_module.Server = FakeMDNSServer

    socketpool_module = types.ModuleType("socketpool")
    socketpool_module.SocketPool = FakeSocketPool

    supervisor_module = types.ModuleType("supervisor")
    supervisor_module.reload = mock.Mock()

    httpserver_module = types.ModuleType("adafruit_httpserver")
    httpserver_module.Response = FakeResponse
    httpserver_module.Server = FakeServer

    return {
        "wifi": wifi_module,
        "mdns": mdns_module,
        "socketpool": socketpool_module,
        "supervisor": supervisor_module,
        "adafruit_httpserver": httpserver_module,
    }


class TestCodeModule(unittest.TestCase):
    def test_is_recoverable_poll_error_classifies_transient_and_fatal_errors(self):
        code, _ = load_code_module()

        recoverable_cases = [
            OSError(errno.EPIPE, None),
            OSError(errno.EPIPE, "Broken pipe"),
            OSError(errno.ECONNRESET, None),
            OSError(errno.ETIMEDOUT, None),
            OSError(-30592, "MBEDTLS_ERR_SSL_FATAL_ALERT_MESSAGE"),
            OSError(-29312, None),
            OSError(None, "MBEDTLS_ERR_SSL_PEER_CLOSE_NOTIFY"),
        ]
        for error in recoverable_cases:
            with self.subTest(recoverable=error):
                self.assertTrue(code.is_recoverable_poll_error(error))

        fatal_cases = [
            OSError(errno.ENOMEM, "Out of memory"),
            OSError(errno.EBADF, None),
            OSError(0, None),
            OSError(None, "Unexpected failure"),
        ]
        for error in fatal_cases:
            with self.subTest(fatal=error):
                self.assertFalse(code.is_recoverable_poll_error(error))

    def test_poll_server_recovers_transient_errors_and_reraises_fatal_errors(self):
        code, _ = load_code_module()

        class FailingServer:
            def __init__(self, error):
                self._error = error

            def poll(self):
                raise self._error

        output = io.StringIO()
        with redirect_stdout(output):
            code.poll_server(FailingServer(OSError(errno.EPIPE, None)), "HTTPS")
            code.poll_server(
                FailingServer(OSError(-30592, "MBEDTLS_ERR_SSL_FATAL_ALERT_MESSAGE")),
                "HTTPS",
            )
            code.poll_server(
                FailingServer(OSError(None, "MBEDTLS_ERR_SSL_PEER_CLOSE_NOTIFY")),
                "HTTPS",
            )

        printed = output.getvalue()
        self.assertIn(f"Ignoring transient HTTPS error: errno {errno.EPIPE}", printed)
        self.assertIn(
            "Ignoring transient HTTPS error: MBEDTLS_ERR_SSL_FATAL_ALERT_MESSAGE, errno -30592",
            printed,
        )
        self.assertIn(
            "Ignoring transient HTTPS error: MBEDTLS_ERR_SSL_PEER_CLOSE_NOTIFY",
            printed,
        )

        with self.assertRaises(OSError) as context:
            code.poll_server(FailingServer(OSError(errno.ENOMEM, "Out of memory")), "HTTP")
        self.assertEqual(context.exception.errno, errno.ENOMEM)

        with self.assertRaises(RuntimeError):
            code.poll_server(FailingServer(RuntimeError("handler bug")), "HTTP")

    def test_load_wifi_credentials_validates_environment_variables(self):
        code, _ = load_code_module()

        with mock.patch.dict(
            os.environ,
            {"CIRCUITPY_WIFI_SSID": "home-wifi", "CIRCUITPY_WIFI_PASSWORD": "secret"},
            clear=True,
        ):
            self.assertEqual(code.load_wifi_credentials(), ("home-wifi", "secret"))

        with mock.patch.dict(os.environ, {"CIRCUITPY_WIFI_SSID": "home-wifi"}, clear=True):
            with self.assertRaises(ValueError) as context:
                code.load_wifi_credentials()
            self.assertIn("CIRCUITPY_WIFI_PASSWORD", str(context.exception))
            self.assertIn("settings.toml", str(context.exception))

        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ValueError) as context:
                code.load_wifi_credentials()
            message = str(context.exception)
            self.assertIn("CIRCUITPY_WIFI_SSID", message)
            self.assertIn("CIRCUITPY_WIFI_PASSWORD", message)
            self.assertIn("settings.toml", message)

    def test_index_returns_plain_text_board_greeting(self):
        code, _ = load_code_module()
        fake_uname = types.SimpleNamespace(
            machine="Raspberry Pi Pico W with rp2040",
            version="11.0.0",
        )
        sentinel_request = object()

        with mock.patch.object(code.os, "uname", return_value=fake_uname):
            response = code.index(sentinel_request)

        self.assertIs(response.request, sentinel_request)
        self.assertEqual(response.content_type, "text/plain")
        self.assertEqual(
            response.body,
            "Hello from Raspberry Pi Pico W with rp2040 running CircuitPython 11.0.0!\n",
        )

    def test_main_starts_mdns_http_https_servers_and_handles_transient_poll_errors(self):
        code, stubs = load_code_module()
        server_class = stubs["adafruit_httpserver"].Server

        original_start = server_class.start

        def start_with_scripted_polls(server_instance, host, port=5000):
            original_start(server_instance, host, port=port)
            if server_instance.https:
                server_instance.poll_actions = [
                    OSError(errno.EPIPE, None),
                    StopIteration("exit loop"),
                ]
            else:
                server_instance.poll_actions = [
                    OSError(errno.ECONNRESET, None),
                    "no_request",
                ]

        output = io.StringIO()
        with (
            mock.patch.dict(
                os.environ,
                {"CIRCUITPY_WIFI_SSID": "home-wifi", "CIRCUITPY_WIFI_PASSWORD": "secret"},
                clear=True,
            ),
            mock.patch.object(server_class, "start", start_with_scripted_polls),
            redirect_stdout(output),
        ):
            with self.assertRaises(StopIteration):
                code.main()

        radio = stubs["wifi"].radio
        self.assertEqual(radio.hostname, "picow")
        self.assertEqual(radio.connected_with, ("home-wifi", "secret"))

        mdns_instances = stubs["mdns"].Server.instances
        self.assertEqual(len(mdns_instances), 1)
        self.assertEqual(mdns_instances[0].hostname, "picow")
        self.assertEqual(
            mdns_instances[0].advertised_services,
            [("_http", "_tcp", 80), ("_https", "_tcp", 443)],
        )

        self.assertEqual(len(server_class.instances), 2)
        http_server, https_server = server_class.instances
        self.assertFalse(http_server.https)
        self.assertEqual(http_server.started_on, ("192.0.2.10", 80))
        self.assertIs(http_server.routes["/"], code.index)

        self.assertTrue(https_server.https)
        self.assertEqual(https_server.certfile, "certificates/certificate-chain.pem")
        self.assertEqual(https_server.keyfile, "certificates/key.pem")
        self.assertEqual(https_server.started_on, ("192.0.2.10", 443))
        self.assertIs(https_server.routes["/"], code.index)

        printed = output.getvalue()
        self.assertIn("https://picow.local", printed)
        self.assertIn(f"Ignoring transient HTTP error: errno {errno.ECONNRESET}", printed)
        self.assertIn(f"Ignoring transient HTTPS error: errno {errno.EPIPE}", printed)


if __name__ == "__main__":
    unittest.main()
