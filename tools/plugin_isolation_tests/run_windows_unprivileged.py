"""Run the Windows isolation harness with a non-administrative token on CI."""
import ctypes
from ctypes import wintypes
import os
import subprocess
import sys

if os.name != "nt":
    raise SystemExit("Windows is required")
if os.environ.get("GITHUB_ACTIONS") != "true":
    raise SystemExit("This helper runs only on a disposable GitHub Actions runner")

if len(sys.argv) > 1 and sys.argv[1] == "--child":
    if ctypes.windll.shell32.IsUserAnAdmin():
        raise SystemExit("Refusing to run isolation probes with administrator rights")
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    advapi.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                           wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    advapi.GetSidSubAuthorityCount.argtypes = [ctypes.c_void_p]
    advapi.GetSidSubAuthorityCount.restype = ctypes.POINTER(ctypes.c_ubyte)
    advapi.GetSidSubAuthority.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    advapi.GetSidSubAuthority.restype = ctypes.POINTER(wintypes.DWORD)
    token = wintypes.HANDLE()
    if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), 0x0008, ctypes.byref(token)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        size = wintypes.DWORD()
        advapi.GetTokenInformation(token, 25, None, 0, ctypes.byref(size))
        data = ctypes.create_string_buffer(size.value)
        if not advapi.GetTokenInformation(token, 25, data, size, ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        sid = ctypes.cast(data, ctypes.POINTER(ctypes.c_void_p))[0]
        count = advapi.GetSidSubAuthorityCount(sid).contents.value
        integrity = advapi.GetSidSubAuthority(sid, count - 1).contents.value
        if integrity > 0x2000:
            raise SystemExit("Refusing to run isolation probes above medium integrity")

        class Luid(ctypes.Structure):
            _fields_ = [("low", wintypes.DWORD), ("high", wintypes.LONG)]
        class LuidAttributes(ctypes.Structure):
            _fields_ = [("luid", Luid), ("attributes", wintypes.DWORD)]
        advapi.GetTokenInformation(token, 3, None, 0, ctypes.byref(size))
        privileges = ctypes.create_string_buffer(size.value)
        if not advapi.GetTokenInformation(token, 3, privileges, size, ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        count = ctypes.cast(privileges, ctypes.POINTER(wintypes.DWORD))[0]
        entries = ctypes.cast(ctypes.addressof(privileges) + ctypes.sizeof(wintypes.DWORD),
                              ctypes.POINTER(LuidAttributes))
        advapi.LookupPrivilegeNameW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(Luid),
                                               wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        for index in range(count):
            if not entries[index].attributes & 2:
                continue
            length = wintypes.DWORD(256)
            name = ctypes.create_unicode_buffer(length.value)
            if not advapi.LookupPrivilegeNameW(None, ctypes.byref(entries[index].luid), name, ctypes.byref(length)):
                raise ctypes.WinError(ctypes.get_last_error())
            if name.value != "SeChangeNotifyPrivilege":
                raise SystemExit("Refusing enabled privilege: " + name.value)
    finally:
        kernel.CloseHandle(token)
    print("Harness process runs without administrator rights at medium integrity or lower", flush=True)
    import runpy
    sys.argv = sys.argv[2:]
    runpy.run_path(sys.argv[0], run_name="__main__")
    raise SystemExit(0)

kernel = ctypes.WinDLL("kernel32", use_last_error=True)
advapi = ctypes.WinDLL("advapi32", use_last_error=True)

class StartupInfo(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD), ("reserved", wintypes.LPWSTR),
        ("desktop", wintypes.LPWSTR), ("title", wintypes.LPWSTR),
        ("x", wintypes.DWORD), ("y", wintypes.DWORD),
        ("xsize", wintypes.DWORD), ("ysize", wintypes.DWORD),
        ("xchars", wintypes.DWORD), ("ychars", wintypes.DWORD),
        ("fill", wintypes.DWORD), ("flags", wintypes.DWORD),
        ("show", wintypes.WORD), ("reserved2size", wintypes.WORD),
        ("reserved2", ctypes.c_void_p), ("stdin", wintypes.HANDLE),
        ("stdout", wintypes.HANDLE), ("stderr", wintypes.HANDLE),
    ]

class ProcessInformation(ctypes.Structure):
    _fields_ = [("process", wintypes.HANDLE), ("thread", wintypes.HANDLE),
                ("pid", wintypes.DWORD), ("tid", wintypes.DWORD)]

kernel.GetCurrentProcess.restype = wintypes.HANDLE
kernel.GetStdHandle.argtypes = [wintypes.DWORD]
kernel.GetStdHandle.restype = wintypes.HANDLE
kernel.CloseHandle.argtypes = [wintypes.HANDLE]
kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
advapi.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
advapi.CreateRestrictedToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                        wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
                                        ctypes.POINTER(wintypes.HANDLE)]
