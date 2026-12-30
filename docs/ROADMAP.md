# Roadmap

现状与接下来要做的事。

## 现状（2026-12-30）：收尾第一个 beta

- **这一版有什么、哪些还没验证过**：见 [CHANGELOG.md](../CHANGELOG.md)，只在那里写一份。
- **最近做的**：`install.sh`，`register-clusters` 和 `onboard-projects` 两个 skill，注销项目和集群，`cape submit --env`，
  `cape tower` 改成表格，research loop `meet_spec`，README 重写（英文、中文，附流程图）。
- **试飞**：rover 飞过 8 次，都用 Codex：toy、本机快速上手的 `hello`，以及一个真实项目。试飞记录未公开。

## 发布之后

先用一两周，按真实使用中遇到的问题决定下一版做什么。候选：

- **`meet_spec` 试飞**：用真实的 baseline 任务，从 launch 走到 catch。顺便看两件没验证过的事：计算节点能不能联网装包，
  job 里能不能直接用 `conda`。
- **超长任务的记忆**：为时间跨度极长的探索设计记忆机制。还没有方案。
- **一箭多星**：现在一个 protocol 只放飞一个 rover，一个 rover 的搜索宽度对一个科学问题不够。
  想法：按凝练出的科学问题，决定要不要并行探索几个方向，一次放飞几个 rover。不限制每个 rover 的资源，要想清楚两件事：
  1. **出发点怎样更 diverse**：几个 rover 不能都从同一个最显然的方向出发。起点：放飞前由主线和 leader 把问题拆成几个
     互相竞争的方向（不同的假设、不同的方法族），每份 protocol 写明自己的方向，并把兄弟 rover 的方向写进"不要尝试"。
  2. **rover 之间怎么通讯、怎么站在别人的肩膀上**：起点：通讯只传事实，像现在的唤醒一样（"兄弟 rover B 结束了实验 X，
     summary 是……，记录在它分支的哪个文件"）；rover 能只读兄弟的实验记录；兄弟的结论没有经过 leader 认可，
     用的时候当作待验证的先验，记进"替人做的决定"。
  已有的相关约定：范围越窄，合并越干净（并行的 rover 用 `scope` 把代码范围隔开）。
- **rover 的 agent 主目录占本机空间**：catch、salvage 之后，`~/.cape/rovers/<项目>/<slug>.agent/` 一直保留（只有同名 slug 重新 launch 才删），
  每个约 40 MB，大头是 codex 的插件缓存（`plugins/` 34 MB、`cache/` 3 MB），会话本身不到 1 MB（2026-12-25：5 个 rover 共约 206 MB）。
  长期用、并发多个 rover 时会一直涨。想法：回收后删掉插件缓存，留 `sessions/`、thread 历史和唤醒日志（轨迹分析和"着陆后再出发"要用）；
  或者让各个 rover 的主目录共用一份插件缓存（像 `auth.json` 那样链到 `~/.codex/`），飞行中也省。

## 等真实需要出现再做

- **`hill_climbing`**（research loop，只交回一个更好的数：吞吐、显存、延迟、调参）。迭代逻辑参考
  [pi-autoresearch](https://github.com/davebcn87/pi-autoresearch)：一个实验 = 一批候选改动，按测量保留或退回，被丢弃的也留记录；
  protocol 写明必须通过的检查和不能明显退步的次要指标。
- **`inquiry`**（research loop，交回一个解释，没有目标值）：提出几个竞争的解释，实验前写下每个解释预言什么，按结果排除；
  交回时写明哪些被排除、凭哪个实验，哪些还没有排除。
  这两个 loop，遇到现有的都不合适的真实问题时再做，用那个问题来试飞。
- **catch 进来的代码要干净**：rover 实验多了，不成立的实验会留下废代码。想法：`cape inspect` 列出每处改动来自哪个实验，
  以及最后一次运行之后代码又改了什么，由 leader 决定。
- **续训**：一个长训练跨几个 job，从 checkpoint 接着跑（job 能拿到上一次运行的目录）。
- **没有调度器的多卡工作站**：一个新的集群驱动，挑空闲 GPU 的事都在驱动里，Job Pool 不认识 GPU 编号。
