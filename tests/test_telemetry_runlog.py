"""RunWriter 三类日志写入器测试（SPEC §4/§6, ARCH §15/§18.2/§18.5/§13.7）。

全部可在"无 GPU/无 UE/无席位/无网"容器跑；只写 tmp_path，绝不往仓库根写 runs/。
"""

from __future__ import annotations

import hashlib
import json
import os

import pytest

from testbed.telemetry import schema
from testbed.telemetry.runlog import (
    STATE_MISSING,
    STATE_OK,
    STATE_TAMPERED,
    BackendUnavailableError,
    DiskQuotaError,
    RunLogError,
    RunWriter,
    SeqError,
)

RUN_ID = "BA001__deadbeef__r0000"


def _rec(sim_time_us=0, wall_ns=1_000_000_000, **extra):
    """一条最小合法的 trace/event 记录（必带 run_id/sim_time_us/wall_ns; seq 由写入器校验）。

    R-TIME-01: sim_time_us 为 int 微秒（由 round(sim_time_s * 1_000_000) 导出）。
    """
    rec = {"run_id": RUN_ID, "sim_time_us": sim_time_us, "wall_ns": wall_ns}
    rec.update(extra)
    return rec


def _open(tmp_path, **kw):
    return RunWriter.open(RUN_ID, str(tmp_path), **kw)


def _read_jsonl(path):
    with open(path, "r", encoding="utf-8") as f:
        return [json.loads(ln) for ln in f if ln.strip()]


def _lines(path):
    with open(path, "r", encoding="utf-8") as f:
        return [ln for ln in f.read().splitlines() if ln.strip()]


def _sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


# ---------------------------------------------------------------------------
# 1) 三流严格分离（SPEC §4 / ARCH §15.1"混用即缺陷"）
# ---------------------------------------------------------------------------
def test_three_streams_strictly_separated(tmp_path):
    w = _open(tmp_path)
    for i in range(3):
        w.trace(_rec(sim_time_us=i * 100_000, tick=i))
    w.event("InputTimeout", _rec(seat_id="S1", tick=2))
    w.event("ViewCulled", _rec(seat_id="S2", count=5))
    w.diag("INFO", "module boot")
    w.diag("ERROR", "watchdog ping slow")
    w.close()

    d = tmp_path / RUN_ID
    trace = _read_jsonl(d / "trace.jsonl")
    events = _read_jsonl(d / "events.jsonl")
    log = _lines(d / "run.log")
    assert len(trace) == 3 and len(events) == 2
    assert len(log) >= 4  # 写入器自身还会记 open/finalize 等生命周期 diag
    assert any("module boot" in ln for ln in log)
    assert any("watchdog ping slow" in ln for ln in log)
    # trace 流绝无 event 键；events 流每条都有合法事件名 —— 互写不可能
    assert all("event" not in r for r in trace)
    assert [r["event"] for r in events] == ["InputTimeout", "ViewCulled"]
    # run.log 不是 JSON（人读文本），且不携带 seq（diag 不进判据）
    assert all(not ln.startswith("{") for ln in log)
    assert all('"seq"' not in ln for ln in log)
    # 每条落盘记录都带全必带字段（SPEC §4）
    for r in trace + events:
        for f in schema.REQUIRED_CORE_FIELDS:
            assert f in r


# ---------------------------------------------------------------------------
# 2) 必带字段缺失 ⇒ 拒绝写入并抛错（任务点 2）
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("drop", ["sim_time_us", "wall_ns", "run_id"])
def test_missing_required_field_rejected(tmp_path, drop):
    w = _open(tmp_path)
    bad = _rec()
    bad.pop(drop)
    with pytest.raises(schema.RecordValidationError):
        w.trace(bad)
    with pytest.raises(schema.RecordValidationError):
        w.event("StationStall", bad)
    # 拒绝 = 一个字节都不产生
    assert _lines(tmp_path / RUN_ID / "trace.jsonl") == []
    assert _lines(tmp_path / RUN_ID / "events.jsonl") == []


