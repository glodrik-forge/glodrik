// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it, vi } from "vitest";
import { errorHeading, errorPageCode, errorText, failedLoad } from "./errorPages";

const ok = { status: null, error: null, reload: () => {} };

describe("errorPageCode", () => {
  it("gives a page for the failures that leave nothing to show", () => {
    expect(errorPageCode(404, "Host not found")).toBe("404");
    expect(errorPageCode(403, "No access")).toBe("403");
    expect(errorPageCode(502, "x")).toBe("502");
  });

  it("leaves the others to the page", () => {
    expect(errorPageCode(null, "Failed to fetch")).toBeNull();
    expect(errorPageCode(400, "bad")).toBeNull();
    expect(errorPageCode(422, "name: required")).toBeNull();
  });

  it("tells the proxy's maintenance answer from another 503", () => {
    expect(errorPageCode(503, errorText("maintenance").text)).toBe("maintenance");
    expect(errorPageCode(503, "Valkey is down")).toBe("503");
  });
});

describe("failedLoad", () => {
  it("takes the first load with an error page and retries all", () => {
    const a = { ...ok, reload: vi.fn() };
    const b = { status: 404, error: "gone", reload: vi.fn() };
    const failed = failedLoad(a, b, { status: 403, error: "no", reload: vi.fn() });
    expect(failed?.code).toBe("404");
    failed?.retry();
    expect(a.reload).toHaveBeenCalledOnce();
    expect(b.reload).toHaveBeenCalledOnce();
  });

  it("is null while nothing failed or a failure has its message", () => {
    expect(failedLoad(ok, { status: 422, error: "x", reload: () => {} })).toBeNull();
  });
});

describe("errorHeading", () => {
  it("shows the status, but not for maintenance", () => {
    expect(errorHeading("404")).toBe("404 · Page not found");
    expect(errorHeading("maintenance")).toBe("Under maintenance");
  });
});
