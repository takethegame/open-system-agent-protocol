# OSAP 路线图（0.1 → 0.2）

> 状态：工作计划（非规范性） · 2026-11-12
> 关联规范：[`standard.md`](standard.md) 0.1 Draft
> 进展记录：[`progress.md`](progress.md)
> 说明：本文只安排**怎么把 0.1 变成可信、可验证、可提交的草案**，不新增协议语义。任何语义变更仍须走 `GOVERNANCE.md` §3 的提案流程。

---

## 0. 原则

1. **先可测试，再可标准化**：没有可执行证据的声明，不写进对外材料。
2. **一个里程碑一个可验证增量**：每个里程碑必须有明确退出标准，未达标不进入下一阶段。
3. **不扩 0.1 范围**：0.1 只承诺 P0 信任 profile 与单用户、单设备；其余进 0.2 待办。
4. **中英文同步**：规范性改动同时更新 `*.md` 与 `*.en.md`，否则视为未完成。

---

## 1. 现状盘点

### 1.1 已有资产

| 资产 | 数量/状态 |
|---|---|
| 规范正文 | `docs/standard.md`，131 节，0.1 Draft |
| JSON Schema | 12 个（envelope、capability、task、manifest、capability-record、consent-receipt、consent-request、audit-event、discover、discover-result、delegate、handoff） |
| 示例 | 17 个（14 个通过 schema 校验，3 个为无独立 schema 的夹具） |
| 一致性用例 | 68 个（C0:7、C1:6、C2:6、C3:12、C4:11、C5:11、C6:8、C7:7），全部已机器可读 |
| 校验工具 | `tools/validate_examples.py`，输出 `OK: 24 checks passed` |
| 文档 | 7 组中英文平行版本 |
| 许可 | Apache-2.0 + DCO 1.1 |
| 参考实现 | 17 个模块 + 适配器；C0–C7 automated 60/60 |
| 端到端演示 | `demo/run_demo.py`（notes + calendar + supervisor） |
| CI | 1 个工作流（Python 3.11 / 3.12） |
| `CHANGELOG` / `SECURITY` / `.gitignore` | 已补齐（M0） |

### 1.2 关键缺口

| 缺口 | 影响 | 归属里程碑 |
|---|---|---|
| 一致性用例不可执行 | 无法声明任何 C 等级 | M1 |
| 无参考实现 | 无法验证规范自洽，SDO 不会采纳 | M2 |
| 无 CI | 外部贡献者无法判断改动是否破坏规范 | M0 |
| 无形式化不变量 | “衰减/撤销单调”只是文字主张 | M3 |
| 规范是 umbrella 文档 | 无法直接提交 IETF | M4 |
| 仓库名拼写错误 | 对外发布不专业 | M0 |

截至 2026-11-15：M0、M1、M2 已完成；C0–C7 automated 用例全部通过，撤销传播 P95 为 1.23 ms（1,555 节点、100 样本、进程内口径）。上表保留规划时的口径，作为历史对照。

---

## 2. 里程碑总览

| 里程碑 | 目标 | 主要交付物 | 退出标准 | 工作量 | 目标日期 |
|---|---|---|---|---|---|
| **M0** 仓库可信化 | 让外部人能一键验证 | CI、`.gitignore`、`CHANGELOG`、`SECURITY`、改名 | CI 在干净 checkout 上全绿 | 2 天 | 2026-11-14 |
| **M1** 可执行一致性 | 68 个用例变成机器可读 | `conformance/cases/`、runner、报告格式 | 68/68 用例可加载，报告通过 schema 校验 | 4 天 | 2026-11-20 |
| **M2** 参考实现 MVP | 跑通 C0–C3 + C4 主路径 | `impl/` 最小实现、3 App 演示（notes + calendar + supervisor） | C0–C3 全绿，C4 主路径通过 | 4 周 | 2026-12-18 |
| **M3** 形式化不变量 | 证明权威单调性 | TLA+ 模型（能力/任务/同意/恢复）+ 4 条定理 | 模型检查无违例 + 负向对照报反例 | 2 周 | 2026-12-31 |
| **M4** 标准打包 | 拆成可提交材料 | 2 个 IETF draft + Linux binding + ADR | 草案可独立阅读、无悬空引用 | 3 周 | 2027-01-30 |
| **M5** 生态与采用 | 拿到外部实现与评审 | 一致性登记、外部实现、安全审计 | ≥1 个非本项目实现通过 C2 | 持续 | 2027-Q1 起 |

