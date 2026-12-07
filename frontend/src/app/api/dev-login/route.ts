import { readFile } from "node:fs/promises";
import { timingSafeEqual } from "node:crypto";
import path from "node:path";

function equal(left: string, right: string): boolean {
  const a = Buffer.from(left);
  const b = Buffer.from(right);
  return a.length === b.length && timingSafeEqual(a, b);
}

export async function POST(request: Request) {
  if (process.env.NODE_ENV !== "development") {
    return new Response(null, { status: 404 });
  }
  const host = request.headers.get("host")?.split(":")[0];
  const origin = request.headers.get("origin");
  if ((host !== "localhost" && host !== "127.0.0.1") || !origin || origin !== `http://${request.headers.get("host")}`) {
    return new Response(null, { status: 403 });
  }
  try {
    const input: unknown = await request.json();
    if (!input || typeof input !== "object" || !("email" in input) || !("password" in input) || typeof input.email !== "string" || typeof input.password !== "string") {
      return Response.json({ error: "Enter your email and password." }, { status: 400 });
    }
    const fixturePath = path.resolve(process.cwd(), "../backend/data/user.json");
    const fixture = JSON.parse(await readFile(fixturePath, "utf8"));
    if (!equal(input.email.trim().toLowerCase(), fixture.email.toLowerCase()) || !equal(input.password, fixture.password)) {
      return Response.json({ error: "Incorrect email or password." }, { status: 401 });
    }
    return Response.json({ displayName: fixture.display_name, displayEmail: fixture.email }, { headers: { "Cache-Control": "no-store" } });
  } catch {
    return Response.json({ error: "Development login is unavailable." }, { status: 503 });
  }
}
