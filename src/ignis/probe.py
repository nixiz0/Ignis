"""Hardware probe: what the machine has, measured, not guessed. Windows, Linux and macOS; NVIDIA, AMD, Intel, Apple."""

from __future__ import annotations

import ctypes
import json
import os
import platform
import re
import shutil
import sys
from pathlib import Path

from ignis.util import gib, run, storage


def _ram() -> dict:
    if sys.platform == "win32":
        class MS(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        m = MS()
        m.dwLength = ctypes.sizeof(MS)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        auto = run(["powershell", "-NoProfile", "-Command",
                    "(Get-CimInstance Win32_ComputerSystem).AutomaticManagedPagefile"]).strip().lower()
        return {"total_gib": gib(m.ullTotalPhys), "free_gib": gib(m.ullAvailPhys),
                "commit_limit_gib": gib(m.ullTotalPageFile), "commit_free_gib": gib(m.ullAvailPageFile),
                "pagefile_system_managed": auto == "true" if auto else None}
    if sys.platform == "darwin":
        total = int(run(["sysctl", "-n", "hw.memsize"]) or 0)
        vm = run(["vm_stat"])
        page = 16384 if platform.machine() == "arm64" else 4096
        free_pages = sum(int(x) for x in re.findall(r"Pages (?:free|inactive|speculative):\s+(\d+)", vm))
        return {"total_gib": gib(total), "free_gib": gib(free_pages * page)}
    info = {}
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            k, v = line.split(":", 1)
            info[k] = int(v.split()[0]) * 1024
    except OSError:
        pass
    return {"total_gib": gib(info.get("MemTotal", 0)), "free_gib": gib(info.get("MemAvailable", 0)),
            "swap_gib": gib(info.get("SwapTotal", 0))}


def _ram_modules() -> list[dict]:
    """Rated vs configured speed: a lower configured speed usually means XMP/EXPO is off (free speed in llama.cpp)."""
    if sys.platform != "win32":
        return []
    txt = run(["powershell", "-NoProfile", "-Command",
               "Get-CimInstance Win32_PhysicalMemory | Select-Object Capacity,Speed,ConfiguredClockSpeed,"
               "Manufacturer,PartNumber | ConvertTo-Json"])
    try:
        rows = json.loads(txt)
    except Exception:
        return []
    rows = rows if isinstance(rows, list) else [rows]
    out = []
    for r in rows:
        part = (r.get("PartNumber") or "").strip()
        # The XMP/EXPO speed is usually printed in the part number (e.g. "...3600C18" -> 3600)
        m = re.search(r"(\d{4})C\d{2}", part) or re.search(r"-(\d{4})-", part)
        xmp = int(m.group(1)) if m and 1600 <= int(m.group(1)) <= 9600 else None
        out.append({"size_gib": gib(int(r.get("Capacity") or 0)), "jedec_mhz": r.get("Speed"),
                    "configured_mhz": r.get("ConfiguredClockSpeed"), "xmp_mhz_from_part_number": xmp,
                    "part": part})
    return out


def _cpu() -> dict:
    name, physical = platform.processor(), None
    if sys.platform == "win32":
        txt = run(["powershell", "-NoProfile", "-Command",
                   "Get-CimInstance Win32_Processor | Select-Object Name,NumberOfCores,NumberOfLogicalProcessors "
                   "| ConvertTo-Json"])
        try:
            d = json.loads(txt)
            d = d[0] if isinstance(d, list) else d
            name, physical = d["Name"].strip(), d["NumberOfCores"]
        except Exception:
            pass
    elif sys.platform == "darwin":
        name = run(["sysctl", "-n", "machdep.cpu.brand_string"]).strip() or name
        physical = int(run(["sysctl", "-n", "hw.physicalcpu"]) or 0) or None
    else:
        try:
            txt = Path("/proc/cpuinfo").read_text()
            m = re.search(r"model name\s*:\s*(.+)", txt)
            name = m.group(1).strip() if m else name
            cores = {(p, c) for p, c in re.findall(r"physical id\s*:\s*(\d+).*?core id\s*:\s*(\d+)", txt, re.S)}
            physical = len(cores) or None
        except OSError:
            pass
    flags = []
    if sys.platform.startswith("linux"):
        try:
            txt = Path("/proc/cpuinfo").read_text()
            m = re.search(r"^flags\s*:\s*(.+)$", txt, re.M)
            have = set(m.group(1).split()) if m else set()
            flags = [f for f in ("avx", "avx2", "avx512f", "fma", "f16c") if f in have]
        except OSError:
            pass
    return {"name": name, "arch": platform.machine(), "physical_cores": physical, "logical_cores": os.cpu_count(),
            "flags": flags}


def _nvidia() -> list[dict]:
    q = run(["nvidia-smi", "--query-gpu=name,memory.total,memory.used,driver_version,pcie.link.gen.max,"
             "power.limit", "--format=csv,noheader,nounits"])
    if not q:
        return []
    header = run(["nvidia-smi"])
    m = re.search(r"CUDA (?:UMD )?Version:\s*([\d.]+)", header)
    cuda = m.group(1) if m else None
    gpus = []
    for line in q.strip().splitlines():
        p = [x.strip() for x in line.split(",")]
        gpus.append({"vendor": "nvidia", "name": p[0], "vram_gib": round(float(p[1]) / 1024, 2),
                     "vram_used_gib": round(float(p[2]) / 1024, 2), "driver": p[3], "cuda_driver_max": cuda,
                     "power_limit_w": p[5] if len(p) > 5 else None})
    procs = run(["nvidia-smi", "--query-compute-apps=process_name,used_memory", "--format=csv,noheader,nounits"])
    heavy = []
    for l in procs.strip().splitlines():
        name, _, mem = l.rpartition(",")
        exe = re.split(r"[\\/]", name.strip())[-1]
        mem = mem.strip()
        # Windows lists every app drawing on screen with [N/A]: only report real VRAM users or known heavy apps
        if (mem.isdigit() and int(mem) >= 300) or re.search(r"obs64|obs\.exe|resolve|blender|premiere|afterfx",
                                                            exe, re.I):
            heavy.append(f"{exe} ({mem} MiB)" if mem.isdigit() else exe)
    if gpus and heavy:
        gpus[0]["compute_processes"] = heavy
    return gpus


def _windows_gpus() -> list[dict]:
    """Every display adapter with its real VRAM (WMI AdapterRAM caps at 4 GB, the registry does not)."""
    ps = (r"$k='HKLM:\SYSTEM\ControlSet001\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}';"
          r"Get-ChildItem $k -ErrorAction SilentlyContinue | ForEach-Object { $p = Get-ItemProperty $_.PSPath "
          r"-ErrorAction SilentlyContinue; if ($p.DriverDesc) { [pscustomobject]@{name=$p.DriverDesc;"
          r"mem=$p.'HardwareInformation.qwMemorySize';driver=$p.DriverVersion} } } | ConvertTo-Json")
    try:
        rows = json.loads(run(["powershell", "-NoProfile", "-Command", ps]) or "[]")
    except Exception:
        return []
    rows = rows if isinstance(rows, list) else [rows]
    out = []
    for r in rows:
        n = r.get("name") or ""
        vendor = "nvidia" if "NVIDIA" in n.upper() else "amd" if re.search(r"AMD|RADEON", n, re.I) else \
            "intel" if "INTEL" in n.upper() else "other"
        if vendor == "other" or re.search(r"Basic|Virtual|Parsec|Remote", n, re.I):
            continue
        mem = r.get("mem")
        out.append({"vendor": vendor, "name": n, "vram_gib": gib(int(mem)) if mem else None, "driver": r.get("driver")})
    return out


def _linux_amd() -> list[dict]:
    out = []
    for card in sorted(Path("/sys/class/drm").glob("card[0-9]")) if Path("/sys/class/drm").exists() else []:
        dev = card / "device"
        try:
            if (dev / "vendor").read_text().strip() != "0x1002":
                continue
            total = int((dev / "mem_info_vram_total").read_text())
            used = int((dev / "mem_info_vram_used").read_text())
        except OSError:
            continue
        name = run(["rocm-smi", "--showproductname"]) and "AMD GPU (rocm-smi available)" or "AMD GPU"
        out.append({"vendor": "amd", "name": name, "vram_gib": gib(total), "vram_used_gib": gib(used),
                    "rocm": bool(shutil.which("rocminfo"))})
    return out


def _gpus() -> list[dict]:
    gpus = _nvidia()
    if sys.platform == "win32":
        known = {g["name"] for g in gpus}
        gpus += [g for g in _windows_gpus() if g["name"] not in known and g["vendor"] != "nvidia"]
    elif sys.platform == "darwin":
        if platform.machine() == "arm64":
            gpus.append({"vendor": "apple", "name": run(["sysctl", "-n", "machdep.cpu.brand_string"]).strip(),
                         "vram_gib": None, "unified_memory": True})
    else:
        gpus += _linux_amd()
        if not gpus and shutil.which("lspci"):
            for line in run(["lspci"]).splitlines():
                if re.search(r"VGA|3D|Display", line) and "Intel" in line:
                    gpus.append({"vendor": "intel", "name": line.split(":", 2)[-1].strip(), "vram_gib": None})
    return gpus


def _power_plan() -> str | None:
    if sys.platform == "win32":
        m = re.search(r"\((.+)\)", run(["powercfg", "/getactivescheme"]))
        return m.group(1) if m else None
    gov = Path("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor")
    return gov.read_text().strip() if gov.exists() else None


def recommend_backend(gpus: list[dict]) -> dict:
    """Which llama.cpp build to use. Vulkan runs on every vendor and is the safe fallback."""
    main = max(gpus, key=lambda g: g.get("vram_gib") or 0, default=None)
    if sys.platform == "darwin":
        return {"backend": "metal", "why": "macOS: Metal is built into the official llama.cpp macOS release"}
    if not main:
        return {"backend": "cpu", "why": "no usable GPU found: CPU build (slower, RAM decides the model size)"}
    v = main["vendor"]
    if v == "nvidia":
        cuda = main.get("cuda_driver_max")
        return {"backend": "cuda", "cuda_driver_max": cuda,
                "why": f"NVIDIA GPU: CUDA build (fastest). The driver supports CUDA up to {cuda}: pick a release "
                       "built for that CUDA major version or lower. Vulkan is the fallback."}
    if v == "amd":
        if sys.platform.startswith("linux") and main.get("rocm"):
            return {"backend": "rocm", "why": "AMD GPU with ROCm installed: HIP build. Vulkan is the fallback."}
        return {"backend": "vulkan", "why": "AMD GPU: Vulkan build (works without ROCm, on Windows and Linux)"}
    if v == "intel":
        return {"backend": "vulkan", "why": "Intel GPU: Vulkan build (SYCL also exists, harder to install)"}
    return {"backend": "vulkan", "why": "generic GPU: Vulkan build"}


def probe() -> dict:
    gpus = _gpus()
    disk = shutil.disk_usage(storage())
    main = max(gpus, key=lambda g: g.get("vram_gib") or 0, default=None)
    ram = _ram()
    vram = (main or {}).get("vram_gib") or 0
    if main and main.get("unified_memory"):
        vram = round(ram["total_gib"] * 0.7, 1)  # macOS lets the GPU use ~70-75% of unified memory by default
    return {
        "os": {"system": platform.system(), "release": platform.release(), "version": platform.version()},
        "cpu": _cpu(),
        "ram": ram,
        "ram_modules": _ram_modules(),
        "gpus": gpus,
        "budget": {"gpu_memory_gib": vram, "ram_gib": ram["total_gib"],
                   "note": "GPU memory = fastest. Models bigger than it spill into RAM (much slower for dense "
                           "models, acceptable for MoE models whose experts sit in RAM)."},
        "backend": recommend_backend(gpus),
        "power_plan": _power_plan(),
        "disk": {"storage": str(storage()), "free_gib": gib(disk.free), "total_gib": gib(disk.total)},
        "python": sys.version.split()[0],
    }


def summary_text(p: dict) -> str:
    lines = [f"OS        : {p['os']['system']} {p['os']['release']}",
             f"CPU       : {p['cpu']['name']} ({p['cpu']['physical_cores']} cores / {p['cpu']['logical_cores']} threads)",
             f"RAM       : {p['ram']['total_gib']} GiB ({p['ram']['free_gib']} free)"]
    for g in p["gpus"]:
        lines.append(f"GPU       : {g['name']} — {g.get('vram_gib') or '?'} GiB ({g['vendor']})")
    if not p["gpus"]:
        lines.append("GPU       : none detected")
    lines += [f"Backend   : {p['backend']['backend']} — {p['backend']['why']}",
              f"Power     : {p['power_plan']}",
              f"Disk      : {p['disk']['free_gib']} GiB free at {p['disk']['storage']}"]
    return "\n".join(lines)
