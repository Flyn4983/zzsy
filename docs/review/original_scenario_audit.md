# 原仓库沿用想定/关卡场景审查报告

- **审查日期**: 2026-12-30
- **审查对象**: 从原 UE 工程（FPVWar，Content/ 资产沿 `docs/REUSED_OPEN_SOURCE.md` §E 自 `sim_env/uavsim` 跨仓搬运）继承的手工关卡（`Content/Maps/`）与想定数据（`plans/scenarios/`）
- **背景约束**: 无真实试验数据，平台本身即试验场；场景取自开源渠道；**原仓库想定须严格审查后方可引入**
- **不在审查范围**: `Content/Maps/Gen/L_Gen_{city,desert,island,mountain,urban}.umap` —— 本项目无头生成管线产物（`tools/editor_py/gen_levels_from_scene_pack.py`，git `2cb8cff` 2026-12-30），非继承资产。但它们是关卡解析器的兜底目标（`testbed/s0/map_resolver.py` L75-91），占位尺寸直接影响继承想定的可用性，故下文作为"兜底环境"引用。

**审查方法**: git 溯源（`git log --follow`）；.umap 用 `strings` 定向提取 actor 类名与 `/Game/...` 引用；YAML/JSON 全量通读；实测 `ScenarioCompiler.compile()` + `LevelMapResolver.resolve()` 跑通 4 份想定；数值复核（位置∈size_m 双口径、风速/系数对照）。所有结论附文件路径+行号。

**分级定义**:
- **阻塞**: 引入前必须修复，否则试验链路数据不可信或场景不可运行
- **建议**: 应当修复；短期可容忍但存在物理/数值一致性风险
- **备忘**: 无需行动，留档防遗忘

## 结论速览

| 级别 | 条数 | 编号 |
|---|---|---|
| 阻塞 | 2 | B1, B2 |
| 建议 | 10 | S1–S10 |
| 备忘 | 8 | M1–M8 |

最严重三条：B1（海岛想定坐标整体落在兜底关卡地外）、B2（两份想定目标平台悬空）、S4（visibility_m 无消费方，与感知链双源脱钩——影响全部想定的试验数据物理口径）。

---

## 一、手工关卡盘点（Content/Maps/，6 张）

6 张 .umap 均为 UE5.9 原生 package（magic `0x9E2A83C1` 实测一致）。名称表未压缩，可提取类名与资产路径；**actor 属性数值（灯光强度、雾密度、坐标）不在可读段内**，各节注明"仅提取到 X 线索"。

### 1.1 MainLevel.umap（6.4 KB）

**现状**（git `28454b0` 2026-12-21 "MainLevel接线"）：名称表仅见 `WorldSettings`、`NavigationSystemV1`、`Brush/Model` 与自身包路径——**无灯光、无地形、无 PlayerStart、无玩法 actor 线索**。与运行期行为自洽：靶场/地形由 FPVFlight 插件 Field 在 BeginPlay 程序生成（`Source/FPVWar/FpvWarGameMode.cpp` L160-164：`ShouldBuildField()` 仅对非战场图返回 true，L159 注释"MainLevel 维持原样"）。

- 【备忘 M1】关卡本体是空壳，静态不可审内容（其内容在 C++ 与 `create_main_level.py`）。保留为**冒烟回归基准**合理（`docs/PROJECT_STATE.md` L87：MainLevel 回归零变化特征线）；**不作为战斗想定关卡引入**（亦无任何想定引用它）。

**结论**: 保留（工具/回归用途）；不引入为想定。

### 1.2 DroneMinimal.umap（38.6 KB）

**现状**：提取到 `DirectionalLight + SkyLight + SkyAtmosphere + ExponentialHeightFog + PointLight×2 + PlayerStart×2 + CameraActor + StaticMeshActor×N`，网格全部来自 `/Game/Assets/Grab3dDrone/camera`（Grab3d 摄影测量无人机模型，部件名 camera-drone_body/tilt/lens_glass/sensor_glass 可读）；引用 `/Game/UavSimArena`（模板依赖）。灯光/雾**仅提取到类名，未提取到参数值**。

- 【备忘 M3】资产展示场景（无人机部件 viewer），非战斗想定。

**结论**: 保留为资产调试场；**不引入为想定**。

### 1.3 DroneFly.umap（20.4 KB）

**现状**：提取到 `DirectionalLight + SkyLight×2? + SkyAtmosphere + ExponentialHeightFog + StaticMeshActor`（开阔测试场最小集），**无 PlayerStart**（与其余 4 张不同；程序化 spawn 剧本不依赖，如 `-FPVTestCruise`）。引用 `/Game/UavSimArena`。雾/光参数值未提取到。

- 【备忘 M2】已知测试场特性：本图会 spawn AAA，巡航剧本需 `-FPVNoAAA` 规避（`docs/PROJECT_STATE.md` L528）；`-FPVCruise` 剧本无终点，x≈−1207m 撞地形（`tools/README.md` L43）。作为**飞控/仪表取证场**已有明确使用纪律。

**结论**: 保留为飞行测试场；**不引入为战斗想定**（无对抗要素）。

### 1.4 DroneShowcase.umap（34.0 KB）

**现状**：`ShowCam(CameraActor) + ShowStart(PlayerStart) + StaticMeshActor×11`，部件名完整可读（body/tilt/lens_glass/sensor_glass/light_green/light_red/prop_fl/fr/bl/br）——是 Grab3dDrone 的带灯展示台。

**结论**: 同 1.2，展示性质；**不引入为想定**。

### 1.5 CityBattle.umap（2.88 MB）

