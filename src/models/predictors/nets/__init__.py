"""vendored 模型类注册表：architecture 名 → 模型类的映射（D-011）。

模型类从 retina_segmentation_app 锁副本而来，服务自包含、不 import 外部训练仓库。
新增模型架构时，在此处登记映射即可，TorchPredictor 通过 architecture 名动态取类。
"""
from src.models.predictors.nets.attention_unet import AttentionUNet
from src.models.predictors.nets.mobilenet_unet import MobileUNet
from src.models.predictors.nets.unet import UNet

# architecture 名 → 类；名与 configs/models.yaml 的 architecture 字段一致
NET_REGISTRY = {
    "unet": UNet,
    "attention_unet": AttentionUNet,
    "mobilenet_unet": MobileUNet,
}

def get_net_class(architecture: str):
    """按 architecture 名取模型类；不存在返回 None（由上层抛 ModelNotFound）。"""
    return NET_REGISTRY.get(architecture)