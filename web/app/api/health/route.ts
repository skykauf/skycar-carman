import { analysisSource } from "@/lib/source";

export async function GET() {
  const source = analysisSource();
  return Response.json({ ok: true, source: source.kind });
}
