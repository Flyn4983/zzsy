"""RunWriter 三类日志写入器测试（SPEC §4/§6, ARCH §15/§18.2/§18.5/§13.7）。

全部可在"无 GPU/无 UE/无席位/无网"容器跑；只写 tmp_path，绝不往仓库根写 runs/。
"""

from __future__ import annotations

import hashlib
import json
import os
import re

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
        w.trace(_rec(sim_time_us=float("inf")))  # inf 随 float 一并出局（旧 clock_dev 用例里的这半, 拆回本位）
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
# 4) clock_dev_us：推算 / 显式 int / 显式 null+diag（任务点 3 / ARCH §13.7 /
#    SPEC §7.17 R-TIME-04：封套层 int64 微秒，写入侧只接受 int，float 一律拒）
# ---------------------------------------------------------------------------
# 四条钉子（每条带反向对照，"只有反例等于没校"，SPEC §7.12.1 ㉗ 教训）：
#   A 显式类型纪律：int 原样写出；float(含整值 12.0)/bool/NaN/inf/字符串 一律拒
#   B 派生值类型必须 int，锚点条 == 0（整数 `0` 不是 `0.0`）
#   C 有漂移双时基 ⇒ 派生非零且逐项等于手算（手算过程逐条写在测试里）
#   D 显式 None ⇒ 写 null + 一条 diag，且 diag 文案不再出现 `_ms`


def test_clock_dev_us_A_int_ok_float_and_bool_rejected(tmp_path):
    """钉子 A：显式传 12 ⇒ 原样写 12；传 12.0（"看着像整数"的 float）⇒ 必须拒。

    反向对照两向都钉：① 反例 float(含整值)/bool/NaN/inf/字符串 ⇒ 拒且**零字节**；
    ② 正例 int（含负 int64）⇒ 通过且逐字节原样（不被派生值改写、不写成 12.0）。
    """
    w = _open(tmp_path)
    # --- 反例 1：整值 float 也拒（R-TIME-04 核心纪律：float 不进规范字节流）---
    with pytest.raises(schema.RecordValidationError) as ei:
        w.trace(_rec(sim_time_us=100, clock_dev_us=12.0))
    msg = str(ei.value)
    assert "实得=" in msg and "允许域=" in msg, msg   # 错误串形状
    # --- 反例 2：bool / NaN / inf / 字符串 同样出局 ---
    for bad in (True, False, float("nan"), float("inf"), "12"):
        with pytest.raises(schema.RecordValidationError):
            w.trace(_rec(sim_time_us=100, clock_dev_us=bad))
    # events 流同一纪律（同走 _compose）
    with pytest.raises(schema.RecordValidationError):
        w.event("VideoLinkDown", _rec(clock_dev_us=12.0))
    assert _lines(tmp_path / RUN_ID / "trace.jsonl") == []      # 被拒 ⇒ 一个字节都没有
    assert _lines(tmp_path / RUN_ID / "events.jsonl") == []
    # --- 正例：int 原样写出（含负值，int64 可为负）---
    w.trace(_rec(sim_time_us=100, clock_dev_us=12))
    w.trace(_rec(sim_time_us=200, clock_dev_us=-345))
    w.close()
    raw = _lines(tmp_path / RUN_ID / "trace.jsonl")
    assert [json.loads(ln)["seq"] for ln in raw] == [0, 1]      # 拒绝不影响 seq 游标
    assert '"clock_dev_us":12' in raw[0] and '"clock_dev_us":12.0' not in raw[0]
    assert '"clock_dev_us":-345' in raw[1]


