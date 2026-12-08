#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Minecraft 通用跨版本素材提取工具（人类 & AI 双模式）

定位与特性：
1. 跨版本通用兼容：自动适配 MC 1.7.x ~ 26.x+（目录扁平化、重命名、1.14+ 原版木桶、
   1.15+ 宝箱翻转 UV、1.19.3+ 玩家子目录、1.20.2+ 碎图 UI 以及各版 assetIndex 音频池）。
2. 四大使用模式（兼容《MC幸存者》且支持任意其他游戏素材提取）：
   - [探索检索] `--search <模式>`：免解压搜索 .jar 内部路径/图片尺寸与音频索引 key；
   - [即席直提] `--pick <模式>` / `--pick-sound <模式>`：按通配符直接抽取任意物品、方块、
     实体、粒子或音效，支持 `--tint` / `--crop` / `--strip-first` / `--sheet-strip` 后处理；
   - [清单驱动] `--manifest <预设名或JSON路径>`：通过外部 JSON 清单批量提取与拼合（含示例
     `modern_weapons_example`），无需改动本脚本代码；
   - [默认项目] 无参数直接运行：按原约定默认选用 `1.12.2` 提取《MC幸存者》全套素材。
3. 人类 & AI 友好契约：
   - 交互终端不带参数时引导式选择版本与清单（默认回车直达 1.12.2 + mc_survivors）；
   - `--list` / `--list-manifests` / `--json` / `--non-interactive` / `--strict` / `--out-dir`
     全套非阻塞参数契约，标准输出纯净 JSON 便于 AI 自动化检验。