依赖关系：

```
M0 ──> M1 ──> M2 ──> M4
                 └──> M3 ──> M4
M0 ──────────────────────> M5
```

---

## 3. 阶段详情

### M0 — 仓库可信化（2 天）

**任务**

- [x] 新建 `.gitignore`：`.idea/`、`__pycache__/`、`*.pyc`、`.DS_Store`、`.venv/`
- [x] 新建 `.github/workflows/ci.yml`，步骤：
  - [x] Python 依赖安装（`jsonschema`、`referencing`）
  - [x] `python3 tools/validate_examples.py`
  - [x] 12 个 schema 的 draft 2020-12 元校验（`tools/check_schemas.py`）
  - [x] 所有 Markdown 的 `json` 代码块可解析（`tools/check_docs.py`）
  - [x] 相对链接无断链（`tools/check_docs.py`）
  - [x] 中英文标题层级 / 代码围栏数量一致性（`tools/check_docs.py`）
- [x] 新建 `requirements.txt`
- [x] 新建 `CHANGELOG.md`（Keep a Changelog 格式，回填 0.1）
- [x] 新建 `SECURITY.md` / `SECURITY.en.md`（从 `GOVERNANCE.md` §7 抽取披露流程与时限）
- [x] 仓库改名 `open-system-agent-protocal` → `open-system-agent-protocol`（已完成：GitHub + 本地目录 + remote + 徽章）
- [x] 在 `README.md` / `README.en.md` 增加 CI 徽章

**当前状态**：M0 全部完成。本地校验输出：

```
tools/check_schemas.py     OK: 36 checks passed across 12 schemas
tools/validate_examples.py OK: 20 checks passed
tools/check_docs.py        OK: 96 checks passed across 18 Markdown files
```

**退出标准**

- 全新 clone 后，仅按 README 的三条命令即可复现全绿；
- CI 在 PR 与 `main` 上都运行；
- `git status` 在未改动时为空（`.idea` 已忽略）。

**风险**：改名会让旧链接 404。GitHub 会重定向仓库页，但不会重定向 Pages、package 名和已克隆的 remote，需要各自更新；本地目录与 remote 已在 2026-11-12 一并改好。

---

### M1 — 可执行一致性（4 天）

**设计**

```
conformance/
  README.md                 用例格式、适配器 API、新增流程
  case.schema.json          单个用例
  suite.schema.json         按 level 分组的用例文件
  report.schema.json        运行报告（对应 standard §12.4）
  cases/
    C0-transport.json       已完成（7）
    C1-identity.json        已完成（6）
    C2-registry.json        已完成（6）
    C3-authorization.json   已完成（12）
    C4-collaboration.json   已完成（11）
    C5-context.json         已完成（11）
    C6-federation.json      已完成（8）
    C7-full.json            已完成（7）
tools/
  conformance_run.py        加载 → 校验 → 应用 mutation → 调用适配器 → 生成报告
```

单个用例的形状：

```json
{
  "id": "C3-01",
  "level": "C3",
  "title": "audience mismatch is rejected",
  "mode": "automated",
  "operation": "use",
  "input": {
    "ref": "../../examples/capability.json",
    "context": ["../../examples/request.json"],
    "mutations": [
      { "op": "replace", "path": "/audience", "value": "agent://com.example.notes/agent#77" }
    ]
  },
  "expect": { "outcome": "reject", "error": "CAPABILITY_AUDIENCE_MISMATCH" }
}
```

**任务**

- [x] 定义用例 JSON Schema（`case` / `suite` / `report`）并纳入 CI
- [x] 把 68 个用例逐条迁移，保持 ID 与 `docs/conformance.md` 一致（68/68：C0 7 + C1 6 + C2 6 + C3 12 + C4 11 + C5 11 + C6 8 + C7 7）
- [x] mutation 引擎（内置在 runner：`replace` / `add` / `remove` / `extend` / `truncate`）
- [x] 实现 `conformance_run.py`：
  - [x] `--impl` 适配器接口（Python 文件，暴露 `conformance_check`）
  - [x] `--level` 过滤
  - [x] 输出 text / JSON / Markdown 三种报告
  - [x] 未实现的能力标记 `skip` 而非 `fail`
