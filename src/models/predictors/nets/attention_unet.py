"""AttentionUNet（vendored 副本，源自 retina_segmentation_app/utils/models/attention_unet.py）。

在 U-Net 跳跃连接处加入注意力门（AttentionGate），让解码器聚焦相关区域。
att_positions 由注册表 kwargs 控制（默认 x3,x4）。
锁定副本（D-011）：服务自包含，不 import 外部训练仓库。forward 返回 logits。
"""
import torch
import torch.nn as nn
import torch.nn.functional as F

class DoubleConv(nn.Module):
    def __init__(self, in_ch, out_ch):
        super().__init__()
        self.conv = nn.Sequential(
            nn.Conv2d(in_ch, out_ch, 3, padding=1),
            nn.BatchNorm2d(out_ch),
            nn.ReLU(inplace=True),
            nn.Conv2d(out_ch, out_ch, 3, padding=1),
            nn.BatchNorm2d(out_ch),
            nn.ReLU(inplace=True),
        )

    def forward(self, x):
        return self.conv(x)

class AttentionGate(nn.Module):
    def __init__(self, F_g, F_l, F_int):
        super().__init__()
        self.W_g = nn.Sequential(nn.Conv2d(F_g, F_int, 1), nn.BatchNorm2d(F_int))
        self.W_x = nn.Sequential(nn.Conv2d(F_l, F_int, 1), nn.BatchNorm2d(F_int))
        self.psi = nn.Sequential(nn.Conv2d(F_int, 1, 1), nn.BatchNorm2d(1), nn.Sigmoid())
        self.relu = nn.ReLU(inplace=True)

    def forward(self, g, x):
        if g.size()[2:] != x.size()[2:]:
            g = F.interpolate(g, size=x.size()[2:], mode="bilinear", align_corners=True)
        g1 = self.W_g(g)
        x1 = self.W_x(x)
        psi = self.relu(g1 + x1)
        psi = self.psi(psi)
        return x * psi

class Down(nn.Module):
    def __init__(self, in_ch, out_ch):
        super().__init__()
        self.mpconv = nn.Sequential(nn.MaxPool2d(2), DoubleConv(in_ch, out_ch))

    def forward(self, x):
        return self.mpconv(x)

class Up(nn.Module):
    def __init__(self, in_ch, out_ch, bilinear=True):
        super().__init__()
        if bilinear:
            self.up = nn.Upsample(scale_factor=2, mode="bilinear", align_corners=True)
        else:
            self.up = nn.ConvTranspose2d(in_ch // 2, in_ch // 2, 2, stride=2)
        self.conv = DoubleConv(in_ch, out_ch)

    def forward(self, x1, x2):
        x1 = self.up(x1)
        diffY = x2.size()[2] - x1.size()[2]
        diffX = x2.size()[3] - x1.size()[3]
        x1 = F.pad(x1, [diffX // 2, diffX - diffX // 2, diffY // 2, diffY - diffY // 2])
        x = torch.cat([x2, x1], dim=1)
        return self.conv(x)

class AttentionUNet(nn.Module):
    def __init__(self, in_channels=1, out_channels=1, features=[64, 128, 256, 512], att_positions=("x3", "x4")):
        super().__init__()
        self.att_positions = att_positions
        self.inc = DoubleConv(in_channels, features[0])
        self.down1 = Down(features[0], features[1])
        self.down2 = Down(features[1], features[2])
        self.down3 = Down(features[2], features[3])
        self.down4 = Down(features[3], features[3])
        self.up1 = Up(features[3] * 2, features[2])
        self.up2 = Up(features[2] * 2, features[1])
        self.up3 = Up(features[1] * 2, features[0])
        self.up4 = Up(features[0] * 2, features[0])
        self.attentions = nn.ModuleDict()
        if "x4" in att_positions:
            self.attentions["att4"] = AttentionGate(features[2], features[2], features[2] // 2)
        if "x3" in att_positions:
            self.attentions["att3"] = AttentionGate(features[1], features[1], features[1] // 2)
        if "x2" in att_positions:
            self.attentions["att2"] = AttentionGate(features[0], features[0], features[0] // 2)
        if "x1" in att_positions:
            self.attentions["att1"] = AttentionGate(features[0], features[0], features[0] // 2)
        self.outc = nn.Conv2d(features[0], out_channels, 1)
        nn.init.constant_(self.outc.bias, 0.0)

    def forward(self, x):
        x1 = self.inc(x)
        x2 = self.down1(x1)
        x3 = self.down2(x2)
        x4 = self.down3(x3)
        x5 = self.down4(x4)
        d1 = self.up1(x5, x4)
        x3_att = self.attentions["att4"](d1, x3) if "x4" in self.att_positions else x3
        d2 = self.up2(d1, x3_att)
        x2_att = self.attentions["att3"](d2, x2) if "x3" in self.att_positions else x2
        d3 = self.up3(d2, x2_att)
        x1_att = self.attentions["att2"](d3, x1) if "x2" in self.att_positions else x1
        d4 = self.up4(d3, x1_att)
        return self.outc(d4)
