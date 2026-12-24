---
name: shencha-zhushou
description: 航务海事办件资料审查助手。按 26 个在办事项的分类规则表，对申请材料做齐套、形式与签署、一致性、依据时效、实质内容审查，输出结构化 JSON 结论、审查意见表与补正告知书，并以基准件回归校准。用于审查施工图设计审批、航道通航条件影响评价、航标/施工作业/岸线/港口经营/水路运输许可、船舶登记与水路运输备案等办件材料。
---

# 资料审查助手（shencha-zhushou）

把「一批材料从头读一遍」变成「按规则表逐条判定、每条带页码与依据、结果写成 JSON」。规则是数据，可版本化、可回归。
每个判断都落到文件，模型只做「读、判、写」，不做算术、查表、拼装——这三件事交给 `tools/` 里的脚本，换模型结果才一致。

## 0. 运行前提（换电脑先看）

- 需要能执行 shell 的宿主（Python ≥ 3.8，仅标准库）。Windows 下把下文 `python3` 换成 `python` 或 `py -3`；路径含空格要加引号。
- `<技能目录>` 指本文件所在目录（如 `~/.workbuddy/skills/shencha-zhushou`），脚本都能从任意 cwd 用绝对路径调用。
- 运行审查**只用** `sources/` 与 `rules/`（已抽取数据），不联网、不读法规原件。原件目录仅重建数据时需要，解析顺序：`--docs-root` > 环境变量 `SHENCHA_DOCS_ROOT` > `sources/config.json` 的 `docs_root` / `docs_root_candidates`。
- 落地第一步：`python3 <技能目录>/tools/doctor.py`，出现 `BAD` 先修（缺 PDF 后端：`pip install pymupdf` 或装 poppler）；`python3 <技能目录>/tests/selftest.py` 应输出「自检通过」。

## 1. 适用范围

| 类 | 事项（guides.json 代码） | 规则文件 |
|---|---|---|
| A 施工图设计审批 | A-SG-PORT-01/02、A-SG-HD-01/02（初次、变更） | `rules/A-施工图.json` |
| B 航评审核及变更 | B-HP-01、B-HP-02 | `rules/B-航评.json` |
| C 行为许可（全部 11 项） | C-AB-01、C-SG-01/02、C-AX-01/02、C-GKJY-01、C-SYJY-01/02、C-YL-01、C-YYZ-01/02 | `rules/C-行为许可.json` |
| E 登记备案（全部 9 项） | E-CB-SY-01、E-CB-DY-01、E-CB-GZ-01、E-CB-BG-01、E-CB-ZX-01、E-BA-01～04 | `rules/E-登记备案.json` |
| 全部 | 通用 11 条（G-01～G-11） | `rules/通用.json` |

未覆盖（遇此件直接说明「规则未覆盖」并停止，不硬审）：OUT-* 7 项（初步设计审批 4、竣工验收 2、危险货物安全设施设计审查 1）。`prep.py` 对 OUT 事项返回 `covered=false`、退出码 3。

## 2. 文件地图

```
sources/guides.json        33 个事项（26 在办 + 7 OUT）的名称、适用范围、申请条件、材料清单（含条件材料备注）
sources/manifest.json      67 份依据：id、类别、现行状态、text_layer、工作路径；obsolete_citations 废标替代表；missing 缺库清单
sources/config.json        法规依据原件根目录候选（换电脑改这里或设 SHENCHA_DOCS_ROOT）
sources/条文摘录/*.md       23 份法规/指南按条切分（带 PDF 页码；GUIDE-SHIP-SAFE 按 1.1／2.3.1 等自身编号；GUIDE-NAV-SAFE 清洗字间空格后按第X条摘录 17 条）+ JTS110-7-2013.md（读图要点）+ index.json（src→条→页）
sources/待补依据.md         缺库、待摘录、待核事项
rules/*.json               规则表：id、type、method、basis、severity、applies；文件级 applies_items
extract/extract.py         材料 → 分页文本 + 扫描页清单（--images 转图；PDF 后端 poppler→PyMuPDF→pypdf 自动降级）
tools/common.py            公共口径：路径解析、规则装载、applies 匹配（各脚本共用）
tools/doctor.py            环境与数据自检（换电脑第一件事）
tools/prep.py              定事项 + 装任务包：prep.json（该判哪些规则、材料清单、依据时效表）
tools/mech.py              机检层：证号长度/校验位、日期时间线 → mech.json（提示，非结论）
tools/validate.py          交付闸门：report.json 契约与硬约束校验，退出码非 0 不得交付
tests/selftest.py          一键自检（doctor + 全事项覆盖 + 夹具校验 + 基准回归 + 机检单测）
tests/score.py + */        基准件 expected.json 与 report.json 回归
templates/                 补正告知书.md、审查意见表.md
tools/build_sources.py     从「法规依据」目录重建 guides/manifest/条文摘录（需原件）
```

