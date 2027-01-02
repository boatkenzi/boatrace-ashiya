# 芦屋公式データ収集（再構築版）

芦屋公式スマートフォンサイトを優先し、全国 BOAT RACE 公式で開催有無、三連単オッズ、払戻を補助確認する。旧 `kenzi953` リポジトリは参照不可だったため、芦屋基準の仕様と現在の公式画面から再構築した。

## 自動実行（日本時間）

- 21:00（開催日の前日）: 翌日の出走表・コメント・得点率・勝負駆け等を取得。サイトが翌日分に切り替わっていなければ保存しない。
- 17:00（開催日）: その日の展示・成績・確定オッズ・払戻を集計し、全国公式と照合。
- Actionsの実行は遅れることがある。遅れても対象日は変わらない。
- 手動: Actions → 芦屋公式データ収集 → Run workflow。raceを空にすると全12R、指定すると1レース。date空欄＝日本時間当日。live＝随時取得。

## 保存

`data/YYYY-MM-DD.json` に当日の全レースを統合。`fields` は項目ごとの値、status、出典、収集時刻、モードを保持。`attempts` は収集履歴、`missing` と `missing_rate` は未検証項目を表示。公式の開催一覧で非開催を確認できた日は欠損率対象外。芦屋の潮位は対象外。コメントは前日21時の取得値を保存し、手動で `morning` を動かしたときだけ更新する。得点率早見は公式が対象レースの直前時点で止めているので、新しい値に更新する。

項目は全部で48項目（`odds_before` は欠損率に数えない）。大村（45項目）に合わせて `pre_inspection_time`、`leg_evaluation`、`exhibition_rating`、`latest_comments` を追加した。芦屋だけの `recent_national`、`recent_local`、`pit_condition` も残すため、大村より3項目多い。

## 追加項目（予想用）

- `venue_course_stats`: 芦屋のコース別1着・2連・3連率と決まり手。公式の競走成績から自作集計。
- `racer_techniques`: 選手の進入コース別成績と、勝ったときの決まり手。1コースは負けたときの決まり手も持つ。全国24場が対象。
- `extra_rates`: 体重・調整重量、ボート2連率、全国・当地・モーター・ボートの3連率。前日は公式番組表だけなので `partial`、当日は非公式の Boatrace Open API を加える。
- `field_ranks`: 展示タイム等の6艇内の順位。
- `course_fixed`: 進入固定レースか（公式番組表）。`stabilizer`: 安定板使用か、`new_propeller`: 新プロペラに交換したか（全国公式の直前情報。当日のみ）。
- `qualification_battle` 勝負駆け: 公式の早見・得点表・得点率ランキングから自作計算。準優の線は18位、予選は節の終わりから3日目までとみなす(節によって違うことがある)。予選の日だけ。レース後は計算しない。
- `period_stats` 期間ごとのコース別成績: 直近1か月・3か月・6か月・1年と当地1年の、1着率・2連率・3連率・平均ST・ST順位。1コースは逃げ率と負けたときの決まり手、2コースは1コースに逃げられた率も持つ。全国24場の公式競走成績から自作し、対象日より前だけを使う。進入は展示が出るまで枠なりとみなす。
- `recent_national` 全国の過去3節、`recent_local` 芦屋の過去3節: 公式に表示がないため、全国24場の公式競走成績から自作する。今節より前、記録のある約1年分。
- `pit_condition` 直前気配と `expert_prediction` 直前予想の買い目: 芦屋公式の「直前予想」からつながる日刊スポーツのページ。転載が禁じられているため、記者の文章は保存しない。足の評価(出足・伸び足・回り足)は芦屋公式にない。
- `pre_inspection_time` 前検タイム: 芦屋公式の「モーター抽選結果・前検タイムランキング」を出走表に突き合わせる。表示中の開催期間に対象日がない表は使わず、登録番号・選手名・モーター番号が合わない値も使わない。
- 大村に合わせて項目だけ追加し、芦屋公式に欄がないため `missing` のまま理由を記録するもの（2027-01-02実測）: `leg_evaluation` 足の評価とモーター評価（出走表・直前情報・日刊直前予想のどこにも欄がない）、`exhibition_rating` 展示評価（直前情報表に評価列がない。日刊の直前気配A〜Eは `pit_condition` で収集）、`latest_comments` 当日コメント（選手コメントは前日のもののみと公式に明記）。推測で埋めない。
- 展示の予備: 芦屋公式で取れなかった展示タイム・チルト・部品交換・進入・展示STだけを Open API(非公式)で補い、`status` を `backup` にする。1周・まわり足・直線は補えない。
- `scratched`: 欠場の艇番（空なら欠場なし）。公式に一覧がないため、展示タイムと3連単オッズの両方が空の艇だけを欠場とする。手がかりが食い違えば未確定。結果が出たら着順の「欠」で確定する。
- `venue_wind_stats`: 風向き・風速・波高ごとのコース別1着率と決まり手。`wind_match`: 展示の風に合う傾向。`stats/ashiya_weather.csv` に各レースの公式の風と波を残す。件数が150に満たない条件は広い条件で見る。
- `odds_before`: 締切前に `live` で取ったオッズ。取ったレースだけに入り、欠損率には数えない。

集計は対象日より前の過去365日だけを使う。率の分母にF・L・欠場は含めない。元の行は `stats/history/YYYY-MM.csv`。過去分の最初の取得は Actions の「過去成績の一括取得」。

## 照合規則

開催日・場コード・レース・艇番・登録番号を照合し、欠落・曖昧な値を補完しない。能力指数バーは色（緑を含む）と塗りつぶし数を別々に取得、枠番別履歴の進入は公式の「非表示は枠どおり」の凡例に従う。10走未満の理由は未確認なら断定しない。直前気象は公式スタート展示欄の値を採用し、直前レース終了時点などの観測ラベルを保存して展示時刻の実測値と区別する。着順全6艇・三連単払戻は全国公式と照合する。芦屋のピットレポートは選手コメントと同一として `pit_report` に `comments` の別名を提供し、欠損率は別名を除く項目で計算する。地方公式の発売中オッズ表は実地未検証なので全国公式オッズを補助取得する。結果情報と直前情報の時点を混同しない。

## データの状態

`verified`: 表の構造と必要値を確認したもの。`partial`: 一部未取得または時点未確定。`local_only`: 各場公式のみ取得。`derived`: 公式の測定値から整理したもの。`missing`: 未確認・未取得。ソース変更時はテストと現物を確認して修正。未開催・取得失敗を予測用データに転用しない。

## 主要出典

- https://www.boatrace-ashiya.com/sp/index.php?page=yosou-yosou
- https://www.boatrace-ashiya.com/sp/index.php?page=raceinfo-racecourse
- https://www.boatrace-ashiya.com/sp/index.php?page=raceinfo-racer_comment
- https://www.boatrace-ashiya.com/sp/index.php?page=raceinfo-tokutenrank
- https://www.boatrace-ashiya.com/sp/index.php?page=raceinfo-timerank
- https://www.boatrace.jp/owpc/pc/race/index

## ローカル検証

```sh
python -m unittest discover -s tests -v
python -m pip install -r requirements.txt
python -m playwright install chromium
python collector.py --phase live --race 1
```

この初期版は公式画面で確認した構造を用いた実装であり、実際のActions実行結果と欠損ログに基づく追加調整が必要。予想の的中を保証しない。