- [x] 用 `--stub` 代替独立的 stub 实现（无适配器时全部 `skip`）
- [x] 在 `docs/conformance.md` 增加“结构 / 格式 / 运行”三节（3.1–3.3，编号不变）
- [x] 迁移 C7 剩余 7 个用例

**当前状态**：68/68（C0 7 + C1 6 + C2 6 + C3 12 + C4 11 + C5 11 + C6 8 + C7 7）。`--stub` 输出

```
68 cases [C0, C1, C2, C3, C4, C5, C6, C7]: 0 pass, 0 fail, 68 skip
```

JSON 报告在 runner 内直接对照 `report.schema.json` 校验，CI 增加了对应步骤。用例分布、已知限制与规范歧义见 [`progress.md`](progress.md) §4.5–§4.6。

**退出标准**

- 68 个用例全部可加载，schema 校验通过；
- 用 `--stub` 跑 runner，输出 68 条 `skip`，报告通过 schema 校验；
- `--stub` 同时校验编号覆盖（与 `docs/conformance.md` 逐条相等）和夹具/mutation 可执行性；
- CI 中加入 `conformance_run.py --stub` 与 JSON 报告校验。

**注意**：`standard.md` §12.3 规定 `conformance.md` 是测试编号的唯一来源。迁移时**不得新增或重编号**；新增用例必须先改 `conformance.md`。

---

### M2 — 参考实现 MVP（4 周）

**范围（只做这些）**

| 组件 | 做 | 不做 |
|---|---|---|
| Bus Core | 连接、`hello`/`welcome`、信封校验、路由、幂等索引、背压 | 策略判定、签发、对象存储、持久化审计 |
| CA | 签发、衰减、绑定校验、撤销、`cap_id` 预约 | 跨设备信任根 |
| PCS | 风险分级、同意请求、回执签发、回执校验 | 可视化 UI |
| AL | append-only 内存/文件审计、哈希链 | 外部 SIEM 集成 |
| CF | **仅** `ctx://` 句柄 + 内存对象 + 解析审计 | 独立对象存储、信息流标签完整实现 |
| RFS | **仅** 本地 manifest 索引 + 静态 `consent_hint` | 外部注册表联邦适配器 |
| Bridge | 1 个（建议 MCP 或 D-Bus） | 厂商 SDK 适配 |

**建议技术栈**：Python 3.11+（asyncio）或 Go。优先 Python，因为 contributor 门槛低、与现有校验工具同语言。

**拆分**

- [x] M2.1a 信封 + 错误模型 + 两种分帧编解码（`impl/osap/`，C0 automated 5/5）
- [x] M2.1b 真实传输绑定（UDS stream + 消息型 socketpair，含对端认证；C0-01/C0-06 自动化）
- [x] M2.2 身份与握手 + 保留命名空间 + Ed25519 签名（`impl/osap/identity.py`、`crypto.py`、`registry.py`；C1 6/6、C2 5/5）
- [x] M2.3 能力模型：衰减十项规则、绑定三项、撤销级联、风险前置（`impl/osap/capability.py`；C3-01…C3-08）
- [x] M2.4a 同意回执校验：决策、过期、范围与顺序（`impl/osap/consent.py`；C3-09…C3-12）
- [x] M2.4b 同意消息流：`consent.request`/`grant`/`deny`、回执签发、`cap_id` 预约顺序（`impl/osap/consent_flow.py`；44 条单元测试，演示第 3 节接入）
- [x] M2.5a 任务模型：`request`/`result`、`delegate`、`handoff`、取消传播、预算（`impl/osap/task.py`；C4 automated 8/8）
- [x] M2.5b 上下文织构：`ctx://` 句柄授权与 TTL、标签继承、出口策略、黑板、对象删除、缓存与存储声明（`impl/osap/context.py`；C5 11/11）
- [x] M2.5c 联邦适配器与命名空间映射：Android/Apple/Windows、MCP、A2A、D-Bus 投影，外部信任归一（`impl/osap/federation.py`；C6 automated 7/7）
- [x] M2.6 审计链与任务 trace：链验证、脱敏承诺导出、回放幂等、恢复对账、跨用户边界（`impl/osap/audit.py`；C7 automated 6/6）
- [x] M2.7 演示：`notes-agent` + `calendar-agent` + `supervisor`，两条委派边界、16 条审计事件、脱敏导出与恢复断言（`demo/run_demo.py`）

**退出标准**

