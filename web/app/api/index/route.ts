import { loadIndex } from "@/lib/source";

export async function GET() {
  const index = await loadIndex();
  if (!index) {
    return Response.json({ error: "analysis data is not configured" }, { status: 503 });
  }
  return Response.json(index);
}