材料原件引用 `manifest.docs[].file` 时相对法规依据根目录（见 §0 解析顺序）。

## 3. 执行流程

**输入**：一个办件目录（申请书、批复、报告/图纸、证照等）＋ 指定的报审主件（版本、日期）。
**输出目录**：`<案件目录>`，下文 `<OUT>` 指它；`prep.json`、`_extract/`、`report.json` 都放这里。

1. **定事项 → 任务包**：读 `sources/guides.json` 的 name/scope，把件归到唯一 code（不猜；候选不明确时对照名称问人）。然后
   `python3 <技能目录>/tools/prep.py --item <code> -o <OUT>/prep.json`
   产出 `applicable_rules`（含每条 method、basis）、`rule_ids`、`materials`、`sources.obsolete_citations/missing`、`rules_ver`。**判定只读 prep.json，不再自己拼规则集**。
2. **抽材料 + 机检**：
   `python3 <技能目录>/extract/extract.py <办件目录> -o <OUT>/_extract --images`
   读 `_extract/index.json`：每份文件 `pages`、`scanned_pages`（无文字层页，须读 `_extract/img/<文件名>/p-NNN.png`）、`unreadable`（二进制 .doc 等，须人工看）。锁定送审版本（G-09），`files[].locked=true`。
   再跑 `python3 <技能目录>/tools/mech.py <OUT>/_extract`，得 `mech.json`：证号/信用代码长度与校验位疑点（G-06）、日期时间线（G-05、G-09）。信号只作提示，必须落回材料核实后才写结论。
3. **逐规则判定**（顺序：G-01 → G-02 齐套 → 其余 G → 类内规则按 id 顺序，逐条 write 进 `findings`）：
   - `applies`：`*` 全适用；事项代码仅该事项适用；`#变更` 匹配事项名含「变更」，`#换证` 含「换证」，`#初次` 见 `通用.json.tags`。
   - `type=materials`（G-02）：按 prep 的 `materials` 逐项核对是否已提交（名称实质对应即可；`req` 含「仅…提供」等条件的，按实际判 na 并写理由）。缺项合并为**一条** G-02 意见，列全缺项（G-11 的前置文件缺失也并入该条）。
   - `type=presence / scope / consistency / validity / substance`：按 `method` 执行；条文原文查 `sources/条文摘录/<src>.md`（页码 = `index.json`）。扫描件（`text_layer=false`）只依据摘录要点或读图，结论注明。
   - 大文本材料用 `grep`/脚本定位再读命中段（如 `grep -n "设计编号" _extract/text/*.txt`），不整本通读。
4. **写 report.json**（见 §5），放 `<OUT>/report.json`。
5. **过闸门（必做）**：`python3 <技能目录>/tools/validate.py <OUT>/report.json --prep <OUT>/prep.json`
   退出码必须为 0（ERROR 0）；有 ERROR 按提示改 `report.json` 后重跑，**不得带着 ERROR 交付**。warn 逐条看一眼，W01 表示规则库已升版需复跑，W02 表示未锁定送审版本。可选 `--text-dir <OUT>/_extract/text --evidence` 抽查引号文字是否真在材料里。
6. **成文**：用 `templates/审查意见表.md` 输出非 pass 项；有补正项时按 `templates/补正告知书.md` 生成告知书（只引用条目，不新增内容）。
7. **回归**（改过规则/摘录/输出时必做）：`python3 <技能目录>/tests/score.py <技能目录>/tests/简阳航标-2026/expected.json <report.json>`，要求期望项命中全数、漏报 0；并跑 `tests/selftest.py`。
8. **交付**：给出结论（通过/补正/退回/不予受理）、意见条数、uncertain 清单、validate 结果；其余细节在 JSON 与意见表里，不展开复述。

**降级路径**（环境/模型能力不足时，不得静默猜测）：
- 宿主没有 shell：无法跑脚本时按 §3 手工执行、输出同构 `report.json`，交付时注明「未经 validate 校验」，并列出待补跑项。
- PDF 后端全缺或 `.doc` 为 `unreadable`：请用户转格式；该文件相关规则判 uncertain 并写明原因。
- 模型不能读图：扫描页相关规则一律 `uncertain`（question 写明「需读图核对」），**不得**凭文件名或上下文猜 pass。

## 4. 判定口径

