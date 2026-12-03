import { z } from "zod";

import { api, ApiError, query } from "./client";

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("api client", () => {
  const fetchMock = vi.fn<typeof fetch>();

  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal("fetch", fetchMock);
  });
  afterEach(() => vi.unstubAllGlobals());

  it("sends the anti-CSRF header and validates the response", async () => {
    fetchMock.mockResolvedValueOnce(json(200, { ok: true }));
    await expect(api("/x", z.object({ ok: z.boolean() }))).resolves.toEqual({ ok: true });
    const [url, init] = fetchMock.mock.calls[0]!;
    expect(url).toBe("/api/v1/x");
    expect((init?.headers as Record<string, string>)["X-Requested-With"]).toBe("fieldops-web");
  });

  it("turns Problem Details into ApiError", async () => {
    fetchMock.mockResolvedValueOnce(
      json(403, { title: "Forbidden", detail: "Not for you.", code: "permission_denied" }),
    );
    const error = await api("/x", z.object({})).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 403, detail: "Not for you." });
    expect((error as ApiError).extra).toEqual({ code: "permission_denied" });
  });

  it("refreshes once on 401 and retries", async () => {
    fetchMock
      .mockResolvedValueOnce(json(401, { title: "Unauthorized" }))
      .mockResolvedValueOnce(new Response(null, { status: 200 }))
      .mockResolvedValueOnce(json(200, { ok: true }));
    await expect(api("/x", z.object({ ok: z.boolean() }))).resolves.toEqual({ ok: true });
    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      "/api/v1/x",
      "/api/v1/auth/refresh",
      "/api/v1/x",
    ]);
  });

  it("does not refresh when the login itself fails", async () => {
    fetchMock.mockResolvedValueOnce(json(401, { detail: "Invalid credentials." }));
    await expect(api("/auth/login", z.object({}), { body: {} })).rejects.toMatchObject({
      status: 401,
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("rejects a response that does not match the schema", async () => {
    fetchMock.mockResolvedValueOnce(json(200, { ok: "yes" }));
    await expect(api("/x", z.object({ ok: z.boolean() }))).rejects.toThrow();
  });
});

describe("query", () => {
  it("drops empty values", () => {
    expect(query({ status: "OPEN", q: "", page: undefined, limit: 0 })).toBe(
      "?status=OPEN&limit=0",
    );
    expect(query({})).toBe("");
  });
});
