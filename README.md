# Editorial Comic Motion · 灰调漫画动态图

把**已经验收合格的纯白底灰调漫画静态图**，变成 **6 秒、单次播放不循环** 的 GIF。不是 Ken Burns 平移缩放——主体要完成一个看得懂的动作。

> 静态图 Skill 在这里：[editorial-comic-style](https://github.com/78tyih/editorial-comic-style)。本仓库负责它的下游：让图动起来。

## 先看效果

三张都是 6 秒、90 帧、单次播放不循环。点开看完会停在末帧。

| 资金费率 | 居间费 | 质押 |
|---|---|---|
| ![资金费率动态图](examples/sample-01-funding-rate.gif) | ![居间费动态图](examples/sample-02-broker-fee.gif) | ![质押动态图](examples/sample-03-staking.gif) |

风格锁死：纯白背景、灰调墨线、单一低饱和橙红、图内零文字。主体动作放开：每张图一个明确动作，视角和构图各异。

## 它解决什么问题

| 问题 | 本 Skill 的做法 |
|---|---|
| 动图只是平移缩放，没有信息量 | 生成式真运动，主体完成一个可读动作 |
| GIF 无限循环，刷屏 | 不写入循环扩展，播完停末帧；用 Pillow 验证 |
| 批量产出风格漂移 | 风格继承源图，强调色只允许一个落点 |
| 凭证过期 / 限流导致重复提交、重复计费 | manifest 记录任务 ID，先查状态再决定是否重提 |
| 抽帧看着没问题，实际中间有黑帧 / 串图 | 机器全帧检查 + 四帧初筛 + 高风险条目完整播放 |
| 失败品混进合格交付 | 失败项隔离到 `_failed/`，不进 ZIP、预览页、演示片 |

## 默认规格

| 项 | 值 |
|---|---|
| 时长 | 6.0 秒，预期单次播放 |
| GIF | 720×405（严格 16:9），约 90 帧，15fps |
| 循环 | 不写入 NETSCAPE 循环扩展；播放器行为另行实测 |
| 源片 | MP4 一并交付，无音轨 |
| 镜头 | 单镜头、单一运镜，无切镜、无旋转 |
| 风格 | 纯白底、灰调墨线、单一橙红、零文字 |

## 怎么用

### 在 WorkBuddy 里

把 Skill 目录放到 `~/.workbuddy/skills/editorial-comic-motion/`，然后直接说：

```text
把这批白底灰调漫画配图做成 6 秒不循环的 GIF，先出 2 张小样。
```

触发词：`漫画动起来`、`静态漫画转 GIF`、`批量动态配图`、`6 秒不循环`。不用于普通 GIF 转码、表情包或视频剪辑。

### 命令行复现示例

示例源片是 1344×768，不是严格 16:9，所以用 `--aspect-mode pad` 加白边（白边与纯白背景融合）。默认是 `reject`，避免静默变形。

```bash
pip install pillow
# 需要本机已有 ffmpeg / ffprobe

python3 scripts/build_gifs.py \
  --dir examples \
  --manifest examples/tasks.json \
  --out examples/demo.zip \
  --qc examples/qc-sheet.png \
  --report examples/verification.json \
  --title "Editorial Comic Motion · 示例" \
  --aspect-mode pad
```

脚本会输出：GIF、ZIP、`preview.html`、`qc-sheet.png` 四帧初筛表、`verification.json` 验证记录。示例产物已经随仓库提供，可以直接看 [`examples/preview.html`](examples/preview.html) 和 [`examples/verification.json`](examples/verification.json)。

## 目录

```text
SKILL.md                           主流程与交付契约
scripts/build_gifs.py              MP4→GIF 编码、Pillow 验证、抽帧表、预览页、UTF-8 ZIP
references/motion-brief-template.md 镜头提示词 brief 模板
references/failure-catalog.md      失败模式、判定标准、重做纪律
references/service-adapter.md      特定服务的实测记录（可选，需自行核验）
examples/                          3 组可复现示例（MP4 + GIF + manifest + 验证记录）
```

## 诚实边界

- 生成式真运动有代价：密集小人群整队移动、曲线道路、需要静止幕布的穿洞动作、放射状手部构图，重做一次后仍可能不合格。这些进 `_failed/`，如实标注，不无限重试。
- 内容审核拒绝的条目不重提、不换提示词绕过。
- 四帧抽验只是初筛，不能证明整条无黑帧或文字闪现；高风险条目必须完整播放检查。
- `90 帧 / 6.0 秒` 是带容差的验收条件（90±2 帧、6.0s±0.25s），不是每条命令的必然结果。
- 图生视频服务、模型别名、资源库接口因环境而异。主流程只依赖抽象能力；具体参数在 `references/service-adapter.md`，标注了验证日期，不承诺跨版本有效。

## English

Turn approved white-background grey-ink comic illustrations into **6-second, single-play, non-looping GIFs**. The subject performs one clear action — this is generative motion, not a Ken Burns pan.

- Default: 720×405, ~90 frames @ 15fps, no NETSCAPE loop extension, MP4 kept alongside.
- Verification: Pillow checks frame count, duration, size, loop extension and suspected black frames; four-frame screening plus full playback for risky clips.
- Reliability: stable task IDs in a manifest, task-status checks before any retry, failed items quarantined.
- Requires `ffmpeg`, `ffprobe`, Pillow, and an image-to-video service. Service-specific observations live in `references/service-adapter.md`.
