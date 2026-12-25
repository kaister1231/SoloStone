"""Windows x64, source-only setup. No global tool installs or automatic game launch."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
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


def idle():
    tasks = subprocess.check_output([SYSTEM/"tasklist.exe", "/FO", "CSV", "/NH"]).lower()
    require(b'","' in tasks, "无法确认程序是否已退出")
    for name in ("Hearthstone.exe", "SoloStone.exe", "Battle.net.exe", "Agent.exe"):
        require(b'"'+name.lower().encode()+b'",' not in tasks, "请先完整退出 " + name)


def plain(path):
    # Never install through a junction, a symlink or a redirected child folder.
    require(path.is_absolute() and all(not p.is_symlink() and not p.is_junction()
                                      for p in [path, *path.parents]), "目录包含链接，停止安装")
    return path


def destination(source, root, base):
    record = read(plain(root/"install.json"))
    client = plain(Path(record["clientPath"]))
    require(record.get("schema") == 2 and not record.get("sandbox")
            and record["releaseVersion"] == "0.7.0"
            and Path(record["root"]) == root and Path(record["source"]) == source,
            "已有离线安装与源目录或受测版本不符")
    require(client.resolve() == client and source.resolve() == source
            and not client.is_relative_to(source) and not source.is_relative_to(client),
            "原版与离线副本路径冲突")
    require(record["installId"] and plain(client/".solostone-client").read_text(
        "utf-8-sig").strip() == record["installId"], "离线安装标记无效")
    files = read(base/"payload.json")["files"]
    for name in ("client.config", "BepInEx/plugins/SoloStone.Plugin.dll",
                 "BepInEx/core/BepInEx.dll", "BepInEx/core/0Harmony.dll"):
        require(digest(plain(client/name)) == files[name].lower(), "离线副本校验失败 " + name)
    require((client/"Hearthstone.exe").is_file(), "缺少离线客户端")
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
    print("请手动无参数打开", launcher/"SoloStone.exe" if fresh else "原 SoloStone 启动器")
    print("进入游戏后选择酒馆战棋。回滚时退出游戏和启动器，将 LocalTavern 整个移到插件目录外。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="original Hearthstone directory")
    parser.add_argument("--prepare-only", action="store_true", help="never install or launch")
    args = parser.parse_args()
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
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError, EOFError) as exc:
        print("未完成：", exc, file=sys.stderr)
        sys.exit(1)