"""

from __future__ import annotations

import argparse
import fnmatch
import io
import json
import math
import os
import random
import re
import shutil
import struct
import sys
import wave
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from PIL import Image, ImageDraw, ImageEnhance

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SCRIPT_DIR.parent
MANIFESTS_DIR = SCRIPT_DIR / "manifests"
DEFAULT_OUT_DIR = PROJECT_DIR / "assets"
DEFAULT_PREFERRED_VERSION = "1.12.2"
DEFAULT_MANIFEST_NAME = "mc_survivors"

EXIT_OK = 0
EXIT_NOT_FOUND_OR_ARG = 2
EXIT_STRICT_FALLBACK = 3


@dataclass
class MCSource:
    """描述一个发现的可提取 Minecraft 游戏源"""
    version: str
    jar_path: Path
    source_type: str
    mc_root: Path | None
    asset_index_id: str | None
    assets_dir: Path | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "jar_path": str(self.jar_path),
            "source_type": self.source_type,
            "mc_root": str(self.mc_root) if self.mc_root else None,
            "asset_index_id": self.asset_index_id,
            "assets_dir": str(self.assets_dir) if self.assets_dir else None,
        }


class ExtractRecorder:
    """统一统计产出、降级兜底及告警，供人类输出与 AI JSON 报告共用"""

    def __init__(self) -> None:
        self.counts: dict[str, int] = {}
        self.fallbacks: list[dict[str, str]] = []
        self.warnings: list[str] = []
        self.outputs: list[str] = []

    def add_output(self, category: str, path: Path) -> None:
        self.counts[category] = self.counts.get(category, 0) + 1
        self.outputs.append(str(path))

    def add_fallback(self, category: str, target: str, reason: str) -> None:
        self.fallbacks.append({"category": category, "target": target, "reason": reason})


# ---------------------------------------------------------------------------
# 版本发现、清单发现与音频索引定位
# ---------------------------------------------------------------------------

def _parse_version_key(ver: str) -> tuple[Any, ...]:
    parts: list[Any] = []
    for token in re.split(r"([0-9]+)", ver):
        if not token:
            continue
        if token.isdigit():
            parts.append((1, int(token), ""))
        else:
            parts.append((0, 0, token.lower()))
    return tuple(parts)


def _read_version_asset_index(jar_path: Path) -> str | None:
    ver_json = jar_path.with_suffix(".json")
    if not ver_json.is_file():
        return None
    try:
        data = json.loads(ver_json.read_text(encoding="utf-8"))
        idx_id = data.get("assetIndex", {}).get("id")
        return str(idx_id) if idx_id else None
    except Exception:
        return None


def _is_mc_client_jar(jar_path: Path) -> bool:
    try:
        with zipfile.ZipFile(jar_path, "r") as zf:
            for name in zf.namelist():
                if name.startswith("assets/minecraft/textures/"):
                    return True
    except Exception:
        return False
    return False


def _resolve_audio_index(src: MCSource, explicit_assets_dir: Path | None = None) -> tuple[Path | None, Path | None]:
    candidates: list[Path] = []
    if explicit_assets_dir:
        candidates.append(explicit_assets_dir)
    if src.assets_dir:
        candidates.append(src.assets_dir)

    appdata = os.environ.get("APPDATA", "")
    if appdata:
        app_assets = Path(appdata) / ".minecraft" / "assets"
        if app_assets.is_dir():
            candidates.append(app_assets)

    for assets_root in candidates:
        idx_dir = assets_root / "indexes"
        obj_root = assets_root / "objects"
        if not idx_dir.is_dir() or not obj_root.is_dir():
            continue

        if src.asset_index_id:
            cand = idx_dir / f"{src.asset_index_id}.json"
            if cand.is_file():
                return cand, obj_root

        ver_parts = src.version.split(".")
        prefixes = [src.version]
        if len(ver_parts) >= 2:
            prefixes.append(".".join(ver_parts[:2]))
        for p in prefixes:
            cand = idx_dir / f"{p}.json"
            if cand.is_file():
                return cand, obj_root

        all_idx = sorted(idx_dir.glob("*.json"))
        if all_idx:
            return all_idx[-1], obj_root

    return None, None


def _scan_mc_root(mc_root: Path, source_type: str, seen_jars: set[Path], found: list[MCSource]) -> None:
    versions_dir = mc_root / "versions"
    if not versions_dir.is_dir():
        return
    assets_dir = mc_root / "assets" if (mc_root / "assets").is_dir() else None
    for ver_dir in sorted(versions_dir.iterdir()):
        if not ver_dir.is_dir():
            continue
        jar_cand = ver_dir / f"{ver_dir.name}.jar"
        if not jar_cand.is_file():
            jars = sorted(ver_dir.glob("*.jar"))
            if not jars:
                continue
            jar_cand = jars[0]
        resolved = jar_cand.resolve()
        if resolved in seen_jars or not _is_mc_client_jar(resolved):
            continue
        seen_jars.add(resolved)
        src = MCSource(
            version=ver_dir.name,
            jar_path=resolved,
            source_type=source_type,
            mc_root=mc_root.resolve(),
            asset_index_id=_read_version_asset_index(resolved),
            assets_dir=assets_dir.resolve() if assets_dir else None,
        )
        if src.asset_index_id is None and assets_dir is not None:
            idx_p, _ = _resolve_audio_index(src, None)
            if idx_p is not None:
                src.asset_index_id = idx_p.stem
        found.append(src)


def discover_mc_sources(include_appdata: bool = True, custom_dirs: list[Path] | None = None) -> list[MCSource]:
    found: list[MCSource] = []
    seen_jars: set[Path] = set()

    search_bases = [PROJECT_DIR.parent, PROJECT_DIR]
    if custom_dirs:
        search_bases.extend(custom_dirs)

    for base in search_bases:
        if not base.is_dir():
            continue
        if (base / "versions").is_dir():
            _scan_mc_root(base, "workspace", seen_jars, found)
        for child in sorted(base.iterdir()):
            if child.is_dir() and (child / "versions").is_dir():
                _scan_mc_root(child, "workspace", seen_jars, found)
            elif child.is_file() and child.suffix.lower() == ".jar":
                resolved = child.resolve()
                if resolved not in seen_jars and _is_mc_client_jar(resolved):
                    seen_jars.add(resolved)
                    found.append(
                        MCSource(
                            version=child.stem,
                            jar_path=resolved,
                            source_type="workspace",
                            mc_root=None,
                            asset_index_id=_read_version_asset_index(resolved),
                            assets_dir=(base / ".minecraft" / "assets") if (base / ".minecraft" / "assets").is_dir() else None,
                        )
                    )

    if include_appdata:
        appdata = os.environ.get("APPDATA", "")
        if appdata:
            app_mc = Path(appdata) / ".minecraft"
            if app_mc.is_dir():
                _scan_mc_root(app_mc, "appdata", seen_jars, found)

    found.sort(key=lambda s: (0 if s.source_type == "workspace" else 1, _parse_version_key(s.version)))
    return found


def pick_default_source(sources: list[MCSource], preferred_version: str = DEFAULT_PREFERRED_VERSION) -> MCSource:
    for src_type in ("workspace", "appdata", "custom"):
        for s in sources:
            if s.source_type == src_type and s.version == preferred_version:
                return s
    ws = [s for s in sources if s.source_type == "workspace"]
    pool = ws if ws else sources
    return max(pool, key=lambda s: _parse_version_key(s.version))


def select_source(sources: list[MCSource], version_arg: str | None, interactive: bool) -> MCSource | None:
    if not sources:
        return None

    if version_arg:
        v = version_arg.strip()
        if v.lower() == "latest":
            ws = [s for s in sources if s.source_type == "workspace"]
            pool = ws if ws else sources
            return max(pool, key=lambda s: _parse_version_key(s.version))
        if v.lower() == "oldest":
            return min(sources, key=lambda s: _parse_version_key(s.version))
        exact = [s for s in sources if s.version == v]
        if exact:
            return exact[0]
        prefix = [s for s in sources if s.version.startswith(v)]
        if prefix:
            return max(prefix, key=lambda s: _parse_version_key(s.version))
        return None

    default_src = pick_default_source(sources)
    if not interactive:
        return default_src

    print("\n检测到以下 Minecraft 游戏版本：", file=sys.stderr)
    default_idx = sources.index(default_src) + 1
    for i, s in enumerate(sources, start=1):
        tag = " [默认]" if i == default_idx else ""
        loc = "工作区" if s.source_type == "workspace" else "系统目录"
        idx_txt = f" | 音频索引: {s.asset_index_id}" if s.asset_index_id else ""
        print(f"  {i:>2}) {s.version:<14} ({loc}{idx_txt}){tag}", file=sys.stderr)

    while True:
        try:
            raw = input(f"\n请输入版本序号或版本号 [直接回车默认 {default_src.version}]: ").strip()
        except EOFError:
            return default_src
        if raw == "":
            return default_src
        if raw.isdigit():
            idx = int(raw) - 1
            if 0 <= idx < len(sources):
                return sources[idx]
        for s in sources:
            if s.version == raw:
                return s
        print(f"无效选择 '{raw}'，请重新输入 1~{len(sources)} 的序号或准确版本号。", file=sys.stderr)


def discover_manifests() -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    if not MANIFESTS_DIR.is_dir():
        return items
    for p in sorted(MANIFESTS_DIR.glob("*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            items.append({
                "name": str(data.get("name") or p.stem),
                "description": str(data.get("description") or ""),
                "path": str(p.resolve()),
                "task_count": str(len(data.get("tasks", []))),
            })
        except Exception:
            continue
    return items


def resolve_manifest_path(manifest_arg: str | None) -> Path:
    if not manifest_arg:
        p = MANIFESTS_DIR / f"{DEFAULT_MANIFEST_NAME}.json"
        if p.is_file():
            return p
        raise FileNotFoundError(f"未找到默认清单文件：{p}")

    cand = Path(manifest_arg)
    if cand.is_file():
        return cand.resolve()

    short_name = manifest_arg[:-5] if manifest_arg.endswith(".json") else manifest_arg
    preset = MANIFESTS_DIR / f"{short_name}.json"
    if preset.is_file():
        return preset.resolve()

    raise FileNotFoundError(f"未找到指定提取清单：{manifest_arg}")


# ---------------------------------------------------------------------------
# 图像读取与通用 Pixel 算子
# ---------------------------------------------------------------------------

class JarAssetReader:
    def __init__(self, zf: zipfile.ZipFile) -> None:
        self.zf = zf
        self.namelist = sorted(zf.namelist())
        self.nameset = set(self.namelist)
        self.is_chest_115_plus = "assets/minecraft/textures/block/beehive_front.png" in self.nameset

    def find_first(self, candidates: tuple[str, ...] | list[str]) -> str | None:
        for rel in candidates:
            full = rel if rel.startswith("assets/") else f"assets/minecraft/textures/{rel}"
            if full in self.nameset:
                return full
        return None

    def read_bytes(self, inner_path: str) -> bytes:
        return self.zf.read(inner_path)

    def read_png(self, candidates: str | tuple[str, ...] | list[str]) -> Image.Image | None:
        cands = (candidates,) if isinstance(candidates, str) else candidates
        hit = self.find_first(cands)
        if not hit:
            return None
        return Image.open(io.BytesIO(self.zf.read(hit))).convert("RGBA")

    def match_files(self, pattern: str) -> list[str]:
        """支持相对 textures/ 路径、assets/ 路径、通配符或关键词匹配 jar 内文件"""
        pat = pattern.strip().replace("\\", "/")
        prefix_kind = ""
        if ":" in pat and not pat.startswith("assets/"):
            prefix_kind, pat = pat.split(":", 1)
            prefix_kind = prefix_kind.strip().lower()

        has_glob = any(ch in pat for ch in ("*", "?", "["))
        matched: list[str] = []
        for full in self.namelist:
            if full.endswith("/"):
                continue
            if prefix_kind in ("texture", "tex") and not full.startswith("assets/minecraft/textures/"):
                continue
            elif prefix_kind == "item" and not (
                full.startswith("assets/minecraft/textures/item/") or full.startswith("assets/minecraft/textures/items/")
            ):
                continue
            elif prefix_kind == "block" and not (
                full.startswith("assets/minecraft/textures/block/") or full.startswith("assets/minecraft/textures/blocks/")
            ):
                continue
            elif prefix_kind == "entity" and not full.startswith("assets/minecraft/textures/entity/"):
                continue

            rel_tex = full[len("assets/minecraft/textures/"):] if full.startswith("assets/minecraft/textures/") else full
            rel_mc = full[len("assets/minecraft/"):] if full.startswith("assets/minecraft/") else full
            if has_glob:
                if (
                    fnmatch.fnmatch(full, pat)
                    or fnmatch.fnmatch(rel_tex, pat)
                    or fnmatch.fnmatch(rel_mc, pat)
                    or fnmatch.fnmatch(Path(full).name, pat)
                ):
                    matched.append(full)
            else:
                low = pat.lower()
                if low in full.lower():
                    matched.append(full)
        return matched


def tint_image(im: Image.Image, rgb: tuple[int, int, int] | list[int]) -> Image.Image:
    im = im.convert("RGBA")
    r_mul, g_mul, b_mul = rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0
    out = Image.new("RGBA", im.size)
    src = im.load()
    dst = out.load()
    for y in range(im.height):
        for x in range(im.width):
            r, g, b, a = src[x, y]
            dst[x, y] = (int(r * r_mul), int(g * g_mul), int(b * b_mul), a)
    return out


def strip_to_frames(im: Image.Image, max_frames: int = 16) -> Image.Image:
    """将竖排动态贴图（如 16x512）切出前 max_frames 帧并拼为横向精灵表"""
    w = im.width
    if w <= 0 or im.height < w:
        return im
    frame_cnt = min(max_frames, im.height // w)
    sheet = Image.new("RGBA", (w * frame_cnt, w), (0, 0, 0, 0))
    for i in range(frame_cnt):
        frame = im.crop((0, i * w, w, (i + 1) * w))
        sheet.paste(frame, (i * w, 0), frame)
    return sheet


def _pad_to_size(im: Image.Image, target_size: tuple[int, int]) -> Image.Image:
    if im.size == target_size:
        return im
    canvas = Image.new("RGBA", target_size, (0, 0, 0, 0))
    canvas.paste(im, (0, 0), im)
    return canvas


def make_fallback_dirt_path(reader: JarAssetReader) -> Image.Image:
    base = reader.read_png(("blocks/coarse_dirt.png", "blocks/dirt.png", "block/dirt.png"))
    if base is None:
        return Image.new("RGBA", (16, 16), (148, 126, 78, 255))
    return tint_image(ImageEnhance.Brightness(base).enhance(1.25), (225, 200, 145))


def make_fallback_totem() -> Image.Image:
    im = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    gold, dark, gem = (242, 204, 80, 255), (176, 128, 36, 255), (56, 224, 108, 255)
    d.rectangle((5, 2, 10, 7), fill=gold, outline=dark)
    d.rectangle((2, 6, 13, 8), fill=gold, outline=dark)
    d.rectangle((6, 7, 9, 13), fill=gold, outline=dark)
    d.point([(6, 4), (9, 4)], fill=gem)
    return im


def synthesize_wooden_barrel(planks: Image.Image) -> Image.Image:
    barrel = planks.copy()
    px = barrel.load()
    for y_band in (3, 4, 11, 12):
        for x in range(16):
            _, _, _, a = px[x, y_band]
            if x in (0, 15):
                px[x, y_band] = (46, 48, 54, a)
            else:
                px[x, y_band] = (86, 90, 98, a) if y_band in (3, 11) else (62, 65, 72, a)
    for i in range(16):
        px[i, 0] = (72, 52, 32, 255)
        px[i, 15] = (62, 44, 26, 255)
        px[0, i] = (72, 52, 32, 255)
        px[15, i] = (62, 44, 26, 255)
    return barrel


def _overlay_armor_humanoid(frame: Image.Image, armor: Image.Image, bob: int, l_ay: int, r_ay: int, is_zombie: bool, narrow_arms: bool = False) -> None:
    helmet = Image.alpha_composite(armor.crop((8, 8, 16, 16)), armor.crop((40, 8, 48, 16)))
    chest = armor.crop((20, 20, 28, 29))
    arm_off = 1 if is_zombie else 0
    if narrow_arms:
        arm_pauldron = armor.crop((44, 20, 46, 25))
        frame.paste(chest, (8, 9 + bob), chest)
        frame.paste(arm_pauldron, (6, 9 + bob + l_ay), arm_pauldron)
        frame.paste(arm_pauldron, (16, 9 + bob + r_ay), arm_pauldron)
    else:
        arm_pauldron = armor.crop((44, 20, 47, 26))
        frame.paste(chest, (8, 9 + bob), chest)
        frame.paste(arm_pauldron, (5 - arm_off, 9 + bob + l_ay), arm_pauldron)
        frame.paste(arm_pauldron, (16 + arm_off, 9 + bob + r_ay), arm_pauldron)
    frame.paste(helmet, (8, 1 + bob), helmet)


def build_humanoid_sheet(skin: Image.Image, is_zombie: bool = False, armor: Image.Image | None = None) -> Image.Image:
    skin = skin.convert("RGBA")
    head = Image.alpha_composite(skin.crop((8, 8, 16, 16)), skin.crop((40, 8, 48, 16)))
    torso = skin.crop((20, 20, 28, 29))
    r_arm = skin.crop((44, 20, 47, 28))
    r_leg = skin.crop((4, 20, 8, 27))

    if skin.height >= 64:
        l_arm = skin.crop((36, 52, 39, 60))
        if l_arm.getbbox() is None:
            l_arm = r_arm.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        l_leg = skin.crop((20, 52, 24, 59))
        if l_leg.getbbox() is None:
            l_leg = r_leg.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    else:
        l_arm = r_arm.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        l_leg = r_leg.transpose(Image.Transpose.FLIP_LEFT_RIGHT)

    sheet = Image.new("RGBA", (96, 24), (0, 0, 0, 0))
    poses = [(0, 0, 0, 0, 0), (-1, -1, 1, 1, -1), (0, 0, 0, 0, 0), (-1, 1, -1, -1, 1)]
    for i, (bob, l_ly, r_ly, l_ay, r_ay) in enumerate(poses):
        frame = Image.new("RGBA", (24, 24), (0, 0, 0, 0))
        frame.paste(l_leg, (8, 16 + l_ly), l_leg)
        frame.paste(r_leg, (12, 16 + r_ly), r_leg)
        frame.paste(torso, (8, 9 + bob), torso)
        arm_off = 1 if is_zombie else 0
        frame.paste(l_arm, (5 - arm_off, 9 + bob + l_ay), l_arm)
        frame.paste(r_arm, (16 + arm_off, 9 + bob + r_ay), r_arm)
        frame.paste(head, (8, 1 + bob), head)
        if armor is not None:
            _overlay_armor_humanoid(frame, armor, bob, l_ay, r_ay, is_zombie, False)
        sheet.paste(frame, (i * 24, 0), frame)
    return sheet


def build_skeleton_sheet(skin: Image.Image, armor: Image.Image | None = None) -> Image.Image:
    skin = skin.convert("RGBA")
    head = skin.crop((8, 8, 16, 16))
    torso = skin.crop((20, 20, 28, 29))
    arm = skin.crop((42, 18, 44, 26))
    leg = skin.crop((2, 18, 4, 25))
    sheet = Image.new("RGBA", (96, 24), (0, 0, 0, 0))
    poses = [(0, 0, 0, 0, 0), (-1, -1, 1, 1, -1), (0, 0, 0, 0, 0), (-1, 1, -1, -1, 1)]
    for i, (bob, l_ly, r_ly, l_ay, r_ay) in enumerate(poses):
        frame = Image.new("RGBA", (24, 24), (0, 0, 0, 0))
        frame.paste(leg, (9, 15 + max(0, l_ly)), leg)
        frame.paste(leg, (13, 15 + max(0, r_ly)), leg)
        frame.paste(torso, (8, 9 + bob), torso)
        frame.paste(arm, (6, 9 + bob + l_ay), arm)
        frame.paste(arm, (16, 9 + bob + r_ay), arm)
        frame.paste(head, (8, 1 + bob), head)
        if armor is not None:
            _overlay_armor_humanoid(frame, armor, bob, l_ay, r_ay, False, True)
        sheet.paste(frame, (i * 24, 0), frame)
    return sheet


def build_enderman_sheet(skin: Image.Image, eyes: Image.Image | None = None) -> Image.Image:
    skin = skin.convert("RGBA")
    head = skin.crop((8, 8, 16, 16))
    if eyes is not None:
        head = Image.alpha_composite(head, eyes.convert("RGBA").crop((8, 8, 16, 16)))
    torso = skin.crop((36, 20, 44, 31))
    arm = skin.crop((58, 2, 60, 16))
    leg = skin.crop((58, 18, 60, 32))
    sheet = Image.new("RGBA", (96, 32), (0, 0, 0, 0))
    poses = [(0, 0, 0, 0, 0), (-1, -1, 1, 1, -1), (0, 0, 0, 0, 0), (-1, 1, -1, -1, 1)]
    for i, (bob, l_ly, r_ly, l_ay, r_ay) in enumerate(poses):
        frame = Image.new("RGBA", (24, 32), (0, 0, 0, 0))
        frame.paste(leg, (9, 18 + l_ly), leg)
        frame.paste(leg, (13, 18 + r_ly), leg)
        frame.paste(torso, (8, 9 + bob), torso)
        frame.paste(arm, (6, 9 + bob + l_ay), arm)
        frame.paste(arm, (16, 9 + bob + r_ay), arm)
        frame.paste(head, (8, 1 + bob), head)
        sheet.paste(frame, (i * 24, 0), frame)
    return sheet


def build_witch_sheet(skin: Image.Image) -> Image.Image:
    skin = skin.convert("RGBA")
    face = skin.crop((8, 8, 16, 18))
    nose = skin.crop((26, 2, 28, 6))
    hat_brim = skin.crop((10, 74, 20, 76))
    hat_mid = skin.crop((7, 83, 14, 87))
    hat_tip = skin.crop((4, 91, 8, 94))
    robe = skin.crop((22, 26, 30, 38))
    hem = skin.crop((6, 44, 14, 52))
    arms = skin.crop((46, 24, 54, 30))
    foot = skin.crop((4, 22, 8, 25))
    sheet = Image.new("RGBA", (96, 28), (0, 0, 0, 0))
    poses = [(0, 0, 0), (-1, -1, 1), (0, 0, 0), (-1, 1, -1)]
    for i, (bob, l_ly, r_ly) in enumerate(poses):
        frame = Image.new("RGBA", (24, 28), (0, 0, 0, 0))
        frame.paste(foot, (8, 24 + max(0, l_ly)), foot)
        frame.paste(foot, (12, 24 + max(0, r_ly)), foot)
        frame.paste(hem, (8, 18 + bob), hem)
        frame.paste(robe, (8, 12 + bob), robe)
        frame.paste(arms, (8, 14 + bob), arms)
        frame.paste(face, (8, 4 + bob), face)
        frame.paste(nose, (11, 9 + bob), nose)
        frame.paste(hat_brim, (7, 4 + bob), hat_brim)
        frame.paste(hat_mid, (8, 1 + bob), hat_mid)
        frame.paste(hat_tip, (11, 0 + max(0, bob)), hat_tip)
        sheet.paste(frame, (i * 24, 0), frame)
    return sheet


def build_iron_golem_sheet(skin: Image.Image) -> Image.Image:
    skin = skin.convert("RGBA")
    head = skin.crop((8, 8, 16, 18))
    nose = skin.crop((26, 2, 28, 6))
    chest = skin.crop((11, 51, 29, 63))
    waist = skin.crop((6, 76, 15, 81))
    r_arm = skin.crop((66, 27, 70, 47))
    l_arm = skin.crop((66, 64, 70, 84))
    r_leg = skin.crop((42, 5, 48, 16))
    l_leg = skin.crop((65, 5, 71, 16))
    sheet = Image.new("RGBA", (128, 32), (0, 0, 0, 0))
    poses = [(0, 0, 0, 0, 0), (-1, -1, 1, 2, -2), (0, 0, 0, 0, 0), (-1, 1, -1, -2, 2)]
    for i, (bob, l_ly, r_ly, l_ay, r_ay) in enumerate(poses):
        frame = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
        frame.paste(l_leg, (10, 21 + l_ly), l_leg)
        frame.paste(r_leg, (16, 21 + r_ly), r_leg)
        frame.paste(waist, (11, 17 + bob), waist)
        frame.paste(chest, (7, 7 + bob), chest)
        frame.paste(l_arm, (3, 7 + bob + l_ay), l_arm)
        frame.paste(r_arm, (25, 7 + bob + r_ay), r_arm)
        frame.paste(head, (12, 0 + max(0, bob)), head)
        frame.paste(nose, (15, 6 + max(0, bob)), nose)
        sheet.paste(frame, (i * 32, 0), frame)
    return sheet


def build_creeper_sheet(skin: Image.Image) -> Image.Image:
    head = skin.crop((8, 8, 16, 16))
    body = skin.crop((20, 20, 28, 30))
    foot = skin.crop((4, 20, 8, 26))
    sheet = Image.new("RGBA", (96, 24), (0, 0, 0, 0))
    poses = [(0, 0, 0), (-1, -1, 1), (0, 0, 0), (-1, 1, -1)]
    for i, (bob, fl_y, fr_y) in enumerate(poses):
        frame = Image.new("RGBA", (24, 24), (0, 0, 0, 0))
        frame.paste(foot, (7, 17 + fl_y), foot)
        frame.paste(foot, (13, 17 + fr_y), foot)
        frame.paste(body, (8, 9 + bob), body)
        frame.paste(head, (8, 1 + bob), head)
        sheet.paste(frame, (i * 24, 0), frame)
    return sheet


def build_spider_sheet(skin: Image.Image) -> Image.Image:
    abdomen = skin.crop((12, 20, 22, 28))
    thorax = skin.crop((6, 6, 12, 11))
    head = skin.crop((40, 12, 48, 19))
    leg_h = skin.crop((20, 2, 26, 4))
    sheet = Image.new("RGBA", (96, 24), (0, 0, 0, 0))
    for i in range(4):
        frame = Image.new("RGBA", (24, 24), (0, 0, 0, 0))
        phase = 1 if i % 2 == 1 else 0
        for idx, base_y in enumerate([7, 10, 13, 16]):
            dy_l = -1 if (idx + phase) % 2 == 0 else 1
            dy_r = 1 if (idx + phase) % 2 == 0 else -1
            frame.paste(leg_h, (2, base_y + dy_l), leg_h)
            frame.paste(leg_h.transpose(Image.Transpose.FLIP_LEFT_RIGHT), (16, base_y + dy_r), leg_h)
        frame.paste(abdomen, (7, 3), abdomen)
        frame.paste(thorax, (9, 10), thorax)
        frame.paste(head, (8, 14 + (1 if phase else 0)), head)
        sheet.paste(frame, (i * 24, 0), frame)
    return sheet


def build_wither_boss_sheet(wither: Image.Image) -> tuple[Image.Image, Image.Image]:
    head_main = wither.crop((8, 8, 16, 16))
    head_side = wither.crop((38, 6, 44, 12))
    shoulder = wither.crop((3, 18, 21, 21))
    spine_seg = wither.crop((3, 23, 6, 31))
    rib_bar = wither.crop((4, 20, 14, 22))
    sheet = Image.new("RGBA", (128, 28), (0, 0, 0, 0))
    for i, (hover_y, side_y) in enumerate([(0, 0), (-1, 1), (-2, 0), (-1, -1)]):
        frame = Image.new("RGBA", (32, 28), (0, 0, 0, 0))
        frame.paste(spine_seg, (14, 13 + hover_y), spine_seg)
        frame.paste(rib_bar, (11, 14 + hover_y), rib_bar)
        frame.paste(rib_bar, (11, 17 + hover_y), rib_bar)
        frame.paste(rib_bar.crop((1, 0, 9, 2)), (12, 20 + hover_y), rib_bar.crop((1, 0, 9, 2)))
        frame.paste(shoulder, (7, 10 + hover_y), shoulder)
        frame.paste(head_side, (4, 5 + hover_y + side_y), head_side)
        frame.paste(head_side, (22, 5 + hover_y - side_y), head_side)
        frame.paste(head_main, (12, 2 + hover_y), head_main)
        sheet.paste(frame, (i * 32, 0), frame)
    skull = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    skull.paste(head_main, (1, 1), head_main)
    return sheet, skull


def build_xp_orb_sheet(orb_atlas: Image.Image) -> Image.Image:
    sheet = Image.new("RGBA", (64, 16), (0, 0, 0, 0))
    cells = [(0, 0), (1, 0), (2, 0), (1, 0)]
    tints = [(185, 255, 70), (120, 255, 95), (90, 255, 160), (150, 255, 80)]
    for i, ((cx, cy), rgb) in enumerate(zip(cells, tints)):
        cell = orb_atlas.crop((cx * 16, cy * 16, (cx + 1) * 16, (cy + 1) * 16))
        sheet.paste(tint_image(ImageEnhance.Brightness(cell).enhance(1.8), rgb), (i * 16, 0), cell)
    return sheet


# ---------------------------------------------------------------------------
# 通用音效工具
# ---------------------------------------------------------------------------

def synth_wav(path: Path, duration: float, freq_start: float, freq_end: float, wave_type: str = "square", volume: float = 0.35) -> None:
    sample_rate = 22050
    n_samples = int(sample_rate * duration)
    with wave.open(str(path), "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        phase = 0.0
        for i in range(n_samples):
            t = i / max(1, n_samples - 1)
            freq = freq_start + (freq_end - freq_start) * t
            env = (1.0 - t) ** 1.4
            phase += 2.0 * math.pi * freq / sample_rate
            if wave_type == "noise":
                val = random.uniform(-1.0, 1.0)
            elif wave_type == "sine":
                val = math.sin(phase)
            else:
                val = 1.0 if math.sin(phase) >= 0 else -1.0
            sample = max(-32767, min(32767, int(val * env * volume * 32767)))
            frames.extend(struct.pack("<h", sample))
        wf.writeframes(bytes(frames))


def _load_audio_objects(src: MCSource, explicit_assets_dir: Path | None) -> tuple[dict[str, Any], Path | None, str | None]:
    idx_path, obj_root = _resolve_audio_index(src, explicit_assets_dir)
    if idx_path and idx_path.is_file():
        objs = json.loads(idx_path.read_text(encoding="utf-8")).get("objects", {})
        return objs, obj_root, idx_path.stem
    return {}, obj_root, None


def _export_single_sound(
    sound_name: str,
    mc_keys: list[str] | tuple[str, ...],
    synth_args: list[Any] | tuple[Any, ...] | None,
    out_dir: Path,
    objs: dict[str, Any],
    obj_root: Path | None,
    rec: ExtractRecorder,
    category: str = "audio",
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for ext in (".ogg", ".wav"):
        old = out_dir / f"{sound_name}{ext}"
        if old.exists():
            old.unlink()

    if obj_root is not None:
        for mc_key in mc_keys:
            entry = objs.get(mc_key)
            if entry and isinstance(entry, dict) and "hash" in entry:
                h = entry["hash"]
                obj_file = obj_root / h[:2] / h
                if obj_file.is_file():
                    out = out_dir / f"{sound_name}.ogg"
                    shutil.copy2(obj_file, out)
                    rec.add_output(f"{category}_ogg", out)
                    return

    if synth_args:
        out = out_dir / f"{sound_name}.wav"
        synth_wav(out, *synth_args)
        rec.add_output(f"{category}_wav", out)
        rec.add_fallback(category, sound_name, f"索引中缺失正版音效 {mc_keys[0]}，已合成 .wav 兜底")
    else:
        rec.warnings.append(f"未找到音效 {sound_name}（尝试：{mc_keys}）")
        rec.add_fallback(category, sound_name, "未找到正版音效且未提供合成兜底参数")


# ---------------------------------------------------------------------------
# 清单任务执行引擎（表驱动派发 OP_HANDLERS）
# ---------------------------------------------------------------------------

class ManifestContext:
    def __init__(self, src: MCSource, reader: JarAssetReader, out_dir: Path, explicit_assets_dir: Path | None, rec: ExtractRecorder) -> None:
        self.src = src
        self.reader = reader
        self.out_dir = out_dir
        self.rec = rec
        self.objs, self.obj_root, self.resolved_idx_id = _load_audio_objects(src, explicit_assets_dir)
        if not self.objs:
            rec.warnings.append(f"版本 {src.version} 未找到可用 assets/indexes 音效索引")

    def save_img(self, category: str, rel_out: str, img: Image.Image) -> Path:
        out = self.out_dir / rel_out
        out.parent.mkdir(parents=True, exist_ok=True)
        img.save(out)
        self.rec.add_output(category, out)
        return out


def _op_texture(ctx: ManifestContext, task: dict[str, Any]) -> None:
    cands = task["candidates"]
    im = ctx.reader.read_png(cands)
    if im is None and "fallback_tint" in task:
        fb = task["fallback_tint"]
        base_im = ctx.reader.read_png(fb["from"])
        if base_im is not None:
            im = tint_image(base_im, fb["tint"])
            ctx.rec.add_fallback(task.get("category", "textures"), Path(task["out"]).name, f"当前版本缺失 {cands[0]}，已用同系贴图着色兜底")
    if im is None:
        raise FileNotFoundError(f"无法提取贴图 {task['out']}，尝试路径：{cands}")
    if task.get("brighten"):
        rgb_part = ImageEnhance.Brightness(im).enhance(float(task["brighten"]))
        rgb_part.putalpha(im.split()[3])
        im = rgb_part
    if "tint" in task:
        im = tint_image(im, task["tint"])
    if "overlay" in task:
        ov = ctx.reader.read_png(task["overlay"])
        if ov is not None and ov.getbbox() is not None:
            im = Image.alpha_composite(im, ov)
    ctx.save_img(task.get("category", "textures"), task["out"], im)


def _op_tinted(ctx: ManifestContext, task: dict[str, Any]) -> None:
    cands = task["candidates"]
    im = ctx.reader.read_png(cands)
    if im is None:
        raise FileNotFoundError(f"无法提取着色贴图 {task['out']}，尝试路径：{cands}")
    ctx.save_img(task.get("category", "textures"), task["out"], tint_image(im, task["tint"]))


def _op_crop(ctx: ManifestContext, task: dict[str, Any]) -> None:
    im = ctx.reader.read_png(task["candidates"])
    if im is None:
        raise FileNotFoundError(f"无法提取裁剪贴图 {task['out']}")
    x, y, w, h = task["box"]
    cropped = im.crop((x, y, x + w, y + h))
    if task.get("flip_y"):
        cropped = cropped.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    if "tint" in task:
        cropped = tint_image(cropped, task["tint"])
    if "pad" in task:
        cropped = _pad_to_size(cropped, tuple(task["pad"]))
    ctx.save_img(task.get("category", "textures"), task["out"], cropped)


def _op_strip_first(ctx: ManifestContext, task: dict[str, Any]) -> None:
    im = ctx.reader.read_png(task["candidates"])
    if im is None:
        raise FileNotFoundError(f"无法提取动画首帧 {task['out']}")
    w = im.width
    frame = im.crop((0, 0, w, min(w, im.height)))
    if "tint" in task:
        frame = tint_image(frame, task["tint"])
    ctx.save_img(task.get("category", "textures"), task["out"], frame)


def _op_strip_sheet(ctx: ManifestContext, task: dict[str, Any]) -> None:
    im = ctx.reader.read_png(task["candidates"])
    if im is None:
        raise FileNotFoundError(f"无法提取动画条 {task['out']}")
    sheet = strip_to_frames(im, int(task.get("max_frames", 16)))
    if "tint" in task:
        sheet = tint_image(sheet, task["tint"])
    ctx.save_img(task.get("category", "textures"), task["out"], sheet)


def _op_alpha_composite(ctx: ManifestContext, task: dict[str, Any]) -> None:
    base = ctx.reader.read_png(task["base"])
    overlay = ctx.reader.read_png(task["overlay"])
    if base is None or overlay is None:
        raise FileNotFoundError(f"无法提取叠层贴图 {task['out']}（base={task['base']}, overlay={task['overlay']}）")
    if "base_tint" in task:
        base = tint_image(base, task["base_tint"])
    if "overlay_tint" in task:
        overlay = tint_image(overlay, task["overlay_tint"])
    ctx.save_img(task.get("category", "items"), task["out"], Image.alpha_composite(base, overlay))


def _op_pack_frames(ctx: ManifestContext, task: dict[str, Any]) -> None:
    """将多张独立粒子帧水平拼合成一张精灵图，缺失时按兜底图或占位透明框降级。"""
    frames_cands: list[list[str]] = task["frames"]
    imgs: list[Image.Image] = []
    for cands in frames_cands:
        im = ctx.reader.read_png(cands)
        if im is not None:
            imgs.append(im)
    if not imgs:
        fb_cands = task.get("fallback_candidates")
        fb = ctx.reader.read_png(fb_cands) if fb_cands else None
        if fb is not None:
            imgs = [fb]
            ctx.rec.add_fallback(task.get("category", "particles"), Path(task["out"]).name, f"当前版本缺失序列帧，已降级为 {fb_cands[0]}")
        else:
            sz = int(task.get("fallback_size", 16))
            imgs = [Image.new("RGBA", (sz, sz), (255, 255, 255, 0))]
            ctx.rec.add_fallback(task.get("category", "particles"), Path(task["out"]).name, "当前版本缺失粒子帧，已生成空白兜底帧")
    fw = max(im.width for im in imgs)
    fh = max(im.height for im in imgs)
    sheet = Image.new("RGBA", (fw * len(imgs), fh), (0, 0, 0, 0))
    for i, im in enumerate(imgs):
        frame = _pad_to_size(im, (fw, fh))
        if "tint" in task:
            frame = tint_image(frame, task["tint"])
        sheet.paste(frame, (i * fw, 0))
    ctx.save_img(task.get("category", "particles"), task["out"], sheet)


def _op_dirt_path(ctx: ManifestContext, task: dict[str, Any]) -> None:
    im = ctx.reader.read_png(task["candidates"])
    if im is None:
        im = make_fallback_dirt_path(ctx.reader)
        ctx.rec.add_fallback(task.get("category", "blocks"), Path(task["out"]).name, "版本早于 1.9 无草径贴图，使用泥土染色兜底")
    ctx.save_img(task.get("category", "blocks"), task["out"], im)


def _op_wooden_barrel(ctx: ManifestContext, task: dict[str, Any]) -> None:
    official = ctx.reader.read_png(("block/barrel_side.png",))
    if official is not None:
        img = official
    else:
        planks = ctx.reader.read_png(("block/oak_planks.png", "blocks/planks_oak.png"))
        if planks is None:
            raise FileNotFoundError("无法找到 oak_planks / planks_oak 合成木桶")
        img = synthesize_wooden_barrel(planks)
    ctx.save_img(task.get("category", "blocks"), task["out"], img)


def _op_totem(ctx: ManifestContext, task: dict[str, Any]) -> None:
    im = ctx.reader.read_png(task["candidates"])
    if im is None:
        im = make_fallback_totem()
        ctx.rec.add_fallback(task.get("category", "items"), Path(task["out"]).name, "版本早于 1.11 无不死图腾贴图，使用像素绘制兜底")
    ctx.save_img(task.get("category", "items"), task["out"], im)


def _op_compass_arrow(ctx: ManifestContext, task: dict[str, Any]) -> None:
    frame_idx = int(task.get("frame", 24))
    cands = task.get("candidates", [f"item/compass_{frame_idx:02d}.png", f"items/compass_{frame_idx:02d}.png"])
    compass = ctx.reader.read_png(cands)
    if compass is None:
        strip = ctx.reader.read_png(("items/compass.png", "item/compass.png"))
        if strip is not None:
            y_off = frame_idx * 16 if strip.height >= (frame_idx + 1) * 16 else 0
            compass = strip.crop((0, y_off, 16, y_off + 16))
        else:
            compass = Image.new("RGBA", (16, 16), (220, 60, 60, 255))
            ctx.rec.add_fallback(task.get("category", "items"), Path(task["out"]).name, "未找到 compass 贴图，使用纯色占位")
    ctx.save_img(task.get("category", "items"), task["out"], compass)


def _op_freeze_clock(ctx: ManifestContext, task: dict[str, Any]) -> None:
    clock_raw = ctx.reader.read_png(task.get("candidates", ["item/clock_00.png", "items/clock_00.png"]))
    if clock_raw is None:
        strip = ctx.reader.read_png(("items/clock.png", "item/clock.png"))
        if strip is not None:
            clock_raw = strip.crop((0, 0, 16, 16))
        else:
            clock_raw = Image.new("RGBA", (16, 16), (180, 230, 255, 255))
            ctx.rec.add_fallback(task.get("category", "items"), Path(task["out"]).name, "未找到 clock 贴图，使用纯色占位")
    _, _, _, a_ch = clock_raw.split()
    clock_gray = clock_raw.convert("L").convert("RGBA")
    clock_gray.putalpha(a_ch)
    clock_bright = ImageEnhance.Brightness(clock_gray).enhance(1.35)
    ctx.save_img(task.get("category", "items"), task["out"], tint_image(clock_bright, task.get("tint", [140, 225, 255])))


def _op_chest_icon(ctx: ManifestContext, task: dict[str, Any]) -> None:
    chest_uv = ctx.reader.read_png(("entity/chest/normal.png",))
    if chest_uv is None:
        raise FileNotFoundError("无法提取 entity/chest/normal.png")
    chest_img = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    if ctx.reader.is_chest_115_plus:
        lid_front = chest_uv.crop((42, 14, 56, 19)).transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        body_front = chest_uv.crop((42, 33, 56, 43)).transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    else:
        lid_front = chest_uv.crop((14, 14, 28, 19))
        body_front = chest_uv.crop((14, 33, 28, 43))
    latch = chest_uv.crop((1, 1, 3, 5))
    chest_img.paste(body_front, (1, 5), body_front)
    chest_img.paste(lid_front, (1, 1), lid_front)
    chest_img.paste(latch, (7, 4), latch)
    ctx.save_img(task.get("category", "items"), task["out"], chest_img)


def _op_anvil_icon(ctx: ManifestContext, task: dict[str, Any]) -> None:
    base_raw = ctx.reader.read_png(task.get("base", ["block/anvil.png", "blocks/anvil_base.png"]))
    top_raw = ctx.reader.read_png(task.get("top", ["block/anvil_top.png", "blocks/anvil_top_damaged_0.png"]))
    if base_raw is None or top_raw is None:
        raise FileNotFoundError("无法提取 block/anvil.png 或 block/anvil_top.png")
    base_rgba = base_raw.convert("RGBA").resize((16, 16), Image.Resampling.NEAREST)
    top_rgba = top_raw.convert("RGBA").resize((16, 16), Image.Resampling.NEAREST)
    anvil_img = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    rows: dict[int, tuple[int, int, str, float]] = {
        2: (2, 14, "top", 2.35),
        3: (1, 15, "top", 1.85),
        4: (1, 15, "base", 1.55),
        5: (2, 14, "base", 1.10),
        6: (4, 12, "base", 0.95),
        7: (5, 11, "base", 1.25),
        8: (5, 11, "base", 1.15),
        9: (5, 11, "base", 1.05),
        10: (4, 12, "top", 1.65),
        11: (3, 13, "base", 1.40),
        12: (2, 14, "base", 1.25),
        13: (2, 14, "base", 1.10),
        14: (2, 14, "base", 0.78),
    }
    src_map = {"top": top_rgba.load(), "base": base_rgba.load()}
    out_px = anvil_img.load()
    for y, (x0, x1, kind, gain) in rows.items():
        spx = src_map[kind]
        for x in range(x0, x1):
            r, g, b, _ = spx[x, y]
            # 对 anvil_top 透明两侧边缘做像素回绕采样，保持金属纹理连贯
            if kind == "top" and spx[x, y][3] < 16:
                r, g, b, _ = spx[4 + ((x - 4) % 8), y]
            edge_shade = 0.80 if (x == x0 or x == x1 - 1) else 1.0
            factor = gain * edge_shade
            out_px[x, y] = (
                min(255, int(r * factor)),
                min(255, int(g * factor)),
                min(255, int(b * factor)),
                255,
            )
    ctx.save_img(task.get("category", "items"), task["out"], anvil_img)


def _op_shield_icon(ctx: ManifestContext, task: dict[str, Any]) -> None:
    raw = ctx.reader.read_png(task.get("candidates", ["entity/shield_base_nopattern.png", "entity/shield_base.png"]))
    if raw is None:
        raise FileNotFoundError("无法提取 entity/shield_base_nopattern.png")
    front = raw.convert("RGBA").crop((1, 1, 13, 23))  # 12x22 实体正面盾板（外圈铁框+内板橡木）
    rim_src = front.crop((0, 0, 12, 1))
    top_rim = front.crop((1, 0, 11, 1)).load()
    wood_inner = front.crop((1, 1, 11, 21)).resize((8, 12), Image.Resampling.NEAREST).load()
    out = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    px = out.load()
    # 以 10x14 铁框橡木盾牌居中绘制于 16x16（保留锐利 1px 原版铁边框与中间高亮）
    for y in range(1, 15):
        for x in range(3, 13):
            is_border = (y == 1 or y == 14 or x == 3 or x == 12)
            if is_border:
                r, g, b, _ = top_rim[(x - 3) % 10, 0]
                if y >= 11 or x == 12:
                    r, g, b = int(r * 0.78), int(g * 0.78), int(b * 0.80)
                else:
                    r, g, b = min(255, int(r * 1.12)), min(255, int(g * 1.12)), min(255, int(b * 1.14))
                px[x, y] = (r, g, b, 255)
            else:
                r, g, b, _ = wood_inner[x - 4, y - 2]
                px[x, y] = (min(255, int(r * 1.15)), min(255, int(g * 1.15)), min(255, int(b * 1.15)), 255)
    # 中心镀铁手柄凸起（还原 MC 手持盾铁扣）
    for yy in range(6, 10):
        for xx in range(7, 9):
            px[xx, yy] = (176, 178, 188, 255) if yy <= 7 else (126, 128, 138, 255)
    _ = rim_src
    ctx.save_img(task.get("category", "items"), task["out"], out)


def _op_immortal_totem(ctx: ManifestContext, task: dict[str, Any]) -> None:
    totem = ctx.reader.read_png(task.get("totem", ["item/totem_of_undying.png", "items/totem.png"]))
    if totem is None:
        totem = make_fallback_totem()
    totem = totem.convert("RGBA").resize((16, 16), Image.Resampling.NEAREST)
    out = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    # 周围注入金苹果祝福光环底晕并镶嵌耀金中心
    tpx = totem.load()
    opx = out.load()
    for y in range(16):
        for x in range(16):
            if tpx[x, y][3] >= 20:
                continue
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < 16 and 0 <= ny < 16 and tpx[nx, ny][3] >= 20:
                        opx[x, y] = (255, 224, 72, 160)
                        break
                if opx[x, y][3] > 0:
                    break
    out = Image.alpha_composite(out, totem)
    px = out.load()
    # 胸口点缀璀璨金苹果宝石光辉
    for yy in range(7, 10):
        for xx in range(7, 9):
            px[xx, yy] = (255, 196, 48, 255) if yy == 7 else (255, 238, 112, 255)
    ctx.save_img(task.get("category", "items"), task["out"], out)


def _read_optional_armor(ctx: ManifestContext, task: dict[str, Any]) -> Image.Image | None:
    cands = task.get("armor_candidates")
    if not cands:
        return None
    armor = ctx.reader.read_png(cands)
    if armor is None:
        return None
    armor = armor.convert("RGBA")
    if "armor_tint" in task:
        armor = tint_image(armor, task["armor_tint"])
    ov_cands = task.get("armor_overlay")
    if ov_cands:
        ov = ctx.reader.read_png(ov_cands)
        if ov is not None:
            armor = Image.alpha_composite(armor, ov.convert("RGBA"))
    return armor


def _op_humanoid_sheet(ctx: ManifestContext, task: dict[str, Any]) -> None:
    skin = ctx.reader.read_png(task["candidates"])
    if skin is None and "fallback_candidates" in task:
        skin = ctx.reader.read_png(task["fallback_candidates"])
        if skin is not None:
            hue_shift = float(task.get("fallback_color_mult", 1.15))
            skin = ImageEnhance.Color(skin).enhance(hue_shift)
            ctx.rec.add_fallback(task.get("category", "entities"), Path(task["out"]).name, f"当前版本缺失皮肤 {task['candidates'][0]}，由备选皮肤兜底")
    if skin is None:
        raise FileNotFoundError(f"无法提取人形皮肤 {task['out']}，尝试：{task['candidates']}")
    armor = _read_optional_armor(ctx, task)
    ctx.save_img(task.get("category", "entities"), task["out"], build_humanoid_sheet(skin, bool(task.get("is_zombie", False)), armor))


def _op_skeleton_sheet(ctx: ManifestContext, task: dict[str, Any]) -> None:
    skin = ctx.reader.read_png(task["candidates"])
    if skin is None:
        raise FileNotFoundError(f"无法提取骷髅皮肤 {task['out']}，尝试：{task['candidates']}")
    armor = _read_optional_armor(ctx, task)
    ctx.save_img(task.get("category", "entities"), task["out"], build_skeleton_sheet(skin, armor))


def _op_enderman_sheet(ctx: ManifestContext, task: dict[str, Any]) -> None:
    skin = ctx.reader.read_png(task["candidates"])
    if skin is None:
        raise FileNotFoundError(f"无法提取末影人贴图 {task['out']}，尝试：{task['candidates']}")
    eyes = ctx.reader.read_png(task.get("eyes_candidates", [])) if "eyes_candidates" in task else None
    ctx.save_img(task.get("category", "entities"), task["out"], build_enderman_sheet(skin, eyes))


def _op_alex_or_fallback(ctx: ManifestContext, task: dict[str, Any]) -> None:
    skin = ctx.reader.read_png(task["candidates"])
    if skin is None:
        steve = ctx.reader.read_png(task["steve_candidates"])
        if steve is None:
            raise FileNotFoundError("既无 alex 皮肤也无 steve 皮肤")
        skin = ImageEnhance.Color(steve).enhance(0.85)
        ctx.rec.add_fallback(task.get("category", "entities"), Path(task["out"]).name, "版本早于 1.8 无 alex 皮肤，由 steve 变体兜底")
    ctx.save_img(task.get("category", "entities"), task["out"], build_humanoid_sheet(skin, False))


def _make_simple_sheet_op(builder: Callable[[Image.Image], Image.Image]) -> Callable[[ManifestContext, dict[str, Any]], None]:
    def _handler(ctx: ManifestContext, task: dict[str, Any]) -> None:
        raw = ctx.reader.read_png(task["candidates"])
        if raw is None:
            raise FileNotFoundError(f"无法提取实体贴图 {task['out']}，尝试：{task['candidates']}")
        ctx.save_img(task.get("category", "entities"), task["out"], builder(raw))
    return _handler


def _op_wither_boss_pair(ctx: ManifestContext, task: dict[str, Any]) -> None:
    raw = ctx.reader.read_png(task["candidates"])
    if raw is None:
        raise FileNotFoundError("无法提取 entity/wither/wither.png")
    sheet, skull = build_wither_boss_sheet(raw)
    ctx.save_img(task.get("category", "entities"), task["out"], sheet)
    if "skull_out" in task:
        ctx.save_img(task.get("skull_category", "items"), task["skull_out"], skull)


def _brighten_heart_container(container: Image.Image) -> Image.Image:
    """保持原版 1px 边框不变，将过暗的灰黑空心内槽微提亮为半透中性灰以清晰呈现残缺对比"""
    out = container.convert("RGBA").copy()
    px = out.load()
    for y in range(out.height):
        for x in range(out.width):
            r, g, b, a = px[x, y]
            if a > 0 and 20 <= r <= 80 and 20 <= g <= 80 and 20 <= b <= 80:
                px[x, y] = (74, 74, 78, 224)
    return out


def _build_heart_variants(
    ctx: ManifestContext,
    cat: str,
    rel_dir: str,
    container: Image.Image,
    container_blink: Image.Image,
    raw_full: Image.Image,
    raw_half: Image.Image,
    raw_full_blink: Image.Image,
    raw_half_blink: Image.Image,
    raw_poison_full: Image.Image,
    raw_poison_half: Image.Image,
    raw_gold_full: Image.Image,
    raw_gold_half: Image.Image,
) -> None:
    bg = _brighten_heart_container(container)
    bg_blink = _brighten_heart_container(container_blink)
    hearts: dict[str, Image.Image] = {
        "heart_bg.png": bg,
        "heart_bg_blink.png": bg_blink,
        "heart_full.png": Image.alpha_composite(bg, raw_full.convert("RGBA")),
        "heart_half.png": Image.alpha_composite(bg, raw_half.convert("RGBA")),
        "heart_full_blink.png": Image.alpha_composite(bg_blink, raw_full_blink.convert("RGBA")),
        "heart_half_blink.png": Image.alpha_composite(bg_blink, raw_half_blink.convert("RGBA")),
        "heart_poison_full.png": Image.alpha_composite(bg, raw_poison_full.convert("RGBA")),
        "heart_poison_half.png": Image.alpha_composite(bg, raw_poison_half.convert("RGBA")),
        "heart_gold_full.png": Image.alpha_composite(bg, raw_gold_full.convert("RGBA")),
        "heart_gold_half.png": Image.alpha_composite(bg, raw_gold_half.convert("RGBA")),
    }
    for fname, him in hearts.items():
        ctx.save_img(cat, f"{rel_dir}/{fname}", him)


def _op_ui_compat(ctx: ManifestContext, task: dict[str, Any]) -> None:
    rel_dir = task.get("out_dir", "textures/ui")
    cat = task.get("category", "ui")
    modern_heart = ctx.reader.read_png(("gui/sprites/hud/heart/full.png",))
    if modern_heart is not None:
        h_bg = ctx.reader.read_png(("gui/sprites/hud/heart/container.png",))
        h_bg_b = ctx.reader.read_png(("gui/sprites/hud/heart/container_blinking.png",)) or h_bg
        h_half = ctx.reader.read_png(("gui/sprites/hud/heart/half.png",))
        h_full_b = ctx.reader.read_png(("gui/sprites/hud/heart/full_blinking.png",)) or modern_heart
        h_half_b = ctx.reader.read_png(("gui/sprites/hud/heart/half_blinking.png",)) or h_half
        h_p_full = ctx.reader.read_png(("gui/sprites/hud/heart/poisoned_full.png",)) or modern_heart
        h_p_half = ctx.reader.read_png(("gui/sprites/hud/heart/poisoned_half.png",)) or h_half
        h_g_full = ctx.reader.read_png(("gui/sprites/hud/heart/absorbing_full.png",)) or modern_heart
        h_g_half = ctx.reader.read_png(("gui/sprites/hud/heart/absorbing_half.png",)) or h_half
        if h_bg is None or h_half is None:
            raise FileNotFoundError("无法提取新版心形 container.png / half.png")
        _build_heart_variants(
            ctx, cat, rel_dir,
            _pad_to_size(h_bg, (9, 9)), _pad_to_size(h_bg_b, (9, 9)),
            _pad_to_size(modern_heart, (9, 9)), _pad_to_size(h_half, (9, 9)),
            _pad_to_size(h_full_b, (9, 9)), _pad_to_size(h_half_b, (9, 9)),
            _pad_to_size(h_p_full, (9, 9)), _pad_to_size(h_p_half, (9, 9)),
            _pad_to_size(h_g_full, (9, 9)), _pad_to_size(h_g_half, (9, 9)),
        )
        sprite_direct: dict[str, tuple[str, tuple[int, int] | None]] = {
            "xp_bg.png": ("gui/sprites/hud/experience_bar_background.png", (182, 5)),
            "xp_fill.png": ("gui/sprites/hud/experience_bar_progress.png", (182, 5)),
            "btn_disabled.png": ("gui/sprites/widget/button_disabled.png", (200, 20)),
            "btn_normal.png": ("gui/sprites/widget/button.png", (200, 20)),
            "btn_hover.png": ("gui/sprites/widget/button_highlighted.png", (200, 20)),
            "slot_sel.png": ("gui/sprites/hud/hotbar_selection.png", (24, 24)),
            "slider.png": ("gui/sprites/widget/slider.png", (200, 20)),
            "slider_hover.png": ("gui/sprites/widget/slider_highlighted.png", (200, 20)),
            "slider_handle.png": ("gui/sprites/widget/slider_handle.png", (8, 20)),
            "slider_handle_hover.png": ("gui/sprites/widget/slider_handle_highlighted.png", (8, 20)),
            "header_separator.png": ("gui/header_separator.png", None),
        }
        for out_name, (rel, size) in sprite_direct.items():
            im = ctx.reader.read_png((rel,))
            if im is None:
                raise FileNotFoundError(f"无法提取新版 UI 碎图 {rel}")
            ctx.save_img(cat, f"{rel_dir}/{out_name}", _pad_to_size(im, size) if size else im)
        hotbar = ctx.reader.read_png(("gui/sprites/hud/hotbar.png",))
        if hotbar is None:
            raise FileNotFoundError("无法提取 gui/sprites/hud/hotbar.png")
        ctx.save_img(cat, f"{rel_dir}/hotbar.png", hotbar)
        ctx.save_img(cat, f"{rel_dir}/weapon_slot.png", hotbar.crop((0, 0, 22, 22)))
        return

    icons = ctx.reader.read_png(("gui/icons.png",))
    widgets = ctx.reader.read_png(("gui/widgets.png",))
    if icons is None or widgets is None:
        raise FileNotFoundError("无法找到 gui/icons.png / gui/widgets.png 或新版 gui/sprites 界面资产")
    _build_heart_variants(
        ctx, cat, rel_dir,
        icons.crop((16, 0, 25, 9)), icons.crop((25, 0, 34, 9)),
        icons.crop((52, 0, 61, 9)), icons.crop((61, 0, 70, 9)),
        icons.crop((70, 0, 79, 9)), icons.crop((79, 0, 88, 9)),
        icons.crop((88, 0, 97, 9)), icons.crop((97, 0, 106, 9)),
        icons.crop((160, 0, 169, 9)), icons.crop((169, 0, 178, 9)),
    )
    atlas_cuts: list[tuple[str, Image.Image, tuple[int, int, int, int]]] = [
        ("xp_bg.png", icons, (0, 64, 182, 69)),
        ("xp_fill.png", icons, (0, 69, 182, 74)),
        ("btn_disabled.png", widgets, (0, 46, 200, 66)),
        ("btn_normal.png", widgets, (0, 66, 200, 86)),
        ("btn_hover.png", widgets, (0, 86, 200, 106)),
        ("hotbar.png", widgets, (0, 0, 182, 22)),
        ("slot_sel.png", widgets, (0, 22, 24, 46)),
        ("weapon_slot.png", widgets, (0, 0, 22, 22)),
        ("slider.png", widgets, (0, 46, 200, 66)),
        ("slider_hover.png", widgets, (0, 46, 200, 66)),
        ("slider_handle.png", widgets, (0, 66, 8, 86)),
        ("slider_handle_hover.png", widgets, (0, 86, 8, 106)),
    ]
    for out_name, sheet_im, box in atlas_cuts:
        ctx.save_img(cat, f"{rel_dir}/{out_name}", sheet_im.crop(box))


def _op_audio_batch(ctx: ManifestContext, task: dict[str, Any]) -> None:
    out_dir = ctx.out_dir / task.get("out_dir", "audio")
    cat = task.get("category", "audio")
    for sound_name, spec in task["sounds"].items():
        _export_single_sound(
            sound_name,
            spec["candidates"],
            spec.get("synth"),
            out_dir,
            ctx.objs,
            ctx.obj_root,
            ctx.rec,
            category=cat,
        )


def _op_audio_single(ctx: ManifestContext, task: dict[str, Any]) -> None:
    rel_out = Path(task["out"])
    out_dir = ctx.out_dir / rel_out.parent
    sound_name = rel_out.stem
    _export_single_sound(
        sound_name,
        task["candidates"],
        task.get("synth"),
        out_dir,
        ctx.objs,
        ctx.obj_root,
        ctx.rec,
        category=task.get("category", "audio"),
    )


OP_HANDLERS: dict[str, Callable[[ManifestContext, dict[str, Any]], None]] = {
    "texture": _op_texture,
    "tinted": _op_tinted,
    "crop": _op_crop,
    "strip_first": _op_strip_first,
    "strip_sheet": _op_strip_sheet,
    "alpha_composite": _op_alpha_composite,
    "pack_frames": _op_pack_frames,
    "dirt_path_or_fallback": _op_dirt_path,
    "wooden_barrel": _op_wooden_barrel,
    "totem_or_fallback": _op_totem,
    "compass_arrow": _op_compass_arrow,
    "freeze_clock": _op_freeze_clock,
    "chest_icon": _op_chest_icon,
    "anvil_icon": _op_anvil_icon,
    "shield_icon": _op_shield_icon,
    "immortal_totem": _op_immortal_totem,
    "humanoid_sheet": _op_humanoid_sheet,
    "alex_or_fallback": _op_alex_or_fallback,
    "skeleton_sheet": _op_skeleton_sheet,
    "enderman_sheet": _op_enderman_sheet,
    "witch_sheet": _make_simple_sheet_op(build_witch_sheet),
    "iron_golem_sheet": _make_simple_sheet_op(build_iron_golem_sheet),
    "creeper_sheet": _make_simple_sheet_op(build_creeper_sheet),
    "spider_sheet": _make_simple_sheet_op(build_spider_sheet),
    "xp_orb_sheet": _make_simple_sheet_op(build_xp_orb_sheet),
    "wither_boss_pair": _op_wither_boss_pair,
    "ui_compat": _op_ui_compat,
    "audio_batch": _op_audio_batch,
    "audio": _op_audio_single,
}


def run_manifest(src: MCSource, manifest_path: Path, out_dir: Path, explicit_assets_dir: Path | None) -> tuple[ExtractRecorder, str]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    rec = ExtractRecorder()
    resolved_idx_id: str | None = None
    with zipfile.ZipFile(src.jar_path, "r") as zf:
        reader = JarAssetReader(zf)
        ctx = ManifestContext(src, reader, out_dir, explicit_assets_dir, rec)
        resolved_idx_id = ctx.resolved_idx_id
        for task in manifest.get("tasks", []):
            op = task.get("op", "")
            handler = OP_HANDLERS.get(op)
            if handler is None:
                raise ValueError(f"清单 {manifest_path} 中包含未知操作类型：'{op}'")
            handler(ctx, task)
    return rec, resolved_idx_id or src.asset_index_id or ""


# ---------------------------------------------------------------------------
# 通用探索检索（--search）与即席提取（--pick / --pick-sound）
# ---------------------------------------------------------------------------

def _match_sound_keys(objs: dict[str, Any], pattern: str) -> list[str]:
    pat = pattern.strip().replace("\\", "/")
    if pat.startswith("sound:"):
        pat = pat[len("sound:"):]
    has_glob = any(ch in pat for ch in ("*", "?", "["))
    hits: list[str] = []
    for k in sorted(objs.keys()):
        if not k.startswith("minecraft/sounds/"):
            continue
        rel = k[len("minecraft/sounds/"):]
        if has_glob:
            if fnmatch.fnmatch(k, pat) or fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(Path(k).name, pat):
                hits.append(k)
        else:
            if pat.lower() in k.lower():
                hits.append(k)
    return hits


def run_search(
    src: MCSource,
    patterns: list[str],
    explicit_assets_dir: Path | None,
    limit: int = 80,
) -> dict[str, Any]:
    jar_hits: list[dict[str, Any]] = []
    sound_hits: list[dict[str, Any]] = []
    seen_j: set[str] = set()
    seen_s: set[str] = set()

    objs, obj_root, resolved_idx = _load_audio_objects(src, explicit_assets_dir)

    with zipfile.ZipFile(src.jar_path, "r") as zf:
        reader = JarAssetReader(zf)
        for pat in patterns:
            low = pat.lower()
            want_sound_only = low.startswith("sound:")
            want_jar_only = any(low.startswith(p) for p in ("jar:", "tex:", "texture:", "item:", "block:", "entity:"))

            if not want_sound_only:
                clean_pat = pat[4:] if low.startswith("jar:") else pat
                for full in reader.match_files(clean_pat):
                    if full in seen_j:
                        continue
                    seen_j.add(full)
                    entry: dict[str, Any] = {
                        "path": full,
                        "rel_texture": full[len("assets/minecraft/textures/"):] if full.startswith("assets/minecraft/textures/") else None,
                    }
                    if full.endswith(".png"):
                        try:
                            im = Image.open(io.BytesIO(reader.read_bytes(full)))
                            entry["size"] = [im.width, im.height]
                        except Exception:
                            pass
                    jar_hits.append(entry)

            if not want_jar_only and objs:
                for sk in _match_sound_keys(objs, pat):
                    if sk in seen_s:
                        continue
                    seen_s.add(sk)
                    h = objs[sk]["hash"]
                    exists = bool(obj_root and (obj_root / h[:2] / h).is_file())
                    sound_hits.append({
                        "key": sk,
                        "rel": sk[len("minecraft/sounds/"):],
                        "available": exists,
                    })

    return {
        "status": "ok",
        "version": src.version,
        "asset_index_id": resolved_idx,
        "jar_total": len(jar_hits),
        "sound_total": len(sound_hits),
        "jar_matches": jar_hits[:limit],
        "sound_matches": sound_hits[:limit],
        "truncated": len(jar_hits) > limit or len(sound_hits) > limit,
    }


def _parse_int_tuple(raw: str | None, expected_len: int, name: str) -> tuple[int, ...] | None:
    if not raw:
        return None
    parts = [p.strip() for p in raw.split(",")]
    if len(parts) != expected_len:
        raise ValueError(f"参数 {name} 需要 {expected_len} 个逗号分隔整数，收到：{raw}")
    return tuple(int(p) for p in parts)


def run_adhoc_pick(
    src: MCSource,
    pick_patterns: list[str],
    sound_patterns: list[str],
    out_dir: Path,
    explicit_assets_dir: Path | None,
    flatten: bool,
    tint_rgb: tuple[int, ...] | None,
    crop_box: tuple[int, ...] | None,
    strip_first: bool,
    sheet_strip: bool,
) -> tuple[ExtractRecorder, str]:
    rec = ExtractRecorder()
    out_dir.mkdir(parents=True, exist_ok=True)
    objs, obj_root, resolved_idx = _load_audio_objects(src, explicit_assets_dir)

    with zipfile.ZipFile(src.jar_path, "r") as zf:
        reader = JarAssetReader(zf)
        matched_files: list[str] = []
        seen_f: set[str] = set()
        for pat in pick_patterns:
            hits = reader.match_files(pat)
            if not hits:
                rec.add_fallback("pick", pat, f"jar 中未匹配到任何匹配模式 '{pat}' 的文件")
            for h in hits:
                if h not in seen_f:
                    seen_f.add(h)
                    matched_files.append(h)

        for full in matched_files:
            rel = full[len("assets/minecraft/"):] if full.startswith("assets/minecraft/") else full
            dest = out_dir / (Path(full).name if flatten else rel)
            dest.parent.mkdir(parents=True, exist_ok=True)

            if full.lower().endswith(".png"):
                im = Image.open(io.BytesIO(reader.read_bytes(full))).convert("RGBA")
                if crop_box is not None:
                    cx, cy, cw, ch = crop_box
                    im = im.crop((cx, cy, cx + cw, cy + ch))
                if strip_first and im.height > im.width and im.width > 0:
                    im = im.crop((0, 0, im.width, im.width))
                elif sheet_strip and im.height > im.width and im.width > 0:
                    im = strip_to_frames(im)
                if tint_rgb is not None:
                    im = tint_image(im, tint_rgb)
                im.save(dest)
                rec.add_output("textures", dest)
            else:
                dest.write_bytes(reader.read_bytes(full))
                rec.add_output("raw_files", dest)

    if sound_patterns:
        if not objs or obj_root is None:
            rec.warnings.append(f"版本 {src.version} 无可用音效索引")
        for pat in sound_patterns:
            sks = _match_sound_keys(objs, pat)
            if not sks:
                rec.add_fallback("audio", pat, f"索引中未匹配到任何音效模式 '{pat}'")
                continue
            for sk in sks:
                entry = objs.get(sk)
                h = entry.get("hash") if isinstance(entry, dict) else None
                src_f = (obj_root / h[:2] / h) if h else None
                if src_f and src_f.is_file():
                    rel = sk[len("minecraft/"):] if sk.startswith("minecraft/") else sk
                    dest = out_dir / (Path(sk).name if flatten else rel)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src_f, dest)
                    rec.add_output("audio_ogg", dest)
                else:
                    rec.add_fallback("audio", sk, "哈希目标文件在本地 objects 中缺失")

    return rec, resolved_idx or src.asset_index_id or ""


# ---------------------------------------------------------------------------
# CLI 入口
# ---------------------------------------------------------------------------

def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="extract_assets.py",
        description="Minecraft 跨版本通用素材提取工具（人类 & AI 双模式，支持清单预设、检索与按需提取）",
        epilog=(
            "示例：\n"
            "  1) 默认提取《MC幸存者》全套素材（无参/回车默认 1.12.2）：\n"
            "     python tools/extract_assets.py\n"
            "  2) AI 检索新版 1.21.11 中所有武器贴图或音效：\n"
            "     python tools/extract_assets.py --version 1.21.11 --search \"item:*spear*\" --search \"sound:mace\" --json\n"
            "  3) 即席提取指定新版本武器并平铺输出到独立目录：\n"
            "     python tools/extract_assets.py --version 1.21.11 --pick \"item/mace.png\" --pick \"item/trident.png\" --pick-sound \"item/mace/smash_ground_heavy.ogg\" --flatten --out-dir tmp_weapons\n"
            "  4) 使用自定义清单提取一整套其他游戏素材：\n"
            "     python tools/extract_assets.py --version 1.21.11 --manifest modern_weapons_example --out-dir tmp_weapons --json"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--list", action="store_true", help="扫描并列出所有已发现的 MC 游戏版本，不执行提取")
    parser.add_argument("--list-manifests", action="store_true", help="列出内置可用清单预设（tools/manifests/*.json）")
    parser.add_argument("--version", type=str, default=None, help="指定 MC 版本（如 1.12.2、1.21.11、26.2、latest、oldest）")
    parser.add_argument("--jar", type=Path, default=None, help="显式指定某个 Minecraft 客户端 .jar 路径")
    parser.add_argument("--assets-dir", type=Path, default=None, help="显式指定 .minecraft/assets 目录（定位音效）")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR, help=f"输出目标目录（默认：{DEFAULT_OUT_DIR}）")
    parser.add_argument("--scan-dir", type=Path, action="append", default=None, help="附加扫描的 MC 根目录（可多次指定）")
    parser.add_argument("--no-appdata", action="store_true", help="不扫描系统 %%APPDATA%%/.minecraft 目录")

    # 通用检索 / 提取模式参数
    parser.add_argument("--manifest", type=str, default=None, help=f"清单预设名或 JSON 路径（默认：{DEFAULT_MANIFEST_NAME}）")
    parser.add_argument("--search", type=str, action="append", default=None, help="检索资源路径与尺寸/音效（支持 sound:/item:/block:/jar: 前缀及通配符）")
    parser.add_argument("--limit", type=int, default=80, help="--search 最多返回多少条结果（默认 80）")
    parser.add_argument("--pick", type=str, action="append", default=None, help="按需直提 jar 内任意文件/通配符（可多次使用）")
    parser.add_argument("--pick-sound", type=str, action="append", default=None, help="按需直提任意音效 key/通配符（可多次使用）")
    parser.add_argument("--flatten", action="store_true", help="--pick/--pick-sound 模式下将文件直接平铺输出到 --out-dir 根")
    parser.add_argument("--tint", type=str, default=None, help="--pick 模式下对 PNG 执行 RGB 乘法着色，如 124,189,107")
    parser.add_argument("--crop", type=str, default=None, help="--pick 模式下对 PNG 裁切 X,Y,W,H 子区域")
    parser.add_argument("--strip-first", action="store_true", help="--pick 模式下对竖条动画 PNG 仅保留首帧")
    parser.add_argument("--sheet-strip", action="store_true", help="--pick 模式下将竖条动画 PNG 重排为横向精灵表")

    # 控制与输出契约
    parser.add_argument("--non-interactive", action="store_true", help="禁止交互式输入（非 TTY 下自动开启）")
    parser.add_argument("--json", action="store_true", help="向标准输出打印结构化 JSON 报告（适合 AI 解析）")
    parser.add_argument("--strict", action="store_true", help="严格模式：存在任何缺失/兜底时返回退出码 3")
    return parser


def _print_error(use_json: bool, msg: str, extra: dict[str, Any] | None = None) -> None:
    if use_json:
        payload = {"status": "error", "error": msg}
        if extra:
            payload.update(extra)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"[错误] {msg}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.list_manifests:
        manifests = discover_manifests()
        if args.json:
            print(json.dumps({"status": "ok", "count": len(manifests), "manifests": manifests}, ensure_ascii=False, indent=2))
        else:
            print(f"可用预设清单（目录：{MANIFESTS_DIR}）：")
            for m in manifests:
                print(f"  - {m['name']:<24} ({m['task_count']} 项任务) | {m['description']}")
        return EXIT_OK

    has_explicit_mode = bool(args.search or args.pick or args.pick_sound or args.manifest)
    interactive = (
        not args.non_interactive
        and not args.json
        and not args.list
        and not args.search
        and sys.stdin.isatty()
        and sys.stdout.isatty()
    )

    if args.jar is not None:
        jar_p = args.jar.resolve()
        if not jar_p.is_file() or not _is_mc_client_jar(jar_p):
            _print_error(args.json, f"指定的 jar 无效或不含 Minecraft 纹理资产：{jar_p}")
            return EXIT_NOT_FOUND_OR_ARG
        inferred_assets = args.assets_dir
        mc_root: Path | None = None
        if jar_p.parent.parent.name == "versions":
            mc_root = jar_p.parent.parent.parent
            if inferred_assets is None and (mc_root / "assets").is_dir():
                inferred_assets = mc_root / "assets"
        selected = MCSource(
            version=args.version or jar_p.stem,
            jar_path=jar_p,
            source_type="custom",
            mc_root=mc_root,
            asset_index_id=_read_version_asset_index(jar_p),
            assets_dir=inferred_assets.resolve() if inferred_assets else None,
        )
        sources = [selected]
    else:
        sources = discover_mc_sources(include_appdata=not args.no_appdata, custom_dirs=args.scan_dir)
        if args.list:
            default_src = pick_default_source(sources) if sources else None
            if args.json:
                print(json.dumps({
                    "status": "ok",
                    "default_version": default_src.version if default_src else None,
                    "count": len(sources),
                    "versions": [s.to_dict() for s in sources],
                }, ensure_ascii=False, indent=2))
            else:
                if not sources:
                    print("未发现任何包含客户端纹理资源的 Minecraft 版本。")
                else:
                    print(f"共发现 {len(sources)} 个 Minecraft 版本（默认偏好：{DEFAULT_PREFERRED_VERSION}）：")
                    for s in sources:
                        mark = " *默认" if default_src and s.jar_path == default_src.jar_path else ""
                        print(f"  - {s.version:<14} [{s.source_type}] index={s.asset_index_id or 'auto'} | {s.jar_path}{mark}")
            return EXIT_OK if sources else EXIT_NOT_FOUND_OR_ARG

        selected = select_source(sources, args.version, interactive=interactive)

    if selected is None:
        msg = f"未找到匹配的 Minecraft 版本 '{args.version}'" if args.version else "未发现任何可用 Minecraft .jar"
        _print_error(args.json, msg, {"available": [s.version for s in sources]})
        return EXIT_NOT_FOUND_OR_ARG

    explicit_assets = args.assets_dir.resolve() if args.assets_dir else None

    # 模式 1：探索检索模式（--search）
    if args.search:
        res = run_search(selected, args.search, explicit_assets, limit=args.limit)
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"[{selected.version}] 检索结果（index={res['asset_index_id'] or 'none'}）："
                  f"Jar 命中 {res['jar_total']} 项，音效命中 {res['sound_total']} 项")
            for jm in res["jar_matches"]:
                sz = f" {jm['size'][0]}x{jm['size'][1]}" if "size" in jm else ""
                print(f"  [JAR]{sz:<8} {jm['path']}")
            for sm in res["sound_matches"]:
                st = "已就绪" if sm["available"] else "缺失文件"
                print(f"  [SND] ({st}) {sm['key']}")
            if res["truncated"]:
                print(f"  ...（仅展示前 {args.limit} 条，可用 --limit 调整上限）")
        return EXIT_OK

    # 解析公共图像处理参数与模式路由
    try:
        tint_rgb = _parse_int_tuple(args.tint, 3, "--tint")
        crop_box = _parse_int_tuple(args.crop, 4, "--crop")
    except ValueError as exc:
        _print_error(args.json, str(exc))
        return EXIT_NOT_FOUND_OR_ARG

    out_dir = args.out_dir.resolve()

    # 模式 2：即席提取模式（--pick / --pick-sound）
    if args.pick or args.pick_sound:
        if not args.json:
            print(f"正在从 [{selected.version}] 按需提取素材 -> {out_dir}", file=sys.stderr)
        try:
            rec, idx_id = run_adhoc_pick(
                selected,
                args.pick or [],
                args.pick_sound or [],
                out_dir,
                explicit_assets,
                args.flatten,
                tint_rgb,
                crop_box,
                args.strip_first,
                args.sheet_strip,
            )
            mode_name = "adhoc_pick"
        except Exception as exc:
            _print_error(args.json, f"按需提取出错：{exc}", {"version": selected.version})
            return EXIT_NOT_FOUND_OR_ARG
    else:
        # 模式 3 & 4：清单模式（交互下且未显式指定模式时允许人类选预设，直接回车选 mc_survivors）
        chosen_manifest_arg = args.manifest
        if interactive and not has_explicit_mode:
            presets = discover_manifests()
            if len(presets) > 1:
                print("\n可用提取清单预设：", file=sys.stderr)
                for i, p in enumerate(presets, start=1):
                    mark = " [默认]" if p["name"] == DEFAULT_MANIFEST_NAME else ""
                    print(f"  {i}) {p['name']:<24} ({p['task_count']} 项) {p['description']}{mark}", file=sys.stderr)
                try:
                    m_raw = input(f"请选择清单序号或名称 [直接回车默认 {DEFAULT_MANIFEST_NAME}]: ").strip()
                except EOFError:
                    m_raw = ""
                if m_raw.isdigit() and 1 <= int(m_raw) <= len(presets):
                    chosen_manifest_arg = presets[int(m_raw) - 1]["path"]
                elif m_raw:
                    chosen_manifest_arg = m_raw

        try:
            manifest_path = resolve_manifest_path(chosen_manifest_arg)
        except FileNotFoundError as exc:
            _print_error(args.json, str(exc))
            return EXIT_NOT_FOUND_OR_ARG

        if not args.json:
            print(f"正在提取 [{selected.version}] | 清单：{manifest_path.name} -> {out_dir}", file=sys.stderr)
        try:
            rec, idx_id = run_manifest(selected, manifest_path, out_dir, explicit_assets)
            mode_name = f"manifest:{manifest_path.stem}"
        except Exception as exc:
            _print_error(args.json, f"提取版本 {selected.version} 出错：{exc}", {"version": selected.version})
            return EXIT_NOT_FOUND_OR_ARG

    strict_failed = args.strict and len(rec.fallbacks) > 0
    exit_code = EXIT_STRICT_FALLBACK if strict_failed else EXIT_OK

    if args.json:
        print(json.dumps({
            "status": "fallback_violation" if strict_failed else "ok",
            "mode": mode_name,
            "version": selected.version,
            "source_type": selected.source_type,
            "jar_path": str(selected.jar_path),
            "asset_index_id": idx_id or selected.asset_index_id,
            "out_dir": str(out_dir),
            "counts": rec.counts,
            "total_files": sum(rec.counts.values()),
            "outputs": rec.outputs,
            "fallbacks": rec.fallbacks,
            "warnings": rec.warnings,
        }, ensure_ascii=False, indent=2))
    else:
        c = rec.counts
        detail = " | ".join(f"{k}: {v}" for k, v in c.items())
        print(f"提取完成 [{selected.version}] ({mode_name}) -> {out_dir}\n  共 {sum(c.values())} 项 ({detail})")
        if rec.fallbacks:
            print(f"  [降级/缺失提示共 {len(rec.fallbacks)} 项]：")
            for fb in rec.fallbacks:
                print(f"    - [{fb['category']}] {fb['target']}: {fb['reason']}")
        for w in rec.warnings:
            print(f"  [警告] {w}")

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
