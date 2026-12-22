# 朝報のPC版プレビュー

3案件・12件の架空PRで、カンバンと関係図から判断や操作を試せます。更新するとPR #422が完了に移ります。回答と相談は画面内だけに反映され、再読み込みで初期状態に戻ります。

Node.js 24 と npm を使い、このディレクトリで実行します。

```sh
npm ci --ignore-scripts
npm run check
npm run preview
```

表示されたローカルURLを開きます。終了は Ctrl+C です。ビルド済みの dist/index.html は単体でも開けます。

- 整形は npm run fmt、検査は npm run lint で実行します。
- Chrome での操作テストはビルド後に BROWSER_CHANNEL=chrome npm test で実行します。

本番の朝報画面は `legacy/template.html` と `legacy/controller.js` から `node generate-legacy.mjs` で生成します。`npm run check` は生成結果との差分も検査します。