def test_bad_field_types_rejected(tmp_path):
    w = _open(tmp_path)
    with pytest.raises(schema.RecordValidationError):
        w.trace(_rec(wall_ns=1.5))            # wall_ns 必须是整数纳秒
    with pytest.raises(schema.RecordValidationError):
        w.trace(_rec(sim_time_us=float("nan")))  # NaN 不得进判据链
    with pytest.raises(schema.RecordValidationError):
        w.trace(_rec(sim_time_us=0.5))           # R-TIME-01: 浮点秒/非 int 一律拒写
    with pytest.raises(schema.RecordValidationError):
        w.trace(_rec(run_id="BB999__cafebabe__r0001"))  # 跨 run 混写拒绝
    w.close()


# ---------------------------------------------------------------------------
# 3) seq 从 0 单调 +1；写入即校验（SPEC §4 / ARCH §15.2-3）
# ---------------------------------------------------------------------------
def test_seq_monotonic_from_zero_and_verify_ok(tmp_path):
    w = _open(tmp_path)
    got = [w.trace(_rec(sim_time_us=i * 100_000)) for i in range(3)]
    got_e = [w.event("TakeoverAttempted", _rec()) for _ in range(2)]
    assert got == [0, 1, 2] and got_e == [0, 1]   # 每流独立从 0（未定义处: 见报告）
    w.flush()
    res = w.verify()
    assert res.state == STATE_OK and bool(res)
    w.close()


def test_seq_jump_rejected_at_write_time(tmp_path):
    """跳号在写入瞬间就被拒（不是事后发现），且跳号后本 run 停写。"""
    w = _open(tmp_path)
    w.trace(_rec())
    with pytest.raises(SeqError):
        w.trace(_rec(), seq=7)                    # 显式跳号
    with pytest.raises(SeqError):
        w.trace(_rec(seq=42))                     # 藏在记录里的跳号
    with pytest.raises(SeqError):                 # 跳号即作废：后续 ①② 一律停写
        w.trace(_rec())
    # 被拒的两条没有落盘：文件里只有最初 1 条
    assert [r["seq"] for r in _read_jsonl(tmp_path / RUN_ID / "trace.jsonl")] == [0]


def test_seq_gap_in_file_detected_by_verify(tmp_path):
    """flush 后中间行被删 ⇒ seq 缺口 ⇒ missing_data（自动检, 不靠人看）。"""
    w = _open(tmp_path)
    for i in range(3):
        w.trace(_rec(sim_time_us=i * 100_000))
    w.flush()
    p = tmp_path / RUN_ID / "trace.jsonl"
    lines = _lines(p)
    with open(p, "w", encoding="utf-8") as f:     # 删掉 seq=1 那行
        f.write(lines[0] + "\n" + lines[2] + "\n")
    res = w.verify()
    assert res.state == STATE_MISSING
    assert any("seq" in s for s in res.issues)


# ---------------------------------------------------------------------------
# 4) clock_dev_ms：推算 / 显式值 / 显式 null+diag（任务点 3 / ARCH §13.7）
# ---------------------------------------------------------------------------
def test_clock_dev_derived_not_always_zero(tmp_path):
    w = _open(tmp_path)
    # 锚点：wall 0ns @ sim 0µs；第二条：墙钟走了 1.005 s，仿真只走 1_000_000 µs ⇒ 偏差 5 ms
    w.trace(_rec(sim_time_us=0, wall_ns=0))
    w.trace(_rec(sim_time_us=1_000_000, wall_ns=1_005_000_000))
    w.close()
    devs = [r["clock_dev_ms"] for r in _read_jsonl(tmp_path / RUN_ID / "trace.jsonl")]
    assert devs[0] == 0.0                          # 锚点为 0 是定义使然
    assert abs(devs[1] - 5.0) < 1e-9               # 由双时基推算, 不恒写 0
    assert devs[0] != devs[1]


def test_clock_dev_explicit_value_preserved(tmp_path):
    w = _open(tmp_path)
    w.trace(_rec(clock_dev_ms=12.5))
    w.close()
    assert _read_jsonl(tmp_path / RUN_ID / "trace.jsonl")[0]["clock_dev_ms"] == 12.5