def test_clock_dev_us_B_derived_is_int_anchor_zero(tmp_path):
    """钉子 B：键缺失 ⇒ 派生值类型必须是 int（非 bool）；锚点条 == 0（整数不是 0.0）。

    反向对照：v1.0.0 实现锚点写 `0.0`、非锚点写长 float（如 5.0000000000000001e-9*…）,
    该字节级断言（`"clock_dev_us":0` 且无 `"clock_dev_us":0.0`、值里无小数点）全部抓住；
    isinstance+非 bool 断言抓住 `True`（isinstance(True, int) 为真）混进派生路径。
    """
    w = _open(tmp_path)
    # 锚点 wall 0ns @ sim 0µs；第二条墙钟走了 1.005 s、仿真走 1_000_000 µs ⇒ 漂移 +5 ms = +5000 µs
    w.trace(_rec(sim_time_us=0, wall_ns=0))
    w.trace(_rec(sim_time_us=1_000_000, wall_ns=1_005_000_000))
    w.close()
    devs = [r[schema.CLOCK_DEV_FIELD] for r in _read_jsonl(tmp_path / RUN_ID / "trace.jsonl")]
    assert devs[0] == 0 and devs[1] == 5000          # == 抓不住 0.0≡0, 类型与字节断言才钉死
    for d in devs:
        assert isinstance(d, int) and not isinstance(d, bool)
    raw = _lines(tmp_path / RUN_ID / "trace.jsonl")
    assert '"clock_dev_us":0,' in raw[0]             # 锚点是 `0`（后面接别的键）
    assert '"clock_dev_us":0.0' not in raw[0]
    assert '"clock_dev_us":5000,' in raw[1]
    # 字节级反例：clock_dev_us 的值里出现小数点/科学计数（float repr 漏进）⇒ 违 R-TIME-04
    assert not [ln for ln in raw if re.search(r'"clock_dev_us":-?\d*(?:\.\d|[eE])', ln)]


def test_clock_dev_us_C_drift_derivation_matches_handcalc(tmp_path):
    """钉子 C：有漂移的双时基 ⇒ 派生值非零、且与手算**逐项相等**（含负值与舍入）。

    派生式（SPEC §7.17 R-TIME-04）：
        dev_us = round(((wall_ns − w0) − (sim_time_us − s0)·1000) / 1000)
    锚点 (w0, s0) = 本 run 首条记录 = (10_000_000_000 ns, 3_000_000 µs)。

    手算过程（逐条, 数字全部手推——㉗ 教训："口径/分母漂移靠人读"吃过亏）：
      seq0 锚点:  wall=10_000_000_000 sim=3_000_000
            Δw=0 ns;  Δs·1000=0 ns;  (0−0)/1000=0      ⇒ 0      （锚点定义使然）
      seq1:       wall=10_100_003_000 sim=3_100_000
            Δw=100_003_000;  Δs·1000=100_000·1000=100_000_000
            差=3_000 ns;  /1000=3.0                    ⇒ 3      （墙钟超前, 正值）
      seq2:       wall=10_199_993_000 sim=3_200_000
            Δw=199_993_000;  Δs·1000=200_000_000
            差=−7_000 ns;  /1000=−7.0                  ⇒ −7     （墙钟落后, 负值）
      seq3:       wall=10_301_250_000 sim=3_300_000
            Δw=301_250_000;  Δs·1000=300_000_000
            差=1_250_000 ns;  /1000=1250.0             ⇒ 1250   （1.25 ms 级漂移）
      seq4:       wall=10_400_000_700 sim=3_400_000
            Δw=400_000_700;  Δs·1000=400_000_000
            差=700 ns;  /1000=0.7 → round             ⇒ 1      （舍入=1 ⇒ 抓住 int()截断=0
                                                                  与 float 直通=0.7 两种退化）
    （刻意避开 .5 平局（500/1500 ns）：规范把式子钉为 round(), 平局语义随其内置行为,
      本测试不依赖平局, 免得把"钉公式"变成"钉舍入约定"。）

    反向对照（函数末）：零漂移双时基（wall 严格 = sim·1000 推进）⇒ 派生值**逐个恰为 int 0**
    ⇒ 证明公式不"凭空造漂移"；与主序列的"非零、可负、舍入"合起来排除
    "恒写 0 / 只写正 / 截断 / float 直通" 四类退化实现。
    """
    handcalc = [0, 3, -7, 1250, 1]                   # 上面逐条手推的结果
    inputs = [
        (10_000_000_000, 3_000_000),                 # seq0 锚点
        (10_100_003_000, 3_100_000),                 # seq1 → +3 µs
        (10_199_993_000, 3_200_000),                 # seq2 → −7 µs
        (10_301_250_000, 3_300_000),                 # seq3 → +1250 µs
        (10_400_000_700, 3_400_000),                 # seq4 → round(0.7)=1
    ]
    w = _open(tmp_path)
    for wall, st in inputs:
        w.trace(_rec(sim_time_us=st, wall_ns=wall))  # 不传 clock_dev_us ⇒ 走派生路径
    w.close()
    devs = [r[schema.CLOCK_DEV_FIELD] for r in _read_jsonl(tmp_path / RUN_ID / "trace.jsonl")]
    assert devs == handcalc                          # 逐项相等（list 相等逐元素, 含 int 类型）
    assert all(isinstance(d, int) and not isinstance(d, bool) for d in devs)
    assert any(d != 0 for d in devs[1:])             # 派生值非零（不"恒写 0"）
    # 反向对照：零漂移 ⇒ 恰为 [0,0,0,0]（每个都是 int 0）
    w2 = _open(tmp_path / "nolag")
    for i in range(4):
        w2.trace(_rec(sim_time_us=250_000 * i, wall_ns=1_000_000_000 + 250_000 * i * 1000))
    w2.close()
    devs0 = [r[schema.CLOCK_DEV_FIELD] for r
             in _read_jsonl(tmp_path / "nolag" / RUN_ID / "trace.jsonl")]
    assert devs0 == [0, 0, 0, 0]
    assert all(isinstance(d, int) and not isinstance(d, bool) for d in devs0)


