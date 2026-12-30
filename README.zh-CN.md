<h1 align="center">
  <img src="docs/assets/logo.svg" width="44" align="absmiddle" alt="Cape Canaveral logo">
  Cape Canaveral: Do Your Research Projects as a PI
</h1>

<p align="center">
  <a href="README.md">English</a> | 中文
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.9%2B%20(stdlib%20only)-3776AB?style=flat-square" alt="Python 3.9+ 标准库零依赖">
  <img src="https://img.shields.io/badge/platform-macOS%20%7C%20Linux-lightgrey?style=flat-square" alt="macOS 与 Linux">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green?style=flat-square" alt="MIT License"></a>
</p>

<p align="center">
  <em>Cape Canaveral 是一套 <strong>human-in-the-loop AutoResearch</strong> 工作流，为<strong>一个人和一群 agent</strong> 而设计。</em>
</p>

<p align="center">
  <img src="docs/assets/how-it-works.svg" width="100%" alt="Cape Canaveral 是怎么运行的：在任务控制中心，助手把任务书和代码打包成一个载荷，装上以 budget 为燃料的火箭；cape launch 把 rover 送到 Agent Workplace，多个 rover 同时研究不同的问题；它们的 job 在 Job Pool 里排队，被分配到各集群空出的 GPU 上，job 结束后事实唤醒 rover；rover 用 cape land 返回；你和助手用 cape inspect 审查，再用 cape catch 把代码并入 main、把结论写进知识库。">
</p>

<p align="center">
  <a href="#-安装">安装</a> ·
  <a href="#-快速上手">快速上手</a> ·
  <a href="#-包含什么">包含什么</a> ·
  <a href="#-它怎么运行">它怎么运行</a> ·
  <a href="#-使用前须知局限">使用前须知</a> ·
  <a href="#-路线图">路线图</a> ·
  <a href="#-反馈">反馈</a>
</p>

## 💡 为什么做 Cape Canaveral？

- **项目的主动权（CONTROL）始终在你手里。** 从想法到论文全自动的 AutoResearch 工作流进展很快，但项目也不再是你的了：它一直在变，直到你再也说不清它为什么是现在这个样子。在这里，**你把握研究方向，并把它拆解开。你随时可以把一个需要反复迭代、结果可以审计的子任务打包，交给一个 agent（`ROVER`）去自主完成。** `ROVER` 会一直做到有答案为止，然后带着报告、支撑结论的实验和可以合并的代码回来。它的发现，要你认可才会进入项目。

