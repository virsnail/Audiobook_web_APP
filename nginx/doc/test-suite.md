# C4 gateway · Test suite｜测试

| ID | Name | Expected | Test |
|---|---|---|---|
| C-01 | 配置语法 | `nginx -t` 通过 | manual（部署第 7 步；本地 2026-12-08 通过） |
| C-02 | Range 经 X-Accel | 206 + 正确 Content-Type | manual（2026-12-08） |
| C-03 | `/media/books/hyt/…` | 404 | manual（2026-12-08） |
| C-04 | `/_hyt_media/…` 直接访问 | 404（internal） | manual（2026-12-08） |
| C-05 | 旧路径 `/login` | 302 → `/ar/login` | manual（部署验收） |
| C-06 | `/dk/` 不受影响 | 200 | manual（部署验收） |
| A-01 | 业务冒烟测试 T01/T02 前后一致 | 全 PASS | manual（每次部署，服务器脚本） |
