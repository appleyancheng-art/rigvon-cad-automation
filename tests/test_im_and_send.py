"""Test switching macOS input source to ABC and sending (load ...) to AutoCAD."""
import ctypes
import subprocess
import time
from pathlib import Path

carbon = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")

cf.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
cf.CFStringCreateWithCString.restype = ctypes.c_void_p
cf.CFArrayGetCount.argtypes = [ctypes.c_void_p]
cf.CFArrayGetCount.restype = ctypes.c_long
cf.CFArrayGetValueAtIndex.argtypes = [ctypes.c_void_p, ctypes.c_long]
cf.CFArrayGetValueAtIndex.restype = ctypes.c_void_p
cf.CFStringGetCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
cf.CFStringGetCString.restype = ctypes.c_bool
cf.CFRelease.argtypes = [ctypes.c_void_p]

carbon.TISCopyCurrentKeyboardInputSource.restype = ctypes.c_void_p
carbon.TISCreateInputSourceList.argtypes = [ctypes.c_void_p, ctypes.c_bool]
carbon.TISCreateInputSourceList.restype = ctypes.c_void_p
carbon.TISGetInputSourceProperty.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
carbon.TISGetInputSourceProperty.restype = ctypes.c_void_p
carbon.TISSelectInputSource.argtypes = [ctypes.c_void_p]
carbon.TISSelectInputSource.restype = ctypes.c_int32

kCFStringEncodingUTF8 = 0x08000100
kTISPropertyInputSourceID = ctypes.c_void_p.in_dll(carbon, "kTISPropertyInputSourceID")


def cfstr_to_py(s_ptr: int) -> str:
    if not s_ptr:
        return ""
    buf = ctypes.create_string_buffer(512)
    if cf.CFStringGetCString(s_ptr, buf, 512, kCFStringEncodingUTF8):
        return buf.value.decode("utf-8", errors="replace")
    return ""


def get_current_source() -> tuple[int, str]:
    src = carbon.TISCopyCurrentKeyboardInputSource()
    sid = cfstr_to_py(carbon.TISGetInputSourceProperty(src, kTISPropertyInputSourceID))
    return src, sid


def select_abc() -> bool:
    arr = carbon.TISCreateInputSourceList(None, False)
    count = cf.CFArrayGetCount(arr)
    ok = False
    for i in range(count):
        src = cf.CFArrayGetValueAtIndex(arr, i)
        sid = cfstr_to_py(carbon.TISGetInputSourceProperty(src, kTISPropertyInputSourceID))
        if sid in ("com.apple.keylayout.ABC", "com.apple.keylayout.US"):
            res = carbon.TISSelectInputSource(src)
            print(f"Selected {sid}, status={res}")
            ok = (res == 0)
            break
    cf.CFRelease(arr)
    return ok


def main() -> None:
    prev_src, prev_id = get_current_source()
    print("Current input source:", prev_id)
    select_abc()
    time.sleep(0.2)

    done = Path.home() / ".acmcp" / "done"
    out = Path.home() / ".acmcp" / "out.txt"
    done.unlink(missing_ok=True)
    out.unlink(missing_ok=True)

    lsp = str(Path.home() / ".acmcp" / "run.lsp")
    cmd = f'(load "{lsp}")'
    escaped = cmd.replace("\\", "\\\\").replace('"', '\\"')

    subprocess.run([
        "osascript",
        "-e", 'tell application id "com.autodesk.AutoCAD2026" to activate',
        "-e", "delay 0.3",
        "-e", 'tell application "System Events" to key code 53',
        "-e", 'tell application "System Events" to key code 53',
        "-e", "delay 0.1",
        "-e", f'tell application "System Events" to keystroke "{escaped}"',
        "-e", 'tell application "System Events" to key code 36',
    ], check=True)

    t0 = time.time()
    while time.time() - t0 < 8.0:
        if done.exists():
            print(f"SUCCESS in {time.time() - t0:.2f}s! out.txt ->", out.read_text())
            break
        time.sleep(0.2)
    else:
        print("TIMEOUT waiting for done")

    if prev_src:
        carbon.TISSelectInputSource(prev_src)
        cf.CFRelease(prev_src)


if __name__ == "__main__":
    main()
