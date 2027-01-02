# FPV War — §36 平台在局化机检 (EXECUTION_LOG §36)
#
# 钉"接线真实存在且形状正确": registry JSON→C++ 装载器字段映射、灰盒部件网格+
# 碰撞壳唯一(防爆点按组件重复计伤)、IFpvDamageable(MinimalAPI) 桥接、部件摧毁
# PhysicsOnly 抛件、自持积分单位换算(米→cm 首版漏乘致 8cm/2s 蠕滞)、GameMode
# env 闸+manifest 缺失降级、装配体初始化不得覆写 registry 逐件参数、根部件接线。
# manifest↔registry 交叉钉 platform_id 存在性 + 无人狗(Quadruped)缺口显式登记。
# 运行证据走 UE 冒烟 [PLAT]/[PLAT-TRACE]/[PLAT-ZAP] 日志 grep (另录)。
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
LOADER_H = REPO / "Source" / "FPVWar" / "Platform" / "FpvPlatformAssetLoader.h"
LOADER = REPO / "Source" / "FPVWar" / "Platform" / "FpvPlatformAssetLoader.cpp"
HDR = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.h"
SRC = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.cpp"
BASE = REPO / "Source" / "FPVWar" / "Platform" / "FpvPlatformBase.cpp"
GM = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"
MANIFEST = REPO / "plans" / "scenarios" / "platforms_infield_default.json"
REGISTRY = REPO / "plans" / "scenarios" / "platform_asset_registry.json"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestAssetLoader:
    def test_loader_public_api(self):
        """registry 首次进 C++ 消费链: 静态装载器按 platform_id 抽一条装配 FPlatformAssetConfig。"""
        h = _read(LOADER_H)
        assert "static bool LoadPlatform" in h
        assert "FPlatformAssetConfig" in h

    def test_per_part_field_mapping(self):
        """逐件字段全映射 (新装备改 registry 即生效, 不改代码口径的物质基础)。"""
        s = _read(LOADER)
        for f in ("component_id", "component_type", "parent_part_id",
                  "max_damage", "is_critical", "is_movable", "root_part_id"):
            assert f in s, f"装载器缺字段映射: {f}"
        assert 'TryGetBoolField(TEXT("is_critical")' in s   # §36 毁伤判定的源头字段
        assert "C.MaxDamage = static_cast<float>(D)" in s

    def test_enum_reverse_lookup_by_name(self):
        """枚举词按名反查 UEnum: 新增枚举值零改动 (词表扩展口径同 §33)。"""
        s = _read(LOADER)
        assert "StaticEnum" in s