- C0–C3 全部 31 个用例通过；
- C4 的 11 个用例中至少 8 个通过（handoff、取消、预算必须过）；
- 演示可用一条命令启动并在终端输出完整 trace；
- 撤销传播在单机 P95 < 100 ms（自测口径，写入 `impl/README.md`）；实测 1.23 ms，方法见 `impl/README.md` §4.1。

**风险**：容易过度设计。控制手段是“每个 PR 只对应一个 C 编号用例”。

---

### M3 — 形式化不变量（2 周，可与 M2 后半段并行）

**要证明的 4 条**

1. **衰减单调**：子能力的 `actions`/`resources`/`exp`/`max_uses`/`max_budget` 永不放宽（`standard.md` §5.3）。
2. **撤销级联**：父能力撤销后，任意深度子能力不可用（§5.5）。
3. **预算单调**：任一子任务消耗之和 ≤ 父任务预算（§8.6）。
4. **取消传播**：父任务取消后，子树不再产生新的 `result`（§8.7）。

**任务**

- [x] 用 TLA+ 定义状态：`Capability`、`Task`、`RevocationSet`（`Receipt` 待补）
- [x] 建模 `Issue`、`Attenuate`、`Revoke`、`Delegate`、`Cancel`、`Consume`
- [x] 写出 4 条 `Invariant`，用 TLC 模型检查（`spec/formal/`；Capability 61,267 状态、Task 78,551 状态无违例）
- [x] 不采用 Alloy：TLA+ 的四个模型与两个负向对照已覆盖 M3 目标
- [x] 把模型与规范条文的对应关系写成表（`spec/formal/README.md`）
- [x] 增加 §8.11 崩溃对账的三态模型（`intent` / `outcome` / `unknown`；`Recovery.tla`）

**退出标准**

- TLC 在限定状态空间内无违例（✅ `Capability.cfg`、`Task.cfg`、`Consent.cfg`、`Recovery.cfg`）；
- 每个不变量都能指回具体小节编号（✅ 见 `spec/formal/README.md` §2）；
- 故意放宽一条约束时，模型检查能报出反例（✅ `CapabilityBroken.cfg` 报 `AttenuationMonotonic`、`RecoveryBroken.cfg` 报 `AtMostOnce` 违例）。

---

### M4 — 标准打包（3 周）

**产出**

1. **IETF individual draft A**：`Capability Tokens for Local Agent Delegation`
   - 来源：`standard.md` §5（能力模型）+ §10.4（回执）
   - 目标 WG：`agentproto`，备选 OAuth
   - 只写 token 格式、衰减规则、绑定、撤销，不写总线
2. **IETF individual draft B**：`Consent Receipt Binding for Task-Scoped Authorization`
   - 来源：§10.2–§10.5
   - 对齐 Kantara/ISO 27560 与 WIMSE
3. **Linux binding profile**（非 IETF）：
   - D-Bus 接口名、对象路径、方法签名
   - 与 `xdg-desktop-portal` 的映射表
   - `systemd --user` 单元与 socket activation 建议
4. **ADR 集**：把 `standard.md` §15 的 14 个开放问题逐条写成 `decisions/NNNN-*.md`，每条给出“暂定结论 + 触发重审条件”

**任务**

- [x] 建立 `drafts/` 目录与 IETF xml2rfc v3 骨架
- [x] 抽取 draft A，确保每个规范性语句都能指回 `standard.md`
- [x] 抽取 draft B，补齐与 27560 的字段映射
- [x] 写 Linux binding（含 3 个序列图）
- [x] 写 §15 的 14 条 ADR
- [x] 在 `GOVERNANCE.md` §9 更新联络状态

