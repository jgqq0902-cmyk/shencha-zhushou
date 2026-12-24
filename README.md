# shencha-zhushou · 航务海事办件资料审查助手

面向 Agent 的 **四川航务海事办件材料审查技能**：用「规则库 + 执行规程 + 基准回归」把审查口径固定下来，换电脑、换模型也能得到同一套结论。

- 覆盖 26 个在办事项（A 施工图设计、B 航道通航条件影响评价审核及变更、C 行为类许可、E 登记备案），共 **65 条规则**；另有 7 个 OUT 事项明确标注「未覆盖」而不瞎判。
- 不靠模型临场发挥：应判规则集、条文依据、材料清单由脚本 `prep.py` 生成；交付前由 `validate.py` 闸门校验（漏判、自增规则、fail 缺页码、结论与严重程度不一致一律拦截，**ERROR ≠ 0 不得交付**）。
- 2026-12-24 依据库补入 06 工作手册与参考资料新增 3 份：《水上水下作业和活动通航安全保障方案编制与技术评审管理办法》（海通航〔2025〕44号，GUIDE-NAV-SAFE，按条摘录 17 条）、《成都市通航水域复核认定结果公告》（GUIDE-CD-WATERS）、《成都港总体规划（2020年9月印发稿）》（GUIDE-CD-PORT）；法规文库 APK 升 1.3（113 份）。规则集仍为 `2026.12.22-r4`。
- 2026-12-22 港口经营许可（C-GKJY-01／C-GKJY-02）制度清单细化：按《安全生产法》《港口经营管理规定》第二十一条、第二十九条、《四川省港口管理条例》第二十四条第二十五条归纳 10 项安全制度清单，拖轮另加安全与防污染管理制度，危险货物按《港口危险货物安全管理规定》第二十一条第二十二条及专项制度条款核对；规则集升版 `2026.12.22-r4`。
- 2026-12-22 补入交通运输部海事局《航运企业落实安全生产主体责任指南（1.0版）》（GUIDE-SHIP-SAFE），水路运输经营许可（C-SYJY-01）的安全管理制度审查按指南 2.1.4／2.2.4／2.2.5／2.3.1／2.4.2 细化；规则集升版 `2026.12.22-r3`。
- 纯 Python 标准库 + 可选 PDF 后端（poppler 或 PyMuPDF），技能自包含约 1 MB，运行审查时不联网、不读原件。

## 目录结构

```
SKILL.md            技能入口：运行前提、8 步流程、硬约束、降级路径
sources/            依据与指南数据（agent 只读此层）
  manifest.json       67 份法规/标准/指南台账（id、标题、现行状态、相对路径）
  guides.json         33 份办事指南（26 在办 + 7 OUT）
  条文摘录/           23 份法规/指南、1497 个条款，按条切分并带 PDF 页码（指南类按 2.3.1 等自身编号）
  config.json         法规原件根目录配置
rules/              65 条规则（通用 / A-施工图 / B-航评 / C-行为许可 / E-登记备案）
extract/extract.py  材料抽取：PDF 文本 + 页标记、扫描页清单与转图、OFD 解析、后端自动降级
tools/
  common.py           路径解析、规则装载、applies 匹配（先文件级再规则级）
  doctor.py           环境与数据自检
  prep.py             定事项、生成任务包 prep.json（应判规则全集）
  mech.py             机检层：身份证/信用代码校验位、日期时间线（仅提示）
  validate.py         交付闸门 E01–E13 / W01–W05
  build_sources.py    从法规原件目录重建 sources/
templates/          审查意见表、补正告知书模板
tests/              简阳航标基准件（expected.json + report.json）与一键自检 selftest.py
```

## 快速开始

```bash
SK=~/.workbuddy/skills/shencha-zhushou

# 1) 自检（环境、规则引用、26 个事项 prep、夹具校验、基准回归）
python3 "$SK/tests/selftest.py"

# 2) 单件审查
python3 "$SK/tools/prep.py" --item C-GKJY-01 -o "$CASE/prep.json"
python3 "$SK/extract/extract.py" "$MAT" -o "$CASE/_extract" --images
python3 "$SK/tools/mech.py" "$CASE/_extract" -o "$CASE/mech.json"
# 模型按 SKILL.md §3 逐条判定，写 $CASE/report.json
python3 "$SK/tools/validate.py" "$CASE/report.json" --prep "$CASE/prep.json"

# 3) 基准回归
python3 "$SK/tests/score.py" "$SK/tests/简阳航标-2026/expected.json" "$CASE/report.json"
```

在 WorkBuddy / 支持 skills 目录的 Agent 中，把本目录放到 `~/.workbuddy/skills/shencha-zhushou/`，直接说「用 shencha-zhushou 审 `<办件目录>`」。

## 依赖

| 依赖 | 要求 | 说明 |
|---|---|---|
| Python | ≥ 3.8 | 只用标准库 |
| PDF 解析 | `pip install pymupdf` 或 poppler-utils | 二者其一即可；缺失时 `doctor.py` 报 BAD，`extract.py` 自动降级 |
| 读图 | 宿主模型具备视觉能力 | 扫描件/证照/签章核对需要；纯文本模型按降级路径判 `uncertain`，不猜 `pass` |
| 旧版 .doc | `pip install olefile`（可选） | 仅兜底解析二进制 .doc |

## 与法规文库 App 的关系

同源数据另做了一个离线 Android 阅读器（全文搜索 / 法内查找 / 收藏 / 书签 / 标题分级），见仓库 [wenku-apk](https://github.com/jgqq0902-cmyk/wenku-apk)。

## 使用边界

- 规则与条文摘录用于审查辅助，正式引用请回查法规原件；
- 办件材料含身份证号等个人信息，仅在本机处理，不要提交到本仓库；
- `sources/` 里只存法规文本与页码指向，不含任何具体办件材料。