class TestCombatPlatform:
    def test_class_is_damageable_platform(self):
        """在局平台 = 平台基类(装配体毁伤树) + IFpvDamageable(爆点/高炮零改动可击)。"""
        h = _read(HDR)
        assert "public AFpvPlatformBase, public IFpvDamageable" in h

    def test_name_collision_transient_rename(self):
        """基类同名裸 SceneComponent 让名: 跨类 NewObject 同名 = Fatal (实测),
        必须先 Rename 进瞬态包再挂灰盒 SMC。"""
        s = _read(SRC)
        assert "Rename(/*NewName*/ nullptr, GetTransientPackage(), REN_DontCreateRedirectors)" in s

    def test_graybox_one_mesh_per_part_with_unit_scale(self):
        """灰盒: 每部件一 SMC, registry 相对位置米→cm (×100); relative_scale
        微调通道 (§37: 狗等小平台纯配置调形, 存量词条 1.0 行为不变)。"""
        s = _read(SRC)
        body = s.split("void AFpvCombatPlatform::BuildGrayboxVisuals")[1].split("\n}")[0]
        assert "NewObject<UStaticMeshComponent>(this, FName(*P.PartId))" in body
        assert "P.RelativeLocation * 100.f" in body
        assert "ScaleCm *= P.RelativeScale" in body
        assert "EUnmannedPlatformType::Quadruped" in body   # 狗系躯干基元尺寸分支

    def test_collision_shell_unique_to_first_hull(self):
        """碰撞壳只给首见主体/底盘 (BlockAll+ObjectQuery1), 其余 NoCollision——
        防同一 Actor 多组件被爆点 Overlap 循环逐件重复计伤。"""
        s = _read(SRC)
        body = s.split("void AFpvCombatPlatform::BuildGrayboxVisuals")[1].split("\n}")[0]
        assert body.count('SetCollisionProfileName(TEXT("BlockAll"))') == 1
        assert "HullSeen == 0" in body
        assert "ECC_GameTraceChannel1" in body
        assert body.count("ECollisionEnabled::NoCollision") == 1

    def test_damage_bridge_settles_via_assembly(self):
        """承伤经基类装配体逐件结算(含父链), 整体摧毁走 IsPlatformDestroyed 权威判定。"""
        s = _read(SRC)
        body = s.split("ApplyFpvDamage_Implementation")[1].split("\n}")[0]
        assert "ApplyDamageToComponentImpl(PartId, Request.Amount)" in body
        assert "IsPlatformDestroyed()" in body
        assert "DestroyPlatform();" in body
        assert "PickDamageTargetPart" in body

    def test_destroyed_parts_tossed_physics_only(self):
        """摧毁部件 → 脱附+开模拟+PhysicsOnly 抛散 (M9 同款模式); 查询关闭防残件
        再被锁定/重复计伤; FlungParts 幂等。"""
        s = _read(SRC)
        body = s.split("void AFpvCombatPlatform::TossDestroyedParts")[1].split("\n}")[0]
        assert "SetSimulatePhysics(true)" in body
        assert "ECollisionEnabled::PhysicsOnly" in body
        assert "DetachFromComponent" in body
        assert "FlungParts" in body
        assert "AddImpulse" in body

    def test_patrol_motion_unit_and_obstacle(self):
        """在局机动: 自持前向积分米→cm(×100 单位钉——首版漏乘致 8cm/2s 蠕滞);
        前探避障带(150~400cm)+掉头冷却; 贴地拒收 >150cm 突变(楼顶误吸附实测)。"""
        s = _read(SRC)
        assert "EffSpeed * 100.f * DeltaSeconds" in s   # §42 后平移量走有效速度 (米→cm 换算不减)
        assert "PatrolSpeedMps * (EvadeTimer > 0.f ? 1.5f : 1.f)" in s   # §42 疾行倍率挂 PatrolSpeedMps 口径
        assert "TurnCool" in s
        assert "FMath::Abs(DZ) <= 150.f" in s
        # 基类 PlatformTick 接管: 电源语义保留, 不再走 MoveComponent (无 MovementComponent
        # 的 Pawn 上 sweep 实测蠕滞, 根因未定位不硬猜)
        pt = s.split("void AFpvCombatPlatform::PlatformTick")[1].split("\n}")[0]
        assert "UpdatePowerImpl(DeltaTime)" in pt
        assert "IntegrateMotion" not in pt   # 基类 sweep 积分路径已断开 (注释提及不算)


class TestBaseAssemblyWiring:
    def test_beginplay_no_override_of_registry_params(self):
        """§36 回归钉: BeginPlay 初始化装配体只补登缺件, 不得用写死值覆写
        BuildFromAssetConfig 灌入的 max_damage/is_critical。"""
        s = _read(BASE)
        init = s[s.index("// 初始化损伤装配体"):]
        assert "if (PlatformAssembly.GetComponent(Pair.Key)) continue;" in init

    def test_root_part_wired_to_assembly(self):
        """§36 回归钉: RootComponentId 必须从资产配置补——IsPlatformDestroyed 条件1
        在根为空时整体短路 (hull critical 摧毁也不判整体, 实测踩坑)。"""
        s = _read(BASE)
        assert "PlatformAssembly.RootComponentId = PlatformAssetConfig.RootPartId;" in s


