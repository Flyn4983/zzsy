"""RunWriter：trace / events / run.log 三流分离写入器。

契约来源（各公开方法 docstring 再逐条标注条款号）:
- SPEC §1  八件套产物命名（本写入器负责 trace / events / run.log / checksums.json /
  README.stub 五件 + 条件产物 input_lag.json）。
- SPEC §4  三类日志严格分离; 必带字段; seq 写入即校验; disk_quota_gb 写前预检;
  运行中超额仅允许 abort_run（禁 truncate）; verify() 三态; parquet 后端可选。
- ARCH §15.1/§15.2  三类日志语义与五条写入纪律（①②溢出 abort, 禁静默截断）。
- ARCH §13.7  双时基 + clock_dev_us 必写（量化偏差随结论走, 不得恒写 0）。
  R-TIME-04（SPEC §7.17）: clock_dev_ms(float) → clock_dev_us（int64 微秒, 可为负）。
- ARCH §18.2  席位超时/掉线/崩溃机检事件。
- ARCH §18.5  存储预算（单条记录字节数为输入）。

纪律: 纯标准库; 不 import UE/GPU 件; 不依赖 pandas/pyarrow（parquet 为可选后端）;
记录参数用 Mapping 鸭子类型（不依赖 testbed.x）。
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from dataclasses import dataclass, field
from typing import Mapping, Optional

from .schema import (
    CHECKSUMS_FILE,
    CLOCK_DEV_FIELD,
    DIAG_LEVELS,
    EVENTS_FILE,
    INPUT_LAG_FILE,
    INPUT_LAG_PLACEHOLDER,
    README_STUB_FILE,
    RUN_LOG_FILE,
    SIM_TIME_FIELD,
    STREAM_DIAG,
    STREAM_EVENTS,
    STREAM_TRACE,
    TIMING_CONTRACTS,
    TRACE_FILE,
    TRACE_FILE_PARQUET,
    BackendUnavailableError,
    DiskQuotaError,
    RecordValidationError,
    RunLogError,
    SeqError,
    StreamSeparationError,
    canonicalize,
    check_clock_dev_us,
    check_core_fields,
    check_event_name,
    check_record,
    check_run_id,
)

_GB = 1024 ** 3

# verify() 三态（SPEC §4: 自洽 / 缺数据 / 被篡改）
STATE_OK = "self_consistent"
STATE_MISSING = "missing_data"
STATE_TAMPERED = "tampered"

# SPEC §1 八件套中非 trace 的成员; trace 单独按后端取 .jsonl/.parquet
_ARTIFACTS_NO_TRACE = (
    "manifest.json",
    "effective_config.yaml",
    EVENTS_FILE,
    RUN_LOG_FILE,
    INPUT_LAG_FILE,
    CHECKSUMS_FILE,
    README_STUB_FILE,
)


# ---------------------------------------------------------------------------
# 内部流对象：每条流只认自己的文件，互写不可能（SPEC §4 / ARCH §15.1"混用即缺陷"）
# ---------------------------------------------------------------------------
class _JsonlStream:
    """单行一条 JSON 的追加流。seq 游标在此维护（SPEC §4: 从 0 单调 +1, 从 0 起）。"""

    def __init__(self, path: str):
        self.path = path
        self.next_seq = 0          # 下一条记录的期望 seq
        self.records = 0           # 已成功写入条数
        self.bytes_written = 0     # 累计载荷字节（§18.5 配额与实测用）
        self._fh = open(path, "a", encoding="utf-8", newline="\n")

    def write_line(self, line: str) -> None:
        """追加一行（不含换行符由本方法补齐）。打开模式恒为 "a"：禁 truncate。"""
        data = (line + "\n").encode("utf-8")
        self._fh.write(line + "\n")
        self._fh.flush()           # ①②流逐条落盘意识：进程崩溃最多丢未 flush 的内存数据
        self.records += 1
        self.bytes_written += len(data)

    def close(self) -> None:
        if not self._fh.closed:
            self._fh.flush()
            self._fh.close()


class _ParquetTraceStream(_JsonlStream):
    """trace 的可选 parquet 后端（SPEC §4: 可选、缺 pyarrow 明确报错、不降级不假装）。

    实现：内存缓冲 + 关闭时整表落盘（本项目 trace 为每 run 有界量，可接受）。
    """

    def __init__(self, path: str):
        # 打开前强制依赖探测：ImportError => BackendUnavailableError，不留半成品文件
        try:
            import pyarrow  # noqa: F401  可选后端探测（本机未装 => 明确报错）
            import pyarrow.parquet  # noqa: F401
        except ImportError as exc:
            raise BackendUnavailableError(
                'parquet 后端需要 pyarrow，当前环境不可用（本机即此场景）。'
                '按 SPEC §4：明确报错、不降级为 jsonl、不假装写成功。底层错误: ' + repr(exc)
            ) from exc
        super().__init__(path)
        self._buffer: list[dict] = []

    def write_line(self, line: str) -> None:
        # 复用 jsonl 的字节计数口径（供配额与字节实测），同时缓存 dict 供落盘
        super().write_line(line)
        self._buffer.append(json.loads(line))

    def close(self) -> None:
        if self._buffer:
            import pyarrow as pa
            import pyarrow.parquet as pq
            pq.write_table(pa.Table.from_pylist(self._buffer), self.path)
            self._buffer = []
        super().close()


# ---------------------------------------------------------------------------
# verify() 结果（SPEC §4 三态）
# ---------------------------------------------------------------------------
@dataclass
class VerifyResult:
    """verify() 返回值：state ∈ {self_consistent, missing_data, tampered} + 逐项细节。"""

    state: str
    issues: list[str] = field(default_factory=list)
    details: dict = field(default_factory=dict)

    def __bool__(self) -> bool:
        return self.state == STATE_OK


@dataclass
class CompletenessResult:
    """check_run_completeness() 返回值（SPEC §1: 八件套缺一项 = run 不完整）。"""

    complete: bool
    missing: list[str] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)


def _sha256_file(path: str) -> str:
    """整文件 sha256（十六进制）。"""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# RunWriter
# ---------------------------------------------------------------------------
class RunWriter:
    """一次 run 的三类日志写入器（SPEC §4 唯一合法入口）。

    三流严格分离：trace() 只写 trace 文件、event() 只写 events.jsonl、
    diag() 只写 run.log；无任何参数能把记录改投到别的流（任务点 1）。
    构造请一律用 :meth:`open`（写前预检在 open 里做）。
    """

    # ------------------------------------------------------------------ open
    @classmethod
    def open(
        cls,
        run_id: str,
        root: str = "runs",
        *,
        backend: str = "jsonl",
        disk_quota_gb: Optional[float] = None,
        timing_contract: Optional[str] = None,
        clock_src: str = "monotonic",
        module: str = "harness",
        module_version: str = "0",
        on_exists: str = "error",
        meta: Optional[Mapping] = None,
    ) -> "RunWriter":
        """预检并创建 ``<root>/<run_id>/``，返回打开状态的写入器。

        对应 SPEC §4（disk_quota_gb 写前预检、parquet 后端可选）与 §1（目录/命名）：

        1. 校验 run_id 命名（禁时间戳/UUID）；
        2. backend 仅 {"jsonl","parquet"}；parquet 缺 pyarrow ⇒ BackendUnavailableError，
           **不降级不假装**，且报错前不落任何文件；
        3. disk_quota_gb 预检：目标分区 ``shutil.disk_usage().free`` 不足 ⇒
           DiskQuotaError **拒绝启动**（不等跑到一半才失败，§18.5）；
        4. 已存在产物默认 on_exists="error" 拒绝——不存在"重新打开即清空"的
           truncate 路径；on_exists="append" 才续写（seq 游标按已落盘尾值恢复）。
        """
        check_run_id(run_id)
        if backend not in ("jsonl", "parquet"):
            raise RecordValidationError(
                f'backend 仅允许 "jsonl"/"parquet"，实得: {backend!r}（SPEC §4）'
            )
        if timing_contract is not None and timing_contract not in TIMING_CONTRACTS:
            raise RecordValidationError(
                f"timing_contract 仅允许 {TIMING_CONTRACTS} 或 None，实得: {timing_contract!r}"
            )
        if on_exists not in ("error", "append"):
            raise RecordValidationError(
                f'on_exists 仅允许 "error"/"append"，实得: {on_exists!r}'
            )

        run_dir = os.path.join(root, run_id)
        trace_name = TRACE_FILE if backend == "jsonl" else TRACE_FILE_PARQUET

        # --- 预检 1: 依赖（parquet）。放在建目录之前，失败不留半成品。
        if backend == "parquet":
            _probe_pyarrow()

        # --- 预检 2: 配额（§18.5）。对目标目录所在分区查 free。
        probe_dir = run_dir if os.path.isdir(run_dir) else (root if os.path.isdir(root) else os.getcwd())
        cls._precheck_quota(disk_quota_gb, probe_dir)

        # --- 预检 3: 防覆盖（禁 truncate 的入口防线）
        critical = [os.path.join(run_dir, n) for n in
                    (trace_name, EVENTS_FILE, RUN_LOG_FILE, CHECKSUMS_FILE)]
        existing = [p for p in critical if os.path.exists(p)]
        if existing and on_exists == "error":
            raise RunLogError(
                f"run 目录已存在产物 {existing}；on_exists='error' 拒绝打开。"
                "禁止以重新打开的方式截断已有数据（ARCH §15.2-2 禁静默截断）。"
            )

        os.makedirs(run_dir, exist_ok=True)
        w = cls.__new__(cls)
        w._construct(
            run_id=run_id, run_dir=run_dir, backend=backend,
            disk_quota_gb=disk_quota_gb, timing_contract=timing_contract,
            clock_src=clock_src, module=module, module_version=module_version,
            meta=dict(meta or {}),
        )
        # append 模式：从已落盘尾值恢复 seq 游标，保证"从 0 单调 +1"跨重启仍成立
        for name, stream in ((trace_name, w._trace), (EVENTS_FILE, w._events)):
            tail = _tail_seq(os.path.join(run_dir, name))
            if tail is not None:
                stream.next_seq = tail + 1
        w.diag("INFO", f"run opened backend={backend} quota_gb={disk_quota_gb} "
                       f"timing_contract={timing_contract}", note="open")
        return w

    # ------------------------------------------------------------ 内部构造
    def _construct(
        self, *, run_id: str, run_dir: str, backend: str,
        disk_quota_gb: Optional[float], timing_contract: Optional[str],
        clock_src: str, module: str, module_version: str, meta: dict,
    ) -> None:
        """仅供 open() 使用；不直接调用（预检必须在流打开之前完成）。"""
        self.run_id = run_id
        self.run_dir = run_dir
        self.backend = backend
        self.timing_contract = timing_contract
        self.clock_src = clock_src
        self.module = module
        self.module_version = module_version
        self.meta = meta
        self.disk_quota_gb = disk_quota_gb
        self.quota_bytes = None if disk_quota_gb is None else int(disk_quota_gb * _GB)

        trace_name = TRACE_FILE if backend == "jsonl" else TRACE_FILE_PARQUET
        if backend == "jsonl":
            self._trace = _JsonlStream(os.path.join(run_dir, trace_name))
        else:
            self._trace = _ParquetTraceStream(os.path.join(run_dir, trace_name))
        self._events = _JsonlStream(os.path.join(run_dir, EVENTS_FILE))
        # run.log 用独立句柄、纯文本（人读），不参与任何判据（ARCH §15.1 ③）
        self._diag_fh = open(os.path.join(run_dir, RUN_LOG_FILE), "a",
                             encoding="utf-8", newline="\n")

        self._baseline: Optional[tuple[int, int]] = None    # (wall_ns, sim_time_us)
        self._input_lag_stats: Optional[dict] = None
        self._overflow = False
        self._aborted = False
        self._closed = False
        self._seq_error = False        # 一旦跳号：本 run 作废（ARCH §15.2-3）
        self._ledger: dict[str, dict] = {}   # flush() 记录的期望校验账本
        self._finalized = False

    # ------------------------------------------------------------- 配额检查
    @staticmethod
    def _precheck_quota(disk_quota_gb: Optional[float], probe_dir: str) -> None:
        """写前配额预检（SPEC §4 / ARCH §18.5）。free 不足 ⇒ DiskQuotaError 拒绝启动。"""
        if disk_quota_gb is None:
            return
        free = shutil.disk_usage(probe_dir).free
        need = int(disk_quota_gb * _GB)
        if free < need:
            raise DiskQuotaError(
                f"目标分区余量 {free / _GB:.2f} GB < 预检要求 disk_quota_gb="
                f"{disk_quota_gb} GB（目录 {probe_dir}）。按 SPEC §4 拒绝启动，"
                "不允许跑到一半才失败。"
            )

    def _quota_check_runtime(self) -> None:
        """运行中配额检查（SPEC §4 / ARCH §15.2-2）：①②超限 ⇒ 只允许 abort_run。

        禁 truncate：本方法只拒绝继续写入并把写入器置为"待中止"态，
        绝不改动/截断已落盘文件。
        """
        if self.quota_bytes is None:
            return
        used = self._trace.bytes_written + self._events.bytes_written
        if used > self.quota_bytes:
            self._overflow = True
            raise DiskQuotaError(
                f"①②流累计 {used} B 已超配额 {self.quota_bytes} B。"
                "按 SPEC §4/ARCH §15.2-2：禁止截断已有文件，唯一合法动作是 "
                "abort_run()（在缺陷表标『数据完整性失败·作废』）。"
            )

    # ----------------------------------------------------------- 核心写入
    def _compose(self, rec_in: Mapping, expect_seq: int) -> tuple[str, int]:
        """校验 + 注入 run_id/seq/clock_dev_us + 键序规整 + 序列化为一行 JSON。

        clock_dev_us 规则（任务点 3 / ARCH §13.7 / SPEC §7.17 R-TIME-04）：
        - 调用方传入 int（int64 微秒, 可为负）⇒ 原样采用, 不做任何数值变换;
        - 传 float（含整值 float）/bool/NaN/inf/字符串 ⇒ RecordValidationError 拒写
          （schema.check_clock_dev_us, 不 clamp 不折算, 与 sim_time_us 同一纪律）;
        - 调用方显式传 None ⇒ 写 null，并在 run.log 记一条 diag;
        - 键缺失 ⇒ 按 wall_ns 与 sim_time_us 相对首条记录的锚点推算为 int µs（不恒为 0）。
        """
        rec = check_record(rec_in)
        check_core_fields(rec, self.run_id, expect_seq)

        if CLOCK_DEV_FIELD in rec:
            dev = rec[CLOCK_DEV_FIELD]
            if dev is None:
                self.diag("WARN", "clock_dev_us 显式不可得，本条写 null（ARCH §13.7）",
                          module=rec.get("module", self.module), note="clock_dev_null")
            else:
                check_clock_dev_us(dev)  # 非法类型在此拒写（一个字节都不产生）
        else:
            dev = self._derive_clock_dev_us(rec["wall_ns"], rec[SIM_TIME_FIELD])

        rec.setdefault("run_id", self.run_id)
        rec["seq"] = expect_seq
        rec[CLOCK_DEV_FIELD] = dev
        rec.setdefault("clock_src", self.clock_src)
        rec.setdefault("module", self.module)
        rec.setdefault("module_version", self.module_version)
        line = json.dumps(canonicalize(rec), ensure_ascii=False, sort_keys=False,
                          separators=(",", ":"))
        return line, len(line.encode("utf-8")) + 1

    def _derive_clock_dev_us(self, wall_ns: int, sim_time_us: int) -> int:
        """按双时基推算时钟偏差（**int64 微秒**, ARCH §13.7/§15.1 + SPEC §7.17 R-TIME-04）。

        口径：dev_us = round(((wall_ns − w0) − (sim_time_us − s0)·1000) / 1000)
        - 锚点 (w0, s0) 取本 run **首条 ①② 记录**（trace/events 共享同一锚点, 由 _baseline 决定）;
        - **锚点条恒返回 int 0**（定义使然, 是 `0` 不是 `0.0`）, 其余条随漂移非零 —— 绝不"恒写 0";
        - 分子 (wall_ns−w0) 与 (sim_time_us−s0)·1000 均为纳秒差, 相减再 /1000 得微秒;
        - 返回 **int**：R-TIME-04 用整数微秒消掉记录里最后一个浮点时间量（float 进规范字节流
          会因跨 writer 末位舍入/repr 不同崩掉逐字节比对, 而重放主张靠逐字节比对撑）;
          量化误差 ≤0.5 µs, 比 u_tick=2.41 ms 小三个量级, 不引入新不确定度。
        R-TIME-01: sim_time_us 为 int 微秒, 换算到纳秒是 ×1000（原"秒"口径是 ×1e9, 别混）。
        """
        if self._baseline is None:
            self._baseline = (int(wall_ns), int(sim_time_us))
            return 0
        w0, s0 = self._baseline
        return round(((wall_ns - w0) - (sim_time_us - s0) * 1000) / 1000)

    # --------------------------------------------------------------- trace
    def trace(self, record: Mapping, *, seq: Optional[int] = None) -> int:
        """写一条 ① trace（判据相关状态）到 trace 文件；返回所用 seq。

        对应 SPEC §4 / ARCH §15.1①：丢一条 = 整 run 作废 ⇒ 必带字段缺失或 seq
        跳号都**拒绝写入并抛错**（写入即校验，不是事后）。
        seq 由写入器从 0 分配单调 +1；调用方可显式传入 seq，但与期望不符
        ⇒ SeqError（跳号即作废）。校验失败不产生任何字节。
        """
        self._guard_stream()
        try:
            line, _nbytes = self._compose(record, self._trace.next_seq)
        except SeqError:
            self._note_seq_error()
            raise
        if seq is not None and seq != self._trace.next_seq:
            self._note_seq_error()
            raise SeqError(
                f"trace seq 跳号：期望 {self._trace.next_seq}，实得 {seq!r}"
                "（ARCH §15.2-3 跳号即作废；本条未写入）"
            )
        self._trace.write_line(line)
        self._trace.next_seq += 1
        self._quota_check_runtime()
        return self._trace.next_seq - 1

    # --------------------------------------------------------------- event
    def event(self, name: str, record: Optional[Mapping] = None, *,
              seq: Optional[int] = None) -> int:
        """写一条 ② events（判据输入事件）到 events.jsonl；返回所用 seq。

        对应 SPEC §4 / ARCH §18.2：事件名沿用既有集合 InputTimeout /
        SeatDisconnected / StationStall / StationCrash / KernelAbort / ViewCulled
        （见 schema.ARCH_EVENTS），并允许自定义名（不封闭，须非空且为
        PascalCase/snake_case，schema.check_event_name）。
        事件记录与 trace 同样必带 sim_time_us/wall_ns（run_id/seq 由本方法注入，
        缺失/跳号 ⇒ 拒绝写入并抛错）。事件只进 events.jsonl，不可能进 trace。
        """
        self._guard_stream()
        check_event_name(name)
        rec = dict(record or {})
        if "event" in rec and rec["event"] != name:
            raise StreamSeparationError(
                f"event 名冲突：入参 name={name!r} 与记录内 event={rec['event']!r} 不一致"
            )
        rec["event"] = name
        try:
            line, _nbytes = self._compose(rec, self._events.next_seq)
        except SeqError:
            self._note_seq_error()
            raise
        if seq is not None and seq != self._events.next_seq:
            self._note_seq_error()
            raise SeqError(
                f"events seq 跳号：期望 {self._events.next_seq}，实得 {seq!r}"
                "（ARCH §15.2-3 跳号即作废；本条未写入）"
            )
        self._events.write_line(line)
        self._events.next_seq += 1
        self._quota_check_runtime()
        return self._events.next_seq - 1

    # ---------------------------------------------------------------- diag
    def diag(self, level: str, message: str, *, module: Optional[str] = None,
             **fields) -> None:
        """写一条 ③ diag 到 run.log（分级 DEBUG/INFO/WARN/ERROR，不进结论）。

        对应 ARCH §15.1③：丢得起；级别非法 ⇒ RecordValidationError（写入纪律，
        不是判定）。行格式：`ISO墙钟 | 级别 | 模块 | 消息 | k=v...`。
        """
        if level not in DIAG_LEVELS:
            raise RecordValidationError(
                f"diag 级别须 ∈ {DIAG_LEVELS}，实得: {level!r}（ARCH §15.1③）"
            )
        if self._diag_fh.closed:
            raise RunLogError("写入器已关闭/finalize，diag 不再可写（禁事后追加）")
        ts = time.strftime("%Y-%m-%dT%H:%M:%S")
        parts = [ts, level, module or self.module, message]
        for k in sorted(fields):
            parts.append(f"{k}={fields[k]}")
        self._diag_fh.write(" | ".join(parts) + "\n")
        self._diag_fh.flush()

    # ------------------------------------------------------------ 输入滞后
    def record_input_lag(self, stats: Mapping) -> None:
        """登记 TC_ASYNC 的 input_lag 实测统计（SPEC §1 条件产物内容, 随结论走）。

        TC_LOCKSTEP 下调用 ⇒ RecordValidationError（该契约只允许写入器自动写占位，
        不允许伪造"实测内容"）。实际落盘发生在 close()/abort_run()。
        """
        if self.timing_contract == "TC_LOCKSTEP":
            raise RecordValidationError(
                "TC_LOCKSTEP 下 input_lag.json 只允许写入器自动写占位 "
                '{"applicable": false}（SPEC §1 / ARCH §15.3 ㊾A5），不接受外部统计'
            )
        self._input_lag_stats = check_record(stats)

    # ---------------------------------------------------------------- flush
    def flush(self) -> None:
        """把三条流落盘，并记录"期望账本"（文件 sha256 + 记录数 + 首 seq）。

        对应 SPEC §4：flush() 后才能 verify()。账本以落盘字节为准；parquet
        后端的 trace 要等 close() 才成文件，close 前 verify 会按缺数据处理
        （明确暴露，不假装）。
        """
        if self._closed:
            raise RunLogError("写入器已关闭，flush 无效")
        self._trace._fh.flush()
        self._events._fh.flush()
        self._diag_fh.flush()
        self._ledger = {}
        for stream in (self._trace, self._events):
            fname = os.path.basename(stream.path)
            # 账本以磁盘为准（append 模式下文件含历史行，不能只数本次新增）
            entry = {
                "records": stream.records,
                "first_seq": stream.next_seq - stream.records,
                "sha256": None,
                "bytes": stream.bytes_written,
            }
            if fname.endswith(".jsonl") and os.path.exists(stream.path):
                with open(stream.path, "r", encoding="utf-8") as f:
                    lines = [ln for ln in f.read().splitlines() if ln.strip()]
                entry["records"] = len(lines)
                if lines:
                    try:
                        entry["first_seq"] = int(json.loads(lines[0])["seq"])
                    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
                        pass
                entry["sha256"] = _sha256_file(stream.path)
            self._ledger[fname] = entry

    # --------------------------------------------------------------- verify
    def verify(self) -> VerifyResult:
        """重算 seq 连续性 + 行数，对照 flush() 账本，返回三态（SPEC §4, 任务点 6）。

        - self_consistent：三致（行数=账本、seq 从首值连续 +1、sha256 相符）；
        - missing_data：行数少于账本或 seq 有缺口（丢数据）；
        - tampered：行数多于账本 / 行解析失败 / run_id 不符 / seq 乱序重复 /
          sha256 与账本不符（内容被改，行数与 seq 序列可保持"看似正常"）。
        判定优先级：先结构（行数/seq/run_id），后哈希；哈希不符且结构正常 ⇒ tampered。
        """
        if not self._ledger:
            if not self._closed:
                self.flush()
            else:
                # close 后 verify：以 checksums.json 为账本（first_seq 从文件首行推）
                cs_path = os.path.join(self.run_dir, CHECKSUMS_FILE)
                if not os.path.exists(cs_path):
                    raise RunLogError("verify() 需先 flush()；close 后请改用 check_run_completeness")
                with open(cs_path, "r", encoding="utf-8") as f:
                    cs = json.load(f)
                for fname, ent in cs.get("files", {}).items():
                    if fname.endswith(".jsonl"):
                        self._ledger[fname] = {"records": ent["records"], "first_seq": None,
                                               "sha256": ent["sha256"], "bytes": ent.get("bytes")}
        issues: list[str] = []
        details: dict = {}
        state = STATE_OK

        for fname, exp in self._ledger.items():
            path = os.path.join(self.run_dir, fname)
            missing_flag = False     # 结构性缺失（丢行/缺口/文件没了）
            tampered_flag = False    # 结构性篡改（多行/坏行/混入/乱序）
            hash_mismatch = False    # 哈希不符但结构可能"看似正常"（内容被改）
            if not os.path.exists(path):
                if exp["records"] > 0:
                    issues.append(f"{fname}: 文件缺失但账本记录 {exp['records']} 条")
                    missing_flag = True
            elif fname.endswith(".jsonl"):
                with open(path, "r", encoding="utf-8") as f:
                    lines = [ln for ln in f.read().splitlines() if ln.strip()]
                n = len(lines)
                if n < exp["records"]:
                    issues.append(f"{fname}: 行数 {n} < 账本 {exp['records']}（缺数据）")
                    missing_flag = True
                elif n > exp["records"]:
                    issues.append(f"{fname}: 行数 {n} > 账本 {exp['records']}（多出记录, 篡改）")
                    tampered_flag = True
                seqs: list[int] = []
                for i, ln in enumerate(lines):
                    try:
                        rec = json.loads(ln)
                    except json.JSONDecodeError:
                        issues.append(f"{fname}: 第 {i + 1} 行 JSON 解析失败（篡改）")
                        tampered_flag = True
                        continue
                    if rec.get("run_id") != self.run_id:
                        issues.append(f"{fname}: 第 {i + 1} 行 run_id={rec.get('run_id')!r}"
                                      f" ≠ {self.run_id!r}（跨 run 混入, 篡改）")
                        tampered_flag = True
                    seqs.append(rec.get("seq"))
                first_seq = exp["first_seq"]
                if first_seq is None:
                    first_seq = seqs[0] if seqs and isinstance(seqs[0], int) else 0
                expect = [first_seq + i for i in range(len(seqs))]
                if seqs != expect:
                    # seq 缺口 ⇒ 数据丢失语义；行多时的乱序 ⇒ 篡改语义（上文已置 tampered）
                    issues.append(f"{fname}: seq 不连续（非 从 {first_seq} 起 +1 步进, "
                                  f"ARCH §15.2-3 跳号即作废）")
                    if not tampered_flag:
                        missing_flag = True
                if exp.get("sha256") and _sha256_file(path) != exp["sha256"]:
                    hash_mismatch = True
            if hash_mismatch and not tampered_flag and not missing_flag:
                # 行数与 seq 序列"看似正常"但字节变了 ⇒ 内容被逐字段修改, 只能靠哈希抓
                issues.append(f"{fname}: sha256 与 flush() 账本不符（内容被篡改）")
                tampered_flag = True
            elif hash_mismatch:
                issues.append(f"{fname}: sha256 与 flush() 账本不符")
            file_state = (STATE_TAMPERED if tampered_flag
                          else STATE_MISSING if missing_flag else STATE_OK)
            state = _escalate(state, file_state)
            details[fname] = {"expected_records": exp["records"],
                              "expected_sha256": exp.get("sha256"),
                              "state": file_state}

        # 写入器内存态自检：曾跳号/曾超配额 ⇒ 该 run 已不可自洽
        if self._seq_error:
            issues.append("写入期发生过 seq 跳号，run 已作废")
            state = _escalate(state, STATE_TAMPERED)
        if self._overflow:
            issues.append("①②流曾超配额进入待中止态（ARCH §15.2-2）")
            state = _escalate(state, STATE_MISSING)
        return VerifyResult(state=state, issues=issues, details=details)

    # ------------------------------------------------------------- abort_run
    def abort_run(self, reason: str) -> None:
        """中止本 run（SPEC §4：运行中超配额等的唯一合法动作；ARCH §15.2-2）。

        语义：立即停止 ①② 写入并 finalize（产物保留供缺陷分析，**绝不截断**），
        在 run.log 记 ERROR 级 "ABORT" 供缺陷登记表候选（ARCH §15.2-5）。
        """
        if self._closed:
            return
        self._aborted = True
        self.diag("ERROR", f"run aborted: {reason}", note="abort_run")
        self._finalize(status="aborted")

    # ----------------------------------------------------------------- close
    def close(self) -> None:
        """正常收尾：写条件产物 input_lag.json、README.stub、checksums.json（SPEC §1）。

        checksums.json 记录写入器所产每个文件的 sha256 与记录数；之后所有写入
        接口关闭（禁事后追加，保证哈希闭环可复核）。
        """
        if self._closed:
            return
        self._finalize(status="closed")

    def _finalize(self, *, status: str) -> None:
        """close/abort 共用收尾。顺序：条件产物 → README → 封盘 → checksums。"""
        # 1) input_lag.json（条件产物, SPEC §1 / ARCH §15.3 ㊾A5）
        lag_written = False
        if self.timing_contract == "TC_LOCKSTEP":
            # 缺占位 = run 不完整 ⇒ 这里必须写出来
            _write_json(os.path.join(self.run_dir, INPUT_LAG_FILE), dict(INPUT_LAG_PLACEHOLDER))
            lag_written = True
        elif self.timing_contract == "TC_ASYNC":
            content = dict(self._input_lag_stats or {})
            content.setdefault("applicable", True)
            if status == "aborted":
                content.setdefault("status", "aborted_no_stats")
            _write_json(os.path.join(self.run_dir, INPUT_LAG_FILE), content)
            lag_written = True
        else:
            self.diag("WARN", "timing_contract 未提供，input_lag.json 未写——"
                              "check_run_completeness 会判不完整（SPEC §1）",
                      note="input_lag_missing")

        # 2) README.stub（人读摘要, 不参与判据, SPEC §1）
        readme = (
            f"run_id: {self.run_id}\n"
            f"status: {status}\n"
            f"backend: {self.backend}\n"
            f"timing_contract: {self.timing_contract}\n"
            f"trace_records: {self._trace.records}\n"
            f"events_records: {self._events.records}\n"
            f"trace_bytes: {self._trace.bytes_written}\n"
            f"events_bytes: {self._events.bytes_written}\n"
            f"clock_src: {self.clock_src}\n"
            f"aborted: {self._aborted}\n"
        )
        if self.meta:
            readme += "meta:\n" + "".join(
                f"  {k}: {self.meta[k]}\n" for k in sorted(self.meta))
        with open(os.path.join(self.run_dir, README_STUB_FILE), "w",
                  encoding="utf-8", newline="\n") as f:
            f.write(readme)

        # 3) 封盘（此后一切写入接口关闭 ⇒ 哈希闭环）
        self._trace.close()
        self._events.close()
        self.diag("INFO", f"finalized status={status} input_lag_written={lag_written}",
                  note="finalize")
        self._diag_fh.close()
        self._closed = True
        self._finalized = True

        # 4) checksums.json：写入器所产每个文件 sha256 + 记录数/行数（SPEC §1）
        entries: dict[str, dict] = {}
        for name in (os.path.basename(self._trace.path), EVENTS_FILE, RUN_LOG_FILE,
                     INPUT_LAG_FILE, README_STUB_FILE):
            p = os.path.join(self.run_dir, name)
            if not os.path.exists(p):
                continue
            if name.endswith(".jsonl"):
                with open(p, "r", encoding="utf-8") as f:
                    nrec = sum(1 for ln in f if ln.strip())
            elif name.endswith(".parquet"):
                nrec = self._trace.records
            elif name == INPUT_LAG_FILE:
                nrec = 1
            else:
                nrec = None
            entries[name] = {"sha256": _sha256_file(p),
                             "records": nrec,
                             "bytes": os.path.getsize(p)}
        _write_json(os.path.join(self.run_dir, CHECKSUMS_FILE),
                    {"run_id": self.run_id, "files": entries})

    # ------------------------------------------------------- 完整性机检
    @staticmethod
    def check_run_completeness(run_dir: str, *, timing_contract: Optional[str] = None,
                               verify_checksums: bool = True) -> CompletenessResult:
        """run 目录八件套完整性机检（SPEC §1：缺一项 = run 不完整, 任务点 8）。

        规则：
        - trace 允许 trace.jsonl 或 trace.parquet 二选一（两者皆无 ⇒ 缺；并存 ⇒ 问题）；
        - input_lag.json 为条件产物：TC_LOCKSTEP 必须存在且内容为 applicable=false
          占位（**缺占位即判不完整**, ARCH §15.3 ㊾A5）；TC_ASYNC 必须存在且
          applicable 不为 false；
        - verify_checksums=true 且给了 timing_contract 时，逐条复核 checksums.json
          的 sha256 与记录数（不符 ⇒ 不完整并列明，供 S3 复核）。
        """
        missing: list[str] = []
        issues: list[str] = []
        has_trace = os.path.exists(os.path.join(run_dir, TRACE_FILE))
        has_parquet = os.path.exists(os.path.join(run_dir, TRACE_FILE_PARQUET))
        if not has_trace and not has_parquet:
            missing.append("trace.jsonl|.parquet")
        elif has_trace and has_parquet:
            issues.append("trace.jsonl 与 trace.parquet 并存（后端混写嫌疑）")
        for name in _ARTIFACTS_NO_TRACE:
            if not os.path.exists(os.path.join(run_dir, name)):
                missing.append(name)

        lag_path = os.path.join(run_dir, INPUT_LAG_FILE)
        if os.path.exists(lag_path) and timing_contract is not None:
            try:
                with open(lag_path, "r", encoding="utf-8") as f:
                    lag = json.load(f)
            except (json.JSONDecodeError, OSError) as exc:
                issues.append(f"{INPUT_LAG_FILE}: 无法解析（{exc!r}）")
                lag = None
            if lag is not None:
                if timing_contract == "TC_LOCKSTEP" and lag.get("applicable") is not False:
                    issues.append("TC_LOCKSTEP 下 input_lag.json 缺 applicable=false 占位"
                                  "（SPEC §1：缺占位即判 run 不完整）")
                if timing_contract == "TC_ASYNC" and lag.get("applicable") is False:
                    issues.append("TC_ASYNC 下 input_lag.json 不应是占位（须随结论走实测内容）")

        if verify_checksums and timing_contract is not None:
            cs_path = os.path.join(run_dir, CHECKSUMS_FILE)
            if os.path.exists(cs_path):
                try:
                    with open(cs_path, "r", encoding="utf-8") as f:
                        cs = json.load(f)
                except (json.JSONDecodeError, OSError) as exc:
                    issues.append(f"{CHECKSUMS_FILE}: 无法解析（{exc!r}）")
                    cs = None
                for name, ent in (cs or {}).get("files", {}).items():
                    p = os.path.join(run_dir, name)
                    if not os.path.exists(p):
                        issues.append(f"checksums 登记的文件 {name} 实际缺失")
                        continue
                    if ent.get("sha256") != _sha256_file(p):
                        issues.append(f"{name}: sha256 与 checksums.json 不符（被篡改）")
                    if ent.get("records") is not None and name.endswith(".jsonl"):
                        with open(p, "r", encoding="utf-8") as f:
                            n = sum(1 for ln in f if ln.strip())
                        if n != ent["records"]:
                            issues.append(f"{name}: 行数 {n} ≠ checksums 登记 {ent['records']}")
        return CompletenessResult(complete=not missing and not issues,
                                  missing=missing, issues=issues)

    # ------------------------------------------------------------- 内部守卫
    def _guard_stream(self) -> None:
        """①② 流写入前置守卫：中止/关闭/跳号作废/超额待中止 一律拒写（不截断）。"""
        if self._closed or self._finalized:
            raise RunLogError("写入器已 finalize，①② 流停写（已落盘数据保留, 不截断）")
        if self._aborted:
            raise RunLogError("run 已 abort_run，①② 流停写（ARCH §15.2-2：已写 trace 不得续写）")
        if self._seq_error:
            raise SeqError("本 run 曾发生 seq 跳号，已判作废，停止 ①② 写入（ARCH §15.2-3）")
        if self._overflow:
            raise DiskQuotaError(
                "①② 流已超配额，唯一合法动作是 abort_run()（SPEC §4：禁 truncate）"
            )

    def _note_seq_error(self) -> None:
        self._seq_error = True

    # ----------------------------------------------------------- 上下文管理
    def __enter__(self) -> "RunWriter":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        if exc_type is None:
            self.close()
        else:
            self.abort_run(f"exception: {exc_type.__name__}: {exc}")
        return False


# ---------------------------------------------------------------------------
# 模块级辅助
# ---------------------------------------------------------------------------
def _escalate(cur: str, new: str) -> str:
    """三态合并优先级：tampered > missing_data > self_consistent。"""
    order = {STATE_OK: 0, STATE_MISSING: 1, STATE_TAMPERED: 2}
    return new if order[new] > order[cur] else cur


def _write_json(path: str, obj) -> None:
    """键排序确定性 JSON（同输入 ⇒ 同字节, 便于哈希复核）。"""
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=1) + "\n")


def _probe_pyarrow() -> None:
    """parquet 后端依赖探测（SPEC §4：缺 pyarrow 明确报错, 不降级不假装）。"""
    try:
        import pyarrow  # noqa: F401
    except ImportError as exc:
        raise BackendUnavailableError(
            'parquet 后端需要 pyarrow，当前环境不可用（本机即此场景）。'
            '按 SPEC §4：明确报错、不降级为 jsonl、不假装写成功。底层错误: ' + repr(exc)
        ) from exc


def _tail_seq(path: str) -> Optional[int]:
    """append 模式下取已落盘 jsonl 的最后一条 seq（恢复游标, 保证跨重启仍连续）。"""
    if not os.path.exists(path):
        return None
    last = None
    with open(path, "r", encoding="utf-8") as f:
        for ln in f:
            if ln.strip():
                last = ln
    if last is None:
        return None
    try:
        return int(json.loads(last)["seq"])
    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
        return None
