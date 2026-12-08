# 无终端环境下的 B 站扫码登录：自刷新二维码页面

> 场景：Agent / GUI 里看不到终端，无法把二维码"印"给用户看；而 B 站二维码
> **180 秒就失效**，用截图/图片文件转交必然出现"我还在找手机，码已经死了"。
>
> 做法：起一个本地小服务，页面里的二维码**自动换新**，用户随时扫当前这张都有效。
>
> 脚本：[`tools/bili_login_server.py`](../tools/bili_login_server.py)　｜　验证账号：UID 106175371（2026-10-19 实测通过）

---

## 1. 为什么不能直接用 `bili login`

项目自带的 `bili login` 是终端 ASCII 二维码，在 GUI 场景下面临两个问题：

1. **二维码看不见** —— 用户看不到 Agent 的终端输出；
2. **更致命：判定逻辑有 bug**。`bili_cli.auth.qr_login()` 依赖
   `bilibili_api.login_v2.QrCodeLogin.check_state()`，在当前 bilibili-api 版本里，
   它把**登录成功返回的 `code=0` 映射成 `QrCodeLoginEvents.TIMEOUT`**。

实测日志（用户确实扫成功并确认了）：

```
[status] WAITING_SCAN(86101)          # 未扫码
[status] SCANNED_WAIT_CONFIRM(86090)  # 已扫码，等待手机确认
[status] EXPIRED(0)                   # ← 真正的结果是 0 = 成功，却被当成超时
[status] EXPIRED                      # 脚本退出，凭证没落盘
```

症状极具误导性：**用户说"我扫成功了"，而脚本说"过期了"**。所以不要相信
`check_state()`，要自己解析 poll 响应。

## 2. 为什么不能"生成一张图发给用户"

- 二维码 **180 秒**硬性过期，多一次"生成 → 展示 → 用户打开 → 扫码"就吃掉一半时间；
- GUI 展示图片常按**路径缓存**，同一路径覆盖写新图，用户可能仍看到旧图（过期的那张）；
- agent 侧每次 `present` 一张新图，与用户的实际扫码时刻不同步。

结论：**让"当前有效的码"自己送到用户眼前**，而不是把码推过去。

## 3. 实现要点

### 3.1 本地页面 + 自动换码

```
http://127.0.0.1:8765/        # 端口被占会自动 +1，实际端口写在 tools/artifacts/login-server-url.txt
```

- 后台 `asyncio` 任务维护二维码生命周期：**174 秒**一轮（留 6 秒余量），到期自动生成新 key；
- 页面每 **2 秒** 拉一次 `/qr.png?t=<timestamp>`（cache-buster）+ `/status`；
- 登录成功后页面变绿显示 UID，并停止拉取。

### 3.2 显式解析 poll，而不是靠状态枚举

```python
POLL_URL = "https://passport.bilibili.com/x/passport-login/web/qrcode/poll"
LABELS = {86101: "等待扫码", 86090: "已扫码，请点确认", 86038: "过期，正在刷新", 0: "登录成功"}

res = await Api(url=POLL_URL, method="GET", verify=False,
                credential=Credential()).update_params(
    qrcode_key=qr_key, source="main-fe-header").result
```

| code | 含义 | 处理 |
| --- | --- | --- |
| 86101 | 未扫码 | 继续等 |
| 86090 | 已扫码待确认 | 页面高亮提示"点确认" |
| **0** | **成功** | 用 `url`（crossDomain ticket）换 cookie |
| 86038 | 本轮过期 | 换下一张码 |

### 3.3 成功的 cookie 不在 poll 响应里

新版 Web 扫码流程返回的是一个 `crossDomain` **ticket URL**，不是 Cookie。
必须再请求一次（跟随重定向）才能拿到 `SESSDATA` / `bili_jct` / `DedeUserID`：

```python
cred = await auth._credential_from_cross_domain(data["url"], data.get("refresh_token", ""))
auth.save_credential(cred)      # 落盘到 ~/.bilibili-cli/credential.json
```

> 这也是 `QrCodeLogin.get_credential()` 返回空 `sessdata` 的原因，不是登录失败。

## 4. 操作步骤

```powershell
cd E:\ai_project\bilibili-cli
.\.venv\Scripts\python.exe tools\bili_login_server.py --port 8765
# → SERVING http://127.0.0.1:8765/
```

1. 用户浏览器打开该地址（二维码 174 秒自动换，随时扫都有效）；
2. 手机哔哩哔哩 App 扫码 → 手机上点 **「确认登录」**；
3. 页面变绿、显示 `已登录 UID xxxxx`；
4. Agent 侧验证：

```powershell
.\.venv\Scripts\python.exe -m bili_cli.cli status --yaml    # authenticated: true
.\.venv\Scripts\python.exe -m bili_cli.cli whoami --yaml
```

## 5. 浏览器 cookie 提取为什么不可靠

`bili status` 会先尝试 `browser_cookie3` 从本机浏览器读 Cookie。本机（2026-10）实测：

| 浏览器 | 结果 |
| --- | --- |
| Edge | `BrowserCookieError: Unable to get key for cookie decryption` |
| Chrome / Brave | `Failed to find cookies ...` |
| Firefox | `Could not find Firefox profile directory` |

Edge/Chrome v127+ 启用了 **App-Bound Encryption**，cookie 的加密密钥绑定应用身份，
`browser_cookie3` 这类"从外部读 SQLite"的方式拿不到密钥。所以：**扫码是目前唯一稳定路径**。

## 6. 常见坑（都踩过）

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 用户说扫了，脚本一直 `86101` | 用户打开的是旧图 / 图已过期 | 自刷新页面；不要复用同一图片路径 |
| 出现 `EXPIRED(0)` | `check_state()` 把成功当超时 | 自己解析 poll（本文 §3.2） |
| 端口 8765 返回 404 | 该端口被别的服务占用，脚本已自动换到 8766 | 读 `tools\artifacts\login-server-url.txt` 确认实际地址 |
| 换到 cookie 后仍 `not_authenticated` | 只写了 `sessdata`，缺 `bili_jct` | 必须走 §3.3 的 ticket 交换，拿全量 Cookie |
| `RuntimeWarning: coroutine ... never awaited` | `bili_cli.auth` 在"网络不确定"分支里的既有告警 | 不影响登录，可忽略 |

## 7. 适用边界

- 纯读取（搜索、视频详情、字幕、收藏夹）用 `get_credential("read")` 足够；
- 点赞 / 投币 / 收藏 / 发动态需要 `bili_jct`，即"写"凭证，扫码登录天然具备；
- 凭证有效期约 180 天（服务端 SESSDATA 时长）。`auth.py` 不再按天定时探测浏览器，而是**每次用 API 校验**
  已保存的凭证；只有"没有可用凭证"时才尝试浏览器提取（可用 `BILI_BROWSER_COOKIE=0` 关闭）。
  App-Bound 环境下浏览器提取会失败，届时重跑本服务扫码即可。
- 想知道当前凭证还能撑多久：`python tools\bili_auth_status.py`。

---

*来源：2026-10-19 为整理李录哥大演讲而做的账户绑定，实测 UID 106175371。*
