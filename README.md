# nq-2018annual-release

新三板 2018年年度报告（2019年披露）全量结构化转换。

单一职责：下载 PDF → GNN 转 MD → 清洗 → 打包 PDF/MD → 发布 GitHub Release。
产物全部进 Release，不进 git 历史；网盘补传由沙箱侧从 Release 低并发拉取完成。

- 种子：7541 个 code（官网核验确认有 2018 年报）
- 队列：`pending.txt`，每轮消费 200，失败自动回队
- 自持：collect 提交 pending.txt → push 触发下一轮
