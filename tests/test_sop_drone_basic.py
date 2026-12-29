"""无人机（多旋翼）SOP 使用过程复刻基线测试。

验证：
1. SOP JSON 模板格式合法，12 个步骤完整且顺序正确。
2. 每个步骤的必要要素（required_elements）非空。
3. SOP 状态机推进逻辑：PreCheck -> Unlock -> Start -> ... -> PostCheck -> 结束。
4. 前置条件判定与平台状态兼容性。
5. SOP 事件记录可导出，供作战试验真值回溯。

不依赖 UE5 编译，纯 Python 逻辑验证，可在 CI 中跑。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SOP_TEMPLATE = REPO / "plans" / "sop_templates" / "drone_multirotor.json"

# 期望的 SOP 步骤序列（12 步）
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

# 平台状态与 SOP 步骤的兼容性映射（简化版，与 IFpvPlatform.EvaluatePrecondition 对齐）
STATE_STEP_COMPAT = {
    "PreCheck":   {"None", "Standby"},
    "Unlock":     {"Standby"},
    "Start":      {"Unlocked"},
    "MissionPlan":{"Started"},
    "TaxiTakeoff":{"Started"},
    "Transit":    {"Missioning"},
    "Engage":     {"Missioning", "Engaging"},
    "Loiter":     {"Missioning"},
    "Return":     {"Missioning", "Engaging"},
    "LandingStop":{"Returning"},
    "Recover":    {"Recovered"},
    "PostCheck":  {"Recovered"},
}


def _load_template() -> dict:
    with open(SOP_TEMPLATE, "r", encoding="utf-8") as f:
        return json.load(f)


class _FakePlatform:
    """测试用伪平台，模拟 IFpvPlatform 接口的子集。"""

    def __init__(self, platform_id: str = "DRONE_001"):
        self.platform_id = platform_id
        self.state = "None"  # EPlatformState 字符串
        self.current_step = "PreCheck"
        self.step_started = False
        self.step_completed = False
        self.sop_finished = False
        self.events = []

    def get_platform_id(self) -> str:
        return self.platform_id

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
        """模拟平台自身推进一步 SOP：若前置条件满足，标记步骤完成。"""
        if self.sop_finished:
            return
        if self.step_started and not self.step_completed:
            self.step_completed = True


class _SopEngineSim:
    """精简版 SOP 引擎模拟，用于在测试中驱动状态机推进。"""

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

        # 若当前步骤未完成且前置条件已满足，标记完成
        if not ctx["b_step_completed"] and ctx["b_preconditions_met"]:
            ctx["b_step_completed"] = True
            platform.step_completed = True

        # 若步骤完成，推进到下一步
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
                # 最后一步完成，SOP 结束，也记录一条终止事件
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

class TestSopTemplateFormat:
    """SOP JSON 模板格式验证。"""

    def test_template_loads(self):
        tmpl = _load_template()
        assert tmpl["platform_type"] == "MultiRotor"
        assert tmpl["version"] == "1.0.0"
        assert "steps" in tmpl and isinstance(tmpl["steps"], list)

    def test_steps_count_and_order(self):
        tmpl = _load_template()
        steps = [s["step"] for s in tmpl["steps"]]
        assert steps == EXPECTED_STEPS, f"步骤顺序不匹配: {steps}"
        assert len(steps) == 12

    def test_each_step_has_required_elements(self):
        tmpl = _load_template()
        for step_def in tmpl["steps"]:
            assert step_def["step_name"], f"步骤 {step_def['step']} 缺少 step_name"
            assert step_def["precondition_desc"], f"步骤 {step_def['step']} 缺少 precondition_desc"
            assert isinstance(step_def["required_elements"], list), f"步骤 {step_def['step']} required_elements 应为列表"
            assert len(step_def["required_elements"]) > 0, f"步骤 {step_def['step']} required_elements 不应为空"
            assert step_def["max_duration_sec"] > 0, f"步骤 {step_def['step']} max_duration_sec 应大于 0"

    def test_step_state_compatibility(self):
        """每个步骤的目标平台状态应在兼容性映射中有定义。"""
        tmpl = _load_template()
        for step_def in tmpl["steps"]:
            step = step_def["step"]
            assert step in STATE_STEP_COMPAT, f"步骤 {step} 缺少状态兼容性定义"


class TestSopStateMachine:
    """SOP 状态机推进逻辑验证。"""

    @pytest.fixture
    def engine(self):
        tmpl = _load_template()
        eng = _SopEngineSim(tmpl)
        eng.set_recording(True)
        return eng

    @pytest.fixture
    def drone(self):
        return _FakePlatform("DRONE_001")

    def test_initial_state(self, drone):
        assert drone.get_state() == "None"
        assert drone.current_step == "PreCheck"
        assert not drone.sop_finished

    def test_full_sop_progression(self, engine, drone):
        """完整 12 步 SOP 应能从头跑到尾，最后 sop_finished=True。"""
        engine.register(drone)

        for idx, step_name in enumerate(EXPECTED_STEPS):
            # 设置平台状态以满足该步骤前置条件
            allowed_states = STATE_STEP_COMPAT[step_name]
            drone.request_state(next(iter(allowed_states)))
            engine.mark_precondition_met(drone)
            engine.advance(drone)

            # 推进后 current_step 应已变为下一步（最后一步后 sop_finished=True）
            if idx + 1 < len(EXPECTED_STEPS):
                assert drone.current_step == EXPECTED_STEPS[idx + 1], (
                    f"步骤 {step_name} 推进后应变为 {EXPECTED_STEPS[idx+1]}，实际 {drone.current_step}"
                )
            else:
                assert drone.sop_finished, "最后一步 PostCheck 后 SOP 应结束"

        assert drone.sop_finished, "SOP 应在 12 步后结束"
        assert len(engine.records) == 12, f"应记录 12 条步骤变更，实际 {len(engine.records)}"

    def test_event_record_format(self, engine, drone):
        """每条事件记录应包含 from/to/platform 字段。"""
        engine.register(drone)
        # 只推进第一步
        drone.request_state("Standby")
        engine.mark_precondition_met(drone)
        engine.advance(drone)

        assert len(engine.records) == 1
        rec = engine.records[0]
        assert rec["from"] == "PreCheck"
        assert rec["to"] == "Unlock"
        assert rec["platform"] == "DRONE_001"

    def test_skip_without_precondition(self, engine, drone):
        """前置条件未满足时，步骤不应自动完成。"""
        engine.register(drone)
        # 不调用 mark_precondition_met，直接 advance
        engine.advance(drone)
        assert not drone.get_sop_context()["b_step_completed"], "前置条件未满足时步骤不应完成"

    def test_platform_type_is_multirotor(self):
        tmpl = _load_template()
        assert tmpl["platform_type"] == "MultiRotor"
        assert tmpl["fidelity_default"] == "L3"
