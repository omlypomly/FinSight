import { describe, expect, it } from "vitest";
import { ApiError, getJson, sendJson } from "./api";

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

describe("sendJson", () => {
  it("sends a JSON body with the method and parses the reply", async () => {
    let seen: RequestInit | undefined;
    const fake = (async (_url: string, init?: RequestInit) => {
      seen = init;
      return new Response(JSON.stringify({ verdict: "fraud" }), { status: 200 });
    }) as typeof fetch;
    await expect(sendJson("PUT", "/api/x", { verdict: "fraud" }, fake)).resolves.toEqual({ verdict: "fraud" });
    expect(seen?.method).toBe("PUT");
    expect(seen?.body).toBe(JSON.stringify({ verdict: "fraud" }));
  });

  it("returns undefined for 204 and surfaces the API's detail message", async () => {
    const empty = (async () => new Response(null, { status: 204 })) as typeof fetch;
    await expect(sendJson("DELETE", "/api/x", undefined, empty)).resolves.toBeUndefined();
    const conflict = (async () =>
      new Response(JSON.stringify({ detail: "only scored debits can be reviewed" }), { status: 409 })) as typeof fetch;
    await expect(sendJson("PUT", "/api/x", {}, conflict)).rejects.toMatchObject({
      status: 409,
      message: "only scored debits can be reviewed",
    });
  });
});
