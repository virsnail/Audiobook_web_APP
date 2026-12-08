# C4 gateway · Backlog

## Bugs
| ID | Bug | Severity | Notes |
|---|---|---|---|
| B-01 | compose 把 8123/8443 发布在 0.0.0.0（只靠云安全组挡住） | 中（旧问题） | 改成 `127.0.0.1:8123` 要动线上容器，需作者批准 |

## Gaps
| ID | Gap | Notes |
|---|---|---|
| G-01 | AR 容器没有内存/CPU 上限和日志轮转（服务器规则 D04/D05 对新软件的要求） | 需作者批准后统一加 |
| G-02 | `certbot` 服务已不用但仍在 compose 里 | 部署时只启动 db/backend/frontend/nginx |
