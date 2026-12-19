import os
import pathlib
import stat
import subprocess
import tempfile
import unittest

REPOSITORY_ROOT = pathlib.Path(__file__).resolve().parent.parent
DEPLOY_SCRIPT = REPOSITORY_ROOT / "scripts" / "deploy.sh"
REPL_SCRIPT = REPOSITORY_ROOT / "scripts" / "repl.sh"


def write_executable(path: pathlib.Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


class TestScripts(unittest.TestCase):
    def test_deploy_script_installs_requirements_syncs_src_and_preserves_settings(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary_root = pathlib.Path(temporary_directory)
            device_directory = temporary_root / "CIRCUITPY"
            library_directory = device_directory / "lib"
            library_directory.mkdir(parents=True)

            (device_directory / "settings.toml").write_text(
                'CIRCUITPY_WIFI_SSID = "keep"\n',
                encoding="utf-8",
            )
            (device_directory / "boot_out.txt").write_text(
                "Adafruit CircuitPython 11.0.0\n",
                encoding="utf-8",
            )
            (library_directory / "existing.mpy").write_bytes(b"existing-lib")
            (device_directory / "stale.py").write_text("remove me\n", encoding="utf-8")

            fake_bin = temporary_root / "bin"
            fake_bin.mkdir()
            circup_log = temporary_root / "circup.log"
            write_executable(
                fake_bin / "circup",
                f"#!/usr/bin/env bash\nprintf '%s\\n' \"$@\" > \"{circup_log}\"\n",
            )

            environment = os.environ.copy()
            environment["PATH"] = f"{fake_bin}:{environment['PATH']}"
            environment["CIRCUITPY_DEVICE_PATH"] = str(device_directory)

            result = subprocess.run(
                [str(DEPLOY_SCRIPT)],
                cwd=temporary_directory,
                env=environment,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

            circup_arguments = circup_log.read_text(encoding="utf-8").splitlines()
            self.assertEqual(
                circup_arguments,
                [
                    "--path",
                    str(device_directory),
                    "install",
                    "--requirement",
                    str(REPOSITORY_ROOT / "requirements.txt"),
                ],
            )
            self.assertTrue((device_directory / "code.py").is_file())
            self.assertEqual(
                (device_directory / "certificates" / "certificate-chain.pem").read_bytes(),
                (REPOSITORY_ROOT / "src" / "certificates" / "certificate-chain.pem").read_bytes(),
            )
            self.assertEqual(
                (device_directory / "certificates" / "key.pem").read_bytes(),
                (REPOSITORY_ROOT / "src" / "certificates" / "key.pem").read_bytes(),
            )
            self.assertFalse((device_directory / "stale.py").exists())
            self.assertEqual(
                (device_directory / "settings.toml").read_text(encoding="utf-8"),
                'CIRCUITPY_WIFI_SSID = "keep"\n',
            )
            self.assertEqual(
                (device_directory / "boot_out.txt").read_text(encoding="utf-8"),
                "Adafruit CircuitPython 11.0.0\n",
            )
            self.assertEqual((library_directory / "existing.mpy").read_bytes(), b"existing-lib")

            circup_log.unlink()
            skip_result = subprocess.run(
                [str(DEPLOY_SCRIPT), "--skip-deps"],
                cwd=temporary_directory,
                env=environment,
                capture_output=True,
                text=True,
            )
            self.assertEqual(skip_result.returncode, 0, skip_result.stdout + skip_result.stderr)
            self.assertFalse(circup_log.exists())

    def test_deploy_script_rejects_missing_device_and_unknown_options(self):
        environment = os.environ.copy()
        environment["CIRCUITPY_DEVICE_PATH"] = "/nonexistent/circuitpy-test-drive"

        missing = subprocess.run(
            [str(DEPLOY_SCRIPT), "--skip-deps"],
            env=environment,
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("CIRCUITPY_DEVICE_PATH", missing.stderr)

        unknown = subprocess.run(
            [str(DEPLOY_SCRIPT), "--unknown"],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(unknown.returncode, 0)
        self.assertIn("Unknown option", unknown.stderr)

    def test_repl_script_selects_explicit_or_env_device_and_validates_inputs(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary_root = pathlib.Path(temporary_directory)
            fake_device = temporary_root / "tty.usbmodem101"
            fake_device.write_text("", encoding="utf-8")

            fake_bin = temporary_root / "bin"
            fake_bin.mkdir()
            screen_log = temporary_root / "screen.log"
            write_executable(
                fake_bin / "screen",
                f"#!/usr/bin/env bash\nprintf '%s\\n' \"$@\" > \"{screen_log}\"\n",
            )

            environment = os.environ.copy()
            environment["PATH"] = f"{fake_bin}:{environment['PATH']}"

            argument_result = subprocess.run(
                [str(REPL_SCRIPT), str(fake_device)],
                env=environment,
                capture_output=True,
                text=True,
            )
            self.assertEqual(argument_result.returncode, 0, argument_result.stderr)
            self.assertEqual(
                screen_log.read_text(encoding="utf-8").splitlines(),
                ["-D", "-R", "-S", "circuitpython", str(fake_device), "115200"],
            )

            screen_log.unlink()
            environment["CIRCUITPY_SERIAL_DEVICE"] = str(fake_device)
            environment_result = subprocess.run(
                [str(REPL_SCRIPT)],
                env=environment,
                capture_output=True,
                text=True,
            )
            self.assertEqual(environment_result.returncode, 0, environment_result.stderr)
            self.assertEqual(
                screen_log.read_text(encoding="utf-8").splitlines(),
                ["-D", "-R", "-S", "circuitpython", str(fake_device), "115200"],
            )

            help_result = subprocess.run(
                [str(REPL_SCRIPT), "--help"],
                env=environment,
                capture_output=True,
                text=True,
            )
            self.assertEqual(help_result.returncode, 0)
            self.assertIn("CIRCUITPY_SERIAL_DEVICE", help_result.stdout)

            missing_result = subprocess.run(
                [str(REPL_SCRIPT), str(temporary_root / "missing-device")],
                env=environment,
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(missing_result.returncode, 0)
            self.assertIn("Could not find serial device", missing_result.stderr)

            too_many_result = subprocess.run(
                [str(REPL_SCRIPT), str(fake_device), "extra"],
                env=environment,
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(too_many_result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
