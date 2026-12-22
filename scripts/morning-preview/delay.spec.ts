import { test, expect } from "@playwright/test";
import { spawn } from "node:child_process";
import { once } from "node:events";

test.use({ viewport: { width: 1440, height: 900 }, channel: process.env.BROWSER_CHANNEL });

test("shows a delayed response while preserving the focused draft", async ({ page }, testInfo) => {
  const server = spawn("python3", ["../../tests/morning_live_delay_fixture.py"]);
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
    const sends: string[] = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.route("**/*", (route) => {
      if (route.request().url().startsWith(url)) return route.continue();
      errors.push(`Unexpected request: ${route.request().url()}`);
      return route.abort();
    });
    page.on("request", (request) => {
      if (request.method() === "POST" && request.url().endsWith("/send")) sends.push(request.url());
    });
    await page.goto(url);
    await page.getByRole("button", { name: "遅延回答の案件の詳細を開く" }).click();
    const detail = page.locator("#detail"),
      input = detail.getByLabel("遅延回答の案件への相談");
    await input.fill("相談テスト");
    await input.evaluate((element) => {
      for (let i = 0; i < 2; i++)
        element.dispatchEvent(
          new KeyboardEvent("keydown", { key: "Enter", metaKey: true, bubbles: true }),
        );
    });
    await expect(detail).toContainText("回答待ち");
    await input.fill("下書きの続き");
    await input.press("ArrowLeft");
    const before = await input.evaluate((element) => {
      const input = element as HTMLTextAreaElement;
      return {
        value: input.value,
        start: input.selectionStart,
        end: input.selectionEnd,
        focus: document.activeElement === input,
        scroll: input.closest("#detail")!.scrollTop,
      };
    });
    expect(before.focus).toBe(true);
    expect(before.start).toBe(5);
    expect(before.scroll).toBeGreaterThan(0);
    await input.dispatchEvent("compositionstart");
    await input.dispatchEvent("keydown", { key: "Enter", metaKey: true, isComposing: true });
    await expect
      .poll(
        async () => (await (await page.request.get(url + "state")).json()).consultations[0]?.state,
      )
      .toBe("unread");
    await expect(detail.getByText("遅れて届いた回答")).toBeVisible();
    const after = await input.evaluate((element) => {
      const input = element as HTMLTextAreaElement;
      return {
        value: input.value,
        start: input.selectionStart,
        end: input.selectionEnd,
        focus: document.activeElement === input,
        scroll: input.closest("#detail")!.scrollTop,
      };
    });
    expect(after).toEqual(before);
    expect(sends).toHaveLength(1);
    expect(errors).toEqual([]);
    await input.dispatchEvent("compositionend");
    await page.screenshot({
      path: testInfo.outputPath("delayed-answer.png"),
      animations: "disabled",
    });
  } finally {
    server.kill();
  }
});
