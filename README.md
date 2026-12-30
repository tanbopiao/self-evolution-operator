# self-evolution-operator · 自进化驱动算子包

六段闭环自治进化的**治理层算子库**：把"自主进化"拆成评估判定（EVAL）→ 记忆溯源（MEM）→ 变异推演（MUT）→ 验证收敛（VAL）→ 归档固化（ARC）→ 反馈循环（LOOP）六段，共 **24 枚治理算子**把守，任何变异分支必须走完全程才能落为新一代基线。**拒绝无约束随机突变。**

收编自《自进化驱动算子清单技术白皮书》V1.0（2026-11-05）：
[白皮书官方页](https://huodouai.com/whitepaper/self-evolution-operator-whitepaper.html)

## 特性

- **三态判定**：每枚算子判定结果只有放行（pass）/ 拦截（block）/ 升级人工（escalate）三种，无第四种出口。
- **三公理熔断**（违反即熔断）：
  1. 变异分支不可脱离已确权账本真值单独演化（血缘校验，脱离即冻结）；
  2. 高风险架构/公理修改强制阻断自主进化，必须人工审批放行；
  3. 成本收益为负分支直接淘汰。
- **append-only 代际账本**：每次锁档绑定时间戳、Merkle 根与确权标识，版本只增不覆盖；回退以显式新条目声明，绝不改写历史。
- **变异分支隔离**：候选变更收敛前不接触线上基线，全验证通过才允许合入。
- **纯标准库**：零第三方依赖，Python ≥ 3.8 即可运行。

## 安装

```bash
pip install self-evolution-operator
```

## 快速上手

```python
from self_evolution_operator import EvolutionLoop, Variant

baseline = {
    "payload": {"threshold": 0.6, "route": "local"},
    "metrics": {"consistency": 85, "recall": 82, "task_pass": 88, "drift": 80, "overhead": 84},
    "capabilities": ["推理", "检索"],
    "rules": ["规则A", "规则B"],
    "prompt_kernel": "sevo-kernel",
    "results": [True, True, True, True],
}
loop = EvolutionLoop(baseline)
root = loop.ledger.latest().merkle_root

candidate = Variant(
    vid="good", kind="perturb",
    payload={"threshold": 0.62, "route": "local"},
    gain=2.0, cost=1.0,
    capabilities=["推理", "检索", "蒸馏"],
    base_root=root,                      # 公理一：血缘必须指向已确权代际
    results=[True, True, True, True],    # VAL-01 同一测试集复测结果
)
report = loop.run(variants=[candidate])
print(report["status"])        # locked
print(report["generation"])    # 新代际：时间戳 + Merkle 根 + 确权标识
```

## CLI

```bash
self-evolution-operator run       # 一轮进化生命周期（内置演示基线）
self-evolution-operator demo      # 白皮书锚点演示：三公理熔断 + 正常锁档
self-evolution-operator status    # 账本状态
self-evolution-operator rollback  # 回退上一锁档代际（显式入账）
self-evolution-operator selftest  # 内置自检（40 项）
```

## 24 算子一览

| 段 | 算子 |
| --- | --- |
| EVAL 评估判定 | EVAL-01 稳态得分（≥80 放行，权重可配）· EVAL-02 真值偏差 · EVAL-03 价值收益 · EVAL-04 安全边界 |
| MEM 记忆溯源 | MEM-01 双向同步网关 · MEM-02 快照指纹 · MEM-03 冷仓检索 · MEM-04 遗忘修剪 |
| MUT 变异推演 | MUT-01 架构微扰 · MUT-02 蒸馏迁移 · MUT-03 规则重组 · MUT-04 合成数据 · MUT-05 异构路由* |
| VAL 验证收敛 | VAL-01 对照复测 · VAL-02 冲突消解（三级：法则→公理→人工）· VAL-03 防漂移 · VAL-04 分支剪枝 |
| ARC 归档固化 | ARC-01 代际版本 · ARC-02 双副本落盘 · ARC-03 只读锁档（444）· ARC-04 全域广播* |
| LOOP 反馈循环 | LOOP-01 环境采样* · LOOP-02 缺陷标记 · LOOP-03 调度回退 |

\* 诚实占位：MUT-05（AxiomGate 异构算力调度）、ARC-04（分布式节点全域广播）、LOOP-01（任务执行日志回流）依赖外部基础设施，本包如实以 `NotImplementedError` 占位，不假装可用。

## 边界与诚实披露

- 本包收编的是**治理层算子定义本身**（可独立判定的库），不复刻任何体系内部基础设施。
- EVAL-01 权重、EVAL-02 偏差阈值为可配参数（白皮书：属调参空间，不锁定数值）。
- 调度回退依赖快照可用性；外部冷存储通道故障时回退降级为人工路径。
- 本包描述治理框架，不构成对任何第三方系统适用性的承诺。

## 许可

MIT（跟随白皮书 §10）。署名：元极恒一 · 火斗云智AIOS ｜ Ω₀⊂⊙∞⊂Ω
