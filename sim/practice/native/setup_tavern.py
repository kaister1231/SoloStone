"""Windows x64, source-only setup. No global tool installs or automatic game launch."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
from urllib.request import urlopen
from concurrent.futures import ThreadPoolExecutor
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
WINDIR = Path(os.environ["SystemRoot"])
SYSTEM = WINDIR / "System32"
APPDATA = Path(os.environ["LOCALAPPDATA"])
TOOLS = APPDATA / "SoloStoneTavern"
BASE = APPDATA / "SoloStone"
INPUTS = json.loads((HERE/"setup_inputs.json").read_text("utf8"))
FILES = ("LocalLobby.dll", "practice_shop.dll", "cards.json")


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def read(file):
    return json.loads(file.read_text("utf-8-sig"))


def digest(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fetch(name):
    url, expected = INPUTS[name]
    path = TOOLS / name
    if not path.exists():
        print("下载", name, flush=True)
        with tempfile.NamedTemporaryFile(dir=TOOLS, delete=False) as tmp:
            part = Path(tmp.name)
            try:
                with urlopen(url, timeout=120) as response:
                    require(response.geturl().startswith("https://"), "HTTPS required")
                    shutil.copyfileobj(response, tmp)
            except Exception:
                tmp.close()
                part.unlink(missing_ok=True)
                raise
        if digest(part) != expected:
            part.unlink()
            raise RuntimeError("下载校验失败 " + name)
        part.rename(path)
    require(digest(path) == expected, "缓存校验失败，请核对并移出 " + str(path))
    return path


def check_client(source):
    manifest = read(REPO/"installer/tested-client.json")
    require(not (source/".solostone-client").exists(), "请指定原版炉石目录")
    for name, expected in manifest["files"].items():
        file = source / name
        require(file.is_file() and digest(file) == expected.lower(),
                f"原版客户端不匹配 {manifest['version']}.{manifest['build']} ({name})")


def find_client():
    import winreg
    paths = []
    key = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Hearthstone"
    for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key, 0, winreg.KEY_READ | view) as k:
                paths.append(Path(winreg.QueryValueEx(k, "InstallLocation")[0]))
        except OSError:
            pass
    for path in paths:
        if (path/"Hearthstone.exe").is_file():
            return path
    location = input("请粘贴或拖入含 Hearthstone.exe 的原版文件夹，然后回车：").strip().strip('"')
    require(location, "未选择原版炉石")
    return Path(location)


def toolchain(work, cache):
    # Extract only the compiler components, not their shell installers.
    prefix = work/"rust"
    for name in INPUTS:
        if not name.endswith(".tar.xz"):
            continue
        print("解包", name, flush=True)
        with tarfile.open(cache[name], "r|xz") as archive:
            for entry in archive:
                parts = entry.name.split("/")
                if not entry.isfile() or len(parts) < 4 or parts[2] not in ("bin", "lib", "libexec"):
                    continue
                dest = prefix.joinpath(*parts[2:]).resolve()
                require(dest.is_relative_to(prefix), "Unsafe toolchain path")
                dest.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile(entry) as src, dest.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
    env = dict(os.environ)
    for key in list(env):
        if key.upper().startswith(("CARGO_", "RUST", "SOLOSTONE_", "PYTHON")):
            del env[key]
    env.update(PATH=os.pathsep.join(map(str, [prefix/"bin", SYSTEM, WINDIR])),
               CARGO_HOME=str(work/"cargo"), RUSTC=str(prefix/"bin/rustc.exe"))
    subprocess.run([prefix/"bin/rustc.exe", "-V"], env=env, cwd=work, check=True)
    return env


def compile_plugin(source, base, build, pair):
    inputs = read(HERE/"plugin_inputs.json")
    framework = WINDIR/"Microsoft.NET/Framework64/v4.0.30319"
    compiler = framework/"csc.exe"
    require(compiler.is_file(), "需要 Windows .NET Framework 4.x")
    core = base/"payload/BepInEx/core"
    refs = [core/"BepInEx.dll", core/"0Harmony.dll"]
    refs += [source/"Hearthstone_Data/Managed"/(f+".dll") for f in inputs["references"]]
    parts = ["LocalLobby", *inputs["parts"], "PortableEngine"]
    code = "\n".join((HERE/(f+".cs.in")).read_text("utf-8-sig") for f in parts)
    code = code.replace("__HASH__", digest(pair/"practice_shop.dll").upper())
    (build/"LocalLobby.cs").write_text(code, "utf-8-sig")
    print("编译本地战棋插件", flush=True)
    subprocess.run([compiler, "/nologo", "/target:library", "/debug-", "/optimize+",
                    "/out:LocalLobby.dll", *["/r:"+str(f) for f in refs], "LocalLobby.cs"],
                   cwd=build, check=True)


def prepare(source, work):
    print("准备独立编译环境。首次使用需要联网，请保留窗口。", flush=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        cache = dict(zip(INPUTS, pool.map(fetch, INPUTS)))
    base = work/"launcher"
    with ZipFile(cache["base.zip"]) as z:
        z.extractall(base)
    auto = cache["auto.zip"]
    env = toolchain(work, cache)
    pair = work/"pair"
    for script, args in [("build_engine.py", [auto, pair]), ("check_portable.py", [pair]),
                         ("check.py", [pair/FILES[1]]), ("check_custom.py", [pair/FILES[1]])]:
        subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", HERE/script, *args],
                       env=env, cwd=work, check=True)
    compile_plugin(source, base, work, pair)
    stage = work/"bundle"
    stage.mkdir()
    for name in FILES:
        shutil.copyfile((work if name == FILES[0] else pair)/name, stage/name)
    print("编译与离线检查通过，本机专用目录", stage)
    return base, stage


def idle(check_only=False):
    tasks = subprocess.check_output([SYSTEM/"tasklist.exe", "/FO", "CSV", "/NH"]).lower()
    require(b'","' in tasks, "无法确认程序是否已退出")
    detect_trackers(tasks)
    if check_only:
        return
    for name in ("Hearthstone.exe", "SoloStone.exe", "Battle.net.exe", "Agent.exe"):
        require(b'"'+name.lower().encode()+b'",' not in tasks, "请先完整退出 " + name)


def plain(path):
    # Never install through a junction, a symlink or a redirected child folder.
    require(path.is_absolute(), "需要绝对路径")
    for p in [path, *path.parents]:
        try:
            attributes = p.lstat().st_file_attributes
        except FileNotFoundError:
            continue
        require(not attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT, "目录包含链接，停止安装")
    return path


def verified_client(source, root, base, modded=False):
    record = read(plain(root/"install.json"))
    client = plain(Path(record["clientPath"]))
    require(record.get("schema") == 2 and (record.get("sandbox") or None) == ("SoloStoneMods" if modded else None)
            and record["releaseVersion"] == "0.7.0"
            and Path(record["root"]) == root and Path(record["source"]) == source,
            "已有离线安装与源目录或受测版本不符")
    require(client.resolve() == client and source.resolve() == source
            and not client.is_relative_to(source) and not source.is_relative_to(client),
            "原版与离线副本路径冲突")
    require(record["installId"] and plain(client/".solostone-client").read_text(
        "utf-8-sig").strip() == record["installId"], "离线安装标记无效")
    if modded:
        require(client == root/"client", "独立副本位置不匹配")
    files = read(plain(base/"payload.json"))["files"]
    for name in ("BepInEx/plugins/SoloStone.Plugin.dll",
                 "BepInEx/core/BepInEx.dll", "BepInEx/core/0Harmony.dll"):
        require(digest(plain(client/name)) == files[name].lower(), "离线副本校验失败 " + name)
    require((client/"Hearthstone.exe").is_file(), "缺少离线客户端")
    return client


def destination(source, root, base):
    client = verified_client(source, root, base)
    require(digest(plain(client/"client.config")) == read(base/"payload.json")["files"]["client.config"].lower(),
            "离线副本校验失败 client.config，请退出记牌器并核查配置")
    plugins = plain(client/"BepInEx/plugins")
    target = plugins/"LocalTavern"
    require(not os.path.lexists(target) and not list(plugins.rglob("LocalLobby.dll"))
            and not list(plugins.rglob("PracticeBoard.dll")), "已有战棋插件。新装入口不会覆盖，请先核对并备份")
    return target


def deploy(source, root, base, stage):
    target = destination(source, root, base)
    # No replacement of prior installations. Publish a complete directory on one volume.
    pending = Path(tempfile.mkdtemp(prefix="tavern-", dir=target.parent.parent))
    for name in FILES:
        shutil.copyfile(stage/name, pending/name)
        require(digest(pending/name) == digest(stage/name), "复制校验失败 " + name)
    idle()
    require(destination(source, root, base) == target, "安装目录已改变")
    pending.rename(target)
    return target


def install(source, base, stage):
    plain(BASE)
    require(not BASE.resolve().is_relative_to(source) and not source.is_relative_to(BASE.resolve()), "原版与离线副本目录冲突")
    record = BASE/"install.json"
    fresh = not record.exists()
    launcher = TOOLS/"launcher-0.7.0"
    if fresh:
        require(not BASE.exists() and not launcher.exists(),
                "检测到已有或未完成的 SoloStone，请先通过原启动器检查，未改动旧文件")
        print("将使用 SoloStone 0.7.0 原生安装，在以下目录建立独立离线副本并申请防火墙权限：", BASE)
        print("原版只读。请退出战网、更新代理和游戏。需要约 13 GB 可用空间。")
    else:
        print("检测到已有离线副本。只在版本和标记匹配且无旧战棋插件时添加插件。")
        destination(source, BASE, base)
    if input("输入 INSTALL 确认安装，其他输入仅保留本地构建：").strip() != "INSTALL":
        print("已跳过安装。")
        return
    idle()
    check_client(source)
    if fresh:
        require(not BASE.exists(), "安装目录发生变化")
        base.rename(launcher)
        base = launcher
        print("开始 SoloStone 安装。启动器将申请防火墙授权。", flush=True)
        subprocess.run([launcher/"SoloStone.exe", "setup", "--quiet", "--source", source],
                       cwd=launcher, check=True)
    target = deploy(source, BASE, base, stage)
    print("战棋插件已安装并校验：", target)
    print("今后请从解压目录双击 Start-Tavern.cmd 保护配置并启动。")
    print("进入游戏后选择酒馆战棋。回滚时退出游戏和启动器，将 LocalTavern 整个移到插件目录外。")


# Pinned Windows 0.7.0 payload. Never learn the expected hash from a modified copy.
CONFIG_HASH = "f505b7ecb67cc62eaa1821e9d94df167c4703f2793210c6427e95d40a27a6fa4"
EXE_HASH = "f73ec30e4c8396d5195f2ad9a1b0a4948f1ec16e37d57449b140200317e726c5"
MANIFEST_HASH = "2d7997aa5d836ce03f3075d6d68d4d62ec2a94934af9669e568b8c4de7f5a89e"
TRACKERS = ("HearthstoneDeckTracker.exe", "Firestone.exe", "HSBox.exe")


def detect_trackers(tasks):
    found = [name for name in TRACKERS if b'"'+name.lower().encode()+b'",' in tasks.lower()]
    if found:
        print("检测到可能改写配置的记牌器", ", ".join(found),
              "。建议退出记牌器。请使用 Start-Tavern.cmd 保护离线配置。", flush=True)
    return found


def open_config(path, repair=False):
    # FILE_SHARE_READ denies write and delete (including rename) for this handle's lifetime.
    import ctypes
    from ctypes import wintypes
    import msvcrt
    create = ctypes.WinDLL("kernel32", use_last_error=True).CreateFileW
    create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    create.restype = wintypes.HANDLE
    access = 0x80000000 | (0x40000000 if repair else 0)
    handle = create(str(plain(path)), access, 1, None, 3, 0x00200000, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_BINARY | (os.O_RDWR if repair else os.O_RDONLY))
    except Exception:
        ctypes.WinDLL("kernel32").CloseHandle(wintypes.HANDLE(handle))
        raise
    stream = os.fdopen(fd, "r+b" if repair else "rb", buffering=0)
    meta = os.fstat(fd)
    if meta.st_nlink != 1 or meta.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        stream.close()
        raise RuntimeError("拒绝操作带链接的 client.config")
    return stream


def restore_tracker_edit(stream, payload, backups):
    stream.seek(0)
    previous = stream.read(128)
    require(len(previous) < 128, "client.config 有未知改动，未覆盖")
    require(previous.removeprefix(b"\xef\xbb\xbf").splitlines() == [b"[Log]", b"FileSizeLimit.Int=-1"],
            "client.config 有未知改动，未覆盖。请退出记牌器并核查离线配置")
    clean = plain(payload).read_bytes()
    require(hashlib.sha256(clean).hexdigest() == CONFIG_HASH, "安装包配置校验失败")
    plain(backups).mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=backups, prefix="client-", suffix=".bak", delete=False) as f:
        f.write(previous)
        f.flush()
        os.fsync(f.fileno())
    require(Path(f.name).read_bytes() == previous, "配置备份校验失败")
    print("已保存记牌器改写的配置", f.name, flush=True)
    stream.seek(0)
    require(stream.write(clean) == len(clean), "配置恢复不完整")
    stream.truncate()
    os.fsync(stream.fileno())
    print("已恢复离线副本的原始配置。")


@contextmanager
def guarded_config(config, launcher):
    with open_config(config) as guard:
        if hashlib.file_digest(guard, "sha256").hexdigest() == CONFIG_HASH:
            yield guard
            return
    with open_config(config, repair=True) as f:
        restore_tracker_edit(f, launcher/"payload/client.config", TOOLS/"config-backups")
    with open_config(config) as guard:
        require(hashlib.file_digest(guard, "sha256").hexdigest() == CONFIG_HASH,
                "配置在启动前变化，已停止。请退出记牌器后重试")
        yield guard


def protected_launch(client, launcher, modded):
    import msvcrt
    config = client/"client.config"
    exe = plain(launcher/"SoloStone.exe")
    require(digest(exe) == EXE_HASH, "启动器不是受测的 SoloStone 0.7.0")
    with guarded_config(config, launcher) as guard:
        # Inherit only this handle so the launcher keeps protection even if the console closes.
        handle = msvcrt.get_osfhandle(guard.fileno())
        startup = subprocess.STARTUPINFO(lpAttributeList={"handle_list": [handle]})
        command = [exe, "launch"] + (["--modded"] if modded else [])
        print("离线 client.config 已保护，关闭游戏和启动器后自动释放。", flush=True)
        os.set_handle_inheritable(handle, True)
        try:
            process = subprocess.Popen(command, cwd=launcher, startupinfo=startup, close_fds=True)
        finally:
            os.set_handle_inheritable(handle, False)
        with process:
            require(process.wait() == 0, "SoloStone 启动器已报错，请查看启动器提示")


def launch(modded):
    idle()
    root = APPDATA/"SoloStoneMods" if modded else BASE
    if modded:
        launcher = APPDATA/"SoloStoneModsLauncher"
    else:
        launcher = root/"app"
        if not (launcher/"SoloStone.exe").is_file():
            launcher = TOOLS/"launcher-0.7.0"
    record = read(plain(root/"install.json"))
    source = Path(record["source"])
    require(digest(plain(launcher/"payload.json")) == MANIFEST_HASH,
            "仅支持受测版本的 0.7.0 清单")
    client = verified_client(source, root, launcher, modded)
    plugins = client/"BepInEx/plugins"
    copies = list(plugins.rglob("LocalLobby.dll"))
    require(len(copies) == 1 and all(plain(copies[0].parent/name).is_file() for name in FILES),
            "请先安装唯一一套战棋插件、模拟库和卡表")
    protected_launch(client, launcher, modded)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="original Hearthstone directory")
    parser.add_argument("--prepare-only", action="store_true", help="never install or launch")
    parser.add_argument("--launch", action="store_true", help="start with config protection")
    parser.add_argument("--modded", action="store_true", help="use a separate, installed SoloStoneMods copy")
    args = parser.parse_args()
    if args.launch:
        if args.source or args.prepare_only:
            parser.error("--launch cannot install or prepare")
        launch(args.modded)
        return
    if args.modded:
        parser.error("--modded requires --launch")
    idle(check_only=True)
    source = (args.source or find_client()).resolve(strict=True)
    require(sys.maxsize > 2**32 and sys.platform == "win32", "需要 Windows x64")
    check_client(source)
    require(not TOOLS.resolve().is_relative_to(source), "构建目录不得位于原版目录内")
    print("原版指纹通过。", source, flush=True)
    plain(TOOLS)
    TOOLS.mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="build-", dir=TOOLS))
    print("构建目录", work, flush=True)
    base, stage = prepare(source, work)
    if args.prepare_only:
        print("预检结束。没有安装插件或启动游戏。")
        return
    install(source, base, stage)


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, ValueError, RuntimeError, subprocess.CalledProcessError, EOFError) as exc:
        print("未完成：", exc, file=sys.stderr)
        sys.exit(1)
