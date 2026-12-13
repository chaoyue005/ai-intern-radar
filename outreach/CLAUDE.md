# 外联模块（Outreach）· 构建与运行规范

## 0. 目的
本模块是 AI 实习雷达的一个独立模块。唯一目的：帮用户发出有效的冷邮件或私信，获得 AI 相关**非技术岗**的**远程**实习或工作机会。不新建独立产品，不改变公开网站的现有功能。

## 1. 两条流水线
- **流水线 A：推荐岗位外联**。输入：data/jobs.json 的 stats.top_picks。为每个推荐岗位判断触达渠道，并准备对应的触达内容。规范见 SPEC_job_outreach.md。
- **流水线 B：目标人物发现与外联**。输入：用户已登录浏览器中的 LinkedIn 和 X（只读）。找到经过核实的 AI 相关人物，并准备外联内容。规范见 SPEC_people_discovery.md。
- 两条线共用：证据库、冷邮件标准（SPEC_cold_email_standard.md）、审稿、外联记录表、去重规则、人工确认。

## 2. 用户背景（只读，不得改写或夸大）
用户的学校、所在地、毕业时间、到岗条件、目标方向和关注行业，都写在私有档案 `$OUTREACH_PRIVATE_DIR/profile.md`，**不放进公开仓库**。代码和 agent 只从那里读取。
用户的一切经历和数字只能来自私有证据库中标为“已确认”的条目。

## 3. 硬约束（任何组件、任何阶段都不得违反）
1. 只创建草稿，**绝不自动发送**任何邮件或消息，绝不提交任何申请表单。
2. 不编造、不夸大用户经历；不编造对方信息。对方的每条事实都必须带来源链接和访问日期。
3. 不猜邮箱，不用付费数据库推测个人联系方式，不批量抓取个人信息。只用公开写明的邮箱；没有就改为私信草稿，由用户手动发送。
4. LinkedIn 和 X 只读：不加好友、不点赞、不关注、不私信、不评论、不批量导出；每天打开的个人主页不超过 40 个；遇到验证码或访问异常立即停止并记录。
5. 隐私：证据库、候选人数据、草稿、外联记录全部存放在仓库**之外**的私有目录（环境变量 OUTREACH_PRIVATE_DIR，默认 ~/AI-Intern-Radar/private/），并在 .gitignore 里兜底排除。**禁止**写入 data/、web/ 或任何会被发布的位置。
6. 去重：同一个人或同一家公司，30 天内只联系一次，跟进最多一次。
7. 尊重 JD：JD 写明“不要发邮件”或“只通过平台投递”的，只准备平台打招呼语。

## 4. 架构
- 代码位置：scripts/outreach/（Python，复用 scripts/common.py 的工具函数）。
- 私有数据：$OUTREACH_PRIVATE_DIR/profile.md、evidence_bank.md、people.jsonl、outreach_log.csv、drafts/、daily/。
- 模型调用：在 Claude Code 里交互运行时，由子 agent 完成；无人值守运行时，用 ANTHROPIC_API_KEY 调用（复用 scripts/enrich.py 的调用方式和错误处理）。
- Gmail：scripts/outreach/gmail_drafts.py 通过 Gmail API 只创建草稿（OAuth 桌面授权，token 存在私有目录）；必须支持 --dry-run，此时只把草稿写成本地 Markdown 文件。如果当前会话可以使用 Gmail 的 MCP 工具，也可以用它创建草稿，同样只建草稿。
- 运行方式：
  - 流水线 A：本地命令 `python -m scripts.outreach.run_jobs`，或在 Claude Code 里说“跑今天的岗位外联”。第二阶段再接入 GitHub Actions（只运行到“生成私有产物”为止，私有产物不提交到仓库）。
  - 流水线 B：需要用户已登录的浏览器，按 patrol/PEOPLE_PATROL.md 作为本地定时任务运行，**不放进 GitHub Actions**。