**现状**（git `985cd59` 2026-12-21）：由 `tools/create_city_battle.py` 以 `/Game/UavSimArena` 模板另存（`docs/ASSET_INTEGRATION.md` L69-70：674 Actor，模板 md5 未改）。名称表提取到 `/Game/UEB/city_scene_denver_city/{terrain_mesh,road,building}` 与 `/Game/Outpost/{Radar,Pickup,Helipad}` 道具、`PlayerStart/SkyLight/SkyAtmosphere/DirectionalLight`。灯光/雾参数值未提取到。运行期已知修补：天顶巨板运行时拍除（`FpvWarGameMode.cpp` L42-55）、丹佛城 1622m 悬空落地 651 建筑（`docs/PROJECT_STATE.md` L145）、补地 20km（`tools/expand_ground.py` L17）。实测战场包围 X[-960,1032] Y[-1006,990] m（`FpvWarGameMode.cpp` L111）。

- 【建议 S6】关卡视觉是**静态晴天**：无天气/昼夜驱动系统，`environment_effects.json` 的 weather/time_of_day 只进数值链，不进本图画面；HDRI 仅有晴天 1K 词条（`scene_pack_registry.json` L126-140），夜间/雾/沙暴视觉变体缺（词条自述 upgrade_notes L138）。
- 【备忘 M8】出生点文档矛盾：代码部署点城南 (-100,-800) m（`FpvWarGameMode.cpp` L126），`tools/README.md` L43 写作 (-100,800) 且称其正上方有障碍——符号/新旧版本文档不一致，以代码为准待文档归一。

**结论**: **可引入**——是 `example_scenario.yaml` 唯一显式引用的真实手工关卡（`plans/scenarios/example_scenario.yaml` L10），坐标域与想定吻合（见 2.1）。引入条件：明确"视觉静态、气象仅数值"的口径（S6）。

### 1.6 MountainBattle.umap（2.32 MB）

**现状**（git `985cd59`）：唯一含 `Landscape` 的手工关（alps DEM→16bit PNG→Landscape）。名称表另见 `M_Ground_Mountain` 与 `/Game/Maps/MainLevel`（WorldSettings 引默认 GameMode 包）。真实尺度：XY=54.4km 见方、起伏 4223m，出生 (-1543,-13040,817) m（`FpvWarGameMode.cpp` L113-114, L136-137）；-2.3km 兜底地平线平面（`tools/expand_ground.py` L16）。灯光/雾参数值未提取到。

- 【备忘 M4】该关卡与想定包**尚未接通**：无任何 YAML 引用它；山地想定 `mountain_rainy_rescue_001.yaml` 指向的是不存在的 `/Game/Maps/MountainValley`（L10）。且其坐标尺度（±27km、海拔 815m）与任何想定的 size_m/平台 z 都不同源，若将来把山地想定接到本图，需做坐标基准变换（参见 S3）。

**结论**: 保留为**真实地形试验场**；作为战斗想定引入前需先解决与想定包的坐标/海拔基准对接（见 S3、M4）。

---

## 二、想定数据盘点（plans/scenarios/*.yaml，4 份）

实测：4 份全部通过 `ScenarioCompiler.compile()`（哈希 b13a7ed3/a991f913/72eaa22d/3140e9c0），`LevelMapResolver` 解析：example→显式 CityBattle（资产存在），desert/island/mountain→`generated_fallback`（显式 map 均不存在于磁盘，见各节）。

地形×天气组合方向性总评（正检）：urban+clear+noon、desert+sandstorm+dusk、island+fog+night、mountain+heavy_rain+dawn **无一错配**（不存在 sandstorm 配 island 之类问题）；visibility_m 与天气档位单调吻合（5000/800/350/1200 m 对 clear/sandstorm/fog/heavy_rain）。平台位置在 **[0,size] 口径下全部在界内**。以下问题为逐条复核所得。

### 2.1 example_scenario.yaml（城市边缘察打出击）

**现状**：唯一挂到真实手工关卡（CityBattle，1.5 节）的想定；三平台（多旋翼 L3+轮式 UGV L2+四足 L2）；spawn/初位置三处一致（L31/L209-210）。位置 (100,200)/(500,300)/(800,100) 均在 CityBattle 实测包围 X[-960,1032] Y[-1006,990]（`FpvWarGameMode.cpp` L111）内。

**问题清单**：
- 【阻塞 B2】目标平台悬空：`objectives[1].target_platform_id: "blue_radar_001"`（L247），但蓝方 `platforms: []`（L155），平台表中无 blue_radar_001。编译器无目标引用完整性校验（`scenario_compiler.py` `_validate_business_rules` L612-663 只查枚举/电量/弹药），当前无消费方报错——"摧毁雷达站"目标在试验评估链上**永不可达**。UE 运行期虽有 GameMode 生成雷达站（`FpvWarGameMode.cpp` MissionDef `RadarStations: 1` L101），但想定包作为评测真源不自洽。修复：蓝方补雷达平台词条，或目标改用 zone 型判据。
- 【建议 S7】`fuel_pct: 100.0`（L35/L74/L113）配全电平台（multi_rotor/wheeled_ugv/quadruped）：燃油满箱无语义；编译器对 fuel_pct 无 [0,100] 域校验、无按类型语义门（battery 有 L619-620，fuel 没有）。对比：desert/mountain 想定的电平台已正确写 0。
- 【建议 S10】多旋翼 chassis 带 `steer_mode: ackermann / wheel_base_m: 0.5 / track_width_m: 0.4`（L53-57）：飞行器无转向几何语义。schema 用通用 chassis 字段（`scenario.schema.yaml` L66-70"不同平台类型使用不同字段"），但编译器不强制按类型裁剪——噪声字段会进 JSON 包与哈希。

