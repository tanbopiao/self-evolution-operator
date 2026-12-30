"""self-evolution-operator pytest 套件：治理层 24 算子与三公理逐项验证。"""
import json
import os
import stat

import pytest

from self_evolution_operator import (
    BLOCK, ESCALATE, PASS, EvolutionLoop, Generation, Ledger, Variant,
    arc_01, arc_02, arc_03, arc_04, axiom_1, axiom_2, axiom_3,
    eval_01, eval_02, eval_03, eval_04, loop_01, loop_02, loop_03,
    mem_01, mem_02, mem_03, mem_04, mut_01, mut_02, mut_03, mut_04, mut_05,
    val_01, val_02, val_03, val_04,
)


def make_ledger():
    led = Ledger()
    g0 = arc_01(led, {"v": 0}, note="genesis")
    g1 = arc_01(led, {"v": 1}, note="v1")
    return led, g0, g1


def baseline():
    return {"payload": {"threshold": 0.6, "route": "local"},
            "metrics": {"consistency": 85, "recall": 82, "task_pass": 88, "drift": 80, "overhead": 84},
            "capabilities": ["推理", "检索"], "rules": ["A"], "prompt_kernel": "k",
            "results": [True, True, True, True]}


# ---- 基础件与账本 ----

def test_verdict_three_states():
    assert {PASS, BLOCK, ESCALATE} == {"pass", "block", "escalate"}


def test_ledger_append_only_rejects_overwrite():
    led, g0, g1 = make_ledger()
    with pytest.raises(ValueError):
        led.append(Generation(version=1, timestamp="t", merkle_root="x", owner="o", snapshot_sha256="s"))


def test_ledger_merkle_changes_with_content():
    led, _, _ = make_ledger()
    r1 = led.ledger_root()
    arc_01(led, {"v": 2})
    assert led.ledger_root() != r1


# ---- 三公理 ----

def test_axiom1_freezes_orphan_branch():
    led, _, g1 = make_ledger()
    v = Variant(vid="o", kind="perturb", payload={}, base_root="deadbeef")
    assert axiom_1(v, led).result == BLOCK and v.frozen


def test_axiom1_passes_known_lineage():
    led, _, g1 = make_ledger()
    v = Variant(vid="k", kind="perturb", payload={}, base_root=g1.merkle_root)
    assert axiom_1(v, led).result == PASS


def test_axiom2_escalates_high_risk():
    v = Variant(vid="h", kind="recombine", payload={}, high_risk=True)
    assert axiom_2(v).result == ESCALATE


def test_axiom3_eliminates_negative_gain():
    assert axiom_3(Variant(vid="n", kind="synth", payload={}, gain=-1)).result == BLOCK


# ---- EVAL 段 ----

def test_eval01_threshold_boundary():
    assert eval_01({"task_pass": 80}).result == PASS
    assert eval_01({"task_pass": 79.9}).result == BLOCK


def test_eval01_custom_weights():
    v = eval_01({"a": 100, "b": 0}, weights={"a": 1.0, "b": 0.0})
    assert v.detail["score"] == 100.0


def test_eval02_escalates_on_deviation():
    var = Variant(vid="e2", kind="perturb", payload={"a": 1})
    assert eval_02(var, {"a": 1, "b": 2, "c": 3, "d": 4, "e": 5}, threshold=0.1).result == ESCALATE


def test_eval03_negative_gain_blocked():
    assert eval_03(Variant(vid="e3", kind="synth", payload={}, gain=-2, cost=1)).result == BLOCK


def test_eval04_redline_freezes_and_logs(tmp_path):
    v = Variant(vid="e4", kind="recombine", payload={"r": "元宪法红线条款"})
    verdict = eval_04(v, ["元宪法红线"], cold_dir=str(tmp_path / "cold"))
    assert verdict.result == BLOCK and v.frozen
    assert (tmp_path / "cold").is_dir()


# ---- MEM 段 ----

def test_mem02_fingerprint_written():
    led, _, _ = make_ledger()
    mem_02(led, {"w": 1}, ["r"], "kernel")
    assert len(led.fingerprints) == 1


def test_mem03_retrieval_and_missing():
    led, _, _ = make_ledger()
    assert mem_03(led, 0).passed
    assert mem_03(led, 42).result == BLOCK


def test_mem04_prune_keeps_core():
    verdict = mem_04([{"conflict": 0.9, "id": 1}, {"gain": 0, "id": 2}], min_conflict=0.5)
    assert [s["id"] for s in verdict.detail["kept"]] == [1]


# ---- MUT 段 ----

def test_mut01_deterministic():
    assert mut_01({"x": 1.0}, seed="s") == mut_01({"x": 1.0}, seed="s")


def test_mut02_distill_transfers():
    src = Variant(vid="src", kind="seed", payload={}, capabilities=["c"], gain=2, cost=1)
    out = mut_02(src, "t", "root")
    assert out.kind == "distill" and out.capabilities == ["c"]


def test_mut03_recombine_dedup():
    assert mut_03([["a", "b"], ["b", "c"]], "root").payload["rules"] == ["a", "b", "c"]


def test_mut04_synthetic_deterministic():
    assert mut_04("seed", 3) == mut_04("seed", 3)


def test_mut05_placeholder():
    with pytest.raises(NotImplementedError):
        mut_05()


# ---- VAL 段 ----