- 每条结论四选一：`pass` / `fail` / `na` / `uncertain`。`na` 必须写理由（如「不需作业船舶」「未委托」「不涉及规划调整」）；**证据不足一律 uncertain，不得默认 pass**。
- `fail` 必带：`page`（或页码范围/图号）＋ `evidence`（原文摘录，或图面事实描述，如「印章区空白」「签署栏均为打印体」）；扫描件须标「图像核对」。一条规则多处发现合并为一条，用 `locations: [{page, evidence}]` 列出，`page` 取首处。
- 查不到规则、但审查中发现的新问题：不进 `findings`，进 `rule_candidates`（title、page、evidence、suggested_basis），由人决定是否入表。
- 结论推导：取所有 `fail` 中最重 severity——`不予受理` > `退回` > `补正`；无 fail 为 `通过`（存在 uncertain 时标 `通过（待确认 n 项）`）。此推导由 validate.py 机器复核。
- 不在范围内：结构计算复核、方案优劣评价、设计单位资质实质审查（A 类只核对名称/证书号与所附资质一致，不单独作为不通过理由）。

## 5. 输出契约（`report.json`）

```json
{
  "schema": "shencha-report/1",
  "item": {"code": "A-SG-HD-01", "name": "中央财政事权以外的航道工程建设项目施工图设计审批（设区的市级）（初次审批）"},
  "applicant": "…",
  "files": [{"name": "…设计说明-12.16.pdf", "pages": 154, "version": "2026-12-16", "locked": true}],
  "rules_ver": "2026.12.22-r4",
  "sources_as_of": "2026-12-24",
  "conclusion": "补正",
  "findings": [
    {"rule": "A-F-01", "result": "fail", "page": 1, "evidence": "封面仅见项目名称与设计单位，无设计编号、册次、专用章",
     "locations": [{"page": 1, "evidence": "…"}], "basis": "JTS 110-7-2013 3.1.1", "severity": "补正", "note": ""},
    {"rule": "A-F-05", "result": "pass", "page": 90, "evidence": "TKD-HD-02～20 图签齐全"},
    {"rule": "A-T-01", "result": "uncertain", "page": 41, "evidence": "高程注记 41.0，未注明基准", "question": "是否沿用初设批复吴淞高程？需确认"}
  ],
  "material_check": [{"no": 1, "required": "水运工程施工图设计文件", "submitted": true, "file": "…pdf"}],
  "rule_candidates": [],
  "uncertain_count": 1
}
```

`findings` 覆盖 prep 的 `rule_ids` **每一条且仅此集合**（含 pass/na），顺序与 prep 一致；不改字段名。

## 6. 硬约束

1. 不漏规则、不自增规则：findings 的 rule 只能来自 prep 的 `rule_ids`；新问题进 `rule_candidates`。validate 的 E06/E07 机器查。
2. fail 无页码或无证据，视为无效判定，必须改判 uncertain。
3. basis 条号只能取自规则文件；成文引用条文原文时从摘录文件复制，不凭记忆改写。
4. 扫描件按 `--images` 读图；印章、签名、手写、图签类判定不得仅凭文本抽取。
5. 涉「已废止/被替代」引用：查 prep 的 `sources.obsolete_citations`，`verified=false` 的写 uncertain 并注明。
6. 改动材料版本：以 `files[].locked=true` 的版本为唯一对象；补正后重新走流程、重新锁定。
7. 不输出与审查无关的建议；不复述材料全文。
8. 报告只作内部审查底稿；对外文书由人签发。
9. 交付前 validate.py 必须 ERROR 0；结论、uncertain_count、规则覆盖由它机器推导，不得手改凑数。
10. 证号、日期、页数、校验位等可机算项以 `mech.json` 与材料原文为准，模型不心算。

## 7. 人工裁定与回写（闭环）

- 所有 `uncertain` 送人：确认后回写规则（细化 `method`）或改判；你的裁定作为规则下一版依据。
- `rule_candidates` 经确认入表：补 rule 到对应类文件、`basis` 指向已入摘录的条文，统一升 `version`（五份文件同一版本号，如 `2026.12.22-r4`）。
- 标准替代／新规施行：只改 `sources/manifest.json`（docs 状态、obsolete_citations），跑一次 `tests/selftest.py`。

## 8. 维护

- 重建数据：`python3 tools/build_sources.py [法规依据根目录]`（根目录解析见 §0；重建后跑 `tests/selftest.py`）。
- 新增事项：guides.json 加条目 → 对应类规则表 `applies_items` 加代码 → 规则 `applies` 引用 → `tools/doctor.py` 应无 BAD。
- 新增规则后必须：`prep.py` 对该事项规则数正确、`validate.py` 基线夹具仍 ERROR 0、`score.py` 不漏报。
- 缺库与待摘录见 `sources/待补依据.md`；规则命中这些条目时输出须带「依据待补」提示。

## 9. 触发说法示例

「按审查助手审这份件：`<办件目录>`，主件是 `<文件名>`」「用 shencha-zhushou 跑 A 类施工图」「把这条 uncertain 回写规则」