advapi.ConvertStringSidToSidW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p)]
advapi.GetLengthSid.argtypes = [ctypes.c_void_p]
advapi.GetLengthSid.restype = wintypes.DWORD
advapi.SetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
kernel.LocalFree.argtypes = [ctypes.c_void_p]
kernel.LocalFree.restype = ctypes.c_void_p

class MandatoryLabel(ctypes.Structure):
    _fields_ = [("sid", ctypes.c_void_p), ("attributes", wintypes.DWORD)]

advapi.CreateProcessAsUserW.argtypes = [wintypes.HANDLE, wintypes.LPCWSTR, wintypes.LPWSTR,
                                        ctypes.c_void_p, ctypes.c_void_p, wintypes.BOOL,
                                        wintypes.DWORD, ctypes.c_void_p, wintypes.LPCWSTR,
                                        ctypes.POINTER(StartupInfo), ctypes.POINTER(ProcessInformation)]
token = wintypes.HANDLE()
restricted = wintypes.HANDLE()
process = ProcessInformation()
try:
    if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), 0x0001 | 0x0002 | 0x0008 | 0x0080, ctypes.byref(token)):
        raise ctypes.WinError(ctypes.get_last_error())
    if not advapi.CreateRestrictedToken(token, 0x1 | 0x4, 0, None, 0, None, 0, None, ctypes.byref(restricted)):
        raise ctypes.WinError(ctypes.get_last_error())
    medium_sid = ctypes.c_void_p()
    if not advapi.ConvertStringSidToSidW("S-1-16-8192", ctypes.byref(medium_sid)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        label = MandatoryLabel(medium_sid, 0x20)
        if not advapi.SetTokenInformation(restricted, 25, ctypes.byref(label),
                                          ctypes.sizeof(label) + advapi.GetLengthSid(medium_sid)):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        kernel.LocalFree(medium_sid)
    startup = StartupInfo()
    startup.cb = ctypes.sizeof(startup)
    startup.flags = 0x100
    startup.stdin = kernel.GetStdHandle(-10 & 0xFFFFFFFF)
    startup.stdout = kernel.GetStdHandle(-11 & 0xFFFFFFFF)
    startup.stderr = kernel.GetStdHandle(-12 & 0xFFFFFFFF)
    command = ctypes.create_unicode_buffer(subprocess.list2cmdline(
        [sys.executable, os.path.abspath(__file__), "--child", *sys.argv[1:]]))
    if not advapi.CreateProcessAsUserW(restricted, sys.executable, command, None, None, True,
                                       0, None, None, ctypes.byref(startup), ctypes.byref(process)):
        raise ctypes.WinError(ctypes.get_last_error())
    if kernel.WaitForSingleObject(process.process, 0xFFFFFFFF) != 0:
        raise ctypes.WinError(ctypes.get_last_error())
    code = wintypes.DWORD()
    if not kernel.GetExitCodeProcess(process.process, ctypes.byref(code)):
        raise ctypes.WinError(ctypes.get_last_error())
    raise SystemExit(code.value)
finally:
    for handle in (process.thread, process.process, restricted, token):
        if handle:
            kernel.CloseHandle(handle)