def test_clock_dev_us_D_null_writes_null_with_one_diag_no_ms_wording(tmp_path):
    """钉子 D：显式 None ⇒ 写 null + 恰一条 diag，且 diag 文案不再出现 `_ms`（改 µs 口径）。

    反向对照：显式传 int ⇒ trace 无 null、run.log 无任何 clock_dev diag
    ⇒ 证明该 diag 绑定"拿不到"语义，不是每条必打的固定模板。
    """
    w = _open(tmp_path)
    w.trace(_rec(sim_time_us=100, clock_dev_us=None))    # "确实拿不到" ⇒ null, 不假装修准过
    w.close()
    raw = _lines(tmp_path / RUN_ID / "trace.jsonl")
    assert '"clock_dev_us":null' in raw[0]
    log_lines = _lines(tmp_path / RUN_ID / "run.log")
    dev_lines = [ln for ln in log_lines if "clock_dev" in ln]
    assert len(dev_lines) == 1, dev_lines                # 恰一条 diag
    assert "clock_dev_us" in dev_lines[0]                # 新字样（µs 口径）
    assert "_ms" not in dev_lines[0], dev_lines[0]       # 反向: 旧字样 `_ms` 不得残留
    assert "clock_dev_ms" not in "\n".join(log_lines)    # run.log 全文无旧拼写残留

    # 反向对照：显式 int ⇒ 无 clock_dev diag、无 null
    w2 = _open(tmp_path / "withval")
    w2.trace(_rec(sim_time_us=100, clock_dev_us=7))
    w2.close()
    assert '"clock_dev_us":7,' in _lines(tmp_path / "withval" / RUN_ID / "trace.jsonl")[0]
    assert not [ln for ln in _lines(tmp_path / "withval" / RUN_ID / "run.log")
                if "clock_dev" in ln]


def test_schema_pins_clock_dev_us_name_and_domain():
    """schema 层钉（不经 writer）: 常量名 `clock_dev_us`、进键序表、类型校验函数允许域形状。

    反向对照：CANONICAL_FIELD_ORDER 用常量引用 ⇒ 名字钉死后键序表自动同步；
    check_clock_dev_us 正例（int/负 int/None）返回原值, 反例错误串带 实得=/允许域=。
    """
    assert schema.CLOCK_DEV_FIELD == "clock_dev_us"
    assert schema.CLOCK_DEV_FIELD in schema.CANONICAL_FIELD_ORDER
    assert schema.check_clock_dev_us(12) == 12
    assert schema.check_clock_dev_us(-345) == -345       # int64 可为负
    assert schema.check_clock_dev_us(None) is None
    for bad in (12.0, 0.0, True, False, float("nan"), float("inf"), "12"):
        with pytest.raises(schema.RecordValidationError) as ei:
            schema.check_clock_dev_us(bad)
        msg = str(ei.value)
        assert "实得=" in msg and "允许域=" in msg, msg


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


