# Chrome 巡检说明（定时任务每 2 天 09:00 执行，按 Mac 本地时间）

> 在**用户已经登录的 Chrome**里，用 Claude in Chrome 工具巡检需要登录的渠道，把岗位**直接收录**到网站，不再等用户审核。
> 项目目录：`/Users/chaoyuechen/Documents/AI-Intern-Radar/ai-intern-radar`
> 用户的要求：**下面表格里的每个渠道都必须实际打开、实际检索**，不能跳过。访问不了的，要在报告里写清楚卡在哪一步。

## 必须遵守
1. **只访问**下表的渠道和 `config/sources.yaml → patrol` 里的关键词，不打开无关页面。用 `get_page_text` 读文字，不截图（省 token）。
2. **先看列表页标题，再决定点不点开。**
   - 标题里没有「实习 / intern / internship / 兼职 / part-time」的，不点开。
   - 明显是技术岗的不点开，例如工程师、算法、开发、研发、测试、前端、后端。
   - 标题里带 Manager、Specialist、Associate、Executive、Lead、专员、经理、主管的不点开，除非同一个标题里也写着 intern 或实习。斜杠标题（如「Intern / Business Manager」）只要有一段是职级岗，也不收。
   - 标题或要求里写了博士、PhD 的不收。
3. **名额**：整次巡检最多点开 150 条详情。分配是 X 30 条、领英 40 条、Boss 40 条，其余渠道合计 40 条。每个渠道至少要打开并读一次列表页。
4. 遇到验证码、登录弹窗或「访问异常」：**立刻停止这个渠道**并记下来，不尝试绕过。
5. **只读**：不投递、不发消息、不点赞、不关注、不改设置，不输入任何密码。在新标签页里操作，不动用户已经打开的标签页，结束后关掉自己开的标签页。
6. **收录条件**：
   - 非技术方向的**实习或兼职**（不收正式员工、专员、Manager 级别），并且有薪；
   - 地点是远程，或者在上海、深圳、广州、杭州、北京、香港；
   - **发布或刷新在 14 天内**。15–30 天的，只收有融资背书的 AI 初创公司的岗位；
   - AI 公司和 Web3 优先，大厂和其他科技公司也收。
7. **JD 原文一字不删**：`description` 放详情页上的完整职位描述，`company_intro` 放公司介绍原文。
8. **记录公司信息**：页面上能看到的话，填 `company_size`（如「11-50 人」「51-200 employees」）、`funding_text`（如「A 轮」「Seed」「Series B $20M」）和 `company_site`。

## 渠道（按顺序做，每个都要做）
| 优先级 | 渠道 | 怎么搜 |
|---|---|---|
| 1 | **X**（海外 AI 初创的实时招聘，最重要） | 依次用 `x_overseas`、`x` 里的搜索式，切到「最新」，只看 14 天内的帖子。<br>收录创始人或公司账号发的招聘帖：`apply_url` 填帖子里的申请链接，没有就填帖子链接；`description` 放帖子原文加申请页原文；邮箱填 `contact_email`。`source` 填 `x`。 |
| 2 | **LinkedIn Jobs** | 用 `linkedin` × `linkedin_locations`，筛选条件：Experience level = Internship，Date posted = Past week，按最新排序，只看 1 页。<br>海外 AI 初创用 `linkedin_overseas`，地点选 Worldwide 或 United Kingdom，并勾选 Remote。<br>页面上写了申请人数（如「52 applicants」）就填 `applicants`，公司规模填 `company_size`。 |
| 3 | **Boss 直聘** | `https://www.zhipin.com/web/geek/job?query=关键词&city=城市码`。<br>城市码：全国 100010000、上海 101020100、深圳 101280600、广州 101280100、杭州 101210100、北京 101010100。<br>只看第一页。先出现「请稍候」页面是正常的，等 5 秒会自动进入结果。列表页的薪资会被字体隐藏，要从详情页取。公司规模和融资阶段在详情页右侧，填进 `company_size` 和 `funding_text`。 |
| 4 | **Wellfound** | `wellfound` 关键词，勾选 Remote 和 Internship |
| 5 | JobsDB 香港 hk.jobsdb.com / CTgoodjobs | `jobsdb` 关键词。CTgoodjobs 前 4 次都弹人机验证：只打开一次，如果又是验证页就立即记录 `captcha` 并跳过，不再尝试其他关键词 |
| 6 | 即刻 / 牛客 / 脉脉 | 对应关键词，只看最近 14 天 |
| 7 | 小红书网页版（不登录） | `xiaohongshu` 关键词，出现登录弹窗就记录并跳过 |
| 8 | 交易所官网 | `exchanges` 里的链接，每个只打开招聘首页看一眼（前 4 次都没有实习，HTX 的页面打不开）。没有 intern 字样就记录 `empty`，不翻页 |