**当前状态（2026-11-21）**：两个 individual draft **已提交 IETF Datatracker**——[draft-zeng-osap-capability-tokens-00](https://datatracker.ietf.org/doc/draft-zeng-osap-capability-tokens-00/) 与 [draft-zeng-osap-consent-receipts-00](https://datatracker.ietf.org/doc/draft-zeng-osap-consent-receipts-00/)（2026-11-21，2027-05-25 过期）。§10.4 贡献者同意与 BCP 79 IPR 自查已完成（记录见 `drafts/submission/`）；作者署名 Zeng Zhiyong，`check_drafts.py --submission` 常绿并接入 CI。Linux binding 含 D-Bus 接口、portal 映射、`systemd --user` 单元与 3 个序列图；`decisions/` 含 14 条 ADR；`GOVERNANCE.md` §9.1 记录真实联络状态。**WG 归属未定**：两封联络信已署名待发（agentproto 已获章程，组内有 PACE 等委派类 draft）。

**退出标准**

- 两个 draft 可被 `xml2rfc` 编译为 txt/html；
- draft 内的引用不依赖未发布文档；
- 外部读者不看 `standard.md` 也能理解单个 draft。

**注意**：提交 IETF 涉及文档版权（IETF Trust）与 IPR 披露，须先按 `GOVERNANCE.md` §10.4 取得贡献者同意。

---

### M5 — 生态与采用（持续）

- [ ] 发布 0.1 Draft + 参考实现，打 tag `v0.1.0`
- [x] 建立 `conformance/registry.md` 与 `conformance/reports/`,只登记可复现的报告;参考实现已自证登记(2026-11-20)
- [ ] 找 1–2 个外部实现做互操作（哪怕只是 C1–C2）
- [ ] 独立安全评审（重点：confused deputy、提示注入闸门、审计完整性）
- [ ] 学术投稿（系统/安全 workshop），材料来自 M3 与 M2 的测量
- [ ] 与 freedesktop / GNOME / KDE 就 binding profile 开 issue 讨论

---

## 4. 0.2 范围冻结建议

以下内容**明确不在 0.1 交付范围**，在 M4 之后再讨论：

| 议题 | 现状 | 进入 0.2 的前置条件 |
|---|---|---|
| P1 Opaque Bus（HPKE） | **设计提案 + 实现 + 规范化**:设计文档 + `opaque.py`(RFC 9180 A.1.1 向量逐字节验证、套件协商)+ `Bus` 接线 + `P1KeyRing` 按套件 FS 轮换;`standard.md` §3.6 已升级为 P1 规范文字(2026-11-27,中英同步);§15 开放问题 11 已关闭 | 外部密码学评审;welcome/RFS 密钥发现落地到多进程;P1 一致性用例扩展到 AES-256 套件的互操作 |
| 跨设备 / 跨组织信任根 | **设计提案已完成**:[`docs/cross-device-trust.md`](../docs/cross-device-trust.md)(设备身份 `did:key`、三类信任根、P1 复用为 MUST、凭证/撤销/数据边界语义);实现未开始 | 设计文档经维护者评审 + WG/外部评审对齐说明;配对记录/跨设备同意的 wire format;`DeviceKeyPair`/`PairingRecord` 参考实现与安全评审 |
| 语义发现（embedding） | **设计提案 + 参考实现**:[`docs/semantic-discovery.md`](../docs/semantic-discovery.md)(DPIA、混合排序、本地索引;wire format 零变更)+ `impl/osap/semantic.py`(`SemanticIndex`,`embed` 注入,17 条测试)(2026-11-30) | 设计文档经维护者评审;隐私规则(DPIA §3.2 六条)规范化并入 §6.5 实现建议;`alpha` 部署默认与模型质量评估 |
| 多用户共享会话 | **设计提案已完成**:[`docs/multi-user-sessions.md`](../docs/multi-user-sessions.md)(主体来自内核 UID、任务树主体不可变、代理执行逐任务同意、共享 = 显式发布;wire format 零变更);实现未开始 | 设计文档经维护者评审;`SubjectStamp`/`SharedSpace` 参考实现与测试;同意回执的 `subject` 绑定(wire 或规范化时处理) |
| 厂商 SDK 适配器 | 开放问题 9 | 至少一个厂商表达兴趣 |
| 多实例 Bus | **设计提案已完成**:[`docs/multi-instance-bus.md`](../docs/multi-instance-bus.md)(分区优先于复制、租约 + fencing epoch、接管复用 `recover()`、仲裁不可达的诚实取舍;审计分区路径 0.1 已实现);实现未开始 | 设计文档经维护者评审;`LeaseAuthority`/`FencingWriter` 参考实现;`bus.handover` 事件(wire 变更,规范化时定) |
| 流式传输（§7.5 `stream.*`） | ✅ 已实现（0.2 第 2 批,2026-11-24）: `impl/osap/streams.py` `StreamRegistry`——按 `seq` 去重(首达为准)、乱序排序、缺口列表;close 时 complete 保留分片(即结果)、cancelled/error 释放资源;`Bus(streams=...)` 单向路由三种 `stream.*` 消息 | 与 `cancel` 的自动联动(任务取消时由调用方 close);持久化(流是运行时状态,进程死即消失) |
| 事件订阅（§7.4 `event`/`event://`） | ✅ 已实现（0.2 第 3 批,2026-11-24）: `impl/osap/events.py` `EventBroker`——订阅需 `cap://os/events/subscribe`（注入 `authorize` 钩子,fail closed）、主题过滤（精确 + `/*` 通配）、**最多一次**投递（按事件 id 去重）、`origin` MUST、用户查看/撤销（幂等）;`Bus(events=...)` 单向路由 `event` 发布 | 跨进程 fan-out 与持久化（broker 是运行时状态）;投递保证升级策略 |
| `describe` 详情查询（§7.2） | ✅ 已实现（0.2 第 1 项,2026-11-24）: `Registry.describe(agent/capability/record_id)` + `Bus(describe_service=..., clock=...)` 路由 `describe` 信封返回 `osap.describe/v1` 结果;可见性随 discover（仅 `discoverable`）、过期即排除 | `Registry.describe` 的调用方语义已定;WG 评审时把 `osap.describe/v1` 的字段写进 draft |
| `refs` 发送方校验（§7.1 MUST） | ✅ 已实现（0.2 第 2 项,2026-11-24）: `ContextFabric.authorize_refs(agent, refs, now)` 复用 §9.2 检查序列并审计（未注册 `obj://` 报 `unmodeled` 放行）+ `Bus(refs_authorizer=...)` 对携带 `refs` 的信封 fail closed（`CONTEXT_DENIED`） | `obj://` 摘要的归属模型仍缺（limitation #25 保持）;多句柄批量授权的 UX 待定 |

---

## 5. 决策闸门

| 闸门 | 时点 | 决策 | 不通过时 |
|---|---|---|---|
| **G1** | M1 结束 | 是否投入参考实现 | 若用例无法机器判定，先修规范歧义，不写实现 |
| **G2** | M2 结束 | 是否拆 IETF draft | 若 C3 用例通过率 < 90%，先修实现 |
| **G3** | M3 结束 | 是否对外发表形式化结果 | 若模型状态空间不足，扩大后再投 |
| **G4** | M4 结束 | 托管选择：LF/JDF vs AAIF vs 独立 | 未定则维持独立仓库，暂不宣称标准归属 |

---

## 6. 风险登记

| 风险 | 可能性 | 影响 | 缓解 | 触发信号 |
|---|---|---|---|---|
| 规范面太宽，实现永远追不上 | 高 | 高 | M2 严格限定范围；未实现部分标 `skip` | M2 超过 5 周 |
| IETF 认为与既有 WG 重复 | 中 | 中 | 只提交窄切片；先做 liaison 而非正式提交 | draft 无 WG 愿意 review |
| 厂商注册表封闭，联邦价值下降 | 中 | 高 | 定位为 projection/bridge，不要求厂商采用 | AppFunctions 开放第三方互调 |
| 形式化与实现脱节 | 中 | 中 | 模型只覆盖 §5/§8 的核心状态机 | 模型无法解释实现 bug |
| 单人维护导致中英文分叉 | 高 | 中 | CI 强制标题/围栏/链接一致性；ADR 记录语义变更 | 同一条文两版语义不同 |
| 改名导致外部引用失效 | 低 | 低 | CHANGELOG 记录 + GitHub 重定向 | — |

---

## 7. 度量指标

| 指标 | 目标（0.1 发布时） |
|---|---|
| C0–C3 用例通过率 | 100% |
| C4 用例通过率 | ≥ 80% |
| 示例 schema 校验 | 100% |
| 撤销传播 P95（单机） | < 100 ms |
| 权限绕过（负向用例漏判） | 0 |
| 审计链篡改检测 | 100% |
| 外部实现数 | ≥ 1（C2） |
| 中英文结构一致性 | 100%（CI 保证） |

---

## 8. 最近 7 天的具体动作

1. 建 `.gitignore`、`requirements.txt`、`SECURITY.md`、`CHANGELOG.md`
2. 建 `.github/workflows/ci.yml`，把现有校验脚本接进去
3. 定义 `conformance/case.schema.json`
4. 迁移 C0–C7 八个用例文件（共 68 条）
5. 写 `conformance_run.py` 的 `--stub` 模式
6. 仓库改名为 `protocol`，更新 README 徽章
7. 在 `docs/conformance.md` 加一节指向 `conformance/cases/`

完成后即可进入 M2 的第一个 PR（信封 + 错误模型）。
