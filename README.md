# md-skills

Agent Skills 合集，支持 Cursor / Claude Code 及所有兼容 [Agent Skills 规范](https://agentskills.io/specification) 的客户端。

## Skills

| Skill | 描述 |
|-------|------|
| [aihot](skills/aihot/) | 查 AI HOT 的中文 AI 资讯、热点与日报(公开只读 API,不凭记忆答新闻) |
| [hot-topics](skills/hot-topics/) | 拉微博热搜和 B 站热门榜,喂选题 |
| [douyin-scraper](skills/douyin-scraper/) | 抓取抖音单条及主页作品，核验封面来源、作者与互动数据 |
| [tikhub-query](skills/tikhub-query/) | 走公司内部计费网关查 TikTok 视频详情 |
| [cmm-query](skills/cmm-query/) | 飞书登录并单独开通 CLI 权限后，只读查询已激活店铺和达人的销售、商品明细与带货表现 |
| [video-download](skills/video-download/) | 通用社媒视频下载(抖音/小红书/B站/TikTok/YouTube 等) |
| [slider-captcha](skills/slider-captcha/) | 自己账号登录遇到滑块拼图时，算出拖动距离并自动拖过去 |
| [wechat-scraper](skills/wechat-scraper/) | 静态优先，网关和浏览器兜底抓取公众号正文与历史文章 |
| [weibo-scraper](skills/weibo-scraper/) | 微博链接抓正文/互动/视觉内容,回填飞书表 |
| [xiaohongshu-scraper](skills/xiaohongshu-scraper/) | 小红书笔记抓正文/互动/元数据,回填飞书表 |
| [bilibili-creator-finder](skills/bilibili-creator-finder/) | 按关键词搜 B 站候选 UP 并回填飞书候选池(不发私信、不管跟进) |
| [feishu-cli-manager](skills/feishu-cli-manager/) | lark-cli 的安装、配置与授权刷新维护 |
| [imap-smtp-email](skills/imap-smtp-email/) | IMAP/SMTP 多账号收发信、附件处理与发送频率保护 |
| [oss-upload](skills/oss-upload/) | 本地图片/视频/文件传阿里云 OSS,拿可公开引用的链接 |
| [humanizer](skills/humanizer/) | 去除英文文本的 AI 写作痕迹 |
| [humanizer-zh](skills/humanizer-zh/) | 去除中文文本的 AI 味与翻译腔 |
| [seedance-prompt](skills/seedance-prompt/) | 即梦 Seedance 2.0 视频脚本 Prompt 生成 |
| [funcinating-guides](skills/funcinating-guides/) | 给范趣町 Shopify guides 写能带流量、能留人的长文指南 |
| [funcinating-news](skills/funcinating-news/) | 基于新闻线索或话题，为 Funcinating(范趣町) Shopify news 生成和维护事实扎实、中英双语、去 AI 味的资讯。适用于品牌动态、新建或修复已有 News。内置取现状、查证、起草、审稿、写入与验收流程，包含固定信源、五拍骨架、合规红线、SEO、多图轮播及逐语言逐图片 alt 发布检查。与 humanizer / humanizer-zh 组合使用。 |
| [shopify](skills/shopify/) | 范趣町 Shopify 上架流水线：内容、多语言、区域定价、履约与上线验收 |
| [skill-publisher](skills/skill-publisher/) | 将 ~/.agents/skills 中选定的 skill 直接发布到 GitHub 仓库，依次完成临时克隆、同步、提交、推送和自动清理。适用于“发布新 skill”、“同步更新 skill”、“按标记批量发布 skill”。支持 dry-run、按名称发布、按 .publish 标记发布、可选 prune。 |
| [skill-vetter](skills/skill-vetter/) | 第三方 skill 安装前的安全审查与风险分级 |
| [lark-base-replica](skills/lark-base-replica/) | 复刻或迁移当前用户可合法查看但无法直接复制的飞书多维表格到自己的 Base，包含表、字段、视图、支持的普通记录和可见附件。适用于完全复刻、复制、迁移、备份或重建外部多维表格；源表保持只读，写入前必须确认精确目标 Base。 |
| [tiktok-scraper](skills/tiktok-scraper/) | 从 TikTok 账号主页抓取账号指标、作品列表、互动数据以及视频或图文素材候选。用于 TikTok 账号上新监测和已有内容数据补齐；固定使用 MD-Browser TikTok 的 9225 CDP，不进入作品详情页。 |
| [shopify-b2b-discount](skills/shopify-b2b-discount/) | 核对整端报价，先生成专属码，再按权限获取付款单 |

## 安装

### Agent 安装（推荐）

把想安装的 skill 名称和链接发给 Agent：

```text
帮我安装 skill video-download：https://github.com/csfuwwc/md-skills/tree/main/skills/video-download
```

也可以换成其他 skill：

```text
帮我安装 skill feishu-cli-manager：https://github.com/csfuwwc/md-skills/tree/main/skills/feishu-cli-manager
```

如果是按飞书 CLI 官方文档里的 Agent 安装方式，也可以直接把文档链接交给 Agent：

```text
帮我安装飞书 CLI：https://open.feishu.cn/document/no_class/mcp-archive/feishu-cli-installation-guide.md
```

### npx skills（手动）

```bash
npx skills add https://github.com/csfuwwc/md-skills --skill douyin-scraper
```

自动安装到 `~/.cursor/skills/` 和 `~/.claude/skills/` 等目录，支持 [skills.sh](https://skills.sh/csfuwwc/md-skills/video-download) 生态。

可替换 `--skill` 为以下任一值：
`aihot` `hot-topics` `douyin-scraper` `tikhub-query` `cmm-query` `video-download` `slider-captcha` `wechat-scraper` `weibo-scraper` `xiaohongshu-scraper` `bilibili-creator-finder` `feishu-cli-manager` `imap-smtp-email` `oss-upload` `humanizer` `humanizer-zh` `seedance-prompt` `funcinating-guides` `funcinating-news` `shopify` `skill-publisher` `skill-vetter` `lark-base-replica` `tiktok-scraper` `shopify-b2b-discount`
<!-- skill-names:end -->

### curl 一键安装

```bash
curl -fsSL https://raw.githubusercontent.com/csfuwwc/md-skills/main/install.sh | bash -s -- douyin-scraper
```

## Shopify B2B 客户报价（shopify-b2b-discount）

```bash
npx skills add https://github.com/csfuwwc/md-skills --skill shopify-b2b-discount
```

在本人电脑安装后，可以对 Agent 说「用 shopify-b2b-discount 检查连接和我的发码权限」。也可在安装后的 Skill 目录运行以下命令。

```bash
python3 -B scripts/b2b.py doctor
uv run --no-project --with 'keyring>=25,<26' python -B scripts/b2b.py login
uv run --no-project --with 'keyring>=25,<26' python -B scripts/b2b.py status
```

无需公司 VPN。客户端在 8081 端口建立 TLS 1.3 加密连接，验证随包分发的公开证书。请勿关闭校验。登录时由员工本人在本机浏览器完成公司飞书授权。管理员需同时启用 B2B 的「账号状态」和「Skill 权限」，无需开通网页权限。

先用 `markets` 和 `catalog --country JP` 选择可配送市场及整端商品，将 JP 换成实际国家代码。用 `quote` 核对客户邮箱、市场、每端原价与折后价、优惠比例和免运费。报价后先生成或复用本人已发的客户专属码。

- **生成专属码**。用 `preview --quote-id <报价ID>` 补充选中商品的合计起订量、使用次数和有效期（1 个月、3 个月、半年、1 年或自定义 1 至 30 天）。核对后确认发码。
- **获取付款单**。须单独启用「建单权限」。用 `order-preview --quote-id <报价ID>` 提交已发码的申请 ID 和逐款端数（每款 1 至 99 端）。系统预填商品、价格并应用专属码。核对金额后再确认建单，付款链接仅复制到本机，不发信或预留库存。

新客户需单独确认建档。查询本人发码和草稿记录用 `history` 和 `orders`。详见[统一报价流程](skills/shopify-b2b-discount/SKILL.md#统一报价)。

## 蝉妈妈查询（cmm-query）

使用 Python 3.9 或更高版本。连接公司 VPN，并使用已配置公司应用的 `lark-cli` 登录本人的公司飞书账号。

```bash
npx skills add https://github.com/csfuwwc/md-skills --skill cmm-query
```

**CLI 权限需要管理员单独开通。** 首次用公司飞书登录 CMM 网页时，系统会在「CMM 权限管理」表登记员工，默认「网页权限」启用、「CLI 权限」停用。请管理员将本人所在行的「CLI 权限」改为「启用」。两个开关相互独立。

安装后可对 Agent 说「用 cmm-query 检查我的飞书登录和 CLI 权限」。也可以在已安装的 `cmm-query` 目录运行以下命令。

```bash
python3 scripts/cmm_query.py doctor  # 检查本机飞书登录
python3 scripts/cmm_query.py status  # 检查 CMM 的 CLI 权限
```

两项检查都不会自动开通权限或查询销售数据。若 `doctor` 通过但 `status` 返回 403，请核对公司账号和表中的「CLI 权限」。

**Skill 只能查已激活的店铺和达人。新增店铺和首次查询只能在网页完成。** 网页保存后，须查到有效商品，该店才会出现在 Skill 名单。每次查询都会核对名单，只要有一家不在名单内，整批停止，不占用新店铺名额。

在网页「达人分析」粘贴达人主页链接或输入 ID，首次查到有效商品后该达人才对 Skill 开放。使用 `authors` 查看可查名单，使用 `author` 查询指定日期范围的商品、直播和短视频销售明细。达人与店铺名额分别计算，Skill 不支持新增或首次激活。

支持店铺销售汇总、商品明细、月度上新和指定商品在已配置店铺中的销售表现。上新按蝉妈妈首次发现日期统计。详见 [使用说明](skills/cmm-query/SKILL.md)。

## feishu-cli-manager

`feishu-cli-manager` 用来让 Agent 帮你安装、配置和维护飞书/Lark CLI。安装 skill 后，直接对 Agent 说：

```text
帮我安装飞书 CLI：https://open.feishu.cn/document/no_class/mcp-archive/feishu-cli-installation-guide.md
```

或：

```text
用 feishu-cli-manager 帮我安装飞书 CLI，并完成配置和登录检查
```

如果你想自己处理终端交互，也可以手动执行官方入口：

```sh
npx @larksuite/cli@latest install
```

### 查看所有可用 skills

```bash
curl -fsSL https://raw.githubusercontent.com/csfuwwc/md-skills/main/install.sh | bash -s -- --list
```

## License

MIT
