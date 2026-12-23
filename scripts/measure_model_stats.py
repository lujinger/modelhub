"""实测回填脚本：统计各模型的参数量(params_m)与单次前向 FLOPs(flops_g)。

不依赖 TorchPredictor/ModelService，直接用 vendored NET_REGISTRY + 真实权重实例化，
保证统计的是「线上实际加载的模型结构」。FLOPs 按 input_size=(256,256)、batch=1 计算。

运行：
    ./.venv/Scripts/python.exe scripts/measure_model_stats.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import torch
import yaml

# 让脚本从项目根能 import src
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.models.predictors.nets import NET_REGISTRY  # noqa: E402

CONFIG_PATH = ROOT / "configs" / "models.yaml"

def count_params(model) -> int:
    """总参数量（含 BN 等所有可学习参数）。"""
    return sum(p.numel() for p in model.parameters())

# ---------- FLOPs 统计（hook 方式，不依赖第三方库） ----------
def count_flops_conv2d_hook(model, input_size=(1, 1, 256, 256)) -> int:
    """用 forward hook 统计 Conv2d 的 FLOPs（乘+加都算，即 2×MACs）。

    Conv2d FLOPs = 2 * out_h * out_w * out_channels * (in_channels / groups) * kH * kW
    BatchNorm / Upsample / ReLU 不计（业界惯例忽略）。
    """
    flops = [0]
    handles = []

    def hook(module, inp, out):
        # inp/out 是 tuple，取第一个 tensor
        x = inp[0]
        batch, _, out_h, out_w = out.shape
        in_ch = module.in_channels
        out_ch = module.out_channels
        groups = module.groups
        kH, kW = module.kernel_size
        # 2: 一次乘 + 一次加
        flops[0] += 2 * batch * out_h * out_w * out_ch * (in_ch // groups) * kH * kW

    for m in model.modules():
        if isinstance(m, torch.nn.Conv2d):
            handles.append(m.register_forward_hook(hook))

    model.eval()
    x = torch.randn(*input_size)
    with torch.no_grad():
        model(x)

    for h in handles:
        h.remove()
    return flops[0]

def try_flop_counter(model, input_size) -> int | None:
    """用 torch 官方 flop_counter 交叉验证（PyTorch 2.0+），失败返回 None。"""
    try:
        from torch.utils.flop_counter import FlopCounterMode
    except Exception:
        return None
    try:
        fcm = FlopCounterMode(model, display=False)
        x = torch.randn(*input_size)
        with fcm:
            model(x)
        return int(fcm.get_total_flops())
    except Exception:
        return None

def main() -> None:
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    print(f"{'name':<12} {'arch':<16} {'params_m':>10} {'flops_g(hook)':>14} {'flops_g(off)':>14} {'weight_ok':>10}")
    print("-" * 80)

    for cfg in data.get("models", []):
        name = cfg["name"]
        arch = cfg.get("architecture")
        net_cls = NET_REGISTRY.get(arch)
        if net_cls is None:
            print(f"{name:<12} {arch:<16} {'(arch未注册)':>10}")
            continue

        kwargs = cfg.get("kwargs") or {}
        model = net_cls(
            in_channels=cfg.get("in_channels", 1),
            out_channels=cfg.get("out_channels", 1),
            **kwargs,
        )

        # 加载真实权重验证结构匹配（不影响参数/FLOPs，但确认线上结构一致）
        weight_ok = False
        wpath = cfg.get("weight_path")
        if wpath and os.path.exists(wpath):
            try:
                state = torch.load(wpath, map_location="cpu", weights_only=False)
                if isinstance(state, torch.nn.Module):
                    state = state.state_dict()
                model.load_state_dict(state)
                weight_ok = True
            except Exception as e:
                weight_ok = f"ERR:{type(e).__name__}"

        params = count_params(model)
        input_size = (1, cfg.get("in_channels", 1), *cfg.get("input_size", [256, 256]))
        flops_hook = count_flops_conv2d_hook(model, input_size)
        flops_off = try_flop_counter(model, input_size)

        params_m = params / 1e6
        flops_g_hook = flops_hook / 1e9
        flops_g_off = (flops_off / 1e9) if flops_off is not None else float("nan")

        print(
            f"{name:<12} {arch:<16} {params_m:>10.3f} {flops_g_hook:>14.3f} "
            f"{flops_g_off:>14.3f} {str(weight_ok):>10}"
        )

    print("\n说明：flops_g(hook) 为脚本 hook 统计值（回填以此为准）；")
    print("     flops_g(off) 为 torch 官方 flop_counter 交叉验证值；")
    print("     weight_ok=True 表示真实权重与 vendored 结构匹配。")

if __name__ == "__main__":
    main()