class TestGameModeWiring:
    def test_mission_hook_and_env_gates(self):
        """BeginMission 接生成; FPV_PLATFORMS=0 关(回退原行为); FPV_PLATFORMS_JSON 覆写;
        默认 manifest 缺失 ⇒ 警告+跳过。"""
        s = _read(GM)
        assert "SpawnPlatformsForMission(Def);" in s
        assert 'GetEnvironmentVariable(TEXT("FPV_PLATFORMS")) == TEXT("0")' in s
        assert 'GetEnvironmentVariable(TEXT("FPV_PLATFORMS_JSON"))' in s
        assert "platforms_infield_default.json" in s

    def test_minimalapi_bridge_via_execute(self):
        """IFpvDamageable 是 MinimalAPI: 必须 Execute_ 桥接, 直调 _Implementation 断言
        (实测)。打靶钩子两段制, 残骸不打。"""
        s = _read(GM)
        body = s.split("void AFpvWarGameMode::TestPlatformZap")[1].split("\n}")[0]
        assert "IFpvDamageable::Execute_IsAliveFPV(C)" in body
        assert "IFpvDamageable::Execute_ApplyFpvDamage(P, Req)" in body

    def test_respawn_clears_previous_squad(self):
        """任务重启先清旧编成, 不在局平台不跨任务堆叠。"""
        s = _read(GM)
        assert "for (AFpvCombatPlatform* Old : InFieldPlatforms) if (Old) Old->Destroy();" in s


class TestManifestCrossCheck:
    def test_manifest_ids_exist_in_registry(self):
        """编成清单 platform_id 必须在装备台账存在 (生成时装载器按 id 抽件, 缺条=运行时警告)。"""
        man = json.loads(_read(MANIFEST))
        reg = json.loads(_read(REGISTRY))
        ids = {p["platform_id"] for p in reg["platforms"]}
        for e in man["platforms"]:
            assert e["platform_id"] in ids, f"编成引用不存在的装备: {e['platform_id']}"
            assert e["count"] >= 1
            assert e["speed_mps"] > 0

class TestQuadrupedOnboarding:
    """§37 无人狗灰盒入场: 缺口→manual_configured 词条上场的"契约"钉。"""

    MANUAL = REPO / "plans" / "scenarios" / "platforms_manual_entries.json"

    def test_quadruped_now_in_field(self):
        """§36 缺口(登记禁静默)→§37 兑现: registry 有 Quadruped 词条且已编入 manifest。"""
        reg = json.loads(_read(REGISTRY))
        man = json.loads(_read(MANIFEST))
        dogs = [p for p in reg["platforms"] if p["platform_type"] == "Quadruped"]
        assert dogs, "registry 无 Quadruped 词条——§37 狗入场回退了"
        assert any(e["platform_id"] == dogs[0]["platform_id"] and e["count"] >= 2
                   for e in man["platforms"]), "狗未编成≥2台(数量动态验证失效)"

    def test_manual_entry_contract(self):
        """manual_configured 词条必须比自动词条更严: 标记齐全+可追踪待办+毁伤参数有效。"""
        manual = json.loads(_read(self.MANUAL))
        for e in manual["platforms"]:
            assert e["source"] == "manual_configured"
            assert e["asset_maturity"] == "manual_configured"   # 词表既定义位
            assert e["license"] and e["upgrade_notes"] and e["root_part_id"]
            assert any(n.startswith("replace_with_real_model") for n in e["upgrade_notes"]), \
                "灰盒词条必须带真实资产替换待办"
            assert any("damage_tree" in n for n in e["upgrade_notes"]), \
                "毁伤树状态必须在 notes 显式声明 (pending 或 wired)"
            ids = [p["component_id"] for p in e["parts"]]
            assert e["root_part_id"] in ids
            assert all(p["max_damage"] > 0 for p in e["parts"])

    def test_scanner_merges_manual_entries(self):
        """新鲜度按构造成立: 扫描器 scan_all 必须合并 manual 词条
        (否则 test_platform_asset_registry_markers 的新鲜度钉会被人工词条打断)。"""
        import sys
        sys.path.insert(0, str(REPO / "tools"))
        from build_platform_asset_registry import AssetScanner
        scanner = AssetScanner(REPO / "ArtSrc", Path("/tmp/opencode/manual_test_out"))
        scanned = {p.platform_id: p for p in scanner.scan_all()}
        manual = json.loads(_read(self.MANUAL))
        for e in manual["platforms"]:
            assert e["platform_id"] in scanned, "manual 词条未进扫描器输出"
            assert scanned[e["platform_id"]].asset_maturity == "manual_configured"

    def test_zap_phase3_targets_dog(self):
        """打靶钩子 phase3 点名 Quadruped (manual 词条装备的毁伤结算实跑通道)。"""
        s = _read(GM)
        body = s.split("void AFpvWarGameMode::TestPlatformZap")[1].split("\n}")[0]
        assert "EUnmannedPlatformType::Quadruped" in body
        assert "*P->GetPlatformId()" in body


