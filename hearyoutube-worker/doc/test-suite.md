# C3 hearyoutube-worker · Test suite｜测试

Run｜运行：`uv sync && .venv/bin/python -m pytest -q`（`tests/test_worker.py`）。

## Common｜常规
| ID | Name | Input | Expected | Mechanism | Test |
|---|---|---|---|---|---|
| C-01 | json3 解析 | 含 `>>`、`[music]`、`[clears throat]` 的事件 | 标签去掉，说话人标记落在下一个词，逐词时间正确 | `captions.py::parse_json3` | `test_parse_json3_word_offsets_speaker_marks_and_sound_tags` |
| C-02 | 人工字幕无逐词时间 | 单 seg 事件 | 词均匀分布在事件时长内 | `captions.py::parse_json3` | `test_manual_captions_spread_words_over_the_event` |
| C-03 | 断句 | "Dr." "3.5" | 不在缩写和小数处断句 | `segment.py::_ends_sentence` | `test_sentences_respect_abbreviations_and_decimals` |
| C-04 | 语义段大小 | 40 句 | 每段 1–5 句、≤ 26 s、词不丢不重 | `segment.py::group_chunks` | `test_chunks_hold_1_to_5_sentences_and_respect_max_length` |
| C-05 | 换人说话 | `>>` | 新段 | `group_chunks` | `test_speaker_change_starts_a_new_chunk` |
| C-06 | 长停顿 | 间隔 > 1.6 s | 新段 | `group_chunks` | `test_long_pause_starts_a_new_chunk` |
| C-07 | 段边界 | — | 不重叠、不超出视频 | `segment.py::chunk_bounds` | `test_bounds_never_overlap_and_stay_inside_the_video` |
| C-08 | 选流 | 多语言 m4a、DRC、VP9 | 480p H.264、英文原声非 DRC 128k、zh-Hans 配音 | `download.py::_pick_video/_pick_audio` | `test_format_picking` |
| C-09 | 翻译分批 | 10×1000 字符 | 每批 ≤ 3500 字符，不丢 | `translate.py::_batches` | `test_batches_respect_the_character_limit` |
| C-10 | 翻译备用 | 第一个后端报错 | 用第二个 | `translate.py::FallbackTranslator` | `test_fallback_translator_uses_the_next_backend` |
| C-11 | 端到端出包 | 真实 DOAC 视频 | segments.json 合法，三路时长一致 | `pipeline.py::build_package` | manual：`hyt-worker local <url> <dir>`（2026-12-08 通过） |
| C-13 | 安装后找到项目目录 | `pip install .` 到 venv | `.env`、work、logs 在 venv 的上一级目录 | `main.py::_app_dir` | `test_app_dir_is_the_folder_holding_the_venv_when_installed` |
| C-14 | 翻译缓存 | 第 2 批失败 | 第 1 批已存盘；重试只翻译缺的 | `translate.py::CachedTranslator` | `test_cached_translator_keeps_finished_batches_across_a_failure` |
| C-15 | 翻译链配置 | `google-gtx,translators:bing,translators` | 三个后端按序 | `translate.py::make_translator` | `test_translator_spec_parsing` |
| C-16 | 429 立即停止 | Google 返回 429 | 只请求 1 次，整条链抛 `RateLimited` | `translate.py::GoogleGtxTranslator._one` | `test_http_429_stops_at_once_and_marks_the_chain_rate_limited` |
| C-17 | LLM 分批与缓存 | 第 2 批 500 | 第 1 批保留，失败的为 None；重试只补缺 | `llm.py::LlmLesson.run` | `test_llm_lesson_parses_batches_caches_and_leaves_failures_to_the_fallback` |
| C-18 | LLM 与免费翻译合并 | LLM 只完成第 1 段 | 第 1 段用 LLM 译文和语境义，其余用后备翻译 | `pipeline.py::build_package` | `test_build_package_mixes_llm_results_with_the_plain_fallback`（需要 NLTK 数据） |
| C-19 | dict 批量一一对应 | 5 段（含换行和 "— "） | 1 次请求、5 个结果、顺序一致 | `translate.py::GoogleDictTranslator` | `test_google_dict_batches_with_repeated_q_fields_one_answer_each` |
| C-20 | 429 不绕开 | dict 返回 429 | 不再请求 gtx，抛 RateLimited；其他服务商仍可用 | `translate.py::FallbackTranslator` | `test_a_google_429_skips_the_other_google_endpoint_but_not_other_providers` |
| C-21 | dict 改版 | 返回非数组 | 换到 gtx | `GoogleDictTranslator._post` | `test_a_broken_dict_endpoint_falls_back_to_gtx` |
| C-12 | 端到端上传 | 本地 docker 栈 | 服务器文件 sha256 与原件相同（RL1） | `api.py` + backend | manual（2026-12-08 通过） |
| C-22 | MP4 时长 | mvhd v0、v1、moov 在 mdat 之后、非 MP4 | 95.5 s、3600.25 s、None | `qc.py::mp4_duration` | `test_mp4_duration_reads_mvhd_v0_and_v1` |
| C-23 | 中文配音第二次才成功 | 第 1 次 403 | 用 YouTube 配音，不走 TTS | `download.py::_zh_extras` | `test_chinese_dub_that_works_on_the_second_try_is_used` |
| C-24 | 无配音 → TTS | YouTube 不提供配音 | Yunyang 生成 zh_tts.mp3；每段 `tts` 区间首尾相接；`checks` 写明原因；每段都有中文 | `pipeline.py::build_package`、`qc.py::check_tts` | `test_build_package_without_dub_uses_edge_tts_and_records_why`（需要 NLTK 数据）；真实视频见 C-26 |
| C-25 | 依赖升级成功 | 有新版本、自检通过 | 进度消息写明升级了什么，不发告警 | `upgrade.py::ensure_latest` | `test_upgrade_reports_a_clean_upgrade_without_alert`；真实 PyPI 演练（2026-12-09） |
| C-26 | 真实短视频端到端（无配音） | BBC 6 Minute English `pjFlVc-EDzc` | 质检通过；中文配音/字幕各试 3 次；TTS 文件逐帧合格 | 全流程 | manual（见 update-history Era 2） |

