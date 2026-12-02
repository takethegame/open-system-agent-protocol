# 命名空间治理:`cap://os/...` 是核心域接口名,不是系统所有权

> 状态:规范澄清(2026-11-30)。修一处内部矛盾,不新增 wire 形状。
> 关联:`standard.md` §4.4、§11.2、§14.2;`examples/manifest.json`;`conformance/cases/C2-*.json`。

## 1. 矛盾

- §4.4 / §11.2:`agent://system/...` 与 `cap://os/...` 保留,第三方注册 MUST 失败;
- §14.2:`cap://os/...` 保留给**核心域**(日历、联系人、文件、消息、通知等),`cap://<vendor-domain>/...` 用于厂商扩展;
- 而规范自己的示例清单(`examples/manifest.json`,第三方日历 App)声明的能力就是 `cap://os/calendar/events`;一致性用例、demo、路由解析全部依赖它。

若按字面执行 §4.4,所有核心域能力只能由系统实现,第三方 App 无法提供日历/消息/文件能力——与“Federate, don't absorb”、能力注册表与多提供者生态直接冲突。

## 2. 裁定:四类前缀,两种规则

| 前缀 | 性质 | 规则 |
|---|---|---|
| `agent://system/...` | 身份 | 系统专用;第三方注册 MUST 失败(C1-02) |
| `ctx://os/...` | 上下文句柄 | 系统专用;第三方不得注册 |
| `event://os/...` | 事件主题 | 系统专用;第三方 MUST NOT **发布**,MAY 订阅(需能力 + 过滤) |
| `cap://os/...` | **核心域接口名** | 由注册表(§14.1/§14.2)管理;第三方 MAY 在签名清单中**声明实现(offer)**,由注册表**绑定(bind)** |

`cap://os/...` 是接口名,不是实现者的资产。第三方可以提供 `cap://os/calendar/events` 的实现,但不能“占有”这个名字:

- 注册表把名字绑定到某个 provider Agent;绑定是本地策略(信任、风险、用户选择),不是命名权;
- 同一核心域可有多个 provider 提供实现——这正是“存储多元/提供者可替换”的基础;绑定到谁由注册表策略决定,MUST NOT 由先注册者永久占有;
- 未绑定到 provider 的 `cap://os/...` 名称 MUST NOT 被解析为可路由能力;
- 清单索引**不授予执行权**:执行仍需能力 token,且 `audience` 绑定到 provider 的具体 Agent 实例(§5.4)。

## 3. 为什么不是“第三方自造核心域名称”

核心域名称由标准维护方/注册表管理(§14.1),保证跨 App、跨实现的互操作:用户说“日历”,调用的是 `cap://os/calendar/events`,而不是某个厂商的私有名字。第三方要扩展,用 `cap://<vendor-domain>/...`;要替换实现,提供同一核心域名称的 offer。这样“名字稳定、实现竞争”同时成立。

## 4. 实现落点(参考实现)

- `Registry.index_manifest` 现在拒绝:清单中的 Agent 不属于该 App、Agent 名落在 `agent://system/...`、`publishes` 落在 `event://os/...`;
- `cap://os/...` 的 offer 照常索引;`capability_offers(cap_uri)` 列出全部 `(descriptor, agent)`;
- **绑定策略 seam**:`Registry(selector=...)` 在多 offer 时被调用(`selector(cap_uri, offers) -> offer | None`);返回 `None` = 名字未绑定(不可路由),返回不在 offers 里的值 = `ValueError`;
- **默认 first-match 只是参考占位**,不是生产策略:部署 MUST 注入可解释、可覆盖的选择(信任、用户偏好、明确同意),不得让索引顺序静默决定;
- 单 offer 不调用 selector(无歧义);
- 一致性用例的 C2 fixture 继续用 `cap://os/...`,与本节一致。
