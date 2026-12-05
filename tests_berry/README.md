# Berry driver tests

Tests of the Tasmota Berry driver (`tasmota/autoexec.be`, shipped as `nsp-lovelace-driver.tapp`) in the
Berry interpreter built from Tasmota's own sources (`lib/libesp32/berry`, tag `v16.0.0` by default).
The interpreter has no hardware, so `mocks.be` simulates what the driver uses: `serial` (the display),
`tcpclient` (the HTTP server of Home Assistant), `tasmota`, `webclient`, `log`, `path` and `Driver`.

```bash
docker build -t nspanel-berry -f tests_berry/Dockerfile tests_berry      # once (other Tasmota: --build-arg TASMOTA=v15.4.0)
docker run --rm -v "$PWD:/repo" nspanel-berry                            # exit code 1 if a test fails
```

What `run.be` covers:
- the custom protocol: CRC-16/MODBUS, `CustomSend` and `Nextion` frames, and several frames in one serial read
  (kept in the order the display sent them);
- the display's startup sequence;
- `GetDriverVersion`;
- `FlashNextion`:
  - HTTP request and `Content-Length`;
  - `comok` → `whmi-wris` at 921600 baud;
  - 4 KiB blocks on every `0x05`;
  - the result `complete: 100` and the return to 115200 baud;
  - resume at the offset the display asks for (HTTP `Range`), also after a dropped download;
  - HTTP errors and a server that does not answer, reported as `Flashing.error`;
- the `.tapp` driver update;
- every `log()` level is a number from 0 to 4.

Not covered: real serial timing, the real ESP32 TCP stack and watchdog, MQTT. Those need a real panel
(see HMI/FIRMWARE.md, "Tasmota updates").
