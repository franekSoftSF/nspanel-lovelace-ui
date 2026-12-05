# Tests of the Tasmota Berry driver (tasmota/autoexec.be) in the Berry interpreter of Tasmota.
#   docker run --rm -v "$PWD:/repo" berry-tasmota16 ./berry /repo/tests_berry/run.be
# Exit code 1 when a test fails.
import sys
sys.path().push("/repo/tests_berry")
import global
import string
def load_file(name)   # Tasmota defines load(); plain Berry has compile()
    var fh = open(name) var src = fh.read() fh.close()
    compile(src)()
end
global.load_file = load_file
load_file("/repo/tests_berry/mocks.be")

var failures = 0
var passed = 0
def check(name, cond, detail)
    if cond
        passed += 1
    else
        failures += 1
        print("FAIL " + name + (detail != nil ? ": " + str(detail) : ""))
    end
end

def frame(payload)   # what the display sends: 55 BB len(2) payload crc(2)
    return global.nextion.encode(payload)
end

def tft(n)           # n bytes of test firmware
    var b = bytes()
    for i: 0 .. n - 1 b.add(i % 251, 1) end
    return b
end

def written(ser)     # all bytes written to one serial port
    var b = bytes()
    for x: ser.tx b += x end
    return b
end

# --- protocol ------------------------------------------------------------------------------------
var nx = global.reset_driver()
check("crc16 modbus", nx.crc16(bytes().fromstring("123456789")) == 0x4B37, nx.crc16(bytes().fromstring("123456789")))
global.tasmota.exec("CustomSend", 0, "time~12:00")
var sent = global.serials[0].tx[-1]
check("CustomSend frame", sent[0..1] == bytes("55BB") && sent.get(2, 2) == 10 && sent[4..13].asstring() == "time~12:00",
      sent)
check("CustomSend crc", sent.get(14, 2) == nx.crc16(sent[0..13]))
global.tasmota.exec("Nextion", 0, "page 0")
check("Nextion command", global.serials[0].tx[-1] == bytes().fromstring("page 0") + bytes("FFFFFF"))

# Two events in one serial read keep their order (the integration needs pageOpenDetail before buttonPress2).
global.tasmota.results = []
global.serials[0].rx.push(frame("event,startup,55,eu") + frame("event,renderCurrentPage"))
nx.every_100ms()
check("two frames in one read", size(global.tasmota.results) == 2, global.tasmota.results)
check("frame order kept", size(global.tasmota.results) == 2 &&
      global.tasmota.results[0] == '{"CustomRecv":"event,startup,55,eu"}' &&
      global.tasmota.results[1] == '{"CustomRecv":"event,renderCurrentPage"}', global.tasmota.results)

# The display's startup sequence (before the custom protocol) answers recmod=1.
global.serials[0].rx.push(bytes("000000FFFFFF88FFFFFF"))
nx.every_100ms()
check("screen init", global.serials[0].tx[-1] == bytes().fromstring("recmod=1") + bytes("FFFFFF"))

global.tasmota.exec("GetDriverVersion", 0, "")
check("driver version", string.find(global.tasmota.results[-1], '"nlui_driver_version"') >= 0, global.tasmota.results[-1])

# --- flashing ----------------------------------------------------------------------------------
def start_flash(size_, extra)
    var nx = global.reset_driver()
    global.http_server = {"body": tft(size_)}
    for k: extra != nil ? extra.keys() : [] global.http_server[k] = extra[k] end
    global.tasmota.exec("FlashNextion", 0, "http://192.168.1.10:8123/api/nspanel_lovelace_ui/firmware/tok/eu.tft")
    return nx
end

def display_says(nx, b)          # the display answers on the serial port in use now
    global.serials[-1].rx.push(b)
    nx.every_100ms()
end

# Full flash: comok -> whmi-wris at 921600 baud, then 0x05 for every 4 KiB block.
nx = start_flash(10000)
var req = global.http_requests[0]
check("http request", req["host"] == "192.168.1.10" && req["port"] == 8123 &&
      string.find(req["request"], "GET /api/nspanel_lovelace_ui/firmware/tok/eu.tft HTTP/1.0") == 0, req)
