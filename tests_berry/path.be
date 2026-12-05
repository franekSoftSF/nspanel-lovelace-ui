# Mock of Tasmota's `path` module (file system of the ESP32): no files by default.
var path = module("path")
path.exists = def (name) return false end
path.remove = def (name) return true end
return path