def test_clock_dev_null_writes_null_and_logs_diag(tmp_path):
    """确实拿不到 ⇒ 写 null 并在 run.log 记一条 diag（不得假装修准过）。"""
    w = _open(tmp_path)
    w.trace(_rec(clock_dev_ms=None))
    w.close()
    raw = _lines(tmp_path / RUN_ID / "trace.jsonl")
    assert '"clock_dev_ms":null' in raw[0]
    assert "clock_dev_ms" in (tmp_path / RUN_ID / "run.log").read_text(encoding="utf-8")


def test_clock_dev_bad_type_rejected(tmp_path):
    w = _open(tmp_path)
    with pytest.raises(schema.RecordValidationError):
        w.trace(_rec(clock_dev_ms="0"))    # 字符串数字也不行：类型不符即拒
    with pytest.raises(schema.RecordValidationError):
        w.trace(_rec(clock_dev_ms=0.0, sim_time_us=float("inf")))


# ---------------------------------------------------------------------------
# 5) 事件名：沿用 ARCH 集合 + 自定义非封闭（任务点 4 / ARCH §18.2）
# ---------------------------------------------------------------------------
def test_arch_event_names_all_accepted(tmp_path):
    w = _open(tmp_path)
    for i, name in enumerate(schema.ARCH_EVENTS):
        w.event(name, _rec(seat_id=f"S{i}", tick=i))
    w.event("custom_operator_fidget", _rec())      # 自定义 snake_case 放行
    w.close()
    names = [r["event"] for r in _read_jsonl(tmp_path / RUN_ID / "events.jsonl")]
    assert names == list(schema.ARCH_EVENTS) + ["custom_operator_fidget"]


@pytest.mark.parametrize("bad", ["", "Input Timeout", "input-timeout", "9Bad", "事件", "  "])
def test_bad_event_names_rejected(tmp_path, bad):
    w = _open(tmp_path)
    with pytest.raises(schema.RecordValidationError):
        w.event(bad, _rec())
    assert _lines(tmp_path / RUN_ID / "events.jsonl") == []


# ---------------------------------------------------------------------------
# 6) verify() 三态（任务点 6）
# ---------------------------------------------------------------------------
def test_verify_tampered_single_line_edited(tmp_path):
    """篡改一行内容（行数、seq 序列都"看似正常"）⇒ 必须报 tampered。"""
    w = _open(tmp_path)
    for i in range(3):
        w.trace(_rec(sim_time_us=i * 100_000, tick=i))
    w.flush()
    p = tmp_path / RUN_ID / "trace.jsonl"
    lines = _lines(p)
    assert '"tick":1' in lines[1]
    lines[1] = lines[1].replace('"tick":1', '"tick":999')   # 只改值, 不动 seq
    with open(p, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    res = w.verify()
    assert res.state == STATE_TAMPERED
    assert any("sha256" in s for s in res.issues)


def test_verify_tampered_line_inserted(tmp_path):
    """插入一条伪记录（行数超账本）⇒ tampered。"""
    w = _open(tmp_path)
    for i in range(2):
        w.event("SeatDisconnected", _rec(seat_id="S1"))
    w.flush()
    p = tmp_path / RUN_ID / "events.jsonl"
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(_rec(seq=2, event="ReachedPoint")) + "\n")
    res = w.verify()
    assert res.state == STATE_TAMPERED


def test_verify_missing_file_is_missing_data(tmp_path):
    w = _open(tmp_path)
    w.trace(_rec())
    w.flush()
    os.remove(tmp_path / RUN_ID / "trace.jsonl")
    res = w.verify()
    assert res.state == STATE_MISSING


# ---------------------------------------------------------------------------
# 7) 磁盘配额（SPEC §4 / ARCH §18.5）
# ---------------------------------------------------------------------------
def test_disk_quota_insufficient_refuses_start(tmp_path):
    """写前预检不足 ⇒ DiskQuotaError 拒绝启动，目录都不建（不等跑一半才炸）。"""
    with pytest.raises(DiskQuotaError):
        RunWriter.open(RUN_ID, str(tmp_path), disk_quota_gb=10 ** 6)
    assert not (tmp_path / RUN_ID).exists()