### 北美 / 海外 AI 初创专项（孵化器与 VC 招聘板）
程序已经自动抓了约 80 家海外 AI 公司的官网招聘系统。**巡检补充孵化器和 VC 的投资组合招聘板**，这些板只收有机构投资的公司，靠谱度有保障：

| 渠道 | 怎么搜 |
|---|---|
| 孵化器 / VC 招聘板 | `incubator_boards` 里的链接：在页面搜索框输入 intern，筛选 Remote（有这个选项时），只看非技术岗（marketing、growth、community、operations、BD、GTM、content、chief of staff）。需要登录就记录 `login_required` 并跳过 |
| LinkedIn 北美 | `linkedin_na` 关键词，地点选 United States，勾选 Remote，Experience level = Internship。只收写了全球远程、或者对英国 / 欧洲开放的岗位；只限美国的不收 |

收录时 `source` 填 `vc_board` 或 `linkedin`，`company_intro` 写上投资方（招聘板页面上通常有）。

### Web3 / 加密专项（Web3 列表目标 30–40 个，只收实习或兼职）
程序已经自动抓了 Dejob、web3.career、HashKey，以及币安、OKX、Bybit、Kraken、Crypto.com 等官网。**巡检只补程序抓不到的**：

| 渠道 | 怎么搜 |
|---|---|
| Boss 直聘 | `web3_boss` 关键词，城市选「全国」，只看第一页 |
| X | `web3_x` 搜索式，切到「最新」，只看 14 天内。招聘推文里的申请链接、邮箱或 Telegram 联系方式，写进 `apply_url` 或 `contact_email` |
| LinkedIn | `web3_linkedin` × `web3_linkedin_locations`，Experience level = Internship |
| Web3 招聘站（程序访问被拒） | `web3_boards`：读列表，只看 14 天内、标题有 intern 或 part-time 的 |
| 加密 VC 招聘板 | `web3_vc_boards`：在页面搜索框输入 intern，读结果列表 |

Web3 岗位的 `sector` 填 `web3`。**只收实习或兼职**，专员、Associate、Specialist、Junior 正式岗、Manager 都不收。

## 输出（按顺序做完）
1. 写 `patrol/inbox/YYYY-MM-DD.json`，日期用今天，格式是数组，每条：
   ```json
   {"company": "", "title": "", "apply_url": "详情页链接", "source": "x|linkedin|boss|wellfound|jobsdb|ctgoodjobs|jike|nowcoder|maimai|xiaohongshu|exchange|cryptojobslist|vc_board",
    "location": "城市，或「远程」", "pay_text": "", "deadline": "", "posted_at": "YYYY-MM-DD 或空",
    "sector": "ai|web3|空", "contact_email": "JD 里写的 HR 邮箱，没有就空",
    "company_intro": "公司介绍原文", "description": "JD 原文，一字不删",
    "company_size": "", "funding_text": "", "company_site": "",
    "applicants": "页面上写了申请人数就填数字，没有就不填"}
   ```
2. 再写 `patrol/inbox/YYYY-MM-DD.report.json`。**表格里每个渠道都要有一项**，没做的也要写原因：
   `{"x": {"status": "ok|login_required|captcha|blocked|empty|error", "seen": 0, "opened": 0, "collected": 0, "note": "卡点或说明"}, "linkedin": {...}, "boss": {...}, "incubator_boards": {...}, "linkedin_na": {...}, ...}`
3. 运行：`.venv/bin/python -m scripts.inbox patrol/inbox/今天.json --auto`。按和网站同样的规则自动收录新岗位，已经收录过的刷新核实日期。
4. 运行：`git add data/manual_jobs.yaml patrol/inbox && git commit -m "巡检收录 今天日期" && git pull --rebase && git push`。推送后网站会在几分钟内自动更新，「渠道报告」页签会显示这次的结果。
5. 最后用中文给用户发一段汇报：
   - 每个渠道是否访问成功、看了几条、打开几条、收录几条；
   - **访问不了的渠道必须写清楚原因**（需要登录、验证码、被拦截），不能略过；
   - 这次收录里海外 AI 初创几条、Web3 几条。
