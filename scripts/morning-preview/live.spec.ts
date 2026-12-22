import { test, expect } from "@playwright/test";
import { spawn } from "node:child_process";
import { once } from "node:events";

test.use({ viewport: { width: 1440, height: 900 }, channel: process.env.BROWSER_CHANNEL });

test("live page uses isolated server data and preserves drafts", async ({ page }, testInfo) => {
  const server = spawn("python3", ["../../tests/morning_live_fixture.py"]);
  try {
    let stderr = "";
    server.stderr.on("data", (chunk) => {
      stderr += chunk;
    });
    const url = await Promise.race([
      once(server.stdout, "data").then(([data]) => String(data).trim()),
      once(server, "close").then(([code]) => {
        throw new Error(`Fixture exited (${code}): ${stderr}`);
      }),
    ]);
    const errors: string[] = [];
    const posts: string[] = [];
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("request", (request) => {
      if (!request.url().startsWith(url)) errors.push(request.url());
      if (request.method() === "POST") posts.push(request.url());
    });
    await page.goto(url);
    await expect(page.locator(".card")).toHaveCount(3);
    expect(posts).toEqual([]);
    await expect(page.getByText("初期状態に戻す")).toHaveCount(0);
    await expect(page.locator("#board article")).toHaveCount(0);
    await page.getByRole("button", { name: "PRなしの案件の詳細を開く" }).click();
    await expect(page.locator("#detail")).toContainText("同じターンへの送達は回答を特定できません");
    await expect(
      page.locator("#detail").getByRole("button", { name: "担当チャットを開く" }),
    ).toBeVisible();
    await page.keyboard.press("Escape");
    const first = page.getByRole("button", { name: "架空の案件Aの詳細を開く" });
    await expect(first).toContainText("競合");
    await expect(first).toContainText("前回確認: CI失敗");
    await expect(first.getByRole("link")).toHaveAttribute(
      "href",
      "https://github.com/example/first/pull/1",
    );
    await page.getByLabel("検索").fill("PR #1");
    await expect(page.locator(".card")).toHaveCount(2);
    await page.getByLabel("検索").fill("#1");
    await expect(page.locator(".card")).toHaveCount(2);
    await page.getByLabel("検索").fill("");
    await first.focus();
    await page.keyboard.press("Enter");
    const detail = page.locator("#detail");
    await expect(detail).toBeVisible();
    const draft = detail.getByLabel("架空の案件Aへの相談");
    await draft.fill("保存する架空の相談");
    await expect(first).toContainText("下書きあり");
    await expect(detail.getByText("下書きを保存しました")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(first).toBeFocused();
    await first.click();
    await expect(draft).toHaveValue("保存する架空の相談");
    await expect(detail).toContainText("テスト成功");
    await detail.getByText("対象版を比較").click();
    await page
      .context()
      .grantPermissions(["clipboard-read", "clipboard-write"], { origin: new URL(url).origin });
    await expect(detail.getByRole("button", { name: "SHAをコピー" })).toHaveCount(0);
    await detail.getByRole("button", { name: "担当チャットを開く" }).click();
    await page.locator("#modal").getByRole("button", { name: "閉じる" }).click();
    await expect(page.getByRole("status").filter({ hasText: "コピーしました" })).toBeVisible();
    await detail.getByLabel("保留する").check();
    await detail.getByRole("button", { name: "担当に回答する" }).click();
    await expect(detail).toContainText("未読の回答");
    await detail.getByLabel("実施する", { exact: false }).check();
    await detail.getByRole("button", { name: "担当に回答する" }).click();
    await expect(detail).toContainText("回答: 実施する");
    await expect(detail).not.toContainText("依頼時の対象版");
    await expect(detail.getByRole("link", { name: "依頼時の差分を見る ↗" }).first()).toBeVisible();
    await detail.getByRole("button", { name: "対応した" }).click();
    await expect(detail).toContainText("回答済み: 対応した");
    await detail.getByRole("button", { name: "既読にする" }).first().click();
    await expect(detail).toContainText("既読");
    await detail.getByRole("button", { name: "確認を終える" }).first().click();
    await expect(detail).toContainText("確認終了");
    await draft.fill("架空の修正を相談");
    await draft.press("Enter");
    await expect(draft).toHaveValue("架空の修正を相談\n");
    await draft.fill("架空の修正を相談");
    const beforeSend = posts.filter((url) => url.endsWith("/send")).length;
    await draft.dispatchEvent("keydown", { key: "Enter", metaKey: true, isComposing: true });
    expect(posts.filter((url) => url.endsWith("/send"))).toHaveLength(beforeSend);
    await draft.press("Meta+Enter");
    await expect(detail).toContainText("架空の修正を相談");
    expect(posts.filter((url) => url.endsWith("/send"))).toHaveLength(beforeSend + 1);
    await page.screenshot({
      path: testInfo.outputPath("live-detail-light.png"),
      animations: "disabled",
    });
    await page.keyboard.press("Escape");
    await page.getByRole("button", { name: "次の未読" }).click();
    await expect(detail).toContainText("架空の案件A");
    await page.keyboard.press("Escape");
    await page.getByRole("button", { name: "配色を切り替える" }).click();
    await expect(page.locator(".app")).toHaveAttribute("data-theme", "dark");
    await page.screenshot({
      path: testInfo.outputPath("live-board-dark.png"),
      animations: "disabled",
    });
    await page.getByRole("button", { name: "PRの関係図" }).click();
    await expect(page.locator(".prnode")).toHaveCount(3);
    const middle = await page.locator(".prnode").filter({ hasText: "依存PR" }).boundingBox();
    expect(middle).not.toBeNull();
    const wires = page.locator(".react-flow__edge-dependency path.react-flow__edge-path");
    await expect(wires).toHaveCount(3);
    const crossesMiddle = await wires.evaluateAll(
      (paths, rect) =>
        paths.some((element) => {
          const path = element as SVGPathElement;
          const matrix = path.getScreenCTM();
          if (!matrix) return true;
          for (let i = 0; i <= 500; i++) {
            const point = path
              .getPointAtLength((path.getTotalLength() * i) / 500)
              .matrixTransform(matrix);
            if (
              point.x > rect!.x + 2 &&
              point.x < rect!.x + rect!.width - 2 &&
              point.y > rect!.y + 2 &&
              point.y < rect!.y + rect!.height - 2
            )
              return true;
          }
          return false;
        }),
      middle,
    );
    expect(crossesMiddle).toBe(false);
    await page.locator(".prnode").filter({ hasText: "親PR" }).click();
    await expect(page.locator(".graph-detail")).toContainText("子ブランチ・作業依存");
    await page.locator(".prnode").filter({ hasText: "案件なしPR" }).click();
    await expect(page.locator(".graph-detail")).not.toContainText("案件詳細:");
    await page.locator(".prnode").filter({ hasText: "依存PR" }).click();
    await expect(page.locator(".graph-detail")).toContainText("親: PR #1");
    await page.screenshot({
      path: testInfo.outputPath("live-graph-dark.png"),
      animations: "disabled",
    });
    await page.keyboard.press("Escape");
    await expect(page.locator(".graph-detail")).toHaveCount(0);
    await page.getByRole("button", { name: "フィルター" }).click();
    await page.locator("#modal").getByLabel("完了を隠す").check();
    await page.locator("#modal").getByRole("button", { name: "一覧に反映" }).click();
    await expect(page.locator("#modal")).not.toBeVisible();
    await expect(page.locator(".prnode")).toHaveCount(3);
    await page.getByLabel("検索").fill("依存PR");
    await expect(page.locator(".prnode")).toHaveCount(1);
    await page.locator(".prnode").click();
    await expect(page.locator(".graph-detail")).toContainText("親: PR #1");
    await expect(page.locator(".graph-detail")).toContainText("PR #1待ち");
    await page.getByRole("button", { name: "案件詳細: 架空の案件B" }).click();
    await expect(detail).toContainText("架空の案件B");
    await page.keyboard.press("Escape");
    await page.getByLabel("検索").fill("該当しない検索語");
    await expect(page.locator(".prnode")).toHaveCount(0);
    await page.getByLabel("検索").fill("");
    await page.getByRole("button", { name: "フィルター" }).click();
    await page.locator("#modal").getByLabel("案件B").uncheck();
    await page.locator("#modal").getByRole("button", { name: "一覧に反映" }).click();
    await expect(page.locator("#modal")).not.toBeVisible();
    await page.getByRole("button", { name: "カンバン" }).click();
    await expect(page.locator(".card")).toHaveCount(2);
    await page.getByRole("button", { name: "統括役に相談" }).click();
    await page.locator("#modal").getByLabel("架空の案件A").check();
    await page.locator("#modal").getByPlaceholder("統括役への相談").fill("架空の統括相談");
    await page.locator("#modal").getByRole("button", { name: "相談を保存" }).click();
    await expect(page.locator("#modal")).toContainText("相談を保存しました");
    await page.locator("#modal").getByRole("button", { name: "閉じる" }).click();
    await page.getByRole("button", { name: "更新", exact: true }).click();
    await expect(page.getByRole("alert")).toContainText("fixture blocks external actions");
    expect(errors).toEqual([]);
    expect(posts.some((url) => url.endsWith("/exclude"))).toBe(true);
  } finally {
    server.kill();
  }
});
