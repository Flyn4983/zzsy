# UE 生态 MCP 调研 + 辅助工具评估 (2026-12-21)

## 结论速览
| 工具 | 判定 | 理由 |
|---|---|---|
| **Epic 官方 Unreal MCP** (引擎内置 `ModelContextProtocol` 插件) | ✅ **就用它, 零安装** | UE5.9 自带; 编辑器等价操作全暴露为 MCP 工具 (Actor/蓝图/材质/Niagara/GAS/StateTree/AI/自动化测试); 原生支持 OpenCode |
| chongdashu/unreal-mcp (MIT, TCP 55557) | ❌ 不用 | 社区前身, 能力被官方插件全面覆盖 |
| EngineWire ChiR24/Unreal_mcp (MIT, 5.0–5.9, 1.1k★) / ue-mcp db-lyon (MIT, `npx ue-mcp`) | ❌ 不用 | 后者是官方工具的封装桥, 我们直连官方 HTTP 即可 |
| blender-mcp (ahujasid) | ⏸ 暂缓 | 无头 Blender 脚本管线已跑通(可复现/可进git); 仅当需要 GUI 里人肉+AI 交互建模时再装 |
| **TripoSR** (MIT, 图生3D) | ❌ 不装 | 输出=粗壳网格+512²贴图, 达不到写实门槛; 训练集 Objaverse 商用版权灰色; 我们的三支柱(Blender程序化套件/Quixel·Fab免费/CC-BY)已覆盖且法源干净。**触发器**: 若日后需批量概念块模, 10 分钟可补装 |
| **SAM 2.1** (Apache-2.0, 分割) | ❌ 不装 | 当前无图像数据集/摄影测量管线, 无消费场景。**触发器**: 做真实照片→材质提取时 |
| **MaxKB** (GPL-3.0, RAG 问答应用) | ❌ 不装 | 职责与现有 memory MCP + docs/ 活文档完全重叠, Docker Web 应用与开发流不衔接。**触发器**: 非技术协作者进场 |

> 机器: RTX A6000 48G (跑任何一款都够) / node v24 / python 3.12 / Blender 4.5.18 LTS (`~/opt/blender-4.5.18-linux-x64/blender`)。
> 按"如需则装"原则评估后三者全部不装 → 省下 8GB+ 磁盘与常驻维护面。

## Epic Unreal MCP 启用步骤 (等 P4 编译窗口空出后执行)
插件实体已确认存在: `Engine/Plugins/Experimental/ModelContextProtocol/` + `Experimental/Toolsets/*` (EditorToolset/BlueprintToolsets/NiagaraToolsets/GASToolsets/StateTreeToolset/AIModuleToolset/AllToolsets…全家族)。

1. `FPVWar.uproject` Plugins 追加: `{"Name":"ModelContextProtocol","Enabled":true}`, `{"Name":"AllToolsets","Enabled":true}` (ToolsetRegistry 自动带上)。
2. 启动编辑器 → MCP server 自启于 `http://127.0.0.1:8000/mcp` (Editor Preferences → Agentic Workflows → Model Context Protocol 可查; 控制台 `ModelContextProtocol.StartServer [端口]`)。
3. OpenCode 连接: `~/.config/opencode/opencode.json` 的 mcp 段已预置(暂 disabled, 启用编辑器后翻 enabled)。备用: 编辑器内 Unreal Assistant 面板直接连 OpenCode; commandlet 场景加 `-ModelContextProtocolStartServer`, 多编辑器并行用 `-ModelContextProtocolPort=`。
4. **安全纪律**(官方文档明示): 服务端无鉴权(仅 localhost+Origin 检查) → 一次只允许一个 agent 对一个编辑器; 所有 agent 会话前 git commit, 会话后 `git diff` 审查 — 与我们的既有纪律一致。

## 收益定位
MCP 到手后的增量能力(相对现有 commandlet+pythonscript 无头流): 编辑器在线时的实时关卡搭建、蓝图/材质交互修改、Niagara 调参、性能剖析 — 主要服务 P5 城市战场布点与特效打磨。P2–P4 的无头编译/冒烟管线不变。

## ✅ MCP 实测通过 (2026-12-21)
- .uproject 加 `ModelContextProtocol`+`AllToolsets` 后，起服命令:
  `UnrealEditor-Cmd <uproject绝对路径> -ModelContextProtocolStartServer -ModelContextProtocolPort=8000 -nullrhi -unattended -nopause -nosplash`
- initialize 握手成功: serverInfo=`unreal-mcp 5.9.0-61469031`, 25 toolsets(`list_toolsets` 可枚举), 4 meta-tools(工具搜索制, 需先 search/list 再 call)。
- `~/.config/opencode/opencode.json` 的 unreal 已翻 `enabled:true`（opencode 重启后生效）。
- 纪律: 同一时刻只允许一个编辑器实例占 8000; 会话前后 `git status` 审查 MCP 侧改动。
