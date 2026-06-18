# TikTok 视频数据采集工具

用于按关键词搜索并采集 TikTok 视频数据，生成 CSV 表格，方便进一步分析。无需命令行操作，全程在网页界面完成。

---

## 第零步 — 下载文件

1. 打开本项目的 GitHub 页面
2. 点击右上角绿色的 **Code** 按钮
3. 点击 **Download ZIP**
4. 下载完成后，在 Finder 中双击 ZIP 文件解压
5. 找到解压出来的 `tiktok_scraper` 文件夹，放到你方便找到的地方（比如桌面）

---

## 第一次使用：安装步骤

> 只需做一次，之后每次直接双击启动即可。

### 第一步 — 安装 Python

1. 打开 Mac 上的"终端"（Terminal）
   - 按 `Command + 空格`，搜索"终端"，回车打开
2. 输入以下命令，回车：
   ```
   python3 --version
   ```
3. 如果显示版本号（如 `Python 3.12.x`），说明已安装，跳到第二步
4. 如果提示安装"Command Line Tools"，点击"安装"，等待完成后重新运行上面的命令

### 第二步 — 给 launch.command 添加权限（只需做一次）

从 GitHub 下载的文件默认没有执行权限，需要手动开启：

1. 打开"终端"（Terminal）
2. 输入以下命令，把路径替换成你实际的文件夹位置，回车：
   ```
   chmod +x ~/Downloads/tiktok-scraper-main/launch.command
   ```
   > 注意：`~/` 已经代表你的用户目录，不要重复写 `/Users/你的名字/`

3. 没有任何提示输出就说明成功了

### 第三步 — 启动工具

1. 在 Finder 中找到 `tiktok_scraper` 文件夹
2. **双击 `launch.command`**
   - 如果弹出"无法打开，因为开发者无法验证"：右键点击 `launch.command` → 选择"打开" → 再点"打开"。只需做一次。
3. 终端窗口会自动安装所需依赖（首次约需 1-2 分钟）
4. 安装完成后，浏览器会自动打开 `http://localhost:8501`

### 第三步 — 登录 TikTok（每台电脑只需做一次）

1. 在网页界面点击顶部的 **Session（登录）** 标签
2. 点击 **Open Login Browser（打开登录浏览器）**
3. 在弹出的 Chromium 浏览器中正常登录 TikTok
4. 登录成功后浏览器会自动关闭
5. Session 页面显示 **Logged in ✅** 即完成

> 登录信息保存在本地，之后启动工具无需重复登录，除非清除了 session。

---

## 之后每次使用

**双击 `launch.command`** → 浏览器自动打开 → 开始使用。

如果浏览器没有自动打开，手动在浏览器地址栏输入 `http://localhost:8501`。

---

## 使用流程

### 1. 设置关键词（Keywords 标签）

每一行是**一次 TikTok 搜索**，用英文逗号分隔同一次搜索中的多个词。

**示例：**

| 你填写的内容 | TikTok 实际搜索的内容 |
|---|---|
| `AI` | 搜索 `AI` |
| `AI, Woman, History` | 将三个词合并，搜索 `AI Woman History` |
| `FacelessAI` | 搜索 `#FacelessAI`（hashtag 模式）|

每行右侧可选择搜索模式：
- **Keyword（关键词）**：在视频标题和描述中搜索，适合词组
- **Hashtag（标签）**：在 hashtag 中搜索，词语会自动加 `#`

> 一行就是一次搜索。如果你有 3 个词想一起搜索，把它们写在同一行用逗号分隔，不要分 3 行。

填好后点击 **Save Keywords（保存关键词）**。

### 2. 采集数据（Scrape 标签）

1. 确认"Searches that will run"里显示的是你刚保存的关键词
2. 设置：
   - **Max videos per search**：每个关键词最多采集多少条视频（建议 50-200）
   - **Scroll rounds**：页面滚动次数，越多采集越多（建议 6-10）
3. 点击 **Start Scraping（开始采集）**
4. 下方日志会实时显示进度，等待出现"Done"字样表示完成

> 采集过程中请**不要关闭终端窗口**。浏览器不会弹出新窗口，在后台静默运行。

### 3. 清洗数据（Scrape 标签 → Run Cleaner）

采集完成后，**Run Cleaner** 按钮会自动变为可点击状态，点击它：
- 自动整理原始数据，去除重复，生成 CSV 表格
- 完成后在 Results 标签中可以看到结果

### 4. 查看和下载结果（Results 标签）

- 顶部下拉菜单可以选择不同采集批次的结果
- 可按关键词、相关度评分、最低播放量筛选
- 点击视频链接可直接跳转到 TikTok
- 点击 **Download filtered CSV（下载 CSV）** 导出表格

---

## 输出表格说明

| 列名 | 说明 |
|---|---|
| `query` | 使用的搜索词 |
| `relevance_score` | 相关度评分（0-1），越接近 1 表示视频描述/标签与搜索词越匹配 |
| `video_url` | 视频链接，点击直达 TikTok |
| `author_handle` | 发布者的 TikTok 账号 |
| `description` | 视频描述文字 |
| `hashtags` | 视频使用的 hashtag |
| `views` / `likes` / `comments` / `shares` | 播放量、点赞、评论、分享数 |
| `created_at` | 视频发布时间 |
| `manual_include` | 留空，人工审核时填写（如 yes / no）|
| `manual_notes` | 留空，人工审核时填写备注 |

---

## 停止工具

在终端窗口中按 **Ctrl + C** 即可停止。

---

## 常见问题

**"No keywords saved"（Scrape 标签提示没有关键词）**
→ 去 Keywords 标签填好关键词，点击"Save Keywords"再试。

**"No TikTok session"（Scrape 标签提示未登录）**
→ 去 Session 标签，点击"Open Login Browser"重新登录。

**浏览器没有自动打开**
→ 手动在浏览器地址栏输入 `http://localhost:8501`。

**采集到 0 条视频**
→ 可能是 TikTok 登录状态过期，去 Session 标签清除 session 后重新登录。也可以尝试增加 Scroll rounds。

**Session 过期**
→ Session 标签 → Clear Session → Open Login Browser → 重新登录。
