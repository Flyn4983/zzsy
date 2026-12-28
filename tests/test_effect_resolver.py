"""`tools/effect_resolver.py` 的回归（§22.2 合成闸与 §16 T-B 三重断言）。

本文件**只依赖标准库**，故可在"无 GPU/无 UE/无席位/无网"的 CI 容器跑（§14.1 判据 6）。
"""
import importlib.util
import math
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("effect_resolver", ROOT / "tools" / "effect_resolver.py")
er = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(er)


def test_u_tick_monotone_and_values():
    """单调性 + 定量：§13.7 给出的 60/120/240 Hz 三个数。"""
    assert er.u_tick_ms(60) == pytest.approx(1000 / (12 ** 0.5) / 60, rel=1e-12)
    assert er.u_tick_ms(60) > er.u_tick_ms(120) > er.u_tick_ms(240)
    assert er.u_tick_ms(120) == pytest.approx(2.4056, abs=1e-3)


def test_u_meas_quadrature_and_zero():
    """不变量：其余分量为零时等于 u_tick；任一分量增大则不减。"""
    t = er.u_tick_ms(120)
    assert er.u_meas_ms(t, 0.0, 0.0, 0.0) == pytest.approx(t)
    assert er.u_meas_ms(0.0, 3.0, 4.0, 0.0) == pytest.approx(5.0)  # 3-4-5 勾股，验"方差相加"而非直接相加
    assert er.u_meas_ms(t, 1.0, 0.0, 0.0) >= er.u_meas_ms(t, 0.5, 0.0, 0.0)


def test_delta_min_is_max_of_two_gates():
    assert er.delta_min_ms(100.0, 1.0) == pytest.approx(200.0)   # 变差主导
    assert er.delta_min_ms(1.0, 10.0) == pytest.approx(30.0)     # 测量主导


@pytest.mark.parametrize("bad", [0.0, -1.0, 1e9])
def test_fail_fast_no_clamp_on_tick(bad):
    """R-TICK-01：tick 越界一律拒，**不得静默夹取**。"""
    with pytest.raises(er.ParamError):
        er.u_tick_ms(bad)


@pytest.mark.parametrize("bad", [None, -1.0, 1e6])
def test_fail_fast_no_clamp_on_uncertainty(bad):
    """R-UNC-01：不确定度缺项或越界一律拒（缺项不许用"经验值"补）。"""
    with pytest.raises(er.ParamError):
        er.u_meas_ms(2.4, bad, 0.0, 0.0)


def test_n_and_power_are_inverse():
    n = er.n_required_paired(50.0, 100.0, 0.05, 0.8)
    assert er.power_paired(50.0, 100.0, n, 0.05) >= 0.8 - 0.02
    assert er.n_required_paired(100.0, 100.0, 0.05, 0.8) < n          # 效应越大越省人
    assert er.n_required_paired(50.0, 200.0, 0.05, 0.8) > n           # 变差越大越费人


def test_reliability_n_formula():
    """既有铁律 n = ln(1−C)/ln(R)：C=0.95, R=0.99 ⇒ 299。"""
    assert er.reliability_n(0.95, 0.99) == 299


def test_granularity_gate_is_primary():
    """粒度闸（主闸）：底噪把 δ_min 抬到高于"要分辨的档位差" ⇒ 构造上看不见（§22.2）。"""
    bad = er.report(60, 60.0, 60.0, 60.0, 5.0, intended_delta=50.0)
    assert bad["binding_constraint"] == "measurement(3·u_meas)"
    assert bad["delta_min_ms"] > 50.0
    assert bad["verdict"] == "GRANULARITY_FAIL"
    good = er.report(120, 0.5, 1.0, 1.0, 80.0, intended_delta=200.0, reps_within_cell=36)
    assert good["verdict"] == "RESOLVABLE"


def test_underpowered_when_reps_below_required():
    bad = er.report(120, 0.5, 1.0, 1.0, 200.0, reps_within_cell=2)
    assert bad["n_required"] == 4 and bad["with_reps"]["verdict"] == "UNDERPOWERED"
    assert bad["verdict"] == "UNDERPOWERED"


def test_sigma_obs_includes_measurement_component():
    """观测变差 = 真实变差 ⊕ 测量随机分量（少了这项功效就虚高）。"""
    r = er.report(120, 60.0, 0.0, 0.0, 20.0)
    assert r["sigma_obs_ms"] == pytest.approx(math.hypot(20.0, r["u_meas_ms"]), abs=1e-3)


def test_power_gate_is_not_the_binding_one():
    """性质：以 δ_min 自身为效应时 n 恒为 4 ⇒ 卡结论的是粒度闸，别被功效闸骗了。"""
    for sw in (20.0, 80.0, 200.0):
        assert er.report(120, 0.0, 0.0, 0.0, sw)["n_required"] == 4


def test_missing_input_refused_by_cli():
    """Gauge R&R 先行：CLI 缺项须拒绝出数（退出码 2），不得用经验值凑。"""
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "effect_resolver.py"),
                        "--f-tick", "120"], capture_output=True, text=True)
    assert r.returncode == 2
    assert "Gauge R&R" in r.stderr


def test_cli_deterministic_bytes_and_exit_codes():
    cmd = [sys.executable, str(ROOT / "tools" / "effect_resolver.py"),
           "--f-tick", "120", "--u-sync", "0.5", "--u-display", "1.0", "--u-inject", "1.0",
           "--sigma-within", "80", "--reps", "36"]
    a = subprocess.run(cmd, capture_output=True)
    b = subprocess.run(cmd, capture_output=True)
    assert a.returncode == 0 and a.stdout == b.stdout      # 同输入同字节


def test_cli_out_of_range_is_clean_refusal_not_traceback():
    """fail-fast：越界须干净拒绝（退出码 2 + 人话），不得抛栈，也不得夹取。"""
    cmd = [sys.executable, str(ROOT / "tools" / "effect_resolver.py"),
           "--f-tick", "120", "--u-sync", "1e6", "--u-display", "1.0", "--u-inject", "1.0",
           "--sigma-within", "80"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    assert r.returncode == 2
    assert "拒绝出数" in r.stderr and "Traceback" not in r.stderr


def test_cli_granularity_fail_exits_3():
    cmd = [sys.executable, str(ROOT / "tools" / "effect_resolver.py"),
           "--f-tick", "60", "--u-sync", "60", "--u-display", "60", "--u-inject", "60",
           "--sigma-within", "5", "--intended-delta", "50"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    assert r.returncode == 3
    assert "GRANULARITY_FAIL" in r.stderr and "不许改判据" in r.stderr


def test_self_test_subcommand_green():
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "effect_resolver.py"), "--self-test"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "PASS" in r.stdout
    # 注意：不能直接查 "FAIL" 子串——GRANULARITY_FAIL 里就有；只认行首
    assert not [l for l in r.stdout.splitlines() if l.startswith("FAIL")]
