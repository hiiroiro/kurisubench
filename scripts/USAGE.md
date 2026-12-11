# KurisuBench KB-EA-01 採点スクリプトの使い方

Python 3.9以上があれば動きます。追加のインストールはいりません。
コマンドはWindowsのコマンドプロンプトかPowerShellで、kurisubench フォルダから実行します。

## 1. 基準EAの取引一覧を作る（最初に1回だけ）

基準EAのバックテストのレポートから、比べる元になる取引一覧を作ります。

```
py scripts\check_trades.py tasks\kb-ea-01\v1.0\reference\report.htm --export-entries tasks\kb-ea-01\v1.0\reference\entries.csv
```

基準EA自身もSC1〜SC3がすべてPASSになることを、このとき確かめます。

## 2. 各モデルのEAを判定する

```
py scripts\check_trades.py runs\2026-W51\model-a\report.htm --reference tasks\kb-ea-01\v1.0\reference\entries.csv --update-result runs\2026-W51\model-a\result.json
```

- 画面にSC1〜SC3の結果と一致率が出て、result.json の spec_checks と match_rate が書き換わります。
- SC3が REVIEW のときは、損切りか利確が仕様より広いだけです。テスターの操作ログにストップレベルで広げた旨があれば、result.json の SC3 を true に、なければ false に手で直します。
- XAUUSDが小数点以下3桁の業者なら --point 0.001 を付けます（初期値は0.01）。

## 3. 点数を出して週次CSVを作る

```
py scripts\score.py "runs\2026-W51\*\result.json" --out leaderboards\2026-W51.csv --markdown leaderboards\2026-W51.md --write-scores
```

- 点数の高い順にCSVとMarkdownの順位表を作ります。CSVはExcelでそのまま開けます。
- --write-scores を付けると、各 result.json に scores が書き込まれます。
- 必要な値が足りない result.json や、SC3が REVIEW のままのものは点数を付けずに名前を表示します。

## レポートの形式が合わないとき

```
py scripts\check_trades.py runs\2026-W51\model-a\report.htm --dump-tables
```

読み取れた表の見出しと最初の数行が出ます。見出しの名前が違うときは、check_trades.py の上のほうにある SECTION_ALIASES と COLUMN_ALIASES に、その名前を足してください。直すのはこの PARSING の部分だけで、判定の部分は触らずに済みます。

## CSVで渡す場合の形式

1行が1つの約定で、列は time, order, type, direction, price, sl, tp です。区切りはカンマ、セミコロン、タブのどれでも読めます。

```
time,order,type,direction,price,sl,tp
2024.01.02 10:00:05,2,buy,in,2060.00,2055.00,2070.00
2024.01.03 14:00:02,3,sell,out,2068.00,,
```