**结论**: **有条件可引入**——修复 B2 后是四个想定中结构最完整、关卡锚点最真实的一份。

### 2.2 desert_sandstorm_strike_001.yaml（沙漠风暴突击）

**现状**：desert+sandstorm+dusk 自洽（能见度 800 m、风 14 m/s 与表 wind_typical 14.0 精确一致，`environment_effects.json` L11；41℃/湿度 0.12 合理）；FPV 机 sensor 质量整体压暗（radar 0.3/eo 0.4，L44-45）与沙尘叙事一致；风暴加剧与干扰注入窗口（180-300s/60-240s）在 900s 时长内（L176-184）。位置 (200,500)/(150,620) 在界内。

**问题清单**：
- 【阻塞 B2-同源】`target_platform_id: "blue_radar_001"`（L190）而蓝方 `platforms: []`（L116）：同 2.1。
- 【建议 S2】声明 size_m [4000,4000]（L12），但显式 map `/Game/Maps/DesertOpen`（L10）磁盘不存在，解析兜底到 `/Game/Maps/Gen/L_Gen_desert`，其占位地面仅 2000 m 见方（`level_generation_manifest.json` L120，`gen_levels_from_scene_pack.py` L28-29/L230-231：无 DEM 词条默认 2000、上限 4000）。**声明战域比兜底地面大 2 倍**：当前平台坐标恰都在 ±1000 内未暴雷，但任何按 4000 域机动的规划（如目标布到 1500,1500）会跑出地面。修复：想定 size_m 与兜底关卡占位尺寸对齐，或把 L_Gen_desert 扩到 4000。
- 【备忘 M6】failure_criteria `battery_below_20_percent`（L195）等判据字符串在 testbed 无任何消费者（grep 全仓仅编译器透传），评估语义未落地（见 4.4 汇总 M6 条目——此处按单想定留档）。

**结论**: **有条件可引入**——修复 B2、S2 后引入；数值层（气象/功耗/传感器退化）是四份中做得最用心的。

### 2.3 maritime_night_patrol_001.yaml（海岛夜雾巡逻）

**现状**：island+fog+night 自洽（能见度 350 m、湿度 0.95、夜暗红外补光方向正确）；固定翼 L3 + 无人艇 L1 空海协同；巡逻任务交战半径全 0（L110/L119/L125-129）语义清晰。

**问题清单**：
- 【阻塞 B1】坐标域与兜底关卡几何冲突：显式 map `/Game/Maps/IslandCoast`（L10）磁盘不存在，兜底 `L_Gen_island` 占位地面仅 **2000 m 见方、以世界原点为中心**（地面平面 spawn 于 (0,0,0)，`gen_levels_from_scene_pack.py` L157-164），即 |x|,|y| ≤ 1000 m。而本想定主体：fw_001 (1000,**3000**,120)（L31）、usv_001 (1500,**3100**,0)（L70）、home_point (0,**3000**,0)（L170）、no_fly_zone (3000..3500, 1000..1500)（L180）——**全部落在兜底地面之外**（y>1000）。兜底链路上运行的话，平台在"虚空"上开局。即便按想定自身声明的 8000×6000 以原点为中心解读，usv y=3100 也已越界（±3000，见 S1）。修复：本想定接入前必须先落地真实海岛关卡（registry 已登记缺口 `no_local_asset`，`scene_pack_registry.json` L382-391），或把坐标收缩进兜底地面并在想定里显式声明。
- 【建议 S9】风 6.0 m/s（L19）= fog 词条 wind_typical 3.0（`environment_effects.json` L9）的 2 倍；海雾多弱风，偏差本身可辩护（海上），但想定风速与气象词条典型值偏差无任何校验/告警机制。
- 【备忘 M5】`cam_usv_mast.fov_deg: 360.0`（L143）：普通相机 FOV>180° 物理上不可成像，若是全景意图应显式用立方投影/鱼眼模型；渲染端目前未见钳制声明。
- 【备忘 M6】判据 `patrol_corridor_completed`/`contact_reported`（L199-200）无消费者；走廊几何未在任何字段定义（只在名称里），落地判据时需要新增走廊多段线字段。

**结论**: **暂不可引入**——B1 阻塞。等海岛 DEM+真实关卡（registry upgrade_notes L388-390）或坐标收缩后复审。

### 2.4 mountain_rainy_rescue_001.yaml（山地暴雨搜救）

**现状**：mountain+heavy_rain+dawn 自洽（1200 m/8℃/0.92 合理）；四足 climb 步态（L60）、雨中降速注释（L55）、L0 中继背景平台（L105）保真分层是好的试验设计。位置 (120,400)/(600,400) 界内。

**问题清单**：
- 【建议 S3】平台 z 值与规划地形高程冲突：quad z=55（L31）、mro z=120（L70）、中继 z=220（L109），是拍脑袋的"谷地海拔"。而 mountain 词条唯一真实 DEM `real_alps` 的 z_min=**292.6 m**（`scene_pack_registry.json` L305）、z_max=4520 m——按 registry 回补指引（L309/L69：用 real_alps 建 Landscape）落地后，**三个初始位置全部埋进山体**；手工 MountainBattle 图实测出生海拔 ~815 m（`FpvWarGameMode.cpp` L135-137）同样对不上。当前跑在 L_Gen_mountain 平地（z=0）上则表现为悬空 55-220 m 自由落体。修复：z 改为"相对地面"口径或按目标 DEM 标定。
- 【备忘 M5】`random_seed: 20261232`（L211）、`trial_id: "OT_20261232_001"`（L264）：12 月 32 日不是合法日期。seed 作为整数通过校验（`scenario_adapter.py` L127-132），但四份想定 seed/trial_id 遵循日期约定（20261229-30-31），本条破坏约定且暗示复制后改错（与 2.3 的 fov 条目同记为 M5，见汇总表）。
- 【备忘 M6】判据 `victim_confirmed`/`quad_fallen` 无消费者；`restricted_areas` (1500..1800)²（L221）在 [0,3000] 解读下界内、在 ±1500 解读下越界——同 S1 口径问题连带。

