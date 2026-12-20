"""Interactive local simulation console for the private arena."""
from pathlib import Path
import secrets
import sys

from compare import arena, game, load, opening, read_header


def ask(prompt, choices, default):
    while True:
        choice = input(prompt).strip() or default
        if choice in choices:
            return choice
        print("请按提示输入。")


def main():
    binary, inputs, catalog = map(Path, sys.argv[1:])
    print("离线战棋  ·  人机模拟实验\n八个座位自动对战。第 1 席始终使用现有策略，作为对照。")
    while not catalog.is_file():
        catalog = Path(input("本地 cards.json 路径  ").strip().strip('"'))
    print("正在载入本地模型和卡表…")
    with arena(binary.resolve(), catalog) as proc:
        model = load(inputs, read_header(proc.stdout), 4)
        while True:
            value = input("\n输入种子或拖入导出的对局 JSON，直接回车随机，Q 退出  ").strip().strip('"')
            if value.lower() == "q":
                return
            if not value or (value.isascii() and value.isdecimal() and len(value) <= 10 and int(value) < 2**32):
                seed = int(value) if value else secrets.randbits(32)
                tier = int(ask("七星酒馆？  0 关闭   1 开启  [0]  ", ("0", "1"), "0"))
            else:
                try:
                    seed, tier = opening(Path(value), catalog)
                except (OSError, ValueError):
                    print("请输入 0 到 4294967295 的整数，或匹配本地卡表的普通／七星对局记录。")
                    continue
                print("复用开局种子和规则，所有操作由本次人机重新决策。")
            count = ask("模型对手数量  2 / 4 / 7  [7]  ", ("2", "4", "7"), "7")
            mask = {"2": 18, "4": 170, "7": 254}[count]
            curve = int(ask("模型接管时间  0 从开局开始   4 前四回合沿用现有策略  [0]  ", ("0", "4"), "0"))
            print(f"种子 {seed}  ·  {'七星' if tier else '普通'}  ·  模拟中…", flush=True)
            ranks, n, elapsed = game(proc, model, seed, tier, mask, curve)
            print()
            for seat in sorted(range(8), key=ranks.__getitem__):
                name = "模型" if mask & (1 << seat) else "现有策略"
                print(f"第 {ranks[seat]} 名    座位 {seat+1}    {name}")
            print(f"\n模型处理 {n} 步，用时 {elapsed:.1f} 秒。")


if __name__ == "__main__":
    main()
