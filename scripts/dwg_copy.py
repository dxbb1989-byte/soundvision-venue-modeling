"""Export a DWG copy to ASCII DXF with an initialized AutoCAD user profile."""
import argparse
import ctypes
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

PROFILE_EXIT = 12


class ProfileError(RuntimeError):
    pass


def account():
    # USERNAME and USERPROFILE can belong to the host rather than this process.
    if os.name == "nt":
        name = ctypes.create_unicode_buffer(257)
        size = ctypes.c_uint32(len(name))
        if ctypes.windll.advapi32.GetUserNameW(name, ctypes.byref(size)):
            return name.value
    return "unknown"


def installations():
    if os.name != "nt":
        return
    import winreg as reg
    base = r"SOFTWARE\Autodesk\AutoCAD"

    def children(path):
        try:
            with reg.OpenKey(reg.HKEY_LOCAL_MACHINE, path) as k:
                return [reg.EnumKey(k, i) for i in range(reg.QueryInfoKey(k)[0])]
        except OSError:
            return []

    for release in sorted(children(base), reverse=True):
        if not re.fullmatch(r"R\d+\.\d+", release):
            continue
        for product in children(base + "\\" + release):
            if not product.upper().startswith("ACAD-") or ":" not in product:
                continue
            path = "\\".join([base, release, product])
            try:
                with reg.OpenKey(reg.HKEY_LOCAL_MACHINE, path) as key:
                    folder = reg.QueryValueEx(key, "AcadLocation")[0]
            except OSError:
                continue
            yield Path(os.path.expandvars(folder)) / "accoreconsole.exe", path


def resolve_acad(acad):
    found = list(installations())
    choices = [Path(acad)] if acad else [
        *(p for p, _ in found),
        *sorted((Path(os.getenv("ProgramFiles", r"C:\Program Files")) / "Autodesk").glob(
            "AutoCAD 20*/accoreconsole.exe"), reverse=True)]
    selected = next((p.resolve() for p in choices
                     if p.name.lower() == "accoreconsole.exe" and p.is_file()), None)
    if selected is None:
        raise ValueError("请用 --acad 指定已安装的 accoreconsole.exe")
    keys = [key for path, key in found if path.resolve() == selected]
    return selected, keys


def check_profile(keys):
    if not keys:
        return "unknown"
    import winreg as reg
    missing = 0
    for path in keys:
        try:
            with reg.OpenKey(reg.HKEY_CURRENT_USER, path):
                return "present"
        except FileNotFoundError:
            missing += 1
        except OSError:
            pass
    return "missing" if missing == len(keys) else "unknown"


def profile_message(user):
    return (f"CAD_PROFILE_REQUIRED · 运行账户 {user} 无法加载当前 AutoCAD 用户配置。"
            "请通过宿主授权在已初始化 AutoCAD 的正常 Windows 用户环境中重跑同一导出命令。"
            "无需重置 CAD，也不要复制其他用户的注册表。")


def console_text(data):
    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        return data.decode("utf-16", "replace")
    if b'\x00' in data[:256]:
        return data.decode("utf-16-le", "replace")
    return data.decode("utf-8", "replace")


def complete_dxf(path):
    if not path.is_file():
        return False
    with path.open("rb") as f:
        head = f.read(4096)
        f.seek(max(0, path.stat().st_size - 256))
        tail = f.read()
    return (not head.startswith(b"AutoCAD Binary DXF") and
            re.search(rb"(?m)^\s*0\s*\r?\nSECTION\s*$", head) is not None and
            re.search(rb"(?:^|\n)\s*0\s*\r?\nEOF\s*\Z", tail) is not None)


def run(source, output, acad=None, *, probe=False):
    if not probe:
        if not source or source.suffix.lower() != ".dwg" or not source.is_file():
            raise ValueError("请指定已有的 DWG 图纸")
        if not output or output.suffix.lower() != ".dxf" or output.exists():
            raise ValueError("请指定新的 DXF 路径，已有文件不会覆盖")
        if not output.parent.is_dir():
            raise ValueError("请先建立输出文件夹")
    exe, keys = resolve_acad(acad)
    user = account()
    state = check_profile(keys)
    print(f"AutoCAD · {exe} | Windows · {user} | HKCU · {state}", flush=True)
    if state == "missing":
        raise ProfileError(profile_message(user))
    if probe:
        print("仅检查配置入口，未启动 CAD。unknown 表示未能确定，需用副本验证。")
        return

    with tempfile.TemporaryDirectory(prefix="sv_cad_") as scratch:
        tmp = Path(scratch)
        copy, dxf, script = tmp / "model.dwg", tmp / "drawing.dxf", tmp / "read.scr"
        shutil.copyfile(source, copy)
        # Fixed relative names prevent drawing names, Chinese paths or quotes entering the SCR.
        # An active script uses the command line without changing the user's FILEDIA.
        script.write_bytes(b"_.DXFOUT\r\ndrawing.dxf\r\n16\r\n_.QUIT\r\n_N\r\n")
        res = subprocess.run([str(exe), "/i", str(copy), "/s", str(script), "/readonly"],
                             cwd=tmp, timeout=240, stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        log = console_text(res.stdout).replace("\r", "").strip()
        if any(s in log.lower() for s in ("problem with setting up current profile",
                                          "can't open hkcu", "设置当前配置时出现问题")):
            raise ProfileError(profile_message(user))
        if res.returncode or not complete_dxf(dxf):
            raise RuntimeError(f"CAD 导出未完成，退出码 {res.returncode}。请检查图纸版本、文件和日志。\n{log[-1000:]}")
        with dxf.open("rb") as src, output.open("xb") as dst:
            shutil.copyfileobj(src, dst)
    print("DXF_OK", output, output.stat().st_size, "bytes")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dwg", type=Path, nargs="?")
    p.add_argument("dxf", type=Path, nargs="?")
    p.add_argument("--acad", type=Path)
    p.add_argument("--check-profile", action="store_true", help="只检查程序及当前用户配置，不启动 AutoCAD")
    a = p.parse_args()
    try:
        run(a.dwg, a.dxf, a.acad, probe=a.check_profile)
    except ProfileError as exc:
        print(exc, file=sys.stderr)
        return PROFILE_EXIT
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f"DWG_EXPORT_ERROR · {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
