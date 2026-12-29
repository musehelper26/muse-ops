# muse-ops

给 Muse 用的「云端常开 Linux 主机」——跑在 GitHub Actions 的免费托管 runner 上，**不依赖本地电脑开机**。

- 仓库：公开（`musehelper26/muse-ops`）
- 托管 runner：2 vCPU / 7 GB RAM / 14 GB SSD（Ubuntu 最新）
- 单 job 上限 6 小时；`schedule` 最短 5 分钟；公开仓库标准 runner 不计分钟数

## 现有工作流

| 工作流 | 触发 | 作用 |
| --- | --- | --- |
| [`watch.yml`](.github/workflows/watch.yml) | 每 10 分钟 + `workflow_dispatch` | 读 ntfy 公告板（`muse-t4-cluster-5f2c9b`），探测聚合入口 `/status` 与 Colab `/v1/models`，结果写入 `status` 分支的 `status.json` |
| [`colab-keepalive.yml`](.github/workflows/colab-keepalive.yml) | 每小时第 7 分 + `workflow_dispatch` | 用官方 `google-colab-cli` 给 Colab T4 内核发心跳（kernel activity），防止闲置回收；会话掉了会 `colab new --gpu T4` 重建 |

## 状态快照（给 Muse / 人看）

```
https://raw.githubusercontent.com/musehelper26/muse-ops/status/status.json
```

字段：`updated_at_cst`（北京时间）、`board`（公告板最新 `agg`/`colab` 地址）、`probes.agg_status`、`probes.colab_models`（ok/http/ms/models）。

## Secrets / Variables（Settings → Secrets and variables → Actions）

| 名称 | 类型 | 用途 | 是否必需 |
| --- | --- | --- | --- |
| `COLAB_TOKEN_JSON` | Secret | `google-colab-cli` 的 OAuth token JSON（`{"token":...,"refresh_token":...,"client_id":...,"client_secret":...}`） | keepalive 必需；没配就自动跳过 |
| `COLAB_API_KEY` | Secret | Colab vLLM 的 api key（探测 `/v1/models` 时带 `Authorization: Bearer`） | 可选 |
| `AGG_URL` | Variable | 覆盖公告板里的聚合入口基址（如 `https://xxxx.free.pinggy.net`） | 可选 |
| `COLAB_URL` | Variable | 覆盖公告板里的 Colab 直连地址（如 `https://yyyy.free.pinggy.net/v1`） | 可选 |
| `COLAB_SESSION` | Variable | `colab-cli` 会话名，默认 `colab` | 可选 |
| `COLAB_GPU` | Variable | 申请的加速卡，默认 `T4` | 可选 |

## 怎么拿 `COLAB_TOKEN_JSON`

在任意一台能开浏览器登录 Google 的机器上：

```bash
pip install google-colab-cli
colab sessions        # 首次会打印 Google 授权链接 → 浏览器登录 → 把授权码粘回来
python -c "import keyring;print(keyring.get_password('google-colab-cli','oauth_token'))"
```

最后一行打印的 JSON 整段贴进 `COLAB_TOKEN_JSON` 即可（含 refresh_token，CLI 会自动续期）。

## 备注

- 本仓库所有 Actions 只用仓库自带的 `GITHUB_TOKEN`，不需要额外 PAT。
- 本地另有细粒度 PAT（`muse-ops-bot`，仅本仓库，权限 Actions/Contents/Workflows/Secrets 读写，2027-03-29 到期）用于从电脑推送；token 见备忘录，不写进仓库。
