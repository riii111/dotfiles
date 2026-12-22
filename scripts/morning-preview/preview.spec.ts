import { test, expect } from "@playwright/test";
import { spawn } from "node:child_process";
import { once } from "node:events";
test.use({ viewport: { width: 1440, height: 900 }, channel: process.env.BROWSER_CHANNEL });
test("local preview: board, independent actions, graph and reset", async ({ page, request }) => {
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
    await page.goto(url);
    const card = page.locator(".card").filter({ hasText: "#412" });
    await expect(card).toBeVisible();
    await card.click();
    await page.getByLabel("収集元を変更する", { exact: false }).check();
    await page.getByText("担当に回答する").click();
    await expect(card).toContainText("操作依頼");
    await expect(card).not.toContainText("判断待ち");
    await page.getByText("対応した").click();
    await expect(card).toContainText("担当が再開");
    await page.keyboard.press("Escape");
    await page.getByText("初期状態に戻す").click();
    await page.getByRole("button", { name: "更新", exact: true }).click();
    await expect(page.locator(".card").filter({ hasText: "#422" })).toContainText("マージ済み");
    await page.getByText("PRの関係図").click();
    await page.locator(".prnode").filter({ hasText: "#412" }).click();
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
    await page.getByLabel("検索").fill("419");
    await expect(page.locator(".prnode")).toHaveCount(1);
    expect(errors).toEqual([]);
  } finally {
    server.kill();
  }
});