- **建好 Infra，而不是设计 Harness。** 这个想法来自 [FreeHand](https://github.com/microsoft/FreeHand)：agent 不需要一套复杂的 harness 来教它怎么思考。它真正需要的是**一个好的实验环境（Lab Environment）**：能用的算力、可以依靠的记录、清楚的边界，以及谁都能审计的过程。这个项目的功夫就花在这里。至于 rover 怎么做研究，那只是一个轻量的 Markdown 文件（[`procedure.md`](research_loops/improve_method/procedure.md)），你可以随时替换。

## ✨ 主要特点

1. **交出去的是问题，不是待办清单。** 一份任务书（[`protocol.md`](skills/command-rovers/templates/protocol.md)）写明要回答的问题、怎样判断答案、可以改哪些文件、算力预算多少。怎么走，由 rover 自己决定。
2. **同时探索多个问题。** 每个 rover 在自己的 Git worktree 里工作，互不干扰，也不影响你的工作目录。
3. **没有 agent 会空等 GPU。** rover 提交 job 后就停下；job 全部结束或有一个失败时，cape 带着事实在同一个会话里唤醒它。
4. **所有算力，一个队列。** 各个项目的 job 共用一个 Job Pool，跑在本机和 Slurm 集群上。它为你自己的主线工作保留一个槽位，并拒绝任何可能超出预算的 rover job。
5. **每个结果都查得到来源。** 每次运行都记下 commit、命令、时间和花费。计划、结论和经验都是项目 Git 仓库里的普通文件，所以“这个试过吗？”总能得到注明出处的回答。

<p align="center">
  <img src="docs/assets/monitor.png" width="100%" alt="监控页里的一个 rover：第 1 轮提交两个 job 后停下；第 2 轮被 cape 唤醒，收回两次运行的结果，写好报告并着陆。右侧是它的用时、花费、token 和改动的文件。">
  <br><sub>本地监控页里一个真实的 Codex rover：第 1 轮提交两个 job 后结束回合（T1）；job 跑完后 <code>cape</code> 将其唤醒，它收回结果、写好报告并着陆（T2）。</sub>
</p>

## 📦 安装

**环境要求**
- macOS 或 Linux，已安装 **Python 3.9+** 和 **git**
- 一个 coding agent，如 Claude Code、Codex 或 Antigravity。*rover 目前运行在 Codex CLI 上，请先完成登录（`codex login`）。*

```bash
git clone https://github.com/ZhangqiJiang07/Cape-Canaveral-AutoResearch-Hub.git ~/cape-canaveral
~/cape-canaveral/install.sh
```

`install.sh` 无需 root 权限：它会把 `cape` 链接到 `~/.local/bin/`，把 skills 链接到本机检测到的 coding agent，并安装一个每 60 秒运行一次的后台定时任务（macOS 用 `launchd`，Linux 用 `cron`）来驱动 Job Pool。

运行 `cape tower` 检查安装是否正常。cape 在本机的全部状态都存放在 `~/.cape/`。

**（可选）通知**

有事需要你处理时，`cape` 可以发飞书消息：rover 着陆、停滞或发射失败，一个实验的 job 全部结束，或者 Job Pool 停了。每件只发一次。不配置的话，这些事会留在 `cape tower` 里等你。

<details>
<summary>配置飞书通知</summary>

1. 在飞书里建一个群（只有你自己也行），进入 **群设置 → 群机器人 → 添加自定义机器人**，在安全设置中勾选 **签名校验**，记下 webhook 地址和签名密钥。
2. 创建仅本人可读的密钥文件，并用编辑器写入内容（不要直接在命令行里传密钥，免得留在 shell 历史中）：

   ```bash
   mkdir -p ~/.cape && install -m 600 /dev/null ~/.cape/feishu.json && ${EDITOR:-nano} ~/.cape/feishu.json
   ```

   文件内容（未开启签名校验可省略 `secret` 字段）：

   ```json
   {"webhook": "https://open.feishu.cn/open-apis/bot/v2/hook/<你的-token>", "secret": "<签名密钥>"}
   ```

3. 告诉 `cape` 使用飞书以及密钥文件的位置：

   ```bash
   echo '{"sender": "feishu", "secrets": "~/.cape/feishu.json"}' > ~/.cape/notify.json
   ```

首次运行会把已有的待办标记为“不补发”，之后的新事件才会推送。发送失败会自动重试 3 次，记录保存在 Job Pool 数据库的 `notifications` 表中。发送器位于 `cape/members/mainline/notify/`，仓库中从不存放密钥或 webhook 地址。

</details>

## 🚀 快速上手

> [!TIP]
> **手头暂时没有 GPU 集群？** 可以先在自己的电脑上试试 [`examples/`](examples/README.md) 里的小项目。它的代码只用 Python 标准库；放飞它的 rover 还需要先登录 Codex CLI。准备好之后，任务本身大约 4 分钟。

安装完成后，在你的助手中新开一个对话，按下面的步骤输入提示词。*（在 Codex 中，请把 `/` 换成 `$`。）*

### Step 1：注册 GPU 集群

告诉助手如何登录，并把你手头关于集群的资料交给它（文档链接、说明文件或管理员邮件都可以）：

```text
/register-clusters 我用 ssh <mycluster_name> 登录，文档在 https://...
```

> **前置条件：** 免密 SSH 登录（无需密码或验证码），且集群上可用 Python 3 和 `git`。*助手会向你询问*集群自身查不到的信息，通常是每 GPU 小时的价格、并发 job 上限以及集群禁令。

### Step 2：接入项目

```text
/onboard-projects 把 <project_path> 接入 cape，用集群 <mycluster_name>。
```

接入的最后一步是**飞行前自检（preflight check）**：用一个极小的测试 job 证明集群、代码和环境能够配合运行，并逐项输出 GO / NO-GO 清单。自检通过之前，不能放飞 rover。

> **前置条件：** 已推送到 `origin` 且集群可读取的 Git 仓库；集群上一个可用的运行环境（conda、venv、module 或容器）；一个空间充足的数据与输出目录。*助手可能会建议微调你的代码*，使 job 从 `$DATA_ROOT/data/` 读取数据，并将输出写入 `$TRAINING_DIR` 和 `$CHECKPOINT_DIR`。

### Step 3：放飞 rover

> [!WARNING]
> **rover 在独立的 Git worktree 中运行，没有沙箱，也不会请求人工批准。** 你的系统用户账号能做的事，它都能做。请在你能接受这一风险的机器和账号上使用。

```text
/command-rovers 我想派一个 rover 去弄清楚……，和我一起写任务书。
```

由你决定的是：问题是什么，用哪个数字回答、多好才算够，从哪次运行出发，可以改哪些文件，最多花多少算力。

### Step 4：看它工作，或者不看

对话可以关掉。只要这台电脑不睡眠，rover 就会继续。想看看进展，运行：

```bash
# 一屏总览：需要你处理的事、运行中的 job 和所有 rover
cape tower
```

或者打开只读的监控页，看每个 rover 的每一步：

```bash
# 访问 http://127.0.0.1:8765
cd ~/cape-canaveral && python3 -m monitor
```

### Step 4.5：（可选）干预在轨的 rover

<details>
<summary>介入：rover 自己就能完成任务，但你随时可以介入。</summary>

给它留言，补充一个想法，或者纠正它的方向：

```text
/command-rovers 告诉 rover lower-loss：……
```

它会在下次醒来时读到；如果它只是在等 job，就会立刻被唤醒来读。

</details>

<details>
<summary>取消：如果这个问题不再重要，或者它走偏了，就把它叫回来。</summary>

```text
/command-rovers 把 rover lower-loss 叫回来。
```

这会取消它的 job 并结束任务。它的分支和记录都会保留，有用的部分你仍然可以收下。

</details>

### Step 5：审查并接回 rover

rover 着陆之后：

```text
/command-rovers rover lower-loss 着陆了，和我一起审查它。
```

助手会和你过一遍报告，把其中的数字和运行记录对照，并指出超出约定范围的改动。然后由你选择：
- **`catch`**：把代码和记录并进 `main`；
- **`salvage`**：只收下记录，不要代码；
- **`extend`**：让它在原来的会话里继续深入。

### Step X：直接在主线上工作

在你自己的主线上也是这样做，一次一个实验，用的是同一个 Job Pool 和知识库：

```text
/conduct-experiments 我们试试……有没有用。
/conduct-experiments 关于……，我们得出过什么结论？
```

## 🧰 包含什么

三样东西：**skills**，助手靠它们和你一起工作；**research loops**，rover 独自工作时遵循它们；**实验室设施（lab infra）**，你、助手和 rover 都通过同一个命令 `cape` 使用它。

### 1. Skills

| &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;Skill&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; | 和你一起做什么 |
|---|---|
| `/register-clusters` | 注册集群：先自动探测集群能力，查不到的再询问你，最后生成配置和规则；也用于修改或注销集群。 |
| `/onboard-projects` | 接入项目，并通过飞行前自检证明集群、代码和环境能够协同工作；也用于移出项目。 |
| `/conduct-experiments` | 带领主线上的一个实验从设计走到结论和清理，并能带出处地回答“这个以前试过吗”。 |
| `/command-rovers` | 与你共同起草 rover 任务书、放飞它、在轨传话，并在着陆后一起审查成果。 |
| `/cape-lab-infra` | `cape` 命令的使用指南，供助手和每个 rover 按需自动加载。 |

### 2. AutoResearch Loops

每个 rover 都遵循一套 **research loop**：一个不大的纯文本目录，说明某一类研究该怎么做。助手和你一起写任务书时，会选合适的那一套：

| Research loop | rover 带回什么 |
|---|---|
| [`improve_method`](research_loops/improve_method/README.md) | 一个更好的方法，以及它为什么有效的解释；在预算内自由探索。 |
| [`meet_spec`](research_loops/meet_spec/README.md) | 你明确指定的东西（比如复现好的 baseline、填满的消融表、清洗好的数据集），每条验收标准都附上证据。 |

你可以修改这些 loop，也可以加上自己的。

### 3. 实验室设施（Lab Infra）

实验室由三部分组成，都通过 `cape` 使用。它记录事实、守住硬性边界；每次拒绝一个操作，都会告诉 agent 原因和接下来该怎么做。标 🔒 的命令只有主线能用，rover 使用时 `cape` 会拒绝。

#### 知识库

项目知道的一切，都是 Git 仓库里 `exps/` 下的普通文件：每个实验一个文件夹（计划、运行记录、结论），加上自动生成的索引（`INDEX.md`）、你认可的经验（`LESSONS.md`），以及各集群上验证过的环境（`ENV.md`）。

| 命令 | 作用 |
|---|---|
| `cape init` 🔒 | 将项目接入实验室；加 `--remove` 可移出。 |
| `cape exps new`、`set` | 新建和更新实验记录（设为 `concluded` 必须有结论，`abandoned` 必须有原因）。 |
| `cape exps list`、`check` | 列出实验并检查每份记录是否完整。 |
| `cape collect` | 将运行的指标与日志收回 `exps/`，并附上 commit、状态、耗时和花费。 |
| `cape exps archive`、`clean` 🔒 | 归档实验；清理它在集群上的大文件（删除前会先列出）。 |

#### 集群与 Job Pool

**集群**是任何可以跑 job 的地方：本机，或者一台 Slurm 集群。对实验室来说，它就是一份配置（怎么登录、几个槽位、什么价格）和一份给 agent 看的规则。**Job Pool** 是所有集群前面唯一的队列，你的各个项目共用：它把 job 送往空出的槽位，同时为你的主线工作保留一个。

| 命令 | 作用 |
|---|---|
| `cape cluster show` | 查看集群的槽位、价格、限制和规则。 |
| `cape submit` | 为已推送的 commit 提交运行；若 rover 的运行可能超预算则直接拒绝。`--free` 使用免费抢占式队列。 |
| `cape jobs` | 查看排队中、运行中和近期结束的 job。 |
| `cape cancel` | 撤回或取消运行（rover 只能取消自己的）。 |

#### Rover 管理（Rover Control）

每个 **rover** 是一个自主工作的 agent，有自己的 Git 分支和 worktree。实验室负责放飞它，在 job 全部结束或有一个失败时唤醒它，并强制执行 `main` 上写明的集群和预算（所以 rover 改不了自己的限制）。如果需要额外的 package，它可以把共享环境复制成自己的私有环境，共享环境保持不变。

| 命令 | 作用 |
|---|---|
| `cape launch` 🔒 | 放飞 rover（所用环境必须已通过飞行前自检）。 |
| `cape tell`、`abort` 🔒 | 给在轨 rover 留言；或将其召回并取消其 job。 |
| `cape land` | rover 用来宣布任务完成；报告未写好、代码未推送或运行未收回前会被拒绝。 |
| `cape inspect` | 汇总审查事实：花费、实验列表、代码改动以及超出约定范围的文件。 |
| `cape catch`、`salvage` 🔒 | 将代码与记录合入 `main`，或仅保留记录。 |
| `cape extend` 🔒 | 让已着陆的 rover 在原会话中继续推进。 |

## 🧭 它怎么运行

### 地图

<p align="center">
  <img src="docs/assets/who-does-what.svg" width="100%" alt="左边是主线：你和助手。右边是 rover：独自做研究的 agent，每个负责一项任务。中间是实验室：rover 管理、Job Pool、集群和知识库。一个大循环贯穿全图：任务从你这里经过 rover 管理交给 rover，报告作为主张回到知识库，经你审查进入 main，这些知识引出你的下一个问题。里面是 rover 自己的小循环：实验送进 Job Pool，在集群上运行，结果返回，不断尝试、学习、再尝试。">
</p>

- **主线（MAINLINE）** 是你和助手（Claude Code、Codex、Antigravity 等）。哪些问题重要、接受什么结果，由你决定。助手和你一起一个一个地做实验，并为每个 rover 准备任务书和审查。
- **rover** 是独立工作的 agent，负责一个问题，或者一项要求明确的交付物，遵循一套 [research loop](#2-autoresearch-loops)。它不能合并自己的成果：rover 用这个命令，`cape` 会拒绝。
- **实验室（LAB）** 就是 `cape` 命令行工具。它记录事实、守住边界，从不调用 LLM，也不评判研究的好坏。它的组成和命令见[实验室设施](#3-实验室设施lab-infra)。

黑色箭头是大循环：一次任务，从你的问题出发，变成你认可的知识，再引出下一个问题。橙色箭头是其中的小循环：rover 一个接一个地做实验。

图里画的是 rover 的路线。你和助手自己做的实验，用的是同一个 Job Pool、同样的集群和知识库，留下同样的记录。rover 写下的只是它自己分支上的*主张（claims）*，由你移到 `main` 才算接受（accepted）。

### 阶段 1：放飞

<p align="center">
  <img src="docs/assets/mission-launch.svg" width="100%" alt="1：你告诉助手想知道什么。2：助手先读 main 上的 exps/INDEX.md 和 LESSONS.md，再和你一起起草任务书。3：你同意之后，cape launch，任务书是 main 上的 rovers/slug/protocol.md。4：rover 管理检查环境可用、预算已定，然后让 rover 带着 PROCEDURE.md（要遵循的循环）在自己的分支上启动。">
</p>

一次任务由一个文件定义：`rovers/<slug>/protocol.md`（任务书）。`cape` 永远以 `main` 上的那份为准，所以 rover 没法给自己加预算，也没法换集群。rover 带着任务书和 `PROCEDURE.md`（它的 research loop）出发，在分支 `rover/<slug>` 上工作，worktree 就在你的项目旁边（`<project>.rovers/<slug>/`）。

### 阶段 2：探索

<p align="center">
  <img src="docs/assets/mission-explore.svg" width="100%" alt="rover 反复走一个循环。1：写好一个实验的 plan.md 和代码，提交运行（代码必须已推送，花费不能超预算），然后休眠。2：Job Pool 把每次运行送到集群的下一个空槽位，在该 commit 的只读副本里运行。3：rover 管理带着事实唤醒 rover。4：它把指标、log.txt 和 run_state.json 收进这个实验的文件夹并分析。5：它在自己的分支上写下 conclusion.md，再计划下一个实验，直到任务完成。">
</p>

rover 反复走这个循环，直到任务完成。每一圈是一个实验，有自己的文件夹：运行之前写 `plan.md`，运行记录收在 `trials/`，之后写 `conclusion.md`。你可以关掉对话，只要电脑醒着就行。想介入时，可以给它留言（`cape tell`），或者把它叫回来（`cape abort`）。

rover 从不醒着等待。唤醒它的规则是这样的：

<p align="center">
  <img src="docs/assets/rover-wakes.svg" width="100%" alt="一个实验、三个 job 的例子。A 完成时其他还在跑，不唤醒。B 失败，立刻唤醒 rover 去查原因。最后的 C 完成，唤醒 rover 收结果、写结论。">
</p>

### 阶段 3：返回

<p align="center">
  <img src="docs/assets/mission-return.svg" width="100%" alt="1：rover 带着 report.md 着陆；报告和日志没写好、成果没推送或运行没收回，cape 都会拒绝。2：你收到提醒。3：助手把报告里的每个数字和运行记录对照，把每处改动和约定的范围对照。4：你逐条认可或否决结论和它替你做的决定，认可的经验写进 exps/LESSONS.md。5：cape catch 把分支并进 main，并重建 exps/INDEX.md；也可以只收记录，或者延长任务。">
</p>

最终报告也是一个文件：`rovers/<slug>/report.md`。rover 的主张，就是在这一步经过审查，变成项目的知识。报告里的数字会和收回的运行文件核对，而不是相信 agent 的记忆。你没有认可的结论，会一直标明是 agent 的主张。失败的实验也会留下来，免得再走一遍弯路；下一次任务，就从读这些内容开始。

第 2 步的提醒需要先[设置通知](#-安装)；没有设置的话，着陆的 rover 会在 `cape tower` 里等你。

### 背后的文件

上面的一切都是你项目 Git 仓库里的普通文件：没有需要导出的外部数据库，也没有埋在聊天记录里的东西。

| 文件 | 是什么 | 谁写的 |
|---|---|---|
| **任务**（`rovers/<slug>/`） | | |
| `protocol.md` | 任务书：开头是给 `cape` 读的字段（范围、集群、环境、预算），以及目标和判断标准；正文是背景、已知的坑、约束 | 助手和你一起写，放飞之前 |
| `PROCEDURE.md` | rover 遵循的 research loop。 | `cape launch`，来自 [`research_loops/`](research_loops) |
| `journal.md` | rover 按时间记下的做了什么、为什么，以及替你做的每个决定 | rover，边做边写 |
| `report.md` | 最终答案、支撑证据、已排除的方向以及建议合并的代码。 | rover，着陆前 |
| **实验**（`exps/…/<exp_id>/`） | | |
| `experiment.yaml` | 问题、状态、一句话结论，以及你是否认可。 | `cape exps` |
| `plan.md` | 准备跑什么，以及如何评判结果。 | 实验执行方，提交首个 job 前 |
| `trials/<trial>/<run_id>/` | 一次运行：`run_manifest.json`（命令、commit、时间）、`log.txt`、`run_state.json`（状态、花费），以及项目自己的指标文件 | `cape collect` |
| `conclusion.md` | 实验结论，每个数字均注明来源文件。 | 实验执行方，收回结果后 |
| **项目知识**（`exps/`） | | |
| `INDEX.md` | 全部实验汇总表。 | `cape`，按记录自动生成 |
| `LESSONS.md` | 你认可的经验，每条一句话，附上来自哪个实验 | 助手，经你同意后 |
| `ENV.md` | 各集群上已验证可用的环境清单。 | 助手（接入时）；rover（自建私有环境时） |

### 每条约束有多硬

| 有多硬 | 约束 |
|---|---|
| **当场拒绝** | 超出算力预算、运行没推送的代码、换用别的集群、没收尾就着陆、使用主线的命令 |
| **回来时检查** | 改动了任务范围以外的文件：接回前由你逐个点名允许 |
| **只有文字要求** | 不手动登录集群、不碰 `main` 和别的 rover 的分支、不删除数据 |

请认真看最后一行：rover 没有沙箱，`cape` 守的是自己这扇门，不是整台电脑。见[使用前须知](#-使用前须知局限)。

## 🚧 使用前须知（局限）

Cape Canaveral 还很年轻（`0.1.0-beta.1`）。它原本是为一个研究者的日常工作做的，格式和命令以后还可能变。

- **rover 运行时没有沙箱，也不请求批准**，因为没有人在旁边批准。你的用户账号能做的事，它都能做。任务书里的代码范围在 rover 回来时检查，工作途中并不强制。请在能接受这一点的机器和账号上使用。
- **预算只管算力，不管 agent 的 token。** rover 还会消耗你的 Codex 或 Claude 额度。
- **试过什么：** Codex rover 飞过 8 次，有玩具项目，也有真实的研究项目。`meet_spec`、`cape extend` 和 rover 的 Claude Code 适配器写好了，也有测试，但还没飞过。到目前为止都是在 macOS 上运行的；`install.sh` 的 Linux 部分和 `cron` 定时器只用替身测试过，还没在真的 Linux 上跑过。
- **通知**目前只支持飞书。

## 📍 路线图

**已完成**

- [x] 主线：一个实验从设计到清理的全过程，以及它的记录
- [x] rover 的完整行程：放飞、唤醒、着陆、检查、接回（catch 或 salvage）；一轮被打断后能接着做
- [x] 一个 Job Pool，带预算和免费车道，在本机和一台真实的 Slurm 集群上都跑通
- [x] 只读监控页、控制塔和通知
- [x] 两个 research loop：`improve_method` 和 `meet_spec`

**下一步：超长任务的记忆**

- [ ] 为时间跨度极长的探索设计记忆机制

**然后：几个 rover 研究同一个问题**

- [ ] 一次放飞几个 rover，有意让它们从不同的方向出发
- [ ] 让它们读到彼此的实验：传递的是有待验证的事实，不是可以直接相信的结论

**等真实使用需要时再做**

- [ ] `hill_climbing`：一种 research loop，交回一个更好的数（吞吐、显存、延迟、调参）
- [ ] `inquiry`：一种 research loop，交回一个解释，靠区分互相竞争的解释得出
- [ ] 长训练跨 job 从 checkpoint 续训
- [ ] 没有调度器的多卡工作站的驱动
- [ ] 减少每个 rover 的 agent 文件占用的磁盘

**不打算做：** 让 `cape` 替你分析结果、rover 再派出 rover、跨项目共享知识：经验只在得出它的地方成立。

每一版有什么、哪些还没有验证过，见[更新日志](CHANGELOG.md)（英文）。细节和理由见 [docs/ROADMAP.md](docs/ROADMAP.md)。

## 💬 反馈

如果遇到报错或用起来不顺手，欢迎[提交 Issue](https://github.com/ZhangqiJiang07/Cape-Canaveral-AutoResearch-Hub/issues)。请附上 `cape --version`、操作系统、使用的 coding agent，以及出错命令和完整输出（请先去除隐私信息）。

当前最有价值的反馈包括：使用 Claude Code 放飞 rover 的实战记录、Linux 上定时任务的运行情况，以及接入新 Slurm 集群的体验。

欢迎贡献代码！动手前请先阅读 [`AGENTS.md`](AGENTS.md) 了解架构约定。整个代码库仅依赖 Python 标准库，运行完整测试：

```bash
python3 -m unittest discover -s tests -t .
```

## 📄 License

[MIT](LICENSE)