- 子 agent 与 skills：见 .claude/agents/ 和 .claude/skills/。第三方 skills 的安装见第 6 节。

## 5. 搭建顺序与验收
1. **私有目录与 .gitignore**。验收：`git status` 看不到任何私有文件；scripts/outreach/ 下的代码只读写 OUTREACH_PRIVATE_DIR。
2. **证据库读取器**：只返回标为“已确认”的条目。验收：把一条改为“待确认”后，它不会出现在输出里。
3. **渠道判断（skill channel-routing）**。验收：对今天的 top_picks 输出每个岗位的渠道和理由；JD 含公开邮箱的进入邮件渠道；实习僧和 Boss 的岗位进入平台打招呼语渠道。
4. **JD–证据匹配（skill jd-evidence-match）**。验收：每个岗位输出必须项、加分项、对应证据编号、缺口；不引用证据库以外的内容。
5. **撰写与审稿（skills cold-email-standard、email-review、outreach-guardrails）**。验收：每份草稿都附审稿评分；低于 9/11 的会自动重写，最多 2 次；规则检查（字数、禁用词、事实有来源）用代码实现，不靠模型判断。
6. **外联记录与去重**。验收：30 天内重复的公司或人被跳过，并写明原因。
7. **Gmail 草稿**：先用 --dry-run 跑通，再接入真实 Gmail。验收：草稿箱里出现草稿，且没有任何邮件被发送。
8. **流水线 B（人物发现）**：按 SPEC_people_discovery.md 和 patrol/PEOPLE_PATROL.md 实现。验收：每位候选人都有至少 2 个独立来源、打分明细，且分数不低于 65；每天最多 5 位。
9. **每日清单**：生成 $OUTREACH_PRIVATE_DIR/daily/<日期>.md，列出邮件草稿（已在 Gmail）、平台打招呼语、私信草稿和待确认事项。
10. **周报与反馈闭环**：按渠道、人物类型、行业、公司类型、简历版本统计回复率和面试数。样本少于 20 封只记录，不调整打分权重。

## 6. 第三方 skills（安装到 .claude/skills/，保留原作者许可证）
- felixleezd/cold-message-writer（撰写参考，尤其是 job-seeking 场景）：`git clone https://github.com/felixleezd/cold-message-writer .claude/skills/cold-message-writer`
- MADEVAL/cold-email-coach（审稿参考，11 项检查）：`git clone https://github.com/MADEVAL/cold-email-coach .claude/skills/cold-email-coach`
- AzharMadani/job-hunt-agent：只借鉴它的 rules，已改写进 skill outreach-guardrails，不需要安装。
如果第三方 skill 的规则和本模块冲突，以本模块为准（例如：英文邮件保留正常大小写；中文平台打招呼语按本模块规则）。

## 7. 完成的定义
用户每天打开 Gmail 草稿箱和当天清单，20 分钟内完成审核和发送；所有草稿都能追溯到来源和证据编号；没有任何内容被自动发出；公开仓库里没有任何个人数据。

## 8. 代码入口（scripts/outreach/）
- `python -m scripts.outreach.run`：生成当天清单 `$OUTREACH_PRIVATE_DIR/daily/<日期>.md`（周一或加 `--weekly` 同时出周报）。
- `config.py` 私有目录（在仓库里面会直接报错）；`evidence.py` 只读「已确认」证据；`routing.py` 前置过滤 + 渠道判断；`match.py` JD–证据匹配；
  `lint.py` 规则检查；`review.py` 11 项审稿与重写决定；`drafts.py` 保存草稿（默认只写本地，Gmail 草稿由连接器 create_draft 建，绝不发送）；
  `tracker.py` 外联记录、30 天去重、跟进提醒；`people.py` 流水线 B 人物记录校验。
- 规则测试：`python -m unittest tests.test_outreach`（只用虚构数据）。
