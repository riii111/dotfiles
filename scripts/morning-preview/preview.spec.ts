import { test, expect } from "@playwright/test";
import { spawn } from "node:child_process";
import { once } from "node:events";
test.use({ viewport: { width: 1440, height: 900 }, channel: process.env.BROWSER_CHANNEL });
test("local preview: board, independent actions, graph and reset", async ({
  page,
  request,
}, testInfo) => {
  const server = spawn(process.execPath, ["serve.mjs"]);
  try {
    let stderr = "";
    server.stderr.on("data", (chunk) => {
      stderr += chunk;
    });
    const url = await Promise.race([
      once(server.stdout, "data").then(([data]) => String(data).trim()),
      once(server, "close").then(([code]) => {
        throw new Error("Preview exited (" + code + "): " + stderr);
      }),
    ]);
    expect(url).toMatch(/^http:\/\/127\.0\.0\.1:\d+\/[a-f0-9]{48}\/$/);
    expect((await request.get(new URL("/", url).href)).status()).toBe(404);
    expect((await request.post(url)).status()).toBe(404);
    expect((await request.get(url, { headers: { Host: "example.org" } })).status()).toBe(404);
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("request", (r) => {
      if (r.url() !== url) errors.push(r.url());
    });
    await page.emulateMedia({ colorScheme: "light" });
    await page.goto(url);
    for (const [id, status, icon] of [
      [412, "Open", "git-pull-request"],
      [406, "Merged", "git-merge"],
      [410, "Draft", "git-pull-request-draft"],
      [423, "Closed", "git-pull-request-closed"],
    ] as const) {
      const mark = page
        .locator(".card")
        .filter({ hasText: `#${id}` })
        .locator(`.pr-mark.${status}`);
      await expect(mark).toHaveAttribute("aria-label", `${status} PR #${id}`);
      await expect(mark.locator(`.lucide-${icon}`)).toBeVisible();
    }
    await expect(page.locator(".card").filter({ hasText: "#419" })).toContainText("競合");
    await expect(page.locator(".card").filter({ hasText: "#421" })).toContainText("CI失敗");
    await expect(page.getByRole("region", { name: "対応待ち" })).toBeVisible();
    const doneDraft = page.locator(".card").filter({ hasText: "#410" });
    await expect(doneDraft.locator(".pr-mark.Draft")).toBeVisible();
    await expect(doneDraft).not.toContainText("マージ済み");
    await page.screenshot({ path: testInfo.outputPath("board-light.png"), animations: "disabled" });
    await page.getByLabel("配色を切り替える").click();
    await expect(page.locator(".app")).toHaveAttribute("data-theme", "dark");
    await page.screenshot({ path: testInfo.outputPath("board-dark.png"), animations: "disabled" });
    const card = page.locator(".card").filter({ hasText: "#412" });
    await expect(card).toBeVisible();
    await card.focus();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(card).toBeFocused();
    await card.click();
    await page.getByLabel("その他").check();
    await page.getByPlaceholder("回答を入力").fill("下書きの回答");
    await page.getByPlaceholder("質問や修正依頼を書く").fill("下書きの相談");
    await page.getByRole("dialog").evaluate((el) => {
      el.scrollTop = el.scrollHeight;
    });
    await page.locator(".card").filter({ hasText: "#418" }).click();
    await expect(page.getByRole("dialog")).toContainText("新着回答");
    await expect.poll(() => page.getByRole("dialog").evaluate((el) => el.scrollTop)).toBe(0);
    await card.click();
    await expect(page.getByPlaceholder("回答を入力")).toHaveValue("下書きの回答");
    await expect(page.getByPlaceholder("質問や修正依頼を書く")).toHaveValue("下書きの相談");
    await expect(page.getByRole("dialog").locator(".pr-mark.Open")).toHaveAttribute(
      "aria-label",
      "Open PR #412",
    );
    await page.screenshot({ path: testInfo.outputPath("detail-dark.png"), animations: "disabled" });
    await page.getByLabel("収集元を変更する", { exact: false }).check();
    await page.getByText("担当に回答する").click();
    await expect(card).toContainText("操作依頼");
    await expect(card).not.toContainText("判断待ち");
    await page.getByText("対応した").click();
    await expect(card).toContainText("担当が再開");
    await page.keyboard.press("Escape");
    await page.getByText("初期状態に戻す").click();
    const movingCard = page.locator(".card").filter({ hasText: "#417" });
    await movingCard.focus();
    await page.keyboard.press("Enter");
    await page.getByText("対応した").focus();
    await page.keyboard.press("Enter");
    await page.keyboard.press("Escape");
    await expect(movingCard).toBeFocused();
    await expect(
      page.getByRole("region", { name: "対応中" }).locator(".card").filter({ hasText: "#417" }),
    ).toBeFocused();
    await page.getByText("初期状態に戻す").click();
    await page.getByRole("button", { name: "更新", exact: true }).click();
    await expect(
      page.locator(".card").filter({ hasText: "#422" }).locator(".pr-mark.Merged"),
    ).toBeVisible();
    await page.getByText("PRの関係図").click();
    for (const status of ["Open", "Merged", "Draft", "Closed"]) {
      await expect(page.locator(`.legend .pr-mark.${status}`)).toBeVisible();
      await expect(page.locator(`.prnode .pr-mark.${status}`).first()).toBeVisible();
    }
    await page.screenshot({ path: testInfo.outputPath("graph-dark.png"), animations: "disabled" });
    await page.getByLabel("配色を切り替える").click();
    await page.screenshot({ path: testInfo.outputPath("graph-light.png"), animations: "disabled" });
    const firstNode = page.locator(".prnode").filter({ hasText: "#412" });
    await firstNode.click();
    await page.locator(".prnode").filter({ hasText: "#417" }).click();
    await expect(page.getByRole("dialog")).toContainText("検証環境で招待を承認する");
    await firstNode.click();
    await page.getByText("対応した").click();
    await expect(page.getByText("担当に回答する")).toBeVisible();
    await page.getByLabel("保留する").check();
    await page.getByText("担当に回答する").click();
    await expect(page.getByText("保留中です。", { exact: false })).toBeVisible();
    await page.getByLabel("その他").check();
    await page.getByPlaceholder("回答を入力").fill("まず一週間試す");
    await page.getByText("担当に回答する").click();
    await expect(page.getByText("回答済み · まず一週間試す")).toBeVisible();
    await page.mouse.click(5, 300);
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await page.evaluate(() =>
      document.body.dispatchEvent(
        new KeyboardEvent("keydown", { key: "/", bubbles: true, isComposing: true }),
      ),
    );
    await expect(page.getByLabel("検索")).not.toBeFocused();
    await page.keyboard.press("Control+/");
    await expect(page.getByLabel("検索")).not.toBeFocused();
    await page.keyboard.press("/");
    await expect(page.getByLabel("検索")).toBeFocused();
    await page.keyboard.type("/");
    await expect(page.getByLabel("検索")).toHaveValue("/");
    await page.getByLabel("検索").fill("419");
    await expect(page.locator(".prnode")).toHaveCount(1);
    expect(errors).toEqual([]);
  } finally {
    server.kill();
  }
});