**结论**: **可引入（改 map_path 即通）**——S3 已终章落地（AGL 口径 + L_Gen_mountain 真实 Landscape，§29）；接入时按 manifest 坪点证据标定出生/航点 z（M4 基准变换一并做）。

---

## 三、scene_pack_registry.json ↔ 磁盘资产一致性

逐项 `test -e` 核验全部 19 个 path（city_blocks 7 + sky_hdri 1 + terrain_biome 8 + terrain_dem 2）：**19/19 存在，无不一致**。补充核对：

- `real_alps` 词条附带 `ue_heightmap: ArtSrc/geo/real_alps_hm.png` 存在 ✓；`real_denver_city.ue_heightmap: null` 与其 upgrade_notes"缺 16bit PNG"（L334-337）自洽 ✓。
- 缺口登记与既有测试一致：desert/island `no_local_asset`（L371-391）由 `tests/test_scene_pack_registry.py` L121-124 钉住 ✓。
- 【备忘 M7】`meta.counts`（L341-347）与实际词条数一致（city_blocks 7、sky_hdri 1、biome 8、dem 2）✓；但 `osm_denver_rel*` 两个词条 buildings=0/elements=3~5（L76-107）——是关系元数据抓取残件，挂在 city_blocks 词条集里**语义上是杂物**，建议后续清理或标注 skip（不算资产缺失）。
- 【备忘】`terrain_coverage.city/urban` 的 `gaps: []`（L368/L414）——但 city 的真实 DEM 尚无 UE 可导入高度图（dem 词条 upgrade_notes 自述缺 hm.png），"gaps 为空"仅指本地文件存在性，不指可用性；口径留档。

**结论**: 注册表与磁盘**一致，可信赖**；唯一语义瑕疵是 denver_rel 残件词条。

---

## 四、p_los 同源性与语义方向人工确认

### 4.1 数值同源：机器守护在位，实值逐条比对一致 ✓

`plans/scenarios/environment_effects.json` L5-11 的 7 档 p_los（clear 1.0 / overcast 0.9 / light_rain 0.7 / heavy_rain 0.4 / fog 0.2 / snow 0.5 / sandstorm 0.3）与 `testbed/s1/scenario_adapter.py` `_WEATHER_TO_P_LOS`（L74-82）**逐档相等**。机检守护存在：
- `tests/test_scene_pack_registry.py` L145-148：表→s1 字典相等断言；
- `tests/test_s1_scenario_adapter.py` L166-183：逐天气值钉死 + 未知天气 fail-fast；
- `tests/test_scene_pack_registry.py` L139-143：天气/昼夜词表与编译器 `VALID_WEATHER/VALID_TIME_OF_DAY`（`scenario_compiler.py` L296-299）全等。

### 4.2 语义方向：人工确认结论——"保持视距概率"，不是"发现概率" ✓，但有两个口径注意点

读遍全部消费方：
1. **m1 信道**（唯一逐 tick 消费方）：`testbed/modules/m1_channel/channel.py` L18 与 L429——`want_los = rng.random("los_draw") < p_los`，即**每 tick 以 p_los 为概率把图传/通信链路抽签进 LOS 态**（带最小驻留 = video_latency_ms）。这是"LOS 状态保持/占据概率"，方向：值越大越好，与表注释"1.0=无影响"一致。
2. **s1 内核**：`FixedLosOracle`（`testbed/s1/kernel.py` L92-109）把天气 p_los 原样注入上述 oracle；`m1_channel/params.py` L46 `DECLARED_NOT_CONSUMED: ("p_los",)` 防止它绕 oracle 走标量旁路。
3. **s2 感知**（探测概率）**不消费 p_los**：探测用 `radar_quality/eo_ir_quality × ambient_light/eo_ir_bonus × 几何衰减`（`testbed/s2/perception.py` L5-12, L194-199）。
4. **m1 黄金表 oracle**（`los_oracle.py` L71-83, L93-157）：按(距离,高度)/射线遮挡算 p_los，同为"LOS 可得性"语义，方向一致。

**结论**：各消费方口径一致 = "链路处于视距状态的概率"；**不存在**任何一处把它当"目标发现概率"用。方向性物理约束另有测试（fog 雷达>光电、夜间红外补光等，test L150-159）。

### 4.3 口径注意点（问题条目）

- 【建议 S5】p_los 是**每 tick 一抽**，非时间齐次：同一 fog=0.2 在 120 Hz（example/desert/mountain）与 60 Hz（maritime，L208）下的 LOS 时间占比与切换频次并不相同（驻留下限仅 video_latency_ms 兜底）。当想定间 tick_rate 不一致时，"同一天气的信道长期统计"不可比。建议将天气 p_los 定义为以固定时间基（如每秒转移概率或平均驻留时长）换算到 tick。
- 【建议 S4】`visibility_m` **无任何数值消费方**：编译器仅透传（`scenario_compiler.py` L390），s1/s2/m1 均不读取；感知完全由 environment_effects 系数×几何决定。双源风险实锤例：海岛夜雾 visibility=350 m（L17），但 s2 的雷达通道在该场景 p=q×min(1,(ref/r)²) 在参考距离内仍可达 ~0.85×平台质量，与"350 m 外目视不可见"的物理直觉脱钩。作为"平台即试验场"，声明能见度与判定物理必须同源（要么 s2 引入 visibility 截断/衰减项，要么从 schema 移除并改为纯表驱动+文档说明）。
- 【建议 S8】`battery_capacity_factor` 温度叙事自相矛盾（`environment_effects.json` L14-19）：morning 0.98→noon 0.95（升温降容）与 afternoon 0.96→dusk 0.98（降温升容）方向相反；若语义是"低温降容"则后者反号，若是"高温衰减"则前者对但午后应更低。表注释已声明"数值待虚拟试验标定（Phase 5.4 回填）"（L23），但**单调方向**应在标定前先定死，否则回填基准漂移。
- 【建议 S9-机制】（详见 2.3）想定 `wind_speed_mps` 与气象词条 `wind_typical_mps` 无任何偏差校验/告警——表内典型风速目前只是展示字段。

