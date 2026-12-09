# C3 hearyoutube-worker · Test suite｜测试

Run｜运行：`uv sync && .venv/bin/python -m pytest -q`（`tests/test_worker.py`、`tests/test_keywords.py`；共 67 个）。标「需要 NLTK 数据」的测试在没有 `nltk_data/`（或 `HYT_NLTK_DIR`）时自动跳过；先运行一次 `.venv/bin/python -c "from pathlib import Path; from hyt_worker.vocab import Vocab; Vocab(Path('nltk_data'))"` 即可下载。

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
| C-19 | dict 批量一一对应 | 5 段（含换行和 "— "） | 1 次请求、5 个结果、顺序一致 | `translate.py::GoogleDictTranslator` | `test_google_dict_batches_with_repeated_q_fields_one_answer_each` |
| C-20 | 429 不绕开 | dict 返回 429 | 不再请求 gtx，抛 RateLimited；其他服务商仍可用 | `translate.py::FallbackTranslator` | `test_a_google_429_skips_the_other_google_endpoint_but_not_other_providers` |
| C-21 | dict 改版 | 返回非数组 | 换到 gtx | `GoogleDictTranslator._post` | `test_a_broken_dict_endpoint_falls_back_to_gtx` |
| C-12 | 端到端上传 | 本地 docker 栈 | 服务器文件 sha256 与原件相同（RL1） | `api.py` + backend | manual（2026-12-08 通过） |
| C-22 | MP4 时长 | mvhd v0、v1、moov 在 mdat 之后、非 MP4 | 95.5 s、3600.25 s、None | `qc.py::mp4_duration` | `test_mp4_duration_reads_mvhd_v0_and_v1` |
| C-23 | 中文配音第二次才成功 | 第 1 次 403 | 用 YouTube 配音，不走 TTS | `download.py::_zh_extras` | `test_chinese_dub_that_works_on_the_second_try_is_used` |
| C-24 | 无配音 → TTS | YouTube 不提供配音 | Yunyang 生成 zh_tts.mp3；每段 `tts` 区间首尾相接；`checks` 写明原因；每段都有中文 | `pipeline.py::build_package`、`qc.py::check_tts` | `test_build_package_without_dub_uses_edge_tts_and_records_why`（需要 NLTK 数据）；真实视频见 C-26 |
| C-25 | 依赖升级成功 | 有新版本、自检通过 | 进度消息写明升级了什么，不发告警 | `upgrade.py::ensure_latest` | `test_upgrade_reports_a_clean_upgrade_without_alert`；真实 PyPI 演练（2026-12-09） |
| C-26 | 真实短视频端到端（无配音） | BBC 6 Minute English `pjFlVc-EDzc` | 质检通过；中文配音/字幕各试 3 次；TTS 文件逐帧合格 | 全流程 | manual（见 update-history Era 2） |

