# toy

一个玩具回归任务：从 x 预测 y。`train.py` 用梯度下降拟合，报告验证集上的均方误差 `val_loss`（越小越好）。

    cape submit --exp <exp_id> --trial <trial> -- python3 train.py [--features linear] [--lr 0.3] [--steps 2000]

指标写在 `$TRAINING_DIR/metrics.json`。100 步及以上的 run 约需 90 秒；少于 100 步的 run（smoke）立即结束。数据与训练 / 验证划分由 `make_data()` 固定。
