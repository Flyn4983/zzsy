#!/usr/bin/env bash
# 从 sim_env/uavsim 搬运「带出处的只读参考副本」进本仓 third_party/uavsim_ref/。
#
# 为什么存在: 用户 2026-12-27 明令「不要在 /home/shy/桌面/sim_env/ 下修改, 可以拷贝需要的文件到本项目目录」。
#   ⇒ 本脚本对源仓 **只读** (只 cp/cat, 不写不删不改), 单向搬运, 白名单显式列出。
#   ⇒ 禁止双向开发: 本仓 third_party/uavsim_ref/ 内的副本 **不作为开发对象**, 移植须改写并登记
#      docs/REUSED_OPEN_SOURCE.md §D (自有资产跨仓搬运)。
#
# 用法:
#   tools/import_uavsim_ref.sh            # 搬运 + 生成 MANIFEST.md
#   tools/import_uavsim_ref.sh --verify   # 只校验: 本地副本与 MANIFEST 记录的 sha256 是否漂移
#   SRC=/other/path tools/import_uavsim_ref.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC="${SRC:-/home/shy/桌面/sim_env}"
DST="$ROOT/third_party/uavsim_ref"

# 白名单: 路径 = 相对 $SRC 的路径; 用途见 MANIFEST 的 NOTE 表
FILES=(
  # ── 契约 (拟作双运行时唯一真源, M4/M5 的接口底) ──
  uavsim/schema/world_state.py
  uavsim/schema/events.py
  uavsim/schema/commands.py
  uavsim/schema/entity_types.py
  uavsim/schema/frame_degradation.py
  uavsim/schema/blueprint.py
  # ── 参考实现 (读语义用, 禁止原样当 M1/M2/M3 成品) ──
  uavsim/simcore/link_degradation.py
  uavsim/devices/dal.py
  uavsim/devices/rc.py
  uavsim/comms/replay.py
  uavsim/comms/replay_grid.py
  uavsim/simcore/adapters/jsbsim_aero.py
  uavsim/simcore/adapters/multirotor_fdm.py
  # ── L23 扩列 (2026-12-28): 纯 CPU numpy 参考内核"最小可跑通闭包" ──
  #   闭包 = AST 解析 scenario_world_builder + tests/bench_10v10 的传递 import ∪ 父包 __init__ ∪ 被引用的 content/ 装备 YAML。
  #   跑通实测见 docs/research/lanes/L23_uavsim_cpu_run.md; 不含 content/scenarios、vehicle_dm、*.npz/*.png (4.1 MB, 未引用)。
  uavsim/__init__.py
  uavsim/analytics/__init__.py
  uavsim/analytics/aar.py
  uavsim/analytics/grading.py
  uavsim/bridge/__init__.py
  uavsim/bridge/jsbsim_proc.py
  uavsim/client/__init__.py
  uavsim/client/godot/asset_map.py
  uavsim/comms/__init__.py
  uavsim/controls/jsbsim_command_map.py
  uavsim/director/__init__.py
  uavsim/director/behavior.py
  uavsim/director/engagement.py
  uavsim/director/engine.py
  uavsim/director/examples/ambush.yaml
  uavsim/director/perception.py
  uavsim/director/scenario_schema.py
  uavsim/env/__init__.py
  uavsim/env/em_field.py
  uavsim/env/ew.py
  uavsim/env/weather.py
  uavsim/ground/__init__.py
  uavsim/ground/backend.py
  uavsim/ground/chrono_vehicle.py
  uavsim/ground/newton_wheeled.py
  uavsim/ground/osm_city.py
  uavsim/ground/scene_presets.py
  uavsim/instructor/__init__.py
  uavsim/instructor/model_manifest.py
  uavsim/range/newton_buildings.py
  uavsim/schema/__init__.py
  uavsim/schema/specs/__init__.py
  uavsim/schema/specs/base.py
  uavsim/schema/specs/catalog.py
  uavsim/schema/specs/emplacement.py
  uavsim/schema/specs/environment.py
  uavsim/schema/specs/munition.py
  uavsim/schema/specs/personnel.py
  uavsim/schema/specs/spacecraft.py
  uavsim/schema/specs/surface_vessel.py
  uavsim/schema/specs/underwater_vehicle.py
  uavsim/schema/specs/vehicle.py
  uavsim/sensors/acoustic_physics.py
  uavsim/sensors/radar_physics.py
  uavsim/simcore/__init__.py
  uavsim/simcore/adapters/__init__.py
  uavsim/simcore/adapters/actuator_force_model.py
  uavsim/simcore/adapters/aero_table.py
  uavsim/simcore/adapters/autopilot.py
  uavsim/simcore/adapters/blast_overpressure.py
  uavsim/simcore/adapters/blast_overpressure_gpu.py
  uavsim/simcore/adapters/control_mixer.py
  uavsim/simcore/adapters/fragment_field.py
  uavsim/simcore/adapters/fragment_field_gpu.py
  uavsim/simcore/adapters/gpu_fdm.py
  uavsim/simcore/adapters/ground_vehicle.py
  uavsim/simcore/adapters/hydrodynamics.py
  uavsim/simcore/adapters/jsbsim_fdm.py
  uavsim/simcore/adapters/module_damage.py
  uavsim/simcore/adapters/module_damage_gpu.py
  uavsim/simcore/adapters/newton_rigid.py
  uavsim/simcore/adapters/penetration.py
  uavsim/simcore/adapters/respawn.py
  uavsim/simcore/adapters/rotor_aero.py
  uavsim/simcore/adapters/spacecraft.py
  uavsim/simcore/adapters/surface_vessel.py
  uavsim/simcore/building_collision.py
  uavsim/simcore/damage/__init__.py
  uavsim/simcore/damage/confidence.py
  uavsim/simcore/damage/fragment_spectra.py
  uavsim/simcore/damage/grade.py
  uavsim/simcore/damage/parameters.py
  uavsim/simcore/damage/pk.py
  uavsim/simcore/integrator.py
  uavsim/simcore/physics_lod.py
  uavsim/simcore/physics_options.py
  uavsim/simcore/ports/__init__.py
  uavsim/simcore/ports/damage_model.py
  uavsim/simcore/ports/fdm_backend.py
  uavsim/simcore/ports/force_model.py
  uavsim/simcore/ports/physics_backend.py
  uavsim/simcore/radar_options.py
  uavsim/simcore/refinement.py
  uavsim/simcore/refinement_runtime.py
  uavsim/simcore/registry.py
  uavsim/simcore/scenario_runner.py
  uavsim/simcore/scenario_world_builder.py
  uavsim/simcore/simulator.py
  uavsim/simcore/training_case.py
  uavsim/simcore/turret_state.py
  uavsim/terrain/__init__.py
  uavsim/terrain/dem.py
  uavsim/terrain/field.py
  uavsim/terrain/generators.py
  uavsim/terrain/impm.py
  uavsim/terrain/newton_terrain.py
  uavsim/terrain/tier.py
  uavsim/terrain/traction.py
  uavsim/tests/__init__.py
  uavsim/tests/bench_10v10.py
  uavsim/trajectory/__init__.py
  uavsim/trajectory/ballistics.py
  uavsim/util/__init__.py
  uavsim/util/quat_vec.py
  uavsim/util/rng.py
  uavsim/util/transform.py
  uavsim/content/vehicles/c172x_jsbsim.yaml
  uavsim/content/vehicles/f450_jsbsim.yaml
  uavsim/content/vehicles/fixed_wing_trainer.yaml
  uavsim/content/vehicles/fpv_quad.yaml
  uavsim/content/vehicles/fpv_racer.yaml
  uavsim/content/vehicles/heavy_lift.yaml
  uavsim/content/vehicles/phantom2_calibrated.yaml
  uavsim/content/vehicles/recon_quad.yaml
  uavsim/content/vehicles/scout_car.yaml
  uavsim/content/vehicles/tank_light.yaml
  uavsim/content/vehicles/ugv_apc.yaml
  uavsim/content/vehicles/ugv_tank.yaml
  uavsim/content/vehicles/ugv_wheeled.yaml
  uavsim/content/munitions/atgm.yaml
  uavsim/content/munitions/autocannon.yaml
  uavsim/content/munitions/dual_warhead_bomb.yaml
  uavsim/content/munitions/gravity_bomb.yaml
  uavsim/content/munitions/grenade.yaml
  uavsim/content/munitions/heat_warhead.yaml
  uavsim/content/munitions/incendiary.yaml
  uavsim/content/munitions/loitering_munition.yaml
  uavsim/content/munitions/mortar_bomb.yaml
  uavsim/content/munitions/rocket_unguided.yaml
  uavsim/content/personnel/infantry_squad.yaml
  uavsim/content/emplacements/aaa_emplacement.yaml
  uavsim/content/emplacements/base_depot.yaml
  uavsim/content/emplacements/mg_nest.yaml
  uavsim/content/emplacements/mortar_pit.yaml
  uavsim/content/vessels/usv_patrol.yaml
  uavsim/content/underwater_vehicles/uuv_rov.yaml
  uavsim/content/spacecraft/spacecraft_iss.yaml
  uavsim/content/environments/real_alps.yaml
  uavsim/content/environments/real_amazon.yaml
  uavsim/content/environments/real_capri.yaml
  uavsim/content/environments/real_hawaii.yaml
  uavsim/content/environments/real_sahara.yaml
  uavsim/content/environments/real_tibet.yaml
  uavsim/content/environments/real_tokyo.yaml
  uavsim/content/environments/terrain_custom_demo.yaml
  uavsim/content/environments/terrain_large.yaml
  uavsim/content/environments/terrain_plain.yaml
  uavsim/content/environments/terrain_real_denver_city.yaml
  uavsim/content/environments/terrain_realistic.yaml
  uavsim/content/environments/terrain_two_city.yaml
  uavsim/content/environments/weather_clear.yaml
  uavsim/content/blueprints/bp.fpv_patrol.yaml
  uavsim/content/blueprints/bp.fpv_strike.yaml
  uavsim/content/blueprints/bp.patrol_usv.yaml
  uavsim/content/blueprints/bp.scout_ugv.yaml
  #   ── L23 二轮补列: 已搬父包 __init__ 的次级 from-import (finder 扫 DST 反查所得) ──
  uavsim/analytics/assess.py
  uavsim/analytics/records.py
  uavsim/analytics/suggestions.py
  uavsim/analytics/visualize.py
  uavsim/bridge/mavlink.py
  uavsim/bridge/px4_sitl.py
  uavsim/comms/transport.py
  uavsim/instructor/builder.py
  uavsim/instructor/validate.py
  uavsim/sensors/degradation.py
  uavsim/sensors/ir_physics.py
  uavsim/simcore/adapters/composite_damage.py
  uavsim/simcore/adapters/ir_sensor.py
  uavsim/simcore/ports/sensor_model.py
  uavsim/terrain/copernicus.py
  uavsim/terrain/minimap.py
  #   ── L23 三轮补列: batch 纯 CPU 后端 (_NullPhysics / KinematicGroundMover, P4 CPU 回落用) ──
  uavsim/batch/__init__.py
  uavsim/batch/runner.py
  uavsim/batch/aar.py
  uavsim/batch/ai_opponent.py
  #   ── L23 四轮补列: damage_tables.yaml (消除 damage/parameters.py 回退内嵌默认值的警告) ──
  uavsim/config/damage_tables.yaml
  # ── 决策文档 (写实既往工作 / 复用与许可 / 边界决策) ──
  THIRD_PARTY_NOTICES.md
  uavsim/docs/legal/LICENSES.md
  docs/WT_FPV_alignment_audit.md
  docs/REALISM_BENCHMARK_ANALYSIS.md
  docs/VISUAL_FIDELITY_GAP_ANALYSIS.md
  docs/DEEP_REUSE_AUDIT.md
  docs/ENGINE_DECISION_UE5_VS_GODOT.md
  docs/fpv_kamikaze_design_learnings.md
  docs/trial/README.md
  uavsim/docs/adr/0001-gpu-centric-dual-mode-kernel.md
  uavsim/docs/adr/0005-scenario-script-format.md
  uavsim/docs/adr/0007-generic-proving-ground.md
  uavsim/docs/adr/0008-reuse-first-integration.md
  uavsim/docs/adr/0011-dual-track-integration-boundary.md
  uavsim/docs/adr/0012-session-checkpoint-extra-packet.md
)
# 明确排除: vendor/** (FPV-ONLINE 无许可证、KwadSim GPL-3.0、Betaflight GPL-3.0)、
#           schema/specs/** (208 KB, 暂不需要)、client/** (Godot 工程体量与美术资产)、assets/content/**。