def test_runtime_overflow_only_abort_and_no_truncate(tmp_path):
    """运行中超配额：①②停写但已写数据一个字节不少；唯一出路 abort_run；禁 truncate。"""
    quota_gb = 2000 / (1024 ** 3)          # 约 2 KB, 几条记录即超
    w = _open(tmp_path, disk_quota_gb=quota_gb)
    written = 0
    with pytest.raises(DiskQuotaError):
        for _ in range(100):
            w.trace(_rec(sim_time_us=written * 100_000, note="x" * 40))
            written += 1
    p = tmp_path / RUN_ID / "trace.jsonl"
    lines_before = _lines(p)
    sha_before = _sha(p)
    assert written >= 3                     # 确实写进去了一些
    with pytest.raises(DiskQuotaError):     # 超额后继续写 ⇒ 只许 abort
        w.trace(_rec())
    w.abort_run("quota exceeded")
    # 禁 truncate / 禁篡改：abort 后文件与原样逐字节一致
    assert _lines(p) == lines_before and _sha(p) == sha_before
    assert len(_lines(p)) == len(lines_before)
    with pytest.raises(RunLogError):        # abort 后 ①② 停写（已写 trace 不得续写）
        w.trace(_rec())
    text = (tmp_path / RUN_ID / "run.log").read_text(encoding="utf-8")
    assert "ERROR" in text and "abort" in text
    assert (tmp_path / RUN_ID / "checksums.json").exists()  # abort 也留证 finalize


def test_reopen_never_truncates(tmp_path):
    """close 之后重开同一 run：默认拒绝 ⇒ 不存在"重开即清空"的 truncate 路径。"""
    w = _open(tmp_path)
    w.trace(_rec())
    w.close()
    sha = _sha(tmp_path / RUN_ID / "trace.jsonl")
    with pytest.raises(RunLogError):
        RunWriter.open(RUN_ID, str(tmp_path))
    assert _sha(tmp_path / RUN_ID / "trace.jsonl") == sha
    # 结构防线：三流句柄只以追加模式打开, 全模块无任何 truncate 调用
    from testbed.telemetry import runlog as _rl_mod
    src = open(_rl_mod.__file__, encoding="utf-8").read()
    assert ".truncate" not in src
    assert 'open(path, "a", encoding="utf-8", newline="\\n")' in src   # 流文件恒 "a"


def test_append_mode_resumes_seq_cursor(tmp_path):
    """崩溃恢复语义：append 续写 seq 接着尾值走, 不从 0 重来（跨重启仍连续）。"""
    w1 = _open(tmp_path)
    w1.trace(_rec())
    w1.trace(_rec(sim_time_us=100_000))
    w1._trace.close(); w1._events.close(); w1._diag_fh.close()   # 模拟进程中断
    w2 = RunWriter.open(RUN_ID, str(tmp_path), on_exists="append")
    assert w2.trace(_rec(sim_time_us=200_000)) == 2
    w2.close()
    assert [r["seq"] for r in _read_jsonl(tmp_path / RUN_ID / "trace.jsonl")] == [0, 1, 2]


# ---------------------------------------------------------------------------
# 8) parquet 可选后端（任务点 7：缺 pyarrow 明确报错, 不降级不假装）
# ---------------------------------------------------------------------------
def test_parquet_backend_missing_pyarrow_raises_explicit(tmp_path):
    try:
        import pyarrow  # noqa: F401
        pytest.skip("本机装有 pyarrow, 此用例专测缺依赖路径")
    except ImportError:
        pass
    with pytest.raises(BackendUnavailableError):
        RunWriter.open(RUN_ID, str(tmp_path), backend="parquet")
    d = tmp_path / RUN_ID
    assert not d.exists() or os.listdir(str(d)) == []   # 不留下任何"假装写成功"的产物
    with pytest.raises(schema.RecordValidationError):
        RunWriter.open(RUN_ID, str(tmp_path), backend="parquet2")


# ---------------------------------------------------------------------------
# 9) 八件套 / 条件产物 input_lag / checksums（任务点 8 / SPEC §1）
# ---------------------------------------------------------------------------
def _fake_x_artifacts(d):
    """manifest.json / effective_config.yaml 归 testbed.x 泳道, 测试里放占位文件。"""
    (d / "manifest.json").write_text('{"placeholder": true}\n', encoding="utf-8")
    (d / "effective_config.yaml").write_text("# placeholder\n", encoding="utf-8")


