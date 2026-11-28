# QuantumultXConfig

用于维护个人 Quantumult X 配置的仓库。配置由可复用段落片段生成，提交前会检查段落结构、策略引用、分流规则和发布目标，再由 GitHub Actions 发布到私有 Gist。节点订阅和 MITM 证书等敏感内容只通过 GitHub Actions Secrets 注入发布产物，不进入公开仓库。

## 配置选择

| 配置 | 适用场景 | 差异 |
| --- | --- | --- |
| `quantumultx_full.conf` | 默认使用 | 保留远程复写、YouTube 去广告与后台播放、QX 任务脚本和 MITM 说明 |
| `quantumultx_minimal.conf` | 排障或不需要脚本 | 保留全部策略与分流规则，停用远程复写、任务脚本和 MITM 主机名 |

两套配置都保留相同的基础参数、DNS、策略组、本地分流、远程过滤规则和全部 12 个 QX 段落。精简版只改变脚本相关行为，不会改变日常网站和流媒体的分流结果。

当前策略以延迟优先为目标：全节点自动择优、分区择优、AI 专用择优组，并使用 `tolerance` 缓冲避免节点抖动导致连接重建。

## 使用

### 节点订阅与敏感配置

公开仓库不保存机场订阅地址、MITM 证书或证书密码。仓库内只保留 `# __QX_SERVER_REMOTE__`、`# __QX_MITM_PASSPHRASE__`、`# __QX_MITM_P12__` 等占位行；GitHub Actions 在发布时用 Secrets 替换它们，再把成品写入私有 Gist。

发布所需 Secrets：

| Secret | 必填 | 内容 |
| --- | --- | --- |
| `QX_SERVER_REMOTE` | 是 | 一行或多行 `[server_remote]` 条目，每行以 `http://` 或 `https://` 开头，例如 `https://订阅地址, tag=我的订阅, update-interval=86400, opt-parser=true, enabled=true` |
| `QX_MITM_PASSPHRASE` | 是 | QX 生成证书时使用的密码，必须单行 |
| `QX_MITM_P12` | 是 | 与密码匹配的 p12 证书内容，Base64 文本；可带换行，发布前会移除空白 |
| `QX_MITM_HOSTNAME` | 否 | 可选，覆盖 `[mitm]` 的 `hostname` 值，例如 `-redirector*.googlevideo.com,*.googlevideo.com,www.youtube.com` |

`QX_SERVER_REMOTE` 的每一行会原样写入 `[server_remote]`。如需多个机场订阅，用换行分隔即可。各值请以幂等方式维护：更新 Secret 后重新运行 Actions 工作流，不需要再次手工填写 QX。

本地生成不会读取这些 Secrets，因此本地 `dist` 中保留 `# __QX_...__` 占位行；只有 `python main.py --release` 在设置环境变量时才会生成可发布的完整配置。

首次导入后，请打开 Quantumult X：

1. 进入「设置」→「节点资源」，确认已有订阅存在且已开启。
2. 更新一次节点资源，并检查节点列表。
3. 进入「策略」，确认「自动选择」「HK」「SG」「TW」「US」「JP」「AI 优选」等策略组不是空的。

部分 QX 版本在导入配置后可能只保留配置中声明的节点资源。发布产物会包含 `QX_SERVER_REMOTE`，因此正常更新不应丢失订阅；如节点列表仍为空，请检查该 Secret 是否设置，以及 Actions 发布步骤是否成功。

### 导入配置

从 Gist 的 raw 地址下载 `qx.conf`（全量版）或 `qx.minimal.conf`（精简版），在 Quantumult X「配置」中新建或下载配置。Gist 地址不写入公开 README，请在 GitHub 账号的 Gists 页面获取。

全量版的 `[mitm]` 会从 Secrets 注入 `passphrase`、`p12` 和可选的 `hostname`；精简版只注入订阅，不包含 MITM 凭据和主机名。这样更新规则或策略时，QX 中已安装的证书和节点不会因配置覆盖而丢失。

首次切换配置后建议分别测试：

1. 国内站点，例如 `baidu.com`，应命中直连。
2. 普通海外站点，应命中「国外网站」。
3. `chatgpt.com` 或 `claude.ai`，应命中「人工智能」。
4. YouTube 与 Netflix，应命中「国外影视」。
5. NAS 域名 `nas.chuanfang.org`，应直连，并使用真实 IPv6 地址。

全量版额外验证 YouTube 去广告与后台播放；精简版不启用这些复写。

## 仓库结构

```text
config/
  preamble.conf              配置开头说明
  profiles.toml              配置清单与 Gist 目标
  profiles/*.conf            各配置的段落顺序
  sections/*.conf            QX 段落片段
quantumultx/                 清单解析、渲染、校验、发布计划
tests/                       Python 与 Node 测试
.github/workflows/release.yml
dist/                        本地生成结果（不提交）
```

