# QuantumultXConfig

用于维护个人 Quantumult X 配置的仓库。配置由可复用段落片段生成，提交前会检查段落结构、策略引用、分流规则和发布目标，再由 GitHub Actions 发布到私有 Gist。

## 配置选择

| 配置 | 适用场景 | 差异 |
| --- | --- | --- |
| `quantumultx_full.conf` | 默认使用 | 保留远程复写、YouTube 去广告与后台播放、QX 任务脚本和 MITM 说明 |
| `quantumultx_minimal.conf` | 排障或不需要脚本 | 保留全部策略与分流规则，停用远程复写、任务脚本和 MITM 主机名 |

两套配置都保留相同的基础参数、DNS、策略组、本地分流、远程过滤规则和全部 12 个 QX 段落。精简版只改变脚本相关行为，不会改变日常网站和流媒体的分流结果。

当前策略以延迟优先为目标：全节点自动择优、分区择优、AI 专用择优组，并使用 `tolerance` 缓冲避免节点抖动导致连接重建。

## 使用

### 节点订阅

公开仓库不保存机场订阅地址，因此生成配置的 `[server_remote]` 只有说明和示例注释。首次导入后，请打开 Quantumult X：

1. 进入「设置」→「节点资源」，确认已有订阅存在且已开启。
2. 更新一次节点资源，并检查节点列表。
3. 进入「策略」，确认「自动选择」「HK」「SG」「TW」「US」「JP」「AI 优选」等策略组不是空的。

部分 QX 版本在导入配置后可能只保留配置中声明的节点资源。仓库和发布产物不包含订阅地址，因此导入后如节点列表为空，请在「节点资源」中重新添加或重新开启订阅。

### 导入配置

从 Gist 的 raw 地址下载 `qx.conf`（全量版）或 `qx.minimal.conf`（精简版），在 Quantumult X「配置」中新建或下载配置。Gist 地址不写入公开 README，请在 GitHub 账号的 Gists 页面获取。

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

首次启用前，先在 GitHub 仓库的「Settings」→「Secrets and variables」→「Actions」中配置上述 Secrets。Gist ID 和 token 都不进入仓库。

构建头会写入生成时间，因此每日定时任务可能更新提交内容。常规修改应直接编辑 `config/sections/` 或 `config/profiles/`，不要手工修改 `dist/`。

## 校验范围

- 必须恰好包含 `[general]`、`[dns]`、`[policy]`、`[server_local]`、`[server_remote]`、`[filter_local]`、`[filter_remote]`、`[rewrite_local]`、`[rewrite_remote]`、`[task_local]`、`[http_backend]`、`[mitm]`，且顺序固定。
- 不允许出现未解析占位符、CRLF、重复段落或空策略组。
- `[filter_local]` 必须包含兜底规则。
- `[filter_local]` 与 `[filter_remote]` 引用的自定义策略必须已在 `[policy]` 声明。
- `[server_remote]` 不得包含有效订阅行。
- 精简版不得包含有效复写、任务或 MITM 主机名；全量版必须保留远程复写资源。

## 参考与致谢

配置结构基于 Quantumult X 官方 Sample，并按个人使用习惯调整。规则来源包括 [blackmatrix7/ios_rule_script](https://github.com/blackmatrix7/ios_rule_script)、[sve1r/Rules-For-Quantumult-X](https://github.com/sve1r/Rules-For-Quantumult-X) 和相关资源维护者。

GitHub Actions 的发布方式参考同类的 [ShadowrocketConfig](https://github.com/nichuanfang/ShadowrocketConfig)。

本项目采用 [MIT License](LICENSE)。