### 4.4 正检汇总（无需行动）

| 检查项 | 结果 |
|---|---|
| p_los 表 ↔ s1 映射同值 | ✓（L74-82 ↔ json L5-11），机检在位 |
| 天气/昼夜词表 表↔编译器↔想定 三方一致 | ✓ |
| 地形×天气×昼夜组合方向性（4/4） | ✓ 无错配 |
| visibility 与天气档位单调性（4/4） | ✓ |
| 平台位置 ∈ size_m（[0,size] 口径，9/9 平台） | ✓；中心口径下 usv_001 越界（→S1） |
| sensor quality ∈ [0,1]（12/12 字段） | ✓ |
| battery_pct ∈ [0,100]；fuel_pct 值域 | ✓ 数值合规（但无校验、电平台 fuel=100 → S7） |
| tick_rate/dt：dt 由 tick 唯一推导（`scenario_adapter.py` L123），S1 kernel 严格相等闸（`kernel.py` L20 R-S1-04），trace_sample_hz 均为整分频 | ✓ 声明一致（60 Hz 差异的时间统计口径 → S5） |
| scene_pack_registry 19/19 path 存在 | ✓ |
| 4/4 想定可编译（实测） | ✓ |

**编译器校验缺口清单**（支撑上述各条，`scenario_compiler.py` `_validate_business_rules` L612-663 未覆盖）：①平台位置 vs size_m；②fuel_pct 值域与类型语义；③sensor quality ∈ [0,1]；④`target_platform_id` 引用完整性；⑤assets.sensors.type 词表（schema L127 注释列出 radar/eo_ir/ladar/acoustic 但无校验）；⑥visibility 与 weather 一致性；⑦wind_speed 与 wind_typical 偏差。

---

## 五、汇总表

| # | 级别 | 位置（文件:行） | 问题 | 处置 |
|---|---|---|---|---|
| B1 | 阻塞 | maritime_night_patrol_001.yaml L31/L70/L170/L180 ↔ gen_levels_from_scene_pack.py L157-164, manifest L120 | 海岛想定坐标(y≈3000)整体落在兜底关卡 L_Gen_island 地面(|·|≤1000)之外 | 真实海岛关卡落地前不引入；或坐标收缩+显式声明 |
| B2 | 阻塞 | example_scenario.yaml L247/L155; desert_sandstorm_strike_001.yaml L190/L116 | destroy 目标 blue_radar_001 在平台表中不存在（蓝方空编成），评测目标永不可达；编译器无引用校验 | 补蓝方平台词条或改 zone 判据；加引用完整性校验 |
| S1 | 建议 | scenario.schema.yaml L16; maritime L70 | size_m 坐标系基准未定义（原点角 vs 中心），[0,size] 与 ±size/2 解读结果不同（usv y=3100 后者越界）；无位置∈size_m 校验 | schema 写明基准+编译器加界内校验 |
| S2 | ✅ 已修复 | gen_levels_from_scene_pack.py; scene_pack_registry.json | **双管**：①占位地面改**西南角锚定 [0,sx]×[0,sy]**（原中心放置=只罩住角点框架的 1/4，这才是 S2 根因）；②尺寸改 max(DEM 词条, 注册表新增 `terrain_ground_needs` 需求侧归集)，desert 2000→4000、island 2000→8000×6000；OSM 建筑组平移入地面留边；**尺寸变更击穿 reused 证据**（防假修复）；五图无头重生成收敛 reused | 机检钉死 |
| S3 | ✅ 口径定死 / 🟡 标定待回补 | mountain L31/L70/L109 ↔ scene_pack_registry.json L304-305 | 平台 z(55/120/220) 低于规划 DEM z_min=292.6 m，真实地形回补后埋山 | 已改**相对地面 (AGL) 口径**（见 §7）；real_alps 标定待 Landscape |
| S4 | 建议 | compiler L390（唯一透传）; s2/perception.py 全文 | visibility_m 零消费，与感知系数双源脱钩，试验数据物理口径不一致 | s2 引入 visibility 项或移除字段并文档化 |
| S5 | 建议 | m1_channel/channel.py L18/L429; maritime L208 | p_los 逐 tick 抽签非时间齐次，跨 tick_rate(120/60 Hz) 气象信道统计不可比 | 改时间基换算 |
| S6 | ✅ 渲染链+资产+实拍验收过 | scene_pack_registry.json L138; 各 .umap 名称表 | 关卡视觉静态（仅晴天 HDRI/默认雾参数），想定天气/昼夜无视觉变体 | 表驱动渲染剖面链+7 天候 HDRI+三轮实拍阶梯验收（EXECUTION_LOG §25/§26/§27）；sun_* 天文历已回填（§28）；降水粒子灰盒已接（§31，真天气 Niagara 资产仍挂账回换）；残留：UE yaw 地图北向标定 |
| S7 | 建议 | example L35/L74/L113; compiler L619-620 | fuel_pct 无值域/类型校验，电平台燃油 100% 语义噪声 | 加 [0,100] 校验+类型语义门 |
| S8 | 建议 | environment_effects.json L14-19 | battery_capacity_factor 温度方向两处相反叙事 | 定死单调方向再标定回填 |
| S9 | 建议 | maritime L19 ↔ effects L9 | 想定风速 2× 气象典型风速，无告警机制 | 加偏差告警（提示性） |
| S10 | 建议 | example L53-57; maritime L53-57; schema L127 | 飞行器带轮式底盘字段；sensors.type 无词表校验 | 按类型裁剪字段+补枚举校验 |
| M1 | 备忘 | MainLevel.umap 名称表; FpvWarGameMode.cpp L160-164 | 关卡空壳，内容运行期生成；仅提取到 WorldSettings/Nav 线索 | 保留回归用途 |
| M2 | 备忘 | DroneFly 名称表; PROJECT_STATE L528 | DroneFly 无 PlayerStart；测试场图含 AAA，剧本须 -FPVNoAAA | 留档 |
| M3 | 备忘 | DroneMinimal/DroneShowcase 名称表 | Grab3dDrone 展示场景，非战斗想定 | 不引入 |
| M4 | 备忘 | MountainBattle（54.4 km/815 m 出生，GameMode L113-137） | 与想定包无坐标/海拔基准对接，无想定引用 | 对接时先做基准变换 |
| M5 | ✅ 已修复 | mountain L189/L243; maritime cam_usv_mast | seed/trial_id 20261232→20261231；桅杆相机 360°→90°（360 是转台覆盖非光学 FOV）；编译器新增**相机 fov (0,180] 域闸 + mount 词表闸**（激活 VALID_MOUNT 空旋钮），sensor fov (0,360] 闸 | 机检钉死 |
| M6 | 备忘 | 4 份想定 objectives；testbed grep 零命中 | success/failure 判据字符串无任何消费者（m7 未接线），走廊/受困点几何未定义 | 判据落地时补几何字段 |
| M7 | ✅ 已修复 | tools/build_scene_pack_registry.py | 零建筑 Overpass 残件生成器加**显式"禁止当街区生成数据用"标注**（源文件留档不删），机检钉"零建筑必有标注" | 已入注册表 |
| M8 | ✅ 已修复 | tools/README.md | 出生点符号与代码/注释归一为 (-100,-800)（城南，代码 -10000,-80000 cm） | 文档归一 |