check("flash size from Content-Length", nx.flash_size == 10000, nx.flash_size)
check("connect sequence", nx.flash_mode == 1)
display_says(nx, bytes().fromstring("comok 2,30614-0,NX4832F035_011R,163,61488,DE6064B7E70C6A52,16777216") + bytes("FFFFFF"))
check("upload command", string.find(global.logs[-1], "") >= 0 &&
      global.serials[0].tx[-1] == bytes().fromstring("whmi-wris 10000,921600,res0") + bytes("FFFFFF"), global.serials[0].tx[-1])
check("high speed port", size(global.serials) == 2 && global.serials[0].closed && global.serials[1].baud == 921600)
var acks = 0
while nx.flash_mode == 1 && acks < 10
    display_says(nx, bytes("05"))
    acks += 1
end
check("whole file written", written(global.serials[1]) == tft(10000), size(written(global.serials[1])))
check("blocks of 4 KiB", size(global.serials[1].tx) == 3 && size(global.serials[1].tx[0]) == 4096)
check("flash complete reported", string.find(global.tasmota.results[-1], '"complete": 100') >= 0, global.tasmota.results[-1])
check("back to 115200", size(global.serials) == 3 && global.serials[2].baud == 115200 && nx.flash_mode == 0)
check("log levels", size(global.bad_log_levels) == 0, global.bad_log_levels)

# Resume: the display asks for an offset (0x08 + 4 bytes) -> HTTP Range request, data from there.
nx = start_flash(12000)
display_says(nx, bytes().fromstring("comok 2,x") + bytes("FFFFFF"))
display_says(nx, bytes("08"))
var off = bytes()
off.add(8192, 4)
display_says(nx, off)
check("range request", size(global.http_requests) == 2 &&
      string.find(global.http_requests[1]["request"], "Range: bytes=8192-") >= 0, global.http_requests)
while nx.flash_mode == 1 && acks < 30
    display_says(nx, bytes("05"))
    acks += 1
end
check("resumed data", written(global.serials[1]) == tft(12000)[8192..], size(written(global.serials[1])))

# Interrupted download: the connection drops after 5000 bytes; the flash does not crash, and the
# display can ask for the rest (offset) - the driver then opens the URL again with a Range.
nx = start_flash(12000, {"drop_after": 5000})
display_says(nx, bytes().fromstring("comok 2,x") + bytes("FFFFFF"))
display_says(nx, bytes("05"))
display_says(nx, bytes("05"))
check("partial download written", size(written(global.serials[1])) == 5000, size(written(global.serials[1])))
display_says(nx, bytes("08"))
off = bytes()
off.add(5000, 4)
display_says(nx, off)
while nx.flash_mode == 1 && acks < 60
    display_says(nx, bytes("05"))
    acks += 1
end
check("resume after a dropped download", written(global.serials[1]) == tft(12000), size(written(global.serials[1])))

# Download errors are reported to Home Assistant (update entity) and nothing is flashed.
nx = start_flash(100, {"status": "404 Not Found"})
check("http error reported", string.find(global.tasmota.results[-1], '"error":"download failed') >= 0, global.tasmota.results)
check("no flash after http error", nx.flash_mode == 0)
nx = start_flash(100, {"silent": true})
check("no response reported", string.find(global.tasmota.results[-1], "no response") >= 0, global.tasmota.results)
check("no flash without response", nx.flash_mode == 0)

# Driver update: a .tapp URL is fetched, then Tasmota restarts.
nx = global.reset_driver()
global.tasmota.exec("UpdateDriverVersion", 0, "http://192.168.1.10:8123/x/nsp-lovelace-driver.tapp")
check("tapp update", global.tasmota.commands == ["urlfetch http://192.168.1.10:8123/x/nsp-lovelace-driver.tapp nsp-lovelace-driver.tapp",
                                                  "Restart 1"], global.tasmota.commands)

print(string.format("berry driver tests: %d passed, %d failed", passed, failures))
if failures > 0 import os os.exit(1) end
