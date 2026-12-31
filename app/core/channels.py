"""Editorial choices for the existing English content pipeline, independent of publishing APIs."""

from dataclasses import dataclass
from typing import Literal

Channel = Literal["amazon", "shopify", "tiktok"]


@dataclass(frozen=True)
class ChannelBrief:
    name: str
    ratio: str
    copy: str
    visual: str

    def instructions(self) -> str:
        return f"\n目标平台为 {self.name}。{self.copy}{self.visual}视频按 {self.ratio} 构图。"

    def review(self) -> str:
        return (
            f"\n目标平台为 {self.name}。参考以下编辑方向检查文案的可读性与事实依据。{self.copy}"
            "这些编辑方向不是平台硬性规则。不能凭空推断平台政策或保证可以上架。"
        )


CHANNELS: dict[str, ChannelBrief] = {
    "amazon": ChannelBrief(
        "Amazon", "16:9",
        "标题先给出商品类型和已知核心规格。五条卖点分别回答购买问题，关键词覆盖品类与已确认属性，避免堆词。",
        "主图清晰展示完整商品，细节图突出可核对的规格与结构，横屏视频展示商品全貌。",
    ),
    "shopify": ChannelBrief(
        "Shopify", "16:9",
        "面向品牌独立站。标题简短自然，描述先写适用场景和使用价值，再写已知细节。五条卖点便于扫读，关键词适合作为店内标签。",
        "图片保持统一光线和配色，用真实使用情境衔接商品特写，横屏视频以环境镜头过渡到细节。",
    ),
    "tiktok": ChannelBrief(
        "TikTok Shop", "9:16",
        "用简短易读的品类标题。描述首句点出一个真实使用需求，五条短卖点各聚焦一个可展示的特点。关键词使用自然搜索短语，不写虚假折扣或热度。",
        "用一个有依据的使用动作开场，竖屏主体居中，避开画面边缘，结尾回到商品特写，不加虚构字幕或效果。",
    ),
}


def channel(config: dict | None) -> str:
    return (config or {}).get("platform", "amazon")
