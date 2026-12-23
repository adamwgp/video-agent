# Video Agent — team evaluation preview (v0.1)

这是从既有视频制作 Agent 提取的独立、脱敏试验版。这是 v0.1 预览版，不是生产版，也不包含付费模型接入。2026-12-22 隔离测试：模型规划 9 项、同镜比较 7 项通过；未进行付费生成、真实客户素材或商业交付验收。

## 快速开始
- 仅需 Python 3.11+ 即可运行镜头路线和规格检查。完整技术质检、同镜比较需自行安装 FFmpeg/ffprobe、NumPy、OpenCV、Pillow；不要复制任何其他人的登录态或密钥。
- 运行 `python3 -m unittest discover -s scripts -p 'test_model_plan.py'`。有 FFmpeg、Pillow 及上述依赖后，可运行 `python3 -m unittest discover -s scripts -p 'test_compare_takes.py'`。
- 使用 `python3 scripts/route.py shot.json` 或 `python3 scripts/model_plan.py card.json`，参考各命令 --help。候选规格是历史核验范围，实际入口、限制、计费、商用资格需再验证；代码不会提交模型或付款。
- `direct.py plan` 核计划及预算；`direct.py qc` 核编码文件；`screen.py` 制作静音首看页。所有结论需实际输出、原速看片及真人验证，不以脚本自检代替。

## 首个团队试验：纯虚构、零新增外部费用
设计 5 秒 720p 镜头：三枚几何积木，前后动作可见，普通原创素材。本地先做白模；用 GPT Pro 拆解需求与动作，用 DeepSeek 做脚本检查、备选修改和文档。需要外部生成的，只给出候选模型及成本上限，未明确批准不提交。记录需求/版本/输入哈希、镜头结果、实际人时、总费用、返工次数及未过项。无外部模型不算失败；没有可用成片记未验收。

## 边界
不得接入真实客户或上传未经批准的数据；不要提交账号配置、凭据、日志、品牌、付费模型下载件或未获公开许可的素材。每个任务一位主写者，其他 AI 做核查；提交独立分支和 PR，由人审阅，不直接改正式工作流。
