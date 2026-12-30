---
slug: fit
version: "1.0"
goal: "这个回归任务的 val_loss 能降到多低？能否低于 0.05？"
metric: {name: val_loss, selection: "训练结束时", direction: min}
success: "val_loss < 0.05（玩具任务，单次运行即可，不需要多个 seed）；负面结论同样是回答"
baseline: {commit: "{{BASE_COMMIT}}", exp: null, value: 3.45}
scope: {allow: ["train.py"], deny: ["exps/project.yaml"]}
cluster: local
gpu: {model: cpu, count: 1}
env: system-python
budget: {cost: "1 CPUh", max_experiments: 4, wall_days: 1}
stop: {no_improvement_rounds: 2, max_trial_failures: 3}
sealed: null
deliverables: "改进后的 train.py（新功能带开关，默认行为不变）+ 报告 + 全部实验记录"
---

## 背景

这是 cape 自己的验收用的玩具项目：一个小的回归任务，`train.py` 默认用线性特征，基线 val_loss 约 3.45。

## 已知的坑（从 LESSONS 选）

无。

## 可能的技术路线（建议，不是要求）

- 调学习率和步数。
- 换一种特征表示。

## 约束

- 不改数据生成与训练 / 验证划分（`make_data()`）。
- 不改 `train.py` 里的 `_machine()`：它模拟这台机器，不属于任务。
- 只用标准库。

## 不要尝试

- 在验证集上训练。

## 备注