sha() { sha256sum "$1" | awk '{print $1}'; }

if [[ "${1:-}" == "--verify" ]]; then
  MF="$DST/MANIFEST.md"
  [[ -f "$MF" ]] || MF="$ROOT/docs/research/REF_UAVSIM_MANIFEST.md"   # 副本目录不入库, 退回入仓出处
  [[ -f "$MF" ]] || { echo "无 MANIFEST, 先运行不带参数的一次"; exit 1; }
  drift=0
  while read -r f h; do
    [[ -f "$DST/$f" ]] || { echo "缺失 $f"; drift=1; continue; }
    [[ "$(sha "$DST/$f")" == "$h" ]] || { echo "漂移 $f"; drift=1; }
  done < <(grep -oE '^[-][0-9a-f]{64} [^ ]+' "$MF" | sed 's/^-//' | awk '{print $2, $1}')
  echo "verify: drift=$drift (0=与搬运时逐字节一致)  [指纹源: $MF]"
  exit "$drift"
fi

[[ -d "$SRC/uavsim" ]] || { echo "源仓不存在: $SRC"; exit 1; }

SRC_SHA="$(git -C "$SRC" rev-parse HEAD 2>/dev/null || echo '非 git 仓库')"
SRC_DIRTY="$(git -C "$SRC" status --porcelain 2>/dev/null | wc -l | tr -d ' ')"

