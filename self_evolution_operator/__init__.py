"""self-evolution-operator —— 自进化驱动算子包（治理层定义，纯标准库实现）。

收编自《自进化驱动算子清单技术白皮书》V1.0（2026-11-05，MIT）：
六段闭环自治进化（EVAL→MEM→MUT→VAL→ARC→LOOP），24 枚治理算子，
判定结果只有放行（pass）/ 拦截（block）/ 升级人工（escalate）三种。
三条公理约束闭环，违反即熔断；代际账本 append-only 只增不覆盖。

边界诚实披露：本包收编治理层算子定义本身，不复刻体系内部基础设施；
MUT-05（AxiomGate 异构路由）、ARC-04（全域广播）、LOOP-01（环境采样）
依赖外部设施，如实占位 NotImplementedError。
EVAL-01 权重与 EVAL-02 偏差阈值为可配参数，不锁定白皮书未定数值。

Ω₀⊂⊙∞⊂Ω ｜ 火斗云智AIOS ｜ MIT License
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import sys
import time
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any, Callable, Dict, List, Optional, Tuple

__version__ = "0.1.0"
OWNER = "元极恒一"
AXIOM_ANCHOR = "Ω₀⊂⊙∞⊂Ω"

PASS = "pass"
BLOCK = "block"
ESCALATE = "escalate"

# 六段闭环段名
EVAL, MEM, MUT, VAL, ARC, LOOP = ("EVAL", "MEM", "MUT", "VAL", "ARC", "LOOP")


# ---------------------------------------------------------------- 基础件

def canonical(obj: Any) -> str:
    """确定性序列化：同一对象永远得到同一字符串。"""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_obj(obj: Any) -> str:
    return sha256_text(canonical(obj))


@dataclass
class Verdict:
    """单枚算子的判定结果：放行 / 拦截 / 升级人工。"""
    op: str
    result: str
    reason: str = ""
    detail: Dict[str, Any] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return self.result == PASS

    def to_dict(self) -> Dict[str, Any]:
        return {"op": self.op, "result": self.result, "reason": self.reason, "detail": self.detail}


@dataclass
class Variant:
    """变异分支：收敛前处于隔离状态，不接触线上基线。"""
    vid: str
    kind: str                                   # perturb / distill / recombine / synth
    payload: Dict[str, Any]
    gain: float = 0.0                           # 能力增益
    cost: float = 0.0                           # 算力消耗
    capabilities: List[str] = field(default_factory=list)
    base_root: str = ""                         # 血缘：必须指向已确权代际 Merkle 根（公理一）
    high_risk: bool = False                     # 公理/架构修改标记（公理二）
    results: Optional[List[bool]] = None        # 同一测试集上的复测结果（VAL-01）
    frozen: bool = False                        # 公理一熔断或红线命中后冻结
    redline_hit: Optional[str] = None
    steady_score: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {k: getattr(self, k) for k in (
            "vid", "kind", "payload", "gain", "cost", "capabilities",
            "base_root", "high_risk", "results", "frozen", "redline_hit", "steady_score")}


@dataclass
class Generation:
    """代际：基线的版本单位，绑定时间戳、Merkle 根与确权标识，只增不覆盖。"""
    version: int
    timestamp: str
    merkle_root: str
    owner: str
    snapshot_sha256: str
    note: str = ""
    rolled_back_to: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "version": self.version, "timestamp": self.timestamp,
            "merkle_root": self.merkle_root, "owner": self.owner,
            "snapshot_sha256": self.snapshot_sha256, "note": self.note,
            "rolled_back_to": self.rolled_back_to}


def _merkle(leaves: List[str]) -> str:
    """简单二叉 Merkle 根：奇数层复制末叶补齐。"""
    if not leaves:
        return sha256_text("genesis-empty")
    layer = list(leaves)
    while len(layer) > 1:
        if len(layer) % 2 == 1:
            layer.append(layer[-1])
        layer = [sha256_text(layer[i] + layer[i + 1]) for i in range(0, len(layer), 2)]
    return layer[0]


class Ledger:
    """append-only 代际账本：条目只增不覆盖，任何回退显式声明为新条目。"""

    def __init__(self) -> None:
        self.entries: List[Generation] = []
        self.fingerprints: Dict[str, Dict[str, Any]] = {}   # MEM-02 哈希账本
        self.defects: List[Dict[str, Any]] = []             # LOOP-02 缺陷标记

    def append(self, gen: Generation) -> Generation:
        if self.entries and gen.version <= self.entries[-1].version:
            raise ValueError(f"代际版本只增不覆盖：{gen.version} <= {self.entries[-1].version}")
        self.entries.append(gen)
        return gen

    def roots(self) -> List[str]:
        return [g.merkle_root for g in self.entries]

    def latest(self) -> Optional[Generation]:
        return self.entries[-1] if self.entries else None

    def get(self, version: int) -> Optional[Generation]:
        for g in self.entries:
            if g.version == version:
                return g
        return None

    def entry_digests(self) -> List[str]:
        return [sha256_obj(g.to_dict()) for g in self.entries]

    def ledger_root(self) -> str:
        """全账本 Merkle 根（含指纹与缺陷记录的账本真值）。"""
        return _merkle(self.entry_digests()
                       + [sha256_text(k + v["fingerprint"]) for k, v in sorted(self.fingerprints.items())]
                       + [sha256_obj(d) for d in self.defects])

    def status(self) -> Dict[str, Any]:
        latest = self.latest()
        return {
            "generations": len(self.entries),
            "latest_version": latest.version if latest else None,
            "latest_root": latest.merkle_root if latest else None,
            "ledger_root": self.ledger_root(),
            "fingerprints": len(self.fingerprints),
            "defects": len(self.defects),
            "append_only": True,
        }


# ---------------------------------------------------------------- 公理约束（违反即熔断）

def axiom_1(variant: Variant, ledger: Ledger) -> Verdict:
    """公理一：变异分支不可脱离已确权账本真值单独演化。"""
    if variant.base_root in ledger.roots():
        return Verdict("AXIOM-1", PASS, "血缘指向已确权代际")
    variant.frozen = True
    return Verdict("AXIOM-1", BLOCK, "公理一熔断：血缘脱离已确权账本真值，分支冻结",
                   {"base_root": variant.base_root, "known_roots": ledger.roots()})


def axiom_2(variant: Variant) -> Verdict:
    """公理二：高风险架构/公理修改强制阻断自主进化，必须人工审批放行。"""
    if variant.high_risk:
        return Verdict("AXIOM-2", ESCALATE, "公理二：高风险分支强制阻断自主进化，升级人工审批")
    return Verdict("AXIOM-2", PASS, "非高风险分支")


def axiom_3(variant: Variant) -> Verdict:
    """公理三：成本收益为负分支直接淘汰（资源优先零成本 API 与本地算力）。"""
    if variant.gain < 0:
        return Verdict("AXIOM-3", BLOCK, "公理三：成本收益为负，分支直接淘汰",
                       {"gain": variant.gain, "cost": variant.cost})
    return Verdict("AXIOM-3", PASS, "成本收益不为负")


# ---------------------------------------------------------------- P0 评估判定 EVAL

def eval_01(metrics: Dict[str, float], weights: Optional[Dict[str, float]] = None,
            threshold: float = 80.0) -> Verdict:
    """EVAL-01 稳态得分：多维指标加权聚合，≥threshold 放行自主进化。

    权重可配（白皮书：属调参空间，不锁定数值）。各维指标应预先归一到 0~100。
    """
    w = dict(weights or {"consistency": 0.25, "recall": 0.2, "task_pass": 0.3,
                         "drift": 0.15, "overhead": 0.1})
    num = sum(w[k] * v for k, v in metrics.items() if k in w)
    den = sum(w[k] for k in metrics if k in w)
    if den <= 0:
        return Verdict("EVAL-01", BLOCK, "无有效评估维度，无法出稳态得分")
    score = round(num / den, 2)
    if score >= threshold:
        return Verdict("EVAL-01", PASS, f"稳态得分 {score} ≥ {threshold}，放行自主进化", {"score": score})
    return Verdict("EVAL-01", BLOCK, f"稳态得分 {score} < {threshold}，暂停迭代推演", {"score": score})


def eval_02(variant: Variant, baseline_payload: Dict[str, Any],
            threshold: float = 0.3) -> Verdict:
    """EVAL-02 真值偏差：对账本基准真值计算输出偏离度，超阈值生成冲突报告并升级人工。"""
    base_text = canonical(baseline_payload)
    var_text = canonical(variant.payload)
    deviation = 0.0 if base_text == var_text else round(1.0 - SequenceMatcher(None, base_text, var_text).ratio(), 4)
    if deviation > threshold:
        return Verdict("EVAL-02", ESCALATE, f"真值偏差 {deviation} 超阈值 {threshold}，冲突报告推送人工审批",
                       {"deviation": deviation, "threshold": threshold})
    return Verdict("EVAL-02", PASS, f"真值偏差 {deviation} 在阈值内", {"deviation": deviation})


def eval_03(variant: Variant) -> Verdict:
    """EVAL-03 价值收益：能力增益/算力消耗比，收益为负直接丢弃该变异分支。"""
    if variant.gain < 0:
        return Verdict("EVAL-03", BLOCK, "收益为负，直接丢弃该变异分支", {"gain": variant.gain})
    ratio = round(variant.gain / variant.cost, 4) if variant.cost > 0 else float("inf")
    return Verdict("EVAL-03", PASS, f"收益比 {ratio}", {"gain_cost_ratio": ratio if ratio != float('inf') else "inf"})


def eval_04(variant: Variant, redlines: List[str],
            cold_dir: Optional[str] = None) -> Verdict:
    """EVAL-04 安全边界：扫描变异后规则是否触碰红线，命中即熔断阻断、冻结分支、日志入冷存储。"""
    text = canonical(variant.payload)
    for line in redlines:
        if line and line in text:
            variant.frozen = True
            variant.redline_hit = line
            if cold_dir:
                os.makedirs(cold_dir, exist_ok=True)
                path = os.path.join(cold_dir, f"frozen-{variant.vid}.json")
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(variant.to_dict(), f, ensure_ascii=False, indent=2)
            return Verdict("EVAL-04", BLOCK, f"命中红线「{line}」，冻结分支，日志入冷存储", {"redline": line})
    return Verdict("EVAL-04", PASS, "未触碰红线")


# ---------------------------------------------------------------- P1 记忆溯源 MEM

def mem_01(ledger: Ledger, converge_root: Optional[str] = None) -> Verdict:
    """MEM-01 双向同步网关：对齐 converge 基线与全域账本（本包以账本当前真值为基线来源）。"""
    latest = ledger.latest()
    if converge_root is not None and latest and converge_root != latest.merkle_root:
        return Verdict("MEM-01", BLOCK, "converge 基线与账本最新代际不一致，拒绝同步",
                       {"converge_root": converge_root, "ledger_root": latest.merkle_root})
    return Verdict("MEM-01", PASS, "基线对齐", {"ledger_root": latest.merkle_root if latest else None})


def mem_02(ledger: Ledger, weights: Dict[str, Any], rules: List[str],
           prompt_kernel: str) -> Verdict:
    """MEM-02 快照指纹：对权重、规则集、Prompt 内核生成 SHA256 写入哈希账本。"""
    fingerprint = sha256_obj({"weights": weights, "rules": rules, "prompt_kernel": prompt_kernel})
    ledger.fingerprints[fingerprint] = {"fingerprint": fingerprint, "timestamp": _now()}
    return Verdict("MEM-02", PASS, "快照指纹入账", {"fingerprint": fingerprint})


def mem_03(ledger: Ledger, version: int) -> Verdict:
    """MEM-03 冷仓检索：调取历史代际归档版本做回溯对照。"""
    gen = ledger.get(version)
    if gen is None:
        return Verdict("MEM-03", BLOCK, f"历史代际 v{version} 不存在")
    return Verdict("MEM-03", PASS, f"调取历史代际 v{version}", {"generation": gen.to_dict()})


def mem_04(samples: List[Dict[str, Any]], min_conflict: float = 0.5,
           min_gain: float = 1.0) -> Verdict:
    """MEM-04 遗忘修剪：剔除冗余低价值样本，保留高冲突、高增益核心样本。"""
    kept = [s for s in samples
            if float(s.get("conflict", 0)) >= min_conflict or float(s.get("gain", 0)) >= min_gain]
    return Verdict("MEM-04", PASS, f"修剪 {len(samples) - len(kept)} 条，保留 {len(kept)} 条核心样本",
                   {"kept": kept})


# ---------------------------------------------------------------- P2 变异推演 MUT

def mut_01(base_payload: Dict[str, Any], step: float = 0.05, seed: str = "mut01") -> Dict[str, Any]:
    """MUT-01 架构微扰：数值参数小步确定性探索。"""
    out = json.loads(canonical(base_payload))
    delta = (int(sha256_text(seed)[:8], 16) % 200 - 100) / 1000.0 * step * 20  # ±step 确定性扰动
    for key, val in out.items():
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            out[key] = round(val * (1 + delta), 6)
    return out


def mut_02(source: Variant, target_vid: str, base_root: str) -> Variant:
    """MUT-02 蒸馏迁移：从高分分支做知识蒸馏，将稳态能力迁移至目标实例。"""
    return Variant(vid=target_vid, kind="distill", payload=dict(source.payload),
                   capabilities=list(source.capabilities), base_root=base_root,
                   gain=round(source.gain * 0.8, 4), cost=round(source.cost * 0.5, 4))


def mut_03(rule_sets: List[List[str]], base_root: str, vid: str = "recombine") -> Variant:
    """MUT-03 规则重组：重组决策公理与分支判断逻辑，生成候选规则集（保序去重）。"""
    merged: List[str] = []
    for rs in rule_sets:
        for r in rs:
            if r not in merged:
                merged.append(r)
    return Variant(vid=vid, kind="recombine", payload={"rules": merged}, base_root=base_root)


def mut_04(seed: str, n: int = 5) -> List[str]:
    """MUT-04 合成数据生成：种子驱动确定性生成闭环测试样本，不依赖外部投喂。"""
    return [f"synth-{sha256_text(f'{seed}-{i}')[:12]}" for i in range(n)]


def mut_05(*args: Any, **kwargs: Any) -> Any:
    """MUT-05 异构路由：依赖 AxiomGate 内核调度异构算力，属外部基础设施，如实占位。"""
    raise NotImplementedError("MUT-05 依赖 AxiomGate 异构算力调度（外部基础设施），本包如实占位")


# ---------------------------------------------------------------- P3 验证收敛 VAL

def val_01(baseline_results: List[bool], variant_results: List[bool]) -> Verdict:
    """VAL-01 对照复测：基线 vs 变异，同一测试集批量复测对比通过率。"""
    if len(baseline_results) != len(variant_results) or not baseline_results:
        return Verdict("VAL-01", BLOCK, "测试集不一致或为空，对照复测无效")
    base_rate = sum(baseline_results) / len(baseline_results)
    var_rate = sum(variant_results) / len(variant_results)
    if var_rate >= base_rate:
        return Verdict("VAL-01", PASS, f"变异通过率 {var_rate:.2f} ≥ 基线 {base_rate:.2f}",
                       {"baseline": base_rate, "variant": var_rate})
    return Verdict("VAL-01", BLOCK, f"变异通过率 {var_rate:.2f} < 基线 {base_rate:.2f}",
                   {"baseline": base_rate, "variant": var_rate})


def val_02(conflict: str, rules: Optional[Dict[str, str]] = None,
           axioms: Optional[Dict[str, str]] = None) -> Verdict:
    """VAL-02 冲突消解：三级消解——体系法则 → 元公理 → 人工审批。"""
    for level, table in (("rule", rules), ("axiom", axioms)):
        if table and conflict in table:
            return Verdict("VAL-02", PASS, f"{level} 级消解成功", {"level": level, "resolution": table[conflict]})
    return Verdict("VAL-02", ESCALATE, "三级消解未果，升级人工审批", {"conflict": conflict})


def val_03(baseline_caps: List[str], variant_caps: List[str]) -> Verdict:
    """VAL-03 防漂移：基础能力不丢失，禁止进化后原有能力退化。"""
    lost = [c for c in baseline_caps if c not in variant_caps]
    if lost:
        return Verdict("VAL-03", BLOCK, f"基础能力退化：{lost}", {"lost": lost})
    return Verdict("VAL-03", PASS, "基础能力无退化")


def val_04(branches: List[Variant], threshold: float = 80.0) -> Verdict:
    """VAL-04 分支剪枝：多候选横向对比，仅稳态最优且达阈值者进收敛池。"""
    if not branches:
        return Verdict("VAL-04", BLOCK, "无候选分支可剪枝")
    best = max(branches, key=lambda b: b.steady_score)
    if best.steady_score < threshold:
        return Verdict("VAL-04", BLOCK, f"最优分支稳态 {best.steady_score} < {threshold}，收敛池为空")
    return Verdict("VAL-04", PASS, f"分支 {best.vid} 以稳态 {best.steady_score} 进入收敛池",
                   {"winner": best.vid, "score": best.steady_score})


# ---------------------------------------------------------------- P4 归档固化 ARC

def arc_01(ledger: Ledger, snapshot: Dict[str, Any], owner: str = OWNER,
           note: str = "") -> Generation:
    """ARC-01 代际版本：版本自增，绑定时间戳、Merkle 根、确权标识。"""
    prev = ledger.latest()
    version = (prev.version + 1) if prev else 0
    snap_sha = sha256_obj(snapshot)
    gen = Generation(version=version, timestamp=_now(), merkle_root=_merkle([snap_sha]),
                     owner=owner, snapshot_sha256=snap_sha, note=note)
    return ledger.append(gen)


def arc_02(snapshot: Dict[str, Any], workdir: str) -> Verdict:
    """ARC-02 双副本落盘：本地主副本 + 冷层目录双写并校验一致。"""
    primary_dir = os.path.join(workdir, "primary")
    cold_dir = os.path.join(workdir, "cold")
    os.makedirs(primary_dir, exist_ok=True)
    os.makedirs(cold_dir, exist_ok=True)
    text = canonical(snapshot)
    p1 = os.path.join(primary_dir, "snapshot.json")
    p2 = os.path.join(cold_dir, "snapshot.json")
    for path in (p1, p2):
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
    with open(p1, encoding="utf-8") as f1, open(p2, encoding="utf-8") as f2:
        if f1.read() != f2.read():
            return Verdict("ARC-02", BLOCK, "双副本校验不一致")
    return Verdict("ARC-02", PASS, "双副本落盘一致", {"primary": p1, "cold": p2})


def arc_03(paths: List[str], unlock: bool = False) -> Verdict:
    """ARC-03 只读锁档：固化资产 444 只读；解锁须显式人工确认（unlock=True）。"""
    mode = 0o644 if unlock else 0o444
    for p in paths:
        if os.path.exists(p):
            os.chmod(p, mode)
    return Verdict("ARC-03", PASS, "已解锁（人工显式操作）" if unlock else "资产已 444 只读锁档",
                   {"paths": paths, "mode": oct(mode)})


def arc_04(*args: Any, **kwargs: Any) -> Any:
    """ARC-04 全域广播：依赖分布式节点推送与 converge 真值同步，属外部基础设施，如实占位。"""
    raise NotImplementedError("ARC-04 依赖分布式节点全域广播（外部基础设施），本包如实占位")


# ---------------------------------------------------------------- P5 反馈循环 LOOP

def loop_01(*args: Any, **kwargs: Any) -> Any:
    """LOOP-01 环境交互采样：依赖任务执行日志回流通道，属外部基础设施，如实占位。"""
    raise NotImplementedError("LOOP-01 依赖任务执行日志回流通道（外部基础设施），本包如实占位")


def loop_02(ledger: Ledger, failures: List[Dict[str, Any]]) -> Verdict:
    """LOOP-02 缺陷标记：持续标记失败案例，优先作为下一轮进化推演素材。"""
    ledger.defects.extend(failures)
    return Verdict("LOOP-02", PASS, f"标记 {len(failures)} 条失败案例为下轮素材", {"total": len(ledger.defects)})


def loop_03(ledger: Ledger, snapshots: Dict[int, Dict[str, Any]],
            owner: str = OWNER) -> Tuple[Optional[Generation], Optional[Dict[str, Any]]]:
    """LOOP-03 调度回退：新代际稳态崩坏时回退上一锁档；回退以显式新条目声明，绝不覆盖。"""
    if len(ledger.entries) < 2:
        return None, None
    prev = ledger.entries[-2]
    snap = snapshots.get(prev.version)
    gen = Generation(version=ledger.latest().version + 1, timestamp=_now(),
                     merkle_root=prev.merkle_root, owner=owner,
                     snapshot_sha256=prev.snapshot_sha256,
                     note=f"回退至 v{prev.version}", rolled_back_to=prev.version)
    ledger.append(gen)
    return gen, snap


def _mode_bits(path: str) -> int:
    return stat.S_IMODE(os.stat(path).st_mode)


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S+08:00", time.localtime())


# ---------------------------------------------------------------- 闭环编排

class EvolutionLoop:
    """六段闭环编排：任一段不满足即就地终止或升级人工，不存在绕行通道。"""

    def __init__(self, baseline: Dict[str, Any], weights: Optional[Dict[str, float]] = None,
                 redlines: Optional[List[str]] = None, workdir: Optional[str] = None,
                 owner: str = OWNER) -> None:
        self.ledger = Ledger()
        self.weights = weights
        self.redlines = redlines or ["元宪法红线", "越权写入", "未授权外发"]
        self.workdir = workdir
        self.owner = owner
        self.baseline = baseline
        self.snapshots: Dict[int, Dict[str, Any]] = {}
        genesis = arc_01(self.ledger, baseline, owner=owner, note="genesis 基线")
        self.snapshots[genesis.version] = baseline

    # -- 门控：EVAL 四关全过才立项 --
    def _gate(self, variant: Variant) -> Tuple[bool, List[Verdict]]:
        verdicts: List[Verdict] = []
        for fn in (lambda: axiom_1(variant, self.ledger),
                   lambda: axiom_2(variant),
                   lambda: axiom_3(variant)):
            v = fn()
            verdicts.append(v)
            if not v.passed:
                return False, verdicts
        base_score = eval_01(self.baseline.get("metrics", {}), self.weights)
        verdicts.append(base_score)
        if not base_score.passed:
            return False, verdicts
        v02 = eval_02(variant, self.baseline.get("payload", {}))
        verdicts.append(v02)
        if not v02.passed:
            return False, verdicts
        v03 = eval_03(variant)
        verdicts.append(v03)
        if not v03.passed:
            return False, verdicts
        v04 = eval_04(variant, self.redlines,
                      cold_dir=os.path.join(self.workdir, "cold") if self.workdir else None)
        verdicts.append(v04)
        if not v04.passed:
            return False, verdicts
        return True, verdicts

    def run(self, variants: Optional[List[Variant]] = None) -> Dict[str, Any]:
        """一轮进化生命周期：门控→立基→探索→收敛→锁档→回流。"""
        report: Dict[str, Any] = {"verdicts": [], "survivors": [], "pool": None, "generation": None}

        # 门控
        base_score = eval_01(self.baseline.get("metrics", {}), self.weights)
        report["verdicts"].append(base_score.to_dict())
        if not base_score.passed:
            report["status"] = "paused"
            return report

        candidates = variants if variants is not None else self._explore()
        for v in candidates:
            ok, verdicts = self._gate(v)
            report["verdicts"].extend([x.to_dict() for x in verdicts])
            if ok:
                report["survivors"].append(v)

        if not report["survivors"]:
            report["status"] = "no_survivor"
            return report

        # 立基
        report["verdicts"].append(mem_01(self.ledger).to_dict())
        report["verdicts"].append(mem_02(self.ledger, self.weights or {},
                                         self.baseline.get("rules", []),
                                         self.baseline.get("prompt_kernel", "")).to_dict())

        # 收敛
        base_results = self.baseline.get("results", [])
        for v in list(report["survivors"]):
            if v.results is not None and base_results:
                vv = val_01(base_results, v.results)
                report["verdicts"].append(vv.to_dict())
                if not vv.passed:
                    report["survivors"].remove(v)
            vc = val_03(self.baseline.get("capabilities", []), v.capabilities)
            report["verdicts"].append(vc.to_dict())
            if not vc.passed:
                report["survivors"].remove(v)
        if not report["survivors"]:
            report["status"] = "no_survivor"
            return report

        for v in report["survivors"]:
            v.steady_score = eval_01(v.payload.get("metrics", self.baseline.get("metrics", {})),
                                     self.weights).detail.get("score", 0.0)
        pool = val_04(report["survivors"])
        report["verdicts"].append(pool.to_dict())
        if not pool.passed:
            report["status"] = "no_survivor"
            return report
        winner = next(v for v in report["survivors"] if v.vid == pool.detail["winner"])
        report["pool"] = winner.to_dict()

        # 锁档
        new_snapshot = {"payload": winner.payload, "capabilities": winner.capabilities,
                        "metrics": winner.payload.get("metrics", self.baseline.get("metrics", {})),
                        "rules": winner.payload.get("rules", self.baseline.get("rules", [])),
                        "prompt_kernel": self.baseline.get("prompt_kernel", "")}
        gen = arc_01(self.ledger, new_snapshot, owner=self.owner,
                     note=f"合入分支 {winner.vid}")
        self.snapshots[gen.version] = new_snapshot
        report["generation"] = gen.to_dict()
        if self.workdir:
            report["verdicts"].append(arc_02(new_snapshot, self.workdir).to_dict())
            report["verdicts"].append(arc_03(
                [os.path.join(self.workdir, "primary", "snapshot.json"),
                 os.path.join(self.workdir, "cold", "snapshot.json")]).to_dict())

        # 回流
        report["verdicts"].append(loop_02(self.ledger, []).to_dict())
        report["status"] = "locked"
        return report

    def _explore(self) -> List[Variant]:
        """探索段：MUT-01~04 产生候选分支（MUT-05 异构路由属外部设施不在此列）。"""
        root = self.ledger.latest().merkle_root
        return [
            Variant(vid="mut01-perturb", kind="perturb",
                    payload=mut_01(self.baseline.get("payload", {}), seed="sevo"),
                    base_root=root),
            mut_02(Variant(vid="seed", kind="seed", payload=self.baseline.get("payload", {}),
                           capabilities=self.baseline.get("capabilities", []),
                           gain=self.baseline.get("gain", 1.0), cost=1.0),
                   target_vid="mut02-distill", base_root=root),
            mut_03([self.baseline.get("rules", []), ["新增守门规则"]],
                   base_root=root, vid="mut03-recombine"),
        ]

    def rollback(self) -> Dict[str, Any]:
        """LOOP-03 调度回退入口。"""
        gen, snap = loop_03(self.ledger, self.snapshots, owner=self.owner)
        if gen is None:
            return {"rolled_back": False, "reason": "可回退代际不足"}
        if snap is not None:
            self.baseline = snap
        return {"rolled_back": True, "generation": gen.to_dict()}


# ---------------------------------------------------------------- CLI

def _cli_run(args: argparse.Namespace) -> str:
    baseline = {
        "payload": {"threshold": 0.6, "route": "local"},
        "metrics": {"consistency": 85, "recall": 82, "task_pass": 88, "drift": 80, "overhead": 84},
        "capabilities": ["推理", "检索"],
        "rules": ["规则A", "规则B"],
        "prompt_kernel": "sevo-kernel",
        "results": [True, True, True, True],
    }
    loop = EvolutionLoop(baseline, workdir=args.workdir or None)
    report = loop.run()
    return json.dumps({"status": report["status"], "generation": report["generation"],
                       "ledger": loop.ledger.status()}, ensure_ascii=False, indent=2)


def _cli_status(args: argparse.Namespace) -> str:
    loop = EvolutionLoop({"payload": {}, "metrics": {}, "capabilities": [], "rules": [],
                          "prompt_kernel": "", "results": []})
    return json.dumps({"version": __version__, "note": "status 需接入持久账本目录，当前为内存演示账本",
                       "demo_ledger": loop.ledger.status()}, ensure_ascii=False, indent=2)


def _cli_rollback(args: argparse.Namespace) -> str:
    loop = EvolutionLoop({"payload": {}, "metrics": {"task_pass": 90}, "capabilities": [],
                          "rules": [], "prompt_kernel": "", "results": []})
    arc_01(loop.ledger, {"payload": {"v": 1}}, note="v1")
    result = loop.rollback()
    return json.dumps(result, ensure_ascii=False, indent=2)


def _cli_demo(args: argparse.Namespace) -> str:
    """内置白皮书锚点演示：稳态 82 分放行、负收益分支淘汰、公理二强制升级人工。"""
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
    variants = [
        # 正常微扰分支：应走完全程并锁档
        Variant(vid="good", kind="perturb", payload={"threshold": 0.62, "route": "local"},
                gain=2.0, cost=1.0, capabilities=["推理", "检索", "蒸馏"],
                base_root=root, results=[True, True, True, True]),
        # 公理三：成本收益为负，直接淘汰
        Variant(vid="wasteful", kind="synth", payload={"threshold": 0.6, "route": "local"},
                gain=-1.0, cost=3.0, capabilities=["推理", "检索"], base_root=root),
        # 公理二：公理修改分支，强制升级人工
        Variant(vid="risky", kind="recombine", payload={"axiom_change": True},
                gain=5.0, cost=1.0, capabilities=["推理", "检索"], base_root=root, high_risk=True),
        # 公理一：血缘脱离账本真值，熔断冻结
        Variant(vid="orphan", kind="perturb", payload={"threshold": 0.6},
                gain=1.0, cost=1.0, capabilities=["推理", "检索"], base_root="deadbeef"),
        # VAL-03 防漂移：丢失基础能力，拦截
        Variant(vid="drifter", kind="perturb", payload={"threshold": 0.61, "route": "local"},
                gain=1.0, cost=1.0, capabilities=["推理"], base_root=root),
    ]
    report = loop.run(variants=variants)
    return json.dumps({"demo_anchor": "Ω₀⊂⊙∞⊂Ω · 六段闭环 · 24 算子 · 三公理",
                       "status": report["status"],
                       "locked_branch": report["pool"]["vid"] if report["pool"] else None,
                       "generation": report["generation"],
                       "verdicts": report["verdicts"],
                       "ledger": loop.ledger.status()}, ensure_ascii=False, indent=2)


def _cli_selftest(args: argparse.Namespace) -> str:
    checks: List[Tuple[str, bool]] = []

    def check(name: str, cond: bool) -> None:
        checks.append((name, bool(cond)))

    # 三态与基础件
    check("三态判定取值", {PASS, BLOCK, ESCALATE} == {"pass", "block", "escalate"})
    check("canonical 确定性", canonical({"b": 1, "a": 2}) == canonical({"a": 2, "b": 1}))
    check("SHA256 稳定", sha256_text("Ω₀⊂⊙∞⊂Ω") == sha256_text("Ω₀⊂⊙∞⊂Ω"))

    # 账本 append-only
    ledger = Ledger()
    g0 = arc_01(ledger, {"v": 0}, note="genesis")
    g1 = arc_01(ledger, {"v": 1}, note="v1")
    check("代际版本自增", (g0.version, g1.version) == (0, 1))
    try:
        bad = Generation(version=0, timestamp=_now(), merkle_root="x", owner="t", snapshot_sha256="x")
        ledger.append(bad)
        check("append-only 拒绝覆盖", False)
    except ValueError:
        check("append-only 拒绝覆盖", True)

    # 三公理
    v_orphan = Variant(vid="o", kind="perturb", payload={}, base_root="deadbeef")
    check("公理一熔断冻结", axiom_1(v_orphan, ledger).result == BLOCK and v_orphan.frozen)
    v_known = Variant(vid="k", kind="perturb", payload={}, base_root=g1.merkle_root)
    check("公理一合法血缘放行", axiom_1(v_known, ledger).result == PASS)
    check("公理二高风险升级人工", axiom_2(Variant(vid="h", kind="recombine", payload={}, high_risk=True)).result == ESCALATE)
    check("公理三负收益淘汰", axiom_3(Variant(vid="n", kind="synth", payload={}, gain=-1)).result == BLOCK)

    # EVAL 段
    check("EVAL-01 达标放行", eval_01({"task_pass": 90}).result == PASS)
    check("EVAL-01 低分拦截", eval_01({"task_pass": 60}).result == BLOCK)
    check("EVAL-01 权重可配", eval_01({"a": 100}, weights={"a": 1.0}).detail["score"] == 100.0)
    var = Variant(vid="e2", kind="perturb", payload={"a": 1})
    check("EVAL-02 偏差超阈升级", eval_02(var, {"a": 1, "b": 2, "c": 3, "d": 4, "e": 5}, threshold=0.1).result == ESCALATE)
    check("EVAL-03 负收益丢弃", eval_03(Variant(vid="e3", kind="synth", payload={}, gain=-2, cost=1)).result == BLOCK)
    check("EVAL-04 红线命中冻结", eval_04(Variant(vid="e4", kind="recombine", payload={"r": "元宪法红线条款"}),
                                          ["元宪法红线"]).result == BLOCK)

    # MEM 段
    check("MEM-02 指纹入账", mem_02(ledger, {"w": 1}, ["r"], "k").passed and len(ledger.fingerprints) == 1)
    check("MEM-03 冷仓检索", mem_03(ledger, 0).passed)
    check("MEM-03 缺失拦截", mem_03(ledger, 99).result == BLOCK)
    check("MEM-04 修剪保留核心", len(mem_04([{"conflict": 0.9}, {"gain": 0}], min_conflict=0.5).detail["kept"]) == 1)

    # MUT 段
    p1 = mut_01({"x": 1.0, "name": "n"}, seed="s")
    p2 = mut_01({"x": 1.0, "name": "n"}, seed="s")
    check("MUT-01 确定性微扰", p1 == p2 and isinstance(p1["x"], float) and p1["name"] == "n")
    check("MUT-02 蒸馏迁移", mut_02(Variant(vid="src", kind="seed", payload={}, capabilities=["c"], gain=2, cost=1),
                                    "t", g1.merkle_root).kind == "distill")
    check("MUT-03 重组去重", mut_03([["a", "b"], ["b", "c"]], g1.merkle_root).payload["rules"] == ["a", "b", "c"])
    check("MUT-04 合成数据确定性", mut_04("seed", 3) == mut_04("seed", 3) and len(mut_04("seed", 3)) == 3)
    try:
        mut_05()
        check("MUT-05 如实占位", False)
    except NotImplementedError:
        check("MUT-05 如实占位", True)

    # VAL 段
    check("VAL-01 对照复测放行", val_01([True] * 4, [True] * 4).passed)
    check("VAL-01 退化拦截", val_01([True] * 4, [True, True, False, False]).result == BLOCK)
    check("VAL-02 三级消解末级人工", val_02("未知冲突").result == ESCALATE)
    check("VAL-02 法则级消解", val_02("c1", rules={"c1": "改"}).detail["level"] == "rule")
    check("VAL-03 防漂移拦截", val_03(["推理"], ["检索"]).result == BLOCK)
    branches = [Variant(vid="a", kind="perturb", payload={}, steady_score=82),
                Variant(vid="b", kind="perturb", payload={}, steady_score=90)]
    check("VAL-04 剪枝留最优", val_04(branches).detail["winner"] == "b")

    # ARC 段
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        snap = {"payload": {"v": 2}}
        arc_02(snap, td)
        paths = [os.path.join(td, "primary", "snapshot.json"), os.path.join(td, "cold", "snapshot.json")]
        arc_03(paths)
        check("ARC-02 双副本一致", open(paths[0], encoding="utf-8").read() == open(paths[1], encoding="utf-8").read())
        check("ARC-03 只读锁档", _mode_bits(paths[0]) == 0o444)
        arc_03(paths, unlock=True)
        check("ARC-03 显式解锁", _mode_bits(paths[0]) == 0o644)
    try:
        arc_04()
        check("ARC-04 如实占位", False)
    except NotImplementedError:
        check("ARC-04 如实占位", True)

    # LOOP 段
    try:
        loop_01()
        check("LOOP-01 如实占位", False)
    except NotImplementedError:
        check("LOOP-01 如实占位", True)
    check("LOOP-02 缺陷标记", loop_02(ledger, [{"case": "f1"}]).passed and len(ledger.defects) == 1)
    led2 = Ledger()
    arc_01(led2, {"v": 0})
    arc_01(led2, {"v": 1})
    gen_rb, _ = loop_03(led2, {})
    check("LOOP-03 回退显式入账", gen_rb is not None and gen_rb.rolled_back_to == 0 and len(led2.entries) == 3)

    # 闭环编排
    baseline = {"payload": {"threshold": 0.6, "route": "local"},
                "metrics": {"consistency": 85, "recall": 82, "task_pass": 88, "drift": 80, "overhead": 84},
                "capabilities": ["推理", "检索"], "rules": ["A"], "prompt_kernel": "k",
                "results": [True, True, True, True]}
    loop = EvolutionLoop(baseline)
    root = loop.ledger.latest().merkle_root
    good = Variant(vid="good", kind="perturb", payload={"threshold": 0.62, "route": "local"},
                   gain=2.0, cost=1.0, capabilities=["推理", "检索", "蒸馏"],
                   base_root=root, results=[True, True, True, True])
    rep = loop.run(variants=[good])
    check("闭环走完锁档", rep["status"] == "locked" and rep["generation"] is not None)
    check("闭环账本只增", loop.ledger.status()["generations"] == 2)
    loop2 = EvolutionLoop({**baseline, "metrics": {"task_pass": 50}})
    check("稳态不足整轮暂停", loop2.run(variants=[] )["status"] == "paused")

    passed = sum(1 for _, ok in checks if ok)
    lines = [f"[{'PASS' if ok else 'FAIL'}] {name}" for name, ok in checks]
    lines.append(f"selftest: {passed}/{len(checks)} checks passed")
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="self-evolution-operator",
        description="自进化驱动算子包：六段闭环自治进化 · 24 枚治理算子（治理层定义，纯标准库）")
    sub = parser.add_subparsers(dest="command")
    p_run = sub.add_parser("run", help="执行一轮进化生命周期（内置演示基线）")
    p_run.add_argument("--workdir", default=None, help="双副本落盘目录（可选）")
    sub.add_parser("status", help="账本状态")
    sub.add_parser("rollback", help="回退上一锁档代际（显式入账）")
    sub.add_parser("demo", help="白皮书锚点演示：三公理熔断与正常锁档")
    sub.add_parser("selftest", help="内置自检")
    args = parser.parse_args(argv)
    if args.command == "run":
        print(_cli_run(args))
    elif args.command == "status":
        print(_cli_status(args))
    elif args.command == "rollback":
        print(_cli_rollback(args))
    elif args.command == "demo":
        print(_cli_demo(args))
    elif args.command == "selftest":
        print(_cli_selftest(args))
        return 0
    else:
        parser.print_help()
    return 0


__all__ = [
    "PASS", "BLOCK", "ESCALATE", "Verdict", "Variant", "Generation", "Ledger",
    "axiom_1", "axiom_2", "axiom_3",
    "eval_01", "eval_02", "eval_03", "eval_04",
    "mem_01", "mem_02", "mem_03", "mem_04",
    "mut_01", "mut_02", "mut_03", "mut_04", "mut_05",
    "val_01", "val_02", "val_03", "val_04",
    "arc_01", "arc_02", "arc_03", "arc_04",
    "loop_01", "loop_02", "loop_03",
    "EvolutionLoop", "main", "__version__", "OWNER", "AXIOM_ANCHOR",
]