def test_lockstep_writes_input_lag_placeholder(tmp_path):
    w = _open(tmp_path, timing_contract="TC_LOCKSTEP")
    w.trace(_rec())
    w.event("ReachedPoint", _rec())
    w.close()
    lag = json.loads((tmp_path / RUN_ID / "input_lag.json").read_text(encoding="utf-8"))
    assert lag["applicable"] is False            # 占位内容（SPEC §1）
    _fake_x_artifacts(tmp_path / RUN_ID)
    res = RunWriter.check_run_completeness(str(tmp_path / RUN_ID),
                                           timing_contract="TC_LOCKSTEP")
    assert res.complete, (res.missing, res.issues)


def test_lockstep_missing_placeholder_marks_incomplete(tmp_path):
    """核心反例：LOCKSTEP 缺 {"applicable": false} 占位 ⇒ 判 run 不完整。"""
    w = _open(tmp_path, timing_contract="TC_LOCKSTEP")
    w.trace(_rec())
    w.close()
    _fake_x_artifacts(tmp_path / RUN_ID)
    os.remove(tmp_path / RUN_ID / "input_lag.json")
    res = RunWriter.check_run_completeness(str(tmp_path / RUN_ID),
                                           timing_contract="TC_LOCKSTEP")
    assert not res.complete and "input_lag.json" in res.missing


def test_tc_async_writes_actual_content(tmp_path):
    w = _open(tmp_path, timing_contract="TC_ASYNC")
    w.record_input_lag({"p95_ms": 37.5, "samples": 1200})
    w.trace(_rec())
    w.close()
    lag = json.loads((tmp_path / RUN_ID / "input_lag.json").read_text(encoding="utf-8"))
    assert lag["applicable"] is True and lag["p95_ms"] == 37.5
    with pytest.raises(schema.RecordValidationError):   # LOCKSTEP 不许塞"实测"
        _open(tmp_path / "sub", timing_contract="TC_LOCKSTEP").record_input_lag({"x": 1})


def test_checksums_record_sha_and_counts(tmp_path):
    w = _open(tmp_path, timing_contract="TC_LOCKSTEP")
    for i in range(4):
        w.trace(_rec(sim_time_us=i * 100_000))
    w.event("KernelAbort", _rec())
    w.close()
    cs = json.loads((tmp_path / RUN_ID / "checksums.json").read_text(encoding="utf-8"))
    files = cs["files"]
    assert cs["run_id"] == RUN_ID
    assert set(files) >= {"trace.jsonl", "events.jsonl", "run.log",
                          "input_lag.json", "README.stub"}
    assert files["trace.jsonl"]["records"] == 4
    assert files["events.jsonl"]["records"] == 1
    for name, ent in files.items():
        assert ent["sha256"] == _sha(tmp_path / RUN_ID / name)


# ---------------------------------------------------------------------------
# 10) 命名规范 + 单条字节实测（SPEC §1 / §18.5 存储预算输入）
# ---------------------------------------------------------------------------
def test_timestamp_run_id_rejected(tmp_path):
    for bad in ["run-2026-12-28", "BA001__deadbeef", "550e8400__uuid"]:
        with pytest.raises(schema.RecordValidationError):
            RunWriter.open(bad, str(tmp_path))


def test_trace_record_byte_size_measured(tmp_path, capsys):
    """实测单条 trace 记录字节数（含典型判据字段）, 供 §18.5 替换 200 B 估算。"""
    w = _open(tmp_path)
    w.trace(_rec(tick=42, seat_id="S01", entity_id="U07", kind="truth",
                 module="m1_channel", module_version="0.3",
                 payload={"p_los": 0.19, "nlos_reason": "building", "q": 0.83}))
    w.close()
    raw = _lines(tmp_path / RUN_ID / "trace.jsonl")[0]
    n = len(raw.encode("utf-8"))
    print(f"\nTRACE_RECORD_BYTES={n}")
    assert 120 <= n <= 600
