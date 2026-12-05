# Mocks of the Tasmota Berry API used by tasmota/autoexec.be, for the plain Berry interpreter
# built from Tasmota's lib/libesp32/berry (see tests_berry/README.md).
import global
import string

# --- log ------------------------------------------------------------------------------------------
global.logs = []
global.bad_log_levels = []
global.log = def (msg, level)
    if level != nil && (type(level) != 'int' || level < 0 || level > 4)
        global.bad_log_levels.push([msg, level])
    end
    global.logs.push(str(msg))
end

# --- Driver: base class of Tasmota drivers (every_100ms etc. are called by Tasmota) -------------
class Driver end
global.Driver = Driver

# --- serial (the display) ---------------------------------------------------------------------
class MockSerial
    static SERIAL_8N1 = 3
    var rx, tx, baud, closed
    def init(rx_pin, tx_pin, baud, mode)
        self.rx = []
        self.tx = []
        self.baud = baud
        self.closed = false
        global.serials.push(self)
    end
    def write(b) self.tx.push(b) end
    def available() return size(self.rx) > 0 ? size(self.rx[0]) : 0 end
    def read()
        if size(self.rx) > 0 return self.rx.pop(0) end
        return bytes()
    end
    def deinit() self.closed = true end
end
global.serials = []
global.serial = MockSerial

# --- tcpclient (the HTTP server of Home Assistant) ----------------------------------------------
# server: {"status": "200 OK", "body": bytes, "silent": bool, "drop_after": int}
global.http_server = {}
global.http_requests = []
class MockTcp
    var data, pos, open, limit
    def init() self.data = bytes() self.pos = 0 self.open = false self.limit = -1 end
    def connect(host, port)
        self.open = true
        global.http_requests.push({"host": host, "port": port})
    end
    def connected() return self.open && (self.pos < size(self.data)) end
    def write(req)
        global.http_requests[-1]["request"] = req
        var srv = global.http_server
        if srv.find("silent") self.data = bytes() return end
        var body = srv["body"]
        var start = 0
        var i = string.find(req, "Range: bytes=")
        if i >= 0
            var rest = req[i + 13..]
            start = int(rest[0..string.find(rest, "-") - 1])
        end
        var status = start > 0 ? "206 Partial Content" : srv.find("status", "200 OK")
        var part = start > 0 ? body[start..] : body
        var head = "HTTP/1.0 " + status + "\r\nContent-Type: application/octet-stream\r\n" +
                   string.format("Content-Length: %d\r\n\r\n", size(part))
        self.data = bytes().fromstring(head) + part
        self.pos = 0
        if srv.find("drop_after") && start == 0
            self.limit = size(head) + srv["drop_after"]
        end
    end
    def available()
        var end_ = self.limit >= 0 ? self.limit : size(self.data)
        return end_ - self.pos > 0 ? end_ - self.pos : 0
    end
    def readbytes(n)
        var avail = self.available()
        if n == nil || n > avail n = avail end
        var out = self.data[self.pos..self.pos + n - 1]
        if n == 0 out = bytes() end
        self.pos += n
        if self.limit >= 0 && self.pos >= self.limit self.open = false end
        return out
    end
end
global.tcpclient = MockTcp

class MockWebclient
    def begin(url) end
    def GET() return 200 end
    def write_file(f) return 1 end
end
global.webclient = MockWebclient

# --- tasmota ----------------------------------------------------------------------------------
class MockTasmota
    var drivers, cmds, results, commands, clock, timers
    def init() self.reset() end
    def reset()
        self.drivers = []
        self.cmds = {}
        self.results = []
        self.commands = []
        self.clock = 0
    end
    def add_driver(d) self.drivers.push(d) end
    def add_cmd(name, f) self.cmds[name] = f end
    def publish_result(payload, subtopic) self.results.push(payload) end
    def delay(ms) self.clock += ms end
    def yield() end
    def millis() self.clock += 10 return self.clock end
    def cmd(c) self.commands.push(c) end
    def set_timer(ms, f) f() end
    def resp_cmnd_done() end
    def urlfetch(url, file) self.commands.push("urlfetch " + url + " " + file) return 1 end
    # run a command like the console: FlashNextion <url>
    def exec(name, idx, payload) self.cmds[name](name, idx, payload, nil) end
end
global.tasmota = MockTasmota()

# --- helpers ------------------------------------------------------------------------------------
global.DRIVER = "/repo/tasmota/autoexec.be"
global.reset_driver = def ()
    global.tasmota.reset()
    global.serials = []
    global.logs = []
    global.bad_log_levels = []
    global.http_server = {}
    global.http_requests = []
    global.load_file(global.DRIVER)
    return global.nextion
end
