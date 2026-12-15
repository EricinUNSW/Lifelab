# LifeLab · 本地生命游戏实验室

基于 LifeScout、LifeChem Phase 2 和 Atlas 的 Linux 重构版。沿用 MIT 许可的 B3/S23 演化、对象编码、碰撞生成和验证逻辑。新的调度、数据层和网页共用一套成果数据库。无需 pip 依赖，无遥测，不下载或上传实验数据。

[旧库审计报告](AUDIT.md) · [源代码许可](LICENSE)

## 安装和迁移

Linux、Python 3.10+、g++（C++17）。使用普通用户，在本机可写的目录运行。首次调用编译便携内核。不要同时运行旧搜索器。迁移前确认备份成功，保留原目录及 WAL。仅使用可信的本地数据库。

```bash
mkdir -p ~/ComputationalLab
cd ~/ComputationalLab
git clone https://github.com/EricinUNSW/Lifelab.git LifeLab
cd LifeLab
./lifelab status
python3 -m unittest -v
```

**要继承历史进度，请在第一次 start 或 run 前导入。** 以下默认旧项目已通过 LifeRetire 隔离。如果未退役，将 source 改为 "$HOME/ComputationalLab"。脚本以 SQLite mode=ro 读取三库，保留 WAL，不以 immutable 模式忽略日志。SQLite 在有写权限时可能维护共享内存文件。若要完全隔离原件，按下面示例先复制到临时目录。无需传输对象目录。

```bash
set -e
source_dir="$HOME/ComputationalLab/Archive/LifeLegacy/originals/ComputationalLab"
stage=$(mktemp -d)
for db in LifeScout/data/search.sqlite LifeChem/data/chem.sqlite LifeChem/data/atlas/atlas.sqlite; do
    mkdir -p "$stage/$(dirname "$db")"
    cp "$source_dir/$db" "$stage/$db"
    for suffix in -wal -shm; do
        if [ -f "$source_dir/$db$suffix" ]; then cp "$source_dir/$db$suffix" "$stage/$db$suffix"; fi
    done
done
./lifelab import "$stage"
./lifelab status
echo "迁移副本保留在 $stage"
```

导入在单个事务内进行，已有运行成果时拒绝覆盖。支持本次 Phase 2 三库结构。保留原随机 seed、下一个索引、hits、原料 RLE 和枚举游标、seen、候选尝试次数、反应与链的原始 JSON、Atlas 历史的时间和反应数。沿用旧标准 16×16 搜索臂、reach 24、radius 5，新增 1024 代检查点。其他实验配置不应直接沿用游标。旧展示缓存、旧组合队列和统计辅助表不直接迁移。原布局保留，拆出的部件补入对象库，首次导入本批数据预计有 21,476 行对象。旧版完整桌面、Atlas HTTP 接口不兼容。

旧反应初始为 legacy，后台逐条重放再纳入网络和组合搜索。若需先完成全部复验，可在搜索停止时运行 `./lifelab verify`（前台占一个核心，Ctrl+C 后可继续）。此命令只验证反应，审计旧链请使用下面的独立审计命令。

## 使用

```bash
./lifelab start              # 一个计算进程，默认目标为单核的 35%
./lifelab open               # 仅开启本地查看器并打开浏览器
./lifelab status
./lifelab network            # 已验证的合成图，排除自环和 fusion
./lifelab stop               # 当前任务提交后退出
./lifelab close              # 停止网页服务
./desktop.sh                 # 可选，写入用户应用菜单的 lifelab.desktop
```

不导入也可以直接开始。可用 `./lifelab start --cpu 20 --max-mib 2048` 调整目标。前台有限运行用 `./lifelab run --limit 100`。单写者文件锁，SQLite WAL。默认数据库相关文件合计达到 4096 MiB 或磁盘剩余不足 512 MiB 在任务边界停止，检查 data/run.log。配额为近似均值，不是硬限制。迁移、离线审计、手动 verify 和网页独立于搜索配额。运行中备份请使用 SQLite backup API，或关闭进程后完整保留 data 目录。

调度器按累计 CPU 时间平衡随机搜索、碰撞枚举、旧反应复核、候选加深及组合，每个任务和断点在同一事务内。空队列会让出机会给随机搜索。候选最长 4096 代，资源越界单独记录。组合支持两至三阶段，要求中间布局经过空间对称和相位对齐、输入无提前干涉且最终局面逐格匹配。等待时间及输入几何有限，不保证穷尽所有路径。旧链保留原 JSON。实验记录不会因部件相同而删除。

查看器监听 http://127.0.0.1:8796/ 。顶部统计每 5 秒更新，列表手动刷新。可按对象编码或反应 ID 查找，回放、逐帧查看及导出初态 RLE。反应链和候选按 ID 检索。同码返回仅表示对象编码一致。局域网不开放端口，本机其他账户可能读取页面。

## 复现审计

在完成上面临时副本的同一终端里执行，输出目录必须尚不存在。最后一个参数是审计进程数，默认 1。

```bash
python3 audit.py "$stage" audit-out 2
python3 loops.py "$stage/LifeChem/data/chem.sqlite" audit-out/repeats.csv
python3 summary.py audit-out
```

离线审计、双向合成试验与日常后台相互独立。公开目录只做过一次有限对照，命令不联网。不要将导出的原始数据库或实验明细提交到仓库。
