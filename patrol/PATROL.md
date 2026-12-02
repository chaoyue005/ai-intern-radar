# 每日 Chrome 巡检说明（定时任务每天北京时间 09:00 执行）

> 在**用户已经登录的 Chrome**里，用 Claude in Chrome 工具巡检需要登录的渠道，把岗位**直接收录**到网站（不再等用户审核）。
> 项目目录：`/Users/chaoyuechen/Documents/AI-Intern-Radar/ai-intern-radar`

## 必须遵守
1. 只访问下表的渠道和 `config/sources.yaml → patrol` 里的关键词，不打开无关页面。用 `get_page_text` 读文字，不截图（省 token）。
2. 列表页先看标题：没有「实习 / intern / 兼职 / 应届 / junior」或明显是技术岗（工程师、算法、开发、研发、测试、前端、后端）的，**不点开**。
3. 每个渠道最多点开 **12 条**详情，整次巡检最多 **100 条**（其中 Web3 专项最多 30 条）。
4. 遇到验证码、登录弹窗、「访问异常」：**立刻停止这个渠道**，记下来，不尝试绕过。
5. 只读：不投递、不发消息、不点赞、不关注、不改设置。在新标签页里操作，不动用户已经打开的标签页。
6. 收录条件：非技术实习（Web3 方向也可以是兼职 / 初级 / 应届的非技术岗）+ 有薪 + （远程，或者在上海 / 深圳 / 广州 / 杭州 / 北京 / 香港）+ 发布或刷新在 30 天内。不限于 AI 初创，大厂和其他科技公司也收，AI 和 Web3 优先。
7. **JD 原文一字不删**：description 里放详情页上的完整职位描述，company_intro 放公司介绍原文。

## 渠道
| 渠道 | 怎么搜 |
|---|---|
| Boss 直聘 | `https://www.zhipin.com/web/geek/job?query=关键词&city=城市码`。城市码：全国 100010000、上海 101020100、深圳 101280600、广州 101280100、杭州 101210100、北京 101010100。只看第一页。先出现「请稍候」页面是正常的，等 5 秒会自动进入结果。列表页的薪资会被字体隐藏，要从详情页取。 |
| LinkedIn Jobs | 关键词 × `linkedin_locations`，筛选 Experience level = Internship，按最新排序，只看 1 页 |
| X | 用 `x` 搜索式，切到「最新」，只看最近 7 天 |
| JobsDB 香港 hk.jobsdb.com / CTgoodjobs | `jobsdb`、`ctgoodjobs` 关键词 |
| 即刻 / 牛客 / 脉脉 / Wellfound | 对应关键词，只看最近 14 天 |
| 小红书网页版（不登录） | `xiaohongshu` 关键词，出现登录弹窗就跳过 |
| 交易所官网 | `exchanges` 里的链接，看有没有实习 / 校招岗位 |

### Web3 / 加密专项（Web3 列表目标 30–40 个，30 天内）
程序已经自动抓了 Dejob、web3.career、HashKey、币安 / OKX / Bybit / Kraken / Crypto.com 等官网，**巡检只补程序抓不到的**：
| 渠道 | 怎么搜 |
|---|---|
| Boss 直聘 | `web3_boss` 关键词，城市选「全国」，只看第一页 |
| X | `web3_x` 搜索式，「最新」，只看最近 7 天；招聘推文里的申请链接 / 邮箱 / Telegram 联系方式写进 apply_url 或 contact_email |
| LinkedIn | `web3_linkedin` × `web3_linkedin_locations`，Experience level = Internship / Entry level |
| Web3 招聘站（程序被拒） | `web3_boards`：读列表，只看 30 天内、标题有 intern / junior / part-time 的 |
| 加密 VC 招聘板 | `web3_vc_boards`：在页面搜索框输入 intern，读结果列表 |
Web3 的岗位 `sector` 填 `web3`。Web3 可以收兼职 / 初级 / 应届的**非技术**岗（标题带 junior、associate、specialist、兼职、应届等），资深岗和工程岗不收。

## 输出（按顺序做完）
1. 写 `patrol/inbox/YYYY-MM-DD.json`（今天日期），格式是数组，每条：
   ```json
   {"company": "", "title": "", "apply_url": "详情页链接", "source": "boss|linkedin|x|jobsdb|ctgoodjobs|jike|nowcoder|wellfound|maimai|xiaohongshu|exchange",
    "location": "城市，或「远程」", "pay_text": "", "deadline": "", "posted_at": "YYYY-MM-DD 或空",
    "sector": "ai|web3|空", "contact_email": "JD 里写的 HR 邮箱，没有就空",
    "company_intro": "公司介绍原文", "description": "JD 原文，一字不删",
    "applicants": "页面上写了申请/投递人数就填数字（如 LinkedIn「52 applicants」），没有就不填"}
   ```
2. 再写 `patrol/inbox/YYYY-MM-DD.report.json`，记录每个渠道的结果：
   `{"boss": {"status": "ok|login_required|captcha|blocked|empty", "seen": 0, "collected": 0, "note": ""}, ...}`
3. 运行：`.venv/bin/python -m scripts.inbox patrol/inbox/今天.json --auto`（按网站同样的规则自动收录新岗位，已收录的刷新核实日期）
4. 运行：`git add data/manual_jobs.yaml patrol/inbox && git commit -m "巡检收录 今天日期" && git pull --rebase && git push`。推送后网站会在几分钟内自动更新。
5. 最后用中文给用户发一段汇报：每个渠道是否访问成功、看了几条、收录几条；**访问不了的渠道必须写清楚原因**（需要登录 / 验证码 / 被拦），不能略过。
