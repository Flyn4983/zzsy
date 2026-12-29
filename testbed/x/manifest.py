"""确定性 manifest：命名 / 必带字段 / run 目录物化（SPEC §1 + §3.6/§3.7）。

命名（SPEC §1，不得含墙钟）：
    ``run_id = {batch_id}__{cell_id}__r{rep:04d}``，``cell_id`` = 因子格
    canonical JSON 的 sha256 前 8 位；禁止时间戳/UUID。

manifest 必带字段（SPEC §3.6/§3.7 + §7.17 R-MAN-02）：
    ``registry_version spec_version params_hash module_digests git_sha seed_ctx
    scenario_sample_seed reps_per_cell batch_class rep_variance_source
    run_overrides[] plan_ref``。
    ``reps_per_cell`` 与 ``scenario_sample_seed`` 是两个独立字段（§20.6），
    本模块分别校验、绝不互相顶替。
    ``plan_ref`` 只有两种合法形态：指认计划
    ``{"batch_id","doe_hash","plan_hash","cell_id"}``（hash 须 64 位小写 hex），
    或显式承认计划外 ``{"origin":"ad_hoc","reason":"<非空>"}``；
    省略/``None``/``{}``/混合形态一律拒。

    R-MAN-02/03 理由（SPEC §7.17 压缩）：S0 产 doe_hash/plan_hash 而 run 侧不认
    ⇒ 计划↔run 断链——同一 params_hash 可能来自两份不同的 doe.yaml（DoE 里还有
    非因子的钉住/试次/豁免配置），事后无法反查数据出自哪份计划。故每个 run 必须
    指认计划、或显式承认 ad-hoc 并写理由（显式可审计，fail-fast 不静默）。
    ``plan_ref`` 是**溯源不是配置**：不进 ``params_hash``，但必进
    ``manifest_canonical_bytes`` 输出。

规则号（反查索引，对应各抛出点）：
    ``R-NAM-01/02/03`` 命名；``R-SEP-01`` reps/seed 独立；``R-VRV-01``
    rep_variance_source 枚举；``R-MAN-01`` 必带字段为空；``R-MAN-02``
    plan_ref 形态违规（漏传/None/{}/键集缺或多/形态混用/hash 非 64 位小写
    hex/batch_id 或 cell_id 形违规/ad_hoc reason 去空白为空）；``R-MAN-03``
    plan_ref 与 run_id 交叉不一致（batch 前缀或 cell8 段对不上，错误串同给
    两个实得值，可一眼分辨"计划指错"与"run_id 拼错"）；``R-IO-01/02``
    物化 IO 闸。

``git_sha`` 取 ``git rev-parse HEAD``；取不到写 ``"unknown"``，不编造。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import yaml

from .assembly import EffectiveConfig
from .errors import ParamError
from .registry import SPEC_VERSION, Registry

#: 重复方差来源允许域（SPEC §3.7）
REP_VARIANCE_SOURCES = ("rng_streams_and_scenario", "rng_streams_only",
                        "scenario_only")

_RUN_ID_RE = re.compile(r"^(B[A-Z]\d{3})__([0-9a-f]{8})__r(\d{4})$")

#: plan_ref 形态（SPEC §7.17 R-MAN-02）：指认计划须四键齐备、承认计划外须恰两键
_PLAN_REF_PLAN_KEYS = frozenset({"batch_id", "doe_hash", "plan_hash", "cell_id"})
_PLAN_REF_ADHOC_KEYS = frozenset({"origin", "reason"})
_HEX64_RE = re.compile(r"[0-9a-f]{64}")     # doe_hash/plan_hash（§8.4 sha256 出形）
_CELL8_RE = re.compile(r"[0-9a-f]{8}")      # cell_id 前 8 位（§1）
_BATCH_ID_RE = re.compile(r"B[A-Z]\d{3}")   # batch_id（§1）

#: 必带参数哨兵：漏传 plan_ref ⇒ 可诊断的 ParamError(R-MAN-02)，而非裸 TypeError
_PLAN_REF_UNSET = object()


def get_git_sha(cwd: "str | Path" = ".") -> str:
    """取当前 git SHA（``git rev-parse HEAD``）；任何失败 ⇒ ``"unknown"``。

    纪律：宁可 ``unknown``，不许编造。
    """
    try:
        r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(cwd),
                           capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    sha = (r.stdout or "").strip()
    if r.returncode != 0 or not re.fullmatch(r"[0-9a-f]{7,40}", sha):
        return "unknown"
    return sha


def cell_id_of(cell: dict) -> str:
    """因子格哈希前 8 位（SPEC §1）：对 ``sorted(cell.items())`` 取
    sha256(canonical JSON)[:8]。"""
    blob = json.dumps(sorted(cell.items(), key=lambda kv: str(kv[0])),
                      ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:8]


def make_run_id(batch_id: str, cell: dict, rep: int) -> str:
    """``{batch_id}__{cell_id}__r{rep:04d}``（SPEC §1；rep 从 0，禁时间戳/UUID）。"""
    if not isinstance(batch_id, str) or not re.fullmatch(r"B[A-Z]\d{3}", batch_id):
        raise ParamError("R-NAM-01", "<batch_id>",
                         "batch_id 须为 B<组别字母><3位序号>", batch_id,
                         "B[A-Z]\\d{3}")
    if not isinstance(rep, int) or isinstance(rep, bool) or rep < 0:
        raise ParamError("R-NAM-02", "<rep>", "rep 必须是非负整数(从 0)", rep,
                         "int >= 0")
    return f"{batch_id}__{cell_id_of(cell)}__r{rep:04d}"


def check_run_id(run_id: str) -> None:
    """run_id 命名反查（CI 用）：必须匹配 §1 模式；违规抛 ParamError。"""
    if not _RUN_ID_RE.match(run_id):
        raise ParamError("R-NAM-03", "<run_id>",
                         "run_id 命名违规（禁时间戳/UUID）", run_id,
                         "{batch_id}__{cell_id8}__r{rep:04d}")


def _validate_plan_ref(plan_ref: object):
    """plan_ref 形态校验（R-MAN-02）：指认计划返回 ``(batch_id, cell_id)``，
    承认 ad_hoc 返回 ``None``；其余形态一律拒。"""
    allowed = ('指认计划 {"batch_id","doe_hash","plan_hash","cell_id"}（hash 须 '
               '64 位小写 hex）或承认计划外 {"origin":"ad_hoc","reason":"<非空>"}')
    if plan_ref is _PLAN_REF_UNSET:
        raise ParamError("R-MAN-02", "<plan_ref>",
                         "plan_ref 必带：要么指认计划，要么显式承认 ad_hoc+reason"
                         "（不许省略）", "<未传>", allowed)
    if not isinstance(plan_ref, dict) or not plan_ref:
        raise ParamError("R-MAN-02", "<plan_ref>",
                         "plan_ref 须为非空映射（None/{}/非映射一律拒）",
                         plan_ref, allowed)
    keys = set(plan_ref)
    if keys == _PLAN_REF_PLAN_KEYS:
        for hk in ("doe_hash", "plan_hash"):
            hv = plan_ref[hk]
            if not (isinstance(hv, str) and _HEX64_RE.fullmatch(hv)):
                raise ParamError("R-MAN-02", f"<plan_ref>/{hk}",
                                 "doe_hash/plan_hash 须为 64 位小写 hex"
                                 "（S0 §8.4 sha256 出形，长度/大写/非 hex 均拒）",
                                 hv, "[0-9a-f]{64}")
        bid = plan_ref["batch_id"]
        if not (isinstance(bid, str) and _BATCH_ID_RE.fullmatch(bid)):
            raise ParamError("R-MAN-02", "<plan_ref>/batch_id",
                             "batch_id 形违规（§1）", bid, "B[A-Z]\\d{3}")
        cid = plan_ref["cell_id"]
        if not (isinstance(cid, str) and _CELL8_RE.fullmatch(cid)):
            raise ParamError("R-MAN-02", "<plan_ref>/cell_id",
                             "cell_id 须为 8 位小写 hex（§1 sha256 前 8 位）",
                             cid, "[0-9a-f]{8}")
        return bid, cid
    if keys == _PLAN_REF_ADHOC_KEYS:
        origin = plan_ref["origin"]
        if origin != "ad_hoc":
            raise ParamError("R-MAN-02", "<plan_ref>/origin",
                             "非计划形态下 origin 只许字面量 ad_hoc（不猜语义）",
                             origin, ("ad_hoc",))
        reason = plan_ref["reason"]
        if not (isinstance(reason, str) and reason.strip()):
            raise ParamError("R-MAN-02", "<plan_ref>/reason",
                             "ad_hoc 必须带非空 reason（None/空串/纯空白＝静默，"
                             "与 fail-fast 不容）", reason,
                             "str 且去空白后非空")
        return None
    raise ParamError(
        "R-MAN-02", "<plan_ref>",
        f"plan_ref 键集不符（只此两种形态，缺={sorted(_PLAN_REF_PLAN_KEYS - keys)} "
        f"多={sorted(keys - _PLAN_REF_PLAN_KEYS - _PLAN_REF_ADHOC_KEYS)}）",
        sorted(keys), allowed)


def _cross_check_plan_ref(ref, run_id: str) -> None:
    """R-MAN-03 交叉机检（本条的价值所在）：指认计划的 plan_ref 必须与 run_id
    自洽——batch 前缀、cell8 段逐一比对；``ref is None``（ad_hoc 形态，无对照
    键）跳过。调用前 run_id 已过 :func:`check_run_id`、ref 已过
    :func:`_validate_plan_ref`。

    错误串同时给出**两个实得值**，评审一眼分辨"计划指错"还是"run_id 拼错"。
    """
    if ref is None:
        return
    rid_batch, rid_cell8, _rep = _RUN_ID_RE.match(run_id).groups()
    if ref[0] != rid_batch:
        raise ParamError("R-MAN-03", "<plan_ref.batch_id>",
                         "plan_ref.batch_id ≠ run_id 的 batch 前缀（据此一眼分辨"
                         "『计划指错』还是『run_id 拼错』）",
                         {"plan_ref.batch_id": ref[0], "run_id.batch前缀": rid_batch},
                         "plan_ref.batch_id == run_id.batch前缀")
    if ref[1] != rid_cell8:
        raise ParamError("R-MAN-03", "<plan_ref.cell_id>",
                         "plan_ref.cell_id ≠ run_id 的 cell8 段（据此一眼分辨"
                         "『计划指错』还是『run_id 拼错』）",
                         {"plan_ref.cell_id": ref[1], "run_id.cell8段": rid_cell8},
                         "plan_ref.cell_id == run_id.cell8段")


def build_manifest(eff: EffectiveConfig, *, run_id: str,
                   plan_ref: object = _PLAN_REF_UNSET, seed_ctx: object,
                   scenario_sample_seed: int, reps_per_cell: int,
                   batch_class: str, rep_variance_source: str,
                   registry: Registry = None,
                   git_sha: str = None) -> dict:
    """组装 manifest 字典（SPEC §3.6/§3.7 全必带字段，缺任一键即 ParamError）。

    - ``params_hash`` 只含 L1–L3（R-L4-02：L4 单独进 ``run_overrides[]``）。
    - ``reps_per_cell`` 与 ``scenario_sample_seed`` 各自独立校验（R-SEP-01），
      值类型/必填缺一不可，绝不混用。
    - ``plan_ref`` **必带**（R-MAN-02，漏传抛可诊断 ParamError 而非 TypeError）：
      指认计划或显式承认 ad_hoc，二选一；指认计划时与 ``run_id`` 交叉机检
      （R-MAN-03）。它是溯源不是配置：不进 ``params_hash``，但进 manifest
      与 canonical bytes。
    """
    reg = registry or eff.registry
    # R-SEP-01: reps_per_cell 与 scenario_sample_seed 是两个独立字段
    for name, val in (("reps_per_cell", reps_per_cell),
                      ("scenario_sample_seed", scenario_sample_seed)):
        if val is None:
            raise ParamError("R-SEP-01", f"m6_harness.{name}",
                             f"{name} 必带（与另一个字段不可互相顶替）",
                             val, "非空 int")
        if not isinstance(val, int) or isinstance(val, bool):
            raise ParamError("R-SEP-01", f"m6_harness.{name}",
                             f"{name} 必须是 int", val, "int")
    if rep_variance_source not in REP_VARIANCE_SOURCES:
        raise ParamError("R-VRV-01", "m6_harness.rep_variance_source",
                         "rep_variance_source 枚举外", rep_variance_source,
                         REP_VARIANCE_SOURCES)
    check_run_id(run_id)
    ref = _validate_plan_ref(plan_ref)      # R-MAN-02 形态（漏传/None/{}/混形态均拒）
    _cross_check_plan_ref(ref, run_id)      # R-MAN-03 与 run_id 交叉机检
    manifest = {
        "run_id": run_id,
        # R-MAN-02: 计划↔run 溯源（不进 params_hash，进 canonical bytes）
        "plan_ref": plan_ref,
        "spec_version": SPEC_VERSION,           # SPEC §0/§7（改接口须升此值）
        "registry_version": reg.registry_version,
        "params_hash": eff.params_hash(),
        # R-HSH-02: presentation 档逐键留痕 + 单独哈希，但**不参与** config/params 哈希
        "presentation": eff.presentation_values,
        "presentation_hash": eff.presentation_hash(),
        "module_digests": reg.module_digests(),
        "git_sha": git_sha if git_sha is not None else get_git_sha(),
        "seed_ctx": seed_ctx,
        "scenario_sample_seed": scenario_sample_seed,
        "reps_per_cell": reps_per_cell,
        "rep_variance_source": rep_variance_source,
        "batch_class": batch_class,
        # R-L4-02: L4 不进哈希，逐条带 reason 单独落
        "run_overrides": [o.to_dict() for o in eff.run_overrides],
    }
    missing = [k for k, v in manifest.items() if v is None]
    if missing:
        raise ParamError("R-MAN-01", "<manifest>",
                         "manifest 必带字段为空", missing,
                         sorted(manifest))
    return manifest


def manifest_canonical_bytes(manifest: dict) -> bytes:
    """manifest 的确定性字节：键排序、无注释、无 None、UTF-8、LF（同 R-CAN-01）。"""
    def strip_none(d):
        return {k: strip_none(v) if isinstance(v, dict) else v
                for k, v in d.items() if v is not None}
    blob = json.dumps(strip_none(manifest), sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"))
    return blob.encode("utf-8")


def materialize_run(runs_dir: "str | Path", manifest: dict,
                    eff: EffectiveConfig) -> Path:
    """把一次 run 的 manifest + 生效配置快照写进 ``runs/<run_id>/``。

    写序（防"半个 run"）：临时目录 ``.<run_id>.tmp`` → 逐文件 fsync →
    ``os.replace`` 原子入位。本波只落 ``manifest.json`` 与
    ``effective_config.yaml`` 两件；trace/events/run.log/checksums 属
    telemetry 泳道（SPEC §1 八件套的其余成员），由其写入同一目录。
    """
    run_id = manifest["run_id"]
    check_run_id(run_id)
    runs = Path(runs_dir)
    runs.mkdir(parents=True, exist_ok=True)
    tmp = runs / f".{run_id}.tmp"
    final = runs / run_id
    if tmp.exists():
        raise ParamError("R-IO-01", f"runs/{run_id}",
                         "临时目录残留，先清理再写", str(tmp), "不存在")
    tmp.mkdir(parents=True)
    try:
        _fsync_write(tmp / "manifest.json",
                    json.dumps(manifest, sort_keys=True, ensure_ascii=False,
                               indent=2).replace("\r\n", "\n") + "\n")
        _fsync_write(tmp / "effective_config.yaml",
                     yaml.safe_dump(eff.to_effective_config_dict(),
                                    sort_keys=True, allow_unicode=True,
                                    default_flow_style=False, width=10**6))
        _fsync_write(tmp / "manifest.created_utc",
                     datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") + "\n")
        if final.exists():
            raise ParamError("R-IO-02", f"runs/{run_id}",
                             "run 目录已存在（run_id 命名不得含墙钟，同 id 不可覆写）",
                             str(final), "不存在")
        tmp.rename(final)
    except Exception:
        # 失败不留半个 run：整体删临时目录
        for p in sorted(tmp.glob("*"), reverse=True):
            p.unlink()
        tmp.rmdir()
        raise
    return final


def _fsync_write(path: Path, text: str) -> None:
    """写文件并 fsync（行尾统一 LF）。"""
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