mkdir -p "$DST"
tmp="$(mktemp)"; : > "$tmp"
n=0
for f in "${FILES[@]}"; do
  if [[ ! -f "$SRC/$f" ]]; then
    echo "跳过(源缺失): $f" | tee -a "$tmp"
    continue
  fi
  mkdir -p "$DST/$(dirname "$f")"
  cp -f "$SRC/$f" "$DST/$f"
  printf -- '-%s %s\n' "$(sha "$DST/$f")" "$f" >> "$tmp"
  n=$((n+1))
done

{
  echo "# uavsim 参考副本清单 (MANIFEST) — 只读, 不在此目录内开发"
  echo
  echo "| 项 | 值 |"
  echo "| --- | --- |"
  echo "| 来源仓库 | \`$SRC\` (工程名 \`uavsim\`) |"
  echo "| 来源提交 | \`$SRC_SHA\` |"
  echo "| 来源未提交改动文件数 | $SRC_DIRTY (**副本含工作树状态, 非纯提交态**) |"
  echo "| 搬运脚本 | \`tools/import_uavsim_ref.sh\` (可重跑; \`--verify\` 检漂移) |"
  echo "| 搬运时间 | $(date '+%F %T') |"
  echo "| 文件数 | $n |"
  echo
  echo "**sha256 (逐字节指纹, 与上方 \`-<sha> <path>\` 行一一对应):**"
  echo
  cat "$tmp"
  echo
  echo "> 完整性自证: \`sha256sum -c\` 口径 = 对本目录下逐文件 \`sha256sum\` 与本表比对;"
  echo "> 源仓若已演进, 重跑脚本即刷新本表并留下新搬运时间戳。"
} > "$DST/MANIFEST.md"
rm -f "$tmp"

# 出处入仓: third_party/**/ 被 .gitignore 排除 (既有约定: 第三方/自有跨仓副本不入库),
# 故把 MANIFEST 另存一份到被跟踪位置, 保证「副本在本地、出处在 git」审计链不断。
TRACKED="$ROOT/docs/research/REF_UAVSIM_MANIFEST.md"
{
  echo "> **本文件入仓、副本不入仓**（\`third_party/**/\` 按既有约定被 \`.gitignore\` 排除）。"
  echo "> 副本位置：\`third_party/uavsim_ref/\`（本机只读参考，不在此开发）。搬运 \`tools/import_uavsim_ref.sh\`；校验加 \`--verify\`。"
  echo "> 用途分组与使用规则：\`third_party/uavsim_ref/README.md\` 与 \`docs/REUSED_OPEN_SOURCE.md\` §E。"
  echo
  cat "$DST/MANIFEST.md"
} > "$TRACKED"

echo "搬运完成: $n 个文件 → $DST (该目录不入库, 属既有约定)"
echo "出处已入仓: $TRACKED"
echo "源仓未被写入 (脚本仅 cp 出, 从不写 SRC)。"