#: 与 §8 预算算式同尺：300 s × 120 Hz。不是随手取的数——S0 的 R-DOE-07 就是按这个
#: run 时长估体积的，测量尺必须和被估对象一致，否则"稳态"没有意义。
TRACE_SCALE_RECORDS = 36_000
DT_US_120 = round(1e6 / 120.0)


def trace_byte_sizes(tmp_path, n: int = TRACE_SCALE_RECORDS) -> Dict[str, int]:
    """实测 trace.jsonl 单条记录字节（jsonl 未压缩，UTF-8）。

    返回 {anchor, min, max, mode}：
    - ``anchor``：run 的第 1 条（seq=0、tick=0）⇒ **封套形状**的比对基准；
    - ``max``/``mode``：长跑稳态 ⇒ **预算**口径（seq/tick/sim_time_us/clock_dev_us 位宽涨满）。

    为什么必须两条一起给（㉚）：旧口径拿锚点条的 286 B 当预算用，而稳态是 308 B，
    于是磁盘配额闸 R-DOE-07 系统性低估 8%——低估的方向是**假通过**。
    """
    w = _open(tmp_path)
    try:
        for i in range(n):
            w.trace(_rec(sim_time_us=i * DT_US_120,
                         wall_ns=1_000_000_000 + i * 8333 + (i % 7),  # 带微漂 ⇒ clock_dev 非恒 0
                         tick=i, seat_id="S01", entity_id="U07", kind="truth",
                         module="m1_channel", module_version="0.3",
                         payload={"p_los": 0.19, "nlos_reason": "building", "q": 0.83}))
    finally:
        w.close()
    sizes = [len(ln.encode("utf-8")) for ln in _lines(tmp_path / RUN_ID / "trace.jsonl")]
    assert len(sizes) == n
    counts: Dict[int, int] = {}
    for x in sizes:
        counts[x] = counts.get(x, 0) + 1
    return {"anchor": sizes[0], "min": min(sizes), "max": max(sizes),
            "mode": max(counts.items(), key=lambda kv: kv[1])[0]}


def test_trace_record_bytes_pinned_to_s0_budget(tmp_path):
    """字节口径的**唯一真源**测试（㉚ 补的洞）。

    旧版这里只 print + ``assert 120 <= n <= 600``——那个区间宽到永不会红，于是
    R-TIME-01→R-TIME-04 两次封套改动都没惊动任何人，S0 还在拿 286 估预算。
    现在把"实测"和"消费方常数"焊在一起：封套任何改动 ⇒ 本测试红 ⇒ 必须同步常数。
    """
    from testbed.s0.doe import DEFAULT_TRACE_BYTES_PER_RECORD

    m = trace_byte_sizes(tmp_path)
    assert m["anchor"] == 283, m            # 封套形状逐字节钉（样例记录见 trace_byte_sizes）
    assert m["max"] == m["mode"], m         # 稳态：众数即上界 ⇒ 预算取 max 不留惊喜
    assert m["max"] > m["anchor"], m        # 反向：若哪天锚点条反而更长，口径得重新论证
    assert DEFAULT_TRACE_BYTES_PER_RECORD == m["max"], (
        f"预算常数 {DEFAULT_TRACE_BYTES_PER_RECORD} ≠ 实测稳态 {m['max']} ⇒ "
        "要么封套变了（改常数并同步 SPEC §8.6⑥ / ARCH §18.5 的体积算式），"
        "要么测量尺变了（TRACE_SCALE_RECORDS 须与 §8 预算算式的时长一致）")
    # 低估方向单独钉死：旧值必须**小于**实测，说明"沿用 286"确实是假通过
    assert 286 < m["max"], m
