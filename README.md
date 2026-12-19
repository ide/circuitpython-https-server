# CircuitPython HTTPS Web Server (for Raspberry Pi Pico W)

This is an example HTTPS web server written for [CircuitPython 11](https://circuitpython.org/) on a [Raspberry Pi Pico W](https://www.raspberrypi.com/documentation/microcontrollers/raspberry-pi-pico.html#raspberry-pi-pico-w-and-pico-wh) (or Pico 2 W). It runs both an HTTP server on port 80 and an HTTPS server on port 443 using `adafruit_httpserver`'s built-in TLS support and advertises `picow.local` over mDNS.

## Getting started

1. Install CircuitPython 11 on your Pico W and follow [Adafruit's guide to connecting your Pico W to Wi-Fi](https://learn.adafruit.com/pico-w-wifi-with-circuitpython/overview). Make sure you can run the basic Wi-Fi test successfully.

2. Add your Wi-Fi credentials to `settings.toml` on the `CIRCUITPY` drive:

   ```toml
   CIRCUITPY_WIFI_SSID = "your-network-name"
   CIRCUITPY_WIFI_PASSWORD = "your-network-password"
   ```

3. Clone this repository to your computer:

   ```sh
   git clone https://github.com/ide/circuitpython-https-server.git
   ```

4. Optional: generate your own self-signed ECDSA P-384 TLS certificate and private key (defaults to `picow.local` in `src/certificates/`):

   ```sh
   ./scripts/generate-single-certificate.sh
   ```

   Pass a custom hostname (such as `kitchen.local`) as the first argument if you change `HOSTNAME` in `src/code.py`.

5. Deploy `src/` and install the dependency pinned in `requirements.txt` onto your `CIRCUITPY` drive. On macOS and Linux, run `scripts/deploy.sh` with [`rsync`](https://formulae.brew.sh/formula/rsync) and [`circup`](https://github.com/adafruit/circup) installed:

   ```sh
   ./scripts/deploy.sh
   ```

   `scripts/deploy.sh` preserves an existing `settings.toml` on the device unless you create `src/settings.toml` locally. Pass `--skip-deps` to skip `circup` when iterating on `src/code.py`, or set `CIRCUITPY_DEVICE_PATH` if your `CIRCUITPY` drive is mounted in a non-standard location. On other systems, copy the contents of `src/` to `CIRCUITPY` and run `circup install --requirement requirements.txt`.

6. Connect to your Pico W's serial console. See [Adafruit's guide](https://learn.adafruit.com/welcome-to-circuitpython/kattni-connecting-to-the-serial-console), or on macOS and Linux run:

   ```sh
   ./scripts/repl.sh
   ```

   Pass a serial device path or set `CIRCUITPY_SERIAL_DEVICE` if multiple devices are connected. Reload CircuitPython by pressing Ctrl-C followed by Ctrl-D in the console.

7. The program prints the server's HTTP and HTTPS URLs using both the Pico W's local IP address (for example, `https://192.168.1.2`) and its mDNS hostname (`https://picow.local`).

8. Verify the HTTPS endpoint against the self-signed certificate:

   ```sh
   curl --cacert src/certificates/certificate-chain.pem https://picow.local
   ```

   You should receive a plain text response identifying your board and CircuitPython version (for example, `Hello from Raspberry Pi Pico W with rp2040 running CircuitPython 11.0.0!`). If you connect by IP address instead of `picow.local`, pass `--insecure` because the certificate's Subject Alternative Name covers `picow.local`.

## Why HTTPS for Pico W? (A better user experience for IoT web apps)

In the context of a Pico W serving content to your local network, the main motivation for HTTPS is to enable [web browser features limited to secure contexts](https://developer.mozilla.org/en-US/docs/Web/Security/Secure_Contexts/features_restricted_to_secure_contexts). These include [Service Workers](https://developer.mozilla.org/en-US/docs/Web/API/Service_Worker_API), which are needed to implement websites that work offline or use push notifications, two common features you might want in an IoT application.

Imagine you're at home and you visit your Pico W's homepage from your web browser. You add the web app to your home screen and your phone presents the web app somewhat like a native app with a home screen icon and its own entry in the task switcher. The web app lets you subscribe to push notifications from your Pico that you'll receive even when you're away from home. And, the web app also loads in "offline" mode when you're away from home and can't connect to your Pico. This is what the user experience should be like for private, web-based IoT applications.

The secondary motivation for HTTPS is security. The threat model of your Pico W accessed from your local network is different from that of a web server accessed from the internet. Your Pico W is already protected by your router and only trusted devices with your Wi-Fi password or physical Ethernet connections can access it. However, defense in depth is a good security principle and HTTPS prevents even your trusted devices from sniffing or tampering with traffic to your Pico W.

## Goals and non-goals

The main goal of this repository is to show how to set up a web server that serves content over HTTPS and runs with CircuitPython 11 on a Raspberry Pi Pico W. It is intended for a small, private home network. It uses a self-signed certificate and requires trusting that certificate (or a local CA certificate) on client devices.

There are also several non-goals of this repository, which help keep its scope small. The repository provides an example, not a Python package. The example server targets the Pico W (and Pico 2 W) rather than every board CircuitPython supports, though it may work on other Wi-Fi boards with native `ssl` and `mdns` support.

## Things to be aware of

- **Certificate algorithm and security:** This repository uses a self-signed ECDSA P-384 (`secp384r1`, SHA-384) certificate with an X.509 v3 Subject Alternative Name (`DNS:picow.local`) and `extendedKeyUsage=serverAuth` (TLS Web Server Authentication), replacing the original RSA-1024 certificate so modern TLS clients, Apple platforms (macOS and iOS), and CircuitPython 11's mbedTLS stack accept it. Because the example private key in `src/certificates/key.pem` is committed to this public repository, regenerate your own certificate and key with `scripts/generate-single-certificate.sh` before using it on your network.
- **TLS handshake latency:** TLS handshakes on microcontrollers are slower than plain HTTP requests. Hardware latency for ECDSA P-384 under CircuitPython 11 depends on your board (such as a Pico W or Pico 2 W) and TLS cipher suite, so measure response times directly on your target hardware.