段落片段文件名就是模板占位符名称。例如 `config/sections/general.conf` 对应 `{general}`。全量与精简版的复写在 `config/profiles/` 中显式选择，不通过隐藏的条件逻辑切换。

### Secret 注入机制

`config/sections/server_remote.conf` 和 `config/sections/mitm.full.conf` 包含敏感占位行。构建时：

1. 本地 `python main.py`：不注入，占位行保留为注释，方便查看结构。
2. 发布 `python main.py --release`：从 `QX_SERVER_REMOTE`、`QX_MITM_PASSPHRASE`、`QX_MITM_P12` 读取必填值，连同可选 `QX_MITM_HOSTNAME` 注入 `dist` 临时产物。
3. 校验器拒绝缺少必填 Secret、非法 base64、非 URL 的订阅行，以及精简版中出现 MITM 凭据。
4. Gist 发布器只收到已注入的 `dist` 内容；仓库、日志和 Release 计划均不包含 Secret 值。

`config/profiles.toml` 示例：

```toml
[[profiles]]
id = "full"
template = "config/profiles/full.conf"
gist_file = "qx.conf"
gist_secret = "QX_GIST_ID"
```

`gist_secret` 是 GitHub Actions 环境变量名，不记录 Gist ID。多个配置可以共用同一个 Gist Secret；同一 Gist 内的 `gist_file` 必须唯一。

## 本地构建

需要 Python 3.11+。本项目只使用 Python 标准库；Node.js 仅用于测试和 GitHub Actions 发布器。

```powershell
python main.py
python main.py --release
python -m unittest discover -s tests -v
node --test tests/js/gist-publisher.test.cjs
```

生成结果位于 `dist/quantumultx_full.conf` 与 `dist/quantumultx_minimal.conf`。构建会先完成全部渲染和校验，再原子替换目标文件；校验失败不会留下半成品。

## 自动发布

`.github/workflows/release.yml` 在每次 push、手动触发和每天北京时间约 06:00 运行。流程先执行 Python 与 Node 测试，再生成两套配置并校验，最后把两个文件合并为一次 Gist 更新：

- `qx.conf`：全量版
- `qx.minimal.conf`：精简版

仓库 Secrets 需要：

| Secret | 用途 |
| --- | --- |
| `QX_GIST_ID` | 现有 QX 私有 Gist 的 ID |
| `GH_TOKEN` | 具备 `gist` 权限的 GitHub token |
| `QX_SERVER_REMOTE` | 机场订阅条目，支持多行 |
| `QX_MITM_PASSPHRASE` | MITM 证书密码 |
| `QX_MITM_P12` | MITM p12 证书的 Base64 文本 |
| `QX_MITM_HOSTNAME` | 可选，MITM 主机名列表 |

首次启用前，先在 GitHub 仓库的「Settings」→「Secrets and variables」→「Actions」中配置上述 Secrets。Gist ID 和 token 都不进入仓库。

构建头会写入生成时间，因此每日定时任务可能更新提交内容。常规修改应直接编辑 `config/sections/` 或 `config/profiles/`，不要手工修改 `dist/`。

## 校验范围

- 必须恰好包含 `[general]`、`[dns]`、`[policy]`、`[server_local]`、`[server_remote]`、`[filter_local]`、`[filter_remote]`、`[rewrite_local]`、`[rewrite_remote]`、`[task_local]`、`[http_backend]`、`[mitm]`，且顺序固定。
- 不允许出现未解析占位符、CRLF、重复段落或空策略组。
- `[filter_local]` 必须包含兜底规则。
- `[filter_local]` 与 `[filter_remote]` 引用的自定义策略必须已在 `[policy]` 声明。
- `[server_remote]` 的有效行必须以 `http://` 或 `https://` 开头。
- 精简版不得包含有效复写、任务或 MITM 凭据/主机名；全量版必须保留远程复写资源。
- 发布时缺少 `QX_SERVER_REMOTE`、`QX_MITM_PASSPHRASE` 或 `QX_MITM_P12` 会直接失败，不会发布半成品。

## 参考与致谢

配置结构基于 Quantumult X 官方 Sample，并按个人使用习惯调整。规则来源包括 [blackmatrix7/ios_rule_script](https://github.com/blackmatrix7/ios_rule_script)、[sve1r/Rules-For-Quantumult-X](https://github.com/sve1r/Rules-For-Quantumult-X) 和相关资源维护者。

GitHub Actions 的发布方式参考同类的 [ShadowrocketConfig](https://github.com/nichuanfang/ShadowrocketConfig)。

本项目采用 [MIT License](LICENSE)。
