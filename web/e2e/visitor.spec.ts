import { expect, test } from "@playwright/test";
import { NextRequest } from "next/server";
import { middleware } from "../middleware";

// Wrong passwords are counted per visitor, so a visitor mustn't be able to choose their own address.
function passedOn(headers: Record<string, string>): string | null {
  const res = middleware(new NextRequest("http://localhost/api/auth/login", { method: "POST", headers }));
  return res.headers.get("x-middleware-request-x-gl-client");
}

test.afterEach(() => { delete process.env.GL_CLIENT_IP_HEADER; });

test("with the host's own header set, a made-up address is ignored", () => {
  process.env.GL_CLIENT_IP_HEADER = "cf-connecting-ip";
  const real = { "cf-connecting-ip": "198.51.100.4" };
  expect(passedOn(real)).toBe("198.51.100.4");
  expect(passedOn({ ...real, "x-forwarded-for": "203.0.113.7", "x-gl-client": "203.0.113.8" })).toBe("198.51.100.4");
  expect(passedOn({ "x-forwarded-for": "203.0.113.7", "x-gl-client": "203.0.113.8" })).toBeNull();
});

test("without it, the nearest proxy's entry counts, not the visitor's", () => {
  expect(passedOn({ "x-forwarded-for": "203.0.113.7, 198.51.100.4" })).toBe("198.51.100.4");
  expect(passedOn({ "x-gl-client": "203.0.113.8" })).toBeNull();
});
