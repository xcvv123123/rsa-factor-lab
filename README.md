# RSA FactorLab：大整数分解实验与可视化平台

本项目将开题汇报中的算法比较、底层算术计量、分解过程可视化、教学样本生成与调度落实为可运行的本地课程设计。后端使用 Python 标准库，前端为原生 HTML/CSS/JavaScript，无需数据库、Node.js、网络 API 或前端构建工具。

支持试除、Fermat、Pollard ρ、Pollard p−1、Williams p+1、ECM 阶段一、基础二次筛七种算法，并提供自适应预算分配与固定轮转对照。ECM 与 QS 是可读、可追踪的教学实现。项目不保证在短时预算内分解任意 160 位平衡半素数；预算耗尽会保留失败状态与已收集的指标。

## 立即启动

运行环境：Python 3.10 或以上、现代浏览器。Windows 解压后双击 `start.bat`。也可在项目目录执行：

```console
python server.py --port 8765 --open
```

浏览器访问 <http://127.0.0.1:8765>。Linux/macOS 可将命令中的 `python` 换为 `python3`。按 `Ctrl+C` 停止。端口被占用时改用 `--port 8766`。服务只绑定本机地址，运行后所有功能均可离线使用。

必需依赖只有 Python 标准库，因此不用先安装包。可选的 GMP 后端：

```console
python -m pip install -r requirements-optional.txt
```

没有 `gmpy2` 时自动使用 Python 任意精度整数。界面和实验结果会记录实际后端；比较耗时应使用相同后端。

## 能做什么

| 功能 | 使用方式 |
| --- | --- |
| 单次分解 | 输入十进制 `n`，选择七种算法或两种调度策略，设置时间、运算次数、随机种子与轨迹模式 |
| 算法教学 | 查看算法原理、实际迭代事件、关键整数与 GCD/模幂等算术记录 |
| 轨迹联动 | 步进或播放事件，定位同一 `op_id` 对应的算术调用；采样遗漏的关键调用保存在事件中 |
| 批量实验 | 同一个样本分别交给所选算法；按位宽、样本类型和重复次数运行 |
| 性能分析 | 成功率、成功样本 T50/T90、耗时与运算分布，以及明确标示局限的复杂度拟合 |
| 导出与复现 | JSON、CSV、JSONL 轨迹及可打印 HTML 报告；本地历史保存在 `data/jobs/` |

样本类型为 `balanced`（平衡）、`close`（相近因子）、`small`（小因子）、`smooth`（p−1 平滑）。生成器使用固定种子的伪随机数，供实验复现；不得用它生成真实密码密钥。生成结果包含已知因子，便于独立验证。网页/批量生成范围为 8–160 位，单次分解接受最大 512 位输入；宽度用二进制位数表示。

## 建议先跑这两组

1. 输入 `1000036000099`，选择 Fermat。其已知分解为 `1000003 × 1000033`，适合展示平方差与因子间距的关系。
2. 输入 `100160063`，选择 Pollard ρ。其已知分解为 `10007 × 10009`，可比较 Brent 与 Floyd 路径及 GCD 调用次数。

这些是有意选取的教学样本，不能据此声称破解了真实 RSA。详细演示步骤见 [docs/demo_guide.md](docs/demo_guide.md)。

## 命令行与批量复现

```console
python cli.py factor 100160063 --algorithm rho --seconds 2 --seed 42 --output data/rho.json
python cli.py generate --bits 96 --profile close --seed 42 --output data/sample.json
python cli.py batch examples/batch_config.json --output data/batch.json
python experiments.py --suite ablation --bits 40 --repeats 10 --output data/ablation.json
python experiments.py --suite benchmark --output data/benchmark.json
```

所有结果中的大整数以十进制字符串保存，避免浏览器 `Number` 超过 53 位精度后舍入。批量配置示例覆盖 64、80、96、112、128、144、160 位的结构样本与两种调度策略。批量总运行数最多 120；单次预算为 0.02–30 秒、20–2,000,000 次代理调用。

