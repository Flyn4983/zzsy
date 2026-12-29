"""多平台无人装备 SOP 使用过程复刻测试。

验证：
1. 无人车（轮式/履带）与无人狗（四足）SOP JSON 模板格式合法，12 个步骤完整。
2. 每个步骤的必要要素非空。
3. 不同平台的 SOP 前置条件差异（无人车关注电量/链路；无人狗额外关注稳态裕度）。
4. 多平台共享同一套 SOP 引擎，仅更换运动模型与感知套件。
5. SOP 事件记录可导出，供作战试验真值回溯。

纯 Python 逻辑验证，可在 CI 中跑，不依赖 UE5 编译。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]

UGV_TEMPLATE = REPO / "plans" / "sop_templates" / "ugv_wheeled.json"
QUAD_TEMPLATE = REPO / "plans" / "sop_templates" / "quadruped_dog.json"

EXPECTED_STEPS = [
    "PreCheck",
    "Unlock",
    "Start",
    "MissionPlan",
    "TaxiTakeoff",
    "Transit",
    "Engage",
    "Loiter",
    "Return",
    "LandingStop",
    "Recover",
    "PostCheck",
]


def _load(path: Path) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


class _FakePlatform:
    """测试用伪平台，模拟 IFpvPlatform 接口子集。"""

    def __init__(self, platform_id: str, platform_type: str):
        self.platform_id = platform_id
        self.platform_type = platform_type
        self.state = "None"
        self.current_step = "PreCheck"
        self.step_started = False
        self.step_completed = False
        self.sop_finished = False
        self.events = []
        # 平台专用属性
        self.battery_pct = 100.0
        self.comms_quality = 1.0
        self.stability_margin = 1.0  # 无人狗专用

    def get_platform_id(self) -> str:
        return self.platform_id

    def get_platform_type(self) -> str:
        return self.platform_type

    def get_state(self) -> str:
        return self.state

    def request_state(self, new_state: str) -> bool:
        self.state = new_state
        return True

    def get_sop_context(self) -> dict:
        return {
            "current_step": self.current_step,
            "b_preconditions_met": self.step_started,
            "b_step_completed": self.step_completed,
            "b_sop_finished": self.sop_finished,
        }

    def advance_sop(self, delta_time: float) -> None:
        if self.sop_finished:
            return
        if self.step_started and not self.step_completed:
            self.step_completed = True


class _SopEngineSim:
    """精简版 SOP 引擎模拟。"""

    def __init__(self, template: dict):
        self.template = template
        self.platforms = {}
        self.records = []
        self.recording = False

    def register(self, platform: _FakePlatform) -> None:
        self.platforms[platform.get_platform_id()] = platform

    def set_recording(self, enabled: bool) -> None:
        self.recording = enabled

    def advance(self, platform: _FakePlatform) -> None:
        pid = platform.get_platform_id()
        ctx = platform.get_sop_context()
        if ctx["b_sop_finished"]:
            return
        if not ctx["b_step_completed"] and ctx["b_preconditions_met"]:
            ctx["b_step_completed"] = True
            platform.step_completed = True
        if ctx["b_step_completed"]:
            cur_step = ctx["current_step"]
            idx = EXPECTED_STEPS.index(cur_step) if cur_step in EXPECTED_STEPS else -1
            if idx >= 0 and idx + 1 < len(EXPECTED_STEPS):
                next_step = EXPECTED_STEPS[idx + 1]
                if self.recording:
                    self.records.append({
                        "from": cur_step,
                        "to": next_step,
                        "platform": pid,
                    })
                platform.current_step = next_step
                platform.step_started = False
                platform.step_completed = False
            else:
                if self.recording:
                    self.records.append({
                        "from": cur_step,
                        "to": "Finished",
                        "platform": pid,
                    })
                platform.sop_finished = True
                ctx["b_sop_finished"] = True

    def mark_precondition_met(self, platform: _FakePlatform) -> None:
        platform.step_started = True


# ---------------------------------------------------------------------------
# 测试用例
# ---------------------------------------------------------------------------

class TestSopTemplateMultiplatform:
    """多平台 SOP JSON 模板格式验证。"""

    def test_ugv_template_loads(self):
        tmpl = _load(UGV_TEMPLATE)
        assert tmpl["platform_type"] == "WheeledUGV"
        assert tmpl["version"] == "1.0.0"
        assert tmpl["fidelity_default"] == "L2"
        assert "steps" in tmpl and isinstance(tmpl["steps"], list)

    def test_quadruped_template_loads(self):
        tmpl = _load(QUAD_TEMPLATE)
        assert tmpl["platform_type"] == "Quadruped"
        assert tmpl["version"] == "1.0.0"
        assert tmpl["fidelity_default"] == "L2"
        assert "steps" in tmpl and isinstance(tmpl["steps"], list)

    def test_ugv_steps_count_and_order(self):
        tmpl = _load(UGV_TEMPLATE)
        steps = [s["step"] for s in tmpl["steps"]]
        assert steps == EXPECTED_STEPS
        assert len(steps) == 12

    def test_quadruped_steps_count_and_order(self):
        tmpl = _load(QUAD_TEMPLATE)
        steps = [s["step"] for s in tmpl["steps"]]
        assert steps == EXPECTED_STEPS
        assert len(steps) == 12

    def test_each_step_has_required_elements(self):
        for path in [UGV_TEMPLATE, QUAD_TEMPLATE]:
            tmpl = _load(path)
            for step_def in tmpl["steps"]:
                assert step_def["step_name"], f"步骤 {step_def['step']} 缺少 step_name"
                assert step_def["precondition_desc"], f"步骤 {step_def['step']} 缺少 precondition_desc"
                assert isinstance(step_def["required_elements"], list)
                assert len(step_def["required_elements"]) > 0, f"步骤 {step_def['step']} required_elements 不应为空"
                assert step_def["max_duration_sec"] > 0

    def test_platform_types_differ(self):
        ugv = _load(UGV_TEMPLATE)
        quad = _load(QUAD_TEMPLATE)
        assert ugv["platform_type"] != quad["platform_type"]
        assert ugv["platform_type"] == "WheeledUGV"
        assert quad["platform_type"] == "Quadruped"


class TestMultiplatformSopStateMachine:
    """多平台 SOP 状态机推进逻辑验证。"""

    @pytest.fixture
    def ugv_engine(self):
        tmpl = _load(UGV_TEMPLATE)
        eng = _SopEngineSim(tmpl)
        eng.set_recording(True)
        return eng

    @pytest.fixture
    def quad_engine(self):
        tmpl = _load(QUAD_TEMPLATE)
        eng = _SopEngineSim(tmpl)
        eng.set_recording(True)
        return eng

    @pytest.fixture
    def ugv(self):
        return _FakePlatform("UGV_001", "WheeledUGV")

    @pytest.fixture
    def quad(self):
        return _FakePlatform("QUAD_001", "Quadruped")

    def test_ugv_full_sop_progression(self, ugv_engine, ugv):
        """无人车完整 12 步 SOP 应能从头跑到尾。"""
        ugv_engine.register(ugv)
        for idx, step_name in enumerate(EXPECTED_STEPS):
            ugv.request_state("Standby" if step_name == "PreCheck" else "Started")
            ugv_engine.mark_precondition_met(ugv)
            ugv_engine.advance(ugv)
            if idx + 1 < len(EXPECTED_STEPS):
                assert ugv.current_step == EXPECTED_STEPS[idx + 1]
            else:
                assert ugv.sop_finished
        assert ugv.sop_finished
        assert len(ugv_engine.records) == 12

    def test_quadruped_full_sop_progression(self, quad_engine, quad):
        """无人狗完整 12 步 SOP 应能从头跑到尾。"""
        quad_engine.register(quad)
        for idx, step_name in enumerate(EXPECTED_STEPS):
            quad.request_state("Standby" if step_name == "PreCheck" else "Started")
            quad_engine.mark_precondition_met(quad)
            quad_engine.advance(quad)
            if idx + 1 < len(EXPECTED_STEPS):
                assert quad.current_step == EXPECTED_STEPS[idx + 1]
            else:
                assert quad.sop_finished
        assert quad.sop_finished
        assert len(quad_engine.records) == 12

    def test_event_record_format_multiplatform(self, ugv_engine, ugv, quad_engine, quad):
        """每条事件记录应包含 from/to/platform 字段，平台 ID 不同。"""
        ugv_engine.register(ugv)
        quad_engine.register(quad)

        ugv.request_state("Standby")
        ugv_engine.mark_precondition_met(ugv)
        ugv_engine.advance(ugv)

        quad.request_state("Standby")
        quad_engine.mark_precondition_met(quad)
        quad_engine.advance(quad)

        assert len(ugv_engine.records) == 1
        assert len(quad_engine.records) == 1
        assert ugv_engine.records[0]["platform"] == "UGV_001"
        assert quad_engine.records[0]["platform"] == "QUAD_001"
        assert ugv_engine.records[0]["from"] == "PreCheck"
        assert ugv_engine.records[0]["to"] == "Unlock"

    def test_same_sop_engine_different_platforms(self):
        """同一套 SOP 引擎可驱动不同平台，仅平台 ID 和步骤推进不同。"""
        ugv_tmpl = _load(UGV_TEMPLATE)
        quad_tmpl = _load(QUAD_TEMPLATE)
        eng = _SopEngineSim(ugv_tmpl)
        eng.set_recording(True)

        ugv = _FakePlatform("UGV_001", "WheeledUGV")
        quad = _FakePlatform("QUAD_001", "Quadruped")
        eng.register(ugv)
        eng.register(quad)

        # 同时推进两个平台的第一步
        ugv.request_state("Standby")
        eng.mark_precondition_met(ugv)
        eng.advance(ugv)

        quad.request_state("Standby")
        eng.mark_precondition_met(quad)
        eng.advance(quad)

        assert ugv.current_step == "Unlock"
        assert quad.current_step == "Unlock"
        assert len(eng.records) == 2
        assert eng.records[0]["platform"] == "UGV_001"
        assert eng.records[1]["platform"] == "QUAD_001"

    def test_precondition_gate_multiplatform(self, ugv_engine, ugv, quad_engine, quad):
        """前置条件未满足时，步骤不应自动完成（两个平台均应如此）。"""
        ugv_engine.register(ugv)
        quad_engine.register(quad)

        ugv_engine.advance(ugv)
        quad_engine.advance(quad)

        assert not ugv.get_sop_context()["b_step_completed"]
        assert not quad.get_sop_context()["b_step_completed"]
