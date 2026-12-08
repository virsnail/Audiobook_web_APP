# C2 frontend · Backlog

## Bugs
| ID | Bug | Severity | Notes |
|---|---|---|---|
| B-01 | 中英文切换时约 0.5–1 s 空隙（换 src 重新加载） | 低 | 可在非 iOS 设备上预加载第二个 audio 元素；或 MSE |
| B-03 | 页面连续打开超过 24 小时，票据过期后新加载的音频/封面 401 | 低 | 刷新页面即可；可加"401 时更新票据并重试" |
| B-02 | 手机锁屏时浏览器把定时器降频，段落边界可能多播放约 0.25–1 s | 低 | 依赖 `timeupdate`；可接受，开车实测后再定 |

## Gaps｜缺口
| ID | Gap | Notes |
|---|---|---|
| G-01 | 没有真机 iPhone/Android 锁屏测试 | 部署后由作者开车实测（见 test-suite A-04） |
| G-02 | svelte-check 有旧的 21 个错误（`.ts` 扩展导入等，非 HearYoutube） | 旧问题 |

## Ideas
| ID | Idea |
|---|---|
| I-01 | 生词本：点关键词收藏，复习时只播含生词的段 |
| I-02 | 跟读模式：英文后留出与段等长的静音，练口语 |

## Done｜已完成
| ID | 内容 | 关闭 |
|---|---|---|
| B-04 | SvelteKit 2.x 剩余 5 个告警 | 2026-12-08 升级到 SvelteKit 3.5.0，`pnpm audit` 0 个漏洞 |