## Abnormal｜异常
| ID | Name | Input | Expected | Mechanism | Test |
|---|---|---|---|---|---|
| A-01 | 机器人校验 | YouTube 要求登录 | 任务失败且不重试 | `main.py::process_job` | not automated |
| A-02 | 上传中断 | 第 N 块失败 | 下次从服务器已有字节续传 | `api.py::upload` 409 分支 | not automated |
| A-03 | 两个 cron 重叠 | 上一轮未结束 | 第二轮立即退出 | `main.py::cmd_run` flock | not automated |
| A-04 | 视频无中文配音 | — | 生成 zh_tts.mp3 与每段 `tts` 区间（CBR，区间终点 = 文件时长） | `tts.py::synthesize` | manual（2026-12-08：3 段，7.44 s = ffprobe） |
| A-06 | 英文音频或字幕不合格 | 缺 en.m4a / 时长只有 40 s / 字幕为空 / 字幕停在 10 % | `QualityError`，任务失败并写明原因 | `qc.py::check_english` | `test_quality_gate_requires_english_audio_and_captions` |
| A-07 | 英文字幕下载不到 | — | `DownloadError("no English captions")` | `download.py::download_all` | `test_english_captions_missing_still_fails_the_job` |
| A-08 | 中文配音、字幕 3 次都失败 | 下载一直失败 | 各试 3 次（每次重新读格式），之后走 TTS/机器翻译，原因带"(3 tries)" | `download.py::_zh_extras` | `test_chinese_dub_and_captions_are_tried_three_times_then_given_up`、`test_no_dub_offered_is_rechecked_three_times_then_tts` |
| A-09 | TTS 输出格式变了 | 码率中途改变 / 带 ID3 / 区间对不上文件时长 | `QualityError`，不交出播放器会跳错位置的包 | `qc.py::check_tts`、`mp3_format` | `test_tts_output_must_be_the_exact_cbr_mp3_the_player_seeks_in` |
| A-10 | 新版本依赖自检失败 | edge-tts 新版输出不对 | 先试最新发布，仍失败就回滚到原版本，发告警邮件，任务照常继续 | `upgrade.py::ensure_latest` | `test_upgrade_rolls_back_when_the_new_versions_fail_the_self_test`；真实 pip 回滚演练（2026-12-09） |
| A-05 | 谷歌静默返回空译文 | HTTP 200、条数对，但整批是 "" | 同一接口重试（20 s、40 s），仍空则换下一个接口；空译文不进缓存；有段落仍未翻译时任务失败、稍后重试，绝不交出带空洞的包 | `translate.py::_blanks`、`FallbackTranslator`、`CachedTranslator`、`pipeline.py::build_package` | `tests/test_worker.py` 5 个 `empty` 测试（2026-12-09 生产事故复现） |