## 六、逐关卡通用引入结论

| 关卡/想定 | 结论 |
|---|---|
| MainLevel / DroneMinimal / DroneShowcase / DroneFly | 保留工具/测试场用途，**不作想定引入** |
| CityBattle | **可引入**（唯一真实锚点；附 S6 视觉静态口径） |
| MountainBattle | 保留真实地形场；想定接入需先做基准对接（M4/S3） |
| example_scenario | **修复 B2 后引入** |
| desert_sandstorm_strike_001 | **修复 B2、S2 后引入** |
| maritime_night_patrol_001 | **暂缓引入**（B1） |
| mountain_rainy_rescue_001 | **可引入**（S3 已终章，§29；map_path 指 L_Gen_mountain 并按坪点标定 z） |

**最严重的 3 条**：
1. **B1** 海岛想定坐标 vs 兜底关卡地外——当前兜底链路上该想定完全不可运行，直接暴露"size_m 基准未定义"(S1)的根因；
2. **B2** destroy 目标平台悬空——两份想定的核心考核目标在数据上永不可达，且编译器不拦截，违背"平台即试验场"对评测数据自洽的底线；
3. **S4** visibility_m 零消费——声明口径与判定物理双源脱钩，影响**所有**想定产出的虚拟试验数据可信度（不阻塞运行，但阻塞"数据可信"这一项目根本目标）。

---

## 七、修复跟踪（2026-12-30，审查落地轮）

