# FEATURE MAP（机器生成，勿手改）

- 生成器: `python agentic/verify.py map --write` | digest `ed249c2568f2` | 命令数 23
- 根帮助: bili — Bilibili CLI tool 📺

| 命令 | 语义 | 改状态 | 需登录 | 参数（必填*） | 到达方式 |
|---|---|---|---|---|---|
| `audio` | 下载视频音频并切分为 ASR-ready WAV 片段。 | 否 | 否 | bv_or_url*(bv_or_url), segment(--segment/-s), no_split(--no-split), output(--output/-o) | `bili audio --help` |
| `coin` | 给视频投币。 | 是 | 是 | bv_or_url*(bv_or_url), num(--num/-n), as_json(--json), as_yaml(--yaml) | `bili coin --help` |
| `dynamic-delete` | 删除一条动态。 | 是 | 是 | dynamic_id*(dynamic_id), yes(--yes), as_json(--json), as_yaml(--yaml) | `bili dynamic-delete --help` |
| `dynamic-post` | 发布一条纯文本动态。 | 是 | 是 | text(text), from_file(--from-file), as_json(--json), as_yaml(--yaml) | `bili dynamic-post --help` |
| `favorites` | 浏览收藏夹。 | 否 | 否 | fav_id(fav_id), page(--page/-p), as_json(--json), as_yaml(--yaml) | `bili favorites --help` |
| `feed` | 查看动态时间线。 | 否 | 是 | offset(--offset), as_json(--json), as_yaml(--yaml) | `bili feed --help` |
| `following` | 查看关注列表。 | 否 | 是 | page(--page/-p), as_json(--json), as_yaml(--yaml) | `bili following --help` |
| `history` | 查看观看历史。 | 否 | 是 | page(--page/-p), count(--max/-n), as_json(--json), as_yaml(--yaml) | `bili history --help` |
| `hot` | 查看热门视频。 | 否 | 否 | page(--page/-p), count(--max/-n), as_json(--json), as_yaml(--yaml) | `bili hot --help` |
| `like` | 点赞视频。 | 是 | 是 | bv_or_url*(bv_or_url), undo(--undo), as_json(--json), as_yaml(--yaml) | `bili like --help` |
| `login` | 扫码登录 Bilibili。 | 是 | 是 | — | `bili login --help` |
| `logout` | 注销并清除保存的凭证。 | 是 | 是 | — | `bili logout --help` |
| `my-dynamics` | 查看我发布的动态。 | 否 | 是 | offset(--offset), need_top(--top), count(--max/-n), as_json(--json), as_yaml(--yaml) | `bili my-dynamics --help` |
| `rank` | 查看全站排行榜。 | 否 | 否 | day(--day), count(--max/-n), as_json(--json), as_yaml(--yaml) | `bili rank --help` |
| `search` | 搜索用户或视频。 | 否 | 否 | keyword*(keyword), search_type(--type), page(--page), count(--max/-n), as_json(--json), as_yaml(--yaml) | `bili search --help` |
| `status` | 检查登录状态。 | 否 | 是 | as_json(--json), as_yaml(--yaml) | `bili status --help` |
| `triple` | 一键三连（点赞 + 投币 + 收藏）。 | 是 | 是 | bv_or_url*(bv_or_url), as_json(--json), as_yaml(--yaml) | `bili triple --help` |
| `unfollow` | 取消关注某个 UP（按 UID）。 | 是 | 是 | uid*(uid), yes(--yes), as_json(--json), as_yaml(--yaml) | `bili unfollow --help` |
| `user` | 查看 UP 主资料。 | 否 | 否 | uid_or_name*(uid_or_name), as_json(--json), as_yaml(--yaml) | `bili user --help` |
| `user-videos` | 查看 UP 主的视频列表。 | 否 | 否 | uid_or_name*(uid_or_name), count(--max/-n), as_json(--json), as_yaml(--yaml) | `bili user-videos --help` |
| `video` | 查看视频详情。 | 否 | 否 | bv_or_url*(bv_or_url), subtitle(--subtitle/-s), subtitle_timeline(--subtitle-timeline/-st), subtitle_format(--subtitle-format), comments(--comments/-c), ai(--ai), related(--related/-r), as_json(--json), as_yaml(--yaml) | `bili video --help` |
| `watch-later` | 查看稍后再看列表。 | 否 | 是 | as_json(--json), as_yaml(--yaml) | `bili watch-later --help` |
| `whoami` | 查看当前登录用户的详细信息。 | 否 | 是 | as_json(--json), as_yaml(--yaml) | `bili whoami --help` |

## agent 怎么用这张表
1. 先用命令名定位功能，再用 `bili <cmd> --help` 取真实参数（帮助文本是唯一权威）。
2. `改状态=是` 的命令在验证循环里必须用 dry-run/mock 或明确标注为人工步骤。
3. 新增/删除命令后跑 `verify map --write`；CI 中 `verify check` 会因 digest 漂移失败。
