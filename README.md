# 芦屋公式データ収集（再構築版）

芦屋公式スマートフォンサイトを優先し、全国 BOAT RACE 公式で開催有無、三連単オッズ、払戻を補助確認する。旧 `kenzi953` リポジトリは参照不可だったため、芦屋基準の仕様と現在の公式画面から再構築した。

## 自動実行（日本時間）

- 08:00: 朝の出走表・コメント・得点率・勝負駆け等を取得。実際の取得時刻を記録する（Actionsの実行遅延はあり得る）。
- 16:00: 芦屋公式が翌日情報へ切り替わる前に、展示、直前情報、成績を保存。
- 19:00: 翌日の出走表・コメント等を先取り。サイトが翌日分に切り替わっていなければ保存しない。朝8:00の取得で更新する。
- 23:00: 日付固定の全国公式で確定オッズ・払戻を照合。
- 手動: Actions → 芦屋公式データ収集 → Run workflow。raceを空にすると全12R、指定すると1レース。date空欄＝日本時間当日。live＝随時取得。

## 保存

`data/YYYY-MM-DD.json` に当日の全レースを統合。`fields` は項目ごとの値、status、出典、収集時刻、モードを保持。`attempts` は収集履歴、`missing` と `missing_rate` は未検証項目を表示。公式の開催一覧で非開催を確認できた日は欠損率対象外。芦屋の潮位は対象外。朝コメント・得点率・勝負駆けは朝取得のまま保存し、後の値で上書きしない。

## 照合規則

開催日・場コード・レース・艇番・登録番号を照合し、欠落・曖昧な値を補完しない。能力指数バーは色（緑を含む）と塗りつぶし数を別々に取得、枠番別履歴の進入は公式の「非表示は枠どおり」の凡例に従う。10走未満の理由は未確認なら断定しない。直前気象は公式スタート展示欄の値を採用し、直前レース終了時点などの観測ラベルを保存して展示時刻の実測値と区別する。着順全6艇・三連単払戻は全国公式と照合する。芦屋のピットレポートは選手コメントと同一として `pit_report` に `comments` の別名を提供し、欠損率は独立28項目で計算する。地方公式の発売中オッズ表は実地未検証なので全国公式オッズを補助取得する。結果情報と直前情報の時点を混同しない。

## データの状態

`verified`: 表の構造と必要値を確認したもの。`partial`: 一部未取得または時点未確定。`local_only`: 各場公式のみ取得。`derived`: 公式の測定値から整理したもの。`missing`: 未確認・未取得。ソース変更時はテストと現物を確認して修正。未開催・取得失敗を予測用データに転用しない。

## 主要出典

- https://www.boatrace-ashiya.com/sp/index.php?page=yosou-yosou
- https://www.boatrace-ashiya.com/sp/index.php?page=raceinfo-racecourse
- https://www.boatrace-ashiya.com/sp/index.php?page=raceinfo-racer_comment
- https://www.boatrace-ashiya.com/sp/index.php?page=raceinfo-tokutenrank
- https://www.boatrace.jp/owpc/pc/race/index

## ローカル検証

```sh
python -m unittest discover -s tests -v
python -m pip install -r requirements.txt
python -m playwright install chromium
python collector.py --phase live --race 1
```

この初期版は公式画面で確認した構造を用いた実装であり、実際のActions実行結果と欠損ログに基づく追加調整が必要。予想の的中を保証しない。
