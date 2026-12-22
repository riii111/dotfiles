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
    const first = page.getByRole("button", { name: "架空の案件Aの詳細を開く" });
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
    await page.screenshot({
      path: testInfo.outputPath("live-detail-light.png"),
      animations: "disabled",
    });
    await page.keyboard.press("Escape");
    await page.getByRole("button", { name: "配色を切り替える" }).click();
    await expect(page.locator(".app")).toHaveAttribute("data-theme", "dark");
    await page.screenshot({
      path: testInfo.outputPath("live-board-dark.png"),
      animations: "disabled",
    });
    await page.getByRole("button", { name: "PRの関係図" }).click();
    await expect(page.locator(".prnode")).toHaveCount(2);
    await page.locator(".prnode").filter({ hasText: "依存PR" }).click();
    await expect(page.locator(".graph-detail")).toContainText("親: PR #1");
    await page.screenshot({
      path: testInfo.outputPath("live-graph-dark.png"),
      animations: "disabled",
    });
    await page.keyboard.press("Escape");
    await expect(page.locator(".graph-detail")).toHaveCount(0);
    expect(errors).toEqual([]);
    expect(posts.every((url) => url.endsWith("/draft"))).toBe(true);
  } finally {
    server.kill();
  }
});