## Key words｜关键词（2026-12-09，`tests/test_keywords.py`）
| ID | Name | Input | Expected | Mechanism | Test |
|---|---|---|---|---|---|
| K-01 | 两把尺交叉 | 名次 × CEFR 的各种组合 | 3000–10000 × B2/C1/未收录 = 目标；A1/A2、名次 < 2000、> 20000 永不显示；其余按补位档 | `keywords.py::tier_of` | `test_tiers_cross_frequency_band_with_cefr_level` |
| K-02 | 名次按词元算 | fingers、london、steven、honor/honour | 变形并入词元；人名地名没有名次；CEFR 按词性取 | `vocab.py::Vocab` | `test_rank_counts_dictionary_words_not_inflected_forms_or_names`（需要 NLTK 数据，下同） |
| K-03 | 不选已掌握的词、人名、噪声 | 自写的访谈文稿（honor、commitment、similar、Tina Morgan、um、isn't、saw、exciting） | 这些都不出现；没有难词的短段显示 0 个 | `keywords.py::select_keywords` | `test_words_the_learner_knows_and_names_and_noise_are_never_picked` |
| K-04 | 同时是普通词的人名 | Amber / amber、Summit / summit、句首的 Hunter | 只选小写用法；句首的专名靠全文大小写统计识别 | `keywords.py::_mark_names` | `test_names_that_are_also_dictionary_words_are_told_apart_by_how_the_transcript_writes_them` |
| K-05 | 词元、等级、输出字段 | negotiating、investors、reluctantly、vulnerable | 词元正确；未收录的词按名次估等级并带 `est`；JSON 字段正确 | `_Selector._word`、`Keyword.to_json` | `test_inflections_become_lemmas_and_levels_come_from_the_lists_or_the_rank` |
| K-06 | 最多 6 个 | 一段里 12 个候选 | 正好 6 个，全是目标档里最常用的，按说出的先后排列 | `select_keywords` | `test_at_most_six_words_best_tier_first_shown_in_spoken_order` |
| K-07 | 近处不重复 | 同一个词隔 4 段、8 段出现 | 窗口内不再显示，窗口外再次显示 | `select_keywords` | `test_a_word_is_not_repeated_within_the_window_but_comes_back_later` |
| K-08 | 短语动词 | "figure it out"、"sat down" | 选出 figure out（原话 "figure it out"），常见的 sit down 不选 | `_Selector._phrase` | `test_phrasal_verbs_are_found_even_when_split_and_easy_ones_are_skipped` |
| K-09 | 可复现 | 同一文稿跑两次 | 结果完全一致 | `select_keywords` | `test_selection_is_deterministic` |
| K-10 | 没有 LLM | 2 段 3 个词 | 每个词元只翻译一次，`src: mt`；重试不再请求 | `keywords.py::add_meanings` | `test_without_an_llm_every_meaning_comes_from_the_plain_translators` |
| K-11 | LLM 与免费翻译合并、跨视频复用 | LLM 漏答一个词 | 漏的用免费翻译；多义词每段单独问；少义词下一个视频直接用缓存 | `add_meanings`、`MeaningCache` | `test_llm_meanings_first_then_translators_fill_what_it_left` |
| K-12 | 语境截取 | 很长的段 | 只发关键词附近的文字 | `keywords.py::context_of` | `test_context_sent_to_the_llm_is_the_neighbourhood_of_the_words` |
| K-13 | 请求形状 | 3 个词、2 段 | 1 次请求；`temperature 0`、`json_object`、`reasoning_effort none`、`max_completion_tokens`；用户消息是「语境行 + 编号词」；带围栏的 JSON 也能解析 | `llm.py::KeywordGlosser` | `test_request_is_small_json_mode_temperature_zero_and_reasoning_is_off` |
| K-14 | gpt-oss 参数 | 模型 `openai/gpt-oss-120b` | `reasoning_effort low`、`include_reasoning false`、输出上限多留 500 | `llm.py::reasoning_params` | `test_gpt_oss_gets_low_reasoning_hidden_and_room_to_think` |
| K-15 | 批量 | 400 个词 | ≤ 6 次请求，每次 ≤ 150 词；每分钟限额内（节流器确实等待了） | `KeywordGlosser._batches`、`Budget.wait_turn` | `test_many_words_are_packed_into_few_requests` |
| K-16 | 用量记账 | 响应带 `usage` 和 `x-ratelimit-*` | token 取自 `usage`；Groq 的当天请求数更大时以它为准；状态文件和摘要里没有 key | `Budget.spent`、`usage_summary` | `test_usage_is_counted_from_the_answer_and_kept_on_disk_never_the_key` |
| K-17 | 每个任务 45 % | 每次请求花 4 万 token | 第 3 次后本任务停止；重试仍然记得；另一个任务还有自己的份额；两个份额 ≤ 当天可用额度 | `Budget.refusal`、`llm_usage.json` | `test_one_job_may_use_only_its_share_so_two_jobs_fit_in_a_day` |
| K-18 | 第二个模型接手 | 第一个模型当天额度已满 | 只请求第二个模型 | `KeywordGlosser.gloss` | `test_the_second_model_takes_over_when_the_first_has_no_budget` |
| K-19 | 节流 | 一分钟内 3 × 3000 token；28 次请求；响应头说只剩 50 token | 分别等到窗口滑出 / 按响应头的重置时间等待 | `Budget.wait_turn` | `test_pacer_keeps_tokens_and_requests_under_the_minute_limits` |
| K-20 | 出包 | 假 LLM 只答 2 个词 | 段译文全部来自免费翻译；`translator` 字段不含 llm；`kw` 字段和 `pos` 取值合法；`checks.keywords` 有统计 | `pipeline.py::build_package` | `test_build_package_translates_segments_without_the_llm_and_keys_words_with_it` |
| K-21 | 重新选词工具 | 带 `checks`、`files`、`zh_yt`、`tts` 的旧包 | 原文件不变；新文件只换 `kw`、只加 `checks.keywords`；包级字段、字段顺序、每段其他字段完全相同；短语和它的动词不重复显示 | `main.py::cmd_rekey` | `test_rekey_rewrites_only_the_key_words_of_an_existing_package` |
| K-23 | 邻段补位顺序 | 8 段，其中一段没有词 | 自己的词在前；按 k-1、k+1、k-2、k+2、k-3、k+3 补；首段只向后借、末段只向前借；输入不被修改 | `keywords.py::fill_from_neighbours` | `test_free_places_are_filled_from_neighbours_nearest_first_earlier_before_later` |
| K-24 | 补位去重与上限 | 邻段有相同词元；一段已满 6 个 | 已有的词元跳过；永不超过 6 个；满的段不借；`near: true` 只出现在借来的词上，`home` 不写进包 | `fill_from_neighbours`、`Keyword.to_json` | `test_borrowing_skips_lemmas_already_listed_and_never_exceeds_six` |
| K-25 | 选词默认带补位 | 自写的访谈文稿 | 每段自己的词与不补位时完全相同（20 段不重复规则只管自己的词）；空段显示刚听到的词 | `select_keywords` | `test_select_keywords_borrows_by_default_and_own_words_keep_the_no_repeat_rule`（需要 NLTK 数据） |
| K-26 | 借词不增加 LLM 用量 | 多义词在两段各出现一次并被借到中间一段 | 发给 LLM 的请求与不借词时逐字相同；借来的词用它自己那一段的释义 | `keywords.py::add_meanings` | `test_borrowed_words_cost_the_llm_nothing_and_carry_the_meaning_of_their_home_segment` |
| K-22 | 真实文稿 | 一个 1 小时 49 分公开访谈的英文字幕（623 段） | 无 key：全部 646 个词有释义；模拟 LLM 服务器：9 次请求、20,075 token | 全流程 `hyt-worker rekey` | manual（2026-12-09，见 update-history Era 3）；真实 Groq key：作者 2026-12-09 在自己的视频上跑通（8 次请求，16,339 token），本组件的会话没有重复 |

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
| A-11 | LLM 当天额度已用完 | 状态文件显示只剩 10 token | 不发任何请求；关键词照样有释义（免费翻译） | `Budget.refusal`、`add_meanings` | `test_exhausted_day_budget_sends_nothing_and_leaves_the_words_to_the_fallback` |
| A-12 | UTC 换日 | 状态文件是昨天的；或任务运行中跨过午夜 | 从零开始计数 | `Budget._roll` | `test_a_new_utc_day_starts_from_zero` |
| A-13 | 429，等待很久 | `retry-after: 3600` | 只请求 1 次、不睡眠；该模型到期前后续任务也不再请求；到期后恢复 | `KeywordGlosser._ask`、`Budget.block` | `test_429_with_a_long_wait_falls_back_and_is_remembered_for_later_jobs` |
| A-14 | 429，等待很短 | `retry-after: 7` | 等 7.5 s 后重试成功 | `KeywordGlosser._ask` | `test_429_with_a_short_wait_is_waited_out_once_or_twice` |
| A-15 | LLM 服务故障 | HTTP 500 / 答非 JSON / 连不上 | 重试一次后放弃，返回空，不抛异常 | `KeywordGlosser._ask` | `test_server_errors_and_broken_answers_end_quietly`、`test_an_llm_that_blows_up_never_fails_the_job` |
| A-16 | LLM 答案不可用 | 英文答案、数字、过长的解释 | 丢弃或截成第一个释义；丢弃的词改用免费翻译 | `llm.py::_clean` | `test_unusable_meanings_are_dropped_not_shown` |
| A-17 | 接口不认识推理参数 | 第一次返回 400 | 去掉推理参数再问一次 | `KeywordGlosser._ask` | `test_an_endpoint_that_rejects_the_reasoning_switch_is_asked_again_without_it` |
| A-18 | 没配 key | 只有 base URL 和模型 | 不创建 LLM 客户端 | `llm.py::glosser_from_env` | `test_no_key_means_no_llm` |
