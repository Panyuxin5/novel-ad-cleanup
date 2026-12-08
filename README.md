# novel-ad-cleanup

一个 [DeepSeek Harness](https://github.com/deepseek-ai)（DSH）/ WorkBuddy 技能：清理下载来的中文网文 `.txt` 里的盗版站广告——明文广告块、把 QQ 群号逐位写成同音字后插进正文的「通假垃圾」、不可见字符、站点水印。

## 这个技能做什么

- **明文广告块**：`本书由【某站】整理…`、`【某站免费外群N号】——号码`、`全网平台已购vip章节，制成txt等格式` 这类成块出现的广告行。
- **正文内联通假垃圾**：把群号逐位改写成同音汉字、形近异体字母、圈码/全码数字、不可见分隔符，再连成一串插在句子任意位置。例如：

  ```
  原文：随后洱⁢玲 弍‍児伊３零巴⁢②⁣陈尧好奇的看了几眼后，旋即抬脚走出巷口。
  成品：随后陈尧好奇的看了几眼后，旋即抬脚走出巷口。
  ```

- **整行垃圾**：含 `\x00–\x1f` 控制字符的二进制乱码行、ASCII 噪音行（如 ` < ) r   _ ?B `）。
- **站点水印**：夹在正文里的 `月漪`、`裙`、`群` 等标记。

## 安装

把本目录**整个**复制到技能目录（SKILL.md 和 toolkit/ 都要）：

- WorkBuddy：`%USERPROFILE%\.workbuddy\skills\novel-ad-cleanup\`
- DSH：`%USERPROFILE%\.dsh\skills\novel-ad-cleanup\`
- macOS / Linux：对应 `~/.workbuddy/skills/` 或 `~/.dsh/skills/`

重新打开会话即生效。之后说「把这本小说的广告去掉 / 清理 txt 里的聊天群广告」时技能会自动触发；也可以显式指定：`用 novel-ad-cleanup 清理这本小说`。

## 使用方式

### 快速通道：用自带脚本（推荐）

`toolkit/` 里的 Python 脚本把 SKILL.md 的流程实现成了可运行代码，纯标准库、无依赖。有脚本时优先跑脚本，不要每次临时重写检测逻辑。

```bash
cd <skill 目录>/novel-ad-cleanup

python toolkit/recon.py 小说.txt --out recon.txt
python toolkit/clean.py 小说.txt -o 小说_清理版.txt --markers 月漪,玥漪,·聊
python toolkit/verify.py 小说.txt 小说_清理版.txt --markers 月漪,玥漪,·聊 --out verify.txt
```

`--markers` 从 `recon.py` 的报告里挑站点词。新书先侦察再定词表，别复用旧书的值。脚本只写 `-o` 指定的输出，源文件不动。

脚本跑完**必须看 `verify.py` 的误删复查**：垃圾残留全 0 只是及格线，还要确认没有把正文常用字当垃圾删掉。发现误伤就加进 `toolkit/config.py` 的 `PROTECT_CJK` 再重跑。

### 手工兜底

脚本对纯 CJK 同音字、全新站点编码、被垃圾完全吞掉的章节标题召回有限。遇到这些情况，按 [SKILL.md](./SKILL.md) 第 1–7 节的流程人工处理：侦察 → 垃圾机制 → 模型打分与锚点校验 → 锚点式补丁 → 校验 → 交付。

## 目录结构

```
novel-ad-cleanup/
├── SKILL.md              # 技能定义、判断原则、阈值、手工兜底流程
├── README.md             # 本说明
└── toolkit/              # 可执行脚本（纯标准库）
    ├── README.md         # 工具包用法与定制说明
    ├── config.py         # 可配置项：保护字、白名单、同音字、站点词、正则
    ├── common.py         # 共享引擎：读写、字符判定、统计模型、语言模型
    ├── recon.py          # 步骤 1 侦察（只读）
    ├── analyze.py        # 步骤 2 字符分布分析（只读）
    ├── clean.py          # 步骤 3 主清理流水线
    ├── repair.py         # 步骤 4 源文对齐补漏（被 clean.py 调用）
    └── verify.py         # 步骤 5 校验（只读）
```

完整流程、阈值、已知坑见 [SKILL.md](./SKILL.md)；脚本细节见 [toolkit/README.md](./toolkit/README.md)。

## License

MIT（或按你的需要修改）。
