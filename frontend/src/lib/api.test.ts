import { describe, expect, it } from "vitest";
import { ApiError, getJson } from "./api";

describe("getJson", () => {
  it("returns parsed JSON on success", async () => {
    const fake = (async () => new Response(JSON.stringify({ ok: 1 }), { status: 200 })) as typeof fetch;
    await expect(getJson("/api/x", fake)).resolves.toEqual({ ok: 1 });
  });

  it("raises ApiError with status on HTTP errors", async () => {
    const fake = (async () => new Response("nope", { status: 503 })) as typeof fetch;
    await expect(getJson("/api/x", fake)).rejects.toMatchObject({ name: "ApiError", status: 503 });
  });

  it("raises a friendly ApiError when the network fails", async () => {
    const fake = (async () => {
      throw new TypeError("fetch failed");
    }) as typeof fetch;
    await expect(getJson("/api/x", fake)).rejects.toBeInstanceOf(ApiError);
  });
});
