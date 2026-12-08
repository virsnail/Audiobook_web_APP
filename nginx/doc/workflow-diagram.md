# C4 gateway · Workflow｜流程

```mermaid
flowchart TD
  H[宿主机 nginx HTTPS] --> N[audiobook_nginx :80]
  N -- "= /login 等旧路径" --> R[302 → /ar…]
  N -- "/api/*" --> B[backend :8000]
  B -- "X-Accel-Redirect /_hyt_media/hyt/…" --> I["internal location → /var/www/media/books/hyt/…"]
  I --> H
  N -- "/media/books/hyt/*" --> X[404]
  N -- "/media/*" --> M[静态文件 /var/www/media]
  N -- "/dk/*" --> D[dk-english :8000]
  N -- "其余" --> F[frontend :3000]
```

```mermaid
sequenceDiagram
  participant W as C3 worker
  participant H as host nginx (≈20 MB body limit)
  participant N as audiobook_nginx (1717M)
  participant B as backend
  W->>H: PUT /api/hyt/worker/jobs/{id}/files/video.mp4?offset=N (8 MiB)
  H->>N: proxy
  N->>B: proxy /hyt/worker/… (timeout 300 s)
  B-->>W: 200 {size}
```