class TestDamageTreeWiring:
    """§38: registry parent_part_id+damage_transfer_ratio → UE DamageTreeNode。
    接线前父链是装饰 (树传递从未被装载链路灌入); 本类钉住闭环不回流。"""

    TOOL = REPO / "tools" / "build_platform_asset_registry.py"

    def test_loader_maps_transfer_ratio(self):
        assert 'TryGetNumberField(TEXT("damage_transfer_ratio")' in _read(LOADER)

    def test_build_from_config_creates_tree_nodes(self):
        """仅父件真实存在才建节点 (防悬挂父引用); 父子双向挂链; 关键性权威在部件层。"""
        s = _read(BASE)
        seg = s[s.index("毁伤树父链接线"):]
        assert "Node.ParentNodeId = Part.ParentPartId" in seg
        assert "Node.DamageTransferRatio = Part.DamageTransferRatio" in seg
        assert "ParentNode->ChildNodeIds.Add" in seg
        assert "!PlatformAssembly.GetComponent(Part.ParentPartId)) continue" in seg
        assert "Node.bIsCritical = false" in seg   # 条件2(部件层)为关键性唯一权威

    def test_transfer_is_logged(self):
        """传递须有运行证据面 ([PLAT] 毁伤树传递)——冒烟 grep 依赖。"""
        s = _read(BASE)
        assert "毁伤树传递 part=%s→%s" in s

    def test_dog_parent_chain_in_registry(self):
        """狗词条父链实装: 腿/头/桅杆/电池全部挂 Body 且 ratio∈(0,1]，Body 无父。"""
        reg = json.loads(_read(REGISTRY))
        dog = next(p for p in reg["platforms"] if p["platform_id"] == "dog-quad")
        by = {p["component_id"]: p for p in dog["parts"]}
        assert by["Body"]["parent_part_id"] == ""
        for cid in ("Leg_FL", "Leg_FR", "Leg_BL", "Leg_BR", "Head", "Sensor_Mast", "Battery_Pack"):
            assert by[cid]["parent_part_id"] == "Body", cid
            assert 0.0 < by[cid]["damage_transfer_ratio"] <= 1.0, cid

    def test_scanner_export_carries_ratio(self):
        """字段贯通到导出 (全部件显式 0.0 兜底=存量语义不变, 新鲜度按构造成立)。"""
        tool = _read(self.TOOL)
        assert '"damage_transfer_ratio": part.damage_transfer_ratio' in tool
        reg = json.loads(_read(REGISTRY))
        for p in reg["platforms"]:
            for part in p["parts"]:
                assert "damage_transfer_ratio" in part, f"{p['platform_id']}/{part['component_id']}"