def test_val01_comparison():
    assert val_01([True] * 4, [True] * 4).passed
    assert val_01([True] * 4, [True, False, True, False]).result == BLOCK


def test_val02_three_level_resolution():
    assert val_02("c", rules={"c": "r"}).detail["level"] == "rule"
    assert val_02("c", axioms={"c": "a"}).detail["level"] == "axiom"
    assert val_02("c").result == ESCALATE


def test_val03_no_drift():
    assert val_03(["推理", "检索"], ["推理", "检索", "蒸馏"]).passed
    assert val_03(["推理", "检索"], ["推理"]).result == BLOCK


def test_val04_prune_best():
    branches = [Variant(vid="a", kind="perturb", payload={}, steady_score=82),
                Variant(vid="b", kind="perturb", payload={}, steady_score=90)]
    assert val_04(branches).detail["winner"] == "b"
    assert val_04([]).result == BLOCK


# ---- ARC 段 ----

def test_arc01_version_autoincrement():
    led, _, _ = make_ledger()
    g = arc_01(led, {"v": 2})
    assert g.version == 2 and g.owner == "元极恒一"


def test_arc02_dual_copy(tmp_path):
    verdict = arc_02({"payload": {"v": 1}}, str(tmp_path))
    assert verdict.passed
    p = tmp_path / "primary" / "snapshot.json"
    c = tmp_path / "cold" / "snapshot.json"
    assert json.loads(p.read_text(encoding="utf-8")) == json.loads(c.read_text(encoding="utf-8"))


def test_arc03_readonly_and_unlock(tmp_path):
    p = tmp_path / "snapshot.json"
    p.write_text("{}", encoding="utf-8")
    arc_03([str(p)])
    assert stat.S_IMODE(os.stat(str(p)).st_mode) == 0o444
    arc_03([str(p)], unlock=True)
    assert stat.S_IMODE(os.stat(str(p)).st_mode) == 0o644


def test_arc04_placeholder():
    with pytest.raises(NotImplementedError):
        arc_04()


# ---- LOOP 段 ----

def test_loop01_placeholder():
    with pytest.raises(NotImplementedError):
        loop_01()


def test_loop02_defects_marked():
    led, _, _ = make_ledger()
    loop_02(led, [{"case": "f1"}])
    assert len(led.defects) == 1


def test_loop03_rollback_explicit_entry():
    led, _, _ = make_ledger()
    gen, _ = loop_03(led, {})
    assert gen.rolled_back_to == 0 and len(led.entries) == 3


# ---- 闭环编排 ----

def test_loop_full_run_locks_generation():
    loop = EvolutionLoop(baseline())
    root = loop.ledger.latest().merkle_root
    good = Variant(vid="good", kind="perturb", payload={"threshold": 0.62, "route": "local"},
                   gain=2.0, cost=1.0, capabilities=["推理", "检索", "蒸馏"],
                   base_root=root, results=[True, True, True, True])
    rep = loop.run(variants=[good])
    assert rep["status"] == "locked" and rep["generation"]["version"] == 1


def test_loop_pauses_when_steady_low():
    b = baseline()
    b["metrics"] = {"task_pass": 50}
    loop = EvolutionLoop(b)
    assert loop.run(variants=[])["status"] == "paused"


def test_loop_demo_anchors():
    loop = EvolutionLoop(baseline())
    root = loop.ledger.latest().merkle_root
    variants = [
        Variant(vid="good", kind="perturb", payload={"threshold": 0.62, "route": "local"},
                gain=2.0, cost=1.0, capabilities=["推理", "检索", "蒸馏"],
                base_root=root, results=[True, True, True, True]),
        Variant(vid="wasteful", kind="synth", payload={"threshold": 0.6, "route": "local"},
                gain=-1.0, cost=3.0, capabilities=["推理", "检索"], base_root=root),
        Variant(vid="risky", kind="recombine", payload={"axiom_change": True},
                gain=5.0, cost=1.0, capabilities=["推理", "检索"], base_root=root, high_risk=True),
        Variant(vid="orphan", kind="perturb", payload={"threshold": 0.6},
                gain=1.0, cost=1.0, capabilities=["推理", "检索"], base_root="deadbeef"),
        Variant(vid="drifter", kind="perturb", payload={"threshold": 0.61, "route": "local"},
                gain=1.0, cost=1.0, capabilities=["推理"], base_root=root),
    ]
    rep = loop.run(variants=variants)
    assert rep["status"] == "locked"
    assert rep["pool"]["vid"] == "good"
    verdicts = rep["verdicts"]
    assert any(v["op"] == "AXIOM-3" and v["result"] == BLOCK for v in verdicts)
    assert any(v["op"] == "AXIOM-2" and v["result"] == ESCALATE for v in verdicts)
    assert any(v["op"] == "AXIOM-1" and v["result"] == BLOCK for v in verdicts)
    assert any(v["op"] == "VAL-03" and v["result"] == BLOCK for v in verdicts)


def _demo_json():
    from self_evolution_operator import _cli_demo
    return _cli_demo(type("A", (), {"workdir": None})())


def test_cli_selftest_and_demo():
    import contextlib
    import io
    from self_evolution_operator import _cli_selftest, main
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = main(["selftest"])
    out = buf.getvalue()
    assert code == 0 and "FAIL" not in out and "selftest:" in out
    demo = json.loads(_demo_json())
    assert demo["status"] == "locked" and demo["locked_branch"] == "good"