| 编号 | 状态 | 处置 |
|---|---|---|
| B2 | ✅ 已修复 | ① 编译器新增**引用完整性闸**：`target_platform_id` 悬空即拒、`destroy` 型必须给目标、编成名册同样校验；② example/desert 两份想定蓝方补 `blue_radar_001` 词条（轮载雷达车形态，复用 wheeled_ugv 词表零新类型）并进蓝方名册 |
| B1 | ✅ 数据层修复 / 🟡 资产层残留 | ① `size_m` 坐标系约定**首次成文**：西南角锚定框架 [0,sx]×[0,sy]（scenario.schema.yaml），四份出厂想定坐标全部在框内（人工+机检复核）；② 编译器新增**框架越界闸**：平台初始位置/禁飞区/限制区顶点越界即拒；③ 残留：L_Gen_* 占位地面**以原点中心放置**（island 2000 m、city 4000 m），罩不住角点框架的想定范围——`LevelMapResolver` 新增覆盖告警 note（不拒跑，按清单回补真实地形后自动消失） |
| S1 | ✅ | 即 B1-①，约定成文并被编译闸强制 |
| S4 | ✅ 已修复 | s2 EO/IR **Koschmieder 能见度闸门**（commit 4fe5d48）：环境表新增 `optics.contrast_epsilon=0.02`（表值非代码常量，GUI 通用数据表通路可编辑）；`T(R)=exp(−ln(1/ε)·R/V)`，R=V 处 T≡ε（能见度定义锚点）；仅 EO/IR 吃闸、雷达一阶不受（雨衰挂 upgrade_notes）；DetectionResult/快照 schema/2 全链路 trace |
| S7 | ✅ 值域闸 / 🟡 语义裁剪 | 编译器新增 `fuel_pct ∈ [0,100]` 校验；"电动平台燃油语义噪声"的**按类型裁剪**并入 S10（sensors/底盘字段类型门）一并处理 |
| S8 | ✅ 语义定死 | 表注释钉死方向（锂电池低温降容：正午=1.0 全局最大、夜间全局最小、夜→午单调回升）；dawn/noon/afternoon/dusk 四值按方向修正；**方向机检**钉住，反方向数据直接红；温度数值仍待 Phase 5.4 回填 |
| S9 | ✅ 提示性透传 | 快照 `power_preview.wind_ratio_vs_typical`（场景风/该天气典型风比值，**零阈值零魔法数**，导调面板自行标红）；自动改风需气象一致性策略，另行立项 |
| S10 | ✅ 已修复 | 编译器新增**类型字段交叉闸**（raw 键级，缺省注入前判）：`TYPE_FIELD_POLICY`——旋翼/固定翼/水面船**不写 chassis/gait**（无此语义块；飞行速度/舵推进未立项禁止借用轮式字段）、四足 chassis 仅 `max_speed_mps`+gait 全字段、轮/履底盘全字段不写 gait；`assets.sensors[].type` 词表闸（radar/eo_ir/ladar/acoustic）；**激活两个空旋钮**：`VALID_STEER_MODE/VALID_GAIT_MODE` 原声明未消费，现强制校验。四份出厂想定+schema 模板同步手术（文本级保注释，无下游消费方零风险） |
| S3 | ✅ 已修复 | **Z 语义定死为「相对地面 (AGL)」**：schema `location_m` 注释成文（Z 基准=平台正下方局部地表，占位平地=0；真实 Landscape 回补时宿主 spawn 叠加局部地表海拔，DEM z_min/z_max 只作素材层标定**不写进想定 z**）；mountain 想定三处 z(55/120/220) 逐条注记口径；registry 词条 AGL note。**终章已落地（§29）**：四地形 16bit DEM 经 `LandscapeEditorSubsystem` 无头导入 L_Gen_*（成熟度 `generated_placeholder`→`vendor_real_model`，`ground_source=real_dem_landscape`+幅面/起伏/坪点证据链）；**spawn 海拔叠加引擎侧实现**=GameMode L_Gen 分支读烘焙 PlayerStart+`GroundZAt` 射线贴地（环形兜底补 Landscape 合并单列碰撞空洞），五图冒烟坪点 z 与 manifest 证据逐图吻合（desert 152.75m↔152.4m）；**关键实证**：合并高度进组件必须 `-AllowCommandletRendering -RenderOffscreen`（纯 nullrhi 静默出平面碰撞），`get_heightmap_data` 合并后返回世界 cm 直读。机检 +6；实拍 r52/r53 五图地形起伏入画。残留挂账：real_alps 想定 z 按坪点重标定（mountain 想定接入时）、biome 材质权重层、island GEBCO 测深 |
| S5 | ✅ 已修复 | m1 LOS 抽签改**两态连续时间 Markov 精确核**：`P(→NLOS)=(1−p_los)(1−e^{−dt/T_c})`、`P(→LOS)=p_los(1−e^{−dt/T_c})`，p_los 语义定死为 **LOS 时间占比**（平稳分布）；T_c=一次图传周期（注册参数导出，天气相干时间待 5.4 回填）；平稳性任意 dt 严格、半群性 ⇒ 跨 tick_rate 统计可比；旧"逐 tick Bernoulli+最小驻留"删除（`_last_flip_s` 退场），退化端钉死恒态；纯函数 `los_markov_flip_prob` 解析可单测 |
| M6 | ✅ 已修复 | **判据不进内核、离线判定**三段闭环（详见 EXECUTION_LOG §24）：① s0 `criteria_binding` 字段+结构闸（kind 词表 `zone_reach`/`waypoint_sequence`/`pending_model`，几何∈框/平台引用/pending 必给 reason）；② run 新产物 `trajectory.jsonl`（trace_sample_hz 消费方落地）+ manifest 内嵌 objectives 快照（证据闭包自包含）；③ `testbed/mission.py` 只读判据引擎（进区驻留/走廊顺序强制/水平口径/三态/纯函数确定），report 出 `sim_summary["mission"]`。四出厂想定每条判据全部绑定（零 unbound 机检钉），几何为 (自) 占位、毁伤/电池类 pending_model 显式挂账 |
| M9 | ⏸ 挂账（用户裁决：主线完毕后实现） | **命中物理反馈**（装备/建筑/障碍物被击中后应呈现物理效果）现状盘点：✅ 已有=爆点三段（Niagara FX 缺省走灰盒火球/烟/烧痕）+ 径向伤害毁伤树结算 + 物理冲量（质量×距离衰减）**但仅作用于已在模拟物理的组件**（`IsSimulatingPhysics` 门，`FpvDetonationComponent.cpp` L239）+ 灰盒破片立方真实抛散；❌ 缺口=实体本体永不开模拟（目标/平台网格仅 Movable 预备）→ 受击无回退/倾覆/位移、毁后无残骸物理、无建筑坍塌（UDS/Fracture）、无目标自身几何碎片、无人狗 ragdoll、载具坠地无翻滚。挂账条件明确：毁伤树/冲量通道/碰撞预备均在位，属"接线+资产"工作非架构缺口 |
| S6 | 🟡 离线子集已修复 | **表驱动渲染剖面链打通**（详见 EXECUTION_LOG §25）：环境表 time_of_day 入 `sun_*` 三参数（(自) 占位+方向纪律钉）；`testbed/s0/render_profile.py` 纯函数派生——雾密度由 optics ε×visibility Koschmieder **单源**推导（与 s2 感知闸门同参永不分叉，R=V⇒T≡ε 锚点钉），visibility 缺⇒显式 null；run 第 7 产物 `render_profile.json`+manifest.render；UE `ApplyRenderProfile()`（env `FPV_RENDER_PROFILE`，schema 串逐字同源，**env 未设零行为变化**）BUILD_EXIT=0；nullrhi 无头双跑实证（覆盖生效时序正确 + env 未设 `[RENDER]`=0 行）。**2026-12-31 联网解锁首批**（EXECUTION_LOG §26）：HDRI 天候变体 1→7（PolyHaven CC0 1K，扫描器天候标签机检）；desert/island 真实 DEM 回补（gold_butte/koh_tao，缺口集清空反向钉）+ 抓取管线 `tools/ingest_real_terrain.py` 入库补可复现性；denver 16bit 高度图补齐。残留挂账：雪夜 HDRI、sun_* UE yaw 换算（地图北向标定，同 S3）。**降水粒子画面已灰盒接通**（§31：`AFpvPrecipitationActor` ISM 灰盒，weather 四降水词驱动+晨昏曝光适配，雨丝/沙暴尘墙实拍入画；真天气 Niagara 资产仍挂账回换）。**sun_* 天文历标定已回填**（§28：Cooper+Kasten-Young 可审计公式，单源机检 9 钉；night 月光档保留 (自)）。**实拍验收已过**（§27：同机位 晴/夜雾/黄昏 三轮阶梯，画面随表参数单调调制）；顺带复活迁移断链的出图管线（+5 接线机检防复发） |
| M10 | ✅ 已闭环（§32） | **出厂想定 map 接线闭环**：desert→`L_Gen_desert`、maritime→`L_Gen_island`（原指从未落盘的 DesertOpen/IslandCoast）；example_scenario 保留 `CityBattle`（真实手工图锚点）。四出厂想定全部引用磁盘真实资产——原 S2/B1"兜底平面 2000m 罩不住想定域"由真实 DEM 幅面对销（desert 15.7km / island 19.3km，manifest `covers_demand=True`+坪点烘焙 PlayerStart）；机检参数化直指三钉，双想定 run 出证 explicit+vendor_real_model，UE island×夜雾冒烟 `[RENDER]` 月光档+`[DEPLOY]` 贴地 13.4m |
| M11 | ✅ 已闭环（§33） | **地图地理朝向标定**（S3/S6 共同残留销项）：探针三段链锚死地形图系**北=−Y/东=+X**（terrarium 镶嵌/PNG 无翻转 + import 探针文件左上=西北落 row0/col0 + §29 trace 锚死索引），单一来源 `tools/geo_convention.py`。顺藤摸出 city/urban 建筑双错位（探针读已存实锤）：位置映射与地形差 90°、`scale(h,w,d)` 楼体横放（竖直跨度=南北深度、z 按 h 虚浮）——统一为地理系（east→+X/north→−Y/高→Z，geo_to_ue+scale(w,d,h)），city 图街区自此与**同区域真实 DEM** 地理归位。太阳口径修正：表值本就是真天文罗盘（§28 正午=180 真南），引擎 yaw=azim+90 后往返不变量成立（island 夜雾冒烟 azim 337.5→yaw 67.5）。机检 +13（`test_geo_convention`：往返/正午/消费侧镜像钉） |
新增机检：`tests/test_s0_scenario_compiler.py::TestAuditGuards`（悬空目标/destroy 缺目标/平台越界/禁飞区越界/燃油越域 5 反例 + 出厂想定全过闸正例）、`tests/test_map_resolver.py::TestResolver::test_ground_coverage_warning`、`TestEnvEffectsTable::test_battery_capacity_direction_pinned`、`TestPerceptionSnapshot::test_wind_ratio_vs_typical`。出厂想定平台数变化引起的引脚同步（3→4）涉及 cli/e2e/s1_adapter 共 8 处。机检再加 `tests/test_m1_channel.py::TestLosMarkovKernel`（平稳/半群/极限/退化端/定义域 8 项）
+ 跨 tick_rate 统计不变 e2e。全量回归 **1013 passed, 0 failed**。
| M12 | ✅ 已闭环（§34） | **island 海水测深回补**（§26 残留"海水 0m 平台"销项）：GEBCO 2024（public domain 署名 DOI 入 upgrade_note）经 CEDA `/vsicurl/` 远程 Range 裁窗回补 77% 海水像元（min_z -13→-50.8m，陆值零扰动，IoU 0.911 配准闸过闸——首跑即拒错 Mercator 公式）；连锁发现坪点掉海（海床更平缓），`_find_pad` 补着陆闸（海平面+2m+逐级扩带），新坪 MSL+2.5m 陆上+冒烟 DEPLOY 贴地实证；manifest 证据链加固（部分模式崩溃不落盘+词条级采信反级联）。机检 +7（`test_island_bathymetry`）。残留如实：GEBCO 重力预测水深有 RMS 误差、礁区统一 -3m |
| M9 | 🟡 首切片已落地（§35，用户"记着实现"兑现） | **命中物理反馈**：运行时被击中实体（灰盒目标/雷达站）①受击短暂开 UE 模拟+沿命中方向冲量（脱附→模拟→冲量→到点回挂复位，连射幂等护栏）②摧毁 Body/Turret 脱附成真物理残骸（PhysicsOnly：查询关不再被锁定/挡线，物理开落地翻滚，炮塔=第一块几何碎片）；`FPV\|M9` 5 参数全参数化（关=旧行为保留）。BUILD_EXIT=0+双冒烟实证（受击 dv=160 回挂/残骸×4 无 Fatal），机检 +6。完整版残留（登记不静默）：无人机 UE 物理翻滚（现解析力矩）、平台类实体化、建筑 UDS 坍塌、ragdoll |