`experiments.py` 的消融比较 Brent/Floyd 和 `full/sampled/off/budget_only`。`off` 仍保留详细计量，`budget_only` 关闭逐操作计时、分类、轨迹和事件，仅保留总运算预算检查，因此也有预算簿记与函数调用成本。预置实际结果见 `examples/ablation_metering.json`。

`--suite benchmark` 按随附协议运行 378 次实验，拆分为 9 个合法的 42 次子批次；`--suite ablation` 默认写入 `data/ablation_metering.json`，保护随附原始示例。重跑耗时和预算耗尽数量会受机器负载、后端及计时截断影响，以新输出为准。

## 怎样正确读结果

- `factored` 表示找到并验证两个非平凡约数，二者仍可能为合数；`factor_primality` 单独给出素性检查结果。
- `prime` 表示素性预检通过，属于分类结果，不计作分解成功。小于 `2^64` 使用确定性 Miller–Rabin 基集合，更大整数为概率素性检查。
- `exhausted` 表示到达时间或运算预算，属于右删失观测；`not_found` 表示当前算法尝试结束未命中；`cancelled` 表示取消。
- 运算次数是 `ArithmeticProxy` 的调用次数。一次模幂只计一次 `powmod`，不拆分 Python/GMP 内部的乘法，也不等于 CPU 指令数。
- 墙钟耗时包含算法逻辑与计量成本。算术耗时只累计代理中实际函数调用区间。`trace_overhead_ms` 仅覆盖代理检查、计时、记录构造等部分成本；两者之差不能全部称为日志成本。
- 内存数值是单次代理调用中操作数和结果位宽的最大原始字节估算，不是进程 RSS 或算法峰值内存，未计入对象、临时空间、筛表和轨迹。
- T50/T90 仅在成功样本上计算；成功率的分母包括全部运行。对高超时组必须同时报告成功率与删失数量。
- 拟合的 1024/2048 位外推只演示小样本模型的风险，不是 RSA 破解时间或安全强度结论。实际安全建议需参照应用标准与专业工具，而不能由玩具数据外推。

## 测试与外部核验

```console
python -m unittest discover -s tests -v
```

Windows 也可双击 `run_tests.bat`。测试覆盖算法真实因子、Lucas 与椭圆曲线算术、筛关系同余式、预算/取消、轨迹计数、输入边界、统计删失语义。示例实验数据由实际运行产生；验证说明见 [docs/verification.md](docs/verification.md)。

交付的 `examples/sample_experiments.json` 和 CSV 保存 378 次本机短预算实验：64–160 位、平衡/小因子两类、每组 3 个样本、七算法加两种调度。每次上限 0.08 秒/30,000 次调用，包含大量预算耗尽，适合验证流程和删失语义。其测量说明见 [docs/measured_results.md](docs/measured_results.md)，不能把该短预算数据当作充分的生产性能评测。

可选外部核验不随项目捆绑 PARI/GP 或 yafu。安装后传入可执行文件完整路径：

```console
python cross_validate.py 100160063 --gp "C:\tools\pari\gp.exe" --output data/gp-check.json
python cross_validate.py 100160063 --yafu "C:\tools\yafu\yafu-x64.exe" --output data/yafu-check.json
```

工具未安装时不能声称完成了外部交叉验证。脚本保存原始输出和因子乘积验证结果；外部工具耗时包含进程初始化，不能直接等同于本项目算术耗时。

## 代码结构

```text
server.py                   本地 HTTP、后台任务、持久化与导出
cli.py                      命令行实验入口
cross_validate.py           可选外部工具核验
experiments.py              378 次协议复现与配对消融实验
factorlab/arithmetic.py     统一算术代理、预算、轨迹与计量
factorlab/algorithms.py     七种真实分解算法
factorlab/primes.py         素性检查与可复现教学样本
factorlab/runner.py         校验、调度、单次/批量实验
factorlab/analysis.py       分组统计、删失标识与复杂度拟合
static/                     离线前端
tests/                      自动化测试
examples/                   实际示例数据与批量配置
docs/project_report.md      中文课程设计报告
docs/demo_guide.md          答辩演示步骤
docs/verification.md        验证方案与证据边界
docs/references.md          可核验资料来源
```

课程设计报告和答辩口径见 [docs/project_report.md](docs/project_report.md)。
